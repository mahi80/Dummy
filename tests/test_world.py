"""The synthetic world: reproducible, and carrying the nine scripted customers."""

from dataclasses import asdict

from agrisim.config import BUSINESS_DATE
from agrisim.world import build_world, persona_applications

PERSONAS = {
    "green", "amber-ticket", "amber-thin-file", "amber-land-name", "decline-watchlist",
    "decline-write-off", "rail-down", "amber-kyc-due", "green-capped",
}  # fmt: skip


def test_same_seed_builds_the_same_world():
    first, second = build_world(7, 25), build_world(7, 25)
    assert asdict(first) == asdict(second)
    assert asdict(first) != asdict(build_world(8, 25))


def test_world_has_the_scripted_customers_and_extras():
    world = build_world(7, 25)
    assert set(world.personas) == PERSONAS
    assert len(world.customers) == len(PERSONAS) + 25
    assert world.business_date == BUSINESS_DATE


def test_every_identifier_is_visibly_synthetic():
    world = build_world(7, 25)
    for customer in world.customers.values():
        assert customer.pan.startswith("SIMPAN")
        assert customer.mobile.startswith("+91-00000-")


def test_each_persona_has_an_application_with_full_consent():
    world = build_world(7, 0)
    applications = persona_applications(world)
    assert set(applications) == PERSONAS
    for persona, application in applications.items():
        assert application["customer_id"] == world.personas[persona]
        assert all(application["consents"].values())
