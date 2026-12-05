"""Sample applicants and their dummy documents, for anyone trying the app.

Each person carries every answer the chat asks for, and their documents are made
from the same answers, so the documents match what is typed. Each document also
comes in a copy with one mistake, so a failed check can be shown on purpose.
Everything here is synthetic: no real person, PAN or record.
"""

from __future__ import annotations

import csv
import io
import zipfile
from datetime import date
from typing import Any

from agrisim.documents import dummy
from agrisim.documents.kinds import KINDS

# A crop farmer may switch to a tractor loan in the chat; this quotation is ready for that.
TRACTOR = {"tractor_quotation": {"asset_model": "Swaraj 744 FE", "asset_price": 750_000}}

PEOPLE: list[dict[str, Any]] = [
    {"id": "ramesh-crop", "product": "crop-loan", "product_name": "Kisan Credit Card crop loan",
     "outcome": "Approved straight away",
     "name": "Ramesh Patel", "dob": "1981-06-14", "gender": "male", "mobile": "98765 43210",
     "email": "ramesh.patel@example.com", "pan": "BBBPB2222B", "district": "Sehore",
     "sector": "Crop farming", "purpose": "Seeds and fertiliser for wheat", "amount": 100_000,
     "extra": {"crop": "wheat", "acres": 4},
     "also": TRACTOR,
     "documents": ["pan_card", "aadhaar_card", "land_record"]},
    {"id": "lakshmi-tractor", "product": "tractor-loan",
     "product_name": "Tractor and farm equipment loan", "outcome": "Approved straight away",
     "name": "Lakshmi Patel", "dob": "1984-02-09", "gender": "female", "mobile": "98765 43211",
     "email": "lakshmi.patel@example.com", "pan": "BBBPB2222B", "district": "Sehore",
     "sector": "Crop farming", "purpose": "Buy a tractor", "amount": 600_000,
     "extra": {"asset_model": "Mahindra 575 DI", "asset_price": 780_000, "acres": 6},
     "documents": ["pan_card", "aadhaar_card", "land_record", "tractor_quotation"]},
    {"id": "sunita-dairy", "product": "dairy-poultry",
     "product_name": "Dairy and poultry working capital", "outcome": "Approved straight away",
     "name": "Sunita Yadav", "dob": "1979-08-05", "gender": "female", "mobile": "98765 43212",
     "email": "sunita.yadav@example.com", "pan": "AAAPA1111A", "district": "Sehore",
     "sector": "Dairy or poultry", "purpose": "Feed and fodder for my cows", "amount": 150_000,
     "extra": {"unit_kind": "cows", "units": 8},
     "documents": ["pan_card", "aadhaar_card", "milk_society_passbook"]},
    {"id": "ravi-kirana", "product": "kirana-working-capital",
     "product_name": "Kirana working capital", "outcome": "Approved straight away",
     "name": "Ravi Gupta", "dob": "1985-03-12", "gender": "male", "mobile": "98765 43213",
     "email": "ravi.gupta@example.com", "pan": "JJJPJ9999J", "district": "Sehore",
     "sector": "A small shop", "purpose": "Restock for Diwali", "amount": 300_000,
     "extra": {"business_name": "Gupta General Store", "monthly_sales": 250_000},
     "documents": ["pan_card", "aadhaar_card", "udyam_certificate"]},
    {"id": "farida-mudra", "product": "mudra", "product_name": "Mudra loan",
     "outcome": "Approved straight away",
     "name": "Farida Khan", "dob": "1990-11-21", "gender": "female", "mobile": "98765 43214",
     "email": "farida.khan@example.com", "pan": "JJJPJ9999J", "district": "Sehore",
     "sector": "A small or new business", "purpose": "Two new sewing machines",
     "amount": 200_000,
     "extra": {"business_name": "Farida Tailors", "business_activity": "Tailoring",
               "monthly_income": 60_000},
     "documents": ["pan_card", "aadhaar_card", "udyam_certificate"]},
    {"id": "anil-sme", "product": "sme-working-capital", "product_name": "SME working capital",
     "outcome": "Goes to an underwriter (weak business figures)",
     "name": "Anil Mehta", "dob": "1976-01-30", "gender": "male", "mobile": "98765 43215",
     "email": "anil.mehta@example.com", "pan": "KKKPK1234K", "district": "Sehore",
     "sector": "A registered business", "purpose": "Working capital for raw material stock",
     "amount": 1_500_000,
     "extra": {"business_name": "Mehta Packaging Works", "annual_turnover": 12_000_000},
     "documents": ["pan_card", "aadhaar_card", "gst_return", "udyam_certificate"]},
    {"id": "geeta-borderline", "product": "crop-loan",
     "product_name": "Kisan Credit Card crop loan",
     "outcome": "Goes to an underwriter (borderline credit score)",
     "name": "Geeta Kushwaha", "dob": "1988-07-17", "gender": "female", "mobile": "98765 43216",
     "email": "geeta.kushwaha@example.com", "pan": "CCCPC3333C", "district": "Sehore",
     "sector": "Crop farming", "purpose": "Seeds and fertiliser for soybean", "amount": 80_000,
     "extra": {"crop": "soybean", "acres": 3},
     "also": TRACTOR,
     "documents": ["pan_card", "aadhaar_card", "land_record"]},
    {"id": "mohan-declined", "product": "crop-loan",
     "product_name": "Kisan Credit Card crop loan",
     "outcome": "Declined (a past loan was written off)",
     "name": "Mohan Verma", "dob": "1972-12-03", "gender": "male", "mobile": "98765 43217",
     "email": "mohan.verma@example.com", "pan": "GGGPG7777G", "district": "Sehore",
     "sector": "Crop farming", "purpose": "Seeds for gram", "amount": 120_000,
     "extra": {"crop": "gram", "acres": 5},
     "also": TRACTOR,
     "documents": ["pan_card", "aadhaar_card", "land_record"]},
]  # fmt: skip

