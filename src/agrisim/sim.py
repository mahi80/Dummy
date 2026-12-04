"""Client for the simulator's controls on the service bus (`/sim/*`).

The console uses it to list synthetic customers, read what the bus itself
recorded for a case, and inject faults. A real bus offers none of this.
"""

from __future__ import annotations

from typing import Any

import httpx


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
