"""Rule sets live in MongoDB. These tests use mongomock, an in-process stand-in for the server."""

from __future__ import annotations

import copy

import mongomock
import pytest

from agrisim.platform import open_platform
from agrisim.rules import bundled_rule_sets
from agrisim.stores import FileRuleStore, MongoRuleStore
from agrisim.stores.rules import NoActiveRuleSet

pytestmark = pytest.mark.anyio


@pytest.fixture
def mongo_rules() -> MongoRuleStore:
    return MongoRuleStore(mongomock.MongoClient(), "agrisim_test")


async def test_seeding_inserts_the_bundled_rules_once(mongo_rules):
    assert await mongo_rules.seed() == len(bundled_rule_sets())
    assert await mongo_rules.seed() == 0
    active = await mongo_rules.active("crop-loan")
    assert active["_id"] == "crop-loan:1" and active["params"]["collateral_free_cap"] == 200_000


async def test_seeding_never_overwrites_a_rule_set_edited_in_the_database(mongo_rules):
    await mongo_rules.seed()
    mongo_rules._sets.update_one({"_id": "crop-loan:1"}, {"$set": {"params.green_score": 70}})
    await mongo_rules.seed()
    assert (await mongo_rules.active("crop-loan"))["params"]["green_score"] == 70


async def test_the_highest_active_version_is_the_one_in_force(mongo_rules):
    await mongo_rules.seed()
    newer = copy.deepcopy(bundled_rule_sets()[0]) | {"_id": "crop-loan:2", "version": 2}
    draft = copy.deepcopy(bundled_rule_sets()[0]) | {
        "_id": "crop-loan:3",
        "version": 3,
        "status": "draft",
    }  # noqa: E501
    mongo_rules._sets.insert_many([newer, draft])
    assert (await mongo_rules.active("crop-loan"))["_id"] == "crop-loan:2"
    assert [v["_id"] for v in await mongo_rules.versions("crop-loan")] == [
        "crop-loan:3", "crop-loan:2", "crop-loan:1",
    ]  # fmt: skip


async def test_a_product_with_no_active_rules_cannot_be_decided(mongo_rules):
    with pytest.raises(NoActiveRuleSet):
        await mongo_rules.active("crop-loan")


async def test_the_file_store_serves_the_bundled_rules():
    rules = FileRuleStore()
    assert (await rules.active("crop-loan"))["_id"] == "crop-loan:1"
    assert "MongoDB" in await rules.ping()


async def test_a_new_rule_version_in_mongo_changes_the_next_decision(settings, mongo_rules):
    """Tighten the collateral-free limit in the database: the next clean file needs a person."""
    await mongo_rules.seed()
    async with open_platform(settings, rules=mongo_rules) as platform:
        applications = await platform.sim.persona_applications()

        first = await platform.runner.open_case(applications["green"])
        await platform.runner.run(first)
        assert (await platform.store.get_case(first))["lane"] == "green"

        stricter = copy.deepcopy(await mongo_rules.active("crop-loan"))
        stricter |= {"_id": "crop-loan:2", "version": 2}
        stricter["params"]["collateral_free_cap"] = 50_000
        mongo_rules._sets.insert_one(stricter)

        second = await platform.runner.open_case(applications["green-capped"])
        state = await platform.runner.run(second)
        assert state["decision"]["rule_set"]["id"] == "crop-loan:2"
        assert (await platform.store.get_case(second))["lane"] == "amber"
