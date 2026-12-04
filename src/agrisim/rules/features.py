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


def _declared_turnover(app: dict[str, Any]) -> float | None:
    if app.get("annual_turnover"):
        return float(app["annual_turnover"])
    for key in ("monthly_income", "monthly_sales"):
        if app.get(key):
            return float(app[key]) * 12
    return None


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
    crop = application.get("crop")
    claimed_acres = float(application.get("acres") or 0)
    sown = None
    if crops is not None and crop:
        sown = sum(c["area_acres"] for c in crops if c["crop"] == crop)
    verified_acres = 0.0
    if land and sown is not None:
        verified_acres = min(claimed_acres, land_area, sown)

    # What the applicant typed, against the bank's record (only for live applicants).
    typed = (application.get("applicant") or {}).get("name")
    applicant_name_match = name_similarity(typed, name) if typed and name else None

    # Documents the applicant uploaded, as checked by the journey.
    docs = facts.get("documents") or {}
    checks = docs.get("checks") or []
    quote = (docs.get("by_kind") or {}).get("tractor_quotation")
    asset_price = float(application["asset_price"]) if application.get("asset_price") else None
    quoted = quote.get("price") if quote else None
    tolerance = params.get("quote_tolerance_pct", 5) / 100

    # Business records (GST and Udyam), for products that lend to a business.
    business = facts.get("business")
    gst = (business or {}).get("gst")
    udyam = (business or {}).get("udyam")
    declared = _declared_turnover(application)
    gst_turnover = gst["turnover_12m"] if gst else None
    started = (udyam or {}).get("started_on") or (gst or {}).get("registered_on")
    gst_doc = (docs.get("by_kind") or {}).get("gst_return")
    passbook = (docs.get("by_kind") or {}).get("milk_society_passbook")
    units = float(application["units"]) if application.get("units") else None
    seen_units = None
    if passbook and passbook.get("fields", {}).get("animals"):
        found = re.search(r"[0-9]+(?:\.[0-9]+)?", passbook["fields"]["animals"])
        seen_units = float(found.group()) if found else None

    bureau_found = bool(bureau and bureau.get("found"))
    annual_credits = account["total_credits"] if account else None

    return {
        "requested_amount": requested,
        "product": application.get("product", "crop-loan"),
        "crop": crop,
        "season": application.get("season", "annual"),
        "acres_claimed": claimed_acres,
        "applicant_name_match": applicant_name_match,
        # Documents
        "docs_uploaded": len(checks),
        "doc_checks_failed": sum(1 for c in checks if c["result"] == "failed"),
        "asset_price": asset_price,
        "quotation_found": (quote is not None) if application.get("asset_price") else None,
        "asset_price_verified": quoted,
        "quotation_price_matches": (
            abs(quoted - asset_price) <= asset_price * tolerance if quoted and asset_price else None
        ),
        # Business
        "declared_turnover": declared,
        "gst_found": (gst is not None) if business is not None else None,
        "gst_turnover_12m": gst_turnover,
        "gst_on_time_share": gst["on_time_share"] if gst else None,
        "gst_turnover_ratio": (
            round(gst_turnover / declared, 2) if gst_turnover is not None and declared else None
        ),
        "gst_return_turnover": gst_doc.get("turnover") if gst_doc else None,
        "udyam_found": (udyam is not None) if business is not None else None,
        "udyam_category": udyam["category"] if udyam else None,
        "business_vintage_months": (
            months_between(date.fromisoformat(started), today) if started else None
        ),
        "business_name": application.get("business_name"),
        # Animals
        "unit_kind": application.get("unit_kind"),
        "units_claimed": units,
        "units_verified": min(units, seen_units) if units and seen_units is not None else None,
        "units_shortfall": (
            max(0.0, units - seen_units) if units and seen_units is not None else None
        ),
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
