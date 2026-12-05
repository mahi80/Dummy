"""Loan origination and servicing: books loans and keeps their terms."""

from __future__ import annotations

from agrisim.sot.errors import SotError
from agrisim.world.model import World


class LoanSystem:
    def __init__(self, world: World) -> None:
        self.world = world

    def book_loan(
        self,
        case_id: str,
        customer_id: str,
        product: str,
        amount: float,
        annual_rate_pct: float,
        due_date: str,
    ) -> dict:
        if customer_id not in self.world.customers:
            raise SotError("LOS-404", f"customer {customer_id} not found", 404)
        if amount <= 0:
            raise SotError("LOS-422", "amount must be positive", 422)
        for loan in self.world.booked_loans.values():  # idempotent on the case ID
            if loan["case_id"] == case_id:
                return loan | {"duplicate": True}
        # The loan number comes from the case, so it is unique for good: a counter here
        # would start again whenever the simulated systems restart.
        suffix = case_id.removeprefix("CASE-") if case_id.startswith("CASE-") else case_id
        loan_id = f"LN-{suffix}"
        n = 2
        while loan_id in self.world.booked_loans:
            loan_id, n = f"LN-{suffix}-{n}", n + 1
        loan = {
            "loan_id": loan_id,
            "case_id": case_id,
            "customer_id": customer_id,
            "product": product,
            "amount": float(amount),
            "annual_rate_pct": float(annual_rate_pct),
            "due_date": due_date,
            "booked_on": self.world.business_date.isoformat(),
            "status": "booked",
        }
        self.world.booked_loans[loan["loan_id"]] = loan
        return loan | {"duplicate": False}

    def get_loan(self, loan_id: str) -> dict:
        try:
            return self.world.booked_loans[loan_id]
        except KeyError:
            raise SotError("LOS-404", f"loan {loan_id} not found", 404) from None
