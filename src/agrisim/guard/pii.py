"""Masking personal data before text goes to a language model, and unmasking after.

A `Vault` replaces each personal value with a placeholder such as ``⟦NAME-A⟧``
and remembers which is which. The model only ever sees the placeholders; what it
sends back is unmasked with the same vault, so the applicant still sees their own
name, PAN and district.

Two sources of values:

- what the application already holds (name, father's name, business, district,
  village, address, age, gender, PAN, mobile, email, account number, ...), masked
  wherever they appear, in any letter case;
- patterns, for values the application does not hold yet: PAN, Aadhaar, mobile,
  email, IFSC, GSTIN, Udyam number, account numbers, dates of birth, ages,
  genders, a name the applicant introduces ("my name is ...", "I am ..."), and
  every district the bank serves.

Placeholders carry letters, never digits, so the number checks that guard model
output (`unsupported_numbers`) are not confused by them.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from string import ascii_uppercase
from typing import Any

OPEN, CLOSE = "⟦", "⟧"
TOKEN = re.compile(rf"{OPEN}([A-Z_]+)-([A-Z]+){CLOSE}")

# Fields of an application that are personal, and the kind each is masked as.
FIELD_KIND = {
    "name": "NAME",
    "father_name": "NAME",
    "spouse_name": "NAME",
    "nominee": "NAME",
    "business_name": "BUSINESS",
    "address": "ADDRESS",
    "village": "ADDRESS",
    "district": "ADDRESS",
    "pincode": "PINCODE",
    "age": "AGE",
    "gender": "GENDER",
    "dob": "DOB",
    "date_of_birth": "DOB",
    "pan": "PAN",
    "aadhaar": "AADHAAR",
    "mobile": "PHONE",
    "email": "EMAIL",
    "account_no": "ACCOUNT",
    "ifsc": "IFSC",
    "gstin": "GSTIN",
    "udyam_no": "UDYAM",
}

_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("EMAIL", re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")),
    ("GSTIN", re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b", re.I)),
    ("PAN", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b", re.I)),
    ("UDYAM", re.compile(r"\bUDYAM-[A-Z]{2}-\d{2}-\d{7}\b", re.I)),
    ("IFSC", re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b", re.I)),
    ("AADHAAR", re.compile(r"\b[2-9]\d{3}[\s-]?\d{4}[\s-]?\d{4}\b")),
    ("PHONE", re.compile(r"(?:\+91[\s-]?)?\b[6-9]\d{4}[\s-]?\d{5}\b")),
    (
        "ACCOUNT",
        re.compile(r"\b(?:a/?c|account)(?:\s*(?:no\.?|number))?\s*[:#]?\s*(\d{9,18})\b", re.I),
    ),  # fmt: skip
    ("DOB", re.compile(r"\b(?:0?[1-9]|[12]\d|3[01])[/.-](?:0?[1-9]|1[0-2])[/.-](?:19|20)\d{2}\b")),
    (
        "AGE",
        re.compile(
            r"\b(?:age[d]?\s*[:=]?\s*)?(\d{1,3})\s*(?:years?|yrs?)(?:\s*old)?\b"
            r"|\bage[d]?\s*[:=]?\s*(\d{1,3})\b|(\d{1,3})\s*(?:साल|वर्ष)",
            re.I,
        ),
    ),  # fmt: skip
    ("GENDER", re.compile(r"\b(?:male|female|man|woman|transgender)\b|पुरुष|महिला|स्त्री", re.I)),
    (
        "NAME",
        re.compile(
            r"(?i:my name is|i am|i'm|this is|name\s*[:=]|mera naam|मेरा नाम)\s+"
            r"([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})"
        ),
    ),  # fmt: skip
]

# Words "I am" is often followed by that are not names.
_NOT_NAMES = set(
    "A An The From In Looking Interested Not Very Applying Farmer Farming Here Fine Ok Okay "
    "Good Ready Sure Yes No Need Running Planning Trying Going Selling Buying".split()
)


def _suffix(n: int) -> str:
    """0 -> A, 25 -> Z, 26 -> AA: letters only, so no digit reaches the model."""
    out = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        out = ascii_uppercase[r] + out
    return out


class Vault:
    """One masking session: the placeholders handed out and the values behind them."""

    def __init__(self, known: Mapping[str, Any] | None = None,
                 places: Iterable[str] = ()) -> None:  # fmt: skip
        self._by_value: dict[str, str] = {}  # lower-cased value -> placeholder
        self._by_token: dict[str, str] = {}  # placeholder -> value as first seen
        self._counts: dict[str, int] = {}
        self._known: list[tuple[str, str]] = []
        for key, value in (known or {}).items():
            kind = FIELD_KIND.get(key)
            if kind and value not in (None, "") and len(str(value).strip()) >= 2:
                self._remember(kind, str(value).strip())
        self._places = sorted({p for p in places if len(p) >= 3}, key=len, reverse=True)

    # -- bookkeeping ---------------------------------------------------------------
    def _token(self, kind: str, value: str) -> str:
        key = value.lower()
        if key in self._by_value:
            return self._by_value[key]
        n = self._counts.get(kind, 0)
        self._counts[kind] = n + 1
        token = f"{OPEN}{kind}-{_suffix(n)}{CLOSE}"
        self._by_value[key] = token
        self._by_token[token] = value
        return token

    def _remember(self, kind: str, value: str) -> None:
        self._token(kind, value)
        self._known.append((kind, value))
        if kind == "NAME":  # "Ravi Gupta" also hides "Ravi" and "Gupta" said alone
            for part in value.split():
                if len(part) >= 3:
                    self._known.append((kind, part))

    @property
    def mapping(self) -> dict[str, str]:
        """Placeholder -> value. Kept on this side; never sent anywhere."""
        return dict(self._by_token)

    # -- masking -------------------------------------------------------------------
    def mask(self, text: str | None) -> str:
        if not text:
            return text or ""
        out = str(text)
        # Longest known values first, so "Ravi Gupta" goes before "Ravi".
        for kind, value in sorted(self._known, key=lambda kv: len(kv[1]), reverse=True):
            out = re.sub(rf"(?<!\w){re.escape(value)}(?!\w)",
                         lambda m, k=kind: self._token(k, m.group()), out, flags=re.I)  # fmt: skip
        for kind, pattern in _PATTERNS:
            out = pattern.sub(lambda m, k=kind: self._sub(k, m), out)
        for place in self._places:
            out = re.sub(rf"(?<!\w){re.escape(place)}(?!\w)",
                         lambda m: self._token("ADDRESS", m.group()), out, flags=re.I)  # fmt: skip
        return out

    def _sub(self, kind: str, m: re.Match[str]) -> str:
        whole = m.group()
        if OPEN in whole or CLOSE in whole:
            return whole
        groups = [g for g in m.groups() if g]
        if not groups:
            return self._token(kind, whole)
        value = groups[0]
        if kind == "NAME" and value.split()[0] in _NOT_NAMES:
            return whole
        start = m.start(m.groups().index(value) + 1) - m.start()
        return whole[:start] + self._token(kind, value) + whole[start + len(value) :]

    def mask_all(self, value: Any) -> Any:
        """Mask strings anywhere in a structure of dicts and lists."""
        if isinstance(value, str):
            return self.mask(value)
        if isinstance(value, dict):
            return {k: self.mask_all(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return type(value)(self.mask_all(v) for v in value)
        return value

    # -- unmasking -----------------------------------------------------------------
    def unmask(self, text: Any) -> Any:
        if isinstance(text, str):
            return TOKEN.sub(lambda m: self._by_token.get(m.group(), m.group()), text)
        if isinstance(text, dict):
            return {k: self.unmask(v) for k, v in text.items()}
        if isinstance(text, (list, tuple)):
            return type(text)(self.unmask(v) for v in text)
        return text


def leaked(text: str, vault: Vault) -> list[str]:
    """Kinds of personal value still visible in `text` after masking (for tests and audit)."""
    found = []
    for token, value in vault.mapping.items():
        if re.search(rf"(?<!\w){re.escape(value)}(?!\w)", text, re.I):
            found.append(TOKEN.match(token).group(1))  # type: ignore[union-attr]
    return found


def places() -> list[str]:
    """Every district the bank serves, masked as an address wherever it appears."""
    from agrisim.intake.flow import DISTRICTS  # here, not at the top: flow imports the model

    return [d for d, _ in DISTRICTS]


def vault_for(known: Mapping[str, Any] | None = None) -> Vault:
    """A vault for one model call, seeded with what the application already holds."""
    flat: dict[str, Any] = {}
    for key, value in (known or {}).items():
        if isinstance(value, dict):  # application["applicant"], answers, ...
            flat.update({k: v for k, v in value.items() if not isinstance(v, (dict, list))})
        elif not isinstance(value, list):
            flat[key] = value
    return Vault(flat, places())


def summary(vault: Vault) -> dict[str, int]:
    """How many values of each kind were masked: for the audit, never the values."""
    counts: dict[str, int] = {}
    for token in vault.mapping:
        kind = TOKEN.match(token).group(1)  # type: ignore[union-attr]
        counts[kind] = counts.get(kind, 0) + 1
    return counts
