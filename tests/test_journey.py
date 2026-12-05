"""The crop-loan journey end to end, on the in-process platform."""

from __future__ import annotations

import pytest

from agrisim.journey import ReviewError

pytestmark = pytest.mark.anyio

# persona -> (lane, where the case rests before any review, reason codes that must show)
EXPECTED = {
    "green": ("green", "disbursed", set()),
    "amber-ticket": ("amber", "needs_review", {"ABOVE_COLLATERAL_FREE_CAP"}),
    "amber-thin-file": ("amber", "needs_review", {"SCORE_GREY_ZONE"}),
    "amber-land-name": ("amber", "needs_review", {"LAND_NAME_MISMATCH"}),
    "decline-watchlist": ("decline", "declined", {"WATCHLIST_HIT"}),
    "decline-write-off": ("decline", "declined", {"BUREAU_WRITE_OFF"}),
    "rail-down": ("amber", "needs_review", {"DATA_GAP"}),
    "amber-kyc-due": ("amber", "needs_review", {"KYC_UPDATE_DUE"}),
    "green-capped": ("green", "disbursed", {"OFFER_CAPPED"}),
}

OFFICER = "underwriter@example.com"


async def run(platform, application, persona=None):
    case_id = await platform.runner.open_case(application, persona=persona, created_by="test")
    return case_id, await platform.runner.run(case_id)


@pytest.mark.parametrize("persona", sorted(EXPECTED))
async def test_each_scripted_applicant_lands_in_its_lane(platform, applications, persona):
    lane, status, reasons = EXPECTED[persona]
    case_id, state = await run(platform, applications[persona], persona)
    case = await platform.store.get_case(case_id)
    assert (case["lane"], case["status"]) == (lane, status)
    assert reasons <= {reason["code"] for reason in state["decision"]["reasons"]}
    assert state["waiting"] is (status == "needs_review")
    assert (await platform.store.verify_audit(case_id))["ok"]


async def test_a_clean_file_is_paid_with_no_person_involved(platform, applications):
    case_id, state = await run(platform, applications["green"])
    world = platform.world
    assert state["offer"]["amount"] == 100_000
    assert state["loan"]["loan_id"] in world.booked_loans
    assert world.disbursals[state["loan"]["loan_id"]]["amount"] == 100_000
    kinds = [record["kind"] for record in await platform.store.audit_trail(case_id)]
    assert "review.requested" not in kinds
    assert kinds[-2:] == ["loan.disbursed", "case.closed"]
    documents = {doc["kind"] for doc in await platform.store.list_documents(case_id=case_id)}
    assert documents == {"kfs", "sanction_letter"}


async def test_the_offer_never_exceeds_what_the_verified_land_supports(platform, applications):
    _, state = await run(platform, applications["green-capped"])
    limit = state["decision"]["limit"]
    assert (
        state["offer"]["amount"]
        == limit["eligible"]
        < applications["green-capped"]["requested_amount"]
    )


async def test_a_declined_applicant_gets_reasons_and_no_money_moves(platform, applications):
    case_id, state = await run(platform, applications["decline-watchlist"])
    assert "cannot offer this loan" in state["notice"]
    assert "could not complete the checks" in state["notice"]
    assert "sanctions" not in state["notice"], "the applicant is never told of a watchlist match"
    reasons = [reason["text"] for reason in state["decision"]["reasons"]]
    assert any("sanctions" in text for text in reasons), "staff still see the real reason"
    assert not platform.world.booked_loans and not platform.world.disbursals
    assert not await platform.store.list_documents(case_id=case_id)


async def test_an_underwriter_approval_pays_out_under_their_name(platform, applications):
    case_id, state = await run(platform, applications["amber-thin-file"])
    assert state["memo"].startswith("## Credit memo")
    state = await platform.runner.review(
        case_id, action="approve", officer=OFFICER, note="Visited the farm"
    )
    case = await platform.store.get_case(case_id)
    assert (case["status"], case["amount"]) == ("disbursed", 60_000)
    trail = await platform.store.audit_trail(case_id)
    review = next(record for record in trail if record["kind"] == "review.submitted")
    assert review["actor"] == OFFICER
    assert review["detail"]["note"] == "Visited the farm"
    paid = next(record for record in trail if record["kind"] == "loan.disbursed")
    assert paid["detail"]["approved_by"] == OFFICER


async def test_an_underwriter_rejection_declines_and_moves_no_money(platform, applications):
    case_id, _ = await run(platform, applications["amber-kyc-due"])
    state = await platform.runner.review(
        case_id, action="reject", officer=OFFICER, note="KYC documents are out of date"
    )
    assert (await platform.store.get_case(case_id))["status"] == "declined"
    assert "KYC documents are out of date" in state["notice"]
    assert not platform.world.disbursals


async def test_a_review_is_checked_before_it_is_applied(platform, applications):
    case_id, _ = await run(platform, applications["amber-ticket"])
    review = platform.runner.review
    with pytest.raises(ReviewError, match="cannot exceed"):
        await review(case_id, action="approve", officer=OFFICER, amount=9_000_000)
    with pytest.raises(ReviewError, match="Say why"):
        await review(case_id, action="reject", officer=OFFICER, note="  ")
    with pytest.raises(ReviewError, match="Choose approve or reject"):
        await review(case_id, action="escalate", officer=OFFICER)
    with pytest.raises(ReviewError, match="identity"):
        await review(case_id, action="approve", officer=" ")
    # none of the refused attempts moved the case
    assert (await platform.store.get_case(case_id))["status"] == "needs_review"


