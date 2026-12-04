"""The decision engine: evaluates a rule set against a case's features.

The rule set is data (a document in the rule store). Nothing here knows any
threshold; a new rule-set version changes decisions without a code change. The
engine is deterministic and uses no language model.
"""

from __future__ import annotations

import math
import operator
from datetime import date
from typing import Any

from agrisim.rules.features import months_between

OPS = {
    "eq": operator.eq,
    "ne": operator.ne,
    "gt": operator.gt,
    "gte": operator.ge,
    "lt": operator.lt,
    "lte": operator.le,
    "in": lambda actual, expected: actual in expected,
}


def test(cond: dict[str, Any], facts: dict[str, Any], params: dict[str, Any]) -> bool:
    """Evaluate one condition. A missing fact never satisfies a comparison."""
    if "all" in cond:
        return all(test(c, facts, params) for c in cond["all"])
    if "any" in cond:
        return any(test(c, facts, params) for c in cond["any"])
    if "not" in cond:
        return not test(cond["not"], facts, params)
    actual = facts.get(cond["fact"])
    op = cond["op"]
    if op == "missing":
        return actual is None
    if op == "present":
        return actual is not None
    if actual is None:
        return False
    expected = params[cond["param"]] if "param" in cond else cond["value"]
    return OPS[op](actual, expected)


def run_scorecard(rule_set: dict, features: dict) -> tuple[int, list[dict]]:
    """Score each factor with its first matching bin."""
    lines, total = [], 0
    for factor in rule_set["scorecard"]:
        for bin_ in factor["bins"]:
            cond = {"fact": factor["fact"], **bin_}
            if "op" not in bin_ or test(cond, features, rule_set["params"]):
                total += bin_["points"]
                lines.append(
                    {
                        "id": factor["id"],
                        "label": factor["label"],
                        "value": features.get(factor["fact"]),
                        "points": bin_["points"],
                        "max": factor["max"],
                        "reason": bin_.get("reason"),
                        "text": bin_.get("text"),
                    }
                )
                break
    return total, lines


def _round_down(amount: float, step: int) -> int:
    return int(math.floor(amount / step) * step)


def _scale_of_finance_limit(features: dict, params: dict) -> dict | None:
    """Crop loan: scale of finance x verified acres, plus two percentage add-ons."""
    per_acre, acres = features.get("scale_of_finance"), features.get("verified_acres") or 0
    if not per_acre or acres <= 0:
        return None
    crop = per_acre * acres
    household = crop * params["household_component"]
    maintenance = crop * params["maintenance_component"]
    eligible = _round_down(crop + household + maintenance, params["limit_rounding"])
    return {
        "method": "scale_of_finance",
        "scale_of_finance": per_acre,
        "verified_acres": acres,
        "crop_component": round(crop),
        "household_component": round(household),
        "maintenance_component": round(maintenance),
        "eligible": eligible,
        "collateral_free_cap": params["collateral_free_cap"],
        "lines": [
            {
                "label": f"Scale of finance ₹{per_acre:,.0f} × {acres:g} verified acres",
                "amount": round(crop),
            },
            {"label": "Household needs", "amount": round(household)},
            {"label": "Farm upkeep", "amount": round(maintenance)},
            {"label": "Eligible limit, rounded down", "amount": eligible},
        ],
    }


def annuity_factor(rate_pct: float, every_months: int, count: int) -> float:
    """Present value of 1 rupee paid every `every_months` months, `count` times."""
    r = rate_pct / 100 * every_months / 12
    return count if r == 0 else (1 - (1 + r) ** -count) / r


