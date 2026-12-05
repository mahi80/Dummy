"""The product catalogue: the intake chat, document checks, tailoring and the tractor loan."""

from __future__ import annotations

import re
import time
from datetime import date

import pytest
from starlette.testclient import TestClient

from agrisim.documents import dummy
from agrisim.documents.ingest import pdf_pages
from agrisim.documents.kinds import check
from agrisim.intake.catalogue import recommend
from agrisim.intake.flow import DONE, Intake, parse_amount
from agrisim.intake.model import IntakeModel
from agrisim.journey.tailor import cash_flow, tailor
from agrisim.rules import bundled_rule_sets
from agrisim.rules.engine import annuity_factor, schedule
from agrisim.web import create_web_app

pytestmark = pytest.mark.anyio
ACTIVE = [rs for rs in bundled_rule_sets() if rs["status"] == "active"]
TODAY = date(2026, 12, 4)


# --- the conversation, without the web ----------------------------------------------------


@pytest.mark.parametrize(
    ("said", "rupees"),
    [("1 lakh", 100_000), ("1.5 lakhs", 150_000), ("50k", 50_000), ("₹1,00,000", 100_000),
     ("2 crore", 20_000_000), ("75 thousand", 75_000), ("Rs. 7,80,000", 780_000)],
)  # fmt: skip
def test_amounts_are_read_the_way_people_say_them(said, rupees):
    assert parse_amount(said) == rupees


def test_the_recommender_suggests_the_tractor_loan_for_a_tractor_and_says_why():
    [first, second] = recommend(ACTIVE, "crop_farming", "I want to buy a new tractor", 600_000)
    assert first["product"] == "tractor-loan" and "tractor" in first["why"]
    assert second["product"] == "crop-loan" and not second["fits_amount"]
    [first, _] = recommend(ACTIVE, "crop_farming", "seeds and fertiliser for wheat", 100_000)
    assert first["product"] == "crop-loan"


async def test_the_scripted_chat_asks_one_thing_at_a_time_and_checks_every_answer():
    intake, draft = Intake(ACTIVE), {"answers": {}, "uploads": {}}
    # Who the applicant is comes first.
    assert [f.key for f in intake.fields(draft)][:5] == ["name", "dob", "gender", "mobile", "email"]
    bad = await intake.handle(draft, "R")
    assert "full name" in bad["problem"]
    # Said early, kept, not asked again: the question about the name still stands.
    early = await intake.handle(draft, "I need 6 lakh for a tractor on my farm")
    assert early["problem"] is None and "Noted" in early["said"][0]
    assert draft["answers"]["amount"] == 600_000 and draft["answers"]["sector"] == "crop_farming"
    assert intake.next_field(draft).key == "name"
    assert (await intake.handle(draft, "Ramesh Patel"))["problem"] is None
    assert "18 to 75" in (await intake.handle(draft, "01/01/2015"))["problem"]
    assert "day, month and year" in (await intake.handle(draft, "soon"))["problem"]
    for text in ("12 March 1985", "Male", "98765 43210"):
        assert (await intake.handle(draft, text))["problem"] is None, text
    assert not draft.get("lead_at")
    said = (await intake.handle(draft, "ramesh@example.com"))["said"]
    assert draft.get("lead_at") and "details are saved" in said[-1]
    assert draft["answers"]["dob"] == "1985-03-12" and draft["answers"]["age"] >= 40
    # Then the loan: the line of work and amount said earlier are not asked again, and a
    # loan is only suggested once every earlier answer is in.
    assert intake.next_field(draft).key == "purpose"
    assert (await intake.handle(draft, "tractor for my farm"))["problem"] is None
    question = intake.question(draft)
    assert question["key"] == "product"
    assert question["recommendations"][0]["product"] == "tractor-loan"
    assert "I suggest the Tractor and farm equipment loan" in intake.question_text(draft)
    await intake.handle(draft, "tractor-loan")
    assert "five letters" in (await intake.handle(draft, "12345"))["problem"]
    for text in ("bbbpb2222b", "Sehore", "Mahindra 575 DI", "7,80,000", "6 acres"):
        assert (await intake.handle(draft, text))["problem"] is None, text
    assert (
        draft["answers"]["pan"] == "BBBPB2222B" and draft["answers"]["mobile"] == "+91-98765-43210"
    )
    assert intake.next_field(draft).key == "documents"
    said = (await intake.handle(draft, DONE))["said"]
    assert "Not sent" in said[0] and "dealer quotation" in said[0]
    assert intake.next_field(draft).key == "consent"
    app = intake.application(draft)
    assert app["product"] == "tractor-loan" and app["asset_price"] == 780_000
    assert app["applicant"]["state"] == "Madhya Pradesh" and app["interactive"]
    assert app["applicant"]["gender"] == "male" and app["applicant"]["dob"] == "1985-03-12"
    assert ("Gender", "Male") in intake.summary(draft)