BY_ID = {p["id"]: p for p in PEOPLE}


def _age(iso: str) -> int:
    born, today = date.fromisoformat(iso), date.today()
    return today.year - born.year - ((today.month, today.day) < (born.month, born.day))


def card(person: dict) -> dict:
    """One person as the demo page shows them: every answer, in the order the chat asks."""
    born = date.fromisoformat(person["dob"])
    answers = [
        ("Full name", person["name"]),
        ("Date of birth", born.strftime("%d/%m/%Y")),
        ("Gender", person["gender"].capitalize()),
        ("Mobile", person["mobile"]),
        ("Email", person["email"] + " (or your own, to receive the documents)"),
        ("Line of work", person["sector"]),
        ("Purpose", person["purpose"]),
        ("Amount", f"{person['amount']:,}"),
        ("PAN", person["pan"]),
        ("District", person["district"]),
    ]
    labels = {"crop": "Crop", "acres": "Acres", "asset_model": "Tractor model",
              "asset_price": "Price on the quotation", "unit_kind": "Animals",
              "units": "How many", "business_name": "Business name",
              "monthly_sales": "Monthly sales", "monthly_income": "Monthly income",
              "annual_turnover": "Annual turnover",
              "business_activity": "What the business does"}  # fmt: skip
    for key, value in person["extra"].items():
        shown = f"{value:,}" if isinstance(value, int) and value >= 1000 else str(value)
        answers.append((labels.get(key, key), shown))
    return {
        "id": person["id"],
        "name": person["name"],
        "age": _age(person["dob"]),
        "product": person["product"],
        "product_name": person["product_name"],
        "outcome": person["outcome"],
        "answers": answers,
        "documents": [
            {"kind": k, "label": KINDS[k].label if k in KINDS else k} for k in person["documents"]
        ]
        + [
            {
                "kind": k,
                "label": f"{KINDS[k].label} (only if you choose a tractor loan: "
                f"model {v['asset_model']}, price {v['asset_price']:,})",
            }
            for k, v in (person.get("also") or {}).items()
        ],  # fmt: skip
    }


def application(person: dict, kind: str | None = None) -> dict:
    """The application the person's answers make, for drawing their documents."""
    return {
        "product": person["product"],
        "requested_amount": person["amount"],
        "applicant": {k: person[k] for k in ("name", "dob", "gender", "pan", "district")},
        **person["extra"],
        **((person.get("also") or {}).get(kind) or {}),
    }


def kinds_of(person: dict) -> list[str]:
    """Every document the kit holds for a person, the optional ones last."""
    return [*person["documents"], *(person.get("also") or {})]


def document(person: dict, kind: str, *, faulty: bool = False) -> bytes:
    return dummy.make(kind, application(person, kind), faulty=faulty)


def _filename(person: dict, kind: str, faulty: bool) -> str:
    return f"{person['id']}/{kind.replace('_', '-')}{'-with-mistake' if faulty else ''}.pdf"


def _sheet(people: list[dict]) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    rows = [card(p) for p in people]
    keys = [k for k, _ in rows[0]["answers"][:10]]
    writer.writerow(["Person", "Loan", "What happens", *keys, "Other answers"])
    for row, person in zip(rows, people, strict=True):
        values = dict(row["answers"])
        other = "; ".join(f"{k}: {v}" for k, v in row["answers"][10:])
        writer.writerow([person["id"], row["product_name"], row["outcome"],
                         *[values[k] for k in keys], other])  # fmt: skip
    return out.getvalue()


README = """Agri & SME Lending: demo kit
============================

Synthetic people and specimen documents for trying the app. None of it is a real
person, PAN or record.

1. Open people.csv and pick a person.
2. Start an application and give the chat that person's answers, in the order it asks.
   Use your own email if you want the loan documents emailed to you.
3. When it asks for documents, upload the PDFs from that person's folder.
   A file ending -with-mistake has one detail changed, so its check fails on purpose.
4. The crop farmers also have a dealer quotation, for when you choose a tractor loan
   instead: answer the tractor questions with the model and price printed on it.
   Inside the chat, each document also has a "Dummy copy" made from your own answers.
"""


def zip_for(people: list[dict]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("README.txt", README)
        z.writestr("people.csv", _sheet(people))
        for person in people:
            for kind in kinds_of(person):
                for faulty in (False, True):
                    data = document(person, kind, faulty=faulty)
                    z.writestr(_filename(person, kind, faulty), data)
    return buffer.getvalue()
