"""PDF builders. Every PDF is plain text and tables, generated with fpdf2."""

from __future__ import annotations

from typing import Any

from fpdf import FPDF

from agrisim.documents.policy_texts import DISCLAIMER
from agrisim.money import group

_REPLACEMENTS = {"₹": "Rs ", "–": "-", "—": "-", "’": "'", "‘": "'", "“": '"', "”": '"', "×": "x"}


def _clean(text: Any) -> str:
    """The built-in PDF fonts cover Latin-1 only."""
    out = str(text)
    for old, new in _REPLACEMENTS.items():
        out = out.replace(old, new)
    return out.encode("latin-1", "replace").decode("latin-1")


def rupees(amount: float) -> str:
    """Rupees for a PDF: the built-in fonts have no rupee sign."""
    return "Rs " + group(amount)


class _Doc(FPDF):
    def __init__(self, title: str) -> None:
        super().__init__(format="A4")
        self.doc_title = _clean(title)
        self.set_title(self.doc_title)
        self.set_auto_page_break(auto=True, margin=18)
        self.set_margins(18, 18, 18)
        self.add_page()
        self.set_font("Helvetica", "B", 16)
        self.multi_cell(0, 8, self.doc_title, new_x="LMARGIN", new_y="NEXT")
        self.ln(2)

    def footer(self) -> None:
        self.set_y(-14)
        self.set_font("Helvetica", "", 8)
        self.set_text_color(90)
        self.cell(0, 5, _clean(f"{DISCLAIMER}   Page {self.page_no()}"), align="C")
        self.set_text_color(0)

    def para(self, text: str, size: int = 11, style: str = "") -> None:
        self.set_font("Helvetica", style, size)
        self.multi_cell(0, 5.6, _clean(text), new_x="LMARGIN", new_y="NEXT")
        self.ln(1.5)

    def rows(self, rows: list[tuple[str, Any]]) -> None:
        self.set_font("Helvetica", "", 11)
        with self.table(col_widths=(2, 3), first_row_as_headings=False) as table:
            for label, value in rows:
                row = table.row()
                row.cell(_clean(label))
                row.cell(_clean(value))
        self.ln(3)

    def done(self) -> bytes:
        return bytes(self.output())


def policy_pdf(doc: dict) -> bytes:
    pdf = _Doc(doc["title"])
    pdf.para(DISCLAIMER, size=10, style="I")
    for ref, heading, text in doc["clauses"]:
        # One paragraph per clause, opening with its number: the ingester splits on it.
        pdf.para(f"{ref} {heading}. {text}")
    return pdf.done()


def kfs_pdf(case_id: str, customer: dict, offer: dict) -> bytes:
    pdf = _Doc("Key Fact Statement")
    product = offer.get("product_name") or "Crop loan"
    pdf.para(f"Case {case_id}. {product} for {customer['name']} ({customer['customer_id']}).")
    pdf.rows(
        [
            ("Loan amount", rupees(offer["amount"])),
            ("Interest rate", f"{offer['annual_rate_pct']}% a year, fixed"),
            ("Processing fee, one time", rupees(offer["processing_fee"])),
            ("Annual percentage rate (APR)", f"{offer['apr_pct']}%"),
            (
                "Repayment",
                f"{(offer.get('terms_text') or offer['repayment']).capitalize()}; "
                f"last payment due {offer['due_date']}",
            ),
            ("Tenor", f"{offer['tenor_months']} months"),
            ("Paid into", f"Your savings account {customer['account_no']}"),
            ("Security", "None" if not offer.get("security_required") else "Required"),
            ("Cooling-off period", f"{offer['cooling_off_days']} days from disbursal"),
        ]
        + [
            (label, (offer.get(key) or {}).get("text"))
            for label, key in (
                ("Interest subvention", "subvention"),
                ("Scheme", "scheme"),
                ("Crop insurance", "insurance"),
            )
            if (offer.get(key) or {}).get("text")
        ]  # fmt: skip
    )
    pdf.para(
        "During the cooling-off period you may cancel the loan by repaying the principal and "
        "the interest for the days used. No penalty applies."
    )
    pdf.para(
        "Complaints: write to the grievance officer of the simulated bank. If you are not "
        "satisfied within 30 days you may approach the banking ombudsman."
    )
    return pdf.done()


def sanction_letter_pdf(
    case_id: str, customer: dict, loan: dict, offer: dict, approver: str
) -> bytes:
    pdf = _Doc("Sanction letter")
    address = customer["address"]
    pdf.para(f"{customer['name']}\n{address['village']}, {address['district']}, {address['state']}")
    pdf.para(
        f"We have sanctioned a {(offer.get('product_name') or 'crop loan').lower()} of "
        f"{rupees(offer['amount'])} against your application "
        f"(case {case_id}). The loan account is {loan['loan_id']}."
    )
    pdf.rows(
        [
            ("Loan account", loan["loan_id"]),
            ("Amount sanctioned", rupees(offer["amount"])),
            ("Interest rate", f"{offer['annual_rate_pct']}% a year"),
            ("Last payment due", offer["due_date"]),
            ("Booked on", loan["booked_on"]),
            ("Sanctioned by", approver),
        ]
    )
    pdf.para("The terms in your Key Fact Statement apply to this loan.")
    return pdf.done()


def memo_pdf(case_id: str, memo: str) -> bytes:
    pdf = _Doc(f"Credit memo for case {case_id}")
    for block in memo.split("\n\n"):
        block = block.strip()
        if not block:
            continue
        if block.startswith("## "):
            pdf.para(block[3:], size=12, style="B")
        else:
            pdf.para(block.replace("\n- ", "\n  - ").removeprefix("- ").replace("**", ""))
    return pdf.done()
