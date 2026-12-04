"""The credit memo: built from facts; a model narrative is kept only if it invents no numbers."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest

from agrisim.journey.memo import MemoDrafter, numbers_in, unsupported_numbers
from agrisim.platform import open_platform

pytestmark = pytest.mark.anyio


class FakeModel:
    """Stands in for a LangChain chat model."""

    def __init__(self, reply: str | Exception) -> None:
        self.reply, self.prompts = reply, []

    async def ainvoke(self, prompt: str):
        self.prompts.append(prompt)
        if isinstance(self.reply, Exception):
            raise self.reply
        return SimpleNamespace(text=self.reply)


async def memo_with(settings, model) -> str:
    async with open_platform(settings, memo=MemoDrafter(model)) as platform:
        applications = await platform.sim.persona_applications()
        case_id = await platform.runner.open_case(applications["amber-thin-file"])
        return (await platform.runner.run(case_id))["memo"]


def test_numbers_are_compared_without_their_formatting():
    assert numbers_in("Rs 1,00,000 at 8.5% over 6 months") == {"100000", "8.5", "6"}
    facts = "Asked for ₹60,000. Score 47 of 100."
    assert unsupported_numbers("The ask of 60,000 with a score of 47 is modest.", facts) == set()
    assert unsupported_numbers("Income of 2,40,000 supports it.", facts) == {"240000"}


async def test_without_a_model_the_memo_is_the_fact_sheet(settings):
    memo = await memo_with(settings, None)
    assert memo.startswith("## Credit memo: Mukesh Yadav")
    assert "No credit bureau history" in memo and "CP-5.3" in memo
    assert "Assessment" not in memo


async def test_a_grounded_narrative_is_kept_and_labelled(settings):
    model = FakeModel("A thin file: no bureau history and only 9 months with the bank.")
    memo = await memo_with(settings, model)
    assert "## Assessment (drafted by a language model)" in memo
    assert "only 9 months with the bank" in memo
    assert "Fact sheet:" in model.prompts[0]


async def test_a_narrative_with_an_invented_figure_is_thrown_away(settings):
    memo = await memo_with(
        settings, FakeModel("Household income of 4,80,000 comfortably covers it.")
    )
    assert "Narrative discarded" in memo and "480000" in memo
    assert "comfortably covers" not in memo


async def test_a_model_outage_never_blocks_the_memo(settings):
    memo = await memo_with(settings, FakeModel(RuntimeError("model is down")))
    assert memo.startswith("## Credit memo") and "the language model failed" in memo


def test_no_model_is_loaded_unless_one_is_named():
    assert MemoDrafter.from_spec(None)._model is None
    assert date.today()  # keeps the import honest: memo dates come from the business date
