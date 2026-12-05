"""Client for the simulator's controls on the service bus (`/sim/*`).

The console uses it to list synthetic customers, read what the bus itself
recorded for a case, and inject faults. A real bus offers none of this.
"""

from __future__ import annotations

from typing import Any

import httpx

from agrisim.config import consumer_token


class BusCallError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.status, self.code, self.message = status, code, message


class SimControl:
    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    async def _get(self, path: str, **params: Any) -> Any:
        response = await self._client.get(path, params=params or None)
        response.raise_for_status()
        return response.json()

    async def close(self) -> None:
        await self._client.aclose()

    async def health(self) -> dict:
        return await self._get("/health")

    async def summary(self) -> dict:
        return await self._get("/sim/summary")

    async def catalogue(self) -> list[dict]:
        return (await self._get("/catalogue"))["services"]

    async def customers(self) -> list[dict]:
        return (await self._get("/sim/customers"))["customers"]

    async def persona_applications(self) -> dict[str, dict]:
        return await self._get("/sim/applications")

    async def application_for(self, customer_id: str) -> dict:
        return await self._get(f"/sim/applications/{customer_id}")

    async def bus_audit(self, case_id: str) -> list[dict]:
        return (await self._get("/sim/audit", case_id=case_id))["records"]

    async def faults(self) -> dict[str, dict]:
        return await self._get("/sim/faults")

    async def set_faults(self, plan: dict[str, dict]) -> dict[str, dict]:
        response = await self._client.put("/sim/faults", json=plan)
        response.raise_for_status()
        return response.json()

    async def call(self, consumer: str, path: str, *, correlation_id: str,
                   consent_id: str | None = None, **params: Any) -> dict:  # fmt: skip
        """A bank batch job calling a service on the bus, as any consumer must."""
        headers = {
            "X-Correlation-Id": correlation_id,
            "X-Consumer-Id": consumer,
            "Authorization": f"Bearer {consumer_token(consumer)}",
        }
        if consent_id:
            headers["X-Consent-Id"] = consent_id
        response = await self._client.get(path, params=params or None, headers=headers)
        data = response.json()
        if response.status_code >= 400:
            error = data.get("error") or {}
            raise BusCallError(response.status_code, error.get("code", "ESB"),
                               error.get("message", "call failed"))  # fmt: skip
        return data["body"]
