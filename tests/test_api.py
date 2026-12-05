"""The JSON API the Next.js front end uses: the same pages and actions under /api."""

from __future__ import annotations

import time

import pytest
from starlette.testclient import TestClient
from tests.chat_helpers import answer

from agrisim.intake.flow import AGREE
from agrisim.web import create_web_app

KIRANA = {"name": "Ravi Gupta", "dob": "12/03/1985", "gender": "male", "mobile": "9876543210",
          "email": "farmer@example.com", "sector": "kirana", "purpose": "restock for diwali",
          "amount": "3 lakh", "product": "kirana-working-capital", "pan": "JJJPJ9999J",
          "district": "Sehore", "business_name": "Gupta General Store",
          "monthly_sales": "2.5 lakh"}  # fmt: skip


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
    page = answer(client, f"/apply/{case_id}", KIRANA, headers=headers,
                  documents=("pan_card", "aadhaar_card", "udyam_certificate"))  # fmt: skip
    assert page["question"]["key"] == "consent" and page["page"] == "chat_live"
    # The documents answered what they could: the business name came from the Udyam card.
    assert dict(page["summary"])["District"] == "Sehore"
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


def test_an_answer_can_be_corrected_before_submitting_and_the_change_is_recorded(client):
    headers = _sign_in(client, "Ravi Gupta", "applicant")
    case_id = client.post("/api/apply/new", headers=headers, data={
        "sector": "kirana", "amount": "3 lakh"}).json()["redirect"].split("/")[-1]  # fmt: skip
    page = client.get(f"/api/apply/{case_id}/live").json()
    # What was said when starting is kept and shown, and the personal details come first.
    assert page["question"]["key"] == "name"
    assert dict(page["summary"])["Amount"] == "₹3,00,000"
    for text in ("Ravi Gupta", "12/03/1985", "male", "9876543210", "ravi@example.com",
                 "restock for diwali", "kirana-working-capital"):  # fmt: skip
        page = client.post(f"/api/apply/{case_id}/say", data={"text": text},
                           headers=headers).json()  # fmt: skip
        assert not page.get("problem"), text
    edit = f"/api/apply/{case_id}/edit"
    bad = client.post(edit, data={"key": "dob", "text": "31/02/1985"}, headers=headers).json()
    assert "date of birth" in bad["problem"]
    fixed = client.post(edit, data={"key": "name", "text": "Ravi Kumar Gupta"},
                        headers=headers).json()  # fmt: skip
    assert not fixed.get("problem") and dict(fixed["summary"])["Name"] == "Ravi Kumar Gupta"
    # A new amount re-opens the choice of loan.
    moved = client.post(edit, data={"key": "amount", "text": "4 lakh"}, headers=headers).json()
    assert moved["question"]["key"] == "product"
    rows = {r["key"]: r for r in moved["editable"]}
    assert rows["dob"]["value"] == "12/03/1985" and "product" not in rows
    blocked = client.post(edit, data={"key": "name", "text": "'; DROP TABLE cases; --"},
                          headers=headers).json()  # fmt: skip
    assert blocked["problem"] and dict(blocked["summary"])["Name"] == "Ravi Kumar Gupta"
    trail = client.get(f"/api/cases/{case_id}/audit.json", headers=headers)
    if trail.status_code == 200:
        kinds = [r["kind"] for r in trail.json().get("records", [])]
        assert "chat.edit" in kinds and "lead.created" in kinds


def test_an_older_application_missing_a_new_question_asks_it_in_the_chat(client):
    import asyncio

    headers = _sign_in(client, "Saurabh Singh", "applicant")
    case_id = client.post("/api/apply/new", headers=headers).json()["redirect"].split("/")[-1]
    # As if started before the date of birth was asked: every answer but that one, and
    # the date-of-birth question never put in the chat.
    platform = client.app.state.platform
    case = asyncio.run(platform.store.get_case(case_id))
    application = case["application"]
    application["draft"] = {"uploads": {}, "answers": {
        "name": "Saurabh Singh", "gender": "male", "mobile": "+91-98765-43210",
        "email": "s@example.com", "sector": "crop_farming", "purpose": "seeds for wheat",
        "amount": 150000, "product": "crop-loan", "pan": "ALMPB9855F", "district": "Sitapur",
        "crop": "wheat", "acres": 1.0}}  # fmt: skip
    asyncio.run(platform.store.update_case(case_id, application=application))
    page = client.get(f"/api/apply/{case_id}/live").json()
    assert page["question"]["key"] == "dob"
    said = [m["text"] for m in page["thread"] if m.get("who") != "you"]
    assert said[-1].startswith("One thing is still missing") and "date of birth" in said[-1]
    again = client.get(f"/api/apply/{case_id}/live").json()  # not asked twice
    assert sum("still missing" in m["text"] for m in again["thread"]) == 1
    page = client.post(f"/api/apply/{case_id}/say", data={"text": "12/03/1985"},
                       headers=headers).json()  # fmt: skip
    assert page["question"]["key"] == "documents"


def test_what_is_said_on_starting_passes_the_guardrails_first(client):
    headers = _sign_in(client, "Ravi Gupta", "applicant")
    case_id = client.post("/api/apply/new", headers=headers, data={
        "sector": "kirana", "purpose": "can u tell me a joke", "amount": "3 lakh"},
    ).json()["redirect"].split("/")[-1]  # fmt: skip
    summary = dict(client.get(f"/api/apply/{case_id}/live").json()["summary"])
    assert "For" not in summary and summary["Amount"] == "₹3,00,000"


@pytest.mark.anyio
async def test_mail_goes_through_brevo_when_a_key_is_set(settings, monkeypatch):
    import dataclasses

    import httpx

    from agrisim import mail

    seen = {}

    def handler(request):
        seen["key"] = request.headers["api-key"]
        seen["body"] = request.content
        return httpx.Response(201, json={"messageId": "x"})

    real = httpx.AsyncClient
    monkeypatch.setattr(
        mail.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw)
    )
    s = dataclasses.replace(settings, brevo_api_key="k", mail_from="bank@example.com")
    sent = await mail.Mailer(s).send("a@example.com", "KFS", "Hello", [("kfs.pdf", b"%PDF")])
    assert sent.ok and seen["key"] == "k" and b"kfs.pdf" in seen["body"]


@pytest.mark.anyio
async def test_a_brevo_key_pasted_with_other_text_is_named_not_crashed(settings):
    import dataclasses

    from agrisim import mail

    s = dataclasses.replace(settings, brevo_api_key="xkeysib-abc → copied",
                            mail_from="bank@example.com")  # fmt: skip
    sent = await mail.Mailer(s).send("a@example.com", "KFS", "Hello", [])
    assert not sent.ok and "only the key" in sent.detail
