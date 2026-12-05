"""The applicant's conversation before an application is submitted.

The assistant asks for one thing at a time. First who the applicant is (name,
date of birth, gender, mobile, email): with those a lead is recorded. Then what
they do, what the money is for and how much; only then does it recommend a loan.
Then PAN, district, the product's own questions, documents and consent.

Anything the applicant mentions before it is asked (for example "I need 3 lakh
for my kirana shop" while giving their name) is kept in the draft at once, so the
form, the chat and the voice assistant all show it and it is not asked again.
Every answer is checked by plain validation here, whether the applicant tapped a button or typed.

With a language model configured, typed answers go to the model first, which may
pick several fields out of one sentence ("I'm Ramesh from Sehore, I need a lakh
for wheat"). Whatever it returns still passes the same validation, and the model
never chooses the product, the documents or the consent. Without a model, or if
it fails, the scripted path does everything.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from agrisim.documents.kinds import KINDS
from agrisim.intake.catalogue import SECTORS, offerings, recommend, sectors_on_offer
from agrisim.money import inr
from agrisim.world.generator import GEOGRAPHY, STATE_OF

DONE = "__done__"
AGREE = "__agree__"
MIN_AMOUNT, MAX_AMOUNT = 5_000, 50_000_000
PERSONAL = ("name", "dob", "gender", "mobile", "email")  # a lead once all are in

FIELD_LABELS = {"name": "Name", "pan": "PAN", "dob": "Born", "aadhaar": "Aadhaar",
                "district": "District", "owner": "Owner", "area": "Acres", "survey": "Survey no",
                "buyer": "Buyer", "model": "Model", "price": "Price", "dealer": "Dealer",
                "legal_name": "Legal name", "gstin": "GSTIN", "turnover": "Turnover",
                "enterprise": "Enterprise", "udyam": "Udyam no", "category": "Category",
                "member": "Member", "society": "Society", "animals": "Animals",
                "paid": "Paid"}  # fmt: skip


def unresolved(draft: dict) -> list[str]:
    """Differences between an uploaded document and the answers, not yet settled."""
    found = [f"your {d['document_label'].lower()} shows {d['document']} where you gave "
             f"{d['typed']} ({d['label'].lower()})"
             for found in (draft.get("differences") or {}).values() for d in found]  # fmt: skip
    return found + [p for faults in (draft.get("problems") or {}).values() for p in faults]


GENDERS = [("female", "Female"), ("male", "Male"), ("other", "Other")]
MIN_AGE, MAX_AGE = 18, 75
MONTHS = {m: i for i, m in enumerate(
    "jan feb mar apr may jun jul aug sep oct nov dec".split(), start=1)}  # fmt: skip
# Words that give away a line of work in a sentence said early.
SECTOR_WORDS = {
    "crop_farming": re.compile(r"\b(farm\w*|crops?|wheat|paddy|rice|onions?|soya\w*|seeds?|"
                               r"fertili[sz]er|tractors?|acres?|kheti|fasal)\b", re.I),
    "dairy_poultry": re.compile(r"\b(dairy|cows?|buffalo\w*|milk|poultry|chickens?|birds?|"
                                r"goats?|cattle)\b", re.I),
    "kirana": re.compile(r"\b(kirana|shop|store|grocery|dukaan|dukan)\b", re.I),
    "sme": re.compile(r"\b(factory|company|gst|manufactur\w*|msme|unit|workshop)\b", re.I),
    "micro_enterprise": re.compile(r"\b(tailor\w*|parlou?r|stall|repair\w*|mudra|thela)\b",
                                   re.I),
}  # fmt: skip
QUESTION = re.compile(r"\?\s*$|^(what|why|how|when|which|can|could|is|are|do|does|will)\b", re.I)


@dataclass
class Field:
    key: str
    ask: str
    kind: str  # choice | text | amount | number | name | mobile | email | pan | documents | consent
    options: list[tuple[str, str]] = field(default_factory=list)
    min: float | None = None
    max: float | None = None
    unit: str = ""
    hint: str = ""
    placeholder: str = ""

    def as_dict(self) -> dict:
        return {
            "key": self.key, "ask": self.ask, "kind": self.kind, "options": self.options,
            "min": self.min, "max": self.max, "unit": self.unit, "hint": self.hint,
            "placeholder": self.placeholder,
        }  # fmt: skip


DISTRICTS = [(d, f"{d}, {STATE_OF[d]}") for state in GEOGRAPHY for d in GEOGRAPHY[state]]

GREETING = (
    "Namaste! I am the bank's loan assistant. I will ask a few questions, suggest the loan "
    "that fits, collect your documents and send your application to the bank. It takes about "
    "five minutes. Everything here is a simulation: no real bank, no real money."
)


def parse_amount(text: str) -> float | None:
    """Rupees from '1 lakh', '1.5 lakhs', '50k', '2 crore', '₹1,00,000' or '100000'."""
    cleaned = text.lower().replace(",", "").replace("₹", " ").replace("rs.", " ").replace("rs", " ")
    match = re.search(r"(\d+(?:\.\d+)?)\s*(lakhs?|lacs?|l\b|crores?|cr\b|k\b|thousand)?", cleaned)
    if not match:
        return None
    number, unit = float(match.group(1)), (match.group(2) or "").strip()
    scale = (
        100_000 if unit.startswith(("lakh", "lac")) or unit == "l"
        else 10_000_000 if unit.startswith(("crore", "cr"))
        else 1_000 if unit in ("k", "thousand")
        else 1
    )  # fmt: skip
    return round(number * scale, 2)


def parse_dob(text: str, today: date | None = None) -> date | None:
    """A date of birth from 12/03/1985, 12-3-1985, 1985-03-12 or 12 March 1985."""
    t = text.strip().lower().replace(",", " ")
    m = re.search(r"\b(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})\b", t)
    if m:
        y, mo, d = int(m[1]), int(m[2]), int(m[3])
    elif m := re.search(r"\b(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})\b", t):
        d, mo, y = int(m[1]), int(m[2]), int(m[3])
    elif m := re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+([a-z]{3})[a-z]*\s+(\d{4})\b", t):
        d, mo, y = int(m[1]), MONTHS.get(m[2], 0), int(m[3])
    elif m := re.search(r"\b([a-z]{3})[a-z]*\s+(\d{1,2})(?:st|nd|rd|th)?\s+(\d{4})\b", t):
        mo, d, y = MONTHS.get(m[1], 0), int(m[2]), int(m[3])
    else:
        return None
    try:
        return date(y, mo, d)
    except ValueError:
        return None


def age_on(born: date, today: date) -> int:
    return today.year - born.year - ((today.month, today.day) < (born.month, born.day))


def _choice(field_: Field, text: str) -> str | None:
    said = text.strip().lower()
    for number, (value, label) in enumerate(field_.options, start=1):
        if said in (value.lower(), label.lower(), str(number)):
            return value
    # A label word inside a longer answer ("we grow onion mostly").
    hits = [v for v, label in field_.options if re.search(rf"\b{re.escape(v.lower())}\b", said)
            or re.search(rf"\b{re.escape(label.lower())}\b", said)]  # fmt: skip
    return hits[0] if len(hits) == 1 else None


def validate(field_: Field, text: str) -> tuple[Any, str | None]:
    """The value for a field from what was typed or tapped, or a problem to tell the user."""
    raw = str(text).strip()
    if field_.kind == "choice":
        value = _choice(field_, raw)
        if value is None:
            labels = ", ".join(label for _, label in field_.options)
            return None, f"Please choose one of: {labels}."
        return value, None
    if field_.kind == "amount":
        amount = parse_amount(raw)
        low, high = field_.min or MIN_AMOUNT, field_.max or MAX_AMOUNT
        if amount is None:
            return None, "Please give the amount in rupees, for example 1,50,000 or 1.5 lakh."
        if not low <= amount <= high:
            return None, f"Please give an amount between {inr(low)} and {inr(high)}."
        return amount, None
    if field_.kind == "number":
        match = re.search(r"\d+(?:\.\d+)?", raw.replace(",", ""))
        if not match:
            return None, f"Please give a number{f' of {field_.unit}' if field_.unit else ''}."
        number = float(match.group())
        if (
            field_.min is not None
            and number < field_.min
            or (field_.max is not None and number > field_.max)
        ):
            return None, f"Please give a number between {field_.min:g} and {field_.max:g}."
        return number, None
    if field_.kind == "name":
        name = re.sub(r"\s+", " ", raw)
        if not re.fullmatch(r"[A-Za-z][A-Za-z .'-]{1,59}", name) or len(name.split()) < 2:
            return None, "Please give your full name as on your PAN card: first name and surname."
        return name.title(), None
    if field_.kind == "mobile":
        digits = re.sub(r"\D", "", raw)
        digits = digits[2:] if len(digits) == 12 and digits.startswith("91") else digits
        if not re.fullmatch(r"[6-9]\d{9}", digits):
            return None, "Please give a 10-digit Indian mobile number."
        return f"+91-{digits[:5]}-{digits[5:]}", None
    if field_.kind == "email":
        email = raw.replace(" ", "").lower()
        if not re.fullmatch(r"[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}", email):
            return None, "Please give an email address, like name@gmail.com."
        return email, None
    if field_.kind == "dob":
        born = parse_dob(raw)
        if born is None:
            return None, "Please give your date of birth as day, month and year, like 12/03/1985."
        age = age_on(born, date.today())
        if not MIN_AGE <= age <= MAX_AGE:
            return (
                None,
                f"Applicants must be {MIN_AGE} to {MAX_AGE} years old; that date makes "
                f"you {age}. Please check the date of birth.",
            )
        return born.isoformat(), None
    if field_.kind == "pan":
        pan = raw.replace(" ", "").upper()
        if not re.fullmatch(r"[A-Z]{5}[0-9]{4}[A-Z]|SIMPAN[0-9]{4}", pan):
            return None, "A PAN has five letters, four digits and a letter, like ABCPK1234D."
        return pan, None
    text_value = re.sub(r"\s+", " ", raw)[:200]
    if len(text_value) < 2:
        return None, "Please tell me in a few words."
    return text_value, None


def _dob_text(iso: str | None) -> str:
    return date.fromisoformat(iso).strftime("%d %b %Y") if iso else ""


class Intake:
    def __init__(self, rule_sets: list[dict], model: Any | None = None) -> None:
        self.rule_sets = rule_sets
        self.by_product = {o["product"]: o for o in offerings(rule_sets)}
        self.model = model

    # --- the questions ---------------------------------------------------------------

    def offering(self, draft: dict) -> dict | None:
        return self.by_product.get(draft["answers"].get("product"))

    def recommendations(self, draft: dict) -> list[dict]:
        a = draft["answers"]
        return recommend(self.rule_sets, a.get("sector"), a.get("purpose"), a.get("amount"))

    def fields(self, draft: dict) -> list[Field]:
        answers = draft["answers"]
        sectors = sectors_on_offer(self.rule_sets)
        out = [
            Field("name", "First, your full name, as on your PAN card?", "name",
                  placeholder="Ramesh Patel"),
            Field("dob", "Your date of birth?", "dob", placeholder="12/03/1985",
                  hint="Day, month and year. Your age is worked out from it."),
            Field("gender", "Your gender?", "choice", GENDERS),
            Field("mobile", "Your mobile number?", "mobile", placeholder="98765 43210",
                  hint="Any 10-digit mobile number works in this demo."),
            Field("email", "Your email address? Your loan documents are sent there.", "email",
                  placeholder="you@gmail.com"),
            Field("sector", "Now about the loan: what do you do for a living?", "choice",
                  sectors),
            Field("purpose", "What do you need the money for?", "text",
                  placeholder="Seeds and fertiliser for wheat; a new tractor"),
            Field("amount", "How much do you need, in rupees?", "amount",
                  min=MIN_AMOUNT, max=MAX_AMOUNT, placeholder="1,50,000 or 1.5 lakh"),
        ]  # fmt: skip
        recs = self.recommendations(draft) if "amount" in answers else []
        options = [(r["product"], r["name"]) for r in recs]
        out.append(Field("product", "Which loan would you like?", "choice", options))
        out += [
            Field("pan", "Your PAN?", "pan", placeholder="ABCPK1234D",
                  hint="Demo PANs pin an outcome; any other PAN draws a realistic profile."),
            Field("district", "Which district do you live in?", "choice", DISTRICTS),
        ]  # fmt: skip
        offering = self.offering(draft)
        if offering:
            for spec in offering.get("fields", []):
                kind = spec["type"]
                options = [(o, o.capitalize()) for o in spec.get("options", [])]
                out.append(Field(spec["key"], spec["ask"], kind, options, spec.get("min"),
                                 spec.get("max"), spec.get("unit", "")))  # fmt: skip
            # Documents come once the loan and the figures it rests on are known, so each
            # one is checked against what was said (acres, price, turnover, animals...).
            docs = offering.get("upfront_documents", [])
            labels = ", ".join(KINDS[d].label.lower() for d in docs if d in KINDS)
            out.append(
                Field(
                    "documents",
                    f"Please upload: {labels}.",
                    "documents",
                    hint="No real papers? Each one has a dummy copy to download.",
                )
            )
            out.append(Field("consent", "One last thing: may the bank read your records for "
                             "this application?", "consent"))  # fmt: skip
        return out

    def next_field(self, draft: dict) -> Field | None:
        for item in self.fields(draft):
            if item.key not in draft["answers"]:
                return item
        return None

    def question(self, draft: dict) -> dict | None:
        """The current question, as the page shows it, with any recommendation text."""
        item = self.next_field(draft)
        if item is None:
            return None
        shown = item.as_dict()
        if item.key == "product":
            recs = self.recommendations(draft)
            shown["recommendations"] = recs
            if not recs:
                shown["ask"] = "I have no loan for that yet. Please choose another line of work."
        if item.key == "documents":
            offering = self.offering(draft) or {}
            read = draft.get("read") or {}
            differs = draft.get("differences") or {}
            faults = draft.get("problems") or {}
            shown["documents"] = [
                {"key": d, "label": KINDS[d].label, "hint": KINDS[d].hint,
                 "doc_id": (draft.get("uploads") or {}).get(d),
                 "read": [[FIELD_LABELS.get(k, k), str(v)] for k, v in (read.get(d) or {}).items()],
                 "differences": differs.get(d) or [], "problems": faults.get(d) or []}
                for d in offering.get("upfront_documents", []) if d in KINDS
            ]  # fmt: skip
            shown["blocked"] = bool(unresolved(draft))
        if item.key == "consent":
            shown["consents"] = (self.offering(draft) or {}).get("consents", [])
        return shown

    def question_text(self, draft: dict) -> str:
        shown = self.question(draft)
        if shown is None:
            return ""
        if shown["key"] == "product" and shown.get("recommendations"):
            best = shown["recommendations"][0]
            tagline = best["tagline"][:1].lower() + best["tagline"][1:]
            text = f"Based on what you told me, I suggest the {best['name']}: {tagline}."
            if best["why"]:
                text += f" Why: {best['why']}."
            if len(shown["recommendations"]) > 1:
                text += " You can also choose another loan below."
            return text + " " + shown["ask"]
        return shown["ask"]

    # --- answers -----------------------------------------------------------------------

    def apply(self, draft: dict, key: str, value: Any) -> list[str]:
        """Record one answer. Returns anything the assistant says about it."""
        answers = draft["answers"]
        said: list[str] = []
        if key == "sector":
            if answers.get("sector") != value:
                answers.pop("product", None)
        answers[key] = value
        if key in ("purpose", "amount", "sector") and "product" in answers:
            # What the money is for changed: the product choice is open again.
            answers.pop("product")
        if key == "product":
            offering = self.by_product[value]
            amount = answers.get("amount")
            said.append(f"Good: the {offering['name']}. {offering['tagline']}.")
            if amount is not None and not (
                offering["amount_min"] <= amount <= offering["amount_max"]
            ):
                answers.pop("amount")
                said.append(
                    f"This loan is for {inr(offering['amount_min'])} to "
                    f"{inr(offering['amount_max'])}, so I need a different amount."
                )
                answers.pop("product")
                answers["product_pending"] = value
        if key == "dob":
            answers["age"] = age_on(date.fromisoformat(value), date.today())
        if not draft.get("lead_at") and all(k in answers for k in PERSONAL):
            # Who the applicant is, and how to reach them: the lead is recorded now.
            draft["lead_at"] = date.today().isoformat()
            first = answers["name"].split(" ")[0]
            said.append(f"Thank you, {first}. Your details are saved. Now, about the loan.")
        if key == "amount" and answers.get("product_pending"):
            offering = self.by_product[answers.pop("product_pending")]
            if offering["amount_min"] <= value <= offering["amount_max"]:
                answers["product"] = offering["product"]
        if key == "asset_price":
            offering = self.offering(draft) or {}
            margin = next((rs["params"].get("margin_pct") for rs in self.rule_sets
                           if rs["product"] == offering.get("product")), None)  # fmt: skip
            if margin and answers.get("amount") and answers["amount"] > value * (1 - margin / 100):
                said.append(
                    f"Note: the bank lends up to {100 - margin:g}% of the price, about "
                    f"{inr(value * (1 - margin / 100))} here. Your application goes in as asked; "
                    "the offer will follow the policy."
                )
        return said

    async def handle(
        self, draft: dict, text: str, history: list[tuple[str, str]] | None = None
    ) -> dict:
        """Take one answer. Returns {"said": [...], "problem": str|None, "question": str|None}."""
        item = self.next_field(draft)
        out: dict[str, Any] = {"said": [], "problem": None, "question": None}
        if item is None or item.kind in ("documents", "consent"):
            if text.strip() == DONE and item and item.kind == "documents":
                uploads = draft.get("uploads") or {}
                blocking = unresolved(draft)
                if blocking:
                    # A document that is not the applicant's, or that disagrees with what
                    # they typed, is settled here: it never reaches the underwriter unseen.
                    out["problem"] = (
                        "Before you continue: "
                        + "; ".join(b.rstrip(".") for b in blocking)
                        + ". Upload the right "
                        "document, use the document's value if it is right, or remove it."
                    )
                    return out
                draft["answers"]["documents"] = sorted(uploads)
                wanted = (self.offering(draft) or {}).get("upfront_documents", [])
                missing = [KINDS[d].label for d in wanted if d in KINDS and d not in uploads]
                if missing:
                    out["said"].append(
                        "Noted. Not sent: "
                        + ", ".join(missing).lower()
                        + ". The loan officer may ask for them."
                    )
                return out
            out["problem"] = None
            if text.strip() and QUESTION.search(text):
                out["question"] = text
            return out

        value, problem = validate(item, text)
        if problem is None:
            out["said"] += self.apply(draft, item.key, value)
            return out

        # Not an answer to the question as asked. A model may still find answers in it.
        if self.model is not None and len(text) > 3:
            found = await self.model.extract(self.extractable(draft), text, history or [],
                                             known=draft.get("answers"))  # fmt: skip
            applied = []
            for key, raw in (found or {}).items():
                target = next((f for f in self.fields(draft) if f.key == key), None)
                if target is None or key in ("product", "documents", "consent"):
                    continue
                value, bad = validate(target, str(raw))
                if bad is None:
                    out["said"] += self.apply(draft, key, value)
                    applied.append(key)
            if applied:
                return out
        # Something said ahead of its question ("I need 3 lakh for my kirana shop" when
        # asked for a name) is kept, so it is not asked again; the question stands.
        noted = self.notice(draft, text)
        if noted:
            out["said"].append("Noted: " + "; ".join(noted) + ". I will come back to that.")
            return out
        if QUESTION.search(text):
            out["question"] = text
            return out
        out["problem"] = problem
        return out

    def prefill(self, draft: dict, values: dict[str, str]) -> list[str]:
        """Answers the bank already holds (a pre-approved offer), kept as if given.

        Each is checked as a typed answer would be; one that does not pass is left
        for the chat to ask. Returns the keys kept.
        """
        kept = []
        for key, text in values.items():
            item = next((f for f in self.fields(draft) if f.key == key), None)
            if item is None or key in ("documents", "consent"):
                continue
            if key == "product":
                if text in self.by_product and text in dict(item.options):
                    self.apply(draft, key, text)
                    kept.append(key)
                continue
            value, problem = validate(item, text)
            if problem is None:
                self.apply(draft, key, value)
                kept.append(key)
        return kept

    def remember(self, draft: dict, key: str, text: str) -> str | None:
        """Keep an answer given ahead of its question. Returns how it was understood."""
        item = next((f for f in self.fields(draft) if f.key == key), None)
        if item is None or key in draft["answers"] or key in ("product", "documents", "consent"):
            return None
        value, problem = validate(item, text)
        if problem is not None:
            return None
        self.apply(draft, key, value)
        if key == "amount":
            return inr(value)
        if item.options:
            return dict(item.options).get(value, str(value))
        return str(value)

    def notice(self, draft: dict, text: str) -> list[str]:
        """The line of work and amount in a sentence given early, kept in the draft."""
        a, out = draft["answers"], []
        if "amount" not in a and re.search(r"\d\s*(lakhs?|lacs?|crores?|k\b|thousand)|₹|rs\.?\s*\d|"
                                           r"rupees", text, re.I):  # fmt: skip
            got = self.remember(draft, "amount", text)
            if got:
                out.append(f"amount {got}")
        if "sector" not in a:
            on_offer = {
                v for v, _ in next(f for f in self.fields(draft) if f.key == "sector").options
            }
            hits = [v for v, words in SECTOR_WORDS.items() if v in on_offer and words.search(text)]
            if len(hits) == 1:
                got = self.remember(draft, "sector", hits[0])
                if got:
                    out.append(f"line of work {got.lower()}")
        return out

    def extractable(self, draft: dict) -> list[dict]:
        """Fields a model may fill from free text: everything not yet answered but the choices
        only the applicant may make."""
        keys = {f.key for f in self.fields(draft)} - {"product", "documents", "consent"}
        for offering in self.by_product.values():
            keys |= {spec["key"] for spec in offering.get("fields", [])}
        known = draft["answers"]
        result = []
        for item in self.fields(draft):
            if item.key in keys and item.key not in known:
                result.append({"key": item.key, "ask": item.ask, "kind": item.kind,
                               "options": [v for v, _ in item.options]})  # fmt: skip
        return result

    # --- the finished application -------------------------------------------------------

    def application(self, draft: dict) -> dict:
        a = draft["answers"]
        offering = self.by_product[a["product"]]
        app: dict[str, Any] = {
            "product": a["product"],
            "season": offering.get("season", "annual"),
            "requested_amount": a["amount"],
            "purpose": a["purpose"],
            "channel": "chat",
            "interactive": True,
            "accepts_offer": None,
            "consents": dict.fromkeys(offering.get("consents", []), True),
            "uploads": dict(draft.get("uploads") or {}),
            "applicant": {
                "name": a["name"],
                "dob": a.get("dob"),
                "age": a.get("age"),
                "gender": a.get("gender"),
                "mobile": a["mobile"],
                "email": a.get("email"),
                "pan": a["pan"],
                "district": a.get("district"),
                "state": STATE_OF.get(a.get("district") or ""),
                "sector": a["sector"],
            },
        }
        for spec in offering.get("fields", []):
            app[spec["key"]] = a.get(spec["key"])
        if draft.get("preapproval"):
            app["preapproval"] = draft["preapproval"]
        return app

    def editable(self, draft: dict) -> list[dict]:
        """Answers the applicant may correct before submitting: each with its field."""
        rows, a = [], draft["answers"]
        shown = dict(self.summary(draft))
        labels = {"name": "Name", "dob": "Date of birth", "gender": "Gender", "mobile": "Mobile",
                  "email": "Email", "sector": "Line of work", "purpose": "For",
                  "amount": "Amount", "pan": "PAN", "district": "District"}  # fmt: skip
        for item in self.fields(draft):
            if item.key not in a or item.key in ("product", "documents", "consent"):
                continue
            label = labels.get(item.key) or item.ask.split("?")[0].replace("What is ", "")
            value = a[item.key]
            raw = (date.fromisoformat(value).strftime("%d/%m/%Y") if item.key == "dob"
                   else f"{value:g}" if isinstance(value, float) else str(value))  # fmt: skip
            rows.append({"key": item.key, "label": label.capitalize() if label.islower() else label,
                         "shown": shown.get(labels.get(item.key, ""), raw), "value": raw,
                         "kind": item.kind, "options": item.options,
                         "placeholder": item.placeholder})  # fmt: skip
        return rows

    def edit(self, draft: dict, key: str, text: str) -> tuple[list[str], str | None]:
        """Correct one answer already given. Returns what the assistant says, or a problem."""
        item = next((f for f in self.fields(draft) if f.key == key), None)
        if item is None or key not in draft["answers"] or key in ("product", "documents",
                                                                   "consent"):  # fmt: skip
            return [], "That answer cannot be changed here."
        value, problem = validate(item, text)
        if problem:
            return [], problem
        before = self.product_of(draft)
        said = self.apply(draft, key, value)
        if before and not self.product_of(draft):
            said.append("Because that changed, please choose the loan again.")
        return said, None

    def product_of(self, draft: dict) -> str | None:
        return draft["answers"].get("product")

    def summary(self, draft: dict) -> list[tuple[str, str]]:
        """What the applicant has told us, for the review before consent."""
        a, offering = draft["answers"], self.offering(draft) or {}
        rows = [
            ("Name", a.get("name", "")),
            (
                "Date of birth",
                _dob_text(a.get("dob")) + (f" (age {a['age']})" if a.get("age") else ""),
            ),  # fmt: skip
            ("Gender", dict(GENDERS).get(a.get("gender", ""), "")),
            ("Mobile", a.get("mobile", "")),
            ("Email", a.get("email", "")),
            ("Line of work", SECTORS.get(a.get("sector", ""), {}).get("label", a.get("sector"))),
            ("Loan", offering.get("name", "")),
            ("For", a.get("purpose", "")),
            ("Amount", inr(a["amount"]) if a.get("amount") else ""),
            ("PAN", a.get("pan", "")),
            ("District", a.get("district", "")),
        ]
        for spec in offering.get("fields", []):
            value = a.get(spec["key"])
            if value is not None:
                shown = inr(value) if spec["type"] == "amount" else (
                    f"{value:g} {spec.get('unit', '')}".strip() if isinstance(value, float)
                    else str(value))  # fmt: skip
                rows.append((spec["ask"].split("?")[0].replace("What is ", "").capitalize(), shown))
        return [(k, v) for k, v in rows if v]
