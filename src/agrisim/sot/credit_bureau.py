"""Credit bureau: one consumer report per PAN, or none for a new-to-credit borrower.

The report is shaped like a CIBIL consumer report: a score, an account list with
each account's payment history, and recent enquiries. All of it is synthetic.
"""

from __future__ import annotations

import hashlib
import random
from dataclasses import asdict

from agrisim.world.generator import months_before
from agrisim.world.model import World

_KINDS = (
    ("Kisan Credit Card", 50_000, 160_000),
    ("Two-wheeler loan", 40_000, 90_000),
    ("Gold loan", 20_000, 80_000),
    ("Consumer durable loan", 15_000, 45_000),
    ("Personal loan", 50_000, 150_000),
)
_LENDERS = ("Sahyadri Gramin Bank (sim)", "Narmada Finance (sim)", "Kisan Co-op Bank (sim)",
            "Bharat Microfinance (sim)", "Central Credit Ltd (sim)")  # fmt: skip


class CreditBureau:
    def __init__(self, world: World) -> None:
        self.world = world

    def report(self, pan: str) -> dict:
        report = self.world.bureau.get(pan)
        if report is None:
            # Having no credit history is an answer, not an error.
            return {
                "found": False,
                "pan": pan,
                "reason": "no credit history",
                "bureau": "CIBIL (simulated)",
            }
        data = {"found": True, "bureau": "CIBIL (simulated)"} | asdict(report)
        rng = random.Random(int(hashlib.sha256(pan.encode()).hexdigest()[:10], 16))
        today = self.world.business_date
        accounts = []
        total = max(report.active_loans + rng.randint(1, 2), 1)
        for i in range(total):
            kind, low, high = _KINDS[rng.randrange(len(_KINDS))]
            active = i < report.active_loans
            # Payment history, newest first: days past due for each of the last 24 months.
            history = [0] * 24
            if report.max_dpd_24m and i == 0:
                worst = rng.randrange(2, 18)
                history[worst] = report.max_dpd_24m
                history[worst + 1] = max(0, report.max_dpd_24m - 30)
            sanctioned = round(rng.uniform(low, high), -3)
            accounts.append(
                {
                    "type": kind,
                    "lender": _LENDERS[rng.randrange(len(_LENDERS))],
                    "opened": months_before(today, rng.randint(8, 60)).isoformat(),
                    "sanctioned": sanctioned,
                    "outstanding": round(sanctioned * rng.uniform(0.2, 0.8), -2) if active else 0,
                    "status": (
                        "Written off"
                        if report.written_off_24m and i == 0
                        else "Active"
                        if active
                        else "Closed"
                    ),
                    "max_dpd": max(history),
                    "dpd_24m": history,
                }
            )
        data["accounts"] = accounts
        data["enquiries"] = [
            {
                "date": months_before(today, rng.randint(0, 5), rng.randint(1, 28)).isoformat(),
                "purpose": rng.choice(("Agricultural loan", "Personal loan", "Consumer loan")),
            }
            for _ in range(report.enquiries_6m)
        ]
        return data
