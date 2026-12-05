"""The simulated enterprise service bus.

It stands where the bank's real bus will stand. Consumers (the MCP servers) call
versioned services; the bus authenticates them, checks which services each may
use, insists on a consent reference where personal data leaves a provider, writes
an audit record for every call, and can inject latency and failures.

Each call carries four headers:

    X-Correlation-Id   the case ID, so one case can be traced across every system
    X-Consumer-Id      who is calling, e.g. "mcp:core-banking"
    Authorization      "Bearer <token>" for that consumer
    X-Consent-Id       required by services marked `consent` in the catalogue

Responses use one envelope: {"header": {...}, "body": {...}} on success and
{"header": {...}, "error": {"code", "message"}} on failure.
"""

from __future__ import annotations

import asyncio
import random
import time
import uuid
from dataclasses import asdict, dataclass

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from agrisim.audit import JsonlLog, now_iso
from agrisim.config import consumer_token
from agrisim.esb.faults import FaultPlan
from agrisim.sot import (
    AccountAggregator,
    BusinessRegistry,
    CoreBanking,
    CreditBureau,
    CropInsurance,
    KycRegistry,
    LandRecords,
    LoanSystem,
    Monitoring,
    SotError,
)
from agrisim.world.applications import persona_applications, random_application
from agrisim.world.model import World


@dataclass(frozen=True)
class Service:
    id: str
    method: str
    path: str
    system: str
    consent: bool = False  # needs an X-Consent-Id header
    writes: bool = False  # changes state in a system of truth


CATALOGUE: tuple[Service, ...] = (
    Service("cbs.customer.get.v1", "GET", "/cbs/v1/customers/{customer_id}", "core banking"),
    Service("cbs.customer.open.v1", "POST", "/cbs/v1/customers", "core banking", writes=True),
    Service(
        "cbs.account.summary.v1",
        "GET",
        "/cbs/v1/customers/{customer_id}/account-summary",
        "core banking",
    ),
    Service("cbs.loans.list.v1", "GET", "/cbs/v1/customers/{customer_id}/loans", "core banking"),
    Service("cbs.campaign.extract.v1", "GET", "/cbs/v1/campaigns/extract", "core banking"),
    Service("cbs.disbursal.create.v1", "POST", "/cbs/v1/disbursals", "core banking", writes=True),
    Service("los.loan.book.v1", "POST", "/los/v1/loans", "loan system", writes=True),
    Service("los.loan.get.v1", "GET", "/los/v1/loans/{loan_id}", "loan system"),
    Service("kyc.ckyc.get.v1", "GET", "/kyc/v1/ckyc/{pan}", "central KYC registry", consent=True),
    Service("kyc.screening.create.v1", "POST", "/kyc/v1/screenings", "watchlist screening"),
    Service(
        "bureau.report.get.v1", "GET", "/bureau/v1/reports/{pan}", "credit bureau", consent=True
    ),
    Service("agri.land.get.v1", "GET", "/agri/v1/land/{farmer_id}", "land records", consent=True),
    Service(
        "agri.crops.get.v1", "GET", "/agri/v1/crops/{farmer_id}", "crop registry", consent=True
    ),
    Service("agri.scale-of-finance.get.v1", "GET", "/agri/v1/scale-of-finance", "reference data"),
    Service("agri.weather.get.v1", "GET", "/agri/v1/weather/{district}", "meteorological data"),
    Service(
        "agri.crop-health.get.v1",
        "GET",
        "/agri/v1/crop-health/{farmer_id}",
        "satellite crop monitoring",
        consent=True,
    ),
    Service(
        "agri.insurance.get.v1",
        "GET",
        "/agri/v1/insurance/{farmer_id}",
        "crop insurance portal",
        consent=True,
    ),
    Service(
        "aa.statements.get.v1", "GET", "/aa/v1/statements/{pan}", "account aggregator", consent=True
    ),  # fmt: skip
    Service("biz.gst.get.v1", "GET", "/biz/v1/gst/{pan}", "GST network", consent=True),
    Service("biz.udyam.get.v1", "GET", "/biz/v1/udyam/{pan}", "Udyam registry"),
)
BY_ID = {service.id: service for service in CATALOGUE}

