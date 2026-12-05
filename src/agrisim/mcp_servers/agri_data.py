"""agri-data: land records, the crop-sown registry and the scale of finance."""

from __future__ import annotations

from typing import Annotated

from fastmcp import FastMCP
from pydantic import Field

from agrisim.mcp_servers.base import READ, EsbClient, bus, needs_consent

CaseId = Annotated[str, Field(description="Case this call belongs to; used to trace it.")]
FarmerId = Annotated[str, Field(description="The farmer's registry ID.")]


def build(esb: EsbClient) -> FastMCP:
    mcp = FastMCP(
        "agri-data",
        instructions="Land, crop and reference data for farm lending, through the service bus.",
    )

    @mcp.tool(annotations=READ, meta=needs_consent("land_records"))
    async def get_land_record(
        farmer_id: FarmerId,
        case_id: CaseId,
        consent_id: Annotated[str, Field(description="Consent covering land records.")],
    ) -> dict:
        """Fetch the farmer's land record: owner name, parcels, area and encumbrances."""
        path = f"/agri/v1/land/{farmer_id}"
        return await bus(esb.get(path, case_id=case_id, consent_id=consent_id))

    @mcp.tool(annotations=READ, meta=needs_consent("crop_registry"))
    async def get_crop_sown(
        farmer_id: FarmerId,
        season: Annotated[str, Field(description="'rabi', 'kharif' or 'annual'.")],
        case_id: CaseId,
        consent_id: Annotated[str, Field(description="Consent covering crop records.")],
    ) -> dict:
        """Fetch what the farmer has sown this season, by crop and area."""
        path = f"/agri/v1/crops/{farmer_id}"
        return await bus(esb.get(path, case_id=case_id, consent_id=consent_id, season=season))

    @mcp.tool(annotations=READ, meta=needs_consent("crop_registry"))
    async def get_crop_insurance(
        farmer_id: FarmerId,
        season: Annotated[str, Field(description="'rabi', 'kharif' or 'annual'.")],
        case_id: CaseId,
        consent_id: Annotated[str, Field(description="Consent covering crop records.")],
    ) -> dict:
        """Check whether the farmer's crop is insured under the crop insurance scheme."""
        path = f"/agri/v1/insurance/{farmer_id}"
        return await bus(esb.get(path, case_id=case_id, consent_id=consent_id, season=season))

    @mcp.tool(annotations=READ)
    async def get_scale_of_finance(
        state: Annotated[str, Field(description="State name.")],
        district: Annotated[str, Field(description="District name.")],
        crop: Annotated[str, Field(description="Crop name, lower case.")],
        case_id: CaseId,
    ) -> dict:
        """Look up the scale of finance: rupees of crop credit per acre for a crop and district."""
        return await bus(
            esb.get(
                "/agri/v1/scale-of-finance",
                case_id=case_id,
                state=state,
                district=district,
                crop=crop,
            )
        )

    return mcp
