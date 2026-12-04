"""business-data: GST returns and Udyam registration, for business borrowers."""

from __future__ import annotations

from typing import Annotated

from fastmcp import FastMCP
from pydantic import Field

from agrisim.mcp_servers.base import READ, EsbClient, bus, needs_consent

CaseId = Annotated[str, Field(description="Case this call belongs to; used to trace it.")]
Pan = Annotated[str, Field(description="The business owner's PAN.")]


def build(esb: EsbClient) -> FastMCP:
    mcp = FastMCP(
        "business-data",
        instructions="GST and Udyam registrations for business borrowers, through the service bus.",
    )

    @mcp.tool(annotations=READ, meta=needs_consent("gst"))
    async def get_gst_profile(
        pan: Pan,
        case_id: CaseId,
        consent_id: Annotated[str, Field(description="Consent covering GST data.")],
    ) -> dict:
        """The GST registration on a PAN, with twelve months of returns and turnover."""
        return await bus(esb.get(f"/biz/v1/gst/{pan}", case_id=case_id, consent_id=consent_id))

    @mcp.tool(annotations=READ)
    async def get_udyam_record(pan: Pan, case_id: CaseId) -> dict:
        """The Udyam (MSME) registration on a PAN: enterprise, owner, category, start date."""
        return await bus(esb.get(f"/biz/v1/udyam/{pan}", case_id=case_id))

    return mcp
