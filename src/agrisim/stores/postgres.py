"""PostgreSQL store: cases, consents, the audit log, the document index and pgvector."""

from __future__ import annotations

import re
from datetime import datetime
from importlib import resources
from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from agrisim.audit import now_iso
from agrisim.stores.base import (
    CASE_COLUMNS,
    EMBEDDING_DIM,
    GENESIS,
    chain_hash,
    normalise,
    verify_chain,
)


def _vector(embedding: list[float]) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in embedding) + "]"


def _plain(row: dict | None) -> dict | None:
    """Timestamps as ISO text, so rows look the same from either store."""
    if row is None:
        return None
    return {k: v.isoformat() if isinstance(v, datetime) else v for k, v in row.items()}


class PgStore:
    backend = "postgresql"

    def __init__(
        self, database_url: str, *, embedding_dim: int = EMBEDDING_DIM, schema: str | None = None
    ) -> None:
        self.embedding_dim = embedding_dim
        self._url = database_url
        # A schema of its own lets the simulation share a database with other apps.
        if schema and not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", schema):
            raise ValueError(f"not a usable schema name: {schema!r}")
        self.schema = schema
        extra = {"options": f"-c search_path={schema},public"} if schema else {}
        # These connection settings are also what LangGraph's Postgres checkpointer
        # needs, so the journey can share this pool.
        self.pool = AsyncConnectionPool(
            database_url,
            min_size=1,
            max_size=8,
            open=False,
            kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row, **extra},
        )

    async def setup(self) -> None:
        # One plain connection first. It reports a wrong password or database name at
        # once, where the pool would only say that it timed out.
        probe = await psycopg.AsyncConnection.connect(self._url, connect_timeout=5, autocommit=True)
        if self.schema:
            await probe.execute(f'CREATE SCHEMA IF NOT EXISTS "{self.schema}"')
        await probe.close()
        await self.pool.open()
        schema = resources.files("agrisim.stores").joinpath("schema.sql").read_text("utf-8")
        async with self.pool.connection() as conn:
            # Several statements in one call need the simple query protocol.
            await conn.execute(schema.replace("{dim}", str(self.embedding_dim)), prepare=False)
            cur = await conn.execute(
                "SELECT atttypmod AS dim FROM pg_attribute "
                "WHERE attrelid = 'doc_chunks'::regclass AND attname = 'embedding'"
            )
            stored = (await cur.fetchone())["dim"]
        if stored != self.embedding_dim:
            raise RuntimeError(
                f"doc_chunks holds {stored}-dimension vectors but the embedder makes "
                f"{self.embedding_dim}. Drop the doc_chunks table to re-embed."
            )

    async def close(self) -> None:
        await self.pool.close()

    async def ping(self) -> str:
        async with self.pool.connection() as conn:
            cur = await conn.execute(
                "SELECT current_setting('server_version') AS pg, "
                "(SELECT extversion FROM pg_extension WHERE extname = 'vector') AS vector"
            )
            row = await cur.fetchone()
        return f"PostgreSQL {row['pg'].split()[0]}, pgvector {row['vector']}"

    async def _all(self, sql: str, *params: Any) -> list[dict]:
        async with self.pool.connection() as conn:
            cur = await conn.execute(sql, params)
            return [_plain(row) for row in await cur.fetchall()]

    async def _one(self, sql: str, *params: Any) -> dict | None:
        rows = await self._all(sql, *params)
        return rows[0] if rows else None

    # --- cases ---------------------------------------------------------------

    async def create_case(self, case: dict) -> None:
        row = {column: case.get(column) for column in CASE_COLUMNS}
        row["application"] = Jsonb(row["application"])
        columns = ", ".join(row)
        marks = ", ".join(["%s"] * len(row))
        async with self.pool.connection() as conn:
            await conn.execute(
                f"INSERT INTO cases ({columns}) VALUES ({marks})", list(row.values())
            )

    async def update_case(self, case_id: str, **fields: Any) -> None:
        unknown = set(fields) - set(CASE_COLUMNS)
        if unknown:
            raise ValueError(f"not case columns: {sorted(unknown)}")
        if "application" in fields:
            fields["application"] = Jsonb(fields["application"])
        sets = ", ".join(f"{column} = %s" for column in fields)
        async with self.pool.connection() as conn:
            await conn.execute(
                f"UPDATE cases SET {sets}, updated_at = now() WHERE case_id = %s",
                [*fields.values(), case_id],
            )

    async def move_case(self, case_id: str, expect: str, to: str) -> bool:
        """Change a case's status only if it is still `expect`. True if it moved."""
        async with self.pool.connection() as conn:
            cursor = await conn.execute(
                "UPDATE cases SET status = %s, updated_at = now() "
                "WHERE case_id = %s AND status = %s",
                [to, case_id, expect],
            )
            return cursor.rowcount == 1

    async def get_case(self, case_id: str) -> dict | None:
        return await self._one("SELECT * FROM cases WHERE case_id = %s", case_id)

    async def list_cases(self, limit: int = 200) -> list[dict]:
        return await self._all("SELECT * FROM cases ORDER BY created_at DESC LIMIT %s", limit)

    # --- consents ------------------------------------------------------------

    async def save_consent(self, consent: dict) -> None:
        async with self.pool.connection() as conn:
            await conn.execute(
                "INSERT INTO consents (consent_id, case_id, customer_id, purpose, data_types, "
                "granted_at, expires_on, revoked) VALUES (%s, %s, %s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (consent_id) DO UPDATE SET revoked = EXCLUDED.revoked",
                [
                    consent["consent_id"],
                    consent["case_id"],
                    consent["customer_id"],
                    consent["purpose"],
                    Jsonb(consent["data_types"]),
                    consent["granted_at"],
                    consent["expires_on"],
                    consent.get("revoked", False),
                ],
            )

    async def get_consent(self, consent_id: str) -> dict | None:
        return await self._one("SELECT * FROM consents WHERE consent_id = %s", consent_id)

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
        async with self.pool.connection() as conn, conn.transaction():
            # One writer per case at a time, so the chain cannot fork.
            await conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", [case_id])
            cur = await conn.execute(
                "SELECT seq, hash FROM audit_log WHERE case_id = %s ORDER BY seq DESC LIMIT 1",
                [case_id],
            )
            last = await cur.fetchone()
            record = {
                "case_id": case_id,
                "seq": (last["seq"] + 1) if last else 1,
                "ts": now_iso(),
                "actor": actor,
                "kind": kind,
                "summary": summary,
                "detail": normalise(detail),
                "prev_hash": last["hash"] if last else GENESIS,
            }
            record["hash"] = chain_hash(record["prev_hash"], record)
            await conn.execute(
                "INSERT INTO audit_log (case_id, seq, ts, actor, kind, summary, detail, "
                "prev_hash, hash) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                [
                    record["case_id"],
                    record["seq"],
                    record["ts"],
                    record["actor"],
                    record["kind"],
                    record["summary"],
                    Jsonb(record["detail"]),
                    record["prev_hash"],
                    record["hash"],
                ],
            )
        return record

    async def audit_trail(self, case_id: str) -> list[dict]:
        return await self._all(
            "SELECT case_id, seq, ts, actor, kind, summary, detail, prev_hash, hash "
            "FROM audit_log WHERE case_id = %s ORDER BY seq",
            case_id,
        )

    async def verify_audit(self, case_id: str) -> dict:
        return verify_chain(await self.audit_trail(case_id))

    # --- documents -----------------------------------------------------------

    async def add_document(self, doc: dict) -> dict:
        columns = ("doc_id", "case_id", "kind", "title", "path", "sha256", "bytes", "pages")
        async with self.pool.connection() as conn:
            cur = await conn.execute(
                f"INSERT INTO documents ({', '.join(columns)}) "
                f"VALUES ({', '.join(['%s'] * len(columns))}) "
                "ON CONFLICT (doc_id) DO UPDATE SET path = EXCLUDED.path, "
                "sha256 = EXCLUDED.sha256, bytes = EXCLUDED.bytes, pages = EXCLUDED.pages "
                "RETURNING *",
                [doc.get(column) for column in columns],
            )
            return _plain(await cur.fetchone())

    async def get_document(self, doc_id: str) -> dict | None:
        return await self._one("SELECT * FROM documents WHERE doc_id = %s", doc_id)

    async def list_documents(
        self, *, case_id: str | None = None, kind: str | None = None
    ) -> list[dict]:
        return await self._all(
            "SELECT * FROM documents WHERE (%s::text IS NULL OR case_id = %s) "
            "AND (%s::text IS NULL OR kind = %s) ORDER BY created_at",
            case_id,
            case_id,
            kind,
            kind,
        )

    # --- vectors -------------------------------------------------------------

    async def replace_chunks(self, doc_id: str, chunks: list[dict]) -> None:
        async with self.pool.connection() as conn, conn.transaction():
            await conn.execute("DELETE FROM doc_chunks WHERE doc_id = %s", [doc_id])
            for chunk in chunks:
                await conn.execute(
                    "INSERT INTO doc_chunks (doc_id, page, chunk_index, heading, content, "
                    "embedding) VALUES (%s, %s, %s, %s, %s, %s::vector)",
                    [
                        doc_id,
                        chunk["page"],
                        chunk["chunk_index"],
                        chunk.get("heading"),
                        chunk["content"],
                        _vector(chunk["embedding"]),
                    ],
                )

    async def search_chunks(self, embedding: list[float], k: int = 5) -> list[dict]:
        query = _vector(embedding)
        rows = await self._all(
            "SELECT c.doc_id, d.title, c.page, c.heading, c.content, "
            "1 - (c.embedding <=> %s::vector) AS score "
            "FROM doc_chunks c JOIN documents d USING (doc_id) "
            "ORDER BY c.embedding <=> %s::vector LIMIT %s",
            query,
            query,
            k,
        )
        return [row | {"score": round(row["score"], 4)} for row in rows]

    async def count_chunks(self) -> int:
        row = await self._one("SELECT count(*) AS n FROM doc_chunks")
        return row["n"]

    async def save_scheme(self, scheme: dict) -> None:
        await self._one(
            "INSERT INTO schemes (scheme_id, status, body) VALUES (%s, %s, %s) "
            "ON CONFLICT (scheme_id) DO UPDATE SET status = EXCLUDED.status, "
            "body = EXCLUDED.body, updated_at = now() RETURNING scheme_id",
            scheme["scheme_id"], scheme["status"], Jsonb(scheme),
        )  # fmt: skip

    async def list_schemes(self) -> list[dict]:
        rows = await self._all("SELECT body FROM schemes ORDER BY updated_at DESC")
        return [row["body"] for row in rows]

    async def log_assistant(self, record: dict) -> dict:
        row = await self._one(
            "INSERT INTO assistant_log "
            "(user_id, role, path, speaker, text, intent, action, case_id) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING *",
            record["user_id"], record["role"], record.get("path"), record["speaker"],
            record["text"], record.get("intent"), record.get("action"), record.get("case_id"),
        )  # fmt: skip
        return row or {}

    async def assistant_log(self, limit: int = 200, user_id: str | None = None) -> list[dict]:
        if user_id:
            return await self._all(
                "SELECT * FROM assistant_log WHERE user_id = %s ORDER BY id DESC LIMIT %s",
                user_id, limit,
            )  # fmt: skip
        return await self._all("SELECT * FROM assistant_log ORDER BY id DESC LIMIT %s", limit)
