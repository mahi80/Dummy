"""Shaping data for the console's pages. Pure functions: no I/O, easy to test."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

from agrisim.money import inr
from agrisim.stores.base import (
    DECLINED,
    DISBURSED,
    NEEDS_DOCUMENTS,
    NEEDS_REVIEW,
    OFFER_MADE,
    RUNNING,
)

IST = timezone(timedelta(hours=5, minutes=30), "IST")

# The four places a case can be, in the order the desk shows them.
# (key, name, colour). A colour in the console always means one of these.
COLUMNS = (
    ("in_flight", "In flight", "sky"),
    ("needs_you", "Needs you", "sun"),
    ("paid", "Paid out", "mint"),
    ("stopped", "Stopped", "rose"),
)

STATUS_TEXT = {
    RUNNING: "In flight",
    NEEDS_REVIEW: "Needs you",
    NEEDS_DOCUMENTS: "With the applicant: documents asked",
    OFFER_MADE: "With the applicant: offer open",
    DISBURSED: "Paid out",
    DECLINED: "Declined",
    "consent_required": "Stopped: consent missing",
    "offer_not_accepted": "Stopped: offer not accepted",
    "unknown_customer": "Stopped: customer not found",
    "failed": "Stopped on an error",
    "intake": "Still in the chat",
}

# What each scripted applicant is there to show.
PERSONA_NOTES = {
    "green": "Clean file, modest ask",
    "amber-ticket": "Asks above the collateral-free limit",
    "amber-thin-file": "No credit history, new to the bank",
    "amber-land-name": "Land is recorded in another name",
    "decline-watchlist": "Name is on a watchlist",
    "decline-write-off": "A loan was written off elsewhere",
    "rail-down": "The land record source is down",
    "amber-kyc-due": "KYC update is overdue",
    "green-capped": "Asks for more than the land supports",
}

STATION_NAMES = {
    "consent": "Consent",
    "kyc": "KYC",
    "data": "Data",
    "decision": "Decision",
    "review": "Underwriter",
    "offer": "Offer",
    "paid": "Paid",
}

CONSENT_TEXT = {
    "bank_data": "Bank data",
    "ckyc": "Central KYC record",
    "bureau": "Credit bureau report",
    "land_records": "Land records",
    "crop_registry": "Crop registry",
    "gst": "GST returns",
}

KIND_TEXT = {
    "case.opened": "Application",
    "consent.granted": "Consent",
    "tool.call": "Tool call",
    "tool.refused": "Tool call refused",
    "journey.step": "Step",
    "decision.made": "Decision",
    "document.stored": "Document",
    "review.requested": "Review asked",
    "review.submitted": "Review",
    "offer.accepted": "Offer accepted",
    "offer.not_accepted": "Offer not accepted",
    "loan.disbursed": "Money paid",
    "case.declined": "Declined",
    "case.closed": "Closed",
    "case.failed": "Error",
    "case.retried": "Retry",
    "documents.requested": "Documents asked",
    "documents.answered": "Applicant answered",
    "document.received": "Document received",
    "document.failed": "Document failed",
    "document.restored": "Document recreated",
    "offer.made": "Offer made",
    "chat.question": "Question",
    "chat.answer": "Answer",
}


# --- time ------------------------------------------------------------------------


def _parse(ts: str | datetime) -> datetime:
    moment = ts if isinstance(ts, datetime) else datetime.fromisoformat(ts)
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def when(ts: str | datetime | None) -> str:
    """'4 Dec 2026, 17:01' in Indian Standard Time."""
    if not ts:
        return ""
    local = _parse(ts).astimezone(IST)
    return f"{local.day} {local:%b %Y}, {local:%H:%M}"


def day(value: str | None) -> str:
    """'30 Jun 2027' from an ISO date."""
    if not value:
        return ""
    moment = datetime.fromisoformat(str(value)[:10])
    return f"{moment.day} {moment:%b %Y}"


def clock(ts: str | datetime | None) -> str:
    """'17:01:46' in Indian Standard Time."""
    return f"{_parse(ts).astimezone(IST):%H:%M:%S}" if ts else ""


def since(ts: str | datetime | None, now: datetime | None = None) -> str:
    """'under a minute', '4 min', '3 h', '2 days': how long since `ts`."""
    if not ts:
        return ""
    seconds = max(((now or datetime.now(UTC)) - _parse(ts)).total_seconds(), 0)
    if seconds < 45:
        return "under a minute"
    if seconds < 3600:
        return f"{max(round(seconds / 60), 1)} min"
    if seconds < 86400:
        return f"{round(seconds / 3600)} h"
    days = round(seconds / 86400)
    return f"{days} day{'s' if days != 1 else ''}"


def ago(ts: str | datetime | None, now: datetime | None = None) -> str:
    """'just now', '4 min ago', '3 h ago'."""
    if not ts:
        return ""
    span = since(ts, now)
    return "just now" if span == "under a minute" else f"{span} ago"


# --- cases -----------------------------------------------------------------------


def column_of(case: dict) -> str:
    status = case["status"]
    if status in (RUNNING, NEEDS_DOCUMENTS, OFFER_MADE):
        return "in_flight"  # still moving, even when it is the applicant's turn
    if status == NEEDS_REVIEW:
        return "needs_you"
    return "paid" if status == DISBURSED else "stopped"


def colour_of(case: dict) -> str:
    key = column_of(case)
    return next(colour for column, _, colour in COLUMNS if column == key)


def status_text(case: dict) -> str:
    text = STATUS_TEXT.get(case["status"], case["status"].replace("_", " "))
    if case["status"] == DISBURSED and case.get("lane") == "green":
        return "Paid out, straight through"
    if case["status"] == DISBURSED:
        return "Paid out after review"
    return text


def board(cases: list[dict]) -> list[dict]:
    """Cases grouped into the desk's four columns, newest first inside each."""
    cases = [case for case in cases if case["status"] != "intake"]
    columns = [
        {"key": key, "name": name, "colour": colour, "cases": []} for key, name, colour in COLUMNS
    ]
    by_key = {column["key"]: column for column in columns}
    for case in cases:
        by_key[column_of(case)]["cases"].append(case)
    return columns


