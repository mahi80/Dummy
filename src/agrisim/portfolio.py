"""The loan book and where new lending can come from.

Read from the cases themselves: what has been paid out (the book), by sector,
district and product; the limits the bank sets on concentration; how many
applications get from the first question to the money; the share that counts
towards priority-sector lending; and where the bank has customers but no loans.

The limits and the priority-sector shares are simulated. Real priority-sector
targets are measured against a bank's whole adjusted net bank credit, not one
book, so the shares here show the direction, not compliance.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from agrisim.stores.base import DECLINED, DISBURSED, INTAKE, NEEDS_REVIEW, OFFER_MADE

SECTOR_OF = {
    "crop-loan": "Crop farming",
    "tractor-loan": "Crop farming",
    "dairy-poultry": "Dairy and poultry",
    "kirana-working-capital": "Shops",
    "mudra": "Micro businesses",
    "sme-working-capital": "Registered SMEs",
}
PRODUCT_NAME = {
    "crop-loan": "Crop loan (KCC)",
    "tractor-loan": "Tractor loan",
    "dairy-poultry": "Dairy and poultry",
    "kirana-working-capital": "Kirana working capital",
    "mudra": "Mudra",
    "sme-working-capital": "SME working capital",
}
SECTOR_WORDS = {
    "crop_farming": "Crop farming",
    "dairy_poultry": "Dairy and poultry",
    "kirana": "Shops",
    "micro_enterprise": "Micro businesses",
    "sme": "Registered SMEs",
    "not given yet": "Not given yet",
}
AGRICULTURE = {"crop-loan", "tractor-loan", "dairy-poultry"}
MICRO_SMALL = {"kirana-working-capital", "mudra", "sme-working-capital"}
SMALL_MARGINAL_ACRES = 4.94  # two hectares: a small or marginal farmer

# The bank's appetite for concentration, as a share of the book (simulated).
LIMITS = {"sector": 0.70, "district": 0.30, "product": 0.60}
MIN_BOOK_FOR_LIMITS = 10  # too few loans and every share looks concentrated

# Simulated priority-sector targets, as a share of lending.
PSL_TARGETS = {"agriculture": 0.18, "small_marginal_farmers": 0.10, "total": 0.40}


def _share(part: float, whole: float) -> float:
    return round(part / whole, 4) if whole else 0.0


def _amount(case: dict) -> float:
    return float(case.get("amount") or case.get("requested_amount") or 0)


def _group(book: list[dict], key: Any) -> list[dict]:
    totals: dict[str, dict] = defaultdict(lambda: {"loans": 0, "amount": 0.0})
    for case in book:
        row = totals[key(case) or "Unknown"]
        row["loans"] += 1
        row["amount"] += _amount(case)
    whole = sum(r["amount"] for r in totals.values())
    rows = [{"name": k, **v, "share": _share(v["amount"], whole)} for k, v in totals.items()]
    return sorted(rows, key=lambda r: -r["amount"])


def _limits(groups: dict[str, list[dict]], judged: bool) -> list[dict]:
    out = []
    for dimension, rows in groups.items():
        limit = LIMITS[dimension]
        for row in rows:
            state = "within"
            if judged and row["share"] > limit:
                state = "breach"
            elif judged and row["share"] > limit * 0.85:
                state = "near"
            row["limit"], row["state"] = limit, state
            if state != "within":
                out.append({"dimension": dimension, "name": row["name"], "share": row["share"],
                            "limit": limit, "state": state})  # fmt: skip
    return out


def _stage(case: dict) -> str:
    """Where an unfinished chat application stopped."""
    draft = (case.get("application") or {}).get("draft") or {}
    answers = draft.get("answers") or {}
    if not draft.get("lead_at"):
        return "About the applicant"
    if "product" not in answers:
        return "Choosing the loan"
    if "documents" not in answers:
        return "Loan details and documents"
    return "Consent"


def summarise(cases: list[dict], *, campaign: dict | None = None,
              customers: list[dict] | None = None) -> dict:  # fmt: skip
    book = [c for c in cases if c["status"] == DISBURSED]
    total = sum(_amount(c) for c in book)
    by = {
        "sector": _group(book, lambda c: SECTOR_OF.get(c.get("product") or "crop-loan")),
        "district": _group(book, lambda c: c.get("district")),
        "product": _group(book, lambda c: PRODUCT_NAME.get(c.get("product") or "crop-loan")),
    }
    judged = len(book) >= MIN_BOOK_FOR_LIMITS
    alerts = _limits(by, judged)

    # Priority-sector share of the book.
    agri = sum(_amount(c) for c in book if (c.get("product") or "crop-loan") in AGRICULTURE)
    smf = sum(_amount(c) for c in book
              if (c.get("product") or "crop-loan") in AGRICULTURE and c.get("acres") is not None
              and float(c["acres"]) <= SMALL_MARGINAL_ACRES)  # fmt: skip
    mse = sum(_amount(c) for c in book if c.get("product") in MICRO_SMALL)
    psl = [
        {"name": "Agriculture", "amount": agri, "share": _share(agri, total),
         "target": PSL_TARGETS["agriculture"]},
        {"name": "Small and marginal farmers (up to 2 hectares)", "amount": smf,
         "share": _share(smf, total), "target": PSL_TARGETS["small_marginal_farmers"]},
        {"name": "Micro and small enterprises", "amount": mse, "share": _share(mse, total),
         "target": None},
        {"name": "All priority sectors", "amount": agri + mse,
         "share": _share(agri + mse, total), "target": PSL_TARGETS["total"]},
    ]  # fmt: skip

    # From the first question to the money, for applications made in the chat.
    chat = [c for c in cases if c["status"] == INTAKE
            or (c.get("application") or {}).get("channel") == "chat"]  # fmt: skip
    submitted = [c for c in chat if c["status"] != INTAKE]
    funnel = [
        {"step": "Started a chat", "count": len(chat)},
        {"step": "Gave their details (a lead)",
         "count": len(submitted) + sum(1 for c in chat if c["status"] == INTAKE
                                       and ((c.get("application") or {}).get("draft") or {})
                                       .get("lead_at"))},
        {"step": "Sent the application", "count": len(submitted)},
        {"step": "Got an offer", "count": sum(1 for c in submitted if c["status"] in
                                              (OFFER_MADE, DISBURSED, "offer_not_accepted"))},
        {"step": "Paid out", "count": sum(1 for c in submitted if c["status"] == DISBURSED)},
    ]  # fmt: skip
    per_sector: dict[str, dict] = defaultdict(lambda: {"started": 0, "sent": 0, "offer": 0,
                                                       "paid": 0})  # fmt: skip
    for c in chat:
        app_ = c.get("application") or {}
        sector = (((app_.get("draft") or {}).get("answers") or {}).get("sector")
                  or (app_.get("applicant") or {}).get("sector") or "not given yet")  # fmt: skip
        row = per_sector[SECTOR_WORDS.get(sector, sector)]
        row["started"] += 1
        if c["status"] != INTAKE:
            row["sent"] += 1
        if c["status"] in (OFFER_MADE, DISBURSED, "offer_not_accepted"):
            row["offer"] += 1
        if c["status"] == DISBURSED:
            row["paid"] += 1
    stopped: dict[str, int] = defaultdict(int)
    for c in chat:
        if c["status"] == INTAKE:
            stopped[_stage(c)] += 1
    decided = [c for c in cases if c.get("lane")]
    lanes = {lane: sum(1 for c in decided if c["lane"] == lane)
             for lane in ("green", "amber", "decline")}  # fmt: skip

    # Where the bank has customers but lends little.
    reach = []
    if customers:
        per_district: dict[str, int] = defaultdict(int)
        for customer in customers:
            per_district[customer.get("district") or "Unknown"] += 1
        lent = {row["name"]: row["loans"] for row in by["district"]}
        for district, count in sorted(per_district.items(), key=lambda kv: -kv[1]):
            reach.append({"district": district, "customers": count,
                          "loans": lent.get(district, 0),
                          "penetration": _share(lent.get(district, 0), count)})  # fmt: skip

    offers = (campaign or {}).get("offers") or []
    open_offers = [o for o in offers if not o.get("taken")]
    return {
        "book": {
            "loans": len(book),
            "amount": total,
            "average": round(total / len(book)) if book else 0,
        },  # fmt: skip
        "by": by,
        "limits": {
            "values": LIMITS,
            "judged": judged,
            "min_loans": MIN_BOOK_FOR_LIMITS,
            "alerts": alerts,
        },  # fmt: skip
        "psl": psl,
        "funnel": funnel,
        "funnel_by_sector": [
            {"sector": k, **v}
            for k, v in sorted(per_sector.items(), key=lambda kv: -kv[1]["started"])
        ],
        "stopped": [
            {"stage": k, "count": v} for k, v in sorted(stopped.items(), key=lambda kv: -kv[1])
        ],
        "lanes": lanes,
        "waiting": sum(1 for c in cases if c["status"] == NEEDS_REVIEW),
        "declined": sum(1 for c in cases if c["status"] == DECLINED),
        "opportunities": {
            "pre_approved_open": len(open_offers),
            "pre_approved_amount": sum(o["amount"] for o in open_offers),
            "abandoned": sum(stopped.values()),
            "reach": reach,
        },
    }
