"""PostgreSQL as the database and the vector store.

Skipped unless AGRISIM_TEST_DATABASE_URL points at a PostgreSQL with pgvector.
Each run works inside its own schema and drops it afterwards.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace

import psycopg
import pytest

from agrisim.documents import HashingEmbedder
from agrisim.documents.policy_texts import POLICY_LIBRARY
from agrisim.platform import open_platform
from agrisim.stores.postgres import PgStore

pytestmark = pytest.mark.anyio


@pytest.fixture
async def pg(pg_url):
    store = PgStore(pg_url)
    await store.setup()
    yield store
    await store.close()


@pytest.fixture
def pg_settings(settings, pg_url):
    return replace(settings, database_url=pg_url)


async def test_setup_is_repeatable_and_reports_the_server(pg):
    await pg.setup()
    assert "PostgreSQL" in await pg.ping() and "pgvector" in await pg.ping()


async def test_the_audit_table_refuses_edits_deletions_and_truncation(pg):
    await pg.audit("CASE-PGAUDIT1", "journey.step", "first")
    await pg.audit("CASE-PGAUDIT1", "journey.step", "second")
    statements = (
        "UPDATE audit_log SET summary = 'rewritten' WHERE case_id = 'CASE-PGAUDIT1'",
        "DELETE FROM audit_log WHERE case_id = 'CASE-PGAUDIT1'",
        "TRUNCATE audit_log",
    )
    for statement in statements:
        with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
            async with pg.pool.connection() as conn:
                await conn.execute(statement)
    check = await pg.verify_audit("CASE-PGAUDIT1")
    assert check["ok"] and check["records"] == 2


async def test_concurrent_audit_writes_form_one_unbroken_chain(pg):
    await asyncio.gather(*(pg.audit("CASE-PGAUDIT2", "tool.call", f"call {i}") for i in range(30)))
    trail = await pg.audit_trail("CASE-PGAUDIT2")
    assert [record["seq"] for record in trail] == list(range(1, 31))
    assert (await pg.verify_audit("CASE-PGAUDIT2"))["ok"]


async def test_a_case_status_moves_atomically(pg):
    await pg.create_case(
        {"case_id": "CASE-PGMOVE01", "customer_id": "CUST-0001", "requested_amount": 1000.0,
         "status": "needs_review", "application": {}}
    )  # fmt: skip
    results = await asyncio.gather(
        *(pg.move_case("CASE-PGMOVE01", "needs_review", "running") for _ in range(8))
    )
    assert sorted(results) == [False] * 7 + [True], "exactly one claim wins"


async def test_vector_search_returns_the_nearest_passage(pg):
    embedder = HashingEmbedder()
    texts = {
        "A": "Loans above the collateral-free limit need security.",
        "B": "Periodic KYC update is due every ten years for low risk customers.",
        "C": "The crop-sown registry confirms what the farmer planted this season.",
    }
    await pg.add_document(
        {"doc_id": "doc-vec", "case_id": None, "kind": "test", "title": "Vector test",
         "pages": 1, "path": "policy/vec.pdf", "sha256": "0" * 64, "bytes": 1}
    )  # fmt: skip
    vectors = await embedder.embed(list(texts.values()))
    await pg.replace_chunks(
        "doc-vec",
        [
            {"chunk_index": i, "page": 1, "heading": key, "content": text, "embedding": vector}
            for i, ((key, text), vector) in enumerate(zip(texts.items(), vectors, strict=True))
        ],
    )
    [query] = await embedder.embed(["when is the KYC update due"])
    hits = await pg.search_chunks(query, 2)
    assert hits[0]["heading"] == "B" and hits[0]["score"] > hits[1]["score"]


async def test_a_paused_case_survives_a_restart_and_resumes(pg_settings):
    """Pause for an underwriter in one platform; finish the case from a second one."""
    async with open_platform(pg_settings) as first:
        applications = await first.sim.persona_applications()
        case_id = await first.runner.open_case(applications["amber-land-name"])
        state = await first.runner.run(case_id)
        assert state["waiting"]
        assert await first.store.count_chunks() > 30

    async with open_platform(pg_settings) as second:
        assert second.store.backend == "postgresql"
        state = await second.runner.state(case_id)
        assert state["waiting"] and state["memo"].startswith("## Credit memo")
        assert [case["case_id"] for case in await second.runner.waiting_cases()] == [case_id]

        await second.runner.review(
            case_id, action="approve", officer="uw@example.com", note="Mutation entry seen"
        )
        case = await second.store.get_case(case_id)
        assert (case["status"], float(case["amount"])) == ("disbursed", 120_000.0)
        check = await second.store.verify_audit(case_id)
        assert check["ok"] and check["records"] >= 20
        kinds = {doc["kind"] for doc in await second.store.list_documents(case_id=case_id)}
        assert kinds == {"credit_memo", "kfs", "sanction_letter"}
        for doc in await second.store.list_documents(case_id=case_id):
            assert second.files.exists(doc["path"])


async def test_policy_files_lost_from_disk_come_back_on_the_next_start(pg_settings):
    """A host without a persistent disk loses the files; the records in the database remain."""
    async with open_platform(pg_settings) as first:
        path = (await first.store.get_document(POLICY_LIBRARY[0]["doc_id"]))["path"]
        lost = first.files.path(path)
        assert lost.exists()
        lost.unlink()
    async with open_platform(pg_settings) as second:
        assert second.files.exists(path)
        assert len(await second.store.list_documents(kind="policy")) == len(POLICY_LIBRARY)


async def test_a_case_waiting_on_the_applicant_survives_a_restart(pg_settings):
    """The applicant can be asked for papers today and answer tomorrow, from a fresh process."""
    async with open_platform(pg_settings) as first:
        applications = await first.sim.persona_applications()
        ask = applications["rail-down"] | {"interactive": True, "accepts_offer": None}
        case_id = await first.runner.open_case(ask)
        state = await first.runner.run(case_id)
        assert state["waiting_on"] == "documents"
        assert [r["key"] for r in state["requests"]] == ["land_record"]
        assert (await first.store.get_case(case_id))["status"] == "needs_documents"

    async with open_platform(pg_settings) as second:
        runner = second.runner
        answer = await runner.prepare_documents(case_id, supplied={"land_record": None})
        state = await runner.resume(case_id, answer)
        assert state["waiting_on"] == "review"
        await runner.review(
            case_id, action="approve", officer="uw@example.com", amount=30_000, note="Branch visit"
        )
        assert (await second.store.get_case(case_id))["status"] == "offer_made"

    async with open_platform(pg_settings) as third:
        answer = await third.runner.prepare_offer_answer(case_id, accept=True)
        await third.runner.resume(case_id, answer)
        case = await third.store.get_case(case_id)
        assert (case["status"], float(case["amount"])) == ("disbursed", 30_000.0)
        assert (await third.store.verify_audit(case_id))["ok"]
