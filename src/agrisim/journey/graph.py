"""The loan journey as a LangGraph graph, one graph for every product.

    intake -> onboard -> kyc -> [bank | bureau | land and crop | documents]
           -> tailor -> decide
    decide -> offer -> acceptance -> book and disburse      (green: straight through)
    decide -> documents -> memo -> underwriter -> offer ...  (amber: people are involved)
    decide -> decline                                        (a rule stops the loan)

Fixed steps do the deciding and the money-moving: `decide` runs the rule engine
with no language model, and only `book_and_disburse` calls write tools.

The graph pauses in three places and resumes when a person answers: for the
applicant to send documents or ask for their records to be read again, for the
underwriter to approve or reject, and for the applicant to accept the offer.
A case started without a live applicant (the scripted ones) skips the two
applicant pauses.

Failure handling: a step that hits an outage is run again, up to three times.
A read that still fails becomes a named gap in the file and the case goes to a
person. A failure that cannot be worked around stops the case at its last saved
step, from where it can be picked up. Every step writes to the audit log.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.types import RetryPolicy, interrupt

from agrisim import schemes
from agrisim.config import Settings
from agrisim.documents import kinds
from agrisim.documents.embeddings import Embedder
from agrisim.documents.ingest import search_policy
from agrisim.documents.reading import read_upload
from agrisim.errors import is_outage
from agrisim.guard.pii import summary as pii_summary
from agrisim.journey import paperwork
from agrisim.journey.gateway import ToolError, ToolGateway
from agrisim.journey.memo import MemoDrafter
from agrisim.journey.paperwork import STRAIGHT_THROUGH
from agrisim.journey.state import CaseState
from agrisim.journey.tailor import tailor as tailor_plan
from agrisim.mail import Mailer
from agrisim.money import inr
from agrisim.rules import decide, derive_features
from agrisim.rules.engine import make_offer
from agrisim.stores.base import (
    DECLINED,
    DISBURSED,
    NEEDS_DOCUMENTS,
    NEEDS_REVIEW,
    OFFER_MADE,
    RUNNING,
    Store,
)
from agrisim.stores.files import FileStore
from agrisim.stores.rules import RuleStore

log = logging.getLogger("agrisim.journey")

DEFAULT_PRODUCT = "crop-loan"


def app_of(state: dict) -> dict:
    return state.get("application") or {}


DEFAULT_CONSENTS = ("bank_data", "ckyc", "bureau", "land_records", "crop_registry")
MAX_ASK_ROUNDS = 3  # how often one applicant is asked before the case just goes to a person


@dataclass
class Deps:
    settings: Settings
    store: Store
    rules: RuleStore
    files: FileStore
    embedder: Embedder
    gateway: ToolGateway
    memo: MemoDrafter


def build_graph(deps: Deps, checkpointer: Any):
    store, gateway = deps.store, deps.gateway
    today = deps.settings.business_date
    retry = RetryPolicy(
        max_attempts=3,
        initial_interval=deps.settings.tool_backoff_s,
        backoff_factor=2.0,
        retry_on=is_outage,
    )

    def product_of(state: CaseState) -> str:
        return state["application"].get("product") or DEFAULT_PRODUCT

    async def rules_for(state: CaseState) -> dict:
        # A scheme the case was sent under changes some terms; the credit rules stay.
        return schemes.apply(await deps.rules.active(product_of(state)),
                             state["application"].get("scheme"))  # fmt: skip

    def offer_extras(offer: dict | None, state: CaseState) -> dict | None:
        """What a scheme and crop insurance add to an offer, in words for the borrower."""
        if not offer:
            return offer
        out = dict(offer)
        scheme = state["application"].get("scheme")
        if scheme:
            out["scheme"] = {"scheme_id": scheme["scheme_id"], "name": scheme["name"],
                             "text": f"Scheme {scheme['name']}: {scheme['summary']}"}  # fmt: skip
        ins = (state.get("facts") or {}).get("insurance")
        if ins:
            required = bool(scheme and scheme["changes"].get("insurance_required"))
            if ins["enrolled"]:
                text = f"Your crop is insured under the crop insurance scheme ({ins['policy_no']})"
            elif required:
                text = (
                    f"This scheme needs crop insurance: you are enrolled at sanction, for a "
                    f"premium of about {inr(ins['farmer_premium'])}"
                )
            else:
                text = (
                    f"Your crop is not insured. You can enrol at sanction for about "
                    f"{inr(ins['farmer_premium'])} ({ins['farmer_premium_pct']:g}% of "
                    f"{inr(ins['sum_insured'])} insured)"
                )
            out["insurance"] = {"enrolled": ins["enrolled"], "required": required,
                                "premium": ins["farmer_premium"], "text": text}  # fmt: skip
        return out

    async def note(case_id: str, summary: str, kind: str = "journey.step", **detail: Any) -> None:
        await store.audit(case_id, kind, summary, actor="journey", detail=detail)

    async def soft(
        case_id: str,
        server: str,
        tool: str,
        args: dict,
        *,
        gap: str,
        consent_id: str | None = None,
        absent: tuple[str, ...] = (),
    ) -> tuple[dict | None, str | None]:
        """Call a read tool that the journey can live without.

        Returns (data, None), or (None, gap) when the source did not answer. An
        error code in `absent` means the record does not exist, which is not a gap.
        """
        try:
            data = await gateway.call(server, tool, args, case_id=case_id, consent_id=consent_id)
            return data, None
        except ToolError as exc:
            return None, (None if exc.code in absent else gap)

    async def save_pdf(case_id: str, kind: str, state: dict, *, essential: bool) -> dict | None:
        """Build and store one of the case's PDFs.

        An essential document (the Key Fact Statement, which the borrower must see
        before accepting) stops the step if it cannot be produced. Any other is
        recorded as failed and can be recreated later from the case.
        """
        try:
            data = paperwork.build(kind, case_id, state)
            return await paperwork.store_pdf(store, deps.files, case_id, kind, data)
        except Exception as exc:
            if essential:
                raise
            title = paperwork.GENERATED[kind][0]
            log.warning("%s: could not store the %s: %s", case_id, title.lower(), exc)
            await store.audit(
                case_id,
                "document.failed",
                f"{title} could not be stored: {exc}. It can be recreated from the case.",
                actor="journey",
                detail={"kind": kind, "error": repr(exc)},
            )
            # Keep a record of the document that should exist, so the console can
            # show it as missing and offer to create it again.
            await store.add_document(paperwork.expected_record(case_id, kind))
            return None

    mailer = Mailer(deps.settings)

    async def email_applicant(state: dict, doc: dict | None, subject: str, body: str) -> None:
        """Send one of the case's PDFs to the applicant's email, if they gave one.

        Whether it went, and why not if it did not, goes on the case's record. The
        case carries on either way: the document is also in the app.
        """
        app = state.get("application") or {}
        to = (app.get("applicant") or {}).get("email")
        if not to or not doc:
            return
        case_id = state["case_id"]
        try:
            data = deps.files.read(doc["path"])
        except OSError as exc:
            await note(case_id, f"Email not sent: the file could not be read ({exc})",
                       "email.not_sent", to=to, document=doc["doc_id"])  # fmt: skip
            return
        name = doc["path"].rsplit("/", 1)[-1]
        sent = await mailer.send(to, subject, body, [(name, data)])
        kind = "email.sent" if sent.ok else "email.not_sent"
        summary = f"{doc['title']} emailed to {to}" if sent.ok else (
            f"{doc['title']} not emailed: {sent.detail}")  # fmt: skip
        await note(case_id, summary, kind, to=to, document=doc["doc_id"], detail=sent.detail)

    # --- steps ----------------------------------------------------------------

    async def intake(state: CaseState) -> dict:
        case_id, app = state["case_id"], state["application"]
        offering = (await rules_for(state)).get("offering") or {}
        required = tuple(offering.get("consents") or DEFAULT_CONSENTS)
        given = app.get("consents") or {}
        missing = [kind for kind in required if not given.get(kind)]
        if missing:
            notice = "The application cannot go ahead without consent for: " + ", ".join(missing)
            await note(case_id, notice)
            return {"status": "consent_required", "notice": notice}
        consent = {
            "consent_id": f"CNS-{case_id.removeprefix('CASE-')}",
            "case_id": case_id,
            "customer_id": app.get("customer_id") or f"PAN:{app['applicant']['pan']}",
            "purpose": f"{offering.get('name', product_of(state))} application",
            "data_types": list(required),
            "granted_at": today.isoformat(),
            "expires_on": (today + timedelta(days=30)).isoformat(),
            "revoked": False,
        }
        await store.save_consent(consent)
        await store.audit(
            case_id,
            "consent.granted",
            "Applicant consented to these data pulls for this application: "
            + ", ".join(kind.replace("_", " ") for kind in required),
            actor=f"customer:{app.get('customer_id') or app['applicant']['pan']}",
            detail=consent,
        )
        return {"consent": consent, "status": RUNNING}

    async def onboard(state: CaseState) -> dict:
        """A live applicant typed their details: find them by PAN, or open a customer."""
        case_id, app = state["case_id"], state["application"]
        if app.get("customer_id"):
            return {}
        who = app["applicant"]
        args = {key: who.get(key) for key in ("name", "pan", "mobile", "district", "sector")}
        args |= {"crop": app.get("crop"), "acres": app.get("acres")}
        args |= {
            "business_name": app.get("business_name"),
            "unit_kind": app.get("unit_kind"),
            "units": app.get("units"),
            "annual_turnover": kinds.declared_turnover(app),
        }
        customer = await gateway.call("core-banking", "open_customer", args, case_id=case_id)
        how = "opened as a new customer" if customer["opened"] else "found in the customer file"
        await store.update_case(
            case_id, customer_id=customer["customer_id"], customer_name=customer["name"]
        )
        await note(case_id, f"{customer['name']} {how} by PAN: {customer['customer_id']}",
                   "customer.onboarded", customer_id=customer["customer_id"],
                   opened=customer["opened"])  # fmt: skip
        return {"application": {**app, "customer_id": customer["customer_id"]}}

    async def kyc(state: CaseState) -> dict:
        case_id, app = state["case_id"], state["application"]
        consent_id = state["consent"]["consent_id"]
        try:
            customer = await gateway.call(
                "core-banking", "get_customer", {"customer_id": app["customer_id"]}, case_id=case_id
            )
        except ToolError as exc:
            if exc.code != "CBS-404":
                raise
            notice = f"Core banking has no customer {app['customer_id']}."
            await note(case_id, notice)
            return {"status": "unknown_customer", "notice": notice}
        await store.update_case(
            case_id, customer_name=customer["name"], district=customer["address"]["district"]
        )
        identity = {"name": customer["name"], "pan": customer["pan"]}
        (ckyc, gap_a), (screening, gap_b) = await asyncio.gather(
            soft(case_id, "customer-kyc", "get_ckyc_record", {"pan": customer["pan"]},
                 gap="central KYC record", consent_id=consent_id, absent=("KYC-404",)),
            soft(case_id, "customer-kyc", "screen_watchlists", identity, gap="watchlist screening"),
        )  # fmt: skip
        screened = (
            "screening unavailable"
            if screening is None
            else "watchlist hit"
            if screening["hit"]
            else "no watchlist hit"
        )
        await note(case_id, f"KYC checked for {customer['name']}: {screened}", step="kyc")
        return {
            "facts": {"customer": customer, "ckyc": ckyc, "screening": screening},
            "data_gaps": [gap for gap in (gap_a, gap_b) if gap],
        }

    async def gather_bank(state: CaseState) -> dict:
        case_id = state["case_id"]
        args = {"customer_id": state["facts"]["customer"]["customer_id"]}
        (account, gap_a), (loans, gap_b) = await asyncio.gather(
            soft(case_id, "core-banking", "get_account_summary", args | {"months": 12},
                 gap="account history"),
            soft(case_id, "core-banking", "get_existing_loans", args, gap="loans with the bank"),
        )  # fmt: skip
        history = (
            f"{account['months_with_credits']} of {account['months']} months show credits"
            if account
            else "account history did not answer"
        )
        count = len(loans["loans"]) if loans else 0
        held = (
            "loans with the bank did not answer"
            if loans is None
            else f"{count} loan{'' if count == 1 else 's'} with the bank"
        )
        await note(case_id, f"Bank data read: {history}, {held}", step="data", source="bank")
        facts: dict[str, Any] = {"account": account, "loans": loans["loans"] if loans else None}
        customer = state["facts"]["customer"]
        if customer.get("origin") == "onboarded" and state.get("consent"):
            # New to the bank: its own account says little, so the accounts the applicant
            # holds elsewhere are read through the account aggregator, under the consent
            # for bank data. Shown to the underwriter; the scorecard does not use them yet.
            aa, _ = await soft(case_id, "credit-data", "get_aa_statements",
                               {"pan": customer["pan"]}, gap="account aggregator",
                               consent_id=state["consent"]["consent_id"])  # fmt: skip
            if aa is not None:
                facts["aa"] = aa
                n = len(aa["accounts"])
                await note(case_id, (
                    f"Account aggregator: {n} account{'' if n == 1 else 's'} at other banks, "
                    f"{inr(aa['credits_12m'])} in over 12 months" if n else
                    "Account aggregator: no accounts at other banks"),
                    step="data", source="aa")  # fmt: skip
        return {"facts": facts, "data_gaps": [gap for gap in (gap_a, gap_b) if gap]}

    async def gather_bureau(state: CaseState) -> dict:
        report, gap = await soft(
            state["case_id"],
            "credit-data",
            "get_bureau_report",
            {"pan": state["facts"]["customer"]["pan"]},
            gap="credit bureau",
            consent_id=state["consent"]["consent_id"],
        )
        found = (
            "the bureau did not answer"
            if report is None
            else f"score {report['score']}"
            if report.get("found", True) and report.get("score") is not None
            else "no credit history on file"
        )
        await note(state["case_id"], f"Credit bureau read: {found}", step="data", source="bureau")
        return {"facts": {"bureau": report}, "data_gaps": [gap] if gap else []}

    async def gather_agri(state: CaseState) -> dict:
        case_id, app = state["case_id"], state["application"]
        offering = (await rules_for(state)).get("offering") or {}
        if "agri" not in offering.get("data_needs", ["agri"]):
            return {}
        customer, consent_id = state["facts"]["customer"], state["consent"]["consent_id"]
        farmer_id, address = customer.get("farmer_id"), customer["address"]
        land = crops = insurance = None
        gaps: list[str | None] = []
        if farmer_id:
            reads = [soft(case_id, "agri-data", "get_land_record", {"farmer_id": farmer_id},
                          gap="land records", consent_id=consent_id)]  # fmt: skip
            if app.get("crop"):
                # Only a crop loan needs the crop registry, and only it has consent for it.
                reads.append(soft(case_id, "agri-data", "get_crop_sown",
                                  {"farmer_id": farmer_id, "season": app.get("season", "rabi")},
                                  gap="crop registry", consent_id=consent_id))  # fmt: skip
                reads.append(soft(case_id, "agri-data", "get_crop_insurance",
                                  {"farmer_id": farmer_id, "season": app.get("season", "rabi")},
                                  gap="crop insurance", consent_id=consent_id))  # fmt: skip
            results = await asyncio.gather(*reads)
            land, gap_a = results[0]
            gaps.append(gap_a)
            if len(results) > 1:
                sown, gap_b = results[1]
                crops = sown["records"] if sown else None
                gaps.append(gap_b)
                insurance = results[2][0]  # not having it is not a gap in the file
        per_acre = None
        if app.get("crop"):
            place = {"state": address["state"], "district": address["district"],
                     "crop": app["crop"]}  # fmt: skip
            per_acre, gap_c = await soft(
                case_id, "agri-data", "get_scale_of_finance", place, gap="scale of finance"
            )
            gaps.append(gap_c)
        if not farmer_id:
            seen = "the customer has no farmer ID, so no land or crop record was read"
        elif land is None:
            seen = "the land record source did not answer"
        else:
            sown_text = (
                ", ".join(f"{c['crop']} on {c['area_acres']} acres" for c in crops)
                if crops
                else "no crop sown on record"
                if crops is not None
                else "crop registry did not answer"
            )
            seen = f"{land['total_area_acres']} acres held by {land['owner_name']}; {sown_text}"
        await note(case_id, f"Land and crop records read: {seen}", step="data", source="agri")
        if insurance is not None:
            await note(case_id, "Crop insurance: " + (
                f"insured under {insurance['scheme']}, policy {insurance['policy_no']}"
                if insurance["enrolled"] else
                f"not insured; enrolment at sanction costs the farmer about "
                f"{inr(insurance['farmer_premium'])}"),
                step="data", source="insurance")  # fmt: skip
        return {
            "facts": {
                "land": land,
                "crops": crops,
                "scale_of_finance": per_acre,
                "insurance": insurance,
            },
            "data_gaps": [gap for gap in gaps if gap],
        }

    async def gather_business(state: CaseState) -> dict:
        """GST returns and Udyam registration, for products that lend to a business."""
        case_id = state["case_id"]
        offering = (await rules_for(state)).get("offering") or {}
        if "business" not in offering.get("data_needs", []):
            return {}
        pan = state["facts"]["customer"]["pan"]
        consent_id = state["consent"]["consent_id"]
        (gst, gap_a), (udyam, gap_b) = await asyncio.gather(
            soft(case_id, "business-data", "get_gst_profile", {"pan": pan},
                 gap="GST records", consent_id=consent_id, absent=("BIZ-404",)),
            soft(case_id, "business-data", "get_udyam_record", {"pan": pan},
                 gap="Udyam registry", absent=("BIZ-404",)),
        )  # fmt: skip
        parts = [
            f"GST turnover {inr(gst['turnover_12m'])} in 12 months, "
            f"{gst['on_time_share']:.0%} of returns on time" if gst
            else "GST records did not answer" if gap_a
            else "no GST registration",
            f"Udyam {udyam['category'].lower()} enterprise" if udyam
            else "Udyam registry did not answer" if gap_b
            else "no Udyam registration",
        ]  # fmt: skip
        await note(case_id, "Business records read: " + "; ".join(parts), step="data",
                   source="business")  # fmt: skip
        return {
            "facts": {"business": {"gst": gst, "udyam": udyam}},
            "data_gaps": [gap for gap in (gap_a, gap_b) if gap],
        }

    async def check_documents(state: CaseState) -> dict:
        """Read each file the applicant uploaded and compare it with the application."""
        case_id, app = state["case_id"], state["application"]
        sent_later = {k: v for k, v in (state.get("supplied") or {}).items() if v}
        uploads = {**(app.get("uploads") or {}), **sent_later}
        if not uploads:
            return {"facts": {"documents": {"checks": [], "by_kind": {}}}}
        tolerance = (await rules_for(state))["params"].get("quote_tolerance_pct", 5)
        checks, by_kind = [], {}
        for kind, doc_id in uploads.items():
            if kind not in kinds.KINDS:
                continue
            doc = await store.get_document(doc_id)
            try:
                data = deps.files.read(doc["path"]) if doc else b""
            except OSError:
                data = b""
            spec = kinds.KINDS[kind]
            deps.memo.last_masked = None
            reading = await read_upload(deps.memo, kind, data, app, tolerance=tolerance,
                                        vision=deps.settings.vision)  # fmt: skip
            if deps.memo.last_masked is not None:
                await note(case_id, f"{spec.label} sent to the language model with personal "
                           "data masked", "llm.masked", purpose="read_document",
                           masked=pii_summary(deps.memo.last_masked))  # fmt: skip
            if reading.image_sent:
                await note(case_id, f"{spec.label}: the picture was read by the language model "
                           "(a picture cannot be masked)", "llm.image_sent",
                           purpose="read_document", media_type=reading.media_type)  # fmt: skip
            result = reading.result | {"doc_id": doc_id}
            checks.append(result)
            by_kind[kind] = result
        failed = [c["label"] for c in checks if c["result"] == "failed"]
        unread = [c["label"] for c in checks if c["result"] == "unreadable"]
        by_model = sum(1 for c in checks if c.get("model_fields"))
        summary = f"{len(checks)} document(s) checked"
        if by_model:
            summary += f" ({by_model} read with help from the language model)"
        if failed:
            summary += "; not matching: " + ", ".join(failed)
        if unread:
            summary += "; to be checked by eye: " + ", ".join(unread)
        await note(case_id, summary, "documents.checked", checks=checks)
        return {"facts": {"documents": {"checks": checks, "by_kind": by_kind}}}

    async def tailor(state: CaseState) -> dict:
        case_id = state["case_id"]
        rule_set = await rules_for(state)
        tailoring = tailor_plan(
            rule_set, state["application"], state["facts"], await deps.rules.products(), today
        )
        flow = tailoring["cash_flow"]
        pattern = f"{flow['pattern']} income" if flow else "no account history"
        await note(
            case_id,
            f"Product tailored: {tailoring['choices'][0]['choice']} ({pattern})",
            "product.tailored",
            tailoring=tailoring,
        )
        return {"tailoring": tailoring}

    async def decide_step(state: CaseState) -> dict:
        case_id = state["case_id"]
        rule_set = await rules_for(state)
        features = derive_features(
            state["application"],
            state["facts"],
            state.get("data_gaps") or [],
            rule_set["params"],
            today,
        )
        plan = (state.get("tailoring") or {}).get("plan")
        decision = decide(rule_set, features, today, plan)
        decision["offer"] = offer_extras(decision.get("offer"), state)

        refs: dict[str, dict] = {}
        for reason in decision["reasons"]:
            if reason["kind"] == "info":
                continue
            hits = await search_policy(store, deps.embedder, reason["text"], 5)
            # Show the clause the rule cites when the search finds it, else the best match.
            cited = [hit for hit in hits if hit["heading"] == reason["policy_ref"]]
            for hit in (cited or hits)[:1]:
                refs.setdefault(
                    hit["heading"] or hit["content"][:40], hit | {"for": reason["code"]}
                )
        policy_refs = list(refs.values())

        await store.audit(
            case_id,
            "decision.made",
            f"{decision['lane'].capitalize()} lane, score {decision['score']} of 100, "
            f"rule set {rule_set['_id']}",
            actor="decision-engine",
            detail={"decision": decision, "policy_refs": policy_refs},
        )
        await store.update_case(case_id, lane=decision["lane"])
        return {"decision": decision, "policy_refs": policy_refs}

    async def request_documents(state: CaseState) -> dict:
        """Work out what the applicant could send to help, and ask for it."""
        case_id, app = state["case_id"], state["application"]
        if not app.get("interactive") or state.get("ask_rounds", 0) >= MAX_ASK_ROUNDS:
            return {"awaiting": False}
        rule_set = await rules_for(state)
        # A document already uploaded that passed its check is not asked for again: the
        # underwriter weighs it against the registry that had no record.
        checks = ((state.get("facts") or {}).get("documents") or {}).get("by_kind") or {}
        passed = {kind: True for kind, c in checks.items() if c.get("result") == "passed"}
        requests = paperwork.document_requests(
            state["decision"], rule_set, (state.get("supplied") or {}) | passed
        )
        if not requests:
            # Nothing new to ask. What was asked before stays on the record for the underwriter.
            return {"awaiting": False}
        # The case record takes its waiting status only once the pause is saved: the
        # runner does that after the graph stops. Set here, a page could show "waiting
        # for you" a moment before there is anything to answer.
        await store.audit(
            case_id,
            "documents.requested",
            "Asked the applicant for: " + ", ".join(r["label"].lower() for r in requests),
            actor="journey",
            detail={"requests": requests},
        )
        return {"requests": requests, "awaiting": True, "status": NEEDS_DOCUMENTS}

    async def await_documents(state: CaseState) -> dict:
        case_id, requests = state["case_id"], state["requests"]
        # The graph stops here until the applicant sends documents, declines to, or
        # asks for the records to be read again.
        answer = interrupt({"case_id": case_id, "requests": requests})
        sent = answer.get("supplied") or {}
        supplied = {**(state.get("supplied") or {})}
        for request in requests:
            supplied[request["key"]] = sent.get(request["key"])
        received = [r["label"].lower() for r in requests if sent.get(r["key"])]
        missing = [r["label"].lower() for r in requests if not sent.get(r["key"])]
        parts = []
        if received:
            parts.append("sent " + ", ".join(received))
        if missing:
            parts.append("did not send " + ", ".join(missing))
        if answer.get("retry"):
            parts.append("asked for the records to be read again")
        await store.audit(
            case_id,
            "documents.answered",
            "The applicant " + "; ".join(parts),
            actor=f"customer:{state['application']['customer_id']}",
            detail={"supplied": sent, "retry": bool(answer.get("retry"))},
        )
        await store.update_case(case_id, status=RUNNING)
        update: dict[str, Any] = {
            "supplied": supplied,
            "status": RUNNING,
            "ask_rounds": state.get("ask_rounds", 0) + 1,
            "repull": bool(answer.get("retry")),
        }
        # New documents that the journey can read are checked, and the file decided again.
        update["recheck"] = any(sent.get(key) for key in sent if key in kinds.KINDS)
        if update["repull"] or update["recheck"]:
            update["data_gaps"] = None  # every source is read again, so start the list afresh
        return update

    async def draft_memo(state: CaseState) -> dict:
        case_id = state["case_id"]
        memo = await deps.memo.draft(state, today)
        if deps.memo.has_model and deps.memo.last_masked is not None:
            await note(case_id, "Fact sheet sent to the language model with personal data masked",
                       "llm.masked", purpose="credit_memo",
                       masked=pii_summary(deps.memo.last_masked))  # fmt: skip
        doc = await save_pdf(case_id, "credit_memo", {**state, "memo": memo}, essential=False)
        codes = [r["code"] for r in state["decision"]["reasons"] if r["kind"] != "info"]
        await note(case_id, "Waiting for an underwriter", "review.requested", reasons=codes)
        return {"memo": memo, "status": NEEDS_REVIEW, "documents": [doc] if doc else []}

    async def human_review(state: CaseState) -> dict:
        case_id, decision = state["case_id"], state["decision"]
        # The graph stops here. It resumes when `CaseRunner.review` supplies the answer,
        # and then this step runs again from the top with `answer` filled in.
        answer = interrupt(
            {"case_id": case_id, "reasons": decision["reasons"], "proposed": decision["offer"]}
        )
        officer = answer["officer"]
        if answer["action"] == "reject":
            await store.audit(
                case_id, "review.submitted", f"Rejected by {officer}", actor=officer, detail=answer
            )
            return {"review": answer, "status": DECLINED}

        offer = decision["offer"]
        amount = float(answer.get("amount") or (offer or {}).get("amount") or 0)
        rule_set = await rules_for(state)
        if not offer or amount != offer["amount"]:
            plan = (state.get("tailoring") or {}).get("plan")
            offer = make_offer(
                amount, decision["score"], decision["features"], rule_set, today, plan
            )
        offer = offer_extras(offer, state) | {
            "security_required": amount > rule_set["params"]["collateral_free_cap"],
        }
        await store.audit(
            case_id,
            "review.submitted",
            f"Approved by {officer} for {inr(amount)}",
            actor=officer,
            detail=answer | {"offer": offer},
        )
        return {"review": answer, "offer": offer, "status": RUNNING}

    async def offer_step(state: CaseState) -> dict:
        case_id, app = state["case_id"], state["application"]
        offer = state.get("offer") or state["decision"]["offer"]
        # The borrower must be able to read the Key Fact Statement before accepting,
        # so the step does not go on without it.
        doc = await save_pdf(case_id, "kfs", {**state, "offer": offer}, essential=True)
        if app.get("interactive"):
            await store.audit(
                case_id,
                "offer.made",
                f"Offer of {inr(offer['amount'])} at {offer['annual_rate_pct']}% a year put to "
                "the applicant with the Key Fact Statement",
                actor="journey",
                detail={"offer": offer, "kfs_sha256": doc["sha256"]},
            )
            first = (app.get("applicant") or {}).get("name", "").split(" ")[0]
            await email_applicant(
                state, doc, f"Your loan offer {case_id}: Key Fact Statement",
                f"Dear {first},\n\nYour loan offer of {inr(offer['amount'])} at "
                f"{offer['annual_rate_pct']}% a year is ready. The Key Fact Statement is "
                "attached. Please read it, then accept or decline the offer in the app.\n\n"
                "This is a simulation: no real bank and no real money.\n",
            )  # fmt: skip
            return {"offer": offer, "status": OFFER_MADE, "documents": [doc]}
        return {"offer": offer, "documents": [doc]}

    async def acceptance(state: CaseState) -> dict:
        case_id, app, offer = state["case_id"], state["application"], state["offer"]
        borrower = f"customer:{app['customer_id']}"
        if app.get("interactive"):
            # The graph stops here until the applicant answers the offer.
            accepted = bool(interrupt({"case_id": case_id, "offer": offer}).get("accept"))
        else:
            accepted = app.get("accepts_offer", True)
        if not accepted:
            notice = "The borrower did not accept the offer."
            await store.audit(case_id, "offer.not_accepted", notice, actor=borrower, detail=offer)
            return {"status": "offer_not_accepted", "notice": notice}
        await store.audit(
            case_id,
            "offer.accepted",
            f"Borrower accepted {inr(offer['amount'])} at {offer['annual_rate_pct']}% a year "
            "after the Key Fact Statement",
            actor=borrower,
            detail={"offer": offer},
        )
        return {"status": RUNNING}

    async def book_and_disburse(state: CaseState) -> dict:
        case_id, offer = state["case_id"], state["offer"]
        customer = state["facts"]["customer"]
        # Both calls are safe to repeat: booking is keyed by the case, disbursal by the loan.
        loan = await gateway.call(
            "loan-system",
            "book_loan",
            {
                "customer_id": customer["customer_id"],
                "product": product_of(state),
                "amount": offer["amount"],
                "annual_rate_pct": offer["annual_rate_pct"],
                "due_date": offer["due_date"],
            },
            case_id=case_id,
        )
        disbursal = await gateway.call(
            "core-banking",
            "disburse_loan",
            {
                "customer_id": customer["customer_id"],
                "account_no": customer["account_no"],
                "loan_id": loan["loan_id"],
                "amount": offer["amount"],
            },
            case_id=case_id,
        )
        approver = (state.get("review") or {}).get("officer") or STRAIGHT_THROUGH
        # The money has moved. A letter that cannot be written must not undo that.
        doc = await save_pdf(case_id, "sanction_letter", {**state, "loan": loan}, essential=False)
        await store.audit(
            case_id,
            "loan.disbursed",
            f"{inr(offer['amount'])} paid into {customer['account_no']} "
            f"(loan {loan['loan_id']}, reference {disbursal['reference']})",
            actor="journey",
            detail={"loan": loan, "disbursal": disbursal, "approved_by": approver},
        )
        if app_of(state).get("interactive"):
            first = (app_of(state).get("applicant") or {}).get("name", "").split(" ")[0]
            await email_applicant(
                state, doc, f"Your loan {loan['loan_id']} is sanctioned and paid",
                f"Dear {first},\n\n{inr(offer['amount'])} has been paid into your account "
                f"{customer['account_no']}. Your sanction letter is attached.\n\n"
                "This is a simulation: no real bank and no real money.\n",
            )  # fmt: skip
        return {
            "loan": loan,
            "disbursal": disbursal,
            "status": DISBURSED,
            "documents": [doc] if doc else [],
        }

    async def decline(state: CaseState) -> dict:
        review = state.get("review")
        if review:
            notice = f"Declined after review by {review['officer']}."
            if review.get("note"):
                notice += f" Note: {review['note']}"
            # The officer's note is for the bank. The applicant gets the outcome and the
            # way to contest it.
            told = (
                "A loan officer has looked at your application and we cannot offer this "
                "loan. You may ask for the decision to be reviewed."
            )
        else:
            # The applicant hears the reason, except where saying it would tip them off
            # (a watchlist match): the rule set then supplies neutral wording.
            stops = [
                r.get("customer_text") or r["text"]
                for r in state["decision"]["reasons"]
                if r["kind"] == "hard_stop"
            ]
            told = (
                "We cannot offer this loan. "
                + "; ".join(stops)
                + ". You may ask for a review by a person."
            )
            notice = f'The applicant is told: "{told}"'
        await note(state["case_id"], notice, "case.declined", told=told)
        return {"status": DECLINED, "notice": notice, "told": told}

    async def close(state: CaseState) -> dict:
        status = state.get("status", RUNNING)
        amount = state["offer"]["amount"] if status == DISBURSED else None
        await store.update_case(state["case_id"], status=status, amount=amount)
        await store.audit(
            state["case_id"],
            "case.closed",
            f"Case closed: {status.replace('_', ' ')}",
            actor="journey",
            detail={"status": status},
        )
        return {}

    # --- routing --------------------------------------------------------------

    def after_intake(state: CaseState) -> str:
        return "close" if state.get("status") == "consent_required" else "onboard"

    def after_kyc(state: CaseState) -> list[str]:
        if state.get("status") == "unknown_customer":
            return ["close"]
        return ["gather_bank", "gather_bureau", "gather_agri", "gather_business", "check_documents"]

    def after_decide(state: CaseState) -> str:
        return {"green": "offer", "amber": "request_documents", "decline": "decline"}[
            state["decision"]["lane"]
        ]

    def after_request(state: CaseState) -> str:
        return "await_documents" if state.get("awaiting") else "draft_memo"

    def after_documents(state: CaseState) -> str:
        return "kyc" if state.get("repull") or state.get("recheck") else "draft_memo"

    def after_review(state: CaseState) -> str:
        return "offer" if state["review"]["action"] == "approve" else "decline"

    def after_acceptance(state: CaseState) -> str:
        return "close" if state.get("status") == "offer_not_accepted" else "book_and_disburse"

    graph = StateGraph(CaseState)
    steps = {
        "intake": intake,
        "onboard": onboard,
        "kyc": kyc,
        "gather_bank": gather_bank,
        "gather_bureau": gather_bureau,
        "gather_agri": gather_agri,
        "gather_business": gather_business,
        "check_documents": check_documents,
        "tailor": tailor,
        "decide": decide_step,
        "request_documents": request_documents,
        "await_documents": await_documents,
        "draft_memo": draft_memo,
        "human_review": human_review,
        "offer": offer_step,
        "acceptance": acceptance,
        "book_and_disburse": book_and_disburse,
        "decline": decline,
        "close": close,
    }
    for name, step in steps.items():
        graph.add_node(name, step, retry_policy=retry)

    graph.add_edge(START, "intake")
    graph.add_conditional_edges("intake", after_intake, ["onboard", "close"])
    graph.add_edge("onboard", "kyc")
    graph.add_conditional_edges(
        "kyc",
        after_kyc,
        ["gather_bank", "gather_bureau", "gather_agri", "gather_business", "check_documents",
         "close"],
    )  # fmt: skip
    gathered = ["gather_bank", "gather_bureau", "gather_agri", "gather_business", "check_documents"]
    graph.add_edge(gathered, "tailor")
    graph.add_edge("tailor", "decide")
    graph.add_conditional_edges("decide", after_decide, ["offer", "request_documents", "decline"])
    graph.add_conditional_edges(
        "request_documents", after_request, ["await_documents", "draft_memo"]
    )
    graph.add_conditional_edges("await_documents", after_documents, ["kyc", "draft_memo"])
    graph.add_edge("draft_memo", "human_review")
    graph.add_conditional_edges("human_review", after_review, ["offer", "decline"])
    graph.add_edge("offer", "acceptance")
    graph.add_conditional_edges("acceptance", after_acceptance, ["book_and_disburse", "close"])
    graph.add_edge("book_and_disburse", "close")
    graph.add_edge("decline", "close")
    graph.add_edge("close", END)
    return graph.compile(checkpointer=checkpointer)
