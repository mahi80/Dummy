"""Model risk: are the decisions fair, and how are the rules doing?

Two views a credit risk or compliance team keeps on any decision model:

- Fairness. Approval rates by gender, age band and district. The rules never see
  gender or age (they are asked for KYC only), but rules can still treat groups
  differently through what they do use, so outcomes are compared. A group whose
  rate is under four-fifths of the best group's is flagged (the "four-fifths"
  rule of thumb), once a group has enough decisions to judge.
- Performance. For each rule set version: how many files went straight through,
  to a person or were declined; which reasons fire most; how often underwriters
  overturn a referral; and how the loans the rules approved are doing since
  (early warnings raised).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date

FOUR_FIFTHS = 0.8
MIN_GROUP = 5


def _age_band(age: int | None) -> str:
    if age is None:
        return "Not recorded"
    for top, band in ((25, "18 to 25"), (35, "26 to 35"), (45, "36 to 45"), (60, "46 to 60")):
        if age <= top:
            return band
    return "Over 60"


def _age(applicant: dict) -> int | None:
    if applicant.get("age") is not None:
        return int(applicant["age"])
    if applicant.get("dob"):
        born, today = date.fromisoformat(str(applicant["dob"])[:10]), date.today()
        return today.year - born.year - ((today.month, today.day) < (born.month, born.day))
    return None


def _outcome(case: dict, trail: list[dict]) -> str:
    reviews = [r for r in trail if r["kind"] == "review.submitted"]
    if reviews:
        return "approved" if (reviews[-1]["detail"] or {}).get("action") != "reject" else "declined"
    return {"green": "approved", "decline": "declined"}.get(case["lane"], "with a person")


def _groups(rows: list[dict], key: str) -> list[dict]:
    counts: dict[str, Counter] = defaultdict(Counter)
    for row in rows:
        counts[row[key]][row["outcome"]] += 1
    out = []
    for group, c in counts.items():
        decided = c["approved"] + c["declined"]
        out.append({"group": group, "decisions": decided, "approved": c["approved"],
                    "rate": round(c["approved"] / decided, 3) if decided else None})  # fmt: skip
    judged = [g for g in out if g["rate"] is not None and g["decisions"] >= MIN_GROUP
              and g["group"] != "Not recorded"]  # fmt: skip
    best = max((g["rate"] for g in judged), default=None)
    for g in out:
        if g["rate"] is None or g["decisions"] < MIN_GROUP or g["group"] == "Not recorded":
            g["state"] = "too few to judge" if g["group"] != "Not recorded" else "not recorded"
        elif best and g["rate"] / best < FOUR_FIFTHS:
            g["state"] = "flag"
            g["ratio"] = round(g["rate"] / best, 2)
        else:
            g["state"] = "ok"
            g["ratio"] = round(g["rate"] / best, 2) if best else None
    return sorted(out, key=lambda g: (-g["decisions"], g["group"]))


def review(cases: list[dict], trails: dict[str, list[dict]]) -> dict:
    rows = []
    sets: dict[str, dict] = defaultdict(lambda: {"green": 0, "amber": 0, "decline": 0,
                                                 "reasons": Counter(), "reviewed": 0,
                                                 "overturned": 0, "amount_changed": 0,
                                                 "paid": 0, "warned": 0})  # fmt: skip
    for case in cases:
        trail = trails.get(case["case_id"], [])
        made = next((r for r in trail if r["kind"] == "decision.made"), None)
        decision = ((made or {}).get("detail") or {}).get("decision") or {}
        applicant = (case.get("application") or {}).get("applicant") or {}
        outcome = _outcome(case, trail)
        rows.append({
            "outcome": outcome,
            "gender": (applicant.get("gender") or "Not recorded").capitalize(),
            "age": _age_band(_age(applicant)),
            "district": case.get("district") or applicant.get("district") or "Not recorded",
        })  # fmt: skip
        rule_set = (decision.get("rule_set") or {}).get("id") or "unknown"
        s = sets[rule_set]
        s[case["lane"]] = s.get(case["lane"], 0) + 1
        for reason in decision.get("reasons") or []:
            if reason.get("kind") != "info":
                s["reasons"][reason.get("text") or reason.get("code")] += 1
        reviews = [r for r in trail if r["kind"] == "review.submitted"]
        if case["lane"] == "amber" and reviews:
            s["reviewed"] += 1
            detail = reviews[-1]["detail"] or {}
            if detail.get("action") != "reject":
                s["overturned"] += 1  # a person approved what the rules would not
                offered = (decision.get("offer") or {}).get("amount")
                if offered and detail.get("amount") and float(detail["amount"]) != offered:
                    s["amount_changed"] += 1
        if case["status"] == "disbursed":
            s["paid"] += 1
            if any(r["kind"] == "monitoring.flagged" for r in trail):
                s["warned"] += 1
    performance = []
    for rule_set, s in sorted(sets.items()):
        total = s["green"] + s["amber"] + s["decline"]
        performance.append({
            "rule_set": rule_set, "decisions": total,
            "green": s["green"], "amber": s["amber"], "decline": s["decline"],
            "straight_through": round(s["green"] / total, 3) if total else 0,
            "top_reasons": [{"reason": k, "count": v} for k, v in s["reasons"].most_common(5)],
            "reviewed": s["reviewed"], "overturned": s["overturned"],
            "amount_changed": s["amount_changed"],
            "paid": s["paid"], "warned": s["warned"],
        })  # fmt: skip
    return {
        "decisions": len(rows),
        "fairness": {
            "gender": _groups(rows, "gender"),
            "age": _groups(rows, "age"),
            "district": _groups(rows, "district"),
            "threshold": FOUR_FIFTHS,
            "min_group": MIN_GROUP,
        },
        "performance": performance,
        "note": (
            "Gender and age are asked for KYC and never reach the rules; outcomes are "
            "still compared, because rules can treat groups differently through what "
            "they do use (land, income, place)."
        ),
    }