async def test_a_question_mid_chat_is_passed_on_to_be_answered_not_taken_as_an_answer():
    intake, draft = Intake(ACTIVE), {"answers": {}, "uploads": {}}
    result = await intake.handle(draft, "What interest will I pay?")
    assert result["question"] == "What interest will I pay?" and draft["answers"] == {}


class FakeModel:
    """Stands in for a chat model: replies with whatever it was given."""

    def __init__(self, reply: str) -> None:
        self.reply, self.prompts = reply, []

    async def ainvoke(self, prompt: str):
        self.prompts.append(prompt)
        return type("Reply", (), {"content": self.reply})()


async def test_a_model_can_fill_several_answers_but_each_one_is_still_checked():
    reply = ('{"sector": "crop_farming", "purpose": "wheat seeds", "amount": 120000, '
             '"name": "Ramesh Patel", "pan": "NOT-A-PAN", "district": "Atlantis"}')  # fmt: skip
    intake = Intake(ACTIVE, IntakeModel(FakeModel(reply)))
    draft = {"answers": {}, "uploads": {}}
    await intake.handle(draft, "I'm Ramesh Patel, I grow wheat, need 1.2 lakh for seeds")
    answers = draft["answers"]
    assert answers["sector"] == "crop_farming" and answers["amount"] == 120_000
    assert answers["name"] == "Ramesh Patel" and answers["purpose"] == "wheat seeds"
    assert "pan" not in answers and "district" not in answers  # failed validation, dropped
    assert "product" not in answers  # only the applicant chooses the product


async def test_the_model_may_reword_but_not_add_numbers():
    honest = IntakeModel(FakeModel("Lovely! How much money do you need?"))
    assert await honest.phrase("How much do you need, in rupees?") == (
        "Lovely! How much money do you need?"
    )
    inventive = IntakeModel(FakeModel("You'll surely get 5 lakh at 7%!"))
    assert await inventive.phrase("How much do you need?") == "How much do you need?"


# --- documents --------------------------------------------------------------------------


def _application(**extra):
    return {
        "applicant": {"name": "Ramesh Patel", "pan": "BBBPB2222B", "district": "Sehore"},
        "acres": 6.0,
        "asset_price": 780_000,
        "asset_model": "Mahindra 575 DI",
        **extra,
    }


@pytest.mark.parametrize("kind", ["pan_card", "aadhaar_card", "land_record", "tractor_quotation"])
def test_a_dummy_document_passes_its_check_and_a_faulty_one_fails_it(kind):
    app = _application()
    good = "\n".join(pdf_pages(dummy.make(kind, app)))
    bad = "\n".join(pdf_pages(dummy.make(kind, app, faulty=True)))
    assert check(kind, good, app)["result"] == "passed"
    assert check(kind, bad, app)["result"] == "failed"


def test_a_file_with_no_readable_text_is_left_for_a_person():
    result = check("pan_card", "", _application())
    assert result["result"] == "unreadable" and "by eye" in result["note"]


