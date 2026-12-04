"""Central KYC records and watchlist screening."""

from __future__ import annotations

from dataclasses import asdict

from agrisim.sot.errors import SotError
from agrisim.world.model import World


class KycRegistry:
    def __init__(self, world: World) -> None:
        self.world = world

    def get_ckyc(self, pan: str) -> dict:
        record = self.world.ckyc.get(pan)
        if record is None:
            raise SotError("KYC-404", "no central KYC record for this PAN", 404)
        return asdict(record)

    def screen(self, name: str, pan: str) -> dict:
        hit = pan in self.world.watchlist
        return {
            "name": name,
            "pan": pan,
            "hit": hit,
            "matched_on": "pan" if hit else None,
            "lists_checked": ["sanctions", "internal-negative-list"],
        }