def headline(cases: list[dict]) -> str:
    """One sentence on how much of the work needed nobody."""
    decided = [c for c in cases if c.get("lane")]
    if not decided:
        return "No application has been decided yet."
    straight = sum(1 for c in decided if c["lane"] == "green")
    waiting = sum(1 for c in cases if c["status"] == NEEDS_REVIEW)
    applicant = sum(1 for c in cases if c["status"] in (NEEDS_DOCUMENTS, OFFER_MADE))
    text = (
        f"{straight} of {len(decided)} decided "
        f"application{'s' if len(decided) != 1 else ''} went straight through."
    )
    if waiting:
        text += f" {waiting} {'are' if waiting != 1 else 'is'} waiting for an underwriter."
    if applicant:
        text += f" {applicant} {'are' if applicant != 1 else 'is'} waiting for the applicant."
    return text


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}{'' if n == 1 else 's'}"


def _short(text: str, limit: int = 26) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def stations(case: dict, trail: list[dict]) -> list[dict]:
    """Where the case is on its journey.

    Each station is {key, name, state, note, siding}. States: "done", "current"
    (the journey is working on it), "waiting" (a person must act), "stopped"
    (the journey ended here) and "ahead" (not reached).
    """
    by_kind: dict[str, dict] = {}
    steps: set[str] = set()
    sources = 0
    for record in trail:
        by_kind[record["kind"]] = record
        if record["kind"] == "journey.step":
            step = record["detail"].get("step")
            if step:
                steps.add(step)
            sources += step == "data"

    status, lane = case["status"], case.get("lane")
    decision = (by_kind.get("decision.made") or {}).get("detail", {}).get("decision") or {}
    review = (by_kind.get("review.submitted") or {}).get("detail") or {}
    offer = (by_kind.get("offer.accepted") or {}).get("detail", {}).get("offer") or {}
    loan = (by_kind.get("loan.disbursed") or {}).get("detail", {}).get("loan") or {}

    done = {
        "consent": "consent.granted" in by_kind,
        "kyc": "kyc" in steps,
        "data": "decision.made" in by_kind,
        "decision": "decision.made" in by_kind,
        "review": "review.submitted" in by_kind,
        "offer": "offer.accepted" in by_kind,
        "paid": "loan.disbursed" in by_kind,
    }
    notes = {
        "consent": "Data pulls agreed" if done["consent"] else "",
        "kyc": "Identity checked" if done["kyc"] else "",
        "data": (
            _count(len(decision["features"]["data_gaps"]), "source") + " missing"
            if decision.get("features", {}).get("data_gaps")
            else "All sources answered"
            if done["data"]
            else f"{sources} of 3 sources read"
            if sources
            else ""
        ),
        "decision": (
            f"{lane.capitalize()}, score {decision.get('score')}" if done["decision"] else ""
        ),
        "review": (
            ("Approved" if review.get("action") == "approve" else "Rejected")
            if done["review"]
            else "Waiting for you"
            if status == NEEDS_REVIEW
            else "Applicant to send papers"
            if status == NEEDS_DOCUMENTS
            else ""
        ),
        "offer": (
            f"{inr(offer.get('amount'))} at {offer.get('annual_rate_pct')}%"
            if done["offer"]
            else "Applicant to answer"
            if status == OFFER_MADE
            else ""
        ),
        "paid": loan.get("loan_id", "") if done["paid"] else "",
    }

    order = ["consent", "kyc", "data", "decision", "review", "offer", "paid"]
    uses_siding = lane == "amber"
    stopped_at = None
    if lane == "decline":
        stopped_at = "decision"
    elif review.get("action") == "reject":
        stopped_at = "review"

    result, journey_over = [], False
    for key in order:
        if key == "review" and not uses_siding:
            state = "unused"
        elif journey_over:
            state = "ahead"
        elif key == stopped_at:
            state, journey_over = "stopped", True
        elif done[key]:
            state = "done"
        else:
            journey_over = True
            if status == RUNNING:
                state = "current"
            elif (status in (NEEDS_REVIEW, NEEDS_DOCUMENTS) and key == "review") or (
                status == OFFER_MADE and key == "offer"
            ):
                state = "waiting"
            else:
                state = "stopped"
        result.append(
            {
                "key": key,
                "name": STATION_NAMES[key],
                "state": state,
                "note": _short(notes[key]),
                "siding": key == "review",
            }
        )
    return result