# --- tailoring and the tractor's terms ------------------------------------------------------


def _months(values):
    return {"monthly_credits": [{"month": f"2026-{m:02d}", "amount": v}
                                for m, v in zip(range(1, 13), values, strict=True)]}  # fmt: skip


def test_seasonal_income_gets_half_yearly_instalments_after_the_busiest_month():
    tractor = next(rs for rs in ACTIVE if rs["product"] == "tractor-loan")
    seasonal = _months([5, 5, 5, 120, 5, 5, 5, 5, 5, 90, 5, 5])
    result = tailor(tractor, {"applicant": {"sector": "crop_farming"}}, {"account": seasonal},
                    ACTIVE, TODAY)  # fmt: skip
    assert cash_flow(seasonal)["pattern"] == "seasonal"
    assert result["plan"] == {"plan": "installments", "every_months": 6, "first_due": "2027-05-10"}
    assert "May and November" in result["choices"][0]["choice"]
    assert [a["product"] for a in result["alternatives"]] == ["crop-loan"]

    steady = tailor(tractor, {}, {"account": _months([10] * 12)}, ACTIVE, TODAY)
    assert steady["plan"] == {"plan": "installments", "every_months": 1}


def test_an_instalment_schedule_repays_the_loan_exactly():
    rows = schedule(
        500_000,
        10.25,
        {"plan": "installments", "every_months": 6, "first_due": "2027-05-10"},
        {},
        {"tenor_months": 84},
        TODAY,
    )
    assert len(rows) == 14 and rows[0]["due"] == "2027-05-10" and rows[1]["due"] == "2027-11-10"
    assert abs(sum(r["principal"] for r in rows) - 500_000) <= 14 and rows[-1]["balance"] == 0
    payment = 500_000 / annuity_factor(10.25, 6, 14)
    assert abs(rows[0]["payment"] - payment) <= 1


# --- the two sides of the web app ----------------------------------------------------------


def _csrf(html: str) -> str:
    return re.search(r'X-CSRF-Token": "([^"]+)"|name="csrf_token" value="([^"]+)"', html).group(
        1
    ) or re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def _sign_in(client, name: str, role: str) -> None:
    client.cookies.clear()
    client.headers.pop("X-CSRF-Token", None)
    token = re.search(r'name="csrf_token" value="([^"]+)"', client.get("/login").text).group(1)
    client.post("/auth/demo", data={"name": name, "role": role, "csrf_token": token})
    page = client.get("/apply" if role == "applicant" else "/").text
    client.headers["X-CSRF-Token"] = re.search(r'X-CSRF-Token": "([^"]+)"', page).group(1)


def _settle(client, url: str) -> str:
    for _ in range(400):
        html = client.get(url + "/live").text
        if 'hx-trigger="every 1s"' not in html:
            return html
        time.sleep(0.05)
    raise AssertionError("never came to rest")


@pytest.fixture
def web(settings):
    with TestClient(create_web_app(settings), follow_redirects=False) as client:
        yield client


def _tractor_application(client, *, faulty_quote: bool) -> str:
    url = client.post("/apply/new").headers["location"]
    answers = ("Ramesh Patel", "12/03/1985", "male", "9876543210", "farmer@example.com",
               "crop_farming", "buy a tractor", "6 lakh", "tractor-loan", "BBBPB2222B", "Sehore",
               "Mahindra 575 DI", "780000", "6")  # fmt: skip
    for text in answers:
        html = client.post(url + "/say", data={"text": text}).text
        assert 'class="problem"' not in html, text
    for kind in ("pan_card", "aadhaar_card", "land_record", "tractor_quotation"):
        faulty = "?faulty=1" if faulty_quote and kind == "tractor_quotation" else ""
        pdf = client.get(f"{url}/dummy/{kind}.pdf{faulty}").content
        client.post(f"{url}/upload/{kind}", files={"file": (f"{kind}.pdf", pdf)})
    assert "Check and send" in client.post(url + "/say", data={"text": DONE}).text
    client.post(url + "/submit", data={"agree": "1"})
    return url


