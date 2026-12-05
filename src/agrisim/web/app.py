"""The web console: FastAPI, Jinja templates and HTMX.

The console starts applications, shows each one moving along its journey, and
gives an underwriter the memo, the facts and the complete audit trail next to the
approve and reject buttons. It talks to the journey and the stores directly, and
reaches the bank's systems only the way the journey does: through the tool gateway.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import secrets
import uuid
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, RedirectResponse, Response
from fastapi.routing import APIRoute
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from markupsafe import Markup, escape
from starlette.middleware.sessions import SessionMiddleware

from agrisim import campaigns, demo_kit, early_warning, model_risk, portfolio, schemes
from agrisim.config import Settings
from agrisim.documents import dummy, ensure_policy_library, search_policy
from agrisim.documents.kinds import KINDS
from agrisim.documents.reading import differences, read_upload
from agrisim.guard import Guard
from agrisim.guard.pii import summary as pii_summary
from agrisim.guard.pii import vault_for
from agrisim.intake.flow import AGREE, DONE, GREETING, Intake, parse_dob
from agrisim.intake.flow import DISTRICTS as DISTRICT_OPTIONS
from agrisim.intake.model import IntakeModel
from agrisim.journey import paperwork
from agrisim.journey.runner import ReviewError
from agrisim.money import inr
from agrisim.platform import Platform, open_platform
from agrisim.stores.base import INTAKE, NEEDS_DOCUMENTS, NEEDS_REVIEW, OFFER_MADE, RUNNING
from agrisim.web import auth, view
from agrisim.world import make_application
from agrisim.world.generator import BASE_SCALE_OF_FINANCE

log = logging.getLogger("agrisim.web")

HERE = Path(__file__).parent
CASE_ID = re.compile(r"CASE-[0-9A-F]{8}")
CROPS = tuple(BASE_SCALE_OF_FINANCE)
PRODUCT = "crop-loan"  # the product the desk's assisted form starts
MEDIA_TYPES = {"pdf": "application/pdf", "png": "image/png", "jpg": "image/jpeg"}
# Below this similarity a policy passage is not treated as an answer to a question.
ANSWER_FLOOR = 0.18
BUS_DOWN = (
    "The service bus is not answering, so new applications cannot be started. "
    "Cases already here are safe, and this page will work again when the bus is back."
)

SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data:; object-src 'none'; "
        "base-uri 'self'; frame-ancestors 'none'; form-action 'self'"
    ),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
}


class NotFound(Exception):
    pass


def wants_json(request: Request) -> bool:
    """The Next.js front end calls every page and action under /api and reads JSON."""
    return request.url.path.startswith("/api/")


def _for_case(case: dict) -> dict:
    return case | {
        "status_text": view.status_text(case),
        "purpose": view.purpose(case),
        "colour": view.colour_of(case),
    }


def api_payload(name: str, context: dict) -> Any:
    """A page's template context as JSON, with the bits templates work out on the fly."""
    ctx = {k: v for k, v in context.items() if k not in ("settings", "request")}
    ctx["page"] = name.removesuffix(".html").lstrip("_")
    if isinstance(ctx.get("case"), dict):
        ctx["case"] = _for_case(ctx["case"])
    for key in ("cases", "mine", "rows"):
        if isinstance(ctx.get(key), list):
            ctx[key] = [_for_case(c) if isinstance(c, dict) and "status" in c else c
                        for c in ctx[key]]  # fmt: skip
    for column in ctx.get("columns") or []:
        column["cases"] = [_for_case(c) for c in column.get("cases", [])]
    state = ctx.get("state")
    if isinstance(state, dict) and state.get("memo"):
        ctx["memo_html"] = str(memo_html(state["memo"]))
    rule_set = ctx.get("rule_set")
    if isinstance(rule_set, dict):
        params = rule_set.get("params") or {}
        rule_set = dict(rule_set)
        for kind in ("hard_stops", "referrals"):
            rule_set[kind] = [r | {"when_text": view.describe_condition(r.get("when"), params)}
                              for r in rule_set.get(kind, [])]  # fmt: skip
        rule_set["pricing"] = [
            r | {"when_text": view.describe_condition(r["when"], params) if r.get("when")
                 else "anything else"} for r in rule_set.get("pricing", [])
        ]  # fmt: skip
        rule_set["scorecard"] = [
            f | {"bins": [b | {"test": view.describe_bin(b)} for b in f.get("bins", [])]}
            for f in rule_set.get("scorecard", [])
        ]
        ctx["rule_set"] = rule_set
    if "servers" in ctx:
        ctx["servers"] = {k: [jsonable_encoder(t) for t in v] for k, v in ctx["servers"].items()}
    return jsonable_encoder(ctx, custom_encoder={Path: str})


def memo_html(text: str) -> Markup:
    """Render the memo's small markdown subset (headings, bullets, paragraphs) safely."""
    parts: list[str] = []
    in_list = False
    for raw in text.splitlines():
        line = raw.strip()
        if in_list and not line.startswith("- "):
            parts.append("</ul>")
            in_list = False
        if not line:
            continue
        if line.startswith("## "):
            parts.append(f"<h3>{escape(line[3:])}</h3>")
        elif line.startswith("- "):
            if not in_list:
                parts.append("<ul>")
                in_list = True
            parts.append(f"<li>{escape(line[2:])}</li>")
        else:
            parts.append(f"<p>{escape(line)}</p>")
    if in_list:
        parts.append("</ul>")
    return Markup("\n".join(parts))