def quick_stations(case: dict) -> list[dict]:
    """Stations for a case at rest, worked out from its status alone.

    The desk shows many cases at once; this spares it reading every audit trail.
    A case that is running or failed needs `stations` and its trail instead.
    """
    status, lane = case["status"], case.get("lane")
    stop = {"consent_required": "consent", "unknown_customer": "kyc", "offer_not_accepted": "offer"}
    stopped_at = stop.get(status)
    if status == DECLINED:
        stopped_at = "decision" if lane == "decline" else "review"
    waiting_at = {NEEDS_REVIEW: "review", NEEDS_DOCUMENTS: "review", OFFER_MADE: "offer"}.get(
        status
    )

    result, over = [], False
    for key in ("consent", "kyc", "data", "decision", "review", "offer", "paid"):
        if key == "review" and lane != "amber":
            state = "unused"
        elif over:
            state = "ahead"
        elif key == stopped_at:
            state, over = "stopped", True
        elif key == waiting_at:
            state, over = "waiting", True
        else:
            state = "done"
        result.append(
            {
                "key": key,
                "name": STATION_NAMES[key],
                "state": state,
                "note": "",
                "siding": key == "review",
            }
        )
    return result


# --- what each source said ---------------------------------------------------------


def _yes_no(value: Any) -> str:
    return "n/a" if value is None else ("Yes" if value else "No")


