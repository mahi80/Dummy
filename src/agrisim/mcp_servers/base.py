"""Plumbing shared by the MCP servers: the service-bus client and error mapping."""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Awaitable
from typing import Any

import httpx
from fastmcp.exceptions import ToolError

from agrisim.config import consumer_token

# MCP tool annotations. The journey's tool gateway reads them, so an agent can be
# held to read-only tools while fixed graph steps may also write.
READ = {"readOnlyHint": True, "openWorldHint": False}
WRITE = {
    "readOnlyHint": False,
    "destructiveHint": False,
    "idempotentHint": True,
    "openWorldHint": False,
}


def needs_consent(data_type: str) -> dict[str, Any]:
    """Tool metadata naming the kind of data a consent must cover."""
    return {"agrisim": {"consent": data_type}}


class EsbError(Exception):
    def __init__(self, code: str, message: str, status: int) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.status = status

    @property
    def transient(self) -> bool:
        return self.status in (502, 503, 504)


class EsbClient:
    """Calls the service bus as one named consumer.

    It does not retry by default. Retries belong to the tool gateway, the one place
    that can see the whole call, count the attempts and write them to the audit
    trail. `retries` re-sends reads only; writes are never re-sent from here.
    """

    def __init__(
        self,
        consumer: str,
        base_url: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout: float = 5.0,
        retries: int = 0,
    ) -> None:
        self.consumer = consumer
        self._retries = retries
        self._client = httpx.AsyncClient(base_url=base_url, transport=transport, timeout=timeout)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def get(self, path: str, *, case_id: str, consent_id: str | None = None, **params: Any):
        return await self._request("GET", path, case_id, consent_id, params=params or None)

    async def post(self, path: str, *, case_id: str, json: dict, consent_id: str | None = None):
        return await self._request("POST", path, case_id, consent_id, json=json)

    async def _request(
        self, method: str, path: str, case_id: str, consent_id: str | None, **kwargs: Any
    ) -> dict:
        headers = {
            "X-Correlation-Id": case_id,
            "X-Consumer-Id": self.consumer,
            "Authorization": f"Bearer {consumer_token(self.consumer)}",
        }
        if consent_id:
            headers["X-Consent-Id"] = consent_id
        attempts = 1 + (self._retries if method == "GET" else 0)
        for attempt in range(1, attempts + 1):
            headers["X-Message-Id"] = str(uuid.uuid4())
            try:
                response = await self._client.request(method, path, headers=headers, **kwargs)
            except httpx.TimeoutException:
                error = EsbError("ESB-TIMEOUT", "the service bus did not answer in time", 504)
            except httpx.TransportError as exc:
                error = EsbError("ESB-UNREACHABLE", f"cannot reach the service bus: {exc}", 503)
            else:
                try:
                    payload = response.json()
                except ValueError:
                    payload = {}
                if response.is_success and "body" in payload:
                    return payload["body"]
                problem = payload.get("error") or {}
                error = EsbError(
                    problem.get("code", f"ESB-{response.status_code}"),
                    problem.get("message", "the service bus returned an error"),
                    response.status_code,
                )
            if not error.transient or attempt == attempts:
                raise error
            await asyncio.sleep(0.1 * attempt)
        raise AssertionError("unreachable")


async def bus(call: Awaitable[dict]) -> dict:
    """Await a bus call, turning a bus error into an MCP tool error.

    The message keeps the bus error code in front ("AGRI-503: ...") so the caller
    can tell an outage from a business refusal.
    """
    try:
        return await call
    except EsbError as exc:
        # A refusal or "not found" is an ordinary answer; only an outage is worth a log line.
        level = logging.WARNING if exc.transient else logging.DEBUG
        raise ToolError(f"{exc.code}: {exc.message}", log_level=level) from None
