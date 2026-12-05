"""Documents an applicant uploads, and how each one is checked.

Each kind names the fields printed on it ("Label: value" lines in the dummy
copies), and the checks that compare those fields with the application. A file
whose text cannot be read (a photo, a scan) is not failed: it is marked for a
person to check by eye.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from agrisim.money import inr
from agrisim.rules.features import name_similarity

NAME_MATCH_MIN = 0.8


@dataclass(frozen=True)
class Kind:
    key: str
    label: str
    hint: str
    fields: dict[str, tuple[str, ...]]  # our field -> labels that may print it
    checks: tuple[str, ...] = field(default=())


KINDS: dict[str, Kind] = {
    "pan_card": Kind(
        "pan_card",
        "PAN card",
        "A copy of your PAN card.",
        {
            "name": ("Name",),
            "pan": ("Permanent Account Number", "PAN"),
            "dob": ("Date of birth", "DOB"),
        },
        ("name", "pan", "dob"),
    ),
    "aadhaar_card": Kind(
        "aadhaar_card",
        "Aadhaar card (masked)",
        "A masked Aadhaar: only the last four digits showing.",
        {"name": ("Name",), "aadhaar": ("Aadhaar", "Aadhaar number"), "district": ("District",)},
        ("name", "masked"),
    ),
    "land_record": Kind(
        "land_record",
        "Land record extract",
        "The record of rights for the land you farm, such as a 7/12 extract or khatauni.",
        {
            "owner": ("Owner", "Name of holder", "Khatedar"),
            "district": ("District",),
            "area": ("Area (acres)", "Area"),
            "survey": ("Survey no", "Khasra no"),
        },
        ("owner", "area"),
    ),
    "tractor_quotation": Kind(
        "tractor_quotation",
        "Dealer quotation",
        "The dealer's written quotation, with the model, the price and your name.",
        {
            "buyer": ("Customer", "Quoted to", "Buyer"),
            "model": ("Model",),
            "price": ("Total price", "Price"),
            "dealer": ("Dealer",),
        },
        ("buyer", "price", "model"),
    ),
    "gst_return": Kind(
        "gst_return",
        "GST return summary",
        "The annual summary of your GST returns (GSTR-3B), showing the GSTIN and turnover.",
        {
            "legal_name": ("Legal name", "Legal name of business"),
            "gstin": ("GSTIN",),
            "turnover": ("Turnover (12 months)", "Taxable turnover", "Turnover"),
        },
        ("legal_name", "gstin", "turnover"),
    ),
    "udyam_certificate": Kind(
        "udyam_certificate",
        "Udyam registration certificate",
        "The Udyam certificate for your enterprise, with the registration number.",
        {
            "enterprise": ("Name of enterprise", "Enterprise"),
            "owner": ("Owner", "Proprietor"),
            "udyam": ("Udyam registration number", "Udyam no"),
            "category": ("Type of enterprise", "Category"),
        },
        ("owner", "enterprise"),
    ),
    "milk_society_passbook": Kind(
        "milk_society_passbook",
        "Milk society passbook",
        "The pages of your dairy co-operative passbook that show milk poured and payments.",
        {
            "member": ("Member", "Member name"),
            "society": ("Society",),
            "animals": ("Animals in milk", "Animals"),
            "paid": ("Paid in last 12 months", "Payments"),
        },
        ("member", "animals"),
    ),
}

TURNOVER_TOLERANCE = 0.25  # a GST turnover this far from the declared figure fails the check

_AMOUNT = re.compile(r"(?:rs\.?|inr|₹)?\s*([0-9][0-9,]*(?:\.[0-9]+)?)", re.I)


def declared_turnover(app: dict[str, Any]) -> float | None:
    """The yearly business income the applicant declared, however the product asked for it."""
    if app.get("annual_turnover"):
        return float(app["annual_turnover"])
    for key in ("monthly_income", "monthly_sales"):
        if app.get(key):
            return float(app[key]) * 12
    return None


def parse_amount(text: str | None) -> float | None:
    if not text:
        return None
    found = _AMOUNT.search(text)
    return float(found.group(1).replace(",", "")) if found else None


def read_fields(kind: Kind, text: str) -> dict[str, str]:
    """Pick "Label: value" lines out of a document's text."""
    found: dict[str, str] = {}
    lines = [line.strip() for line in text.splitlines() if ":" in line]
    for key, labels in kind.fields.items():
        for line in lines:
            label, _, value = line.partition(":")
            if any(label.strip().lower() == candidate.lower() for candidate in labels):
                found[key] = value.strip()
                break
    return found


def _squash(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.lower())


