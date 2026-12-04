"""Decision rules as data, and the engine that evaluates them."""

from __future__ import annotations

import json
from importlib import resources

from agrisim.rules.engine import decide
from agrisim.rules.features import derive_features, name_similarity


def bundled_rule_sets() -> list[dict]:
    """The rule sets shipped with the code. They seed the rule store on first start."""
    package = resources.files("agrisim.rules")
    return [
        json.loads(entry.read_text(encoding="utf-8"))
        for entry in sorted(package.iterdir(), key=lambda e: e.name)
        if entry.name.endswith(".json")
    ]


__all__ = ["bundled_rule_sets", "decide", "derive_features", "name_similarity"]