def fact_groups(state: dict) -> list[dict]:
    """The facts behind a decision, grouped by the system that supplied them."""
    facts = state.get("facts") or {}
    features = (state.get("decision") or {}).get("features") or {}
    customer, account = facts.get("customer") or {}, facts.get("account")
    ckyc, screening = facts.get("ckyc"), facts.get("screening")
    bureau, land, crops = facts.get("bureau"), facts.get("land"), facts.get("crops")
    loans, per_acre = facts.get("loans"), facts.get("scale_of_finance")
    missing = "The source did not answer"
    groups: list[dict] = []

    if customer:
        kyc = customer.get("kyc") or {}
        address = customer.get("address") or {}
        rows = [
            ("Customer", f"{customer['name']}, {customer['customer_id']}"),
            ("Lives in", ", ".join(v for v in address.values() if v)),
            ("Customer since", f"{customer['customer_since']} "
                               f"({features.get('vintage_months', 'n/a')} months)"),
            ("KYC", f"{kyc.get('status')}, last updated {kyc.get('last_updated')}, "
                    f"risk {kyc.get('risk')}"),
            ("KYC update overdue", _yes_no(features.get("kyc_update_due"))),
        ]  # fmt: skip
        if account:
            rows += [
                ("Credits in 12 months", f"{inr(account['total_credits'])} in "
                                         f"{account['credit_count']} credits"),
                ("Months with credits", f"{account['months_with_credits']} of {account['months']}"),
                ("Inflow cover of the ask", f"{features.get('inflow_cover', 'n/a')} times"),
            ]  # fmt: skip
        else:
            rows.append(("Account history", missing))
        if loans is None:
            rows.append(("Loans with the bank", missing))
        elif not loans:
            rows.append(("Loans with the bank", "None"))
        else:
            for loan in loans:
                rows.append(
                    (
                        f"Loan {loan.get('loan_id', '')}".strip(),
                        f"{inr(loan.get('outstanding'))} outstanding, status "
                        f"{loan.get('status')}, worst delay {loan.get('max_dpd_12m', 0)} days",
                    )
                )
        groups.append({"source": "Core banking", "rows": rows, "gap": account is None})

    kyc_rows = []
    if ckyc:
        kyc_rows += [
            ("Central KYC record", f"{ckyc['name']}, {ckyc['ckyc_id']}"),
            ("Name match with the bank", f"{features.get('kyc_name_match', 'n/a')}"),
        ]
    else:
        kyc_rows.append(("Central KYC record", "No record found"))
    if screening:
        kyc_rows.append(
            (
                "Watchlists",
                (f"Match on {screening['matched_on']}" if screening["hit"] else "No match")
                + f" ({', '.join(screening['lists_checked'])})",
            )
        )
    else:
        kyc_rows.append(("Watchlists", missing))
    if customer:
        groups.append({"source": "KYC registry", "rows": kyc_rows, "gap": screening is None})

    if "bureau" in facts:
        if bureau is None:
            rows = [("Bureau report", missing)]
        elif not bureau.get("found", True):
            rows = [("Bureau report", "No credit history on file")]
        else:
            rows = [
                ("Score", str(bureau.get("score"))),
                ("Worst delay in 24 months", f"{bureau.get('max_dpd_24m')} days"),
                ("Written off in 24 months", _yes_no(bureau.get("written_off_24m"))),
                (
                    "Active loans elsewhere",
                    f"{bureau.get('active_loans')}, "
                    f"{inr(bureau.get('total_outstanding'))} outstanding",
                ),
                ("Enquiries in 6 months", str(bureau.get("enquiries_6m"))),
            ]
        groups.append({"source": "Credit bureau", "rows": rows, "gap": bureau is None})

    if "land" in facts:
        rows = []
        if land:
            rows += [
                ("Land owner on record", land["owner_name"]),
                ("Name match with the applicant", f"{features.get('land_name_match', 'n/a')}"),
                ("Land held", f"{land['total_area_acres']} acres in "
                              + _count(len(land["parcels"]), "parcel")),
                ("Encumbered", _yes_no(features.get("land_encumbered"))),
            ]  # fmt: skip
        else:
            rows.append(("Land record", missing if customer.get("farmer_id") else "No farmer ID"))
        if crops:
            rows.append(
                ("Crop sown", ", ".join(f"{c['crop']} on {c['area_acres']} acres" for c in crops))
            )
        elif crops is not None:
            rows.append(("Crop sown", "Nothing on record this season"))
        if per_acre:
            rows.append(
                ("Scale of finance", f"{inr(per_acre['rupees_per_acre'])} an acre for "
                                     f"{per_acre['crop']} in {per_acre['district']}")
            )  # fmt: skip
        rows.append(("Acres the loan can rest on", f"{features.get('verified_acres', 'n/a')}"))
        groups.append({"source": "Land and crop records", "rows": rows, "gap": land is None})
    return groups