def grounded(extracted: dict[str, Any] | None, kind: Kind, text: str) -> dict[str, str]:
    """Keep only the model's values that are this kind's fields and appear in the text.

    A language model reading a document may misread or invent; a value that cannot
    be found in the document's own text is dropped, so a check never rests on it.
    """
    body = _squash(text)
    kept: dict[str, str] = {}
    for key, value in (extracted or {}).items():
        if key in kind.fields and isinstance(value, (str, int, float)) and str(value).strip():
            value = str(value).strip()
            if _squash(value) and _squash(value) in body:
                kept[key] = value
    return kept


# A value read from a picture cannot be found in any text, so it must at least look
# like what it claims to be.
_SHAPE = {
    "pan": re.compile(r"[A-Z]{5}\d{4}[A-Z]"),
    "gstin": re.compile(r"\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]"),
    "aadhaar": re.compile(r"[X\dx*]{4}\s?[X\dx*]{4}\s?\d{4}"),
}
_NUMERIC = {"turnover", "animals", "area", "price"}
_NAMES = {"name", "owner", "buyer", "member", "legal_name", "enterprise", "model"}

# Which of the applicant's answers each comparison is about, so a difference can be
# shown beside that answer and corrected.
ANSWER_OF = {"name": "name", "owner": "name", "buyer": "name", "member": "name",
             "pan": "pan", "dob": "dob", "legal_name": "business_name",
             "enterprise": "business_name",
             "turnover": "annual_turnover", "animals": "units", "area": "acres",
             "price": "asset_price", "model": "asset_model"}  # fmt: skip


