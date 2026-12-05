"""Applying by chat: the applicant is asked for what is missing and answers the offer."""

from __future__ import annotations

import re
import time

import pytest
from starlette.testclient import TestClient
from tests.chat_helpers import answer

from agrisim.documents.pdf import policy_pdf
from agrisim.documents.policy_texts import POLICY_LIBRARY
from agrisim.web import create_web_app
from agrisim.web import view as web_view

A_PDF = policy_pdf(POLICY_LIBRARY[1])
A_PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def csrf_of(html: str) -> str:
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


@pytest.fixture
def app(settings):
    return create_web_app(settings)


def sign_in(client, name: str, role: str) -> None:
    """Sign in on one side of the app, in place of whoever was signed in."""
    if "agrisim_session" in client.cookies:
        client.post("/logout")
    client.cookies.clear()
    client.headers.pop("X-CSRF-Token", None)
    token = csrf_of(client.get(f"/login?role={role}").text)
    response = client.post("/auth/demo", data={"name": name, "role": role, "csrf_token": token})
    assert response.status_code == 303
    home = client.get("/apply" if role == "applicant" else "/").text
    client.csrf = re.search(r'X-CSRF-Token": "([^"]+)"', home).group(1)
    client.headers["X-CSRF-Token"] = client.csrf


def as_applicant(client, name: str = "Applicant One") -> None:
    sign_in(client, name, "applicant")


def as_underwriter(client) -> None:
    sign_in(client, "Asha Rao", "underwriter")


@pytest.fixture
def client(app):
    with TestClient(app, follow_redirects=False) as test_client:
        as_applicant(test_client)
        yield test_client


def say(client, url: str, text: str) -> str:
    response = client.post(url + "/say", data={"text": text})
    assert response.status_code == 200, response.text[-600:]
    return response.text


def start_chat(client) -> str:
    response = client.post("/apply/new")
    assert response.status_code == 303
    return response.headers["location"]


def answer_for(app, client, customer_id: str) -> tuple[str, str, str]:
    """The name, PAN and district of a scripted customer, as they would type them."""
    world = app.state.platform.world
    customer = world.customers[customer_id]
    return customer.name, customer.pan, customer.district


def apply(
    app, client, customer_id: str, crop: str, acres: str, amount: str, *, agree: bool = True
) -> str:
    """Apply by chat as one of the scripted customers, with no uploads."""
    name, pan, district = answer_for(app, client, customer_id)
    url = start_chat(client)
    answer(client, url, {
        "name": name, "dob": "12/03/1985", "gender": "male", "mobile": "9876543210",
        "email": "farmer@example.com", "sector": "crop_farming",
        "purpose": f"seeds and fertiliser for {crop}", "amount": amount, "product": "crop-loan",
        "pan": pan, "district": district, "crop": crop, "acres": acres,
    })  # fmt: skip
    sent = client.post(url + "/submit", data={"agree": "1"} if agree else {})
    assert sent.status_code == 200
    return url