def limit_lines(limit: dict | None) -> list[tuple[str, str]]:
    """The limit arithmetic, one line per step."""
    if not limit:
        return []
    if limit.get("lines"):
        return [(line["label"], inr(line["amount"])) for line in limit["lines"]]
    return [
        (
            f"Scale of finance {inr(limit['scale_of_finance'])} × "
            f"{limit['verified_acres']} verified acres",
            inr(limit["crop_component"]),
        ),
        ("Household needs", inr(limit["household_component"])),
        ("Farm upkeep", inr(limit["maintenance_component"])),
        ("Eligible limit, rounded down", inr(limit["eligible"])),
    ]


def audit_rows(trail: list[dict]) -> list[dict]:
    """Audit records with the labels and the pretty-printed detail the page shows."""
    return [
        record
        | {
            "kind_text": KIND_TEXT.get(record["kind"], record["kind"]),
            "time": clock(record["ts"]),
            "detail_text": json.dumps(record["detail"], indent=2, ensure_ascii=False),
        }
        for record in trail
    ]


def first_upper(text: str) -> str:
    """Capitalise the first letter and leave the rest alone ("central KYC registry")."""
    return text[:1].upper() + text[1:]


def initials(name: str) -> str:
    parts = [part for part in name.replace("@", " ").replace(".", " ").split() if part]
    return "".join(part[0] for part in parts[:2]).upper() or "?"


# --- rules in plain words ------------------------------------------------------------

_OPS = {
    "eq": "is",
    "ne": "is not",
    "gt": "is above",
    "gte": "is at least",
    "lt": "is below",
    "lte": "is at most",
    "in": "is one of",
}


def describe_condition(condition: dict | None, params: dict) -> str:
    """A rule's `when` clause as a sentence fragment."""
    if not condition:
        return "always"
    for joiner in ("all", "any"):
        if joiner in condition:
            word = " and " if joiner == "all" else " or "
            parts = [describe_condition(part, params) for part in condition[joiner]]
            return word.join(f"({part})" if (" and " in part or " or " in part) else part
                             for part in parts)  # fmt: skip
    if "not" in condition:
        return f"not ({describe_condition(condition['not'], params)})"
    fact, op = condition["fact"], condition["op"]
    if op == "missing":
        return f"{fact} has no value"
    if op == "present":
        return f"{fact} has a value"
    if "param" in condition:
        target = f"{condition['param']} ({json.dumps(params.get(condition['param']))})"
    else:
        target = json.dumps(condition.get("value"))
    return f"{fact} {_OPS.get(op, op)} {target}"


def describe_bin(row: dict) -> str:
    """One scorecard band: the test a value must pass to earn the points."""
    op = row.get("op")
    if op is None:
        return "anything else"
    if op == "missing":
        return "no value"
    return f"{_OPS.get(op, op)} {json.dumps(row.get('value'))}".removeprefix("is ")


# --- the applicant's conversation ------------------------------------------------------

_SOURCE_NAMES = {
    "customer-kyc": "the KYC registry",
    "core-banking": "the bank's own records",
    "loan-system": "the loan system",
    "credit-data": "the credit bureau",
    "agri-data": "the land and crop records",
}


