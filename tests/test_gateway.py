"""The tool gateway is the one door to the bank's systems, and it keeps the rules of the door."""

from __future__ import annotations

from datetime import timedelta

import pytest

from agrisim.journey import AGENT, ToolError, ToolRefused

pytestmark = pytest.mark.anyio

CASE = "CASE-GATE0001"


async def consent(platform, *data_types: str, days: int = 30, case_id: str = CASE) -> str:
    today = platform.settings.business_date
    record = {
        "consent_id": f"CNS-{case_id[-8:]}",
        "case_id": case_id,
        "customer_id": "CUST-0001",
        "purpose": "test",
        "data_types": list(data_types),
        "granted_at": today.isoformat(),
        "expires_on": (today + timedelta(days=days)).isoformat(),
        "revoked": False,
    }
    await platform.store.save_consent(record)
    return record["consent_id"]


async def test_the_gateway_knows_every_tool_and_what_each_may_do(platform):
    tools = {(tool.server, tool.name): tool for tool in platform.gateway.tools}
    assert len(tools) == 17
    writers = {name for (_, name), tool in tools.items() if not tool.read_only}
    assert writers == {"book_loan", "disburse_loan", "open_customer"}
    needs_consent = {name: tool.consent for (_, name), tool in tools.items() if tool.consent}
    assert needs_consent == {
        "get_ckyc_record": "ckyc",
        "get_bureau_report": "bureau",
        "get_land_record": "land_records",
        "get_crop_sown": "crop_registry",
        "get_crop_insurance": "crop_registry",
        "get_aa_statements": "bank_data",
        "get_gst_profile": "gst",
    }


async def test_an_agent_is_refused_every_write_tool(platform):
    call = platform.gateway.call
    with pytest.raises(ToolRefused):
        await call(
            "core-banking",
            "disburse_loan",
            {"customer_id": "CUST-0001", "account_no": "SB00000001", "loan_id": "L", "amount": 1},
            case_id=CASE,
            actor=AGENT,
        )
    assert not platform.world.disbursals
    refused = [r for r in await platform.store.audit_trail(CASE) if r["kind"] == "tool.refused"]
    assert len(refused) == 1 and refused[0]["actor"] == AGENT


async def test_the_tools_handed_to_an_agent_are_read_only_and_audited(platform):
    tools = {tool.name: tool for tool in platform.gateway.agent_tools(CASE)}
    assert len(tools) == 14
    assert not any(name.endswith(("disburse_loan", "book_loan")) for name in tools)

    customer = await tools["core_banking__get_customer"].ainvoke({"customer_id": "CUST-0001"})
    assert "Ramesh Patel" in str(customer)
    record = (await platform.store.audit_trail(CASE))[-1]
    assert (record["kind"], record["actor"]) == ("tool.call", AGENT)


async def test_a_consent_bound_tool_needs_a_consent_that_covers_it(platform):
    call, pan = platform.gateway.call, platform.world.customers["CUST-0001"].pan
    with pytest.raises(ToolRefused):  # no consent at all
        await call("credit-data", "get_bureau_report", {"pan": pan}, case_id=CASE)
    only_ckyc = await consent(platform, "ckyc")
    with pytest.raises(ToolRefused):  # consent exists but does not cover bureau data
        await call(
            "credit-data", "get_bureau_report", {"pan": pan}, case_id=CASE, consent_id=only_ckyc
        )
    covering = await consent(platform, "ckyc", "bureau")
    report = await call(
        "credit-data", "get_bureau_report", {"pan": pan}, case_id=CASE, consent_id=covering
    )
    assert report["found"] is True


async def test_a_consent_is_good_only_for_its_own_case_and_until_it_expires(platform):
    call, pan = platform.gateway.call, platform.world.customers["CUST-0001"].pan
    other_case = await consent(platform, "bureau", case_id="CASE-OTHER001")
    with pytest.raises(ToolRefused):
        await call(
            "credit-data", "get_bureau_report", {"pan": pan}, case_id=CASE, consent_id=other_case
        )
    expired = await consent(platform, "bureau", days=-1)
    with pytest.raises(ToolRefused):
        await call(
            "credit-data", "get_bureau_report", {"pan": pan}, case_id=CASE, consent_id=expired
        )


async def test_identifiers_are_masked_in_the_audit_trail(platform):
    pan = platform.world.customers["CUST-0001"].pan
    await platform.gateway.call(
        "customer-kyc", "screen_watchlists", {"name": "Ramesh Patel", "pan": pan}, case_id=CASE
    )
    record = (await platform.store.audit_trail(CASE))[-1]
    assert record["detail"]["args"]["pan"] == "*" * (len(pan) - 4) + pan[-4:]
    assert pan not in str(record)


async def test_a_bus_error_reaches_the_journey_with_its_code(platform):
    with pytest.raises(ToolError) as caught:
        await platform.gateway.call(
            "core-banking", "get_customer", {"customer_id": "CUST-9999"}, case_id=CASE
        )
    assert caught.value.code == "CBS-404" and not caught.value.transient
    failed = (await platform.store.audit_trail(CASE))[-1]
    assert failed["detail"]["ok"] is False and failed["detail"]["error"].startswith("CBS-404")
