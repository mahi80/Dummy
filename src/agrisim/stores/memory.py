"""In-memory store: unit tests and the no-setup demo. Nothing survives the process."""

from __future__ import annotations

import asyncio
from typing import Any

from agrisim.audit import now_iso
from agrisim.stores.base import (
    CASE_COLUMNS,
    GENESIS,
    chain_hash,
    normalise,
    verify_chain,
)


class MemoryStore:
    backend = "memory"

    def __init__(self) -> None:
        self._cases: dict[str, dict] = {}
        self._consents: dict[str, dict] = {}
        self._schemes: dict[str, dict] = {}
        self._audit: dict[str, list[dict]] = {}
        self._documents: dict[str, dict] = {}
        self._chunks: list[dict] = []
        self._assistant: list[dict] = []
        self._audit_lock = asyncio.Lock()

    async def setup(self) -> None:
        return None

    async def close(self) -> None:
        return None

    async def ping(self) -> str:
        return "In-memory store (nothing is kept after the process exits)"

    # --- cases ---------------------------------------------------------------

    async def create_case(self, case: dict) -> None:
        stamp = now_iso()
        row = {column: case.get(column) for column in CASE_COLUMNS}
        self._cases[case["case_id"]] = {**row, "created_at": stamp, "updated_at": stamp}

    async def update_case(self, case_id: str, **fields: Any) -> None:
        unknown = set(fields) - set(CASE_COLUMNS)
        if unknown:
            raise ValueError(f"not case columns: {sorted(unknown)}")
        self._cases[case_id].update(fields, updated_at=now_iso())

    async def move_case(self, case_id: str, expect: str, to: str) -> bool:
        """Change a case's status only if it is still `expect`. True if it moved."""
        case = self._cases.get(case_id)
        if case is None or case["status"] != expect:
            return False
        case.update(status=to, updated_at=now_iso())
        return True

    async def get_case(self, case_id: str) -> dict | None:
        case = self._cases.get(case_id)
        return dict(case) if case else None

    async def list_cases(self, limit: int = 200) -> list[dict]:
        newest = sorted(self._cases.values(), key=lambda c: c["created_at"], reverse=True)
        return [dict(c) for c in newest[:limit]]

    # --- consents ------------------------------------------------------------

    async def save_consent(self, consent: dict) -> None:
        self._consents[consent["consent_id"]] = dict(consent)

    async def get_consent(self, consent_id: str) -> dict | None:
        return self._consents.get(consent_id)

    # --- audit ---------------------------------------------------------------

    async def audit(
        self,
        case_id: str,
        kind: str,
        summary: str,
        *,
        actor: str = "system",
        detail: dict | None = None,
    ) -> dict:
        async with self._audit_lock:
            trail = self._audit.setdefault(case_id, [])
            record = {
                "case_id": case_id,
                "seq": len(trail) + 1,
                "ts": now_iso(),
                "actor": actor,
                "kind": kind,
                "summary": summary,
                "detail": normalise(detail),
                "prev_hash": trail[-1]["hash"] if trail else GENESIS,
            }
            record["hash"] = chain_hash(record["prev_hash"], record)
            trail.append(record)
            return dict(record)

    async def audit_trail(self, case_id: str) -> list[dict]:
        return [dict(r) for r in self._audit.get(case_id, [])]

    async def verify_audit(self, case_id: str) -> dict:
        return verify_chain(self._audit.get(case_id, []))

    # --- documents -----------------------------------------------------------

    async def add_document(self, doc: dict) -> dict:
        saved = {"created_at": now_iso(), **doc}
        self._documents[doc["doc_id"]] = saved
        return dict(saved)

    async def get_document(self, doc_id: str) -> dict | None:
        return self._documents.get(doc_id)

    async def list_documents(
        self, *, case_id: str | None = None, kind: str | None = None
    ) -> list[dict]:
        docs = self._documents.values()
        return [
            dict(d)
            for d in docs
            if (case_id is None or d.get("case_id") == case_id)
            and (kind is None or d["kind"] == kind)
        ]

    # --- vectors -------------------------------------------------------------

    async def replace_chunks(self, doc_id: str, chunks: list[dict]) -> None:
        self._chunks = [c for c in self._chunks if c["doc_id"] != doc_id]
        self._chunks.extend({"doc_id": doc_id, **chunk} for chunk in chunks)

    async def search_chunks(self, embedding: list[float], k: int = 5) -> list[dict]:
        def cosine(chunk: dict) -> float:  # embeddings are unit length
            return sum(a * b for a, b in zip(embedding, chunk["embedding"], strict=True))

        ranked = sorted(self._chunks, key=cosine, reverse=True)[:k]
        return [
            {
                "doc_id": c["doc_id"],
                "title": self._documents.get(c["doc_id"], {}).get("title", c["doc_id"]),
                "page": c["page"],
                "heading": c.get("heading"),
                "content": c["content"],
                "score": round(cosine(c), 4),
            }
            for c in ranked
        ]

    async def count_chunks(self) -> int:
        return len(self._chunks)

    async def save_scheme(self, scheme: dict) -> None:
        self._schemes[scheme["scheme_id"]] = dict(scheme)

    async def list_schemes(self) -> list[dict]:
        return [dict(s) for s in reversed(self._schemes.values())]

    async def log_assistant(self, record: dict) -> dict:
        row = {"id": len(self._assistant) + 1, "ts": now_iso(), **record}
        self._assistant.append(row)
        return row

    async def assistant_log(self, limit: int = 200, user_id: str | None = None) -> list[dict]:
        rows = [r for r in self._assistant if user_id is None or r.get("user_id") == user_id]
        return list(reversed(rows))[:limit]