async def test_a_case_can_be_decided_only_once(platform, applications):
    case_id, _ = await run(platform, applications["amber-ticket"])
    await platform.runner.review(case_id, action="approve", officer=OFFICER, amount=200_000)
    with pytest.raises(ReviewError, match="not waiting"):
        await platform.runner.review(case_id, action="reject", officer="late@example.com", note="x")
    assert len(platform.world.disbursals) == 1


async def test_two_underwriters_cannot_both_claim_a_case(platform, applications):
    case_id, _ = await run(platform, applications["amber-ticket"])
    prepare = platform.runner.prepare_review
    answer = await prepare(case_id, action="approve", officer=OFFICER, amount=200_000)
    with pytest.raises(ReviewError, match="already decided"):
        await prepare(case_id, action="reject", officer="second@example.com", note="too slow")
    await platform.runner.resume(case_id, answer)
    assert (await platform.store.get_case(case_id))["status"] == "disbursed"


async def test_approving_above_the_collateral_free_limit_marks_security_needed(
    platform, applications
):
    case_id, _ = await run(platform, applications["amber-ticket"])
    state = await platform.runner.review(case_id, action="approve", officer=OFFICER, amount=350_000)
    assert state["offer"]["security_required"] is True


async def test_a_source_outage_sends_the_case_to_a_person_instead_of_guessing(
    platform, applications
):
    case_id, state = await run(platform, applications["rail-down"])
    assert state["data_gaps"] == ["land records"]
    assert state["decision"]["limit"] is None and state["decision"]["offer"] is None
    with pytest.raises(ReviewError, match="No limit could be worked out"):
        await platform.runner.review(case_id, action="approve", officer=OFFICER, amount=40_000)
    await platform.runner.review(
        case_id, action="approve", officer=OFFICER, amount=40_000, note="Land papers seen at branch"
    )
    assert (await platform.store.get_case(case_id))["amount"] == 40_000


async def test_without_consent_nothing_is_pulled(platform, applications):
    application = applications["green"] | {
        "consents": dict.fromkeys(applications["green"]["consents"], False)
    }
    case_id, state = await run(platform, application)
    assert (await platform.store.get_case(case_id))["status"] == "consent_required"
    kinds = {record["kind"] for record in await platform.store.audit_trail(case_id)}
    assert "tool.call" not in kinds
    assert await platform.sim.bus_audit(case_id) == []


async def test_an_offer_the_borrower_declines_books_nothing(platform, applications):
    case_id, _ = await run(platform, applications["green"] | {"accepts_offer": False})
    assert (await platform.store.get_case(case_id))["status"] == "offer_not_accepted"
    assert not platform.world.booked_loans


async def test_an_unknown_customer_stops_at_kyc(platform, applications):
    case_id, state = await run(platform, applications["green"] | {"customer_id": "CUST-9999"})
    assert (await platform.store.get_case(case_id))["status"] == "unknown_customer"
    assert "CUST-9999" in state["notice"]


async def test_a_failed_payout_can_be_retried_without_paying_twice(platform, applications):
    """The loan is booked, the payment call fails, and the retry finishes the job once."""
    await platform.sim.set_faults(
        {"cbs.disbursal.create.v1": {"latency_ms": 0, "fail_rate": 1.0, "status": 503}}
    )
    case_id, _ = await run(platform, applications["green"])
    assert (await platform.store.get_case(case_id))["status"] == "failed"
    assert len(platform.world.booked_loans) == 1 and not platform.world.disbursals

    await platform.sim.set_faults({})
    await platform.runner.retry(case_id)
    assert (await platform.store.get_case(case_id))["status"] == "disbursed"
    assert len(platform.world.booked_loans) == 1 and len(platform.world.disbursals) == 1
    assert (await platform.store.verify_audit(case_id))["ok"]


async def test_the_bus_and_the_audit_trail_agree_on_what_was_called(platform, applications):
    case_id, _ = await run(platform, applications["green"])
    trail = await platform.store.audit_trail(case_id)
    tool_calls = [record for record in trail if record["kind"] == "tool.call"]
    bus_calls = await platform.sim.bus_audit(case_id)
    assert len(tool_calls) == len(bus_calls) == 12  # with the crop insurance check
    assert {call["case_id"] for call in bus_calls} == {case_id}


async def test_a_waiting_status_never_shows_before_its_pause_is_saved(platform, applications):
    """Pages read a case's status and its pause separately, so the status must come second.

    Otherwise a page can find "waiting for you" with nothing yet to answer, and come
    to rest without its form.
    """
    waits_for = {"needs_documents": "documents", "needs_review": "review", "offer_made": "offer"}
    store, runner = platform.store, platform.runner
    update_case, move_case = store.update_case, store.move_case
    seen: list[tuple[str, str | None]] = []

    async def watch(case_id: str, status: str | None) -> None:
        if status in waits_for:
            seen.append((status, (await runner.state(case_id))["waiting_on"]))

    async def watched_update(case_id, **fields):
        await watch(case_id, fields.get("status"))
        return await update_case(case_id, **fields)

    async def watched_move(case_id, expect, to):
        await watch(case_id, to)
        return await move_case(case_id, expect, to)

    store.update_case, store.move_case = watched_update, watched_move

    # A chat application that passes through all three pauses.
    by_chat = applications["rail-down"] | {"interactive": True, "accepts_offer": None}
    case_id = await runner.open_case(by_chat, created_by="test")
    await runner.run(case_id)
    answer = await runner.prepare_documents(case_id, supplied={"land_record": None})
    await runner.resume(case_id, answer)
    await runner.review(case_id, action="approve", officer=OFFICER, amount=30_000, note="Seen")
    await runner.resume(case_id, await runner.prepare_offer_answer(case_id, accept=True))

    assert (await store.get_case(case_id))["status"] == "disbursed"
    assert seen == [(status, who) for status, who in waits_for.items()], seen
