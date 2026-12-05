"""Pre-approved offers, the portfolio view and early warnings after payout."""

from __future__ import annotations

import time

import pytest
from starlette.testclient import TestClient

from agrisim import campaigns
from agrisim.sot import LoanSystem
from agrisim.web import create_web_app
from agrisim.world import build_world


@pytest.fixture
def client(settings):
    with TestClient(create_web_app(settings), follow_redirects=False) as c:
        yield c


def _sign_in(c: TestClient, name: str, role: str) -> dict:
    token = c.get("/api/session").json()["csrf"]
    c.post("/api/auth/demo", data={"name": name, "role": role}, headers={"X-CSRF-Token": token})
    return {"X-CSRF-Token": c.get("/api/session").json()["csrf"]}


def test_loan_numbers_come_from_the_case_so_a_restart_never_repeats_one():
    first = LoanSystem(build_world()).book_loan("CASE-AAAA1111", "CUST-0001", "crop-loan",
                                                50_000, 9.0, "2027-06-30")  # fmt: skip
    again = LoanSystem(build_world()).book_loan("CASE-BBBB2222", "CUST-0001", "crop-loan",
                                                50_000, 9.0, "2027-06-30")  # fmt: skip
    assert first["loan_id"] == "LN-AAAA1111" and again["loan_id"] == "LN-BBBB2222"


def test_an_offer_needs_a_clean_relationship_and_every_exclusion_says_why():
    world = build_world()
    from agrisim.sot import CoreBanking

    extract = CoreBanking(world).campaign_extract()
    rows = {r["customer_id"]: campaigns.assess(r, world.business_date)
            for r in extract["customers"]}  # fmt: skip
    assert rows["CUST-0001"]["eligible"] and rows["CUST-0001"]["amount"] >= 25_000
    assert "negative list" in rows["CUST-0005"]["why_not"][0]  # on the bank's own list
    assert any("KYC" in why for why in rows["CUST-0008"]["why_not"])  # update overdue
    assert any("months" in why for why in rows["CUST-0003"]["why_not"])  # new to the bank
    for row in rows.values():
        assert row["eligible"] or row["why_not"]


def test_an_existing_customer_takes_up_a_pre_approved_offer(client):
    headers = _sign_in(client, "Ramesh Patel", "applicant")
    wrong = client.post("/api/pre-approved/check", headers=headers,
                        data={"pan": "SIMPAN0001", "dob": "01/01/1990"}).json()  # fmt: skip
    assert wrong["found"] is False  # the PAN alone is not enough
    kit = client.get("/api/demo-kit").json()["pre_approved"]
    ramesh = next(p for p in kit if p["pan"] == "SIMPAN0001")
    found = client.post("/api/pre-approved/check", headers=headers,
                        data={"pan": "simpan0001", "dob": ramesh["dob"]}).json()  # fmt: skip
    assert found["found"] and found["offer"]["product"] == "crop-loan"
    take = {"offer_pan": "SIMPAN0001", "offer_dob": ramesh["dob"]}
    new = client.post("/api/apply/new", headers=headers, data=take).json()
    case_id = new["redirect"].split("/")[-1]
    page = client.get(f"/api/apply/{case_id}").json()
    summary = dict(page["summary"])
    assert summary["PAN"] == "SIMPAN0001" and "Ramesh" in summary["Name"]
    assert page["question"]["key"] == "gender"  # only what the bank does not hold is asked
    said = " ".join(m["text"] for m in page["thread"])
    assert "pre-approved offer PA-0001" in said
    underwriter = _sign_in(client, "Asha Rao", "underwriter")
    run = client.get("/api/campaigns/pre-approval", headers=underwriter).json()
    offer = next(o for o in run["offers"] if o["customer_id"] == "CUST-0001")
    assert offer["taken"]["case_id"] == case_id and run["taken_up"] == 1


def test_the_portfolio_and_early_warnings_after_the_scripted_cases_pay_out(client):
    headers = _sign_in(client, "Asha Rao", "underwriter")
    client.post("/api/cases/batch", headers=headers)
    for _ in range(300):
        if not client.get("/api/desk").json()["busy"]:
            break
        time.sleep(0.05)
    book = client.get("/api/portfolio").json()
    assert book["book"]["loans"] >= 2 and book["by"]["sector"][0]["name"] == "Crop farming"
    assert book["psl"][0]["share"] == 1.0  # every loan paid out here is a farm loan
    assert book["opportunities"]["pre_approved_open"] > 0
    warn = client.get("/api/early-warning").json()
    sitapur = [r for r in warn["rows"] if r["district"] == "Sitapur"]
    assert sitapur and sitapur[0]["severity"] == "high"
    assert any(s["kind"] == "rainfall" for s in sitapur[0]["signals"])
    sehore = [r for r in warn["rows"] if r["district"] == "Sehore"]
    assert sehore and sehore[0]["severity"] == "clear"
    trail = client.get(f"/api/cases/{sitapur[0]['case_id']}").json()["trail"]
    flagged = [r for r in trail if r["kind"] == "monitoring.flagged"]
    client.get("/api/early-warning")  # a second scan does not flag the same thing twice
    again = client.get(f"/api/cases/{sitapur[0]['case_id']}").json()["trail"]
    assert len(flagged) == 1 and len([r for r in again if r["kind"] == "monitoring.flagged"]) == 1


