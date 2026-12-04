"""The MCP servers: thin, stateless adapters from typed tools to bus services.

One server fronts one family of bus services, and the bus only lets it call that
family. A server adds nothing the bus already does.
"""

from __future__ import annotations

import httpx
from fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import JSONResponse

from agrisim.mcp_servers import (
    agri_data,
    business_data,
    core_banking,
    credit_data,
    customer_kyc,
    loan_system,
)
from agrisim.mcp_servers.base import EsbClient, EsbError

BUILDERS = {
    "customer-kyc": customer_kyc.build,
    "core-banking": core_banking.build,
    "loan-system": loan_system.build,
    "credit-data": credit_data.build,
    "agri-data": agri_data.build,
    "business-data": business_data.build,
}


def build_server(
    name: str, esb_url: str, transport: httpx.AsyncBaseTransport | None = None
) -> FastMCP:
    """Build one MCP server, wired to the bus at `esb_url`."""
    esb = EsbClient(f"mcp:{name}", esb_url, transport=transport)
    server = BUILDERS[name](esb)

    @server.custom_route("/health", methods=["GET"])
    async def health(request: Request) -> JSONResponse:
        return JSONResponse({"status": "up", "server": name})

    return server


__all__ = ["BUILDERS", "EsbClient", "EsbError", "build_server"]