def create_web_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    templates = Jinja2Templates(directory=HERE / "templates")
    templates.env.filters.update(
        inr=inr,
        when=view.when,
        day=view.day,
        clock=view.clock,
        ago=view.ago,
        since=view.since,
        initials=view.initials,
        first_upper=view.first_upper,
    )
    templates.env.globals.update(
        memo_html=memo_html,
        status_text=view.status_text,
        describe_condition=view.describe_condition,
        describe_bin=view.describe_bin,
        purpose=view.purpose,
        consent_text=view.CONSENT_TEXT,
    )
    tasks: set[asyncio.Task] = set()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async with open_platform(settings) as platform:
            app.state.platform = platform
            app.state.intake_model = IntakeModel.from_spec(settings.llm)
            app.state.guard = Guard.from_spec(settings.llm)
            await _recover_interrupted(platform)
            log.info(
                "console ready: mode=%s sign-in=%s store=%s",
                settings.mode, settings.auth_mode, platform.store.backend,
            )  # fmt: skip
            try:
                yield
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)

    app = FastAPI(
        title="agriSimulation console",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    secure = bool(settings.public_url and settings.public_url.startswith("https://"))

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        if wants_json(request) and response.status_code in (302, 303, 307):
            # A redirect after an action: tell the front end where to go instead.
            return JSONResponse({"redirect": response.headers.get("location", "/")})
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        if not request.url.path.startswith("/static/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    # Added last so it wraps the middleware above: the session is ready before any handler.
    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.session_secret or secrets.token_urlsafe(32),
        session_cookie="agrisim_session",
        same_site="lax",
        https_only=secure,
        max_age=8 * 3600,
    )
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    app.include_router(auth.build_router(settings, templates))

    # --- plumbing --------------------------------------------------------------

    def platform_of(request: Request) -> Platform:
        return request.app.state.platform

    def spawn(coroutine: Any) -> None:
        """Run a journey in the background. Whatever happens to it is logged."""

        async def guarded() -> None:
            try:
                await coroutine
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("a background journey stopped unexpectedly")

        task = asyncio.create_task(guarded())
        tasks.add(task)
        task.add_done_callback(tasks.discard)

    async def render(
        request: Request, name: str, context: dict | None = None, status: int = 200
    ) -> Response:
        user = auth.require_user(request)
        cases = (context or {}).get("cases")
        if cases is None:
            cases = await platform_of(request).store.list_cases()
        role = auth.role_of(user)
        base = {
            "user": user,
            "csrf": auth.csrf_token(request),
            "waiting_count": sum(1 for case in cases if case["status"] == NEEDS_REVIEW),
            "is_underwriter": auth.can_review(settings, user),
            "role": role,
            "chat_model": request.app.state.intake_model is not None,
            "settings": settings,
            "path": request.url.path,
        }
        if wants_json(request):
            return JSONResponse(api_payload(name, base | (context or {})), status_code=status)
        return templates.TemplateResponse(request, name, base | (context or {}), status_code=status)

    def case_id_or_404(case_id: str) -> str:
        if not CASE_ID.fullmatch(case_id):
            raise NotFound
        return case_id

    @app.exception_handler(auth.NotSignedIn)
    async def on_not_signed_in(request: Request, exc: auth.NotSignedIn):
        if wants_json(request):
            return JSONResponse({"error": "not_signed_in"}, status_code=401)
        return auth.login_redirect(request)

    @app.exception_handler(auth.WrongRole)
    async def on_wrong_role(request: Request, exc: auth.WrongRole):
        user = auth.current_user(request) or {}
        home = "/apply" if auth.role_of(user) == auth.APPLICANT else "/"
        if wants_json(request):
            return JSONResponse({"error": "wrong_role", "redirect": home}, status_code=403)
        if request.headers.get("HX-Request"):
            return Response(status_code=200, headers={"HX-Redirect": home})
        return RedirectResponse(home, status_code=303)

    @app.exception_handler(auth.BadRequestToken)
    async def on_bad_token(request: Request, exc: auth.BadRequestToken):
        if wants_json(request):
            return JSONResponse({"error": "stale", "message": "Your session changed. Reload "
                                 "the page and try again."}, status_code=403)  # fmt: skip
        return templates.TemplateResponse(
            request,
            "message.html",
            {
                "title": "That page had gone stale",
                "body": "Your session changed since the page loaded. Go back, reload and "
                "try again.",
            },
            status_code=403,
        )

    @app.exception_handler(NotFound)
    async def on_not_found(request: Request, exc: NotFound):
        if wants_json(request):
            return JSONResponse({"error": "not_found"}, status_code=404)
        return templates.TemplateResponse(
            request,
            "message.html",
            {"title": "Nothing here", "body": "That case or document does not exist."},
            status_code=404,
        )

    @app.exception_handler(Exception)
    async def on_unexpected(request: Request, exc: Exception):
        """Anything not handled elsewhere: log it under a reference, show a plain page."""
        reference = uuid.uuid4().hex[:8].upper()
        log.error("unexpected error %s on %s %s", reference, request.method, request.url.path,
                  exc_info=exc)  # fmt: skip
        if wants_json(request):
            return JSONResponse({"error": "server", "reference": reference}, status_code=500)
        if request.headers.get("HX-Request"):
            # A fragment request: leave the page as it is. The page shows its own notice.
            return Response(f"Error {reference}", status_code=500, media_type="text/plain")
        return templates.TemplateResponse(
            request,
            "message.html",
            {
                "title": "Something went wrong on our side",
                "body": "The page could not be put together. Nothing was lost: cases are "
                "saved at their last completed step. If it keeps happening, quote reference "
                f"{reference}.",
            },
            status_code=500,
        )

    @app.get("/healthz")
    async def healthz():
        return {"status": "ok"}

    async def customers_or_none(request: Request) -> list[dict] | None:
        """The synthetic customers, or None when the bus cannot be reached."""
        try:
            return await platform_of(request).sim.customers()
        except Exception:
            log.warning("the service bus is not answering")
            return None

    def read_application(form: Any, customers: list[dict]) -> tuple[dict, dict | None, str | None]:
        """Check a typed application. Returns (what was entered, the application, a problem)."""
        entered = {
            "customer_id": str(form.get("customer_id") or ""),
            "crop": str(form.get("crop") or ""),
            "acres": str(form.get("acres") or ""),
            "requested_amount": str(form.get("requested_amount") or ""),
        }
        try:
            acres = float(entered["acres"])
            amount = int(float(entered["requested_amount"]))
        except ValueError:
            return entered, None, "Enter the acres and the amount as numbers."
        if entered["customer_id"] not in {c["customer_id"] for c in customers}:
            return entered, None, "Choose a customer."
        if entered["crop"] not in CROPS:
            return entered, None, "Choose a crop."
        if not 0 < acres <= 100:
            return entered, None, "Acres must be between 0 and 100."
        if not 1_000 <= amount <= 5_000_000:
            return entered, None, "The amount must be between ₹1,000 and ₹50,00,000."
        return (
            entered,
            make_application(entered["customer_id"], amount, entered["crop"], acres),
            None,
        )

    # --- desk ------------------------------------------------------------------

    async def cases_with_stations(request: Request) -> list[dict]:
        store = platform_of(request).store
        cases = [case for case in await store.list_cases() if case["status"] != INTAKE]
        for case in cases:
            if case["status"] in (RUNNING, "failed"):
                # Only a moving or broken case needs its trail to place it on the line.
                case["stations"] = view.stations(case, await store.audit_trail(case["case_id"]))
            else:
                case["stations"] = view.quick_stations(case)
        return cases

    async def desk_context(request: Request, **extra: Any) -> dict:
        cases = await cases_with_stations(request)
        customers = await customers_or_none(request)
        bus_down = customers is None
        customers = customers or []
        scripted = [c | {"note": view.PERSONA_NOTES.get(c["persona"], "")}
                    for c in customers if c["persona"]]  # fmt: skip
        return {
            "bus_down": bus_down,
            "cases": cases,
            "columns": view.board(cases),
            "headline": view.headline(cases),
            "busy": any(case["status"] == RUNNING for case in cases),
            "scripted": scripted,
            "others": [c for c in customers if not c["persona"]],
            "crops": CROPS,
            "form": {"customer_id": "", "crop": "wheat", "acres": "", "requested_amount": ""},
        } | extra

    @app.get("/")
    async def desk(request: Request):
        user = auth.require_user(request)
        if auth.role_of(user) == auth.APPLICANT:
            return RedirectResponse("/apply", status_code=303)
        auth.require_underwriter(request)
        return await render(request, "desk.html", await desk_context(request))

    @app.get("/partials/board")
    async def board_partial(request: Request):
        auth.require_underwriter(request)
        cases = await cases_with_stations(request)
        context = {
            "cases": cases,
            "columns": view.board(cases),
            "headline": view.headline(cases),
            "busy": any(case["status"] == RUNNING for case in cases),
        }
        return await render(request, "_board.html", context)

    @app.get("/partials/application")
    async def application_partial(request: Request, customer_id: str = ""):
        """Fill the form with a plausible ask for the chosen customer."""
        auth.require_underwriter(request)
        form = {"customer_id": customer_id, "crop": "wheat", "acres": "", "requested_amount": ""}
        if re.fullmatch(r"CUST-\d{4}", customer_id):
            try:
                suggested = await platform_of(request).sim.application_for(customer_id)
                form |= {key: suggested[key] for key in ("crop", "acres", "requested_amount")}
            except Exception:
                pass  # leave the fields empty; the person can still type
        return await render(request, "_application_fields.html", {"form": form, "crops": CROPS})

    async def start_case(
        request: Request, application: dict, persona: str | None, customers: list[dict]
    ) -> str:
        platform, user = platform_of(request), auth.require_user(request)
        known = {c["customer_id"]: c for c in customers}.get(application["customer_id"], {})
        case_id = await platform.runner.open_case(
            application,
            persona=persona,
            created_by=user["id"],
            customer_name=known.get("name"),
            district=known.get("district"),
        )
        spawn(platform.runner.run(case_id))
        return case_id

    @app.post("/cases")
    async def create_case(request: Request):
        auth.require_underwriter(request)
        await auth.check_csrf(request)
        platform = platform_of(request)
        form = await request.form()
        persona = str(form.get("persona") or "")
        customers = await customers_or_none(request)
        if customers is None:
            context = await desk_context(request, problem=BUS_DOWN)
            return await render(request, "desk.html", context, status=503)

        if persona:
            applications = await platform.sim.persona_applications()
            if persona not in applications:
                raise NotFound
            application = applications[persona]
        else:
            entered, application, problem = read_application(form, customers)
            if problem or application is None:
                context = await desk_context(request, form=entered, problem=problem)
                return await render(request, "desk.html", context, status=422)
            if not form.get("consent"):
                application["consents"] = dict.fromkeys(application["consents"], False)
            application["accepts_offer"] = bool(form.get("accepts_offer"))
        case_id = await start_case(request, application, persona or None, customers)
        return RedirectResponse(f"/cases/{case_id}", status_code=303)

    @app.post("/cases/batch")
    async def create_batch(request: Request):
        """Start all nine scripted applications at once."""
        auth.require_underwriter(request)
        await auth.check_csrf(request)
        platform = platform_of(request)
        customers = await customers_or_none(request)
        if customers is None:
            context = await desk_context(request, problem=BUS_DOWN)
            return await render(request, "desk.html", context, status=503)
        for persona, application in (await platform.sim.persona_applications()).items():
            await start_case(request, application, persona, customers)
        return RedirectResponse("/", status_code=303)

    # --- one case ----------------------------------------------------------------

    async def product_name(platform: Platform, product: str) -> str:
        try:
            rule_set = await platform.rules.active(product)
        except Exception:
            return product.replace("-", " ")
        return (rule_set.get("offering") or {}).get("name") or product.replace("-", " ")

    async def case_context(request: Request, case_id: str, **extra: Any) -> dict:
        platform, user = platform_of(request), auth.require_user(request)
        store = platform.store
        case = await store.get_case(case_id_or_404(case_id))
        if case is None:
            raise NotFound
        trail = await store.audit_trail(case_id)
        state = await platform.runner.state(case_id)
        decision = state.get("decision")
        # "Needs review" with no pause to answer means the two were read a moment
        # apart, so the page keeps asking instead of resting without its decision form.
        resting = case["status"] != RUNNING and not (
            case["status"] == NEEDS_REVIEW and not state["waiting"]
        )
        bus_records: list[dict] | None = None
        if resting:
            try:
                bus_records = await platform.sim.bus_audit(case_id)
            except Exception:
                bus_records = None  # the bus is unreachable; the page says so

        limit = (decision or {}).get("limit")
        requested = float(case["requested_amount"])
        proposed = ((decision or {}).get("offer") or {}).get("amount")
        documents = [
            doc
            | {
                "missing": not platform.files.exists(doc["path"]),
                "from_applicant": doc["kind"] == paperwork.UPLOAD,
                "can_restore": doc["kind"] in paperwork.GENERATED,
            }
            for doc in await store.list_documents(case_id=case_id)
        ]
        return {
            "case": case,
            "colour": view.colour_of(case),
            "stations": view.stations(case, trail),
            "trail": view.audit_rows(trail),
            "check": await store.verify_audit(case_id),
            "state": state,
            "decision": decision,
            "facts": view.fact_groups(state),
            "limit_lines": view.limit_lines(limit),
            "cibil": view.cibil(state),
            "business": view.business(state),
            "doc_checks": view.document_checks(state),
            "tailoring": state.get("tailoring"),
            "applicant": view.applicant_card(case, state),
            "product_name": await product_name(platform, case.get("product") or PRODUCT),
            "documents": documents,
            "requests": state.get("requests") or [],
            "supplied": state.get("supplied") or {},
            "with_applicant": case["status"] in (NEEDS_DOCUMENTS, OFFER_MADE),
            "bus_records": bus_records,
            "resting": resting,
            "waiting": state["waiting"] and case["status"] == NEEDS_REVIEW,
            "can_review": auth.can_review(settings, user),
            "review_max": int(min(requested, limit["eligible"]) if limit else requested),
            "review_default": int(proposed) if proposed else "",
        } | extra

    @app.get("/cases/{case_id}")
    async def case_page(request: Request, case_id: str):
        auth.require_underwriter(request)
        return await render(request, "case.html", await case_context(request, case_id))

    @app.get("/cases/{case_id}/live")
    async def case_live(request: Request, case_id: str):
        auth.require_underwriter(request)
        return await render(request, "_case_live.html", await case_context(request, case_id))

    @app.post("/cases/{case_id}/review")
    async def review_case(request: Request, case_id: str):
        user = auth.require_underwriter(request)
        await auth.check_csrf(request)
        platform = platform_of(request)
        form = await request.form()
        note = str(form.get("note") or "")[:2000]
        problem = None
        if not auth.can_review(settings, user):
            problem = "You are signed in as a viewer. Only underwriters can decide a case."
        else:
            try:
                raw = str(form.get("amount") or "").replace(",", "").strip()
                amount = float(raw) if raw else None
                answer = await platform.runner.prepare_review(
                    case_id_or_404(case_id),
                    action=str(form.get("action") or ""),
                    officer=user["id"],
                    amount=amount,
                    note=note,
                )
                spawn(platform.runner.resume(case_id, answer))
            except ValueError as exc:  # ReviewError is one; so is a non-numeric amount
                problem = (
                    str(exc) if isinstance(exc, ReviewError) else "Enter the amount in rupees."
                )
        context = await case_context(request, case_id, problem=problem, note=note)
        # HTMX swaps only successful responses, so the problem travels in a 200.
        return await render(request, "_case_live.html", context)

    @app.post("/cases/{case_id}/retry")
    async def retry_case(request: Request, case_id: str):
        auth.require_underwriter(request)
        await auth.check_csrf(request)
        platform = platform_of(request)
        if await platform.store.move_case(case_id_or_404(case_id), "failed", RUNNING):
            spawn(platform.runner.retry(case_id))
        return await render(request, "_case_live.html", await case_context(request, case_id))

    @app.get("/cases/{case_id}/audit.json")
    async def audit_export(request: Request, case_id: str):
        """The complete audit trail and the result of checking its hash chain."""
        auth.require_underwriter(request)
        store = platform_of(request).store
        case = await store.get_case(case_id_or_404(case_id))
        if case is None:
            raise NotFound
        body = {
            "case": case,
            "verification": await store.verify_audit(case_id),
            "records": await store.audit_trail(case_id),
        }
        return Response(
            json.dumps(body, indent=2, ensure_ascii=False, default=str),
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="{case_id}-audit.json"'},
        )

    async def document_or_404(request: Request, doc_id: str) -> dict:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", doc_id):
            raise NotFound
        doc = await platform_of(request).store.get_document(doc_id)
        if doc is None:
            raise NotFound
        return doc

    @app.get("/documents/{doc_id}")
    async def document(request: Request, doc_id: str):
        user = auth.require_user(request)
        platform = platform_of(request)
        doc = await document_or_404(request, doc_id)
        if auth.role_of(user) == auth.APPLICANT:
            case = await platform.store.get_case(doc["case_id"]) if doc["case_id"] else None
            if case is None or case["created_by"] != user["id"] or doc["kind"] == "credit_memo":
                raise NotFound
        try:
            data = platform.files.read(doc["path"])
        except OSError:
            # The record and its checksum are in the database; the file is not on disk.
            body = (
                "This file was sent by the applicant and is no longer on disk. Only they "
                "have the original, so they need to send it again."
                if doc["kind"] == paperwork.UPLOAD
                else "The database still has this document's record and checksum, but its file "
                "is no longer on disk. Open the case and choose “Create it again” to rebuild "
                "it from the case. On a host without a persistent disk, files last only "
                "until the next restart."
            )
            return templates.TemplateResponse(
                request,
                "message.html",
                {"title": "The file is no longer on disk", "body": body},
                status_code=410,
            )
        extension = Path(doc["path"]).suffix.lstrip(".").lower()
        return Response(
            data,
            media_type=MEDIA_TYPES.get(extension, "application/octet-stream"),
            headers={"Content-Disposition": f'inline; filename="{Path(doc["path"]).name}"'},
        )

    @app.post("/documents/{doc_id}/restore")
    async def restore_document(request: Request, doc_id: str):
        """Rebuild a generated PDF whose file has gone, from the case's saved state."""
        user = auth.require_underwriter(request)
        await auth.check_csrf(request)
        platform = platform_of(request)
        doc = await document_or_404(request, doc_id)
        if doc["case_id"] is None:
            # A policy document: the library knows how to write itself out again.
            await ensure_policy_library(platform.store, platform.files, platform.embedder)
            return RedirectResponse("/policy", status_code=303)
        problem = None
        try:
            state = await platform.runner.state(doc["case_id"])
            await paperwork.restore(platform.store, platform.files, doc, state, actor=user["id"])
        except paperwork.CannotRebuild as exc:
            problem = f"That document cannot be recreated: {exc}."
        except OSError as exc:
            problem = f"The file could not be written: {exc}."
        context = await case_context(request, doc["case_id"], problem=problem)
        return await render(request, "_case_live.html", context)

    # --- the applicant's side: the chat ----------------------------------------------------

    async def own_case(request: Request, case_id: str, *, write: bool = False) -> dict:
        """The case, if this person may see it: its applicant, or (read-only) an underwriter."""
        user = auth.require_user(request)
        case = await platform_of(request).store.get_case(case_id_or_404(case_id))
        if case is None:
            raise NotFound
        if auth.role_of(user) == auth.APPLICANT:
            if case["created_by"] != user["id"]:
                raise NotFound
        elif write:
            raise auth.WrongRole
        return case

    async def intake_for(request: Request) -> Intake:
        return Intake(await platform_of(request).rules.products(), request.app.state.intake_model)

    async def bot_says(request: Request, case_id: str, text: str, *, phrase: bool = True) -> None:
        model = request.app.state.intake_model
        if phrase and model is not None:
            case = await platform_of(request).store.get_case(case_id) or {}
            text = await model.phrase(text, known=draft_of(case).get("answers"))
        await platform_of(request).store.audit(
            case_id, "chat.bot", "The assistant said", actor="assistant", detail={"text": text}
        )

    async def applicant_says(request: Request, case_id: str, text: str, **detail: Any) -> None:
        user = auth.require_user(request)
        await platform_of(request).store.audit(
            case_id, "chat.user", "The applicant said", actor=f"applicant:{user['id']}",
            detail={"text": text, **detail},
        )  # fmt: skip

    def draft_of(case: dict) -> dict:
        draft = (case.get("application") or {}).get("draft") or {}
        draft.setdefault("answers", {})
        draft.setdefault("uploads", {})
        return draft

    async def save_draft(request: Request, case_id: str, draft: dict) -> None:
        await platform_of(request).store.update_case(case_id, application={"draft": draft})

    async def history_of(request: Request, case_id: str) -> list[tuple[str, str]]:
        trail = await platform_of(request).store.audit_trail(case_id)
        return [
            ("applicant" if r["kind"] == "chat.user" else "assistant", r["detail"].get("text", ""))
            for r in trail
            if r["kind"] in ("chat.user", "chat.bot")
        ]

    async def chat_context(request: Request, case_id: str, **extra: Any) -> dict:
        platform = platform_of(request)
        store = platform.store
        user = auth.require_user(request)
        case = await own_case(request, case_id)
        trail = await store.audit_trail(case_id)
        state = await platform.runner.state(case_id)
        documents = await store.list_documents(case_id=case_id)
        status = case["status"]
        waiting_on = state["waiting_on"]
        context: dict[str, Any] = {
            "case": case,
            "state": state,
            "thread": view.chat_thread(case, state, trail, documents),
            "stations": view.stations(case, trail) if status != INTAKE else [],
            "read_only": auth.role_of(user) != auth.APPLICANT,
            # What the applicant can do now. A form shows only when the status and the
            # pause agree. If the two are read a moment apart and disagree, the page
            # says it is working and asks again, instead of coming to rest with no form.
            "step": (
                "intake"
                if status == INTAKE
                else "documents"
                if status == NEEDS_DOCUMENTS and waiting_on == "documents"
                else "offer"
                if status == OFFER_MADE and waiting_on == "offer"
                else "failed"
                if status == "failed"
                else "working"
                if status in (RUNNING, NEEDS_DOCUMENTS, OFFER_MADE)
                else "officer"
                if status == NEEDS_REVIEW
                else "done"
            ),  # fmt: skip
            "requests": state.get("requests") or [],
            "can_retry_sources": bool(
                (state.get("decision") or {}).get("features", {}).get("data_gaps")
            ),  # fmt: skip
            "offer": state.get("offer"),
            "tailoring": state.get("tailoring"),
            "product_name": await product_name(platform, case.get("product") or PRODUCT),
            "kinds": KINDS,
        }
        if status == INTAKE:
            intake = await intake_for(request)
            draft = draft_of(case)
            context["question"] = intake.question(draft)
            context["summary"] = intake.summary(draft)
            context["editable"] = intake.editable(draft)
            context["differences"] = [d for found in (draft.get("differences") or {}).values()
                                      for d in found]  # fmt: skip
        return context | extra

    @app.get("/apply")
    async def apply_home(request: Request):
        """The applicant's own applications, and the way to start one."""
        user = auth.require_applicant(request)
        mine = [c for c in await platform_of(request).store.list_cases()
                if c["created_by"] == user["id"]]  # fmt: skip
        names = {}
        for case in mine:
            if case.get("product") and case["product"] not in names:
                names[case["product"]] = await product_name(platform_of(request), case["product"])
        catalogue = [
            {"product": rs["product"], **(rs.get("offering") or {})}
            for rs in await platform_of(request).rules.products()
            if rs.get("offering")
        ]
        return await render(
            request, "apply.html", {"mine": mine, "names": names, "catalogue": catalogue}
        )

    # --- pre-approved offers ---------------------------------------------------------

    async def campaign_run(request: Request, fresh: bool = False) -> dict:
        """The latest campaign run; one is made when there is none (or on request)."""
        cached = getattr(request.app.state, "campaign", None)
        if cached is None or fresh:
            cached = await campaigns.run(platform_of(request).sim)
            request.app.state.campaign = cached
        return cached

    async def offer_for(request: Request, pan: str, dob_text: str) -> dict | None:
        born = parse_dob(dob_text or "")
        if born is None:
            return None
        try:
            return campaigns.match(await campaign_run(request), pan, born.isoformat())
        except Exception:
            return None  # the bus is down: no offer can be shown, the chat still works

    @app.post("/pre-approved/check")
    async def preapproved_check(request: Request):
        """An applicant asks whether the bank has an offer waiting for them."""
        auth.require_applicant(request)
        await auth.check_csrf(request)
        form = await request.form()
        offer = await offer_for(request, str(form.get("pan") or ""), str(form.get("dob") or ""))
        if offer is None:
            return {"found": False, "message": (
                "There is no pre-approved offer for that PAN and date of birth. Offers go to "
                "people who already bank with us. You can still apply: it takes about five "
                "minutes.")}  # fmt: skip
        return {"found": True, "offer": {k: offer[k] for k in (
            "offer_id", "name", "product", "product_name", "purpose", "amount",
            "valid_until", "reasons")}}  # fmt: skip

    @app.get("/campaigns/pre-approval")
    async def preapproval_page(request: Request, fresh: int = 0):
        auth.require_underwriter(request)
        try:
            run = await campaign_run(request, fresh=bool(fresh))
        except Exception as exc:
            return {"problem": f"The campaign could not read core banking: {exc}", "offers": []}
        cases = await platform_of(request).store.list_cases(limit=1000)
        taken = {}
        for case in cases:
            app_ = case.get("application") or {}
            pre = app_.get("preapproval") or (app_.get("draft") or {}).get("preapproval") or {}
            if pre.get("offer_id"):
                taken[pre["offer_id"]] = {"case_id": case["case_id"], "status": case["status"]}
        offers = [o | {"taken": taken.get(o["offer_id"])} for o in run["offers"]]
        return run | {"offers": offers, "taken_up": len(taken)}

    # --- the book, and watching it ------------------------------------------------------

    @app.get("/portfolio")
    async def portfolio_page(request: Request):
        auth.require_underwriter(request)
        platform = platform_of(request)
        cases = await platform.store.list_cases(limit=1000)
        try:
            run = await preapproval_page(request)
        except Exception:
            run = None
        customers = await customers_or_none(request)
        return portfolio.summarise(cases, campaign=run, customers=customers)

    @app.get("/early-warning")
    async def early_warning_page(request: Request):
        """Scan every loan paid out (a few calls each, run side by side) and show the result."""
        auth.require_underwriter(request)
        platform = platform_of(request)
        try:
            return await early_warning.scan(platform.store, platform.sim)
        except Exception as exc:
            return {"problem": f"The scan could not reach the service bus: {exc}", "rows": [],
                    "loans": 0, "high": 0, "watch": 0}  # fmt: skip

    # --- schemes: product variants ------------------------------------------------------

    async def schemes_context(request: Request, problem: str | None = None) -> dict:
        platform = platform_of(request)
        rule_sets = await platform.rules.products()
        existing = await platform.store.list_schemes()
        suggestions: list[dict] = []
        try:
            world_rain = await rainfall_by_district(request)
            book = portfolio.summarise(await platform.store.list_cases(limit=1000),
                                       campaign=await preapproval_page(request))  # fmt: skip
            suggestions = schemes.suggest(rainfall=world_rain, portfolio=book,
                                          campaign=await preapproval_page(request),
                                          existing=existing)  # fmt: skip
        except Exception as exc:
            log.warning("no scheme suggestions: %s", exc)
        return {
            "schemes": [schemes.describe(s) for s in existing],
            "suggestions": [x | {"summary": schemes.summary(x)} for x in suggestions],
            "products": schemes.as_options(rule_sets),
            "districts": [d for d, _ in DISTRICT_OPTIONS],
            "me": auth.require_user(request)["id"],
            "limits": {"max_rate_discount": schemes.MAX_RATE_DISCOUNT},
            "problem": problem,
        }

    async def rainfall_by_district(request: Request) -> list[dict]:
        sim = platform_of(request).sim
        out = []
        for district, _ in DISTRICT_OPTIONS:
            try:
                out.append(await sim.call(early_warning.CONSUMER, f"/agri/v1/weather/{district}",
                                          correlation_id="SCHEMES"))  # fmt: skip
            except Exception:
                continue
        return out

    @app.get("/schemes")
    async def schemes_page(request: Request):
        auth.require_underwriter(request)
        return await schemes_context(request)

    @app.post("/schemes")
    async def schemes_create(request: Request):
        """Draft a scheme: typed by a person, or taken from a suggestion."""
        user = auth.require_underwriter(request)
        await auth.check_csrf(request)
        platform = platform_of(request)
        form = await request.form()
        rule_sets = schemes.base_products(await platform.rules.products())
        try:
            if form.get("suggestion"):
                ctx = await schemes_context(request)
                pick = next((x for x in ctx["suggestions"] if x["name"] == form.get("suggestion")),
                            None)  # fmt: skip
                if pick is None:
                    raise schemes.SchemeError("That suggestion is no longer open.")
                why = await schemes.word(platform.drafter, pick) or pick["why"]
                spec = {k: pick[k] for k in ("name", "base_product", "targets", "changes",
                                             "valid_days")} | {
                    "why": why, "facts": pick["facts"]}  # fmt: skip
                scheme = schemes.new(spec, by=user["id"], source="suggested from data")
            else:
                data = {
                    k: form.get(k)
                    for k in (
                        "name",
                        "base_product",
                        "why",
                        "rate_discount_pct",
                        "processing_fee_pct",
                        "valid_days",
                        "crops",
                        "insurance_required",
                    )
                }
                data["districts"] = form.getlist("districts")
                spec = schemes.clean(data, rule_sets, [d for d, _ in DISTRICT_OPTIONS])
                scheme = schemes.new(spec, by=user["id"])
        except schemes.SchemeError as exc:
            return await schemes_context(request, problem=str(exc))
        await platform.store.save_scheme(scheme)
        return await schemes_context(request)

    @app.post("/schemes/{scheme_id}/{action}")
    async def schemes_act(request: Request, scheme_id: str, action: str):
        user = auth.require_underwriter(request)
        await auth.check_csrf(request)
        store = platform_of(request).store
        scheme = next((s for s in await store.list_schemes() if s["scheme_id"] == scheme_id),
                      None)  # fmt: skip
        if scheme is None or action not in ("approve", "retire"):
            raise NotFound
        try:
            changed = (schemes.approve(scheme, user["id"], date.today()) if action == "approve"
                       else schemes.retire(scheme, user["id"], date.today()))  # fmt: skip
        except schemes.SchemeError as exc:
            return await schemes_context(request, problem=str(exc))
        await store.save_scheme(changed)
        return await schemes_context(request)

    # --- model risk: fairness and how the rules perform -----------------------------------

    @app.get("/model-risk")
    async def model_risk_page(request: Request):
        auth.require_underwriter(request)
        store = platform_of(request).store
        cases = [c for c in await store.list_cases(limit=1000) if c.get("lane")]
        trails = {c["case_id"]: await store.audit_trail(c["case_id"]) for c in cases}
        return model_risk.review(cases, trails)

    @app.post("/apply/new")
    async def apply_new(request: Request):
        user = auth.require_applicant(request)
        await auth.check_csrf(request)
        case_id = await platform_of(request).runner.open_draft(
            created_by=user["id"], customer_name=user["name"]
        )
        intake = await intake_for(request)
        draft: dict = {"answers": {}, "uploads": {}}
        if user.get("email"):
            # Signed in with Google: the documents go to that address, so it is not asked.
            draft["answers"]["email"] = user["email"]
        # What the applicant already said, for example to the voice assistant ("3 lakh for
        # my kirana shop"), is kept now and shown in the form; it is not asked again.
        form = await request.form()
        noted = []
        guard: Guard = request.app.state.guard
        for key in ("sector", "purpose", "amount"):
            said = re.sub(r"\s+", " ", str(form.get(key) or "")).strip()[:300]
            if said and not (await guard.screen(said)).ok:
                continue  # never kept: the guardrails refuse it, as they would in the chat
            if (
                said
                and key == "purpose"
                and not (await guard.on_topic(vault_for(draft.get("answers")).mask(said))).ok
            ):
                continue
            if said and (got := intake.remember(draft, key, said)):
                noted.append(f"{key.replace('sector', 'line of work')} {got}")
        offer = None
        if form.get("offer_pan"):
            offer = await offer_for(request, str(form.get("offer_pan")), str(form.get("offer_dob")))
        if offer:
            draft["preapproval"] = {k: offer[k] for k in ("offer_id", "amount", "product")}
            born = date.fromisoformat(offer["dob"])
            intake.prefill(draft, {
                "name": offer["name"], "dob": born.strftime("%d/%m/%Y"),
                "sector": offer["sector"], "purpose": offer["purpose"],
                "amount": str(int(offer["amount"])), "product": offer["product"],
                "pan": offer["pan"], "district": offer["district"] or "",
            })  # fmt: skip
        await save_draft(request, case_id, draft)
        if offer:
            await platform_of(request).store.audit(
                case_id, "preapproval.used",
                f"Pre-approved offer {offer['offer_id']} taken up: up to {inr(offer['amount'])}",
                actor=f"applicant:{user['id']}",
                detail={"offer_id": offer["offer_id"], "amount": offer["amount"],
                        "product": offer["product"], "customer_id": offer["customer_id"]},
            )  # fmt: skip
            first = offer["name"].split()[0]
            await bot_says(request, case_id, (
                f"Namaste {first}. Your pre-approved offer {offer['offer_id']}: the "
                f"{offer['product_name']}, up to {inr(offer['amount'])}. I have filled in what "
                "the bank already knows about you; check it under Your answers. A few questions "
                "are left, then your documents. The credit bureau and land records are checked "
                "when you send it, with your consent."
            ), phrase=False)  # fmt: skip
            await bot_says(request, case_id, intake.question_text(draft))
            return RedirectResponse(f"/apply/{case_id}", status_code=303)
        await bot_says(request, case_id, GREETING, phrase=False)
        if noted:
            await bot_says(request, case_id, "Noted: " + "; ".join(noted) + ". Before I suggest "
                           "a loan, I need a few details about you.", phrase=False)  # fmt: skip
        await bot_says(request, case_id, intake.question_text(draft))
        return RedirectResponse(f"/apply/{case_id}", status_code=303)

    async def ask_again_if_unseen(request: Request, case_id: str) -> None:
        """Make sure the open question is in the chat.

        An application started before a question was added (date of birth and gender
        came later) jumps back to it; without this the chat would still show the last
        question asked and the answer box would wait for something nobody asked.
        """
        case = await platform_of(request).store.get_case(case_id)
        if not case or case["status"] != INTAKE:
            return
        intake, draft = await intake_for(request), draft_of(case)
        item = intake.next_field(draft)
        if item is None:
            return
        trail = await platform_of(request).store.audit_trail(case_id)
        bot = [r for r in trail if r["kind"] == "chat.bot"]
        head = item.ask.split("?")[0][:40].lower()
        if any(head in ((r["detail"] or {}).get("text", "")).lower() for r in bot):
            return  # asked already; what came after (feedback on an upload, say) is fine
        missed = item.key in ("name", "dob", "gender", "mobile", "email") and bool(bot)
        prefix = "One thing is still missing: " if missed else ""
        await bot_says(request, case_id, prefix + intake.question_text(draft), phrase=False)

    @app.get("/apply/{case_id}")
    async def apply_chat(request: Request, case_id: str):
        await own_case(request, case_id)
        await ask_again_if_unseen(request, case_id)
        return await render(request, "chat.html", await chat_context(request, case_id))

    @app.get("/apply/{case_id}/live")
    async def apply_live(request: Request, case_id: str):
        await own_case(request, case_id)
        await ask_again_if_unseen(request, case_id)
        return await render(request, "_chat_live.html", await chat_context(request, case_id))

    async def answer_question(request: Request, case: dict, question: str) -> None:
        """A question in the applicant's own words, answered from the policy library."""
        platform = platform_of(request)
        # Answer from this product's policy and the bank-wide notes, not another product's.
        product = (
            case.get("product")
            or ((case.get("application") or {}).get("draft") or {})
            .get("answers", {})
            .get("product")
            or PRODUCT
        )
        try:
            own = ((await platform.rules.active(product)).get("offering") or {}).get("policy")
        except Exception:
            own = None
        # Each product's own policy, and the shared notes: never another product's policy.
        policies = {
            (rs.get("offering") or {}).get("policy") for rs in await platform.rules.products()
        }
        other = policies - {own, None}
        hits = await search_policy(platform.store, platform.embedder, question, 30)
        hits = [hit for hit in hits if hit["doc_id"] not in other][:2]
        hits = [hit for hit in hits if hit["score"] >= ANSWER_FLOOR]
        if not hits:
            text = ("I could not find that in the bank's policy, and I would rather not guess. "
                    "Someone at your branch can answer it.")  # fmt: skip
            sources: list[str] = []
            drafted = None
        else:
            clauses = "\n".join(hit["content"] for hit in hits)
            app_ = case.get("application") or {}
            known = {**(app_.get("applicant") or {}), **((app_.get("draft") or {}).get("answers")
                                                          or {})}  # fmt: skip
            drafted = await platform.drafter.answer(question, clauses, known=known)
            guard: Guard = request.app.state.guard
            if drafted and guard.has_model:
                vault = vault_for(known)
                checked = await guard.check_output(vault.mask(question), vault.mask(drafted))
                if not checked.ok:  # the policy's own wording is shown instead
                    await platform.store.audit(
                        case["case_id"], "guard.output_blocked",
                        "A drafted answer was blocked by the output rail", actor="guardrails",
                        detail={"rail": checked.rail, "category": checked.category},
                    )  # fmt: skip
                    drafted = None
            best = hits[0]
            wording = best["content"].removeprefix(best["heading"] or "").strip()
            text = drafted or f"The bank's policy says: {wording}"
            sources = [f"{hit['heading']}, {hit['title']}, page {hit['page']}" for hit in hits]
            text += f" (Source: {sources[0]}.)"
        await platform.store.audit(
            case["case_id"], "chat.answer", "Answered from the policy library", actor="assistant",
            detail={"text": text, "sources": sources, "by_model": bool(drafted)},
        )  # fmt: skip

    async def refuse(request: Request, case_id: str, text: str, verdict: Any) -> str:
        """Record a message a rail blocked, and answer it with the refusal."""
        await platform_of(request).store.audit(
            case_id, "guard.blocked", f"Message blocked by the guardrails ({verdict.category})",
            actor="guardrails",
            detail={"category": verdict.category, "rail": verdict.rail, "engine": verdict.engine,
                    "text": vault_for().mask(text)[:300]},
        )  # fmt: skip
        reply = verdict.refusal("en")
        await bot_says(request, case_id, reply, phrase=False)
        return reply

    @app.post("/apply/{case_id}/say")
    async def apply_say(request: Request, case_id: str):
        """One answer in the chat: a tapped option or typed text."""
        await auth.check_csrf(request)
        case = await own_case(request, case_id, write=True)
        if case["status"] != INTAKE:
            return await render(request, "_chat_live.html", await chat_context(request, case_id))
        form = await request.form()
        text = re.sub(r"\s+", " ", str(form.get("text") or "")).strip()[:500]
        shown = str(form.get("label") or text)[:200]
        problem = None
        if text:
            intake = await intake_for(request)
            draft = draft_of(case)
            history = await history_of(request, case_id)
            guard: Guard = request.app.state.guard
            if text not in (DONE, AGREE):
                await applicant_says(request, case_id, shown)
                # Rail 1, always: injection, SQL, code, others' data, plainly off topic.
                verdict = await guard.screen(text)
                if not verdict.ok:
                    problem = await refuse(request, case_id, text, verdict)
                    if intake.next_field(draft) is not None:
                        await bot_says(request, case_id, intake.question_text(draft))
                    context = await chat_context(request, case_id, problem=problem)
                    return await render(request, "_chat_live.html", context)
            model = request.app.state.intake_model
            if model is not None:
                model.last_masked = None
            had_lead = bool(draft.get("lead_at"))
            result = await intake.handle(draft, text, history)
            await save_draft(request, case_id, draft)
            if draft.get("lead_at") and not had_lead:
                a = draft["answers"]
                await platform_of(request).store.audit(
                    case_id, "lead.created", f"Lead created: {a['name']}", actor="assistant",
                    detail={"name": a["name"], "age": a.get("age"), "gender": a.get("gender"),
                            "mobile": a.get("mobile"), "email": a.get("email")},
                )  # fmt: skip
            if model is not None and model.last_masked is not None:
                await platform_of(request).store.audit(
                    case_id, "llm.masked", "Message sent to the language model with personal "
                    "data masked", actor="guardrails",
                    detail={"purpose": "chat", "masked": pii_summary(model.last_masked)},
                )  # fmt: skip
            # Rail 2, with a model: text that was not an answer must be about lending.
            if (result["question"] or result["problem"]) and text not in (DONE, AGREE):
                verdict = await guard.on_topic(vault_for(draft.get("answers")).mask(text))
                if not verdict.ok:
                    result["question"] = None
                    result["problem"] = await refuse(request, case_id, text, verdict)
                    if intake.next_field(draft) is not None:
                        await bot_says(request, case_id, intake.question_text(draft))
                    context = await chat_context(request, case_id, problem=result["problem"])
                    return await render(request, "_chat_live.html", context)
            for line in result["said"]:
                await bot_says(request, case_id, line, phrase=False)
            if result["question"]:
                await platform_of(request).store.audit(
                    case_id, "chat.question", "The applicant asked a question",
                    actor="applicant", detail={"text": text})  # fmt: skip
                await answer_question(request, case, result["question"])
            if result["problem"]:
                problem = result["problem"]
                await bot_says(request, case_id, problem, phrase=False)
            elif intake.next_field(draft) is not None:
                await bot_says(request, case_id, intake.question_text(draft))
        context = await chat_context(request, case_id, problem=problem)
        return await render(request, "_chat_live.html", context)

    @app.post("/apply/{case_id}/edit")
    async def apply_edit(request: Request, case_id: str):
        """Correct an answer already given, from the form beside the chat."""
        await auth.check_csrf(request)
        case = await own_case(request, case_id, write=True)
        problem = None
        if case["status"] == INTAKE:
            form = await request.form()
            key = str(form.get("key") or "")[:40]
            text = re.sub(r"\s+", " ", str(form.get("text") or "")).strip()[:300]
            verdict = await request.app.state.guard.screen(text)
            if not verdict.ok:
                problem = await refuse(request, case_id, text, verdict)
            else:
                intake, draft = await intake_for(request), draft_of(case)
                old = draft["answers"].get(key)
                said, problem = intake.edit(draft, key, text)
                if problem is None:
                    # A corrected answer settles any difference a document showed for it.
                    for kind_, found in (draft.get("differences") or {}).items():
                        draft["differences"][kind_] = [d for d in found if d["answer"] != key]
                    await save_draft(request, case_id, draft)
                    new = draft["answers"].get(key)
                    await platform_of(request).store.audit(
                        case_id, "chat.edit", f"The applicant corrected {key}",
                        actor=f"applicant:{auth.require_user(request)['id']}",
                        detail={"key": key, "old": old, "new": new},
                    )  # fmt: skip
                    row = next((r for r in intake.editable(draft) if r["key"] == key), None)
                    label, shown = (row["label"], row["shown"]) if row else (key, new)
                    await bot_says(request, case_id, f"Updated: {label} is now {shown}.",
                                   phrase=False)  # fmt: skip
                    for line in said:
                        await bot_says(request, case_id, line, phrase=False)
                    if intake.next_field(draft) is not None:
                        await bot_says(request, case_id, intake.question_text(draft))
        context = await chat_context(request, case_id, problem=problem)
        return await render(request, "_chat_live.html", context)

    def answers_application(intake: Intake, draft: dict) -> dict:
        """The application so far, from the chat's answers, to check documents against."""
        a = draft["answers"]
        extra = {k: a.get(k) for k in ("acres", "asset_price", "asset_model", "crop",
                                       "business_name", "annual_turnover", "units", "unit_kind",
                                       "monthly_sales", "monthly_income")}  # fmt: skip
        return {
            "product": a.get("product"),
            "applicant": {k: a.get(k) for k in ("name", "pan", "district", "dob", "gender")},
            **{k: v for k, v in extra.items() if v is not None},
        }

    async def read_on_upload(request: Request, case_id: str, kind: str, data: bytes,
                             draft: dict) -> list[str]:  # fmt: skip
        """Read an uploaded document and say what does not match the answers given."""
        platform = platform_of(request)
        intake = await intake_for(request)
        application = answers_application(intake, draft)
        platform.drafter.last_masked = None
        reading = await read_upload(platform.drafter, kind, data, application,
                                    vision=settings.vision)  # fmt: skip
        if reading.image_sent:
            await platform.store.audit(
                case_id, "llm.image_sent", f"{KINDS[kind].label}: the picture was read by the "
                "language model (a picture cannot be masked)", actor="assistant",
                detail={"purpose": "read_upload", "media_type": reading.media_type},
            )  # fmt: skip
        elif platform.drafter.last_masked is not None:
            await platform.store.audit(
                case_id, "llm.masked", f"{KINDS[kind].label} sent to the language model with "
                "personal data masked", actor="guardrails",
                detail={"purpose": "read_upload",
                        "masked": pii_summary(platform.drafter.last_masked)},
            )  # fmt: skip
        found = differences(reading.result)
        notes = draft.setdefault("differences", {})
        notes[kind] = found
        # What was read, so the applicant can see it and say whether it is right.
        draft.setdefault("read", {})[kind] = reading.result.get("fields") or {}
        faults = reading.problems
        draft.setdefault("problems", {})[kind] = faults
        if faults:
            return [" ".join(faults) + " Or remove it. You can continue once this is settled."]
        if reading.result["result"] == "unreadable":
            return [f"I could not read your {KINDS[kind].label.lower()}; a loan officer will "
                    "check it by eye."]  # fmt: skip
        if not found:
            return [f"Your {KINDS[kind].label.lower()} matches what you told me."]
        lines = [f"{re.split(r' (?:matches|within|covers) ', d['label'])[0]}: you typed "
                 f"{d['typed']}, the document shows {d['document']}" for d in found]  # fmt: skip
        return [
            f"Your {KINDS[kind].label.lower()} does not match what you told me: "
            + "; ".join(lines)
            + ". Please upload your own, correct document. If the document is right and your "
            'answer was wrong, use "Use the document\'s value". Or remove it. You can continue '
            "once this is settled."
        ]

    @app.post("/apply/{case_id}/remove/{kind}")
    async def apply_remove(request: Request, case_id: str, kind: str):
        """Take back an uploaded document, with what was read from it."""
        await auth.check_csrf(request)
        case = await own_case(request, case_id, write=True)
        if case["status"] == INTAKE and kind in KINDS:
            draft = draft_of(case)
            removed = (draft.get("uploads") or {}).pop(kind, None)
            for part in ("differences", "read", "problems"):
                (draft.get(part) or {}).pop(kind, None)
            if removed:
                await save_draft(request, case_id, draft)
                await platform_of(request).store.audit(
                    case_id, "document.removed", f"The applicant removed the {KINDS[kind].label}",
                    actor=f"applicant:{auth.require_user(request)['id']}",
                    detail={"kind": kind, "doc_id": removed},
                )  # fmt: skip
                await bot_says(request, case_id, f"Removed your {KINDS[kind].label.lower()}.",
                               phrase=False)  # fmt: skip
        context = await chat_context(request, case_id)
        return await render(request, "_chat_live.html", context)

    @app.post("/apply/{case_id}/upload/{kind}")
    async def apply_upload(request: Request, case_id: str, kind: str):
        await auth.check_csrf(request)
        case = await own_case(request, case_id, write=True)
        if kind not in KINDS or case["status"] != INTAKE:
            raise NotFound
        platform = platform_of(request)
        user = auth.require_user(request)
        form = await request.form()
        upload = form.get("file")
        problem = None
        try:
            if upload is None or isinstance(upload, str) or not upload.filename:
                raise ValueError("Choose a file first.")
            data = await upload.read(paperwork.MAX_UPLOAD_BYTES + 1)
            if len(data) > paperwork.MAX_UPLOAD_BYTES:
                raise ValueError("The file is larger than 5 MB.")
            if paperwork.sniff_upload(data) is None:
                raise ValueError("Send a PDF, a PNG or a JPEG.")
            wanted = {"key": kind, "label": KINDS[kind].label}
            doc = await paperwork.store_upload(platform.store, platform.files, case_id, wanted,
                                               data, actor=f"applicant:{user['id']}")  # fmt: skip
            draft = draft_of(case)
            draft["uploads"][kind] = doc["doc_id"]
            # Read it now, so a difference from what was typed can be fixed before sending.
            said = await read_on_upload(request, case_id, kind, data, draft)
            await save_draft(request, case_id, draft)
            for line in said:
                await bot_says(request, case_id, line, phrase=False)
        except ValueError as exc:
            problem = str(exc)
        except OSError as exc:
            problem = f"The file could not be saved ({exc}). Please try again."
        context = await chat_context(request, case_id, problem=problem)
        return await render(request, "_chat_live.html", context)

    @app.get("/apply/{case_id}/dummy/{kind}.pdf")
    async def apply_dummy(request: Request, case_id: str, kind: str, faulty: int = 0):
        """A specimen document filled with what the applicant typed, for a demo."""
        case = await own_case(request, case_id)
        if kind not in KINDS:
            raise NotFound
        if case["status"] != INTAKE:
            # Sent already: the application itself holds what was typed.
            data = dummy.make(kind, case["application"] or {}, faulty=bool(faulty))
            name = f"dummy-{kind.replace('_', '-')}{'-with-error' if faulty else ''}.pdf"
            disposition = {"Content-Disposition": f'inline; filename="{name}"'}
            return Response(data, media_type="application/pdf", headers=disposition)
        draft = draft_of(case)
        intake = await intake_for(request)
        answers = draft["answers"]
        application = {
            "applicant": {k: answers.get(k) for k in ("name", "pan", "district", "dob", "gender")},
            **{k: answers.get(k) for k in ("acres", "asset_price", "asset_model", "crop")},
        }
        if "product" in answers:
            application = intake.application(draft | {"answers": {
                **{"purpose": "", "mobile": "", "sector": "crop_farming", "amount": 0},
                **answers}}) | application  # fmt: skip
        data = dummy.make(kind, application, faulty=bool(faulty))
        name = f"dummy-{kind.replace('_', '-')}{'-with-error' if faulty else ''}.pdf"
        return Response(data, media_type="application/pdf",
                        headers={"Content-Disposition": f'inline; filename="{name}"'})  # fmt: skip

    @app.post("/apply/{case_id}/submit")
    async def apply_submit(request: Request, case_id: str):
        await auth.check_csrf(request)
        case = await own_case(request, case_id, write=True)
        platform = platform_of(request)
        form = await request.form()
        problem = None
        if case["status"] == INTAKE:
            intake = await intake_for(request)
            draft = draft_of(case)
            item = intake.next_field(draft)
            if item is None or item.key != "consent":
                problem = "Please answer the questions above first."
            elif not form.get("agree"):
                problem = ("The bank can only check your application if you agree to it reading "
                           "these records. Tick the box to go on.")  # fmt: skip
            else:
                draft["answers"]["consent"] = True
                application = intake.application(draft)
                scheme = schemes.best_for(await platform.store.list_schemes(), application,
                                          date.today())  # fmt: skip
                if scheme:
                    application["scheme"] = schemes.on_application(scheme)
                await applicant_says(request, case_id, "I agree. Please send my application.")
                user = auth.require_user(request)
                try:
                    await platform.runner.submit(
                        case_id, application, actor=f"applicant:{user['id']}"
                    )
                except ReviewError as exc:
                    problem = str(exc)
                else:
                    first = application["applicant"]["name"].split()[0]
                    await bot_says(
                        request, case_id,
                        f"Thank you, {first}. Your application {case_id} is in. I am now checking "
                        "your KYC, your CIBIL report, your bank account and the documents you "
                        "sent. Please wait here: it takes a few seconds. If a loan officer needs "
                        "to look at it, I will tell you, and you can come back to this page "
                        "later.",
                        phrase=False,
                    )  # fmt: skip
                    if scheme:
                        await platform.store.audit(
                            case_id, "scheme.applied",
                            f"Sent under scheme {scheme['name']} ({schemes.summary(scheme)})",
                            actor="intake", detail=application["scheme"],
                        )  # fmt: skip
                        await bot_says(request, case_id, (
                            f"Good news: the {scheme['name']} scheme applies to you "
                            f"({schemes.summary(scheme)})."), phrase=False)  # fmt: skip
                    spawn(platform.runner.run(case_id))
        context = await chat_context(request, case_id, problem=problem)
        return await render(request, "_chat_live.html", context)

    @app.post("/apply/{case_id}/documents")
    async def apply_documents(request: Request, case_id: str):
        """The applicant answers a document request: files, "I do not have it", or "read again"."""
        await auth.check_csrf(request)
        await own_case(request, case_id, write=True)
        platform = platform_of(request)
        state = await platform.runner.state(case_id_or_404(case_id))
        requests = state.get("requests") or []
        customer = f"customer:{state.get('application', {}).get('customer_id', '')}"
        form = await request.form()
        problem = None
        try:
            # Read and check every file before keeping any of them.
            files: dict[str, bytes] = {}
            for wanted in requests:
                upload = form.get(f"file_{wanted['key']}")
                if upload is None or isinstance(upload, str) or not upload.filename:
                    continue
                data = await upload.read(paperwork.MAX_UPLOAD_BYTES + 1)
                if len(data) > paperwork.MAX_UPLOAD_BYTES:
                    raise ValueError(f"{wanted['label']}: the file is larger than 5 MB.")
                if paperwork.sniff_upload(data) is None:
                    raise ValueError(f"{wanted['label']}: send a PDF, a PNG or a JPEG.")
                files[wanted["key"]] = data
            retry = bool(form.get("retry"))
            answer = await platform.runner.prepare_documents(
                case_id, supplied=dict.fromkeys((r["key"] for r in requests), None), retry=retry
            )
            for wanted in requests:
                if wanted["key"] in files:
                    doc = await paperwork.store_upload(
                        platform.store, platform.files, case_id, wanted, files[wanted["key"]],
                        actor=customer,
                    )  # fmt: skip
                    answer["supplied"][wanted["key"]] = doc["doc_id"]
            spawn(platform.runner.resume(case_id, answer))
        except ValueError as exc:  # a file that cannot be taken, or a case that moved on
            problem = str(exc)
        except OSError as exc:
            # The case was claimed but a file could not be written: hand it back.
            await platform.store.move_case(case_id, RUNNING, NEEDS_DOCUMENTS)
            problem = f"The file could not be saved ({exc}). Please try again."
        context = await chat_context(request, case_id, problem=problem)
        return await render(request, "_chat_live.html", context)

    @app.post("/apply/{case_id}/offer")
    async def apply_offer(request: Request, case_id: str):
        await auth.check_csrf(request)
        await own_case(request, case_id, write=True)
        platform = platform_of(request)
        form = await request.form()
        problem = None
        try:
            answer = await platform.runner.prepare_offer_answer(
                case_id_or_404(case_id), accept=form.get("answer") == "accept"
            )
            spawn(platform.runner.resume(case_id, answer))
        except ReviewError as exc:
            problem = str(exc)
        context = await chat_context(request, case_id, problem=problem)
        return await render(request, "_chat_live.html", context)

    @app.post("/apply/{case_id}/retry")
    async def apply_retry(request: Request, case_id: str):
        await auth.check_csrf(request)
        await own_case(request, case_id, write=True)
        platform = platform_of(request)
        if await platform.store.move_case(case_id_or_404(case_id), "failed", RUNNING):
            spawn(platform.runner.retry(case_id))
        return await render(request, "_chat_live.html", await chat_context(request, case_id))

    @app.post("/apply/{case_id}/ask")
    async def apply_ask(request: Request, case_id: str):
        """A question in the applicant's own words, answered from the policy library."""
        await auth.check_csrf(request)
        case = await own_case(request, case_id, write=True)
        form = await request.form()
        question = re.sub(r"\s+", " ", str(form.get("question") or "")).strip()[:300]
        if len(question) >= 3:
            await platform_of(request).store.audit(
                case_id, "chat.question", "The applicant asked a question",
                actor=f"customer:{case['customer_id']}", detail={"text": question},
            )  # fmt: skip
            guard: Guard = request.app.state.guard
            verdict = await guard.screen(question)
            if verdict.ok:
                known = (case.get("application") or {}).get("applicant")
                verdict = await guard.on_topic(vault_for(known).mask(question))
            if verdict.ok:
                await answer_question(request, case, question)
            else:
                await refuse(request, case_id, question, verdict)
        return await render(request, "_chat_live.html", await chat_context(request, case_id))

    # --- queue, rules, policy, systems ----------------------------------------------

    @app.get("/queue")
    async def queue(request: Request):
        auth.require_underwriter(request)
        platform = platform_of(request)
        cases = await platform.store.list_cases()
        waiting = sorted(
            (case for case in cases if case["status"] == NEEDS_REVIEW),
            key=lambda case: case["updated_at"],
        )
        rows = []
        for case in waiting:
            decision = (await platform.runner.state(case["case_id"])).get("decision") or {}
            reasons = [r["text"] for r in decision.get("reasons", []) if r["kind"] != "info"]
            rows.append(case | {"reasons": reasons, "score": decision.get("score")})
        return await render(request, "queue.html", {"cases": cases, "rows": rows})

    @app.get("/rules")
    async def rules(request: Request, product: str = PRODUCT):
        auth.require_underwriter(request)
        platform = platform_of(request)
        catalogue = await platform.rules.products()
        if product not in {rs["product"] for rs in catalogue}:
            product = PRODUCT
        context = {
            "catalogue": catalogue,
            "product": product,
            "rule_set": await platform.rules.active(product),
            "versions": await platform.rules.versions(product),
            "source": await platform.rules.ping(),
            "from_mongo": bool(settings.mongo_url),
        }
        return await render(request, "rules.html", context)

    async def policy_hits(request: Request, q: str) -> list[dict]:
        platform = platform_of(request)
        query = q.strip()[:200]
        if len(query) < 3:
            return []
        return await search_policy(platform.store, platform.embedder, query, 4)

    @app.get("/policy")
    async def policy(request: Request, q: str = ""):
        auth.require_underwriter(request)
        platform = platform_of(request)
        context = {
            "q": q.strip()[:200],
            "hits": await policy_hits(request, q),
            "library": await platform.store.list_documents(kind="policy"),
            "passages": await platform.store.count_chunks(),
            "embedder": platform.embedder.name,
            "backend": platform.store.backend,
        }
        return await render(request, "policy.html", context)

    @app.get("/policy/search")
    async def policy_search(request: Request, q: str = ""):
        auth.require_underwriter(request)
        context = {"q": q.strip()[:200], "hits": await policy_hits(request, q)}
        return await render(request, "_policy_hits.html", context)

    async def systems_context(request: Request, **extra: Any) -> dict:
        platform = platform_of(request)
        bus: dict[str, Any] = {"up": False, "catalogue": [], "faults": {}, "summary": {}}
        try:
            bus = {
                "up": True,
                "catalogue": await platform.sim.catalogue(),
                "faults": await platform.sim.faults(),
                "summary": await platform.sim.summary(),
            }
        except Exception:
            pass  # shown as "not answering" on the page
        servers: dict[str, list] = {}
        for tool in platform.gateway.tools:
            servers.setdefault(tool.server, []).append(tool)
        return {
            "bus": bus,
            "servers": servers,
            "database": await platform.store.ping(),
            "rules_source": await platform.rules.ping(),
            "files_dir": str(settings.files_dir),
            "documents": len(await platform.store.list_documents()),
        } | extra

    @app.get("/systems")
    async def systems(request: Request):
        auth.require_underwriter(request)
        return await render(request, "systems.html", await systems_context(request))

    @app.post("/systems/faults")
    async def set_fault(request: Request):
        """Slow down or break one bus service, or all of them, to see how cases cope."""
        auth.require_underwriter(request)
        await auth.check_csrf(request)
        platform = platform_of(request)
        form = await request.form()
        problem = None
        try:
            if form.get("clear"):
                await platform.sim.set_faults({})
            else:
                service = str(form.get("service") or "*")
                known = {s["id"] for s in await platform.sim.catalogue()} | {"*"}
                latency = int(str(form.get("latency_ms") or "0"))
                fail_pct = float(str(form.get("fail_pct") or "0"))
                fail_next = int(str(form.get("fail_next") or "0"))
                if (
                    service not in known
                    or not 0 <= latency <= 5000
                    or not 0 <= fail_pct <= 100
                    or not 0 <= fail_next <= 100
                ):
                    raise ValueError
                plan = await platform.sim.faults()
                plan[service] = {
                    "latency_ms": latency,
                    "fail_rate": fail_pct / 100,
                    "fail_next": fail_next,
                    "status": 503,
                }
                await platform.sim.set_faults(plan)
        except ValueError:
            problem = (
                "Use a delay of 0 to 5000 ms, a failure share of 0 to 100% and a count of 0 to 100."
            )
        except Exception:
            problem = "The bus did not accept the change."
        context = await systems_context(request, problem=problem)
        return await render(request, "_faults.html", context)

    # --- the JSON API for the Next.js front end ---------------------------------------

    @app.get("/api/session")
    async def api_session(request: Request):
        user = auth.current_user(request)
        return {
            "user": user,
            "role": auth.role_of(user) if user else None,
            "csrf": auth.csrf_token(request),
            "auth_mode": settings.auth_mode,
            "google_ready": auth.google_ready(settings),
            "domains": settings.allowed_domains,
            "staff_listed": bool(settings.underwriters),
            "is_underwriter": bool(user) and auth.can_review(settings, user),
            "chat_model": request.app.state.intake_model is not None,
        }

    # --- the on-screen assistant's conversation log ------------------------------------

    @app.post("/api/assistant/log")
    async def assistant_log_write(request: Request):
        """Keep one line of the assistant conversation: who said what, and what it did."""
        user = auth.require_user(request)
        await auth.check_csrf(request)
        form = await request.form()
        speaker = str(form.get("speaker") or "")
        text = re.sub(r"\s+", " ", str(form.get("text") or "")).strip()[:1000]
        if speaker not in ("user", "assistant") or not text:
            return JSONResponse({"error": "speaker and text are needed"}, status_code=422)
        case_id = str(form.get("case_id") or "")
        row = await platform_of(request).store.log_assistant({
            "user_id": user["id"], "role": auth.role_of(user), "speaker": speaker, "text": text,
            "path": str(form.get("path") or "")[:200] or None,
            "intent": str(form.get("intent") or "")[:60] or None,
            "action": str(form.get("action") or "")[:200] or None,
            "case_id": case_id if CASE_ID.fullmatch(case_id) else None,
        })  # fmt: skip
        return {"ok": True, "id": row.get("id")}

    # --- the demo kit: sample applicants and their documents, open to anyone -----------

    @app.get("/api/demo-kit")
    async def demo_kit_list(request: Request):
        # Existing customers of the simulated bank who have a pre-approved offer waiting.
        notes = {"CUST-0001": "Clean: paid out with no person",
                 "CUST-0004": "Land in a relative's name: goes to an underwriter",
                 "CUST-0006": "Offered on the bank's own data; a write-off at another lender "
                              "turns up on the bureau check, so it is declined",
                 }  # fmt: skip
        pre = []
        try:
            offers = (await campaign_run(request))["offers"]
            pre = [{"name": o["name"], "pan": o["pan"],
                    "dob": date.fromisoformat(o["dob"]).strftime("%d/%m/%Y"),
                    "district": o["district"], "amount": o["amount"],
                    "product_name": o["product_name"], "note": notes.get(o["customer_id"], "")}
                   for o in offers if o["customer_id"] in notes]  # fmt: skip
        except Exception:
            pass
        return {"people": [demo_kit.card(p) for p in demo_kit.PEOPLE], "pre_approved": pre}

    @app.get("/api/demo-kit/all.zip")
    async def demo_kit_all():
        return Response(demo_kit.zip_for(demo_kit.PEOPLE), media_type="application/zip",
                        headers={"Content-Disposition":
                                 'attachment; filename="agrisim-demo-kit.zip"'})  # fmt: skip

    @app.get("/api/demo-kit/{person_id}.zip")
    async def demo_kit_person(person_id: str):
        person = demo_kit.BY_ID.get(person_id)
        if person is None:
            raise NotFound
        return Response(demo_kit.zip_for([person]), media_type="application/zip",
                        headers={"Content-Disposition":
                                 f'attachment; filename="demo-{person_id}.zip"'})  # fmt: skip

    @app.get("/api/demo-kit/{person_id}/{kind}.pdf")
    async def demo_kit_document(person_id: str, kind: str, mistake: int = 0):
        person = demo_kit.BY_ID.get(person_id)
        if person is None or kind not in demo_kit.kinds_of(person):
            raise NotFound
        name = f"{person_id}-{kind.replace('_', '-')}{'-with-mistake' if mistake else ''}.pdf"
        disposition = f'attachment; filename="{name}"'
        return Response(demo_kit.document(person, kind, faulty=bool(mistake)),
                        media_type="application/pdf",
                        headers={"Content-Disposition": disposition})  # fmt: skip

    @app.post("/api/assistant/screen")
    async def assistant_screen(request: Request):
        """The on-screen assistant asks the input rail about a line before acting on it."""
        auth.require_user(request)
        await auth.check_csrf(request)
        form = await request.form()
        text = re.sub(r"\s+", " ", str(form.get("text") or "")).strip()[:500]
        verdict = await request.app.state.guard.screen(text) if text else None
        if verdict is None or verdict.ok:
            return {"ok": True}
        # Saathi speaks the refusal and logs it, with the rail, in assistant_log.
        return {"ok": False, "category": verdict.category, "rail": verdict.rail,
                "engine": verdict.engine, "reply": verdict.refusal("hi"),
                "reply_en": verdict.refusal("en")}  # fmt: skip

    @app.get("/api/assistant/log")
    async def assistant_log_read(request: Request, mine: int = 0):
        """Underwriters read everyone's; anyone may read their own."""
        user = auth.require_user(request)
        everyone = auth.role_of(user) == auth.UNDERWRITER and not mine
        rows = await platform_of(request).store.assistant_log(
            limit=300, user_id=None if everyone else user["id"]
        )
        return jsonable_encoder({"rows": rows})

    # The desk is "/" in the console; "/api/" would be redirected by the proxy, so it has a name.
    app.add_api_route("/api/desk", desk, methods=["GET"])

    # Every page and action is also served under /api, as JSON (see `render`).
    for route in list(app.router.routes):
        if isinstance(route, APIRoute) and not route.path.startswith(
            (
                "/api/",
                "/static",
                "/healthz",
                "/partials",
                "/auth/google",
                "/auth/callback",
                "/privacy",
                "/login",
            )
        ):
            app.add_api_route("/api" + route.path, route.endpoint, methods=list(route.methods))

    return app


async def _recover_interrupted(platform: Platform) -> None:
    """Cases left "running" by a previous process can never finish on their own.

    Mark them failed so the console offers to pick them up from the last completed
    step. Assumes one console process per database.
    """
    for case in await platform.store.list_cases(limit=1000):
        if case["status"] == RUNNING and await platform.store.move_case(
            case["case_id"], RUNNING, "failed"
        ):
            await platform.store.audit(
                case["case_id"],
                "case.failed",
                "The service restarted while this case was in flight",
                actor="journey",
                detail={"error": "interrupted by a restart"},
            )
