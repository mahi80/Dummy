"""Shared fixtures. The default platform is in-process with in-memory stores: no setup."""

from __future__ import annotations

import os
import uuid
from dataclasses import replace

import pytest

from agrisim.config import Settings
from agrisim.platform import open_platform

# The tests talk to servers they start on this machine; never send those calls to a proxy.
os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost,testserver"
os.environ.setdefault("FASTMCP_LOG_LEVEL", "ERROR")


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def settings(tmp_path) -> Settings:
    """Settings for a throwaway run: nine scripted customers, files under a temp folder."""
    return replace(Settings(), var_dir=tmp_path / "var", extra_customers=0, tool_backoff_s=0.01)


@pytest.fixture
async def platform(settings):
    async with open_platform(settings) as opened:
        yield opened


@pytest.fixture
async def applications(platform) -> dict[str, dict]:
    return await platform.sim.persona_applications()


@pytest.fixture(scope="session")
def pg_url():
    """A PostgreSQL URL pointing at a schema that exists only for this test run.

    Needs AGRISIM_TEST_DATABASE_URL: a database where the `vector` extension is
    already installed, or where the user may create it.
    """
    base = os.environ.get("AGRISIM_TEST_DATABASE_URL")
    if not base:
        pytest.skip("set AGRISIM_TEST_DATABASE_URL to run the PostgreSQL tests")
    import psycopg

    schema = f"t_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(base, autocommit=True) as conn:
        conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        conn.execute(f"CREATE SCHEMA {schema}")
    joiner = "&" if "?" in base else "?"
    yield f"{base}{joiner}options=-csearch_path%3D{schema},public"
    with psycopg.connect(base, autocommit=True) as conn:
        conn.execute(f"DROP SCHEMA {schema} CASCADE")
