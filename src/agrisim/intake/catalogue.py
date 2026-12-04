"""The product catalogue as the applicant sees it, and the recommender.

The catalogue is the set of active rule sets: each carries an `offering` block
with the product's name, the sectors it serves, the purposes it is for and its
amount range. Recommending is plain matching on what the applicant said, so the
same words always give the same suggestions and each one says why.
"""

from __future__ import annotations

import re
from typing import Any

from agrisim.money import inr

SECTORS: dict[str, dict[str, str]] = {
    "crop_farming": {"label": "Crop farming", "example": "I grow wheat, onion or paddy"},
    "dairy_poultry": {"label": "Dairy or poultry", "example": "I keep cows, buffaloes or birds"},
    "kirana": {"label": "A small shop", "example": "I run a kirana or general store"},
    "sme": {"label": "A registered business",
            "example": "I run a factory, trading or service firm"},
    "micro_enterprise": {"label": "A small or new business",
                         "example": "Tailoring, repairs, a food stall, a beauty parlour"},
}  # fmt: skip


def offerings(rule_sets: list[dict]) -> list[dict]:
    """One entry per active product that has an offering block."""
    out = []
    for rule_set in rule_sets:
        offering = rule_set.get("offering")
        if offering:
            out.append({"product": rule_set["product"], **offering})
    return out


def sectors_on_offer(rule_sets: list[dict]) -> list[tuple[str, str]]:
    seen: list[str] = []
    for offering in offerings(rule_sets):
        for sector in offering["sectors"]:
            if sector not in seen:
                seen.append(sector)
    order = list(SECTORS)
    seen.sort(key=lambda s: order.index(s) if s in order else len(order))
    return [(s, SECTORS.get(s, {"label": s})["label"]) for s in seen]


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z]+", text.lower()))


def recommend(
    rule_sets: list[dict], sector: str | None, purpose: str | None, amount: float | None
) -> list[dict[str, Any]]:
    """Products for this sector, best fit first, each with the reasons it fits."""
    said = _words(purpose or "")
    text = (purpose or "").lower()
    ranked = []
    for offering in offerings(rule_sets):
        if sector and sector not in offering["sectors"]:
            continue
        hits = [p for p in offering.get("purposes", []) if (" " in p and p in text) or p in said]
        fits_amount = (
            amount is not None and offering["amount_min"] <= amount <= offering["amount_max"]
        )
        reasons = []
        if hits:
            reasons.append("it is for " + ", ".join(sorted(set(hits))[:3]))
        span = f"{inr(offering['amount_min'])} to {inr(offering['amount_max'])}"
        if amount is not None:
            reasons.append(
                f"{inr(amount)} is within its range of {span}"
                if fits_amount
                else f"its range is {span}, so {inr(amount)} would need to change"
            )
        ranked.append(
            {
                "product": offering["product"],
                "name": offering["name"],
                "tagline": offering["tagline"],
                "score": len(hits) * 2 + (1 if fits_amount else 0),
                "fits_amount": fits_amount,
                "amount_min": offering["amount_min"],
                "amount_max": offering["amount_max"],
                "why": "; ".join(reasons),
            }
        )
    ranked.sort(key=lambda r: r["score"], reverse=True)
    return ranked
