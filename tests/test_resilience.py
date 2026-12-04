"""When things break: outages, time-outs, files that cannot be written, records that are missing."""

from __future__ import annotations

from dataclasses import replace

import pytest

from agrisim.errors import is_outage
from agrisim.journey import ToolError, paperwork
from agrisim.platform import _patiently, open_platform

pytestmark = pytest.mark.anyio

LAND = "agri.land.get.v1"
PAY = "cbs.disbursal.create.v1"


def fails(times: int | None = None, **more) -> dict:
    """A fault: fail the next `times` calls, or every call when `times` is None."""
    fault = {"latency_ms": 0, "fail_rate": 1.0 if times is None else 0.0, "status": 503}
    return fault | ({"fail_next": times} if times else {}) | more


async def run(platform, application):
    case_id = await platform.runner.open_case(application)
    return case_id, await platform.runner.run(case_id)


async def calls(platform, case_id: str, tool: str) -> list[dict]:
    trail = await platform.store.audit_trail(case_id)
    return [r["detail"] for r in trail if r["kind"] == "tool.call" and r["detail"]["tool"] == tool]


# --- failed calls and retries ---------------------------------------------------------


async def test_a_read_that_fails_twice_is_retried_and_the_case_goes_straight_through(
    platform, applications
):
    await platform.sim.set_faults({LAND: fails(2)})
    case_id, state = await run(platform, applications["green"])
    assert (await platform.store.get_case(case_id))["status"] == "disbursed"
    assert state["data_gaps"] == []
    attempts = await calls(platform, case_id, "get_land_record")
    assert [(a["attempt"], a["ok"], a["outage"]) for a in attempts] == [
        (1, False, True),
        (2, False, True),
        (3, True, False),
    ]
    summaries = [r["summary"] for r in await platform.store.audit_trail(case_id)]
    assert "agri-data.get_land_record failed: ESB-503 (attempt 1 of 3, trying again)" in summaries
    assert "agri-data.get_land_record ok (attempt 3 of 3)" in summaries
    bus = [r for r in await platform.sim.bus_audit(case_id) if r["service"] == LAND]
    assert [r["status"] for r in bus] == [503, 503, 200], "the bus saw every attempt"


async def test_a_read_that_keeps_failing_becomes_a_gap_for_a_person_not_a_guess(
    platform, applications
):
    await platform.sim.set_faults({"bureau.report.get.v1": fails()})
    case_id, state = await run(platform, applications["green"])
    assert state["data_gaps"] == ["credit bureau"] and state["waiting"]
    attempts = await calls(platform, case_id, "get_bureau_report")
    assert len(attempts) == 3 and not any(a["ok"] for a in attempts)
    assert "DATA_GAP" in {reason["code"] for reason in state["decision"]["reasons"]}


async def test_a_record_that_does_not_exist_is_not_retried(platform, applications):
    case_id, _ = await run(platform, applications["green"] | {"customer_id": "CUST-9999"})
    attempts = await calls(platform, case_id, "get_customer")
    assert len(attempts) == 1 and attempts[0]["outage"] is False


async def test_a_failed_payment_is_retried_by_the_step_and_pays_exactly_once(
    platform, applications
):
    """The gateway never re-sends a write. The step does, and the bank's keys make it safe."""
    await platform.sim.set_faults({PAY: fails(1)})
    case_id, _ = await run(platform, applications["green"])
    assert (await platform.store.get_case(case_id))["status"] == "disbursed"
    payments = await calls(platform, case_id, "disburse_loan")
    assert [(p["attempt"], p["attempts_allowed"], p["ok"]) for p in payments] == [
        (1, 1, False),
        (1, 1, True),
    ]
    assert len(await calls(platform, case_id, "book_loan")) == 2, "the step ran twice"
    assert len(platform.world.booked_loans) == 1 and len(platform.world.disbursals) == 1


async def test_a_call_that_hangs_is_cut_off_and_treated_as_an_outage(settings, applications):
    impatient = replace(settings, tool_timeout_s=0.15)
    async with open_platform(impatient) as platform:
        await platform.sim.set_faults({"bureau.report.get.v1": fails(0, latency_ms=700)})
        case_id, state = await run(platform, applications["green"])
        attempts = await calls(platform, case_id, "get_bureau_report")
        assert len(attempts) == 3
        assert all(a["error"].startswith("MCP-TIMEOUT") and a["outage"] for a in attempts)
        assert state["data_gaps"] == ["credit bureau"]
        # the connection was renewed after each time-out, and other tools still work
        await platform.sim.set_faults({})
        other, _ = await run(platform, applications["green"])
        assert (await platform.store.get_case(other))["status"] == "disbursed"


async def test_a_stopped_case_is_picked_up_from_its_last_saved_step(platform, applications):
    await platform.sim.set_faults({"cbs.customer.get.v1": fails()})
    case_id, _ = await run(platform, applications["green"])
    case = await platform.store.get_case(case_id)
    failure = (await platform.store.audit_trail(case_id))[-1]
    assert case["status"] == "failed" and failure["kind"] == "case.failed"
    assert "CBS-503" in failure["summary"] or "ESB-503" in failure["summary"]

    await platform.sim.set_faults({})
    await platform.runner.retry(case_id)
    assert (await platform.store.get_case(case_id))["status"] == "disbursed"
    kinds = [r["kind"] for r in await platform.store.audit_trail(case_id)]
    assert kinds.count("consent.granted") == 1, "finished steps are not run again"