def settle(client, url: str, timeout: float = 20.0) -> str:
    """Poll the conversation, as the page does, until it stops asking to be polled quickly."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        html = client.get(url + "/live").text
        if 'hx-trigger="every 1s"' not in html:
            return html
        time.sleep(0.05)
    raise AssertionError("the conversation never came to rest")


def status_of(app, client, url: str) -> str:
    case_id = url.rsplit("/", 1)[-1]
    return client.portal.call(app.state.platform.store.get_case, case_id)["status"]


def faults(app, client, plan: dict) -> None:
    client.portal.call(app.state.platform.sim.set_faults, plan)


def test_the_applicant_must_agree_before_any_record_is_read(app, client):
    url = apply(app, client, "CUST-0001", "wheat", "4", "100000", agree=False)
    html = client.get(url + "/live").text
    assert "Tick the box to go on" not in html  # the page asks; nothing was sent
    assert status_of(app, client, url) == "intake"
    refused = client.post(url + "/submit", data={})
    assert "Tick the box to go on" in refused.text and status_of(app, client, url) == "intake"
    case_id = url.rsplit("/", 1)[-1]
    trail = client.portal.call(app.state.platform.store.audit_trail, case_id)
    assert not [r for r in trail if r["kind"].startswith(("tool.", "consent."))]


def test_a_clean_application_gets_an_offer_and_the_applicant_accepts_it(app, client):
    url = apply(app, client, "CUST-0001", "wheat", "4", "100000")
    html = settle(client, url)
    assert status_of(app, client, url) == "offer_made"
    for expected in ("seeds and fertiliser for wheat", "Kisan Credit Card crop loan",
                     "Your application CASE-", "Please wait here", "Your records are in order",
                     "Here is your offer: ₹1,00,000 at 7.0% a year", "Read the Key Fact Statement",
                     "Accept the offer", "Nothing is booked until you accept"):  # fmt: skip
        assert expected in html, expected
    assert not app.state.platform.world.booked_loans, "an open offer books nothing"

    client.post(url + "/offer", data={"answer": "accept"})
    html = settle(client, url)
    assert "I accept the offer." in html
    assert "₹1,00,000 has been paid into your account ending 0001" in html
    assert "If you change your mind within 3 days" in html and "Sanction letter" in html
    assert status_of(app, client, url) == "disbursed"
    assert "Accept the offer" not in html


def test_an_offer_can_be_turned_down_and_nothing_is_booked(app, client):
    url = apply(app, client, "CUST-0001", "wheat", "4", "100000")
    settle(client, url)
    client.post(url + "/offer", data={"answer": "decline"})
    html = settle(client, url)
    assert "No, thank you." in html and "Nothing has been booked" in html
    assert status_of(app, client, url) == "offer_not_accepted"
    assert not app.state.platform.world.booked_loans
    again = client.post(url + "/offer", data={"answer": "accept"})
    assert "no open offer" in again.text


def test_a_missing_land_record_is_asked_for_and_the_upload_reaches_the_underwriter(app, client):
    url = apply(app, client, "CUST-0007", "gram", "3", "55000")  # her land record source is down
    html = settle(client, url)
    assert status_of(app, client, url) == "needs_documents"
    for expected in ("I could not reach the land and crop records. I am trying again.",
                     "I still cannot reach the land and crop records",
                     "It would help the loan officer if you could send this",
                     "Land record extract", 'type="file"', "Read my records again",
                     "I do not have it"):  # fmt: skip
        assert expected in html, expected

    sent = client.post(url + "/documents", files={"file_land_record": ("7-12.pdf", A_PDF)})
    assert sent.status_code == 200
    html = settle(client, url)
    assert status_of(app, client, url) == "needs_review"
    assert "Land record extract, attached." in html
    assert "We are processing your loan request" in html

    # the underwriter's side of the same case
    as_underwriter(client)
    case_url = url.replace("/apply/", "/cases/")
    page = client.get(case_url).text
    for expected in ("Land record extract (sent by the applicant)", "Not verified",
                     "Asked of the applicant", "Sent, not verified",
                     "Documents asked of the applicant", "Your decision"):  # fmt: skip
        assert expected in page, expected
    upload = re.search(r'href="(/documents/CASE-[0-9A-F]{8}-upload-land-record)"', page).group(1)
    served = client.get(upload)
    assert served.headers["content-type"] == "application/pdf" and served.content == A_PDF

    client.post(
        case_url + "/review",
        data={"action": "approve", "amount": "40000", "note": "7/12 extract checked"},
    )
    as_applicant(client)
    html = settle(client, url)
    assert "A loan officer has approved your application." in html
    assert "Here is your offer: ₹40,000" in html and status_of(app, client, url) == "offer_made"
    client.post(url + "/offer", data={"answer": "accept"})
    assert "₹40,000 has been paid" in settle(client, url)


def test_a_file_that_is_not_a_document_is_refused_and_the_request_stays_open(app, client):
    url = apply(app, client, "CUST-0007", "gram", "3", "55000")
    settle(client, url)
    not_a_pdf = client.post(
        url + "/documents", files={"file_land_record": ("land.pdf", b"MZ\x90\x00 not a pdf")}
    )
    assert "send a PDF, a PNG or a JPEG" in not_a_pdf.text
    too_big = client.post(
        url + "/documents",
        files={"file_land_record": ("big.pdf", b"%PDF-1.7" + b"0" * (5 * 1024 * 1024))},
    )
    assert "larger than 5 MB" in too_big.text
    assert status_of(app, client, url) == "needs_documents"
    assert 'type="file"' in settle(client, url)

    picture = client.post(url + "/documents", files={"file_land_record": ("photo.png", A_PNG)})
    assert picture.status_code == 200
    settle(client, url)
    case_id = url.rsplit("/", 1)[-1]
    served = client.get(f"/documents/{case_id}-upload-land-record")
    assert served.headers["content-type"] == "image/png"


def test_an_applicant_with_no_document_still_gets_to_a_loan_officer(app, client):
    url = apply(app, client, "CUST-0004", "wheat", "5", "120000")  # land is in another name
    html = settle(client, url)
    assert "Proof of your right to farm the land" in html
    assert "Read my records again" not in html, "nothing was unreachable, so nothing to re-read"
    client.post(url + "/documents", data={"none": "1"})
    html = settle(client, url)
    assert "I do not have those documents." in html
    assert status_of(app, client, url) == "needs_review"
    as_underwriter(client)
    page = client.get(url.replace("/apply/", "/cases/")).text
    assert "Not sent" in page and "not sent." in page


def test_reading_the_records_again_after_an_outage_lets_the_case_go_through(app, client):
    faults(app, client, {"agri.land.get.v1": {"fail_next": 3}})  # down for the first pull only
    url = apply(app, client, "CUST-0001", "wheat", "4", "100000")
    html = settle(client, url)
    assert status_of(app, client, url) == "needs_documents" and "Land record extract" in html

    client.post(url + "/documents", data={"retry": "1"})
    html = settle(client, url)
    assert "Please read my records again." in html and "Reading your records again now." in html
    assert status_of(app, client, url) == "offer_made", "with the record back, no person is needed"
    assert "Here is your offer: ₹1,00,000" in html


def test_a_declined_applicant_is_not_told_of_a_watchlist_match(app, client):
    url = apply(app, client, "CUST-0005", "wheat", "3", "70000")
    html = settle(client, url)
    assert status_of(app, client, url) == "declined"
    assert "We could not complete the checks this application needs" in html
    assert "You may ask for a review by a person" in html
    assert "sanction" not in html.lower() and "watchlist" not in html.lower()


def test_questions_are_answered_from_the_policy_with_the_clause_named(app, client):
    url = apply(app, client, "CUST-0001", "wheat", "4", "100000")
    settle(client, url)
    html = client.post(url + "/ask", data={"question": "When does a loan need security?"}).text
    assert "When does a loan need security?" in html
    assert "The bank&#39;s policy says:" in html and "collateral" in html
    assert "Source: CP-5.2, Crop loan credit policy (simulated)" in html

    html = client.post(url + "/ask", data={"question": "zzqx vvkpl wrrtm"}).text
    assert "I could not find that in the bank&#39;s policy" in html
    case_id = url.rsplit("/", 1)[-1]
    trail = client.portal.call(app.state.platform.store.audit_trail, case_id)
    kinds = [record["kind"] for record in trail]
    assert kinds.count("chat.question") == 2 and kinds.count("chat.answer") == 2


def test_cases_with_the_applicant_show_as_such_on_the_desk(app, client):
    url = apply(app, client, "CUST-0007", "gram", "3", "55000")
    settle(client, url)
    as_underwriter(client)
    board = client.get("/partials/board").text
    assert "With the applicant: documents asked" in board
    assert "1 is waiting for the applicant." in board
    page = client.get(url.replace("/apply/", "/cases/")).text
    assert "It is the applicant's turn" in page and "Your decision" not in page


# --- when the console itself is in trouble ----------------------------------------------


def test_the_desk_still_opens_when_the_service_bus_is_down(app, client, monkeypatch):
    as_underwriter(client)

    async def down(*args, **kwargs):
        raise ConnectionError("bus is down")

    sim = app.state.platform.sim
    for name in ("customers", "persona_applications"):
        monkeypatch.setattr(sim, name, down)
    desk = client.get("/")
    assert desk.status_code == 200 and "The service bus is not answering" in desk.text
    assert "Send all nine" not in desk.text
    assert client.post("/cases", data={"persona": "green"}).status_code == 503
    assert client.post("/cases/batch").status_code == 503
    assert client.get("/queue").status_code == 200


def test_an_unexpected_error_shows_a_plain_page_with_a_reference(settings):
    with TestClient(create_web_app(settings), raise_server_exceptions=False) as client:
        token = csrf_of(client.get("/login").text)
        client.post(
            "/auth/demo", data={"name": "Asha Rao", "role": "underwriter", "csrf_token": token}
        )

        async def broken(*args, **kwargs):
            raise RuntimeError("secret detail that must not reach the page")

        client.app.state.platform.store.list_cases = broken
        page = client.get("/")
        assert page.status_code == 500
        assert "Something went wrong on our side" in page.text
        assert re.search(r"quote reference [0-9A-F]{8}", page.text)
        assert "secret detail" not in page.text and "Traceback" not in page.text
        fragment = client.get("/partials/board", headers={"HX-Request": "true"})
        assert fragment.status_code == 500 and fragment.text.startswith("Error ")


def test_a_file_missing_from_disk_is_flagged_and_can_be_created_again(app, client):
    as_underwriter(client)
    url = client.post("/cases", data={"persona": "green"}).headers["location"]
    for _ in range(200):
        page = client.get(url + "/live").text
        if 'hx-trigger="every 1s"' not in page:
            break
        time.sleep(0.05)
    case_id = url.rsplit("/", 1)[-1]
    files = app.state.platform.files
    files.path(f"cases/{case_id}/key-fact-statement.pdf").unlink()

    gone = client.get(f"/documents/{case_id}-kfs")
    assert gone.status_code == 410 and "Create it again" in gone.text
    page = client.get(url).text
    assert "file missing" in page and f"/documents/{case_id}-kfs/restore" in page

    restored = client.post(f"/documents/{case_id}-kfs/restore").text
    assert "file missing" not in restored and "Document recreated" in restored
    assert client.get(f"/documents/{case_id}-kfs").content.startswith(b"%PDF")


def test_a_lost_upload_says_only_the_applicant_can_send_it_again(app, client):
    url = apply(app, client, "CUST-0007", "gram", "3", "55000")
    settle(client, url)
    client.post(url + "/documents", files={"file_land_record": ("7-12.pdf", A_PDF)})
    settle(client, url)
    case_id = url.rsplit("/", 1)[-1]
    app.state.platform.files.path(f"cases/{case_id}/uploads/land_record.pdf").unlink()
    as_underwriter(client)
    gone = client.get(f"/documents/{case_id}-upload-land-record")
    assert gone.status_code == 410 and "they need to send it again" in gone.text
    page = client.get(f"/cases/{case_id}").text
    assert "Only the applicant has the original" in page
    refused = client.post(f"/documents/{case_id}-upload-land-record/restore").text
    assert "cannot be recreated" in refused


# --- the conversation is rebuilt from the record -----------------------------------------


def test_the_conversation_reports_retries_and_gives_up_in_plain_words():
    def call(server: str, attempt: int) -> dict:
        detail = {"server": server, "tool": "t", "ok": False, "outage": True,
                  "attempt": attempt, "attempts_allowed": 3}  # fmt: skip
        return {"kind": "tool.call", "detail": detail, "ts": "2026-12-04T10:00:00+00:00",
                "summary": ""}  # fmt: skip

    trail = [call("credit-data", 1), call("credit-data", 2), call("credit-data", 3)]
    thread = web_view.chat_thread({"case_id": "CASE-1", "status": "running"}, {}, trail, [])
    assert [message["text"] for message in thread] == [
        "I could not reach the credit bureau. I am trying again.",
        "I still cannot reach the credit bureau, so I will carry on without it.",
    ]
