"""The demo kit: sample applicants whose documents match their answers, to download."""

from __future__ import annotations

import io
import zipfile

import pytest
from pypdf import PdfReader
from starlette.testclient import TestClient

from agrisim import demo_kit
from agrisim.web import create_web_app


@pytest.fixture
def client(settings):
    with TestClient(create_web_app(settings), follow_redirects=False) as c:
        yield c


def _text(pdf: bytes) -> str:
    return "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(pdf)).pages)


def test_anyone_can_see_the_people_and_download_their_documents(client):
    people = client.get("/api/demo-kit").json()["people"]
    assert len(people) == len(demo_kit.PEOPLE) and people[0]["answers"][0][0] == "Full name"
    ramesh = people[0]
    pdf = client.get(f"/api/demo-kit/{ramesh['id']}/pan_card.pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    text = _text(pdf.content)
    assert "Ramesh Patel" in text and "BBBPB2222B" in text and "14/06/1981" in text
    wrong = _text(client.get(f"/api/demo-kit/{ramesh['id']}/pan_card.pdf?mistake=1").content)
    assert "BBBPB2222B" not in wrong
    assert client.get("/api/demo-kit/nobody.zip").status_code == 404
    assert client.get(f"/api/demo-kit/{ramesh['id']}/gst_return.pdf").status_code == 404


def test_the_zip_holds_a_sheet_a_readme_and_every_document_twice(client):
    data = client.get("/api/demo-kit/all.zip")
    assert data.headers["content-type"] == "application/zip"
    names = zipfile.ZipFile(io.BytesIO(data.content)).namelist()
    assert {"README.txt", "people.csv"} <= set(names)
    for person in demo_kit.PEOPLE:
        for kind in person["documents"]:
            stem = f"{person['id']}/{kind.replace('_', '-')}"
            assert f"{stem}.pdf" in names and f"{stem}-with-mistake.pdf" in names


def test_crop_farmers_also_have_a_dealer_quotation_for_a_tractor_loan(client):
    from agrisim.documents.ingest import pdf_pages
    from agrisim.documents.kinds import check

    pdf = client.get("/api/demo-kit/ramesh-crop/tractor_quotation.pdf")
    assert pdf.status_code == 200
    result = check("tractor_quotation", "\n".join(pdf_pages(pdf.content)),
                   {"applicant": {"name": "Ramesh Patel"}, "asset_price": 750_000,
                    "asset_model": "Swaraj 744 FE"})  # fmt: skip
    assert result["result"] == "passed", result
