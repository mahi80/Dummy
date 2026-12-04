"""Turn the facts a journey gathered into the named features the rules test.

Rules live in the rule store as data. They refer to features by name, so this is
the one place where raw system responses are interpreted.
"""

from __future__ import annotations

import re
from datetime import date
from difflib import SequenceMatcher
from typing import Any


def name_similarity(a: str, b: str) -> float:
    """0..1 similarity of two person names, ignoring case, punctuation and word order."""

    def norm(name: str) -> str:
        return " ".join(sorted(re.sub(r"[^a-z ]", " ", name.lower()).split()))

    return round(SequenceMatcher(None, norm(a), norm(b)).ratio(), 3)


def months_between(start: date, end: date) -> int:
    return (end.year - start.year) * 12 + (end.month - start.month)


def _add_years(day: date, years: int) -> date:
    try:
        return day.replace(year=day.year + years)
    except ValueError:  # 29 February
        return day.replace(year=day.year + years, day=28)


def derive_features(
    application: dict[str, Any],
    facts: dict[str, Any],
    data_gaps: list[str],
    params: dict[str, Any],
    today: date,
) -> dict[str, Any]:
    customer = facts.get("customer") or {}
    ckyc, screening = facts.get("ckyc"), facts.get("screening")
    account, loans = facts.get("account"), facts.get("loans")
    bureau, land, crops = facts.get("bureau"), facts.get("land"), facts.get("crops")
    sof = facts.get("scale_of_finance")
    requested = float(application["requested_amount"])
    name = customer.get("name", "")
    kyc = customer.get("kyc") or {}

    kyc_update_due = None
    if kyc.get("last_updated"):
        years = params["kyc_update_years"].get(kyc.get("risk", "low"), 10)
        kyc_update_due = _add_years(date.fromisoformat(kyc["last_updated"]), years) < today

    land_name_match = name_similarity(name, land["owner_name"]) if land else None
    land_encumbered = any(p["encumbered"] for p in land["parcels"]) if land else None
    land_area = land["total_area_acres"] if land else None
    sown = None
    if crops is not None:
        sown = sum(c["area_acres"] for c in crops if c["crop"] == application["crop"])
    verified_acres = 0.0
    if land and sown is not None:
        verified_acres = min(float(application["acres"]), land_area, sown)

    bureau_found = bool(bureau and bureau.get("found"))
    annual_credits = account["total_credits"] if account else None

    return {
        "requested_amount": requested,
        "crop": application["crop"],
        "season": application["season"],
        "acres_claimed": float(application["acres"]),
        # KYC
        "watchlist_hit": screening["hit"] if screening else None,
        "ckyc_found": ckyc is not None,
        "kyc_name_match": name_similarity(name, ckyc["name"]) if ckyc else None,
        "kyc_risk": kyc.get("risk"),
        "kyc_update_due": kyc_update_due,
        "vintage_months": (
            months_between(date.fromisoformat(customer["customer_since"]), today)
            if customer.get("customer_since")
            else None
        ),
        # Land and crop
        "has_farmer_id": bool(customer.get("farmer_id")),
        "land_found": land is not None,
        "land_name_match": land_name_match,
        "land_encumbered": land_encumbered,
        "land_area_acres": land_area,
        "sown_acres": sown,
        "verified_acres": verified_acres,
        "land_clear": bool(
            land and not land_encumbered and land_name_match >= params["name_match_min"]
        ),
        "scale_of_finance": sof["rupees_per_acre"] if sof else None,
        # Credit bureau
        "bureau_found": bureau_found,
        "bureau_score": bureau["score"] if bureau_found else None,
        "bureau_max_dpd_24m": bureau["max_dpd_24m"] if bureau_found else None,
        "bureau_written_off_24m": bureau["written_off_24m"] if bureau_found else None,
        # Behaviour with the bank
        "months_with_credits": account["months_with_credits"] if account else None,
        "annual_credits": annual_credits,
        "inflow_cover": round(annual_credits / requested, 2)
        if annual_credits is not None
        else None,
        "bank_max_dpd_12m": (
            max((loan["max_dpd_12m"] for loan in loans), default=0) if loans is not None else None
        ),
        # Completeness of the file
        "data_gaps": sorted(data_gaps),
        "data_gap_count": len(data_gaps),
    }