# Which services each consumer may call: one MCP server, one family of services.
ACL = {
    "mcp:customer-kyc": "kyc.",
    "mcp:core-banking": "cbs.",
    "mcp:loan-system": "los.",
    "mcp:credit-data": ("bureau.", "aa."),
    "mcp:agri-data": "agri.",
    "mcp:business-data": "biz.",
    # Bank batch jobs are consumers too, each limited to what its job needs.
    "batch:campaigns": ("cbs.campaign.",),
    "batch:monitoring": (
        "cbs.customer.get.",
        "agri.weather.",
        "agri.crop-health.",
        "bureau.report.",
    ),
}


class BusError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.status = status
        self.code = code
        self.message = message


class DisbursalRequest(BaseModel):
    customer_id: str
    account_no: str
    loan_id: str
    amount: float = Field(gt=0)


class BookLoanRequest(BaseModel):
    customer_id: str
    product: str
    amount: float = Field(gt=0)
    annual_rate_pct: float = Field(ge=0)
    due_date: str


class OpenCustomerRequest(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    pan: str = Field(pattern=r"^([A-Z]{5}[0-9]{4}[A-Z]|SIMPAN[0-9]{4})$")
    mobile: str | None = Field(default=None, max_length=20)
    district: str | None = None
    sector: str = "crop_farming"
    crop: str | None = None
    acres: float | None = Field(default=None, gt=0, le=500)
    business_name: str | None = Field(default=None, max_length=120)
    annual_turnover: float | None = Field(default=None, ge=0)
    unit_kind: str | None = Field(default=None, max_length=40)
    units: float | None = Field(default=None, ge=0, le=100_000)


class ScreeningRequest(BaseModel):
    name: str
    pan: str


class FaultSpec(BaseModel):
    latency_ms: int = Field(default=0, ge=0, le=10_000)
    fail_rate: float = Field(default=0.0, ge=0, le=1)
    status: int = Field(default=503, ge=400, le=599)
    fail_next: int = Field(default=0, ge=0, le=100)


def _header(request: Request, status: str) -> dict:
    state = request.state
    return {
        "messageId": getattr(state, "message_id", None) or str(uuid.uuid4()),
        "correlationId": getattr(state, "correlation_id", None),
        "service": getattr(state, "service_id", None),
        "timestamp": now_iso(),
        "status": status,
    }


def _ok(request: Request, body: dict) -> dict:
    return {"header": _header(request, "OK"), "body": body}


def _error(request: Request, status: int, code: str, message: str) -> JSONResponse:
    content = {"header": _header(request, "ERROR"), "error": {"code": code, "message": message}}
    return JSONResponse(content, status_code=status)


def create_esb_app(world: World, audit: JsonlLog, faults: FaultPlan | None = None) -> FastAPI:
    app = FastAPI(title="Simulated enterprise service bus", version="0.1.0")
    faults = faults or FaultPlan()
    cbs, los = CoreBanking(world), LoanSystem(world)
    kyc, bureau, agri = KycRegistry(world), CreditBureau(world), LandRecords(world)
    biz = BusinessRegistry(world)
    watch, insurance, aa = Monitoring(world), CropInsurance(world), AccountAggregator(world)

    def bus(service: Service):
        """Checks every call goes through before it reaches a system of truth."""

        async def check(request: Request) -> None:
            state, headers = request.state, request.headers
            state.service_id = service.id
            state.message_id = headers.get("x-message-id") or str(uuid.uuid4())
            state.correlation_id = headers.get("x-correlation-id")
            state.consumer = headers.get("x-consumer-id")
            state.consent_id = headers.get("x-consent-id")

            if not state.correlation_id:
                raise BusError(400, "ESB-400", "X-Correlation-Id header is required")
            token = headers.get("authorization", "").removeprefix("Bearer ").strip()
            if state.consumer not in ACL or token != consumer_token(state.consumer):
                raise BusError(401, "ESB-401", "unknown consumer or bad token")
            if not service.id.startswith(ACL[state.consumer]):
                raise BusError(403, "ESB-403", f"{state.consumer} may not call {service.id}")
            if service.consent and not state.consent_id:
                raise BusError(403, "ESB-CONSENT", f"{service.id} needs an X-Consent-Id header")

            matched = faults.match(service.id)
            if matched:
                key, fault = matched
                if fault.latency_ms:
                    await asyncio.sleep(fault.latency_ms / 1000)
                if faults.should_fail(fault, key):
                    raise BusError(fault.status, f"ESB-{fault.status}", "injected fault")

        return check

    def route(service_id: str):
        service = BY_ID[service_id]
        return app.api_route(
            service.path, methods=[service.method], dependencies=[Depends(bus(service))]
        )

    @app.middleware("http")
    async def write_audit(request: Request, call_next):
        started = time.perf_counter()
        response = await call_next(request)
        state = request.state
        if getattr(state, "service_id", None):
            audit.write(
                {
                    "case_id": getattr(state, "correlation_id", None),
                    "message_id": getattr(state, "message_id", None),
                    "consumer": getattr(state, "consumer", None),
                    "service": state.service_id,
                    "consent_id": getattr(state, "consent_id", None),
                    "status": response.status_code,
                    "ms": round((time.perf_counter() - started) * 1000, 1),
                }
            )
        return response

    @app.exception_handler(BusError)
    async def on_bus_error(request: Request, exc: BusError):
        return _error(request, exc.status, exc.code, exc.message)

    @app.exception_handler(SotError)
    async def on_sot_error(request: Request, exc: SotError):
        return _error(request, exc.status, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def on_invalid(request: Request, exc: RequestValidationError):
        problems = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())
        return _error(request, 422, "ESB-422", problems)

    @app.get("/health")
    async def health():
        return {"status": "up", "business_date": world.business_date.isoformat()}

    @app.get("/catalogue")
    async def catalogue():
        return {"services": [asdict(service) for service in CATALOGUE]}

    # --- simulator controls --------------------------------------------------------
    # Not bus services: they let the console list synthetic customers, read the
    # bus-side audit and inject faults. A real bus has none of these.

    @app.get("/sim/customers")
    async def sim_customers():
        persona_of = {customer_id: name for name, customer_id in world.personas.items()}
        return {
            "customers": [
                {
                    "customer_id": c.customer_id,
                    "name": c.name,
                    "district": c.district,
                    "state": c.state,
                    "persona": persona_of.get(c.customer_id),
                }
                for c in world.customers.values()
            ]
        }

    @app.get("/sim/applications")
    async def sim_applications():
        """The scripted application for each persona."""
        return persona_applications(world)

    @app.get("/sim/applications/{customer_id}")
    async def sim_application(customer_id: str):
        """A plausible application for any customer."""
        if customer_id not in world.customers:
            return JSONResponse({"error": f"customer {customer_id} not found"}, status_code=404)
        for persona, application in persona_applications(world).items():
            if application["customer_id"] == customer_id:
                return application | {"persona": persona}
        return random_application(world, customer_id, random.Random(customer_id))

    @app.get("/sim/faults")
    async def sim_get_faults():
        return faults.to_dict()

    @app.put("/sim/faults")
    async def sim_put_faults(plan: dict[str, FaultSpec]):
        faults.replace({key: spec.model_dump() for key, spec in plan.items()})
        return faults.to_dict()

    @app.get("/sim/audit")
    async def sim_audit(case_id: str):
        """What the bus itself recorded for one case."""
        return {"records": audit.for_case(case_id)}

    @app.get("/sim/summary")
    async def sim_summary():
        return {
            "business_date": world.business_date.isoformat(),
            "customers": len(world.customers),
            "loans_booked": len(world.booked_loans),
            "loans_disbursed": len(world.disbursals),
        }

    # --- core banking -------------------------------------------------------------

    @route("cbs.customer.get.v1")
    async def get_customer(request: Request, customer_id: str):
        return _ok(request, cbs.get_customer(customer_id))

    @route("cbs.customer.open.v1")
    async def open_customer(request: Request, body: OpenCustomerRequest):
        return _ok(request, cbs.open_customer(body.model_dump()))

    @route("cbs.account.summary.v1")
    async def get_account_summary(request: Request, customer_id: str, months: int = 12):
        return _ok(request, cbs.account_summary(customer_id, months))

    @route("cbs.loans.list.v1")
    async def list_loans(request: Request, customer_id: str):
        return _ok(request, cbs.loans(customer_id))

    @route("cbs.campaign.extract.v1")
    async def campaign_extract(request: Request):
        return _ok(request, cbs.campaign_extract())

    @route("cbs.disbursal.create.v1")
    async def create_disbursal(request: Request, body: DisbursalRequest):
        return _ok(request, cbs.disburse(**body.model_dump()))

    # --- loan system --------------------------------------------------------------

    @route("los.loan.book.v1")
    async def book_loan(request: Request, body: BookLoanRequest):
        # The correlation ID is the case ID, which makes booking idempotent per case.
        return _ok(request, los.book_loan(request.state.correlation_id, **body.model_dump()))

    @route("los.loan.get.v1")
    async def get_loan(request: Request, loan_id: str):
        return _ok(request, los.get_loan(loan_id))

    # --- KYC ----------------------------------------------------------------------

    @route("kyc.ckyc.get.v1")
    async def get_ckyc(request: Request, pan: str):
        return _ok(request, kyc.get_ckyc(pan))

    @route("kyc.screening.create.v1")
    async def create_screening(request: Request, body: ScreeningRequest):
        return _ok(request, kyc.screen(body.name, body.pan))

    # --- external rails -----------------------------------------------------------

    @route("bureau.report.get.v1")
    async def get_bureau_report(request: Request, pan: str):
        return _ok(request, bureau.report(pan))

    @route("agri.land.get.v1")
    async def get_land(request: Request, farmer_id: str):
        return _ok(request, agri.land(farmer_id))

    @route("agri.crops.get.v1")
    async def get_crops(request: Request, farmer_id: str, season: str = "rabi"):
        return _ok(request, agri.crops(farmer_id, season))

    @route("agri.scale-of-finance.get.v1")
    async def get_scale_of_finance(request: Request, state: str, district: str, crop: str):
        return _ok(request, agri.scale_of_finance(state, district, crop))

    @route("agri.weather.get.v1")
    async def get_weather(request: Request, district: str):
        return _ok(request, watch.rainfall(district))

    @route("agri.crop-health.get.v1")
    async def get_crop_health(request: Request, farmer_id: str):
        return _ok(request, watch.crop_health(farmer_id))

    @route("agri.insurance.get.v1")
    async def get_insurance(request: Request, farmer_id: str, season: str = "rabi"):
        return _ok(request, insurance.policy(farmer_id, season))

    @route("aa.statements.get.v1")
    async def get_aa_statements(request: Request, pan: str):
        return _ok(request, aa.fetch(pan))

    # --- business registries ---------------------------------------------------------

    @route("biz.gst.get.v1")
    async def get_gst(request: Request, pan: str):
        return _ok(request, biz.gst_profile(pan))

    @route("biz.udyam.get.v1")
    async def get_udyam(request: Request, pan: str):
        return _ok(request, biz.udyam(pan))

    return app
