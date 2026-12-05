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

from agrisim.money import inr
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


def _capacity(inflow: float, share: float, rate_pct: float, every: int, tenor: int) -> float:
    """The loan that `share` of yearly inflows can repay over `tenor` months."""
    return inflow * share * every / 12 * annuity_factor(rate_pct, every, tenor // every)


def _per_unit_limit(features: dict, params: dict) -> dict | None:
    """Dairy or poultry: working capital for each animal or bird, checked against inflows."""
    kind = features.get("unit_kind")
    per_unit = (params.get("unit_finance") or {}).get(kind or "")
    units = features.get("units_verified") or features.get("units_claimed")
    if not per_unit or not units:
        return None
    feed = units * per_unit
    upkeep = feed * params["upkeep_component"]
    by_units = feed + upkeep
    where = "verified on the passbook" if features.get("units_verified") else "as declared"
    lines = [
        {"label": f"{inr(per_unit)} a year for each of {units:g} {kind} ({where})",
         "amount": round(feed)},
        {"label": "Shed, vet and insurance upkeep", "amount": round(upkeep)},
    ]  # fmt: skip
    inflow = features.get("annual_credits")
    cap = None
    if inflow is not None:
        cap = inflow * params["inflow_share"]
        lines.append(
            {"label": f"{params['inflow_share']:.0%} of yearly account inflows {inr(inflow)}",
             "amount": round(cap)}
        )  # fmt: skip
    eligible = _round_down(min(by_units, cap) if cap is not None else by_units,
                           params["limit_rounding"])  # fmt: skip
    lines.append({"label": "Eligible limit: the lower, rounded down", "amount": eligible})
    return {
        "method": "per_unit",
        "unit_kind": kind,
        "units": units,
        "per_unit": per_unit,
        "binding": "inflows" if cap is not None and cap < by_units else "units",
        "eligible": eligible,
        "collateral_free_cap": params["collateral_free_cap"],
        "lines": lines,
    }


def _turnover_limit(features: dict, params: dict) -> dict | None:
    """Working capital: a share of the yearly turnover the bank can verify (Nayak method)."""
    declared = features.get("declared_turnover")
    gst = features.get("gst_turnover_12m")
    bank = features.get("annual_credits")
    if gst is not None:
        verified, source = gst, "GST returns"
    elif params.get("bank_turnover_ok") and bank is not None:
        verified, source = bank, "account inflows"
    else:
        return None
    assessed = min(declared, verified) if declared else verified
    lines = [
        {"label": "Turnover you gave", "amount": round(declared)} if declared else None,
        {"label": f"Turnover verified from {source}", "amount": round(verified)},
        {"label": f"{params['turnover_share']:.0%} of the lower of the two",
         "amount": round(assessed * params["turnover_share"])},
    ]  # fmt: skip
    eligible = _round_down(assessed * params["turnover_share"], params["limit_rounding"])
    lines.append({"label": "Eligible limit, rounded down", "amount": eligible})
    return {
        "method": "turnover",
        "declared_turnover": declared,
        "verified_turnover": verified,
        "verified_from": source,
        "turnover_share": params["turnover_share"],
        "eligible": eligible,
        "collateral_free_cap": params["collateral_free_cap"],
        "lines": [line for line in lines if line],
    }


def mudra_tier(amount: float, params: dict) -> dict:
    tiers = params["tiers"]
    return next((t for t in tiers if amount <= t["max"]), tiers[-1])


def _income_capacity_limit(features: dict, params: dict) -> dict | None:
    """Mudra: what the business's surplus can repay, within the tier's ceiling."""
    inflow = features.get("annual_credits")
    declared = features.get("declared_turnover")
    income = min(x for x in (inflow, declared) if x is not None) if (inflow or declared) else None
    if not income:
        return None
    tier = mudra_tier(features["requested_amount"], params)
    capacity = _capacity(income, params["surplus_share"], params["capacity_rate_pct"], 1,
                         params["tenor_months"])  # fmt: skip
    eligible = _round_down(min(capacity, tier["max"]), params["limit_rounding"])
    source = "account inflows" if income == inflow else "the income you gave"
    return {
        "method": "income_capacity",
        "tier": tier["name"],
        "tier_max": tier["max"],
        "repayment_capacity": round(capacity),
        "binding": "tier" if tier["max"] < capacity else "capacity",
        "eligible": eligible,
        "collateral_free_cap": params["collateral_free_cap"],
        "lines": [
            {"label": f"Repayment capacity: {params['surplus_share']:.0%} of yearly income "
                      f"{inr(income)} (from {source}), over {params['tenor_months']} months",
             "amount": round(capacity)},
            {"label": f"Mudra {tier['name']} ceiling", "amount": tier["max"]},
            {"label": "Eligible limit: the lower, rounded down", "amount": eligible},
        ],
    }  # fmt: skip


LIMITS = {
    "scale_of_finance": _scale_of_finance_limit,
    "asset_finance": _asset_finance_limit,
    "per_unit": _per_unit_limit,
    "turnover": _turnover_limit,
    "income_capacity": _income_capacity_limit,
}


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
    if plan["plan"] == "revolving":
        # Cash credit: interest is served monthly on the drawn limit (assumed fully drawn)
        # and the limit is renewed, or repaid, at the end of the year.
        months = int(params.get("renewal_months", 12))
        monthly = amount * rate_pct / 100 / 12
        return [
            {
                "due": _add_months(today, n + 1).isoformat(),
                "principal": round(amount) if n == months - 1 else 0,
                "interest": round(monthly),
                "payment": round(monthly) + (round(amount) if n == months - 1 else 0),
                "balance": 0 if n == months - 1 else round(amount),
            }
            for n in range(months)
        ]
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
    "revolving": "cash credit: interest monthly, limit renewed every year",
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
    # Short-term crop credit up to the scheme's limit is lent at the rate the government
    # subsidises, with a further rebate for repaying on time.
    subvention = params.get("interest_subvention")
    if subvention and amount <= subvention["up_to"]:
        rate = min(rate, subvention["borrower_rate_pct"])
    else:
        subvention = None
    if params.get("scheme_rate_discount_pct"):
        rate = round(max(params.get("scheme_min_rate_pct", 4.0),
                         rate - params["scheme_rate_discount_pct"]), 2)  # fmt: skip
    rows = schedule(amount, rate, plan, features, params, today)
    due = date.fromisoformat(rows[-1]["due"])
    tenor = max(1, months_between(today, due))
    fee = round(amount * params["processing_fee_pct"] / 100)
    words = PLAN_TEXT.get(
        plan["plan"] if plan["plan"] in ("harvest_bullet", "revolving") else plan["every_months"],
        "instalments",
    )
    if plan["plan"] == "revolving":
        plain = (
            f"interest of about {inr(rows[0]['payment'])} a month on the full limit, less on "
            f"what you leave undrawn; the limit is renewed, or repaid, after {len(rows)} months"
        )
    elif len(rows) > 1:
        plain = f"{len(rows)} {words} of {inr(rows[0]['payment'])}"
    else:
        plain = "one payment after harvest"
    return {
        "amount": float(amount),
        "annual_rate_pct": rate,
        "terms_text": plain,
        "product_name": (rule_set.get("offering") or {}).get("name"),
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
        "revolving": plan["plan"] == "revolving",
        "total_interest": sum(row["interest"] for row in rows),
        "subvention": (
            {
                "scheme": subvention["scheme"],
                "rate_pct": rate,
                "prompt_repayment_pct": subvention["prompt_repayment_pct"],
                "effective_pct": round(rate - subvention["prompt_repayment_pct"], 2),
                "text": f"Government interest subvention: {rate:g}% a year, and "
                f"{subvention['prompt_repayment_pct']:g}% back if you repay on time, so "
                f"{rate - subvention['prompt_repayment_pct']:g}%",
            }
            if subvention
            else None
        ),  # fmt: skip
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
