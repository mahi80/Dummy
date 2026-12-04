"""Latency and failure injection, so journeys can rehearse a bad day."""

from __future__ import annotations

import json
import os
import random
from dataclasses import asdict, dataclass, replace


@dataclass(frozen=True)
class Fault:
    latency_ms: int = 0
    fail_rate: float = 0.0  # share of calls answered with `status`
    status: int = 503
    fail_next: int = 0  # the next N calls fail, then the service recovers


class FaultPlan:
    """Faults by service ID.

    Keys are exact service IDs ("agri.land.get.v1"), prefixes ending in "*"
    ("agri.*"), or "*" for every service. The most specific key wins.
    """

    def __init__(self, faults: dict[str, Fault] | None = None, seed: int = 0) -> None:
        self.faults = dict(faults or {})
        self._rng = random.Random(seed)

    def lookup(self, service_id: str) -> Fault | None:
        if service_id in self.faults:
            return self.faults[service_id]
        prefixes = [k for k in self.faults if k.endswith("*") and service_id.startswith(k[:-1])]
        return self.faults[max(prefixes, key=len)] if prefixes else None

    def should_fail(self, fault: Fault, key: str | None = None) -> bool:
        """Whether this call fails. `key` is the plan entry the fault came from."""
        if fault.fail_next > 0 and key in self.faults:
            # Count the failure down, so the service comes back by itself.
            self.faults[key] = replace(fault, fail_next=fault.fail_next - 1)
            return True
        return fault.fail_rate > 0 and self._rng.random() < fault.fail_rate

    def match(self, service_id: str) -> tuple[str, Fault] | None:
        """The plan entry that applies to a service, with its key."""
        if service_id in self.faults:
            return service_id, self.faults[service_id]
        prefixes = [k for k in self.faults if k.endswith("*") and service_id.startswith(k[:-1])]
        if not prefixes:
            return None
        key = max(prefixes, key=len)
        return key, self.faults[key]

    def to_dict(self) -> dict[str, dict]:
        return {key: asdict(fault) for key, fault in self.faults.items()}

    def replace(self, plan: dict[str, dict]) -> None:
        """Swap in a new set of faults while the bus is running."""
        self.faults = {key: Fault(**spec) for key, spec in plan.items()}

    @classmethod
    def from_json(cls, text: str, seed: int = 0) -> FaultPlan:
        return cls({key: Fault(**spec) for key, spec in json.loads(text).items()}, seed)

    @classmethod
    def from_env(cls) -> FaultPlan:
        """Read AGRISIM_FAULTS, e.g. '{"agri.*": {"fail_rate": 0.3, "latency_ms": 200}}'."""
        return cls.from_json(os.environ.get("AGRISIM_FAULTS", "{}"))
