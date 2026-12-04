"""Loan applications: the scripted ones for the personas, and random ones for volume runs."""

from __future__ import annotations

import random
from typing import Any

from agrisim.world.model import World

ALL_CONSENTS = {
    "bank_data": True,
    "ckyc": True,
    "bureau": True,
    "land_records": True,
    "crop_registry": True,
}

# Persona -> (requested amount in rupees, crop, acres claimed).
_PERSONA_REQUESTS: dict[str, tuple[int, str, float]] = {
    "green": (100_000, "wheat", 4.0),
    "amber-ticket": (350_000, "onion", 6.0),
    "amber-thin-file": (60_000, "wheat", 2.5),
    "amber-land-name": (120_000, "wheat", 5.0),
    "decline-watchlist": (70_000, "wheat", 3.0),
    "decline-write-off": (150_000, "onion", 4.0),
    "rail-down": (55_000, "gram", 3.0),
    "amber-kyc-due": (80_000, "wheat", 3.0),
    "green-capped": (120_000, "wheat", 3.0),
}


def make_application(
    customer_id: str, requested_amount: int, crop: str, acres: float, **extra: Any
) -> dict[str, Any]:
    return {
        "customer_id": customer_id,
        "product": "crop-loan",
        "season": "rabi",
        "crop": crop,
        "acres": acres,
        "requested_amount": requested_amount,
        "purpose": "crop cultivation",
        "channel": "assisted-app",
        "consents": dict(ALL_CONSENTS),
        "accepts_offer": True,
    } | extra


def persona_applications(world: World) -> dict[str, dict[str, Any]]:
    """One scripted application per persona, keyed by persona name."""
    return {
        persona: make_application(world.personas[persona], amount, crop, acres)
        for persona, (amount, crop, acres) in _PERSONA_REQUESTS.items()
    }


def random_application(world: World, customer_id: str, rng: random.Random) -> dict[str, Any]:
    """A plausible application for any customer: what they sowed, at a rounded ask."""
    customer = world.customers[customer_id]
    sown = world.crops.get(customer.farmer_id or "", [])
    crop = sown[0].crop if sown else "wheat"
    land = world.land.get(customer.farmer_id or "")
    acres = sum(p.area_acres for p in land.parcels) if land else round(rng.uniform(1, 5), 1)
    per_acre = world.scale_of_finance[(customer.state, customer.district, crop)]
    ask = per_acre * acres * rng.uniform(0.6, 1.5)
    return make_application(customer_id, int(round(ask, -3)) or 10_000, crop, acres)