def _asset_finance_limit(features: dict, params: dict) -> dict | None:
    """Tractor or machine: the lower of price less margin, and what repayments can carry."""
    price = features.get("asset_price_verified") or features.get("asset_price")
    if not price:
        return None
    margin = params["margin_pct"] / 100
    price_cap = price * (1 - margin)
    inflow = features.get("annual_credits")
    lines = [
        {
            "label": f"Price ₹{price:,.0f} less {params['margin_pct']:g}% margin paid by you",
            "amount": round(price_cap),
        },
    ]
    capacity = None
    if inflow is not None:
        yearly = inflow * params["surplus_share"]
        every = 6
        count = params["tenor_months"] // every
        capacity = yearly * every / 12 * annuity_factor(params["capacity_rate_pct"], every, count)
        lines.append(
            {
                "label": f"Repayment capacity: {params['surplus_share']:.0%} of yearly inflows "
                f"₹{inflow:,.0f}, over {params['tenor_months'] // 12} years",
                "amount": round(capacity),
            }
        )
    binding = (
        "price less margin" if capacity is None or price_cap <= capacity else "repayment capacity"
    )
    eligible = _round_down(
        min(price_cap, capacity if capacity is not None else price_cap), params["limit_rounding"]
    )
    lines.append(
        {"label": f"Eligible limit: the lower ({binding}), rounded down", "amount": eligible}
    )
    return {
        "method": "asset_finance",
        "asset_price": price,
        "margin_pct": params["margin_pct"],
        "price_cap": round(price_cap),
        "repayment_capacity": round(capacity) if capacity is not None else None,
        "binding": binding,
        "eligible": eligible,
        "collateral_free_cap": params["collateral_free_cap"],
        "lines": lines,
    }


LIMITS = {"scale_of_finance": _scale_of_finance_limit, "asset_finance": _asset_finance_limit}


def eligible_limit(features: dict, params: dict, rule_set: dict | None = None) -> dict | None:
    method = ((rule_set or {}).get("limit") or {}).get("method", "scale_of_finance")
    return LIMITS[method](features, params)


