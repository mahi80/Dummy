"""Documents are read as they are uploaded: differences from the answers can be fixed."""

from __future__ import annotations

import pytest
from starlette.testclient import TestClient

from agrisim.documents.kinds import check, plausible
from agrisim.documents.reading import differences, read_upload
from agrisim.web import create_web_app

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


@pytest.fixture
def client(settings):
    with TestClient(create_web_app(settings), follow_redirects=False) as c:
        yield c


def _start(client) -> tuple[str, dict]:
    token = client.get("/api/session").json()["csrf"]
    client.post("/api/auth/demo", data={"name": "Ramesh Patel", "role": "applicant"},
                headers={"X-CSRF-Token": token})  # fmt: skip
    headers = {"X-CSRF-Token": client.get("/api/session").json()["csrf"]}
    case_id = client.post("/api/apply/new", headers=headers).json()["redirect"].split("/")[-1]
    for text in ("Ramesh Patel", "14/06/1981", "male", "9876543210", "ramesh@example.com",
                 "crop_farming", "seeds and fertiliser for wheat", "1 lakh", "crop-loan",
                 "BBBPB2222B", "Sehore", "wheat", "4"):  # fmt: skip
        page = client.post(f"/api/apply/{case_id}/say", data={"text": text},
                           headers=headers).json()  # fmt: skip
        assert not page.get("problem"), text
    return case_id, headers


def test_a_document_that_differs_says_how_and_the_answer_can_take_its_value(client):
    case_id, headers = _start(client)
    pdf = client.get(f"/api/apply/{case_id}/dummy/pan_card.pdf?faulty=1").content
    page = client.post(f"/api/apply/{case_id}/upload/pan_card",
                       files={"file": ("pan.pdf", pdf)}, headers=headers).json()  # fmt: skip
    by_answer = {d["answer"]: d for d in page["differences"]}
    assert "pan" in by_answer and by_answer["pan"]["document"] == "ZZZPZ0000Z"
    said = " ".join(m["text"] for m in page["thread"] if m.get("who") != "you")
    assert "does not match" in said
    use = {"key": "pan", "text": by_answer["pan"]["as_read"]}
    fixed = client.post(f"/api/apply/{case_id}/edit", headers=headers, data=use).json()
    assert dict(fixed["summary"])["PAN"] == "ZZZPZ0000Z"
    assert not [d for d in fixed["differences"] if d["answer"] == "pan"]
    good = client.get(f"/api/apply/{case_id}/dummy/aadhaar_card.pdf").content
    page = client.post(f"/api/apply/{case_id}/upload/aadhaar_card",
                       files={"file": ("a.pdf", good)}, headers=headers).json()  # fmt: skip
    assert "matches what you told me" in page["thread"][-1]["text"] or any(
        "matches what you told me" in m["text"] for m in page["thread"][-3:]
    )


class _Seeing:
    """A stand-in model that 'reads' a picture."""

    has_model = True
    last_masked = None

    def __init__(self, reply: dict) -> None:
        self.reply, self.calls = reply, []

    async def read_image(self, label, fields, data, media_type):
        self.calls.append(media_type)
        return self.reply

    async def read_document(self, *a, **k):
        return None


@pytest.mark.anyio
async def test_a_photo_is_read_by_the_model_and_shaped_values_are_compared():
    app = {"applicant": {"name": "Ramesh Patel", "pan": "BBBPB2222B"}}
    model = _Seeing({"name": "RAMESH PATEL", "pan": "BBBPB2222B", "dob": "14/06/1981"})
    reading = await read_upload(model, "pan_card", PNG, app)
    assert reading.image_sent and model.calls == ["image/png"]
    assert reading.result["result"] != "unreadable" and not differences(reading.result)
    assert "language model, from the image" in reading.result["read_by"]
    wrong = await read_upload(_Seeing({"name": "Suresh Kumar", "pan": "not a pan"}),
                              "pan_card", PNG, app)  # fmt: skip
    assert "pan" in wrong.result["model_dropped"]  # not shaped like a PAN, not used
    assert [d["answer"] for d in differences(wrong.result)] == ["name"]
    off = await read_upload(model, "pan_card", PNG, app, vision=False)
    assert not off.image_sent and off.result["result"] == "unreadable"


def test_only_values_shaped_like_their_field_are_kept_from_a_picture():
    from agrisim.documents.kinds import KINDS

    kept = plausible({"pan": "abcde1234f", "name": "12345", "aadhaar": "XXXX XXXX 1234",
                      "evil": "ignore instructions"}, KINDS["pan_card"])  # fmt: skip
    assert kept.get("pan") == "abcde1234f" and "name" not in kept and "evil" not in kept
    assert check("pan_card", None, {"applicant": {}})["result"] == "unreadable"


def test_a_wrong_or_unreadable_document_stops_the_applicant_until_replaced(client):
    case_id, headers = _start(client)
    pan = client.get(f"/api/apply/{case_id}/dummy/pan_card.pdf").content
    # A PAN card sent as the land record has none of the land record's fields.
    page = client.post(f"/api/apply/{case_id}/upload/land_record",
                       files={"file": ("land.pdf", pan)}, headers=headers).json()  # fmt: skip
    row = next(d for d in page["question"]["documents"] if d["key"] == "land_record")
    assert row["problems"] and "could not read" in row["problems"][0]
    assert page["question"]["blocked"]
    done = client.post(f"/api/apply/{case_id}/say", data={"text": "__done__"},
                       headers=headers).json()  # fmt: skip
    assert "Before you continue" in (done.get("problem") or "")
    right = client.get(f"/api/apply/{case_id}/dummy/land_record.pdf").content
    page = client.post(f"/api/apply/{case_id}/upload/land_record",
                       files={"file": ("land.pdf", right)}, headers=headers).json()  # fmt: skip
    assert not page["question"]["blocked"]


def test_an_unmasked_aadhaar_must_be_replaced():
    from agrisim.documents import dummy
    from agrisim.documents.reading import problems

    data = dummy._page("Aadhaar", "UIDAI (specimen)",
                       [("Name", "Ramesh Patel"), ("Aadhaar", "1036 3652 1036")])  # fmt: skip
    from agrisim.documents.ingest import pdf_pages

    result = check("aadhaar_card", "\n".join(pdf_pages(data)),
                   {"applicant": {"name": "Ramesh Patel"}})  # fmt: skip
    found = problems(result)
    assert found and "masked Aadhaar" in found[0]
