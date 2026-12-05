"""Dairy and poultry, SME working capital, Mudra and kirana: limits, documents and the chat."""

from __future__ import annotations

import re
from datetime import date

import pytest
from starlette.testclient import TestClient

from agrisim.documents import dummy
from agrisim.documents.ingest import pdf_pages
from agrisim.documents.kinds import check
from agrisim.intake.catalogue import recommend
from agrisim.intake.flow import DONE
from agrisim.rules import bundled_rule_sets
from agrisim.rules.engine import eligible_limit, make_offer
from agrisim.web import create_web_app
from test_products import _settle, _sign_in

ACTIVE = {rs["product"]: rs for rs in bundled_rule_sets() if rs["status"] == "active"}
TODAY = date(2026, 12, 4)


def test_every_product_offers_itself_and_has_a_limit_method_and_a_policy():
    assert set(ACTIVE) == {"crop-loan", "tractor-loan", "dairy-poultry", "sme-working-capital",
                           "mudra", "kirana-working-capital"}  # fmt: skip
    for rule_set in ACTIVE.values():
        assert rule_set["offering"]["policy"] and rule_set["limit"]["method"]
        assert sum(factor["max"] for factor in rule_set["scorecard"]) == 100


def test_the_recommender_finds_the_right_product_for_each_kind_of_business():
    assert (
        recommend(list(ACTIVE.values()), "sme", "stock and raw material", 1_500_000)[0]["product"]
        == "sme-working-capital"
    )
    assert (
        recommend(list(ACTIVE.values()), "kirana", "restock for diwali", 300_000)[0]["product"]
        == "kirana-working-capital"
    )
    assert (
        recommend(list(ACTIVE.values()), "micro_enterprise", "a sewing machine", 80_000)[0][
            "product"
        ]
        == "mudra"
    )
    assert (
        recommend(list(ACTIVE.values()), "dairy_poultry", "fodder for cows", 100_000)[0]["product"]
        == "dairy-poultry"
    )


def test_sme_limit_is_a_fifth_of_the_lower_turnover():
    params = ACTIVE["sme-working-capital"]["params"]
    features = {"declared_turnover": 12_000_000, "gst_turnover_12m": 7_000_000}
    limit = eligible_limit(features, params, ACTIVE["sme-working-capital"])
    assert limit["eligible"] == 1_400_000 and limit["verified_from"] == "GST returns"
    # Without GST, an SME has no verifiable turnover; a kirana falls back to its inflows.
    assert (
        eligible_limit({"declared_turnover": 1_000_000}, params, ACTIVE["sme-working-capital"])
        is None
    )
    kirana = ACTIVE["kirana-working-capital"]
    shop = eligible_limit({"declared_turnover": 3_000_000, "annual_credits": 2_000_000},
                          kirana["params"], kirana)  # fmt: skip
    assert shop["eligible"] == 400_000 and shop["verified_from"] == "account inflows"


def test_mudra_limit_stays_within_the_tier_ceiling():
    mudra = ACTIVE["mudra"]
    small = {"requested_amount": 40_000, "annual_credits": 600_000, "declared_turnover": 720_000}
    assert eligible_limit(small, mudra["params"], mudra)["tier"] == "Shishu"
    assert eligible_limit(small, mudra["params"], mudra)["eligible"] == 50_000
    big = small | {"requested_amount": 800_000}
    limit = eligible_limit(big, mudra["params"], mudra)
    assert limit["tier"] == "Tarun" and limit["binding"] == "capacity"


def test_dairy_limit_uses_the_animals_on_the_passbook_when_fewer():
    dairy = ACTIVE["dairy-poultry"]
    features = {"unit_kind": "cows", "units_claimed": 8, "units_verified": 4,
                "annual_credits": 1_000_000}  # fmt: skip
    limit = eligible_limit(features, dairy["params"], dairy)
    assert limit["units"] == 4 and limit["eligible"] == 79_000


def test_a_cash_credit_offer_serves_interest_monthly_and_renews_in_a_year():
    sme = ACTIVE["sme-working-capital"]
    offer = make_offer(1_200_000, 85, {"requested_amount": 1_200_000}, sme, TODAY,
                       {"plan": "revolving"})  # fmt: skip
    assert offer["revolving"] and offer["installments"] == 12
    assert (
        offer["schedule"][0]["payment"] == 10_500
        and offer["schedule"][-1]["principal"] == 1_200_000
    )
    assert "renewed" in offer["terms_text"] and offer["product_name"] == "SME working capital"


def _app(**extra):
    return {
        "applicant": {"name": "Anil Mehta", "pan": "AAAPA1111A", "district": "Sehore"},
        "business_name": "Mehta Packaging Works",
        "annual_turnover": 12_000_000,
        "units": 8,
        **extra,
    }


@pytest.mark.parametrize("kind", ["gst_return", "udyam_certificate", "milk_society_passbook"])
def test_business_documents_pass_their_check_and_a_faulty_one_fails(kind):
    app = _app()
    good = "\n".join(pdf_pages(dummy.make(kind, app)))
    bad = "\n".join(pdf_pages(dummy.make(kind, app, faulty=True)))
    assert check(kind, good, app)["result"] == "passed"
    assert check(kind, bad, app)["result"] == "failed"


