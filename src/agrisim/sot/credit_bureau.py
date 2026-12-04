"""Credit bureau: one consumer report per PAN, or none for a new-to-credit borrower."""

from __future__ import annotations

from dataclasses import asdict

from agrisim.world.model import World


class CreditBureau:
    def __init__(self, world: World) -> None:
        self.world = world

    def report(self, pan: str) -> dict:
        report = self.world.bureau.get(pan)
        if report is None:
            # Having no credit history is an answer, not an error.
            return {"found": False, "pan": pan, "reason": "no credit history"}
        return {"found": True} | asdict(report)
