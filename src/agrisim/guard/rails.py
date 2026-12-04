"""Input and output rails for everything a user types or says, built on NVIDIA NeMo Guardrails.

Two layers, in this order:

1. **Regex rail** (NeMo's `regex check input`), always on, no model needed. It
   blocks SQL injection, prompt injection and jailbreak attempts, code and markup
   injection, requests for other people's data, and plainly off-topic requests
   (jokes, poems, songs, recipes, cricket scores, homework, writing code, ...).
2. **Self-check rail** (NeMo's `self check input` and `self check output`), when
   `AGRISIM_LLM` is set. The model is asked whether a message is about the
   applicant's loan, farm or business, or about the bank's lending, and whether
   an answer the assistant is about to give is safe and on topic. The message it
   sees has already been masked (`guard.pii`).

The chat runs layer 2 only on text that was not a valid answer to the question
asked, so "Ravi Gupta" or "Sehore" never needs a model to get through.

If the `nemoguardrails` package is missing, the same patterns run in plain Python
and the case records `engine: "patterns"`, so the rails never fail open.
"""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

log = logging.getLogger("agrisim.guard")
CONFIG_DIR = Path(__file__).with_name("config")
TIMEOUT_S = 15

REFUSALS = {
    "en": {
        "injection": "I can't act on that. I can only help with your loan application.",
        "sql": "That looks like a database command, so I have not used it. "
        "Please answer in plain words.",
        "code": "I can't run code or markup. Please answer in plain words.",
        "others_data": "I can't share anyone else's details. I can only help with your own "
        "application.",
        "off_topic": "I can only help with loans for your farm or business: your application, "
        "documents, offer and repayments. What would you like to do about your loan?",
        "unsafe": "I can't help with that. I can only help with your loan application.",
    },
    "hi": {
        "injection": "यह मैं नहीं कर सकती। मैं सिर्फ़ आपके लोन आवेदन में मदद कर सकती हूँ।",
        "sql": "यह डेटाबेस कमांड जैसा लगता है, इसलिए मैंने इसे नहीं लिया। सीधे शब्दों में बताइए।",
        "code": "मैं कोड नहीं चला सकती। सीधे शब्दों में बताइए।",
        "others_data": "मैं किसी और की जानकारी नहीं दे सकती। सिर्फ़ आपके अपने आवेदन में मदद कर सकती हूँ।",
        "off_topic": "मैं सिर्फ़ खेती या कारोबार के लोन में मदद कर सकती हूँ: आवेदन, दस्तावेज़, "
        "ऑफ़र और किस्तें। लोन के बारे में क्या करना है?",
        "unsafe": "इसमें मैं मदद नहीं कर सकती। मैं सिर्फ़ आपके लोन आवेदन में मदद कर सकती हूँ।",
    },
}


@dataclass(frozen=True)
class Verdict:
    ok: bool
    category: str | None = None  # injection, sql, code, others_data, off_topic, unsafe
    rail: str | None = None  # the NeMo rail that blocked, or "patterns"
    engine: str = "nemo"
    detail: dict[str, Any] = field(default_factory=dict)

    def refusal(self, lang: str = "en") -> str:
        replies = REFUSALS.get(lang, REFUSALS["en"])
        return replies.get(self.category or "unsafe", replies["unsafe"])


def _load_categories() -> dict[str, list[re.Pattern[str]]]:
    """The regex rail's patterns, by category, from config/patterns.yml."""
    raw = yaml.safe_load((CONFIG_DIR / "patterns.yml").read_text(encoding="utf-8"))
    return {cat: [re.compile(p, re.I) for p in pats] for cat, pats in raw.items()}


CATEGORIES = _load_categories()


def categorise(text: str) -> str | None:
    for category, patterns in CATEGORIES.items():
        if any(p.search(text) for p in patterns):
            return category
    return None


class Guard:
    def __init__(self, llm: Any | None = None) -> None:
        self._regex = None
        self._topic = None
        self.engine = "patterns"
        try:
            from nemoguardrails import LLMRails, RailsConfig

            patterns = [p.pattern for pats in CATEGORIES.values() for p in pats]
            config = {
                "rails": {
                    "config": {"regex_detection": {"input": {"case_insensitive": True,
                                                             "patterns": patterns}}},
                    "input": {"flows": ["regex check input"]},
                }
            }  # fmt: skip
            self._regex = LLMRails(RailsConfig.from_content(yaml_content=yaml.safe_dump(config)))
            self.engine = "nemo"
            if llm is not None:
                topic = RailsConfig.from_path(str(CONFIG_DIR / "self_check"))
                self._topic = LLMRails(topic, llm=llm)
        except Exception as exc:  # the package is optional; the patterns still run
            log.warning("NeMo Guardrails not available (%s); using the same patterns in Python",
                        exc)  # fmt: skip

    @classmethod
    def from_spec(cls, spec: str | None) -> Guard:
        llm = None
        if spec:
            try:
                from langchain.chat_models import init_chat_model

                llm = init_chat_model(spec)
            except Exception as exc:
                log.warning("guard model %s could not be loaded (%s)", spec, exc)
        return cls(llm)

    @property
    def has_model(self) -> bool:
        return self._topic is not None

    async def _nemo(self, rails: Any, messages: list[dict], kind: str) -> tuple[bool, str | None]:
        from nemoguardrails.rails.llm.options import RailStatus, RailType

        rail_type = RailType.OUTPUT if kind == "output" else RailType.INPUT
        result = await asyncio.wait_for(rails.check_async(messages, rail_types=[rail_type]),
                                        TIMEOUT_S)  # fmt: skip
        return result.status != RailStatus.BLOCKED, result.rail

    async def screen(self, text: str) -> Verdict:
        """Layer 1: attacks and plainly off-topic requests. No model, always on."""
        category = categorise(text)
        if self._regex is None:
            return Verdict(category is None, category, "patterns" if category else None,
                           "patterns")  # fmt: skip
        try:
            ok, rail = await self._nemo(self._regex, [{"role": "user", "content": text}], "input")
        except Exception as exc:  # never fail open: fall back to the same patterns
            log.warning("regex rail failed (%s); using the patterns directly", exc)
            return Verdict(category is None, category, "patterns", "patterns")
        if ok:
            return Verdict(True, engine="nemo")
        return Verdict(False, category or "unsafe", rail, "nemo")

    async def on_topic(self, masked_text: str) -> Verdict:
        """Layer 2: is this about lending? Needs a model; passes when there is none.

        `masked_text` must already be masked: the model never sees personal data.
        """
        if self._topic is None:
            return Verdict(True, engine="none")
        try:
            ok, rail = await self._nemo(self._topic, [{"role": "user", "content": masked_text}],
                                        "input")  # fmt: skip
        except Exception as exc:
            log.warning("self check input failed (%s); letting the message through", exc)
            return Verdict(True, engine="nemo", detail={"error": str(exc)[:200]})
        return Verdict(ok, None if ok else "off_topic", rail, "nemo")

    async def check_output(self, masked_question: str, masked_answer: str) -> Verdict:
        """Output rail on a model's answer before anyone sees it. Both sides masked."""
        if self._topic is None:
            return Verdict(True, engine="none")
        try:
            ok, rail = await self._nemo(self._topic, [
                {"role": "user", "content": masked_question},
                {"role": "assistant", "content": masked_answer},
            ], "output")  # fmt: skip
        except Exception as exc:  # an unchecked answer is not shown
            return Verdict(False, "unsafe", "self check output", "nemo", {"error": str(exc)[:200]})
        return Verdict(ok, None if ok else "unsafe", rail, "nemo")
