"""The state a loan case carries through the graph."""

from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict


def merge(left: dict | None, right: dict | None) -> dict:
    """Reducer for `facts`: steps that run side by side each add their own keys."""
    return {**(left or {}), **(right or {})}


def gaps(left: list[str] | None, right: list[str] | None) -> list[str]:
    """Reducer for `data_gaps`: steps add the sources that did not answer.

    `None` clears the list, for when every source is about to be read again.
    """
    return [] if right is None else [*(left or []), *right]


class CaseState(TypedDict, total=False):
    case_id: str
    application: dict[str, Any]
    status: str
    consent: dict[str, Any]
    facts: Annotated[dict[str, Any], merge]  # raw answers from the systems, by source
    data_gaps: Annotated[list[str], gaps]  # sources that did not answer
    tailoring: dict[str, Any]  # cash-flow pattern, repayment plan and alternatives
    decision: dict[str, Any]  # what the rule engine returned
    policy_refs: list[dict[str, Any]]  # policy clauses behind the reasons
    requests: list[dict[str, Any]]  # documents the applicant was last asked for
    awaiting: bool  # a new request is out, so the graph waits for the applicant
    supplied: dict[str, str | None]  # request key -> document sent, or None if declined
    ask_rounds: int  # how many times the applicant has been asked
    repull: bool  # the applicant asked for their records to be read again
    recheck: bool  # the applicant sent documents the journey can check, so decide again
    memo: str
    review: dict[str, Any]  # the underwriter's answer
    offer: dict[str, Any]  # final terms put to the borrower
    loan: dict[str, Any]
    disbursal: dict[str, Any]
    notice: str  # plain-language message about where the case ended, for staff
    told: str  # what the applicant is told when the loan is declined
    documents: Annotated[list[dict[str, Any]], operator.add]
