"""Opening, running, reviewing and inspecting cases."""

from __future__ import annotations

import logging
import uuid
from typing import Any

from langgraph.types import Command

from agrisim.money import inr
from agrisim.stores.base import (
    INTAKE,
    NEEDS_DOCUMENTS,
    NEEDS_REVIEW,
    OFFER_MADE,
    RUNNING,
    Store,
)

log = logging.getLogger("agrisim.journey")

# Where the graph pauses for a person: step -> (who is waited on, the case status).
PAUSES = {
    "await_documents": ("documents", NEEDS_DOCUMENTS),
    "human_review": ("review", NEEDS_REVIEW),
    "acceptance": ("offer", OFFER_MADE),
}


class ReviewError(ValueError):
    """An answer from a person (underwriter or applicant) that cannot be applied."""


class CaseRunner:
    def __init__(self, graph: Any, store: Store) -> None:
        self.graph = graph
        self.store = store

    @staticmethod
    def _config(case_id: str) -> dict:
        return {"configurable": {"thread_id": case_id}}

    async def open_case(
        self,
        application: dict,
        *,
        persona: str | None = None,
        created_by: str = "demo",
        customer_name: str | None = None,
        district: str | None = None,
    ) -> str:
        """Record a new application. `run` then takes it through the journey.

        The name and district are for display until the KYC step reads them
        from core banking, which is the record that counts.
        """
        case_id = "CASE-" + uuid.uuid4().hex[:8].upper()
        await self.store.create_case(
            {
                "case_id": case_id,
                "created_by": created_by,
                "customer_id": application.get("customer_id"),
                "customer_name": customer_name,
                "district": district,
                "persona": persona,
                "crop": application.get("crop"),
                "acres": float(application["acres"]) if application.get("acres") else None,
                "product": application.get("product", "crop-loan"),
                "requested_amount": float(application["requested_amount"]),
                "status": RUNNING,
                "application": application,
            }
        )
        who = (
            f"customer {application['customer_id']}"
            if application.get("customer_id")
            else f"PAN {application.get('applicant', {}).get('pan', '?')}"
        )
        what = application.get("crop") or application.get("product", "a loan")
        await self.store.audit(
            case_id,
            "case.opened",
            f"Application received: {inr(application['requested_amount'])} for {what}, {who}",
            actor=created_by,
            detail={"application": application, "persona": persona},
        )
        return case_id

    async def open_draft(self, *, created_by: str, customer_name: str | None = None) -> str:
        """Start an application that the applicant is still filling in by chat."""
        case_id = "CASE-" + uuid.uuid4().hex[:8].upper()
        await self.store.create_case(
            {
                "case_id": case_id,
                "created_by": created_by,
                "customer_name": customer_name,
                "status": INTAKE,
                "application": {"draft": {"answers": {}, "uploads": {}}},
            }
        )
        await self.store.audit(
            case_id, "chat.started", "The applicant started a chat", actor=created_by
        )
        return case_id

    async def submit(self, case_id: str, application: dict, *, actor: str) -> None:
        """Turn a finished chat into an application. `run` then takes it through the journey."""
        if not await self.store.move_case(case_id, INTAKE, RUNNING):
            raise ReviewError("This application has already been sent.")
        who = application["applicant"]
        await self.store.update_case(
            case_id,
            customer_name=who["name"],
            district=who.get("district"),
            crop=application.get("crop"),
            acres=float(application["acres"]) if application.get("acres") else None,
            requested_amount=float(application["requested_amount"]),
            product=application["product"],
            application=application,
        )
        await self.store.audit(
            case_id,
            "case.opened",
            f"Application received by chat: {inr(application['requested_amount'])}, "
            f"{application['product']}, PAN {who['pan']}",
            actor=actor,
            detail={"application": application, "persona": None},
        )

    async def _drive(self, case_id: str, graph_input: Any) -> dict:
        """Run the graph until the case rests: finished, or waiting for a person."""
        try:
            await self.graph.ainvoke(graph_input, self._config(case_id))
        except Exception as exc:
            # The case is safe at its last saved step. Say so on the record, so a
            # person can see why it stopped and pick it up from there.
            log.warning("%s stopped on an error: %r", case_id, exc)
            try:
                await self.store.update_case(case_id, status="failed")
                await self.store.audit(
                    case_id,
                    "case.failed",
                    f"The journey stopped on an error: {exc}",
                    actor="journey",
                    detail={"error": repr(exc), "kind": type(exc).__name__},
                )
            except Exception:
                # The database itself is unreachable. The case stays "running" and is
                # marked failed, ready to retry, when the service next starts.
                log.exception("%s: could not record the failure", case_id)
                raise exc from None
        state = await self.state(case_id)
        if state["waiting_on"]:
            # However the case got here, a paused case rests in the matching status.
            resting = next(s for who, s in PAUSES.values() if who == state["waiting_on"])
            await self.store.move_case(case_id, RUNNING, resting)
        return state

    async def run(self, case_id: str) -> dict:
        case = await self.store.get_case(case_id)
        if case is None:
            raise KeyError(case_id)
        start = {"case_id": case_id, "application": case["application"], "status": RUNNING}
        return await self._drive(case_id, start)

    async def retry(self, case_id: str) -> dict:
        """Pick a failed case up from its last completed step."""
        snapshot = await self.graph.aget_state(self._config(case_id))
        if not snapshot.values:
            # It stopped before any step was saved, so there is nothing to resume.
            await self.store.audit(case_id, "case.retried", "Starting the journey again")
            await self.store.update_case(case_id, status=RUNNING)
            return await self.run(case_id)
        if not snapshot.next:
            # The journey itself had finished; only the case record was left behind.
            await self.store.update_case(case_id, status=snapshot.values.get("status", "failed"))
            return await self.state(case_id)
        await self.store.audit(case_id, "case.retried", "Retrying from the last completed step")
        await self.store.update_case(case_id, status=RUNNING)
        return await self._drive(case_id, None)

    async def state(self, case_id: str) -> dict:
        """The case's journey state, plus who it is paused for, if anyone.

        `waiting_on` is "documents", "review", "offer" or None. `waiting` is true
        when the underwriter is the one waited on.
        """
        snapshot = await self.graph.aget_state(self._config(case_id))
        values = dict(snapshot.values)
        values["waiting_on"] = next(
            (who for step, (who, _) in PAUSES.items() if step in snapshot.next), None
        )
        values["waiting"] = values["waiting_on"] == "review"
        return values

    async def _claim(self, case_id: str, who: str, resting: str, problem: str) -> None:
        """Take a paused case for one answer. Only one answer can win."""
        state = await self.state(case_id)
        if state["waiting_on"] != who:
            raise ReviewError(problem)
        if not await self.store.move_case(case_id, resting, RUNNING):
            raise ReviewError("Someone has already answered for this case.")

    async def prepare_documents(
        self, case_id: str, *, supplied: dict[str, str | None], retry: bool = False
    ) -> dict:
        """Claim a case that is waiting for the applicant's documents.

        `supplied` maps each request key to the stored document, or None where
        the applicant sent nothing. `retry` asks for every source to be read again.
        """
        await self._claim(
            case_id, "documents", NEEDS_DOCUMENTS, "This case is not waiting for documents."
        )
        return {"supplied": supplied, "retry": retry}

    async def prepare_offer_answer(self, case_id: str, *, accept: bool) -> dict:
        """Claim a case that is waiting for the applicant to answer the offer."""
        await self._claim(case_id, "offer", OFFER_MADE, "This case has no open offer.")
        return {"accept": accept}

    async def prepare_review(
        self,
        case_id: str,
        *,
        action: str,
        officer: str,
        amount: float | None = None,
        note: str = "",
    ) -> dict:
        """Check an underwriter's decision and claim the case for it.

        Returns the answer to hand to `resume`. Raises `ReviewError` when the
        decision cannot be applied, including when someone else got there first.
        """
        officer, note = officer.strip(), note.strip()
        if action not in ("approve", "reject"):
            raise ReviewError("Choose approve or reject.")
        if not officer:
            raise ReviewError("A review needs the underwriter's identity.")
        state = await self.state(case_id)
        if not state["waiting"]:
            raise ReviewError("This case is not waiting for a review.")
        answer: dict[str, Any] = {"action": action, "officer": officer, "note": note}

        if action == "reject":
            if not note:
                raise ReviewError("Say why you are rejecting, so the reason is on record.")
        else:
            decision = state["decision"]
            proposed = (decision["offer"] or {}).get("amount")
            approved = float(amount) if amount else proposed
            if not approved or approved <= 0:
                raise ReviewError("Enter the amount to approve.")
            requested = float(state["application"]["requested_amount"])
            if approved > requested:
                raise ReviewError(f"The amount cannot exceed the {inr(requested)} asked for.")
            limit = decision["limit"]
            if limit and approved > limit["eligible"]:
                raise ReviewError(
                    f"The amount cannot exceed the eligible limit of {inr(limit['eligible'])}."
                )
            if not limit and not note:
                raise ReviewError(
                    "No limit could be worked out for this case. Add a note saying what the "
                    "amount is based on."
                )
            answer["amount"] = approved

        # Only one answer can win: the status moves away from "needs review" exactly once.
        if not await self.store.move_case(case_id, NEEDS_REVIEW, RUNNING):
            raise ReviewError("Someone else has already decided this case.")
        return answer

    async def resume(self, case_id: str, answer: dict) -> dict:
        """Let a paused case run on with the answer one of the `prepare_` calls returned."""
        return await self._drive(case_id, Command(resume=answer))

    async def review(self, case_id: str, **decision: Any) -> dict:
        """Check a decision, apply it and run the case to its next rest."""
        return await self.resume(case_id, await self.prepare_review(case_id, **decision))

    async def waiting_cases(self) -> list[dict]:
        return [c for c in await self.store.list_cases() if c["status"] == NEEDS_REVIEW]
