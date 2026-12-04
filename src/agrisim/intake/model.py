"""The optional language model behind the applicant chat.

Two jobs, both checked: pick answers out of a free-text message (each value is
then validated like a typed answer), and word the assistant's next message more
naturally (refused if it adds any number the plain text did not have). If no
model is set, or a call fails or is slow, the scripted wording is used.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from typing import Any

from agrisim.guard.pii import Vault, vault_for
from agrisim.journey.memo import unsupported_numbers

log = logging.getLogger("agrisim.intake")
TIMEOUT_S = 20
PAUSE_AFTER, PAUSE_S = 3, 300  # after 3 failures in a row, use the scripted chat for 5 minutes

_EXTRACT = """You read one message from a loan applicant in India and pick out answers.
Fields still to fill (key, question, allowed values if any):
{fields}

Recent conversation:
{history}

Applicant's message: {text}

Reply with one JSON object mapping field keys to values, using only keys listed
above and only values the applicant actually stated. Amounts in rupees as plain
numbers (1 lakh = 100000). For a field with allowed values, use one of them
exactly. If nothing applies, reply {{}}. JSON only, no other text."""

_PHRASE = """You are a friendly bank loan assistant chatting with an applicant in India.
Rewrite the message below so it reads naturally and warmly, in at most three short
sentences, in simple English. Keep every fact and every question; add no new facts,
numbers, promises or advice; never say the loan is approved.

Message: {message}"""


def _json_object(text: str) -> dict:
    match = re.search(r"\{.*\}", text, re.S)
    if not match:
        return {}
    try:
        value = json.loads(match.group())
    except json.JSONDecodeError:
        return {}
    return value if isinstance(value, dict) else {}


class IntakeModel:
    def __init__(self, model: Any) -> None:
        self._model = model
        self.last_masked: Vault | None = None  # the last call's vault, for tests
        self._failures = 0
        self._paused_until = 0.0

    @classmethod
    def from_spec(cls, spec: str | None) -> IntakeModel | None:
        if not spec:
            return None
        try:
            from langchain.chat_models import init_chat_model

            return cls(init_chat_model(spec))
        except Exception as exc:  # a missing provider package or API key
            log.warning("chat model %s could not be loaded (%s); using the scripted chat", spec,
                        exc)  # fmt: skip
            return None

    async def _ask(self, prompt: str) -> str | None:
        if time.monotonic() < self._paused_until:
            return None
        try:
            reply = await asyncio.wait_for(self._model.ainvoke(prompt), TIMEOUT_S)
        except Exception as exc:
            self._failures += 1
            log.warning("chat model call failed (%s in a row): %s", self._failures, exc)
            if self._failures >= PAUSE_AFTER:
                self._paused_until = time.monotonic() + PAUSE_S
                self._failures = 0
                log.warning("chat model paused for %s s; the scripted chat carries on", PAUSE_S)
            return None
        self._failures = 0
        content = reply.content if hasattr(reply, "content") else reply
        if isinstance(content, list):  # content blocks
            content = "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in content)
        return str(content)

    async def extract(
        self,
        fields: list[dict],
        text: str,
        history: list[tuple[str, str]],
        known: dict | None = None,
    ) -> dict[str, Any]:
        """Answers found in free text. The model sees the text with personal data masked;
        the values it returns are unmasked here."""
        if not fields:
            return {}
        vault = vault_for(known)
        text = vault.mask(text)
        history = [(who, vault.mask(said)) for who, said in history]
        listing = "\n".join(
            f"- {f['key']}: {f['ask']}" + (f" Allowed: {', '.join(f['options'])}" if f["options"]
                                            else "")
            for f in fields
        )  # fmt: skip
        recent = "\n".join(f"{who}: {said}" for who, said in history[-6:]) or "(none)"
        reply = await self._ask(_EXTRACT.format(fields=listing, history=recent, text=text[:500]))
        found = vault.unmask(_json_object(reply or ""))
        self.last_masked = vault
        allowed = {f["key"] for f in fields}
        return {k: v for k, v in found.items() if k in allowed and v not in (None, "")}

    async def phrase(self, message: str, known: dict | None = None) -> str:
        vault = vault_for(known)
        masked = vault.mask(message)
        reply = await self._ask(_PHRASE.format(message=masked))
        if not reply or len(reply) > 800:
            return message
        reply = reply.strip().strip('"')
        # Anything numeric the plain text did not say is a reason to keep the plain text.
        if unsupported_numbers(reply, masked):
            return message
        self.last_masked = vault
        return vault.unmask(reply)
