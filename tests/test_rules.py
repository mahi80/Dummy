"""The decision is data-driven: rules and thresholds live in the rule set, not in code."""

from __future__ import annotations

import copy
from datetime import date

import pytest

from agrisim.rules import bundled_rule_sets, decide, name_similarity
from agrisim.rules.engine import test as holds  # not a pytest test: the condition evaluator
from agrisim.web.view import describe_bin, describe_condition

TODAY = date(2026, 12, 1)


@pytest.fixture
def rule_set() -> dict:
    return copy.deepcopy(bundled_rule_sets()[0])


def clean_file(**changes) -> dict:
    """Features of a file with nothing against it."""
    return {
        "requested_amount": 100_000.0, "crop": "wheat", "season": "rabi", "acres_claimed": 4.0,
        "watchlist_hit": False, "ckyc_found": True, "kyc_name_match": 1.0, "kyc_risk": "low",
        "kyc_update_due": False, "vintage_months": 84, "has_farmer_id": True, "land_found": True,
        "land_name_match": 1.0, "land_encumbered": False, "land_area_acres": 4.0,
        "sown_acres": 4.0, "verified_acres": 4.0, "land_clear": True, "scale_of_finance": 22_000,
        "bureau_found": True, "bureau_score": 768, "bureau_max_dpd_24m": 0,
        "bureau_written_off_24m": False, "months_with_credits": 11, "annual_credits": 300_000.0,
        "inflow_cover": 3.0, "bank_max_dpd_12m": 0, "data_gaps": [], "data_gap_count": 0,
    } | changes  # fmt: skip


def test_a_clean_file_goes_straight_through_at_the_best_rate(rule_set):
    decision = decide(rule_set, clean_file(), TODAY)
    assert (decision["lane"], decision["score"]) == ("green", 100)
    assert decision["offer"]["amount"] == 100_000
    assert decision["offer"]["annual_rate_pct"] == 8.5
    assert decision["offer"]["due_date"] == "2027-06-30"
    assert decision["rule_set"]["id"] == "crop-loan:1"


def test_the_limit_is_scale_of_finance_times_verified_acres_plus_allowances(rule_set):
    limit = decide(rule_set, clean_file(), TODAY)["limit"]
    assert limit["crop_component"] == 88_000
    assert limit["household_component"] == 8_800 and limit["maintenance_component"] == 17_600
    assert limit["eligible"] == 114_000  # 114,400 rounded down to the nearest 1,000


@pytest.mark.parametrize(
    ("changes", "lane", "code"),
    [
        ({"watchlist_hit": True}, "decline", "WATCHLIST_HIT"),
        ({"bureau_written_off_24m": True}, "decline", "BUREAU_WRITE_OFF"),
        ({"bank_max_dpd_12m": 120}, "decline", "BANK_LOAN_NPA"),
        ({"kyc_name_match": 0.3}, "decline", "KYC_NAME_MISMATCH"),
        ({"kyc_update_due": True}, "amber", "KYC_UPDATE_DUE"),
        ({"kyc_risk": "high"}, "amber", "HIGH_RISK_CUSTOMER"),
        ({"land_name_match": 0.6}, "amber", "LAND_NAME_MISMATCH"),
        ({"land_encumbered": True}, "amber", "LAND_ENCUMBERED"),
        ({"requested_amount": 250_000.0}, "amber", "ABOVE_COLLATERAL_FREE_CAP"),
        ({"data_gaps": ["credit bureau"], "data_gap_count": 1}, "amber", "DATA_GAP"),
    ],
)
def test_one_thing_wrong_moves_the_file_out_of_the_green_lane(rule_set, changes, lane, code):
    decision = decide(rule_set, clean_file(**changes), TODAY)
    assert decision["lane"] == lane
    assert code in {reason["code"] for reason in decision["reasons"]}
    assert all(reason["policy_ref"] for reason in decision["reasons"])


def test_a_declined_file_gets_no_offer(rule_set):
    assert decide(rule_set, clean_file(watchlist_hit=True), TODAY)["offer"] is None


def test_a_low_score_is_declined_but_not_when_data_is_missing(rule_set):
    weak = {
        "bureau_score": 600, "bureau_max_dpd_24m": 90, "vintage_months": 3,
        "months_with_credits": 2, "inflow_cover": 0.2, "bank_max_dpd_12m": 60,
    }  # fmt: skip
    declined = decide(rule_set, clean_file(**weak), TODAY)
    assert declined["score"] < 40 and declined["lane"] == "decline"
    referred = decide(
        rule_set, clean_file(**weak, data_gaps=["land records"], data_gap_count=1), TODAY
    )
    assert referred["lane"] == "amber", "a file with a gap goes to a person, never to a decline"


def test_changing_the_rule_set_changes_the_decision_with_no_code_change(rule_set):
    assert decide(rule_set, clean_file(), TODAY)["lane"] == "green"
    rule_set["params"]["collateral_free_cap"] = 50_000
    stricter = decide(rule_set, clean_file(), TODAY)
    assert stricter["lane"] == "amber"
    assert "ABOVE_COLLATERAL_FREE_CAP" in {reason["code"] for reason in stricter["reasons"]}


def test_every_rule_checked_is_in_the_trace(rule_set):
    trace = decide(rule_set, clean_file(), TODAY)["rule_trace"]
    assert len(trace) == len(rule_set["hard_stops"]) + len(rule_set["referrals"])
    assert not any(rule["triggered"] for rule in trace)


def test_the_condition_language():
    params = {"cap": 10}
    facts = {"a": 5, "b": None, "c": "high"}
    assert holds({"fact": "a", "op": "lt", "param": "cap"}, facts, params)
    assert holds({"fact": "b", "op": "missing"}, facts, params)
    assert holds({"fact": "c", "op": "in", "value": ["high", "medium"]}, facts, params)
    assert holds(
        {
            "all": [
                {"fact": "a", "op": "gte", "value": 5},
                {"fact": "c", "op": "eq", "value": "high"},
            ]
        },
        facts,
        params,
    )  # noqa: E501
    assert holds(
        {"any": [{"fact": "a", "op": "gt", "value": 9}, {"fact": "b", "op": "missing"}]},
        facts,
        params,
    )  # noqa: E501
    assert not holds({"not": {"fact": "a", "op": "eq", "value": 5}}, facts, params)
    # a missing value never satisfies a comparison
    assert not holds({"fact": "b", "op": "lt", "value": 100}, facts, params)


def test_names_are_compared_loosely_but_not_too_loosely():
    assert name_similarity("Ramesh Patel", "RAMESH  PATEL") == 1.0
    assert name_similarity("Ramesh Patel", "Patel Ramesh") >= 0.8
    assert name_similarity("Dinesh Verma", "Kailash Verma") < 0.8
    assert name_similarity("Ramesh Patel", "Sunita Jadhav") < 0.5


def test_rules_read_as_sentences_on_the_rules_page(rule_set):
    params = rule_set["params"]
    land = next(rule for rule in rule_set["referrals"] if rule["id"] == "LAND_NAME_MISMATCH")
    assert describe_condition(land["when"], params) == (
        "land_found is true and land_name_match is below name_match_min (0.8)"
    )
    assert describe_condition(None, params) == "always"
    assert describe_bin({"op": "gte", "value": 750, "points": 25}) == "at least 750"
    assert describe_bin({"op": "missing", "points": 8}) == "no value"
    assert describe_bin({"points": 0}) == "anything else"