FARMER = {"name": "Kiran Patel", "dob": "14/06/1981", "gender": "male", "mobile": "9876543210",
          "email": "kiran@example.com", "sector": "crop_farming",
          "purpose": "seeds and fertiliser for wheat", "amount": "1 lakh", "product": "crop-loan",
          "pan": "BBBPB2222B", "district": "Sitapur", "crop": "wheat", "acres": "4"}  # fmt: skip


def _send_and_settle(client, headers, answers) -> tuple[str, dict]:
    from tests.chat_helpers import answer

    from agrisim.intake.flow import AGREE

    case_id = client.post("/api/apply/new", headers=headers).json()["redirect"].split("/")[-1]
    answer(client, f"/apply/{case_id}", answers, headers=headers,
           documents=("pan_card", "aadhaar_card", "land_record"))  # fmt: skip
    client.post(f"/api/apply/{case_id}/submit", data={"agree": "1", "text": AGREE},
                headers=headers)  # fmt: skip
    for _ in range(300):
        page = client.get(f"/api/apply/{case_id}/live").json()
        if page["step"] != "working":
            break
        time.sleep(0.05)
    return case_id, page


def test_a_scheme_is_suggested_drafted_approved_by_another_person_and_applied(client):
    maker = _sign_in(client, "Asha Rao", "underwriter")
    page = client.get("/api/schemes").json()
    suggestion = next(x for x in page["suggestions"] if x["targets"]["districts"] == ["Sitapur"])
    assert suggestion["kind"] == "drought" and "Rainfall in Sitapur" in suggestion["facts"][0]
    page = client.post(
        "/api/schemes", headers=maker, data={"suggestion": suggestion["name"]}
    ).json()
    scheme = next(s for s in page["schemes"] if s["name"] == suggestion["name"])
    assert scheme["status"] == "draft" and scheme["source"] == "suggested from data"
    refused = client.post(f"/api/schemes/{scheme['scheme_id']}/approve", headers=maker).json()
    assert "cannot approve" in refused["problem"]  # maker and checker are different people
    checker = _sign_in(client, "Vikram Shah", "underwriter")
    page = client.post(f"/api/schemes/{scheme['scheme_id']}/approve", headers=checker).json()
    assert next(s for s in page["schemes"] if s["scheme_id"] == scheme["scheme_id"])["status"] \
        == "active"  # fmt: skip
    bad = client.post(
        "/api/schemes",
        headers=checker,
        data={"name": "Too generous", "base_product": "crop-loan", "rate_discount_pct": "5"},
    ).json()
    assert "0 to 2" in bad["problem"]

    applicant = _sign_in(client, "Kiran Patel", "applicant")
    case_id, page = _send_and_settle(client, applicant, FARMER)
    offer = page["offer"]
    assert offer["scheme"]["name"] == suggestion["name"]
    assert offer["annual_rate_pct"] == 6.5  # 7% under the interest subvention, less 0.5
    assert offer["processing_fee"] == 0 and offer["subvention"]["effective_pct"] == 3.5
    assert offer["insurance"]["text"]  # insured, or enrolled at sanction under the scheme
    said = " ".join(m["text"] for m in page["thread"])
    assert "scheme applies to you" in said and "subvention" in said


def test_a_new_customer_is_read_through_the_account_aggregator(client):
    headers = _sign_in(client, "Kiran Patel", "applicant")
    case_id, _ = _send_and_settle(client, headers, FARMER | {"district": "Sehore"})
    underwriter = _sign_in(client, "Asha Rao", "underwriter")
    trail = client.get(f"/api/cases/{case_id}").json()["trail"]
    assert any(r["kind"] == "journey.step" and r["summary"].startswith("Account aggregator")
               for r in trail)  # fmt: skip
    assert any(r["summary"].startswith("Crop insurance:") for r in trail)
    risk = client.get("/api/model-risk", headers=underwriter).json()
    assert risk["decisions"] >= 1 and risk["fairness"]["gender"]
    assert risk["performance"][0]["rule_set"].startswith("crop-loan")
    book = client.get("/api/portfolio", headers=underwriter).json()
    assert book["funnel_by_sector"][0]["sector"] == "Crop farming"
