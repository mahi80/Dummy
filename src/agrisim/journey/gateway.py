"""The tool gateway: the one door between the journey and the MCP servers.

Every tool call goes through `ToolGateway.call`, which

- holds agents to read-only tools (fixed journey steps may also write),
- refuses a consent-bound tool unless a valid consent covers that kind of data,
- gives each attempt a time limit, and retries a read that hit an outage, waiting
  longer before each new attempt,
- writes an audit record for every attempt, with identifiers masked.

A write is never re-sent from here. Booking and paying are safe to repeat (the
bank's systems key them by case and by loan), and the journey step that calls
them decides when to try again.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from datetime import date
from typing import Any

from fastmcp import Client
from langchain_core.tools import StructuredTool

from agrisim.stores.base import Store

FIXED_STEP = "journey"  # a fixed step of the graph: may call any tool
AGENT = "agent"  # a language-model agent: read-only tools only

_MASKED_KEYS = ("pan", "mobile")
_TRANSIENT_CODES = ("ESB-TIMEOUT", "ESB-UNREACHABLE", "MCP-UNREACHABLE", "MCP-TIMEOUT")

log = logging.getLogger("agrisim.gateway")


class ToolError(Exception):
    """A tool call that did not return data."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message

    @property
    def transient(self) -> bool:
        return self.code in _TRANSIENT_CODES or self.code.endswith(("-502", "-503", "-504"))


class ToolRefused(ToolError):
    """The gateway refused the call before it reached a server."""


@dataclass(frozen=True)
class ToolSpec:
    server: str
    name: str
    description: str
    read_only: bool
    consent: str | None  # kind of data a consent must cover, if any
    input_schema: dict


def mask(args: dict[str, Any]) -> dict[str, Any]:
    """Hide all but the last four characters of identifiers before they are logged."""
    return {
        key: ("*" * max(len(str(value)) - 4, 0) + str(value)[-4:]) if key in _MASKED_KEYS else value
        for key, value in args.items()
    }


