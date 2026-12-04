"""credit-data: credit bureau reports."""

from __future__ import annotations

from typing import Annotated

from fastmcp import FastMCP
from pydantic import Field

from agrisim.mcp_servers.base import READ, EsbClient, bus, needs_consent


def build(esb: EsbClient) -> FastMCP:
    mcp = FastMCP(
        "credit-data",
        instructions="External credit data, reached through the bank's service bus.",
    )

    @mcp.tool(annotations=READ, meta=needs_consent("bureau"))
    async def get_bureau_report(
        pan: Annotated[str, Field(description="Applicant's PAN.")],
        case_id: Annotated[str, Field(description="Case this call belongs to.")],
        consent_id: Annotated[str, Field(description="Consent covering the bureau pull.")],
    ) -> dict:
        """Pull the applicant's credit bureau report. `found` is false if there is no history."""
        return await bus(
            esb.get(f"/bureau/v1/reports/{pan}", case_id=case_id, consent_id=consent_id)
        )

    return mcp
