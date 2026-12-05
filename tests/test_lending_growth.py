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
