"""The audit log is a hash chain: any edit, deletion or reordering is detectable."""

from __future__ import annotations

import asyncio

import pytest

from agrisim.stores import MemoryStore, verify_chain
from agrisim.stores.base import GENESIS, chain_hash

pytestmark = pytest.mark.anyio


async def trail_of(n: int = 5) -> list[dict]:
    store = MemoryStore()
    for i in range(n):
        await store.audit("CASE-1", "journey.step", f"step {i}", detail={"i": i})
    return await store.audit_trail("CASE-1")


async def test_a_fresh_trail_verifies_and_links_back_to_the_start():
    trail = await trail_of()
    assert [record["seq"] for record in trail] == [1, 2, 3, 4, 5]
    assert trail[0]["prev_hash"] == GENESIS
    assert all(
        later["prev_hash"] == earlier["hash"]
        for earlier, later in zip(trail, trail[1:], strict=False)
    )
    assert verify_chain(trail) == {
        "ok": True,
        "records": 5,
        "broken_at": None,
        "head": trail[-1]["hash"],
    }


async def test_an_edited_record_breaks_the_chain_where_it_was_edited():
    trail = await trail_of()
    trail[2]["summary"] = "step 2, quietly improved"
    assert verify_chain(trail)["ok"] is False
    assert verify_chain(trail)["broken_at"] == 3


async def test_an_edit_cannot_be_hidden_by_rehashing_one_record():
    trail = await trail_of()
    trail[2]["detail"] = {"i": 999}
    trail[2]["hash"] = chain_hash(trail[2]["prev_hash"], trail[2])
    assert verify_chain(trail)["broken_at"] == 4, "the next record still points at the old hash"


async def test_a_deleted_or_reordered_record_breaks_the_chain():
    trail = await trail_of()
    assert verify_chain(trail[:2] + trail[3:])["broken_at"] == 4
    swapped = [trail[0], trail[2], trail[1], *trail[3:]]
    assert verify_chain(swapped)["ok"] is False


async def test_records_written_at_the_same_moment_still_form_one_chain():
    store = MemoryStore()
    await asyncio.gather(*(store.audit("CASE-1", "tool.call", f"call {i}") for i in range(40)))
    check = await store.verify_audit("CASE-1")
    assert check["ok"] and check["records"] == 40


async def test_each_case_has_its_own_chain():
    store = MemoryStore()
    await store.audit("CASE-1", "x", "one")
    await store.audit("CASE-2", "x", "two")
    assert [r["seq"] for r in await store.audit_trail("CASE-2")] == [1]
    assert (await store.verify_audit("CASE-1"))["records"] == 1


async def test_a_case_moves_status_only_from_the_status_expected():
    store = MemoryStore()
    await store.create_case({"case_id": "CASE-1", "status": "needs_review", "application": {}})
    assert await store.move_case("CASE-1", "needs_review", "running") is True
    assert await store.move_case("CASE-1", "needs_review", "running") is False
    assert (await store.get_case("CASE-1"))["status"] == "running"
    with pytest.raises(ValueError, match="not case columns"):
        await store.update_case("CASE-1", favourite_colour="mint")
