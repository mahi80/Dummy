"""Reading uploaded documents with a language model: only what the text supports is kept."""

from __future__ import annotations

import pytest

from agrisim.documents.kinds import KINDS, check, grounded

pytestmark = pytest.mark.anyio

TEXT = """GST annual return summary
Taxpayer: Mehta Packaging Works
GSTIN 23KKKPK1234K1Z2
Aggregate turnover for the year Rs 1,20,00,000
"""
APP = {
    "applicant": {"name": "Anil Mehta", "pan": "KKKPK1234K"},
    "business_name": "Mehta Packaging Works",
    "annual_turnover": 12_000_000,
}


def test_the_label_reader_alone_finds_nothing_in_an_unlabelled_return():
    assert check("gst_return", TEXT, APP)["result"] == "unreadable"


def test_model_values_are_kept_only_when_the_document_contains_them():
    proposed = {"legal_name": "Mehta Packaging Works", "gstin": "23KKKPK1234K1Z2",
                "turnover": "Rs 1,20,00,000", "udyam": "UDYAM-MP-01-0000001"}  # fmt: skip
    proposed["turnover_invented"] = "₹2,00,00,000"
    kept = grounded(proposed, KINDS["gst_return"], TEXT)
    assert kept == {"legal_name": "Mehta Packaging Works", "gstin": "23KKKPK1234K1Z2",
                    "turnover": "Rs 1,20,00,000"}  # fmt: skip
    # A value the text does not hold is dropped even for a real field.
    assert grounded({"turnover": "Rs 9,99,000"}, KINDS["gst_return"], TEXT) == {}


def test_a_document_read_by_the_model_is_checked_like_any_other():
    proposed = {"legal_name": "Mehta Packaging Works", "gstin": "23KKKPK1234K1Z2",
                "turnover": "Rs 1,20,00,000"}  # fmt: skip
    result = check("gst_return", TEXT, APP, extracted=proposed)
    assert result["result"] == "passed" and result["read_by"] == "language model and labels"
    assert result["model_fields"] == ["gstin", "legal_name", "turnover"]
    wrong = check("gst_return", TEXT, APP | {"annual_turnover": 40_000_000}, extracted=proposed)
    assert wrong["result"] == "failed"


class _Reply:
    def __init__(self, text: str) -> None:
        self.text = text


class _Model:
    def __init__(self, text: str) -> None:
        self._text = text

    async def ainvoke(self, prompt: str) -> _Reply:
        assert "GST return summary" in prompt and "Document text" in prompt
        return _Reply(self._text)


async def test_the_drafter_asks_the_model_for_fields_and_reads_its_json():
    from agrisim.journey.memo import MemoDrafter

    spec = KINDS["gst_return"]
    reply = 'Here you are: {"legal_name": "Mehta Packaging Works", "gstin": "23KKKPK1234K1Z2"}'
    found = await MemoDrafter(_Model(reply)).read_document(spec.label, spec.fields, TEXT)
    assert found == {"legal_name": "Mehta Packaging Works", "gstin": "23KKKPK1234K1Z2"}
    assert (
        await MemoDrafter(_Model("no json here")).read_document(spec.label, spec.fields, TEXT) == {}
    )
    assert await MemoDrafter().read_document(spec.label, spec.fields, TEXT) is None