def due_date(season: str, params: dict, today: date) -> date:
    """Repayment falls after harvest: a fixed day for each season, else a year out."""
    month_day = (params.get("due_dates") or {}).get(season)
    if not month_day:
        months = today.month - 1 + params.get("annual_tenor_months", 12)
        return date(today.year + months // 12, months % 12 + 1, min(today.day, 28))
    month, day = map(int, month_day.split("-"))
    due = date(today.year, month, day)
    return due if due > today else date(today.year + 1, month, day)


def _add_months(day: date, months: int) -> date:
    index = day.year * 12 + day.month - 1 + months
    return date(index // 12, index % 12 + 1, min(day.day, 28))


def default_plan(rule_set: dict) -> dict:
    options = (rule_set.get("repayment") or {}).get("options") or [{"plan": "harvest_bullet"}]
    return dict(options[-1])


def schedule(
    amount: float, rate_pct: float, plan: dict, features: dict, params: dict, today: date
) -> list[dict]:
    """The repayment schedule: when each payment falls and what it pays."""
    if plan["plan"] == "harvest_bullet":
        due = due_date(features.get("season", "annual"), params, today)
        days = (due - today).days
        interest = round(amount * rate_pct / 100 * days / 365)
        return [
            {
                "due": due.isoformat(),
                "principal": round(amount),
                "interest": interest,
                "payment": round(amount) + interest,
                "balance": 0,
            }
        ]
    every = int(plan["every_months"])
    count = int(plan.get("count") or params["tenor_months"] // every)
    first = (
        date.fromisoformat(plan["first_due"])
        if plan.get("first_due")
        else _add_months(today, every)
    )
    r = rate_pct / 100 * every / 12
    payment = amount / annuity_factor(rate_pct, every, count)
    balance, rows = float(amount), []
    for n in range(count):
        interest = balance * r
        principal = min(balance, payment - interest)
        balance -= principal
        rows.append(
            {
                "due": _add_months(first, n * every).isoformat(),
                "principal": round(principal),
                "interest": round(interest),
                "payment": round(principal + interest),
                "balance": max(0, round(balance)),
            }
        )
    return rows


PLAN_TEXT = {
    "harvest_bullet": "one payment after harvest",
    1: "monthly instalments",
    3: "quarterly instalments",
    6: "half-yearly instalments",
    12: "yearly instalments",
}


def make_offer(
    amount: float, score: int, features: dict, rule_set: dict, today: date, plan: dict | None = None
) -> dict:
    params = rule_set["params"]
    plan = plan or default_plan(rule_set)
    facts = {**features, "score": score}
    rate = next(
        row["annual_rate_pct"]
        for row in rule_set["pricing"]
        if "when" not in row or test(row["when"], facts, params)
    )
    rows = schedule(amount, rate, plan, features, params, today)
    due = date.fromisoformat(rows[-1]["due"])
    tenor = max(1, months_between(today, due))
    fee = round(amount * params["processing_fee_pct"] / 100)
    words = PLAN_TEXT.get(
        "harvest_bullet" if plan["plan"] == "harvest_bullet" else plan["every_months"],
        "instalments",
    )
    return {
        "amount": float(amount),
        "annual_rate_pct": rate,
        "processing_fee": fee,
        # Simple annualised cost: interest rate plus the one-time fee spread over the tenor.
        "apr_pct": round(rate + params["processing_fee_pct"] * 12 / tenor, 2),
        "due_date": due.isoformat(),
        "first_due": rows[0]["due"],
        "tenor_months": tenor,
        "plan": plan,
        "repayment": words if len(rows) > 1 else "single payment after harvest",
        "installments": len(rows),
        "installment": rows[0]["payment"] if len(rows) > 1 else None,
        "total_interest": sum(row["interest"] for row in rows),
        "schedule": rows,
        "cooling_off_days": params["cooling_off_days"],
    }


def decide(rule_set: dict, features: dict, today: date, plan: dict | None = None) -> dict[str, Any]:
    """Return the lane, the reasons, the score, the limit and the offer for one case."""
    params = rule_set["params"]
    score, scorecard = run_scorecard(rule_set, features)
    facts = {**features, "score": score}

    trace, reasons = [], []
    for kind in ("hard_stops", "referrals"):
        for rule in rule_set[kind]:
            hit = test(rule["when"], facts, params)
            trace.append(
                {"id": rule["id"], "kind": kind, "triggered": hit, "policy_ref": rule["policy_ref"]}
            )
            if hit:
                reasons.append(
                    {
                        "code": rule["id"],
                        "text": rule["text"],
                        "policy_ref": rule["policy_ref"],
                        "kind": "hard_stop" if kind == "hard_stops" else "referral",
                        # What the applicant may be told, when that differs from the reason.
                        "customer_text": rule.get("customer_text"),
                    }
                )

    if any(r["kind"] == "hard_stop" for r in reasons):
        lane = "decline"
    elif reasons:
        lane = "amber"
    else:
        lane = "green"

    limit = eligible_limit(features, params, rule_set)
    limit_ref = (rule_set.get("limit") or {}).get("policy_ref", "CP-5.1")
    offer = None
    if lane != "decline" and limit:
        amount = min(features["requested_amount"], limit["eligible"])
        if amount < features["requested_amount"]:
            reasons.append(
                {
                    "code": "OFFER_CAPPED",
                    "text": "Offer is capped at the eligible limit",
                    "policy_ref": limit_ref,
                    "kind": "info",
                }
            )
        offer = make_offer(amount, score, features, rule_set, today, plan)
    if lane == "green" and offer is None:
        # Nothing was held against the file, yet no limit could be worked out. Money
        # cannot be offered on that, so a person looks at it.
        lane = "amber"
        reasons.append(
            {
                "code": "NO_LIMIT",
                "text": "No limit could be worked out from the data gathered",
                "policy_ref": limit_ref,
                "kind": "referral",
                "customer_text": None,
            }
        )

    return {
        "rule_set": {
            "id": rule_set["_id"],
            "version": rule_set["version"],
            "title": rule_set.get("title"),
            "product": rule_set.get("product"),
        },
        "lane": lane,
        "score": score,
        "bands": {"green_from": params["green_score"], "decline_below": params["decline_score"]},
        "scorecard": scorecard,
        "reasons": reasons,
        "rule_trace": trace,
        "limit": limit,
        "offer": offer,
        "features": features,
    }
