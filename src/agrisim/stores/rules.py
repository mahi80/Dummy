"""Where decision rules live.

MongoDB is the rule store: one document per rule-set version, and the engine uses
the highest active version for a product. Without a MongoDB URL the bundled JSON
files are served read-only, which is enough for unit tests and the no-setup demo.
"""

from __future__ import annotations

import asyncio
from typing import Any, Protocol

from agrisim.rules import bundled_rule_sets


class RuleStore(Protocol):
    backend: str

    async def active(self, product: str) -> dict: ...
    async def versions(self, product: str) -> list[dict]: ...
    async def products(self) -> list[dict]: ...
    async def ping(self) -> str: ...


class NoActiveRuleSet(LookupError):
    pass


class FileRuleStore:
    backend = "bundled files"

    def __init__(self) -> None:
        self._sets = bundled_rule_sets()

    async def versions(self, product: str) -> list[dict]:
        sets = [rs for rs in self._sets if rs["product"] == product]
        return sorted(sets, key=lambda rs: rs["version"], reverse=True)

    async def active(self, product: str) -> dict:
        for rule_set in await self.versions(product):
            if rule_set["status"] == "active":
                return rule_set
        raise NoActiveRuleSet(product)

    async def products(self) -> list[dict]:
        """The active rule set of every product: the product catalogue."""
        found: dict[str, dict] = {}
        for rule_set in sorted(self._sets, key=lambda rs: rs["version"], reverse=True):
            if rule_set["status"] == "active":
                found.setdefault(rule_set["product"], rule_set)
        return sorted(found.values(), key=lambda rs: rs["product"])

    async def ping(self) -> str:
        return "Bundled rule files, read-only (no MongoDB URL set)"


class MongoRuleStore:
    """Rule sets in the `rule_sets` collection. Takes any pymongo-compatible client."""

    backend = "mongodb"

    def __init__(self, client: Any, database: str = "agrisim") -> None:
        self._client = client
        self._sets = client[database]["rule_sets"]

    async def seed(self) -> int:
        """Insert bundled rule sets that the collection does not have yet."""

        def run() -> int:
            added = 0
            for rule_set in bundled_rule_sets():
                if self._sets.count_documents({"_id": rule_set["_id"]}) == 0:
                    self._sets.insert_one(rule_set)
                    added += 1
            return added

        return await asyncio.to_thread(run)

    async def versions(self, product: str) -> list[dict]:
        def run() -> list[dict]:
            return list(self._sets.find({"product": product}).sort("version", -1))

        return await asyncio.to_thread(run)

    async def active(self, product: str) -> dict:
        def run() -> dict | None:
            return self._sets.find_one(
                {"product": product, "status": "active"}, sort=[("version", -1)]
            )

        rule_set = await asyncio.to_thread(run)
        if rule_set is None:
            raise NoActiveRuleSet(product)
        return rule_set

    async def products(self) -> list[dict]:
        """The active rule set of every product: the product catalogue."""

        def run() -> list[dict]:
            found: dict[str, dict] = {}
            for rule_set in self._sets.find({"status": "active"}).sort("version", -1):
                found.setdefault(rule_set["product"], rule_set)
            return sorted(found.values(), key=lambda rs: rs["product"])

        return await asyncio.to_thread(run)

    async def ping(self) -> str:
        def run() -> str:
            version = self._client.server_info().get("version", "?")
            count = self._sets.count_documents({})
            return f"MongoDB {version}, {count} rule sets in collection {self._sets.full_name}"

        return await asyncio.to_thread(run)