def chat_thread(case: dict, state: dict, trail: list[dict], documents: list[dict]) -> list[dict]:
    """The case as a conversation with the applicant, rebuilt from the audit trail.

    Each message is {who: "bot" | "you", text, time, doc?}. Nothing is stored for
    the chat on its own: what the applicant sees is what the record says happened.
    """
    by_id = {doc["doc_id"]: doc for doc in documents}
    offer = state.get("offer") or (state.get("decision") or {}).get("offer") or {}
    messages: list[dict] = []
    slow: set[str] = set()

    def say(who: str, text: str, record: dict, doc_id: str | None = None) -> None:
        doc = by_id.get(doc_id) if doc_id else None
        messages.append({"who": who, "text": text, "time": clock(record["ts"]), "doc": doc})

    by_chat = bool((state.get("application") or case.get("application") or {}).get("applicant"))
    for record in trail:
        kind, detail = record["kind"], record["detail"]
        if kind == "chat.bot":
            say("bot", detail["text"], record)
        elif kind == "chat.user":
            say("you", detail["text"], record, detail.get("doc_id"))
        elif kind == "case.opened" and by_chat:
            continue
        elif kind == "consent.granted" and by_chat:
            continue
        elif kind == "documents.checked" and by_chat:
            checks = detail.get("checks") or []
            if checks:
                good = [c["label"] for c in checks if c["result"] == "passed"]
                bad = [c for c in checks if c["result"] == "failed"]
                unread = [c["label"] for c in checks if c["result"] == "unreadable"]
                parts = []
                if good:
                    parts.append("these match your application: " + ", ".join(good).lower())
                for c in bad:
                    wrong = [x["label"].lower() for x in c["checks"] if x["result"] == "failed"]
                    parts.append(f"{c['label'].lower()} does not: {', '.join(wrong)}")
                if unread:
                    parts.append(
                        "a loan officer will read " + ", ".join(unread).lower() + " by eye"
                    )
                say("bot", "I have checked your documents: " + "; ".join(parts) + ".", record)
        elif kind == "product.tailored" and by_chat:
            first = (detail.get("tailoring") or {}).get("choices") or []
            if first:
                say("bot", f"I have matched the repayments to your income. {first[0]['choice']}. "
                    f"{first[0]['why']}", record)  # fmt: skip
        elif kind == "case.opened":
            ask = detail["application"]
            say(
                "you",
                f"I would like a crop loan of {inr(ask['requested_amount'])} to grow "
                f"{ask.get('crop')} on {float(ask.get('acres') or 0):g} acres.",
                record,
            )
        elif kind == "consent.granted":
            say(
                "you",
                "I agree to the bank reading my KYC, credit bureau, land and crop records "
                "for this application.",
                record,
            )
            say("bot", "Thank you. I am reading your records now. It takes a few seconds.", record)
        elif kind == "tool.call" and detail.get("outage"):
            source = _SOURCE_NAMES.get(detail["server"], detail["server"])
            if detail.get("attempt", 1) < detail.get("attempts_allowed", 1):
                if source not in slow:
                    slow.add(source)
                    say("bot", f"I could not reach {source}. I am trying again.", record)
            else:
                say("bot", f"I still cannot reach {source}, so I will carry on without it.", record)
        elif kind == "decision.made":
            decision = detail["decision"]
            if decision["lane"] == "green":
                say("bot", "Your records are in order.", record)
            elif decision["lane"] == "amber":
                why = [r["text"] for r in decision["reasons"] if r["kind"] == "referral"]
                say(
                    "bot",
                    "I have your records, but I cannot approve this on my own, so a loan "
                    "officer will look at it. The reason: " + "; ".join(why).lower() + ".",
                    record,
                )
        elif kind == "documents.requested":
            wanted = detail["requests"]
            lines = [f"{r['label']}. {r['hint']}" for r in wanted]
            say(
                "bot",
                "It would help the loan officer if you could send "
                + ("this" if len(wanted) == 1 else "these")
                + ". If you do not have one, say so and I will pass the file on as it is.\n"
                + "\n".join(lines),
                record,
            )
        elif kind == "document.received":
            say(
                "you",
                record["summary"].split(" received")[0] + ", attached.",
                record,
                detail["doc_id"],
            )
        elif kind == "documents.answered":
            if detail.get("retry"):
                say("you", "Please read my records again.", record)
                say("bot", "Reading your records again now.", record)
            elif not any(detail["supplied"].values()):
                say("you", "I do not have those documents.", record)
        elif kind == "email.sent" and by_chat:
            say("bot", f"I have emailed this to {detail.get('to')}.", record)
        elif kind == "email.not_sent" and by_chat:
            continue  # the underwriter sees why on the case's record; the app has the document
        elif kind == "review.requested":
            say(
                "bot",
                "We are processing your loan request: a loan officer is reviewing it now. "
                "We will get back to you here as soon as they decide. You can sign out; "
                "sign in again any time to see the status of your application.",
                record,
            )
        elif kind == "review.submitted":
            if detail.get("action") == "approve":
                say("bot", "A loan officer has approved your application.", record)
        elif kind == "offer.made":
            terms = detail["offer"]
            how = (
                f"You pay {terms['terms_text']}, the first payment on {day(terms['first_due'])}."
                if terms.get("revolving")
                else f"You repay in {terms['installments']} {terms['repayment']} of "
                f"{inr(terms['installment'])}, the first on {day(terms['first_due'])}."
                if terms.get("installment")
                else f"You repay in one payment by {day(terms['due_date'])}."
            )
            say(
                "bot",
                f"Here is your offer: {inr(terms['amount'])} at {terms['annual_rate_pct']}% a "
                f"year. The processing fee is {inr(terms['processing_fee'])}, which makes the "
                f"yearly cost {terms['apr_pct']}% all in. {how} "
                + "".join(
                    f"{extra}. "
                    for extra in (
                        (terms.get("subvention") or {}).get("text"),
                        (terms.get("scheme") or {}).get("text"),
                        (terms.get("insurance") or {}).get("text"),
                    )
                    if extra
                )
                + "Please read the Key Fact Statement before you answer.",
                record,
                f"{case['case_id']}-kfs",
            )
        elif kind == "offer.accepted" and state.get("application", {}).get("interactive"):
            say("you", "I accept the offer.", record)
        elif kind == "offer.not_accepted":
            say("you", "No, thank you.", record)
            say(
                "bot",
                "That is fine. Nothing has been booked. You can apply again any time.",
                record,
            )
        elif kind == "loan.disbursed":
            account = str(detail["disbursal"].get("account_no", ""))[-4:]
            days = offer.get("cooling_off_days")
            text = (
                f"Done. {inr(detail['loan']['amount'])} has been paid into your account ending "
                f"{account}. Your loan account is {detail['loan']['loan_id']}."
            )
            if days:
                text += (
                    f" If you change your mind within {days} days, repay the amount with the "
                    "interest for those days and there is no penalty."
                )
            say("bot", text, record, f"{case['case_id']}-sanction_letter")
        elif kind == "case.declined":
            say("bot", state.get("told") or "We cannot offer this loan.", record)
        elif kind == "case.failed":
            say(
                "bot",
                "Something went wrong on our side and I have stopped. Nothing is lost: your "
                "application is saved where it got to.",
                record,
            )
        elif kind == "case.retried":
            say("bot", "Picking your application up again.", record)
        elif kind == "chat.question":
            say("you", detail["text"], record)
        elif kind == "chat.answer":
            say("bot", detail["text"], record)
    if case["status"] in ("consent_required", "unknown_customer") and state.get("notice"):
        messages.append({"who": "bot", "text": state["notice"], "time": "", "doc": None})
    return messages


