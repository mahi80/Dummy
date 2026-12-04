"""The simulated service bus enforces who may call what, and records every call."""

from __future__ import annotations

import httpx
import pytest

from agrisim.audit import JsonlLog
from agrisim.config import consumer_token
from agrisim.esb import Fault, FaultPlan, create_esb_app
from agrisim.world import build_world

pytestmark = pytest.mark.anyio


def headers(consumer: str, case_id: str = "CASE-TEST0001", consent_id: str | None = None) -> dict:
    result = {
        "X-Correlation-Id": case_id,
        "X-Consumer-Id": consumer,
        "Authorization": f"Bearer {consumer_token(consumer)}",
    }
    if consent_id:
        result["X-Consent-Id"] = consent_id
    return result


@pytest.fixture
async def bus(tmp_path):
    world = build_world(7, 0)
    log = JsonlLog(tmp_path / "bus.jsonl")
    faults = FaultPlan()
    app = create_esb_app(world, log, faults)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://esb") as client:
        yield client, world, log, faults


async def test_a_permitted_call_returns_an_envelope(bus):
    client, world, _, _ = bus
    response = await client.get("/cbs/v1/customers/CUST-0001", headers=headers("mcp:core-banking"))
    assert response.status_code == 200
    body = response.json()
    assert body["header"]["service"] == "cbs.customer.get.v1"
    assert body["header"]["correlationId"] == "CASE-TEST0001"
    assert body["body"]["name"] == world.customers["CUST-0001"].name


async def test_a_consumer_cannot_call_another_family_of_services(bus):
    client, *_ = bus
    response = await client.get("/cbs/v1/customers/CUST-0001", headers=headers("mcp:agri-data"))
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "ESB-403"


async def test_a_call_needs_the_consumers_token_and_a_case_id(bus):
    client, *_ = bus
    wrong_token = headers("mcp:core-banking") | {"Authorization": "Bearer nope"}
    assert (await client.get("/cbs/v1/customers/CUST-0001", headers=wrong_token)).status_code == 401
    no_case = headers("mcp:core-banking")
    del no_case["X-Correlation-Id"]
    assert (await client.get("/cbs/v1/customers/CUST-0001", headers=no_case)).status_code == 400


async def test_consent_bound_services_refuse_calls_without_a_consent_id(bus):
    client, world, _, _ = bus
    pan = world.customers["CUST-0001"].pan
    refused = await client.get(f"/bureau/v1/reports/{pan}", headers=headers("mcp:credit-data"))
    assert refused.status_code == 403
    allowed = await client.get(
        f"/bureau/v1/reports/{pan}", headers=headers("mcp:credit-data", consent_id="CNS-1")
    )
    assert allowed.status_code == 200


async def test_disbursal_only_goes_to_the_borrowers_own_account_and_only_once(bus):
    client, world, _, _ = bus
    los, cbs = headers("mcp:loan-system"), headers("mcp:core-banking")
    booking = {
        "case_id": "CASE-TEST0001", "customer_id": "CUST-0001", "product": "crop-loan",
        "amount": 50000, "annual_rate_pct": 9.0, "due_date": "2027-06-30",
    }  # fmt: skip
    loan = (await client.post("/los/v1/loans", headers=los, json=booking)).json()["body"]
    again = (await client.post("/los/v1/loans", headers=los, json=booking)).json()["body"]
    assert again["loan_id"] == loan["loan_id"], "booking twice for one case gives one loan"
    assert len(world.booked_loans) == 1

    pay = {"customer_id": "CUST-0001", "loan_id": loan["loan_id"], "amount": 50000}
    someone_else = world.customers["CUST-0002"].account_no
    wrong = await client.post(
        "/cbs/v1/disbursals", headers=cbs, json=pay | {"account_no": someone_else}
    )
    assert wrong.status_code == 422

    own = world.customers["CUST-0001"].account_no
    first = await client.post("/cbs/v1/disbursals", headers=cbs, json=pay | {"account_no": own})
    second = await client.post("/cbs/v1/disbursals", headers=cbs, json=pay | {"account_no": own})
    assert first.json()["body"]["duplicate"] is False
    assert second.json()["body"]["duplicate"] is True
    assert len(world.disbursals) == 1


async def test_every_bus_call_is_logged_with_its_case(bus):
    client, _, log, _ = bus
    await client.get("/cbs/v1/customers/CUST-0001", headers=headers("mcp:core-banking", "CASE-A"))
    await client.get("/cbs/v1/customers/CUST-0404", headers=headers("mcp:core-banking", "CASE-A"))
    await client.get("/cbs/v1/customers/CUST-0002", headers=headers("mcp:core-banking", "CASE-B"))
    records = log.for_case("CASE-A")
    assert [r["status"] for r in records] == [200, 404]
    assert {r["consumer"] for r in records} == {"mcp:core-banking"}


async def test_an_injected_fault_fails_only_the_named_service(bus):
    client, _, _, faults = bus
    faults.replace({"agri.land.get.v1": {"latency_ms": 0, "fail_rate": 1.0, "status": 503}})
    agri = headers("mcp:agri-data", consent_id="CNS-1")
    assert (await client.get("/agri/v1/land/FRM-0001", headers=agri)).status_code == 503
    assert (await client.get("/agri/v1/crops/FRM-0001", headers=agri)).status_code == 200


def test_the_most_specific_fault_wins():
    plan = FaultPlan({"*": Fault(latency_ms=5), "agri.*": Fault(10), "agri.land.get.v1": Fault(20)})
    assert plan.lookup("agri.land.get.v1").latency_ms == 20
    assert plan.lookup("agri.crops.get.v1").latency_ms == 10
    assert plan.lookup("cbs.customer.get.v1").latency_ms == 5
