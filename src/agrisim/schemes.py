"""Schemes: variants of a product that the product team designs for a place or a need.

A scheme changes a few terms of an existing product for the borrowers it targets
(some districts, some crops): a lower rate, a lower processing fee, crop insurance
made a condition. Everything else (the scorecard, hard stops, limits, documents)
stays the product's own, so a scheme cannot weaken the credit policy.

Schemes come from two places: a person writes one, or the platform suggests one
from the data it already has (a district short of rain, a district with many
pre-approved customers and few loans). Either way a scheme starts as a draft and
goes live only when a second person approves it (maker and checker).
"""

from __future__ import annotations

import copy
import re
import uuid
from datetime import date, timedelta
from typing import Any

from agrisim.money import inr

MAX_RATE_DISCOUNT = 2.0  # percentage points
MIN_RATE = 4.0
STATUSES = ("draft", "active", "retired")


class SchemeError(ValueError):
    pass


def clean(form: dict, base_products: dict[str, dict], districts: list[str]) -> dict:
    """Check a scheme a person typed. Raises SchemeError with what to fix."""
    name = re.sub(r"\s+", " ", str(form.get("name") or "")).strip()
    if not 4 <= len(name) <= 80:
        raise SchemeError("Give the scheme a name of 4 to 80 characters.")
    product = str(form.get("base_product") or "")
    if product not in base_products:
        raise SchemeError("Choose the product this scheme changes.")
    params = base_products[product]["params"]
    try:
        discount = float(form.get("rate_discount_pct") or 0)
        fee = (float(form["processing_fee_pct"]) if str(form.get("processing_fee_pct") or "")
               else None)  # fmt: skip
        days = int(form.get("valid_days") or 90)
    except (TypeError, ValueError):
        raise SchemeError("Rate, fee and days must be numbers.") from None
    if not 0 <= discount <= MAX_RATE_DISCOUNT:
        raise SchemeError(f"The rate can come down by 0 to {MAX_RATE_DISCOUNT:g} points.")
    if fee is not None and not 0 <= fee <= params["processing_fee_pct"]:
        raise SchemeError(f"The fee can be 0 to the product's own "
                          f"{params['processing_fee_pct']:g}%.")  # fmt: skip
    if not 7 <= days <= 365:
        raise SchemeError("A scheme runs for 7 to 365 days.")
    chosen = [d for d in (form.get("districts") or []) if d in districts]
    crops = [c.strip().lower() for c in str(form.get("crops") or "").split(",") if c.strip()]
    return {
        "name": name,
        "base_product": product,
        "why": re.sub(r"\s+", " ", str(form.get("why") or "")).strip()[:500],
        "targets": {"districts": chosen, "crops": crops},
        "changes": {
            "rate_discount_pct": discount,
            "processing_fee_pct": fee,
            "insurance_required": bool(form.get("insurance_required")),
        },
        "valid_days": days,
    }


def new(spec: dict, *, by: str, source: str = "person") -> dict:
    return spec | {
        "scheme_id": f"SCH-{uuid.uuid4().hex[:6].upper()}",
        "status": "draft",
        "source": source,
        "created_by": by,
        "approved_by": None,
        "valid_until": None,
        "history": [{"at": date.today().isoformat(), "by": by, "did": "drafted"}],
    }


def approve(scheme: dict, by: str, today: date) -> dict:
    if scheme["status"] != "draft":
        raise SchemeError("Only a draft can be approved.")
    if by == scheme["created_by"]:
        raise SchemeError("The person who drafted a scheme cannot approve it: ask a colleague.")
    return scheme | {
        "status": "active",
        "approved_by": by,
        "valid_until": (today + timedelta(days=scheme["valid_days"])).isoformat(),
        "history": scheme["history"] + [{"at": today.isoformat(), "by": by, "did": "approved"}],
    }


def retire(scheme: dict, by: str, today: date) -> dict:
    return scheme | {
        "status": "retired",
        "history": scheme["history"] + [{"at": today.isoformat(), "by": by, "did": "retired"}],
    }


def summary(scheme: dict) -> str:
    c, parts = scheme["changes"], []
    if c.get("rate_discount_pct"):
        parts.append(f"rate {c['rate_discount_pct']:g} points lower")
    if c.get("processing_fee_pct") is not None:
        parts.append("no processing fee" if c["processing_fee_pct"] == 0
                     else f"processing fee {c['processing_fee_pct']:g}%")  # fmt: skip
    if c.get("insurance_required"):
        parts.append("crop insurance a condition")
    return ", ".join(parts) or "no change to the terms"


def matches(scheme: dict, application: dict, today: date) -> bool:
    if scheme["status"] != "active" or scheme["base_product"] != application.get("product"):
        return False
    if scheme.get("valid_until") and scheme["valid_until"] < today.isoformat():
        return False
    district = (application.get("applicant") or {}).get("district")
    t = scheme.get("targets") or {}
    if t.get("districts") and district not in t["districts"]:
        return False
    return not (t.get("crops") and (application.get("crop") or "").lower() not in t["crops"])


def best_for(schemes: list[dict], application: dict, today: date) -> dict | None:
    """The scheme that helps the borrower most, of those that apply."""
    fitting = [s for s in schemes if matches(s, application, today)]
    if not fitting:
        return None

    def benefit(s: dict) -> tuple[float, float]:
        c = s["changes"]
        fee = c.get("processing_fee_pct")
        return (c.get("rate_discount_pct") or 0, -(99 if fee is None else fee))

    return max(fitting, key=benefit)


