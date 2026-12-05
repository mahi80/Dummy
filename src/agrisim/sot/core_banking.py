"""Core banking: customers, savings accounts, existing loans, disbursals."""

from __future__ import annotations

from dataclasses import asdict

from agrisim.sot.errors import SotError
from agrisim.world.generator import months_before
from agrisim.world.model import Customer, Txn, World
from agrisim.world.onboard import open_customer


class CoreBanking:
    def __init__(self, world: World) -> None:
        self.world = world

    def _customer(self, customer_id: str) -> Customer:
        try:
            return self.world.customers[customer_id]
        except KeyError:
            raise SotError("CBS-404", f"customer {customer_id} not found", 404) from None

    def get_customer(self, customer_id: str) -> dict:
        c = self._customer(customer_id)
        return {
            "customer_id": c.customer_id,
            "name": c.name,
            "dob": c.dob,
            "mobile": c.mobile,
            "pan": c.pan,
            "address": {"village": c.village, "district": c.district, "state": c.state},
            "customer_since": c.customer_since,
            "kyc": {"status": c.kyc_status, "last_updated": c.kyc_last_updated, "risk": c.kyc_risk},
            "farmer_id": c.farmer_id,
            "account_no": c.account_no,
            "sector": c.sector,
            "origin": c.origin,
        }

    def open_customer(self, details: dict) -> dict:
        """Find a customer by PAN, or open one. Safe to repeat: the PAN is the key."""
        customer, opened = open_customer(self.world, details)
        return self.get_customer(customer.customer_id) | {"opened": opened}

    def account_summary(self, customer_id: str, months: int = 12) -> dict:
        c = self._customer(customer_id)
        today = self.world.business_date
        start = months_before(today, months).isoformat()
        window = [t for t in c.transactions if start <= t.date < today.isoformat()]
        credits = [t for t in window if t.kind == "credit"]
        total_credits = sum(t.amount for t in credits)
        by_month: dict[str, float] = {}
        for i in range(months, 0, -1):
            by_month[months_before(today, i).isoformat()[:7]] = 0.0
        for t in credits:
            if t.date[:7] in by_month:
                by_month[t.date[:7]] += t.amount
        return {
            "account_no": c.account_no,
            "from": start,
            "to": today.isoformat(),
            "months": months,
            "total_credits": total_credits,
            "total_debits": sum(t.amount for t in window if t.kind == "debit"),
            "credit_count": len(credits),
            "months_with_credits": len({t.date[:7] for t in credits}),
            "average_monthly_credit": round(total_credits / months, 2),
            "largest_credit": max((t.amount for t in credits), default=0.0),
            "monthly_credits": [{"month": m, "amount": round(a, 2)} for m, a in by_month.items()],
        }

    def campaign_extract(self) -> dict:
        """What the bank already knows of its own customers, for a pre-approval run.

        Internal data only: the relationship, KYC, the savings account and loans with
        this bank. Nothing from a bureau or registry leaves for marketing.
        """
        rows = []
        for c in self.world.customers.values():
            if c.origin != "seeded":
                continue  # opened by an application: not yet a customer to market to
            summary = self.account_summary(c.customer_id)
            rows.append(
                self.get_customer(c.customer_id)
                | {
                    "credits_12m": summary["total_credits"],
                    "months_with_credits": summary["months_with_credits"],
                    "loans": [asdict(loan) for loan in c.loans],
                    "on_negative_list": c.pan in self.world.watchlist,  # the bank's own list
                }
            )
        return {"as_of": self.world.business_date.isoformat(), "customers": rows}

    def loans(self, customer_id: str) -> dict:
        c = self._customer(customer_id)
        return {"customer_id": c.customer_id, "loans": [asdict(loan) for loan in c.loans]}

    def disburse(self, customer_id: str, account_no: str, loan_id: str, amount: float) -> dict:
        c = self._customer(customer_id)
        # Digital lending rule: the money goes to the borrower's own account, nowhere else.
        if account_no != c.account_no:
            raise SotError("CBS-422", "account does not belong to the borrower", 422)
        loan = self.world.booked_loans.get(loan_id)
        if loan is None or loan["customer_id"] != customer_id:
            raise SotError("CBS-404", f"no booked loan {loan_id} for this customer", 404)
        if round(float(amount), 2) != round(float(loan["amount"]), 2):
            raise SotError("CBS-422", "amount differs from the booked loan", 422)
        if loan_id in self.world.disbursals:  # idempotent on the loan ID
            return self.world.disbursals[loan_id] | {"duplicate": True}

        value_date = self.world.business_date.isoformat()
        c.transactions.append(Txn(value_date, float(amount), "credit", f"LOAN DISBURSAL {loan_id}"))
        record = {
            "reference": f"DSB-{loan_id.removeprefix('LN-')}",  # unique, like the loan
            "loan_id": loan_id,
            "customer_id": customer_id,
            "account_no": account_no,
            "amount": float(amount),
            "value_date": value_date,
        }
        self.world.disbursals[loan_id] = record
        loan["status"] = "disbursed"
        return record | {"duplicate": False}
