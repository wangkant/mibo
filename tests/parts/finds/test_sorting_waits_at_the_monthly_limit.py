"""At the monthly limit no model call is made that nobody asked for, the sorting of recommendations among them
(profile.ask): what it would have read stays unread, and is read once the limit is lifted. A sentence for a find they
asked for is still written."""
from __future__ import annotations

import asyncio
import json
import time

import pytest
from harness.finds import NOW
from harness.model import say, text

from mibo.app import welcome
from mibo.feed import foryou, labels, profile
from mibo.feed import reactions as feed
from mibo.feed.sources import judge
from mibo.model import spend, usage


@pytest.fixture
def shelf(noon_shelf, model, monkeypatch):
    """A home that keeps finds, with the scripted model, a like of theirs, and 5,000 tokens used of a limit of 1,000."""
    values = {"LLM_API_KEY": "key", "LLM_BASE_URL": model.url, "LLM_MODEL": "stand-in", "AGENT_LANG": "en",
              "MEMORY_FILE": str(noon_shelf.runtime / "memory.json")}
    monkeypatch.setattr(profile, "values_of", lambda home: values)
    welcome.save_app_settings(noon_shelf.runtime / "desktop", keep_finds=True)
    book = usage.UsageBook(noon_shelf.runtime / usage.USAGE_FILE)
    book.add("stand-in", {"prompt_tokens": 4_000, "completion_tokens": 1_000}, NOW, "reply")
    book.flush(NOW)
    spend.set_limit(noon_shelf.runtime, {"kind": "tokens", "value": 1_000})
    noon_shelf.values = values
    return noon_shelf


def _sorted(shelf) -> None:
    """What follows a round of the sources: what came in is filed, judged and read for what to keep."""
    home = shelf.runtime.parent

    async def run() -> None:
        await labels.label(shelf.runtime, home, NOW)
        await judge.judge(shelf.runtime, home, NOW)
        await profile.rewrite(shelf.runtime, home, NOW)
        await foryou.look(shelf.runtime, home, shelf.values, NOW, "en")
    asyncio.run(run())


def test_at_the_limit_nothing_is_sorted_and_all_of_it_is_once_the_limit_is_lifted(shelf, model):
    for n in range(judge.JUDGE_MIN + 4):
        shelf.add(f"Sourdough notes, part {n}", source=f"src{n}")
    profile.like(shelf.runtime, "sourdough", NOW)
    _sorted(shelf)
    assert model.requests == [] and profile.calls(shelf.runtime) == {}
    assert not any(item.labelled or item.judged for item in shelf.library.items())
    spend.set_limit(shelf.runtime, None)
    model.script(text(json.dumps({"things": [], "words": []})), purpose="label")
    model.script(text(json.dumps({"finds": []})), purpose="keep")
    # The judgement and the rewrite of the profile are known by no constant of their own.
    model.script(text(json.dumps({"items": []})), text(json.dumps({"owner": "", "character_learned": ""})))
    asyncio.run(labels.label(shelf.runtime, shelf.runtime.parent, NOW + labels.LABEL_GAP_S))
    asyncio.run(judge.judge(shelf.runtime, shelf.runtime.parent, NOW))
    asyncio.run(profile.rewrite(shelf.runtime, shelf.runtime.parent, NOW))
    asyncio.run(foryou.look(shelf.runtime, shelf.runtime.parent, shelf.values, NOW, "en"))
    assert len(model.asked("label")) == len(model.asked("keep")) == 1 and len(model.asked("reply")) == 2
    used = usage.load(shelf.runtime / usage.PAGE_USAGE_FILE)
    (row,) = [models["stand-in"] for models in used.values()]
    assert row["purposes"] == {"sorting": 4}
    # The page shows it as spent on recommendations.
    assert "recommend" in [group["group"] for group in spend.month_view(shelf.runtime, now=time.time())["month"]["by"]]


def test_what_they_asked_for_is_still_written_at_the_limit(shelf, model):
    model.script(say("{}"))
    asyncio.run(profile.ask(shelf.runtime, shelf.runtime.parent, shelf.values, "say", "s", "u", max_tokens=10, now=NOW))
    assert len(model.asked()) == 1 and feed.events(shelf.runtime) == []
