"""What the platform asks of its database, and the audit hash chain.

Two stores implement `Store`: PostgreSQL (what Docker and Render run) and an
in-memory one (unit tests and the no-setup demo). The audit log is append-only
and hash-chained per case: each record's hash covers the record before it, so an
edited, deleted or reordered record breaks the chain and `verify_audit` shows where.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Protocol

EMBEDDING_DIM = 384
GENESIS = "0" * 64

# Case statuses. A case rests in every status except "running".
RUNNING, NEEDS_REVIEW = "running", "needs_review"
NEEDS_DOCUMENTS, OFFER_MADE = "needs_documents", "offer_made"  # the applicant's move
DISBURSED, DECLINED = "disbursed", "declined"
INTAKE = "intake"  # an applicant is still talking to the chat; nothing has been submitted
RESTING = (NEEDS_REVIEW, NEEDS_DOCUMENTS, OFFER_MADE, DISBURSED, DECLINED, "consent_required",
           "offer_not_accepted", "unknown_customer", "failed")  # fmt: skip

# What a case record carries (the journey's own state lives in the graph checkpoint).
CASE_COLUMNS = (
    "case_id", "created_by", "customer_id", "customer_name", "district", "persona", "crop",
    "acres", "requested_amount", "status", "lane", "amount", "application", "product",
)  # fmt: skip


def canonical(value: Any) -> str:
    """One fixed JSON text for a value, so the same record always hashes the same."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def normalise(detail: dict | None) -> dict:
    """Reduce a detail payload to plain JSON types before it is hashed and stored."""
    return json.loads(canonical(detail or {}))


def chain_hash(prev_hash: str, record: dict) -> str:
    fields = ("case_id", "seq", "ts", "actor", "kind", "summary", "detail")
    body = canonical([record[field] for field in fields])
    return hashlib.sha256(f"{prev_hash}|{body}".encode()).hexdigest()


def verify_chain(records: list[dict]) -> dict:
    """Check a case's audit records, oldest first. Reports the first broken record."""
    prev = GENESIS
    for position, record in enumerate(records, start=1):
        intact = (
            record["seq"] == position
            and record["prev_hash"] == prev
            and record["hash"] == chain_hash(prev, record)
        )
        if not intact:
            return {"ok": False, "records": len(records), "broken_at": record["seq"]}
        prev = record["hash"]
    return {"ok": True, "records": len(records), "broken_at": None, "head": prev}


class Store(Protocol):
    backend: str

    async def setup(self) -> None: ...
    async def close(self) -> None: ...
    async def ping(self) -> str: ...

    async def create_case(self, case: dict) -> None: ...
    async def update_case(self, case_id: str, **fields: Any) -> None: ...
    async def move_case(self, case_id: str, expect: str, to: str) -> bool: ...
    async def get_case(self, case_id: str) -> dict | None: ...
    async def list_cases(self, limit: int = 200) -> list[dict]: ...

    async def save_consent(self, consent: dict) -> None: ...
    async def get_consent(self, consent_id: str) -> dict | None: ...

    async def audit(
        self,
        case_id: str,
        kind: str,
        summary: str,
        *,
        actor: str = "system",
        detail: dict | None = None,
    ) -> dict: ...
    async def audit_trail(self, case_id: str) -> list[dict]: ...
    async def verify_audit(self, case_id: str) -> dict: ...

    async def add_document(self, doc: dict) -> dict: ...
    async def get_document(self, doc_id: str) -> dict | None: ...
    async def list_documents(
        self, *, case_id: str | None = None, kind: str | None = None
    ) -> list[dict]: ...

    async def replace_chunks(self, doc_id: str, chunks: list[dict]) -> None: ...
    async def search_chunks(self, embedding: list[float], k: int = 5) -> list[dict]: ...
    async def count_chunks(self) -> int: ...

    # Product schemes (variants), drafted and approved by people.
    async def save_scheme(self, scheme: dict) -> None: ...
    async def list_schemes(self) -> list[dict]: ...

    # What people said to the on-screen assistant, and what it said and did.
    async def log_assistant(self, record: dict) -> dict: ...
    async def assistant_log(self, limit: int = 200, user_id: str | None = None) -> list[dict]: ...