class ToolGateway:
    def __init__(
        self,
        targets: dict[str, Any],
        store: Store,
        today: date,
        *,
        timeout: float = 10.0,
        retries: int = 2,
        backoff: float = 0.3,
    ) -> None:
        """`targets` maps a server name to an MCP URL or an in-process server."""
        self._targets = targets
        self._store = store
        self._today = today
        self._timeout = timeout
        self._retries = retries
        self._backoff = backoff
        self._clients: dict[str, Client] = {}
        self._specs: dict[tuple[str, str], ToolSpec] = {}

    async def _open(self, server: str) -> Client:
        client = Client(self._targets[server])
        await client.__aenter__()
        self._clients[server] = client
        return client

    async def _drop(self, server: str) -> None:
        client = self._clients.pop(server, None)
        if client is not None:
            try:
                await client.__aexit__(None, None, None)
            except Exception:  # a dead connection may not close cleanly; that is fine
                log.debug("closing the connection to %s failed", server, exc_info=True)

    async def connect(self, wait: float = 60.0) -> None:
        """Connect to every server and learn its tools.

        A server that is still starting is given `wait` seconds to come up.
        """
        deadline = time.monotonic() + wait
        for server in self._targets:
            pause = 0.5
            while True:
                try:
                    client = await self._open(server)
                    tools = await client.list_tools()
                    break
                except Exception as exc:
                    await self._drop(server)
                    if time.monotonic() + pause > deadline:
                        raise ConnectionError(
                            f"MCP server {server} did not answer within {wait:.0f} s: {exc}"
                        ) from exc
                    log.warning("MCP server %s is not answering yet, trying again", server)
                    await asyncio.sleep(pause)
                    pause = min(pause * 2, 5.0)
            for tool in tools:
                notes = tool.annotations
                consent = ((tool.meta or {}).get("agrisim") or {}).get("consent")
                self._specs[(server, tool.name)] = ToolSpec(
                    server=server,
                    name=tool.name,
                    description=tool.description or "",
                    read_only=bool(notes and notes.read_only_hint),
                    consent=consent,
                    input_schema=tool.input_schema,
                )

    async def close(self) -> None:
        for server in list(self._clients):
            await self._drop(server)

    @property
    def tools(self) -> list[ToolSpec]:
        return list(self._specs.values())

    async def _refuse(self, case_id: str, actor: str, spec_key: tuple[str, str], why: str):
        server, tool = spec_key
        await self._store.audit(
            case_id,
            "tool.refused",
            f"{server}.{tool} refused: {why}",
            actor=actor,
            detail={"server": server, "tool": tool, "reason": why},
        )
        raise ToolRefused("GATEWAY-REFUSED", why)

    async def call(
        self,
        server: str,
        tool: str,
        args: dict[str, Any],
        *,
        case_id: str,
        actor: str = FIXED_STEP,
        consent_id: str | None = None,
    ) -> dict:
        key = (server, tool)
        spec = self._specs.get(key)
        if spec is None:
            await self._refuse(case_id, actor, key, "no such tool")
        if actor != FIXED_STEP and not spec.read_only:
            await self._refuse(case_id, actor, key, "only fixed journey steps may call write tools")

        payload = {**args, "case_id": case_id}
        if spec.consent:
            consent = await self._store.get_consent(consent_id) if consent_id else None
            covered = (
                consent is not None
                and consent["case_id"] == case_id
                and not consent["revoked"]
                and spec.consent in consent["data_types"]
                and consent["expires_on"] >= self._today.isoformat()
            )
            if not covered:
                await self._refuse(case_id, actor, key, f"no valid consent covers {spec.consent}")
            payload["consent_id"] = consent_id

        # A read that hits an outage is tried again; anything else gets one attempt.
        attempts = 1 + (self._retries if spec.read_only else 0)
        for attempt in range(1, attempts + 1):
            started = time.perf_counter()
            data, error = await self._attempt(server, tool, payload)
            again = error is not None and error.transient and attempt < attempts
            outcome = "ok" if error is None else f"failed: {error.code}"
            if again:
                outcome += f" (attempt {attempt} of {attempts}, trying again)"
            elif error is not None and attempt > 1:
                outcome += f" (attempt {attempt} of {attempts}, giving up)"
            elif attempt > 1:
                outcome += f" (attempt {attempt} of {attempts})"
            await self._store.audit(
                case_id,
                "tool.call",
                f"{server}.{tool} {outcome}",
                actor=actor,
                detail={
                    "server": server,
                    "tool": tool,
                    "read_only": spec.read_only,
                    "args": mask(args),
                    "consent_id": consent_id if spec.consent else None,
                    "ok": error is None,
                    "error": str(error) if error else None,
                    "outage": bool(error and error.transient),
                    "attempt": attempt,
                    "attempts_allowed": attempts,
                    "ms": round((time.perf_counter() - started) * 1000, 1),
                },
            )
            if error is None:
                return data
            if not again:
                raise error
            await asyncio.sleep(self._backoff * 2 ** (attempt - 1))
        raise AssertionError("unreachable")

    async def _attempt(
        self, server: str, tool: str, payload: dict
    ) -> tuple[dict, ToolError | None]:
        """One call to one tool, with a time limit. Returns (data, error)."""
        try:
            client = self._clients.get(server) or await self._open(server)
            result = await asyncio.wait_for(
                client.call_tool(tool, payload, raise_on_error=False), self._timeout
            )
        except TimeoutError:
            await self._drop(server)  # the next attempt starts on a fresh connection
            return {}, ToolError(
                "MCP-TIMEOUT", f"{server}.{tool} did not answer in {self._timeout:g} s"
            )
        except Exception as exc:  # the server could not be reached at all
            await self._drop(server)
            return {}, ToolError("MCP-UNREACHABLE", f"{server}: {exc}")
        if result.is_error:
            text = result.content[0].text if result.content else "tool failed"
            text = text.removeprefix(f"Error calling tool '{tool}': ")
            code, _, message = text.partition(": ")
            return {}, ToolError(code, message) if message else ToolError("TOOL-ERROR", text)
        return (result.data if isinstance(result.data, dict) else {"value": result.data}), None

    def agent_tools(self, case_id: str, consent_id: str | None = None) -> list[StructuredTool]:
        """LangChain tools for a language-model agent working one case: read-only ones.

        Each still goes through `call`, so consent checks and the audit trail apply.
        The case and consent are fixed here and hidden from the model.
        """
        tools = []
        for spec in self._specs.values():
            if not spec.read_only:
                continue
            properties = {
                name: schema
                for name, schema in spec.input_schema.get("properties", {}).items()
                if name not in ("case_id", "consent_id")
            }
            schema = {
                "type": "object",
                "properties": properties,
                "required": [
                    name for name in spec.input_schema.get("required", []) if name in properties
                ],
            }

            async def run(_spec: ToolSpec = spec, **kwargs: Any) -> dict:
                return await self.call(
                    _spec.server,
                    _spec.name,
                    kwargs,
                    case_id=case_id,
                    actor=AGENT,
                    consent_id=consent_id,
                )

            tools.append(
                StructuredTool.from_function(
                    coroutine=run,
                    name=f"{spec.server}__{spec.name}".replace("-", "_"),
                    description=spec.description,
                    args_schema=schema,
                )
            )
        return tools
