"""Tailoring: fit the product to the borrower's cash flow, and note what else fits.

Runs after the data is gathered and before the rules decide. It reads the
account's monthly inflows, finds whether income is seasonal (harvest months) or
steady, and picks the repayment plan the product's rule set allows for that
pattern: instalments that fall just after the months money comes in. It also
lists other products in the catalogue the applicant could ask about.

It decides nothing about credit: the rule engine still sets the lane, the limit
and the price. Every choice carries the policy clause it follows.
"""

from __future__ import annotations

import calendar
from datetime import date
from typing import Any

SEASONAL_SHARE = 0.45  # two busiest months bring in at least this share: income is seasonal


def cash_flow(account: dict | None) -> dict | None:
    """Monthly inflows summarised: total, busiest months and the pattern."""
    if not account or not account.get("monthly_credits"):
        return None
    months = account["monthly_credits"]
    total = sum(m["amount"] for m in months)
    if total <= 0:
        return {"total": 0, "pattern": "none", "peaks": [], "months": months, "peak_share": 0}
    ranked = sorted(months, key=lambda m: m["amount"], reverse=True)
    peaks = ranked[:2]
    share = sum(m["amount"] for m in peaks) / total
    return {
        "total": round(total),
        "months": months,
        "peaks": sorted(int(m["month"][5:7]) for m in peaks),
        "peak_share": round(share, 2),
        "pattern": "seasonal" if share >= SEASONAL_SHARE else "steady",
        "average": round(total / len(months)),
    }


def _next_after(month: int, today: date) -> date:
    """The 10th of the month after `month`, at least a month from today."""
    due_month = month % 12 + 1
    year = today.year
    candidate = date(year, due_month, 10)
    while (candidate - today).days < 30:
        year += 1
        candidate = date(year, due_month, 10)
    return candidate


def tailor(
    rule_set: dict,
    application: dict,
    facts: dict,
    catalogue: list[dict],
    today: date,
) -> dict[str, Any]:
    flow = cash_flow(facts.get("account"))
    repayment = rule_set.get("repayment") or {}
    options = repayment.get("options") or [{"plan": "harvest_bullet", "when": "any"}]
    pattern = (flow or {}).get("pattern", "unknown")
    option = next((o for o in options if o.get("when") in (pattern, "any")), options[-1])
    plan: dict[str, Any] = {"plan": option["plan"]}
    ref = option.get("policy_ref") or repayment.get("policy_ref")
    choices: list[dict] = []

    if option["plan"] == "revolving":
        why = (
            "Sales come in steadily, so a running limit that you draw and repay as stock turns "
            "over costs less than a term loan: interest is charged only on what is drawn."
            if pattern == "steady"
            else "Working capital for a business is a running limit, renewed each year."
        )
        choices.append({"choice": "Cash credit limit, renewed every year", "why": why,
                         "policy_ref": ref})  # fmt: skip
    elif option["plan"] == "harvest_bullet":
        season = application.get("season", "rabi")
        due = (rule_set["params"].get("due_dates") or {}).get(season)
        when = f"{calendar.month_name[int(due[:2])]} {int(due[3:])}" if due else "a year out"
        choices.append({
            "choice": f"One payment after the {season} harvest, due {when}",
            "why": "A crop loan is repaid from the sale of the crop it paid for.",
            "policy_ref": ref,
        })  # fmt: skip
    else:
        every = int(option["every_months"])
        plan["every_months"] = every
        if every == 6 and flow and flow["peaks"]:
            # Anchor on the busiest month: one instalment just after it, one six months on.
            busiest = int(max(flow["months"], key=lambda m: m["amount"])["month"][5:7])
            months = sorted({busiest % 12 + 1, (busiest + 6) % 12 + 1})
            first = min(_next_after(m - 1 or 12, today) for m in months)
            plan["first_due"] = first.isoformat()
            names = " and ".join(calendar.month_name[m] for m in months)
            choices.append({
                "choice": f"Half-yearly instalments, due each {names}",
                "why": f"Most money arrives around harvest: {flow['peak_share']:.0%} of the "
                       f"account's inflows came in {calendar.month_name[flow['peaks'][0]]} and "
                       f"{calendar.month_name[flow['peaks'][1]]}, with the most in "
                       f"{calendar.month_name[busiest]}. So one instalment falls just after the "
                       "busiest month and the other six months later.",
                "policy_ref": ref,
            })  # fmt: skip
        else:
            why = (
                "Inflows arrive evenly through the year, so small monthly payments suit them."
                if pattern == "steady"
                else "No account history to time instalments to, so the standard monthly plan."
            )
            choices.append({"choice": "Monthly instalments", "why": why, "policy_ref": ref})

    # Existing borrowing: say what is already running, so instalments do not pile up.
    loans = [loan for loan in (facts.get("loans") or []) if loan.get("status") == "active"]
    bureau = facts.get("bureau") or {}
    if loans or bureau.get("active_loans"):
        choices.append({
            "choice": "Existing loans counted",
            "why": f"{len(loans)} active loan(s) with the bank and "
                   f"{bureau.get('active_loans', 0)} at other lenders; the limit uses only the "
                   "share of inflows the policy leaves free for repayment.",
            "policy_ref": (rule_set.get("limit") or {}).get("policy_ref"),
        })  # fmt: skip

    # Other products this applicant could ask about.
    sector = (application.get("applicant") or {}).get("sector") or "crop_farming"
    alternatives = []
    for other in catalogue:
        offering = other.get("offering") or {}
        if other["product"] == rule_set["product"] or sector not in offering.get("sectors", []):
            continue
        alternatives.append({
            "product": other["product"],
            "name": offering.get("name", other["product"]),
            "tagline": offering.get("tagline", ""),
        })  # fmt: skip

    return {"cash_flow": flow, "plan": plan, "choices": choices, "alternatives": alternatives}
