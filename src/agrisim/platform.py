"""Wiring: builds the whole platform from settings.

Two shapes, same code above the wiring:

- in-process: the simulated bus and the MCP servers live in this process and are
  reached without sockets. Used by tests, the demo command and a single-service
  deployment.
- http: the bus and each MCP server are separate services reached over HTTP,
  as in the Docker Compose stack.

Stores follow the settings independently: PostgreSQL when a database URL is set
(else memory), MongoDB when a Mongo URL is set (else the bundled rule files).
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from typing import Any

import httpx
from langgraph.checkpoint.memory import InMemorySaver

from agrisim.audit import JsonlLog
from agrisim.config import MCP_SERVERS, Settings
from agrisim.documents import Embedder, ensure_policy_library, open_embedder
from agrisim.errors import is_outage
from agrisim.esb import Fault, FaultPlan, create_esb_app
from agrisim.journey.gateway import ToolGateway
from agrisim.journey.graph import Deps, build_graph
from agrisim.journey.memo import MemoDrafter
from agrisim.journey.runner import CaseRunner
from agrisim.mcp_servers import build_server
from agrisim.sim import SimControl
from agrisim.stores import FileRuleStore, FileStore, MemoryStore, MongoRuleStore, RuleStore, Store
from agrisim.world import World, build_world

log = logging.getLogger("agrisim.platform")


@dataclass
class Platform:
    settings: Settings
    store: Store
    rules: RuleStore
    files: FileStore
    embedder: Embedder
    gateway: ToolGateway
    sim: SimControl
    runner: CaseRunner
    drafter: MemoDrafter
    world: World | None  # the synthetic world, when it lives in this process


def build_world_for(settings: Settings) -> World:
    return build_world(settings.seed, settings.extra_customers, settings.business_date)


def default_faults(settings: Settings) -> FaultPlan:
    plan = FaultPlan.from_env()
    if settings.bus_latency_ms and "*" not in plan.faults:
        plan.faults["*"] = Fault(latency_ms=settings.bus_latency_ms)
    return plan


async def _patiently(name: str, connect: Any, wait: float = 60.0) -> Any:
    """Call `connect`, giving a store that is still starting up to `wait` seconds."""
    deadline, pause = time.monotonic() + wait, 1.0
    while True:
        try:
            return await connect()
        except Exception as exc:
            if not is_outage(exc):
                raise  # a wrong password or a bad setting will not fix itself
            if time.monotonic() + pause > deadline:
                raise ConnectionError(f"{name} did not answer within {wait:.0f} s: {exc}") from exc
            log.warning("%s is not answering yet (%s), trying again", name, type(exc).__name__)
            await asyncio.sleep(pause)
            pause = min(pause * 2, 8.0)


@asynccontextmanager
async def open_platform(
    settings: Settings,
    *,
    world: World | None = None,
    memo: MemoDrafter | None = None,
    rules: RuleStore | None = None,
) -> AsyncIterator[Platform]:
    """Build the platform and tear it down again.

    `world`, `memo` and `rules` replace the parts the settings would otherwise
    build; tests use them to script the synthetic world, a stand-in language
    model or a stand-in rule store.
    """
    async with AsyncExitStack() as stack:
        # --- stores -----------------------------------------------------------
        checkpointer: Any
        if settings.database_url:
            from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

            from agrisim.stores.postgres import PgStore

            embedder = await open_embedder(settings.embeddings)
            store: Store = PgStore(
                settings.database_url, embedding_dim=embedder.dim, schema=settings.database_schema
            )
            await _patiently("PostgreSQL", store.setup)
            checkpointer = AsyncPostgresSaver(store.pool)
            await checkpointer.setup()
        else:
            embedder = await open_embedder(settings.embeddings)
            store = MemoryStore()
            checkpointer = InMemorySaver()
        stack.push_async_callback(store.close)

        if rules is None and settings.mongo_url:
            from pymongo import MongoClient

            mongo = MongoClient(settings.mongo_url, serverSelectionTimeoutMS=5000)
            stack.callback(mongo.close)
            rules = MongoRuleStore(mongo, settings.mongo_db)
            await _patiently("MongoDB", rules.seed)
        elif rules is None:
            rules = FileRuleStore()

        files = FileStore(settings.files_dir)
        await ensure_policy_library(store, files, embedder)

        # --- bus and MCP servers ------------------------------------------------
        targets: dict[str, Any]
        if settings.mode == "inprocess":
            world = world or build_world_for(settings)
            bus_audit = JsonlLog(settings.var_dir / "bus_audit.jsonl")
            esb_app = create_esb_app(world, bus_audit, default_faults(settings))
            transport = httpx.ASGITransport(app=esb_app)
            targets = {name: build_server(name, "http://esb", transport) for name in MCP_SERVERS}
            sim_client = httpx.AsyncClient(transport=transport, base_url="http://esb")
        else:
            world = None
            targets = dict(settings.mcp_urls)
            sim_client = httpx.AsyncClient(base_url=settings.esb_url, timeout=10)
        sim = SimControl(sim_client)
        stack.push_async_callback(sim.close)

        gateway = ToolGateway(
            targets,
            store,
            settings.business_date,
            timeout=settings.tool_timeout_s,
            retries=settings.tool_retries,
            backoff=settings.tool_backoff_s,
        )
        await gateway.connect()
        stack.push_async_callback(gateway.close)

        # --- journey --------------------------------------------------------------
        drafter = memo or MemoDrafter.from_spec(settings.llm)
        deps = Deps(
            settings=settings,
            store=store,
            rules=rules,
            files=files,
            embedder=embedder,
            gateway=gateway,
            memo=drafter,
        )
        graph = build_graph(deps, checkpointer)
        yield Platform(
            settings=settings,
            store=store,
            rules=rules,
            files=files,
            embedder=embedder,
            gateway=gateway,
            sim=sim,
            runner=CaseRunner(graph, store),
            drafter=drafter,
            world=world,
        )