def test_outages_are_told_apart_from_mistakes():
    assert is_outage(ConnectionRefusedError("refused"))
    assert is_outage(TimeoutError())
    assert is_outage(ToolError("AGRI-503", "down")) and is_outage(ToolError("MCP-TIMEOUT", "slow"))
    assert not is_outage(ToolError("CBS-404", "no such customer"))
    assert not is_outage(ValueError("bad amount"))
    assert not is_outage(ConnectionError("FATAL: password authentication failed for user x"))

    class OperationalError(Exception):  # stands in for the database driver's error
        pass

    assert is_outage(OperationalError("connection refused"))
    assert not is_outage(OperationalError('database "nope" does not exist'))


async def test_start_up_waits_for_a_store_that_is_still_coming_up():
    attempts = []

    async def connect():
        attempts.append(1)
        if len(attempts) < 3:
            raise ConnectionRefusedError("not yet")
        return "connected"

    assert await _patiently("the database", connect, wait=30) == "connected"
    assert len(attempts) == 3

    async def misconfigured():
        raise ValueError("no such setting")

    with pytest.raises(ValueError):  # a mistake is reported at once, not waited on
        await _patiently("the database", misconfigured, wait=30)

    async def never():
        raise ConnectionRefusedError("still down")

    with pytest.raises(ConnectionError, match="did not answer within 1 s"):
        await _patiently("the database", never, wait=1)


# --- missing records -------------------------------------------------------------------


async def test_a_missing_central_kyc_record_sends_the_case_to_a_person(platform, applications):
    pan = platform.world.customers["CUST-0001"].pan
    del platform.world.ckyc[pan]
    case_id, state = await run(platform, applications["green"])
    reasons = {reason["code"] for reason in state["decision"]["reasons"]}
    assert "CKYC_NOT_FOUND" in reasons and state["waiting"]
    assert state["data_gaps"] == [], "an absent record is an answer, not an outage"
    assert len(await calls(platform, case_id, "get_ckyc_record")) == 1


# --- paperwork that cannot be written, or has gone -----------------------------------------


def break_saving(platform, monkeypatch, ending: str) -> None:
    real = platform.files.save

    def save(relative: str, data: bytes) -> dict:
        if relative.endswith(ending):
            raise OSError(28, "No space left on device")
        return real(relative, data)

    monkeypatch.setattr(platform.files, "save", save)


async def test_a_sanction_letter_that_cannot_be_written_does_not_strand_a_paid_loan(
    platform, applications, monkeypatch
):
    break_saving(platform, monkeypatch, "sanction-letter.pdf")
    case_id, _ = await run(platform, applications["green"])
    assert (await platform.store.get_case(case_id))["status"] == "disbursed"
    assert len(platform.world.disbursals) == 1
    trail = await platform.store.audit_trail(case_id)
    failed = next(r for r in trail if r["kind"] == "document.failed")
    assert "Sanction letter could not be stored" in failed["summary"]

    # the letter is on record as missing, and can be made again once the disk is back
    monkeypatch.undo()
    doc = await platform.store.get_document(f"{case_id}-sanction_letter")
    assert doc["bytes"] == 0 and not platform.files.exists(doc["path"])
    state = await platform.runner.state(case_id)
    renewed = await paperwork.restore(
        platform.store, platform.files, doc, state, actor="uw@example.com"
    )
    assert platform.files.read(renewed["path"]).startswith(b"%PDF") and renewed["bytes"] > 0
    assert (await platform.store.audit_trail(case_id))[-1]["kind"] == "document.restored"
    assert (await platform.store.verify_audit(case_id))["ok"]


async def test_a_memo_pdf_that_cannot_be_written_still_reaches_the_underwriter(
    platform, applications, monkeypatch
):
    break_saving(platform, monkeypatch, "credit-memo.pdf")
    case_id, state = await run(platform, applications["amber-thin-file"])
    assert state["waiting"] and state["memo"].startswith("## Credit memo")


async def test_without_a_key_fact_statement_no_offer_is_put_and_no_money_moves(
    platform, applications, monkeypatch
):
    break_saving(platform, monkeypatch, "key-fact-statement.pdf")
    case_id, _ = await run(platform, applications["green"])
    assert (await platform.store.get_case(case_id))["status"] == "failed"
    assert not platform.world.booked_loans

    monkeypatch.undo()
    await platform.runner.retry(case_id)
    assert (await platform.store.get_case(case_id))["status"] == "disbursed"
    assert len(platform.world.disbursals) == 1


async def test_a_file_lost_from_disk_is_rebuilt_from_the_case(platform, applications):
    case_id, _ = await run(platform, applications["green"])
    doc = await platform.store.get_document(f"{case_id}-kfs")
    platform.files.path(doc["path"]).unlink()
    state = await platform.runner.state(case_id)
    renewed = await paperwork.restore(platform.store, platform.files, doc, state, actor="tester")
    assert platform.files.exists(doc["path"])
    restored = (await platform.store.audit_trail(case_id))[-1]
    assert restored["kind"] == "document.restored" and restored["actor"] == "tester"
    assert restored["detail"]["previous_sha256"] == doc["sha256"]
    assert restored["detail"]["sha256"] == renewed["sha256"]


async def test_a_file_the_applicant_sent_cannot_be_invented_again(platform):
    upload = {"kind": paperwork.UPLOAD, "case_id": "CASE-1", "title": "Land record", "path": "x"}
    with pytest.raises(paperwork.CannotRebuild, match="only the applicant has the original"):
        await paperwork.restore(platform.store, platform.files, upload, {}, actor="tester")
