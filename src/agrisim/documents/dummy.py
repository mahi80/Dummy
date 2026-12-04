"""Dummy documents for a demo: a PAN card, a masked Aadhaar, a land record, a quotation.

Each is a one-page PDF filled from what the applicant typed, clearly marked as a
specimen. `faulty=True` changes one detail so the document check fails, to show
what the underwriter sees when an upload does not match.
"""

from __future__ import annotations

import hashlib
from datetime import date
from typing import Any

from fpdf import FPDF

from agrisim.documents import kinds
from agrisim.documents.pdf import _clean, rupees

SPECIMEN = "SPECIMEN - DUMMY DOCUMENT FOR A LENDING SIMULATION - NOT A REAL RECORD"


def _digits(seed: str, n: int) -> str:
    return str(int(hashlib.sha256(seed.encode()).hexdigest(), 16))[:n]


def _page(title: str, issuer: str, rows: list[tuple[str, str]], note: str = "") -> bytes:
    pdf = FPDF(orientation="landscape", format=(148, 210))
    pdf.set_auto_page_break(auto=False)
    pdf.add_page()
    pdf.set_draw_color(40)
    pdf.set_line_width(0.6)
    pdf.rect(8, 8, 194, 132)
    pdf.set_font("Helvetica", "B", 9)
    pdf.set_text_color(170, 30, 30)
    pdf.set_xy(12, 12)
    pdf.cell(0, 5, SPECIMEN)
    pdf.set_text_color(0)
    pdf.set_xy(12, 20)
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(0, 6, _clean(issuer))
    pdf.set_xy(12, 27)
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 9, _clean(title))
    y = 42
    for label, value in rows:
        pdf.set_xy(14, y)
        pdf.set_font("Helvetica", "", 11)
        # One "Label: value" line per field: that is what the document check reads.
        pdf.cell(0, 7, _clean(f"{label}: {value}"))
        y += 8
    if note:
        pdf.set_xy(14, y + 3)
        pdf.set_font("Helvetica", "I", 9)
        pdf.multi_cell(180, 5, _clean(note))
    return bytes(pdf.output())


def _altered(name: str) -> str:
    parts = name.split()
    return " ".join(["Suresh", *parts[1:]]) if len(parts) > 1 else "Suresh Kumar"


def make(kind: str, application: dict[str, Any], *, faulty: bool = False) -> bytes:
    applicant = application.get("applicant") or {}
    name = applicant.get("name") or "Applicant"
    pan = applicant.get("pan") or "AAAPA1111A"
    district = applicant.get("district") or "Sehore"
    seed = pan + kind
    # The applicant's own date of birth and gender, when given, so the papers match the form.
    dob = applicant.get("dob")
    born = (f"{dob[8:10]}/{dob[5:7]}/{dob[:4]}" if dob else
            f"{int(_digits(pan + 'pan_card', 2)) % 28 + 1:02d}/0"
            f"{int(_digits(pan + 'pan_card', 1)) % 9 + 1}/1984")  # fmt: skip
    gender = {"female": "Female", "male": "Male", "other": "Other"}.get(
        applicant.get("gender") or ""
    )
    if kind == "pan_card":
        return _page(
            "Permanent Account Number Card",
            "Income Tax Department (specimen)",
            [("Name", _altered(name) if faulty else name),
             ("Father's name", f"Ramlal {name.split()[-1]}"),
             ("Date of birth", born),
             ("Permanent Account Number", "ZZZPZ0000Z" if faulty else pan)],
        )  # fmt: skip
    if kind == "aadhaar_card":
        last4 = _digits(seed, 4)
        number = (
            f"{_digits(seed, 4)} {_digits(seed + 'x', 4)} {last4}"
            if faulty
            else f"XXXX XXXX {last4}"
        )
        return _page(
            "Aadhaar (masked)",
            "Unique Identification Authority of India (specimen)",
            [("Name", name), ("Date of birth", born), *([("Gender", gender)] if gender else []),
             ("District", district), ("Aadhaar", number)],
            "Masked Aadhaar: only the last four digits are shown. "
            "Banks should not keep the full number.",
        )  # fmt: skip
    if kind == "land_record":
        acres = float(application.get("acres") or 3)
        shown = round(acres * 0.5, 2) if faulty else acres
        return _page(
            "Record of Rights (khatauni / 7-12 extract)",
            f"Revenue Department, {district} (specimen)",
            [("Owner", name), ("Village", applicant.get("village") or "Khedi"),
             ("District", district), ("Survey no", f"{int(_digits(seed, 3)) % 400 + 10}/2"),
             ("Area (acres)", f"{shown:g}"), ("Encumbrance", "None recorded"),
             ("Issued on", date.today().isoformat())],
        )  # fmt: skip
    if kind == "tractor_quotation":
        price = float(application.get("asset_price") or 750_000)
        shown = round(price * 1.12, -3) if faulty else price
        model = application.get("asset_model") or "Tractor 45 HP"
        return _page(
            "Quotation",
            "Kisan Tractors & Implements, authorised dealer (specimen)",
            [("Quotation no", f"KTI/{_digits(seed, 5)}"), ("Dealer", "Kisan Tractors & Implements"),
             ("Customer", name), ("Model", model), ("Ex-showroom", rupees(shown * 0.93)),
             ("Registration and insurance", rupees(shown * 0.07)),
             ("Total price", rupees(shown)), ("Valid until", "31/01/2027")],
        )  # fmt: skip
    if kind == "gst_return":
        turnover = kinds.declared_turnover(application) or 3_000_000
        shown = round(turnover * 0.55, -3) if faulty else turnover
        business = application.get("business_name") or f"{name.split()[-1]} Enterprises"
        state = _digits(seed, 2)
        return _page(
            "GST annual return summary (GSTR-3B, last 12 months)",
            "Goods and Services Tax Network (specimen)",
            [("Legal name", business), ("GSTIN", f"{state}{pan}1Z{_digits(seed, 1)}"),
             ("Return period", "Last 12 months"), ("Turnover (12 months)", rupees(shown)),
             ("Returns filed", "12 of 12"), ("Issued on", date.today().isoformat())],
        )  # fmt: skip
    if kind == "udyam_certificate":
        business = application.get("business_name") or f"{name.split()[-1]} Enterprises"
        return _page(
            "Udyam Registration Certificate",
            "Ministry of Micro, Small and Medium Enterprises (specimen)",
            [("Udyam registration number", f"UDYAM-MP-{_digits(seed, 2)}-{_digits(seed + 'u', 7)}"),
             ("Name of enterprise", "Shree Ganesh Traders" if faulty else business),
             ("Owner", name), ("Type of enterprise", "Micro"),
             ("Major activity", "Trading" if application.get("product") == "kirana-working-capital"
              else "Services"),
             ("Date of registration", "15/06/2021")],
        )  # fmt: skip
    if kind == "milk_society_passbook":
        units = float(application.get("units") or 4)
        shown = max(1, round(units / 2)) if faulty else units
        return _page(
            "Member passbook: milk poured and payments",
            f"{district} Dugdh Utpadak Sahakari Samiti (specimen)",
            [("Member", name), ("Society", f"{district} Dugdh Utpadak Sahakari Samiti"),
             ("Member no", _digits(seed, 5)), ("Animals in milk", f"{shown:g}"),
             ("Paid in last 12 months", rupees(units * 45_000)),
             ("Payment cycle", "Every 10 days to bank account")],
        )  # fmt: skip
    raise KeyError(kind)
