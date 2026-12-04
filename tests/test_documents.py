"""PDFs are flat files; the database holds their path and checksum, and an index of passages."""

from __future__ import annotations

import hashlib

import pytest

from agrisim.documents import HashingEmbedder, ensure_policy_library, search_policy
from agrisim.documents.ingest import chunk_pages, pdf_pages
from agrisim.documents.pdf import kfs_pdf, policy_pdf
from agrisim.documents.policy_texts import POLICY_LIBRARY
from agrisim.rules import bundled_rule_sets
from agrisim.stores import FileStore, MemoryStore

pytestmark = pytest.mark.anyio


def test_a_generated_pdf_reads_back_as_text():
    data = policy_pdf(POLICY_LIBRARY[0])
    assert data.startswith(b"%PDF")
    text = " ".join(pdf_pages(data))
    assert "CP-5.2" in text and "collateral" in text.lower()


def test_policy_text_is_split_clause_by_clause():
    chunks = chunk_pages(pdf_pages(policy_pdf(POLICY_LIBRARY[0])))
    headings = [chunk["heading"] for chunk in chunks if chunk["heading"]]
    assert "CP-5.2" in headings and len(headings) == len(set(headings))
    assert all(chunk["page"] >= 1 for chunk in chunks)


def test_the_key_fact_statement_states_the_terms():
    customer = {"name": "Ramesh Patel", "customer_id": "CUST-0001", "account_no": "SB00000001"}
    offer = {
        "amount": 100000.0, "annual_rate_pct": 8.5, "processing_fee": 500, "apr_pct": 9.5,
        "due_date": "2027-06-30", "tenor_months": 6, "cooling_off_days": 3,
        "repayment": "single payment after harvest",
    }  # fmt: skip
    text = " ".join(pdf_pages(kfs_pdf("CASE-1", customer, offer)))
    assert "Rs 1,00,000" in text and "8.5" in text and "9.5" in text and "Ramesh Patel" in text


def test_the_file_store_keeps_files_under_its_root(tmp_path):
    files = FileStore(tmp_path)
    saved = files.save("cases/CASE-1/memo.pdf", b"%PDF-demo")
    assert saved == {
        "path": "cases/CASE-1/memo.pdf",
        "sha256": hashlib.sha256(b"%PDF-demo").hexdigest(),
        "bytes": 9,
    }
    assert files.read("cases/CASE-1/memo.pdf") == b"%PDF-demo"
    for escape in ("../outside.pdf", "/etc/passwd", "cases/../../outside.pdf"):
        with pytest.raises(ValueError):
            files.path(escape)


def test_the_hashing_embedder_is_deterministic_and_unit_length():
    embedder = HashingEmbedder()
    first, second = (
        embedder._vector("collateral free limit"),
        embedder._vector("collateral free limit"),
    )
    assert first == second and len(first) == embedder.dim == 384
    assert abs(sum(x * x for x in first) - 1.0) < 1e-6


async def test_the_policy_library_is_written_indexed_and_not_indexed_twice(tmp_path):
    store, files, embedder = MemoryStore(), FileStore(tmp_path), HashingEmbedder()
    assert await ensure_policy_library(store, files, embedder) == len(POLICY_LIBRARY)
    assert await ensure_policy_library(store, files, embedder) == 0
    for doc in await store.list_documents(kind="policy"):
        assert hashlib.sha256(files.read(doc["path"])).hexdigest() == doc["sha256"]


async def test_a_policy_file_lost_from_disk_is_restored_on_the_next_start(tmp_path):
    store, files, embedder = MemoryStore(), FileStore(tmp_path), HashingEmbedder()
    await ensure_policy_library(store, files, embedder)
    lost = (await store.get_document(POLICY_LIBRARY[0]["doc_id"]))["path"]
    files.path(lost).unlink()
    assert await ensure_policy_library(store, files, embedder) == 1
    assert files.exists(lost)


async def test_every_rule_reason_finds_the_clause_it_cites(tmp_path):
    """The decision step shows the underwriter the policy clause behind each reason."""
    store, files, embedder = MemoryStore(), FileStore(tmp_path), HashingEmbedder()
    await ensure_policy_library(store, files, embedder)
    for rule_set in bundled_rule_sets():
        if rule_set["status"] != "active":
            continue
        for rule in rule_set["hard_stops"] + rule_set["referrals"]:
            hits = await search_policy(store, embedder, rule["text"], 5)
            cited = [hit["heading"] for hit in hits]
            assert rule["policy_ref"] in cited, (rule_set["_id"], rule["id"], cited)


async def test_a_policy_edit_is_indexed_again_on_the_next_start(tmp_path, monkeypatch):
    store, files, embedder = MemoryStore(), FileStore(tmp_path), HashingEmbedder()
    await ensure_policy_library(store, files, embedder)
    edited = [dict(doc) for doc in POLICY_LIBRARY]
    edited[0]["clauses"] = [*edited[0]["clauses"], ("CP-9.9", "New", "A new clause.")]
    monkeypatch.setattr("agrisim.documents.ingest.POLICY_LIBRARY", edited)
    assert await ensure_policy_library(store, files, embedder) == 1
