"""Early warnings on loans already paid out.

A scan goes over every disbursed loan and asks the outside world what has
changed since the money went out, through the service bus as the
`batch:monitoring` consumer:

- rainfall in the borrower's district this season (public weather data);
- the health of the crop on the borrower's own land, from satellite imagery
  (farm loans only; read under the consent given with the application);
- the borrower's credit bureau record (new late payments or a write-off elsewhere).

Each signal has a severity and a suggested action. A loan with any signal is
flagged on its case, so the underwriter sees it, and the flag is written to the
audit log once (not again on every scan). Nothing here changes a loan: people
decide what to do.
"""

from __future__ import annotations

import asyncio
from typing import Any

from agrisim.portfolio import AGRICULTURE, PRODUCT_NAME
from agrisim.sim import BusCallError
from agrisim.stores.base import DISBURSED

CONSUMER = "batch:monitoring"
RAIN_WATCH, RAIN_HIGH = 75, 60  # rainfall, per cent of normal
CROP_WATCH, CROP_HIGH = 85, 70  # vegetation index, per cent of normal
DRY_SPELL_DAYS = 21


def _signals(case: dict, rain: dict | None, crop: dict | None, bureau: dict | None,
             own_loans: list[dict] | None = None) -> list[dict]:  # fmt: skip
    out = []
    for loan in own_loans or []:
        if loan["status"] == "npa" or loan["max_dpd_12m"] > 30:
            out.append({
                "kind": "bank_loans",
                "severity": "high" if loan["status"] == "npa" else "watch",
                "text": f"Another loan with this bank ({loan['loan_id']}) is "
                        + ("non-performing" if loan["status"] == "npa"
                           else f"{loan['max_dpd_12m']} days late"),
                "action": "Speak to the branch that holds that loan before the first instalment",
            })  # fmt: skip
            break
    agri = (case.get("product") or "crop-loan") in AGRICULTURE
    if rain:
        pct, dry = rain["percent_of_normal"], rain["longest_dry_spell_days"]
        if pct < RAIN_WATCH or (agri and dry >= DRY_SPELL_DAYS):
            out.append({
                "kind": "rainfall",
                "severity": "high" if pct < RAIN_HIGH else "watch",
                "text": f"Rainfall in {rain['district']} is {pct}% of normal this {rain['season']} "
                        f"season, with a dry spell of {dry} days",
                "action": "Call the borrower about the crop; check the crop insurance cover "
                          "and whether the district is declared drought-affected (relief "
                          "and restructuring rules then apply)",
            })  # fmt: skip
    if crop:
        pct = crop["percent_of_normal"]
        if pct < CROP_WATCH:
            out.append({
                "kind": "crop_health",
                "severity": "high" if pct < CROP_HIGH else "watch",
                "text": f"Satellite crop health on the borrower's {crop['area_acres']:g} acres is "
                        f"{pct}% of normal (vegetation index {crop['ndvi']} against "
                        f"{crop['normal_ndvi']})",
                "action": "Ask for a field visit or photographs; if the crop has failed, help "
                          "the borrower file the insurance claim",
            })  # fmt: skip
    if bureau:
        if bureau.get("written_off_24m"):
            out.append({"kind": "bureau", "severity": "high",
                        "text": "A loan at another lender was written off",
                        "action": "Review the account with the credit team"})  # fmt: skip
        elif (bureau.get("max_dpd_24m") or 0) > 30:
            out.append({"kind": "bureau", "severity": "watch",
                        "text": f"Late by up to {bureau['max_dpd_24m']} days at another lender",
                        "action": "Call the borrower before the first instalment"})  # fmt: skip
    return out


async def _get(sim: Any, path: str, case_id: str, consent_id: str | None = None) -> dict | None:
    try:
        return await sim.call(CONSUMER, path, correlation_id=case_id, consent_id=consent_id)
    except BusCallError:
        return None  # no data for this one (unknown district, no mapped land...)