def on_application(scheme: dict) -> dict:
    """What a case carries about the scheme it was sent under."""
    return {"scheme_id": scheme["scheme_id"], "name": scheme["name"],
            "changes": scheme["changes"], "summary": summary(scheme)}  # fmt: skip


def apply(rule_set: dict, scheme: dict | None) -> dict:
    """The product's rules with the scheme's terms; the credit rules are untouched."""
    if not scheme:
        return rule_set
    out = copy.deepcopy(rule_set)
    c = scheme["changes"]
    if c.get("rate_discount_pct"):
        # Taken off the rate the borrower would otherwise pay, after any subvention.
        out["params"]["scheme_rate_discount_pct"] = c["rate_discount_pct"]
        out["params"]["scheme_min_rate_pct"] = MIN_RATE
    if c.get("processing_fee_pct") is not None:
        out["params"]["processing_fee_pct"] = c["processing_fee_pct"]
    out["scheme"] = scheme
    return out


# --- suggestions from the data ---------------------------------------------------------


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}{'' if n == 1 else 's'}"


def suggest(*, rainfall: list[dict], portfolio: dict, campaign: dict | None,
            existing: list[dict]) -> list[dict]:  # fmt: skip
    """Schemes worth considering, each with the facts behind it.

    Rules find the openings; a language model, when there is one, may word the case
    for each (from these aggregate figures only, never a person's data).
    """
    taken = {(s["base_product"], tuple(s["targets"]["districts"])) for s in existing
             if s["status"] != "retired"}  # fmt: skip
    out = []
    lent = {r["name"]: r for r in portfolio["by"]["district"]}
    offers = (campaign or {}).get("offers") or []
    for rain in rainfall:
        if rain["percent_of_normal"] >= 75:
            continue
        district = rain["district"]
        if ("crop-loan", (district,)) in taken:
            continue
        book = lent.get(district, {"loans": 0, "amount": 0})
        out.append({
            "kind": "drought",
            "name": f"Dry-season crop loan, {district}",
            "base_product": "crop-loan",
            "targets": {"districts": [district], "crops": []},
            "changes": {"rate_discount_pct": 0.5, "processing_fee_pct": 0.0,
                        "insurance_required": True},
            "valid_days": 120,
            "facts": [
                f"Rainfall in {district} is {rain['percent_of_normal']}% of normal this "
                f"{rain['season']} season, with a dry spell of "
                f"{rain['longest_dry_spell_days']} days",
                f"{book['loans']} loan{'' if book['loans'] == 1 else 's'} paid out there, "
                f"{inr(book['amount'])} in all",
            ],
            "why": (f"Farmers in {district} face a weak rabi crop. Cheaper credit with crop "
                    "insurance as a condition keeps them sowing and protects the bank if the "
                    "crop fails."),
        })  # fmt: skip
    by_district: dict[str, list[dict]] = {}
    for offer in offers:
        if not offer.get("taken"):
            by_district.setdefault(offer["district"], []).append(offer)
    for district, open_offers in sorted(by_district.items(), key=lambda kv: -len(kv[1])):
        if len(open_offers) < 3 or ("crop-loan", (district,)) in taken:
            continue
        if any(s["targets"]["districts"] == [district] for s in out):
            continue
        out.append({
            "kind": "reach",
            "name": f"Pre-approved KCC drive, {district}",
            "base_product": "crop-loan",
            "targets": {"districts": [district], "crops": []},
            "changes": {"rate_discount_pct": 0.0, "processing_fee_pct": 0.0,
                        "insurance_required": False},
            "valid_days": 60,
            "facts": [
                f"{len(open_offers)} customers in {district} have a pre-approved offer "
                f"they have not taken up, worth up to {inr(sum(o['amount'] for o in open_offers))}",
                _count(lent.get(district, {"loans": 0})["loans"], "loan")
                + " paid out there so far",
            ],
            "why": (f"Many customers in {district} qualify but have not applied. Waiving the "
                    "processing fee for a few weeks gives the branch a reason to call them."),
        })  # fmt: skip
        if len(out) >= 4:
            break
    return out


async def word(drafter: Any, suggestion: dict) -> str | None:
    """A model's case for a suggestion, from its aggregate facts only. None without one."""
    if not getattr(drafter, "has_model", False) or getattr(drafter, "_model", None) is None:
        return None
    prompt = (
        "You help a bank's product team. In two plain sentences, make the case for this "
        "loan scheme to the credit committee, using only these facts. Do not add numbers.\n"
        f"Scheme: {suggestion['name']} ({summary(suggestion)}).\n"
        "Facts:\n- " + "\n- ".join(suggestion["facts"])
    )
    try:
        reply = await drafter._model.ainvoke(prompt)
        text = reply.text if isinstance(reply.text, str) else reply.text()
    except Exception:
        return None
    return text.strip()[:600] or None


def base_products(rule_sets: list[dict]) -> dict[str, dict]:
    return {rs["product"]: rs for rs in rule_sets}


def describe(scheme: dict) -> dict:
    return scheme | {"summary": summary(scheme)}


def as_options(rule_sets: list[dict]) -> list[dict[str, Any]]:
    return [{"product": rs["product"],
             "name": (rs.get("offering") or {}).get("name", rs["product"]),
             "fee_pct": rs["params"]["processing_fee_pct"],
             "rates": [row["annual_rate_pct"] for row in rs["pricing"]]}
            for rs in rule_sets]  # fmt: skip
