"""loan-system: books sanctioned loans and reads them back."""

from __future__ import annotations

from typing import Annotated

from fastmcp import FastMCP
from pydantic import Field

from agrisim.mcp_servers.base import READ, WRITE, EsbClient, bus

CaseId = Annotated[str, Field(description="Case this call belongs to; used to trace it.")]


def build(esb: EsbClient) -> FastMCP:
    mcp = FastMCP(
        "loan-system",
        instructions="The bank's loan origination and servicing system, through its service bus.",
    )

    @mcp.tool(annotations=WRITE)
    async def book_loan(
        customer_id: Annotated[str, Field(description="The bank's customer ID.")],
        product: Annotated[str, Field(description="Product code, e.g. 'crop-loan'.")],
        amount: Annotated[float, Field(description="Sanctioned amount in rupees.", gt=0)],
        annual_rate_pct: Annotated[
            float, Field(description="Annual interest rate, percent.", ge=0)
        ],
        due_date: Annotated[str, Field(description="Repayment date, YYYY-MM-DD.")],
        case_id: CaseId,
    ) -> dict:
        """Book a sanctioned loan. Safe to repeat: one case books at most one loan."""
        body = {
            "customer_id": customer_id,
            "product": product,
            "amount": amount,
            "annual_rate_pct": annual_rate_pct,
            "due_date": due_date,
        }
        return await bus(esb.post("/los/v1/loans", case_id=case_id, json=body))

    @mcp.tool(annotations=READ)
    async def get_loan(
        loan_id: Annotated[str, Field(description="Loan ID returned by book_loan.")],
        case_id: CaseId,
    ) -> dict:
        """Read a booked loan's terms and status."""
        return await bus(esb.get(f"/los/v1/loans/{loan_id}", case_id=case_id))

    return mcp