# --- the whole journey, through the chat ------------------------------------------------

CHATS = {
    "sme": (("Anil Mehta", "12/03/1985", "male", "9876543210", "farmer@example.com", "sme",
             "working capital for raw material stock", "15 lakh", "sme-working-capital",
             "{pan}", "Sehore", "Mehta Packaging Works", "1.2 crore"),
            ("pan_card", "aadhaar_card", "gst_return", "udyam_certificate")),
    "kirana": (("Ravi Gupta", "12/03/1985", "male", "9876543210", "farmer@example.com",
                "kirana", "restock for diwali", "3 lakh", "kirana-working-capital",
                "{pan}", "Sehore", "Gupta General Store", "2.5 lakh"),
               ("pan_card", "aadhaar_card", "udyam_certificate")),
    "dairy": (("Sunita Yadav", "05/08/1979", "female", "9876543210", "farmer@example.com",
               "dairy_poultry", "feed and fodder for my cows", "1.5 lakh", "dairy-poultry",
               "{pan}", "Sehore", "cows", "8"),
              ("pan_card", "aadhaar_card", "milk_society_passbook")),
}  # fmt: skip


@pytest.fixture
def web(settings):
    with TestClient(create_web_app(settings), follow_redirects=False) as client:
        yield client


def _apply(client, which: str, pan: str, faulty: tuple[str, ...] = ()) -> str:
    answers, documents = CHATS[which]
    _sign_in(client, answers[0], "applicant")
    url = client.post("/apply/new").headers["location"]
    for text in answers:
        html = client.post(url + "/say", data={"text": text.format(pan=pan)}).text
        assert 'class="problem"' not in html, text
    for kind in documents:
        query = "?faulty=1" if kind in faulty else ""
        pdf = client.get(f"{url}/dummy/{kind}.pdf{query}").content
        client.post(f"{url}/upload/{kind}", files={"file": (f"{kind}.pdf", pdf)})
    client.post(url + "/say", data={"text": DONE})
    client.post(url + "/submit", data={"agree": "1"})
    return url


def _text(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


def test_a_weak_business_goes_to_an_underwriter_who_sees_gst_and_udyam(web):
    url = _apply(web, "sme", "KKKPK1234K")
    said = _text(_settle(web, url))
    assert "no udyam registration was found" in said
    assert "turnover on the gst returns is well below" in said

    _sign_in(web, "Asha Rao", "underwriter")
    page = _text(web.get(url.replace("/apply/", "/cases/")).text)
    for expected in ("Business records", "GSTIN", "61% of declared", "No Udyam registration",
                     "Turnover verified from GST returns", "Mehta Packaging Works"):  # fmt: skip
        assert expected in page, expected


def test_a_shop_with_steady_sales_is_offered_a_cash_credit_limit(web):
    url = _apply(web, "kirana", "JJJPJ9999J")
    said = _text(_settle(web, url))
    assert "Cash credit limit, renewed every year" in said and "Here is your offer" in said
    assert "renewed, or repaid, after 12 months" in said


def test_a_passbook_that_does_not_match_must_be_settled_before_the_application_is_sent(web):
    answers, _ = CHATS["dairy"]
    _sign_in(web, answers[0], "applicant")
    url = web.post("/apply/new").headers["location"]
    for text in answers:
        web.post(url + "/say", data={"text": text.format(pan="BBBPB2222B")})

    def send(kind: str, faulty: bool = False) -> dict:
        pdf = web.get(f"{url}/dummy/{kind}.pdf{'?faulty=1' if faulty else ''}").content
        web.post(f"{url}/upload/{kind}", files={"file": (f"{kind}.pdf", pdf)})
        return web.get("/api" + url + "/live").json()

    send("pan_card")
    send("aadhaar_card")
    page = send("milk_society_passbook", faulty=True)
    question = page["question"]
    passbook = next(d for d in question["documents"] if d["key"] == "milk_society_passbook")
    assert question["blocked"] and passbook["differences"][0]["typed"] == "8"
    assert ["Animals", "4"] in passbook["read"]  # what was read is shown to the applicant
    said = [m["text"] for m in page["thread"] if m.get("who") != "you"]
    assert "does not match what you told me" in said[-1]
    # It cannot be sent like this ...
    web.post(url + "/say", data={"text": DONE})
    assert web.get("/api" + url + "/live").json()["question"]["key"] == "documents"
    # ... until the right passbook replaces it.
    page = send("milk_society_passbook")
    assert not page["question"]["blocked"]
    web.post(url + "/say", data={"text": DONE})
    assert web.get("/api" + url + "/live").json()["question"]["key"] == "consent"
    web.post(url + "/submit", data={"agree": "1"})
    said = _text(_settle(web, url))
    # The journey's own check is clean: no "... passbook does not: animals ..." reason.
    assert "passbook does not:" not in said and "Here is your offer" in said