# --- the underwriter's panels for products and the applicant's own inputs -------------------


def cibil(state: dict) -> dict | None:
    """The bureau report shaped for the page: score band, gauge position, accounts."""
    bureau = (state.get("facts") or {}).get("bureau")
    if bureau is None:
        return None
    if not bureau.get("found"):
        return {"found": False, "bureau": bureau.get("bureau", "Credit bureau")}
    score = bureau["score"]
    band = (
        ("Excellent", "mint") if score >= 750
        else ("Good", "mint") if score >= 700
        else ("Fair", "sun") if score >= 650
        else ("Poor", "rose")
    )  # fmt: skip
    accounts = []
    for account in bureau.get("accounts", []):
        cells = []
        for dpd in reversed(account.get("dpd_24m", [])):  # oldest first, left to right
            cells.append(
                {"dpd": dpd, "colour": "mint" if dpd == 0 else "sun" if dpd <= 30 else "rose"}
            )
        accounts.append(account | {"cells": cells})
    return {
        "found": True,
        "bureau": bureau.get("bureau", "Credit bureau"),
        "score": score,
        "band": band[0],
        "colour": band[1],
        # Position on a 300 to 900 scale, as a percentage for the gauge.
        "position": round((min(max(score, 300), 900) - 300) / 6),
        "report_id": bureau.get("report_id"),
        "active_loans": bureau.get("active_loans"),
        "outstanding": bureau.get("total_outstanding"),
        "max_dpd_24m": bureau.get("max_dpd_24m"),
        "written_off": bureau.get("written_off_24m"),
        "enquiries": bureau.get("enquiries", []),
        "enquiries_6m": bureau.get("enquiries_6m"),
        "accounts": accounts,
    }