def _as_date(value: Any) -> date | None:
    """A date from 30/01/1976, 30-01-1976 or 1976-01-30."""
    text = str(value or "").strip()
    for pattern, order in ((r"(\d{4})-(\d{1,2})-(\d{1,2})", "ymd"),
                           (r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", "dmy")):  # fmt: skip
        m = re.search(pattern, text)
        if m:
            a, b, c = (int(g) for g in m.groups())
            y, mo, d = (a, b, c) if order == "ymd" else (c, b, a)
            try:
                return date(y, mo, d)
            except ValueError:
                return None
    return None


def plausible(extracted: dict[str, Any] | None, kind: Kind) -> dict[str, str]:
    """The values a model read from an image that have the shape their field needs."""
    kept: dict[str, str] = {}
    for key, value in (extracted or {}).items():
        if key not in kind.fields or not isinstance(value, (str, int, float)):
            continue
        value = re.sub(r"\s+", " ", str(value)).strip()[:120]
        if not value:
            continue
        if key in _SHAPE and not _SHAPE[key].fullmatch(value.replace(" ", "").upper()
                                                     if key != "aadhaar" else value):  # fmt: skip
            continue
        if key in _NUMERIC and parse_amount(value) is None:
            continue
        if key in _NAMES and not re.search(r"[A-Za-z]{2}", value):
            continue
        kept[key] = value
    return kept


def check(
    kind_key: str,
    text: str | None,
    application: dict[str, Any],
    tolerance_pct: float = 5,
    extracted: dict[str, Any] | None = None,
    from_image: dict[str, Any] | None = None,
) -> dict:
    """Compare one uploaded document with the application.

    Fields are read from "Label: value" lines. `extracted`, from a language model,
    fills only fields those lines missed, and only with values found in the text.
    """
    kind = KINDS[kind_key]
    applicant = application.get("applicant") or {}
    result: dict[str, Any] = {"kind": kind_key, "label": kind.label, "checks": [], "fields": {}}
    if (not text or not text.strip()) and from_image is not None:
        # A photo or scan: only the model's reading, each value shaped like its field.
        fields = plausible(from_image, kind)
        result["read_by"] = "language model, from the image"
        result["model_fields"] = sorted(fields)
        dropped = sorted(set(from_image) - set(fields))
        if dropped:
            result["model_dropped"] = dropped
        result["note"] = ("Read from a picture by the language model, so a person should "
                          "glance at the document too.")  # fmt: skip
        text = ""
    elif not text or not text.strip():
        result["result"] = "unreadable"
        result["note"] = "No text could be read from the file. A person needs to check it by eye."
        return result
    else:
        fields = {}
    fields = fields or read_fields(kind, text)
    by_model = {k: v for k, v in grounded(extracted, kind, text).items() if k not in fields}
    if extracted is not None and from_image is None:
        result["read_by"] = "language model and labels" if by_model else "labels"
        result["model_fields"] = sorted(by_model)
        dropped = sorted(set(extracted or {}) - set(grounded(extracted, kind, text)))
        if dropped:
            result["model_dropped"] = dropped  # proposed by the model, not found in the text
    fields = fields | by_model
    result["fields"] = fields
    if not fields:
        result["result"] = "unreadable"
        result["note"] = (
            "The language model could not read this document's fields from the picture."
            if from_image is not None and not text
            else "The file has text, but none of the fields this document should show."
        )
        return result

    current = {"key": ""}

    def add(label: str, expected: Any, found: Any, ok: bool | None) -> None:
        key = current["key"]
        result["checks"].append(
            {"label": label, "expected": expected, "found": found,
             "result": "missing" if ok is None else "passed" if ok else "failed",
             "answer": ANSWER_OF.get(key), "as_read": fields.get(key)}
        )  # fmt: skip

    name = applicant.get("name") or ""
    for check_key in kind.checks:
        current["key"] = check_key
        if check_key in ("name", "owner", "buyer", "member"):
            seen = fields.get(check_key)
            score = name_similarity(name, seen) if seen and name else None
            add(
                f"{'Owner' if check_key == 'owner' else 'Name'} matches the applicant",
                name,
                seen,
                None if score is None else score >= NAME_MATCH_MIN,
            )
        elif check_key == "pan":
            seen = (fields.get("pan") or "").replace(" ", "").upper()
            add(
                "PAN matches the application",
                applicant.get("pan"),
                seen or None,
                None if not seen else seen == applicant.get("pan"),
            )
        elif check_key == "dob":
            seen = _as_date(fields.get("dob"))
            typed = _as_date(applicant.get("dob"))
            add(
                "Date of birth matches the application",
                typed.strftime("%d/%m/%Y") if typed else None,
                seen.strftime("%d/%m/%Y") if seen else fields.get("dob"),
                None if not seen or not typed else seen == typed,
            )
        elif check_key in ("legal_name", "enterprise"):
            seen = fields.get(check_key)
            declared = str(application.get("business_name") or "")
            score = name_similarity(declared, seen) if seen and declared else None
            add("Business name matches the application", declared or None, seen,
                None if score is None else score >= 0.6)  # fmt: skip
        elif check_key == "gstin":
            seen = (fields.get("gstin") or "").replace(" ", "").upper()
            pan = applicant.get("pan") or ""
            add("GSTIN is issued on the applicant's PAN", pan, seen or None,
                None if not seen else seen[2:12] == pan)  # fmt: skip
        elif check_key == "turnover":
            seen = parse_amount(fields.get("turnover"))
            declared = declared_turnover(application)
            if seen is not None:
                result["turnover"] = seen
            ok = (
                None
                if seen is None or not declared
                else abs(seen - declared) <= declared * TURNOVER_TOLERANCE
            )
            add(
                f"Turnover within {TURNOVER_TOLERANCE:.0%} of the figure you gave",
                inr(declared) if declared else None,
                None if seen is None else inr(seen),
                ok,
            )
        elif check_key == "animals":
            seen = parse_amount(fields.get("animals"))
            claimed = float(application.get("units") or 0)
            add("Animals in milk cover the number in the application",
                f"{claimed:g}" if claimed else None, None if seen is None else f"{seen:g}",
                None if seen is None or not claimed else seen + 0.01 >= claimed)  # fmt: skip
        elif check_key == "masked":
            seen = fields.get("aadhaar") or ""
            digits = re.sub(r"\D", "", seen)
            add(
                "Aadhaar is masked (last 4 digits only)",
                "XXXX XXXX 1234",
                seen or None,
                None if not seen else len(digits) <= 4,
            )
        elif check_key == "area":
            seen = parse_amount(fields.get("area"))
            claimed = float(application.get("acres") or 0)
            add(
                "Area covers the acres in the application",
                f"{claimed:g} acres",
                None if seen is None else f"{seen:g} acres",
                None if seen is None else seen + 0.01 >= claimed,
            )
        elif check_key == "price":
            seen = parse_amount(fields.get("price"))
            declared = float(application.get("asset_price") or 0)
            if seen is not None:
                result["price"] = seen
            ok = (
                None
                if seen is None or not declared
                else (abs(seen - declared) <= declared * tolerance_pct / 100)
            )
            add(
                f"Price within {tolerance_pct:g}% of the application",
                inr(declared) if declared else None,
                None if seen is None else inr(seen),
                ok,
            )
        elif check_key == "model":
            seen = fields.get("model")
            declared = str(application.get("asset_model") or "")
            score = name_similarity(declared, seen) if seen and declared else None
            add(
                "Model matches the application",
                declared,
                seen,
                None if score is None else score >= 0.6,
            )
    results = {c["result"] for c in result["checks"]}
    result["result"] = "failed" if "failed" in results else "passed"
    return result
