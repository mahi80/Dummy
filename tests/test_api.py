"""The JSON API the Next.js front end uses: the same pages and actions under /api."""

from __future__ import annotations

import time

import pytest
from starlette.testclient import TestClient

from agrisim.intake.flow import AGREE, DONE
from agrisim.web import create_web_app


@pytest.fixture
def client(settings):
    with TestClient(create_web_app(settings), follow_redirects=False) as c:
        yield c


def _sign_in(c: TestClient, name: str, role: str) -> dict:
    token = c.get("/api/session").json()["csrf"]
    answer = c.post("/api/auth/demo", data={"name": name, "role": role},
                    headers={"X-CSRF-Token": token})  # fmt: skip
    assert answer.json() == {"redirect": "/apply" if role == "applicant" else "/"}
    return {"X-CSRF-Token": c.get("/api/session").json()["csrf"]}


def test_signed_out_calls_get_401_and_actions_need_the_token(client):
    assert client.get("/api/apply").status_code == 401
    assert client.get("/api/session").json()["user"] is None
    assert (
        client.post("/api/auth/demo", data={"name": "X Y", "role": "applicant"}).status_code == 403
    )


def test_an_applicant_applies_through_the_api_and_gets_an_offer(client):
    headers = _sign_in(client, "Ravi Gupta", "applicant")
    assert client.get("/api/desk").json() == {"redirect": "/apply"}
    assert client.get("/api/queue").json() == {"error": "wrong_role", "redirect": "/apply"}
    case_id = client.post("/api/apply/new", headers=headers).json()["redirect"].split("/")[-1]
    answers = ("kirana", "restock for diwali", "3 lakh", "kirana-working-capital", "Ravi Gupta",
               "9876543210", "farmer@example.com", "JJJPJ9999J", "Sehore",
               "Gupta General Store", "2.5 lakh")  # fmt: skip
    for text in answers:
        page = client.post(f"/api/apply/{case_id}/say", data={"text": text}, headers=headers).json()
        assert not page.get("problem"), text
    assert page["question"]["key"] == "documents" and page["page"] == "chat_live"
    for kind in ("pan_card", "aadhaar_card", "udyam_certificate"):
        pdf = client.get(f"/api/apply/{case_id}/dummy/{kind}.pdf").content
        client.post(f"/api/apply/{case_id}/upload/{kind}", files={"file": (f"{kind}.pdf", pdf)},
                    headers=headers)  # fmt: skip
    client.post(f"/api/apply/{case_id}/say", data={"text": DONE}, headers=headers)
    page = client.post(f"/api/apply/{case_id}/submit", data={"agree": "1", "text": AGREE},
                       headers=headers).json()  # fmt: skip
    for _ in range(200):
        page = client.get(f"/api/apply/{case_id}/live").json()
        if page["step"] != "working":
            break
        time.sleep(0.05)
    assert page["step"] == "offer" and page["offer"]["revolving"]
    assert page["tailoring"]["cash_flow"]["pattern"] == "steady"
    assert page["case"]["status_text"] and page["thread"][0]["who"] == "bot"


def test_the_underwriter_pages_answer_in_json(client):
    headers = _sign_in(client, "Asha Rao", "underwriter")
    assert client.post("/api/cases/batch", headers=headers).json() == {"redirect": "/"}
    for _ in range(200):
        desk = client.get("/api/desk").json()
        if not desk["busy"]:
            break
        time.sleep(0.05)
    assert [c["key"] for c in desk["columns"]] == ["in_flight", "needs_you", "paid", "stopped"]
    queue = client.get("/api/queue").json()
    waiting = queue["rows"][0]
    case = client.get(f"/api/cases/{waiting['case_id']}").json()
    assert case["waiting"] and case["decision"]["lane"] == "amber" and case["memo_html"]
    answer = client.post(f"/api/cases/{waiting['case_id']}/review",
                         data={"action": "reject", "note": ""}, headers=headers).json()  # fmt: skip
    assert "reason" in answer["problem"]
    rules = client.get("/api/rules?product=mudra").json()["rule_set"]
    assert rules["referrals"][0]["when_text"] and rules["scorecard"][0]["bins"][0]["test"]
    assert "business-data" in client.get("/api/systems").json()["servers"]
    assert client.get("/api/policy?q=security").json()["hits"]


def test_the_offer_is_emailed_to_the_applicant_and_recorded(client, monkeypatch):
    from agrisim.mail import Mailer, Sent

    outbox: list[tuple[str, str, list]] = []

    async def fake_send(self, to, subject, body, attachments=()):
        outbox.append((to, subject, list(attachments)))
        return Sent(True, "accepted")

    monkeypatch.setattr(Mailer, "send", fake_send)
    test_an_applicant_applies_through_the_api_and_gets_an_offer(client)
    assert outbox, "the Key Fact Statement should have been emailed"
    to, subject, files = outbox[0]
    assert to == "farmer@example.com" and "Key Fact Statement" in subject
    assert files[0][0].endswith(".pdf") and files[0][1].startswith(b"%PDF")
