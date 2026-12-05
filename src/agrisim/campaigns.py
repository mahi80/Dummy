"""Pre-approved offers: loans the bank can offer its own customers before they ask.

A campaign run reads what the bank already holds on each customer (the
relationship, KYC, twelve months of the savings account and loans with the bank)
through the service bus as the `batch:campaigns` consumer. Nothing from a bureau
or registry is read for marketing: those need the customer's consent, which is
asked when they take the offer up. So the amount is indicative ("up to"), and the
full checks still run on acceptance; the offer is the starting point of a short
application, never a sanction by itself.

The policy here is simulated and deliberately plain, so every offer and every
exclusion has a reason a person can read.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from agrisim.money import inr

CONSUMER = "batch:campaigns"


@dataclass(frozen=True)
class Policy:
    min_relationship_months: int = 12
    min_active_months: int = 9  # months with money coming in, of the last twelve
    min_credits: float = 60_000  # money in over twelve months
    max_dpd_with_bank: int = 30
    kyc_update_years: tuple[tuple[str, int], ...] = (("high", 2), ("medium", 8), ("low", 10))
    share_of_credits: float = 0.30  # up to this share of a year's money in
    floor: float = 25_000
    cap: float = 200_000  # the collateral-free cap of the crop loan
    rounding: float = 5_000
    valid_days: int = 30


POLICY = Policy()

# Where a customer's line of work leads: the product, and what the money is for.
PRODUCT_FOR = {
    "crop_farming": ("crop-loan", "Kisan Credit Card crop loan",
                     "Seeds, fertiliser and other inputs for the crop"),
    "dairy_poultry": ("dairy-poultry", "Dairy and poultry working capital",
                      "Feed and fodder for the animals"),
    "kirana": ("kirana-working-capital", "Kirana working capital", "Stock for the shop"),
    "micro_enterprise": ("mudra", "Mudra loan", "Equipment or stock for the business"),
    "sme": ("sme-working-capital", "SME working capital", "Working capital for the business"),
}  # fmt: skip


def _months_between(earlier: str, later: date) -> int:
    start = date.fromisoformat(earlier[:10])
    return (later.year - start.year) * 12 + later.month - start.month


def offer_id(customer_id: str, as_of: date) -> str:
    return f"PA-{customer_id.removeprefix('CUST-')}-{as_of:%y%m}"


def assess(customer: dict, as_of: date, policy: Policy = POLICY) -> dict:
    """One customer: an offer with its reasons, or why there is none."""
    reasons, stops = [], []
    months = _months_between(customer["customer_since"], as_of)
    if months < policy.min_relationship_months:
        stops.append(f"With the bank {months} months; {policy.min_relationship_months} needed")
    else:
        reasons.append(f"With the bank for {months // 12} years {months % 12} months")

    if customer.get("on_negative_list"):
        stops.append("On the bank's negative list")
    kyc = customer.get("kyc") or {}
    if kyc.get("status") != "verified":
        stops.append("KYC is not verified")
    limit = dict(policy.kyc_update_years).get(kyc.get("risk") or "high", 2)
    if kyc.get("last_updated") and _months_between(kyc["last_updated"], as_of) > limit * 12:
        stops.append(f"Periodic KYC update overdue ({kyc.get('risk')} risk: every {limit} years)")
    elif kyc.get("risk") == "high":
        stops.append("High-risk customer: offers are not made without a person")

    active, credits = customer["months_with_credits"], customer["credits_12m"]
    if active < policy.min_active_months:
        stops.append(f"Money came in during {active} of the last 12 months; "
                     f"{policy.min_active_months} needed")  # fmt: skip
    if credits < policy.min_credits:
        stops.append(f"{inr(credits)} came in over 12 months; {inr(policy.min_credits)} needed")
    if active >= policy.min_active_months and credits >= policy.min_credits:
        reasons.append(f"{inr(credits)} came into the account over 12 months, "
                       f"in {active} of the months")  # fmt: skip

    loans = customer.get("loans") or []
    worst = max((loan["max_dpd_12m"] for loan in loans), default=0)
    if any(loan["status"] == "npa" for loan in loans):
        stops.append("A loan with the bank is a non-performing asset")
    elif worst > policy.max_dpd_with_bank:
        stops.append(f"A loan with the bank was {worst} days late in the last year")
    elif loans:
        reasons.append(
            "Repaid earlier loans with the bank on time"
            if worst == 0
            else f"Earlier loans with the bank at most {worst} days late"
        )

    product = PRODUCT_FOR.get(customer.get("sector") or "crop_farming", PRODUCT_FOR["crop_farming"])
    amount = min(policy.cap, credits * policy.share_of_credits)
    amount = int(amount // policy.rounding * policy.rounding)
    if amount < policy.floor and not stops:
        stops.append(f"The amount it supports ({inr(amount)}) is below {inr(policy.floor)}")

    row = {
        "customer_id": customer["customer_id"],
        "name": customer["name"],
        "dob": customer["dob"],
        "pan": customer["pan"],
        "district": (customer.get("address") or {}).get("district"),
        "state": (customer.get("address") or {}).get("state"),
        "sector": customer.get("sector") or "crop_farming",
        "eligible": not stops,
    }
    if stops:
        return row | {"why_not": stops}
    return row | {
        "offer_id": offer_id(customer["customer_id"], as_of),
        "product": product[0],
        "product_name": product[1],
        "purpose": product[2],
        "amount": amount,
        "valid_until": (as_of + timedelta(days=policy.valid_days)).isoformat(),
        "reasons": reasons
        + [
            f"Up to {int(policy.share_of_credits * 100)}% of a year's money in, "
            f"at most {inr(policy.cap)}"
        ],  # fmt: skip
    }


async def run(sim: Any) -> dict:
    """A campaign run over every customer, through the bus."""
    extract = await sim.call(CONSUMER, "/cbs/v1/campaigns/extract",
                             correlation_id=f"CAMPAIGN-{date.today():%Y%m%d}")  # fmt: skip
    as_of = date.fromisoformat(extract["as_of"])
    rows = [assess(c, as_of) for c in extract["customers"]]
    offers = [r for r in rows if r["eligible"]]
    return {
        "as_of": as_of.isoformat(),
        "policy": POLICY.__dict__ | {"kyc_update_years": dict(POLICY.kyc_update_years)},
        "customers": len(rows),
        "offers": sorted(offers, key=lambda r: -r["amount"]),
        "excluded": [r for r in rows if not r["eligible"]],
        "total": sum(r["amount"] for r in offers),
    }


def match(campaign: dict, pan: str, dob: str) -> dict | None:
    """The offer for this PAN, if the date of birth agrees. Both must match."""
    pan = (pan or "").strip().upper()
    for row in campaign["offers"]:
        if row["pan"] == pan and row["dob"] == dob:
            return row
    return None