def test_a_tractor_loan_by_chat_goes_straight_through_with_harvest_timed_instalments(web):
    _sign_in(web, "Ramesh Patel", "applicant")
    url = _tractor_application(web, faulty_quote=False)
    html = _settle(web, url)
    assert "these match your application" in html
    assert "Half-yearly instalments" in html and "Here is your offer" in html
    assert "14 half-yearly instalments of" in html

    _sign_in(web, "Asha Rao", "underwriter")
    page = web.get(url.replace("/apply/", "/cases/")).text
    for expected in (
        "Tractor and farm equipment loan",
        "Credit report",
        "745",
        "Matches",
        "Tailored to this borrower",
        "Repayment schedule",
        "less 15% margin",
    ):
        assert expected in page, expected


def test_a_quotation_that_does_not_match_stops_the_applicant_until_it_is_replaced(web):
    _sign_in(web, "Ramesh Patel", "applicant")
    url = web.post("/apply/new").headers["location"]
    for text in ("Ramesh Patel", "12/03/1985", "male", "9876543210", "farmer@example.com",
                 "crop_farming", "buy a tractor", "6 lakh", "tractor-loan", "BBBPB2222B",
                 "Sehore", "Mahindra 575 DI", "780000", "6"):  # fmt: skip
        web.post(url + "/say", data={"text": text})
    for kind in ("pan_card", "aadhaar_card", "land_record"):
        pdf = web.get(f"{url}/dummy/{kind}.pdf").content
        web.post(f"{url}/upload/{kind}", files={"file": (f"{kind}.pdf", pdf)})
    bad = web.get(f"{url}/dummy/tractor_quotation.pdf?faulty=1").content
    web.post(f"{url}/upload/tractor_quotation", files={"file": ("quote.pdf", bad)})
    page = web.get("/api" + url + "/live").json()
    quote = next(d for d in page["question"]["documents"] if d["key"] == "tractor_quotation")
    assert page["question"]["blocked"] and quote["differences"][0]["answer"] == "asset_price"
    web.post(url + "/say", data={"text": DONE})
    assert web.get("/api" + url + "/live").json()["question"]["key"] == "documents"

    # Removing it settles it too; then the right one goes up and the file is clean.
    web.post(f"{url}/remove/tractor_quotation")
    assert not web.get("/api" + url + "/live").json()["question"]["blocked"]
    good = web.get(f"{url}/dummy/tractor_quotation.pdf").content
    web.post(f"{url}/upload/tractor_quotation", files={"file": ("quote.pdf", good)})
    assert "Check and send" in web.post(url + "/say", data={"text": DONE}).text
    web.post(url + "/submit", data={"agree": "1"})
    assert "Here is your offer" in _settle(web, url)


def test_applicants_see_only_their_own_applications_and_underwriters_only_read_the_chat(web):
    _sign_in(web, "Ramesh Patel", "applicant")
    url = web.post("/apply/new").headers["location"]
    _sign_in(web, "Someone Else", "applicant")
    assert web.get(url).status_code == 404
    assert web.get(url + "/dummy/pan_card.pdf").status_code == 404
    _sign_in(web, "Asha Rao", "underwriter")
    page = web.get(url).text
    assert "reading this conversation as an underwriter" in page and "/say" not in page
    assert web.post(url + "/say", data={"text": "hello"}).headers["location"] == "/"
    assert url.rsplit("/", 1)[-1] not in web.get("/partials/board").text  # still in the chat


async def test_a_failing_model_is_paused_and_the_scripted_chat_carries_on():
    class Broken:
        calls = 0

        async def ainvoke(self, prompt):
            Broken.calls += 1
            raise ConnectionError("no route to the provider")

    model = IntakeModel(Broken())
    for _ in range(5):
        assert await model.phrase("Your PAN?") == "Your PAN?"
    assert Broken.calls == 3, "after three failures in a row the model is not called again"