async def _check(sim: Any, case: dict, trail: list[dict]) -> dict:
    case_id = case["case_id"]
    consent_id = f"CNS-{case_id.removeprefix('CASE-')}"
    customer = own = None
    if case.get("customer_id"):
        customer = await _get(sim, f"/cbs/v1/customers/{case['customer_id']}", case_id)
    district = case.get("district") or ((customer or {}).get("address") or {}).get("district")
    rain = await _get(sim, f"/agri/v1/weather/{district}", case_id) if district else None
    crop = bureau = None
    gaps = []
    if customer is None:
        gaps.append("Customer not found in core banking (the simulated systems were reset)")
    else:
        if customer.get("farmer_id") and (case.get("product") or "crop-loan") in AGRICULTURE:
            crop = await _get(sim, f"/agri/v1/crop-health/{customer['farmer_id']}", case_id,
                              consent_id)  # fmt: skip
        bureau = await _get(sim, f"/bureau/v1/reports/{customer['pan']}", case_id, consent_id)
        own = await _get(sim, f"/cbs/v1/customers/{case['customer_id']}/loans", case_id)
    signals = _signals(case, rain, crop, bureau, (own or {}).get("loans") if customer else None)
    # Repayments: the first instalment of every loan here falls due after the simulated
    # today, so nothing can have been missed yet; the date is shown so nobody assumes.
    first_due = None
    for record in reversed(trail):
        detail = record["detail"] or {}
        offer = detail.get("offer") or (detail.get("decision") or {}).get("offer") or {}
        if record["kind"] in ("offer.made", "review.submitted", "decision.made") and offer:
            first_due = offer.get("first_due") or offer.get("due_date")
            break
    severity = ("high" if any(s["severity"] == "high" for s in signals)
                else "watch" if signals else "clear")  # fmt: skip
    return {
        "case_id": case_id,
        "customer_name": case.get("customer_name"),
        "product": PRODUCT_NAME.get(case.get("product") or "crop-loan"),
        "district": district,
        "amount": case.get("amount"),
        "severity": severity,
        "signals": signals,
        "gaps": gaps,
        "first_due": first_due,
        "rainfall_pct": (rain or {}).get("percent_of_normal"),
        "crop_pct": (crop or {}).get("percent_of_normal"),
    }


async def scan(store: Any, sim: Any) -> dict:
    """Check every loan paid out; flag the new warnings on their cases."""
    cases = [c for c in await store.list_cases(limit=1000) if c["status"] == DISBURSED]
    trails = {c["case_id"]: await store.audit_trail(c["case_id"]) for c in cases}
    rows = await asyncio.gather(*(_check(sim, c, trails[c["case_id"]]) for c in cases))
    for row in rows:
        if row["severity"] == "clear":
            continue
        trail = trails[row["case_id"]]
        seen = {tuple(sorted(s["kind"] for s in (r["detail"] or {}).get("signals", [])))
                for r in trail if r["kind"] == "monitoring.flagged"}  # fmt: skip
        kinds = tuple(sorted(s["kind"] for s in row["signals"]))
        if kinds not in seen:
            text = "; ".join(s["text"] for s in row["signals"])
            await store.audit(
                row["case_id"], "monitoring.flagged", f"Early warning ({row['severity']}): {text}",
                actor="early-warning", detail={"severity": row["severity"],
                                               "signals": row["signals"]},
            )  # fmt: skip
    order = {"high": 0, "watch": 1, "clear": 2}
    rows = sorted(rows, key=lambda r: (order[r["severity"]], -(r["amount"] or 0)))
    return {
        "loans": len(rows),
        "high": sum(1 for r in rows if r["severity"] == "high"),
        "watch": sum(1 for r in rows if r["severity"] == "watch"),
        "rows": rows,
        "thresholds": {
            "rainfall_watch": RAIN_WATCH,
            "rainfall_high": RAIN_HIGH,
            "crop_watch": CROP_WATCH,
            "crop_high": CROP_HIGH,
            "dry_spell_days": DRY_SPELL_DAYS,
        },  # fmt: skip
    }
