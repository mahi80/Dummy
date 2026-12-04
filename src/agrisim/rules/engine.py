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


def eligible_limit(features: dict, params: dict) -> dict | None:
    """Crop-loan limit: scale of finance x verified acres, plus two percentage add-ons."""
    per_acre, acres = features.get("scale_of_finance"), features.get("verified_acres") or 0
    if not per_acre or acres <= 0:
        return None
    crop = per_acre * acres
    household = crop * params["household_component"]
    maintenance = crop * params["maintenance_component"]
    step = params["limit_rounding"]
    return {
        "scale_of_finance": per_acre,
        "verified_acres": acres,
        "crop_component": round(crop),
        "household_component": round(household),
        "maintenance_component": round(maintenance),
        "eligible": int(math.floor((crop + household + maintenance) / step) * step),
        "collateral_free_cap": params["collateral_free_cap"],
    }


def due_date(season: str, params: dict, today: date) -> date:
    """Repayment falls after harvest: a fixed day for each season, else a year out."""
    month_day = params["due_dates"].get(season)
    if not month_day:
        months = today.month - 1 + params["annual_tenor_months"]
        return date(today.year + months // 12, months % 12 + 1, min(today.day, 28))
    month, day = map(int, month_day.split("-"))
    due = date(today.year, month, day)
    return due if due > today else date(today.year + 1, month, day)


def make_offer(amount: float, score: int, features: dict, rule_set: dict, today: date) -> dict:
    params = rule_set["params"]
    facts = {**features, "score": score}
    rate = next(
        row["annual_rate_pct"]
        for row in rule_set["pricing"]
        if "when" not in row or test(row["when"], facts, params)
    )
    due = due_date(features["season"], params, today)
    tenor = max(1, months_between(today, due))
    fee = round(amount * params["processing_fee_pct"] / 100)
    return {
        "amount": float(amount),
        "annual_rate_pct": rate,
        "processing_fee": fee,
        # Simple annualised cost: interest rate plus the one-time fee spread over the tenor.
        "apr_pct": round(rate + params["processing_fee_pct"] * 12 / tenor, 2),
        "due_date": due.isoformat(),
        "tenor_months": tenor,
        "repayment": "single payment after harvest",
        "cooling_off_days": params["cooling_off_days"],
    }


def decide(rule_set: dict, features: dict, today: date) -> dict[str, Any]:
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

    limit = eligible_limit(features, params)
    offer = None
    if lane != "decline" and limit:
        amount = min(features["requested_amount"], limit["eligible"])
        if amount < features["requested_amount"]:
            reasons.append(
                {
                    "code": "OFFER_CAPPED",
                    "text": "Offer is capped at the limit the verified land supports",
                    "policy_ref": "CP-5.1",
                    "kind": "info",
                }
            )
        offer = make_offer(amount, score, features, rule_set, today)
    if lane == "green" and offer is None:
        # Nothing was held against the file, yet no limit could be worked out. Money
        # cannot be offered on that, so a person looks at it.
        lane = "amber"
        reasons.append(
            {
                "code": "NO_LIMIT",
                "text": "No limit could be worked out from the land and crop data",
                "policy_ref": "CP-5.1",
                "kind": "referral",
                "customer_text": None,
            }
        )

    return {
        "rule_set": {
            "id": rule_set["_id"],
            "version": rule_set["version"],
            "title": rule_set.get("title"),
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
