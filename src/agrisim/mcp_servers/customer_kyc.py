"""customer-kyc: central KYC records and watchlist screening."""

from __future__ import annotations

from typing import Annotated

from fastmcp import FastMCP
from pydantic import Field

from agrisim.mcp_servers.base import READ, EsbClient, bus, needs_consent

CaseId = Annotated[str, Field(description="Case this call belongs to; used to trace it.")]


def build(esb: EsbClient) -> FastMCP:
    mcp = FastMCP(
        "customer-kyc",
        instructions="KYC records and watchlist screening, through the bank's service bus.",
    )

    @mcp.tool(annotations=READ, meta=needs_consent("ckyc"))
    async def get_ckyc_record(
        pan: Annotated[str, Field(description="Applicant's PAN.")],
        case_id: CaseId,
        consent_id: Annotated[str, Field(description="Consent covering the KYC record.")],
    ) -> dict:
        """Fetch the applicant's central KYC record: name, date of birth, address."""
        return await bus(esb.get(f"/kyc/v1/ckyc/{pan}", case_id=case_id, consent_id=consent_id))

    @mcp.tool(annotations=READ)
    async def screen_watchlists(
        name: Annotated[str, Field(description="Applicant's full name.")],
        pan: Annotated[str, Field(description="Applicant's PAN.")],
        case_id: CaseId,
    ) -> dict:
        """Screen the applicant against sanctions lists and the bank's negative list."""
        body = {"name": name, "pan": pan}
        return await bus(esb.post("/kyc/v1/screenings", case_id=case_id, json=body))

    return mcp