def document_checks(state: dict) -> list[dict]:
    return ((state.get("facts") or {}).get("documents") or {}).get("checks") or []


def applicant_card(case: dict, state: dict) -> dict | None:
    """What a chat applicant typed, beside what the bank's records say."""
    app = state.get("application") or case.get("application") or {}
    typed = app.get("applicant")
    if not typed:
        return None
    customer = (state.get("facts") or {}).get("customer") or {}
    features = (state.get("decision") or {}).get("features") or {}
    rows = [
        ("Name", typed.get("name"), customer.get("name")),
        ("PAN", typed.get("pan"), customer.get("pan")),
        ("Mobile", typed.get("mobile"), customer.get("mobile")),
        ("District", typed.get("district"), (customer.get("address") or {}).get("district")),
    ]
    extra = [("Purpose", app.get("purpose"))]
    money = {"asset_price", "annual_turnover", "monthly_income", "monthly_sales"}
    for key, label in (("crop", "Crop"), ("acres", "Acres claimed"), ("asset_model", "Asset"),
                       ("asset_price", "Declared price"), ("business_name", "Business"),
                       ("business_activity", "Activity"), ("annual_turnover", "Declared turnover"),
                       ("monthly_income", "Monthly income"), ("monthly_sales", "Monthly sales"),
                       ("unit_kind", "Animals or birds"),
                       ("units", "Number declared")):  # fmt: skip
        if app.get(key) is not None:
            value = app[key]
            extra.append((label, inr(value) if key in money else
                          f"{value:g}" if isinstance(value, float) else value))  # fmt: skip
    return {
        "rows": rows,
        "extra": extra,
        "name_match": features.get("applicant_name_match"),
        "origin": customer.get("origin"),
        "customer_id": customer.get("customer_id"),
    }


def purpose(case: dict) -> str:
    """What the money is for, in a few words, whatever the product."""
    app = case.get("application") or {}
    if case.get("crop"):
        acres = f", {case['acres']:g} acres" if case.get("acres") else ""
        return f"for {case['crop']}{acres}"
    if app.get("asset_model"):
        return f"for a {app['asset_model']}"
    if app.get("unit_kind") and app.get("units"):
        return f"for {float(app['units']):g} {app['unit_kind']}"
    if app.get("business_name"):
        return f"for {app['business_name']}"
    return ""


def business(state: dict) -> dict | None:
    """GST and Udyam, as read from the registries, beside what the applicant declared."""
    facts = state.get("facts") or {}
    if "business" not in facts:
        return None
    gst = facts["business"].get("gst")
    udyam = facts["business"].get("udyam")
    features = (state.get("decision") or {}).get("features") or {}
    declared = features.get("declared_turnover")
    filings = []
    if gst:
        top = max((f["turnover"] for f in gst["filings"]), default=0) or 1
        filings = [
            {"period": f["period"], "turnover": f["turnover"], "on_time": f["filed_on_time"],
             "height": round(40 * f["turnover"] / top, 1)}
            for f in gst["filings"]
        ]  # fmt: skip
    ratio = features.get("gst_turnover_ratio")
    return {
        "gst": gst,
        "udyam": udyam,
        "declared": declared,
        "ratio": ratio,
        "ratio_colour": None if ratio is None else "mint" if ratio >= 0.75 else "sun",
        "filings": filings,
        "vintage": features.get("business_vintage_months"),
    }
