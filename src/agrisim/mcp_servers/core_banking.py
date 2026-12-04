"""core-banking: customer profile, account behaviour, existing loans, disbursal."""

from __future__ import annotations

from typing import Annotated

from fastmcp import FastMCP
from pydantic import Field

from agrisim.mcp_servers.base import READ, WRITE, EsbClient, bus

CaseId = Annotated[str, Field(description="Case this call belongs to; used to trace it.")]
CustomerId = Annotated[str, Field(description="The bank's customer ID.")]


def build(esb: EsbClient) -> FastMCP:
    mcp = FastMCP(
        "core-banking",
        instructions="The bank's core banking system, reached through its service bus.",
    )

    @mcp.tool(annotations=READ)
    async def get_customer(customer_id: CustomerId, case_id: CaseId) -> dict:
        """Fetch a customer's profile, KYC status, farmer ID and savings account number."""
        return await bus(esb.get(f"/cbs/v1/customers/{customer_id}", case_id=case_id))

    @mcp.tool(annotations=READ)
    async def get_account_summary(
        customer_id: CustomerId,
        case_id: CaseId,
        months: Annotated[int, Field(description="Months of history to summarise.", ge=1)] = 12,
    ) -> dict:
        """Summarise savings-account credits and debits over recent months."""
        path = f"/cbs/v1/customers/{customer_id}/account-summary"
        return await bus(esb.get(path, case_id=case_id, months=months))

    @mcp.tool(annotations=READ)
    async def get_existing_loans(customer_id: CustomerId, case_id: CaseId) -> dict:
        """List the customer's loans with the bank and how they were repaid."""
        return await bus(esb.get(f"/cbs/v1/customers/{customer_id}/loans", case_id=case_id))

    @mcp.tool(annotations=WRITE)
    async def disburse_loan(
        customer_id: CustomerId,
        account_no: Annotated[str, Field(description="The borrower's own savings account.")],
        loan_id: Annotated[str, Field(description="A loan already booked in the loan system.")],
        amount: Annotated[float, Field(description="Rupees; must equal the booked amount.", gt=0)],
        case_id: CaseId,
    ) -> dict:
        """Pay a booked loan into the borrower's own account. Safe to repeat for one loan."""
        body = {
            "customer_id": customer_id,
            "account_no": account_no,
            "loan_id": loan_id,
            "amount": amount,
        }
        return await bus(esb.post("/cbs/v1/disbursals", case_id=case_id, json=body))

    return mcp
