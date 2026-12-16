"""Keeping finds for the person is theirs to turn on (Settings › Recommendations, POST /api/foryou): off, as on a
new install, a round keeps nothing and the character's judgement of what the sources brought is not asked of
their model; turned on, what is already found is gone through at once, in one call that reads the finds against
what is on record of them, and the count rides on the poll the app and the pet already make (GET /api/home)."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime

import pytest
from harness.clock import Clock
from harness.finds import Shelf
from harness.model import say, text

from mibo.app import welcome
from mibo.feed import foryou, profile
from mibo.feed.sources import judge

FOOD = "Cooking the dish at home: the recipe, the kitchen tools, the chef's notes on cooking it."


@pytest.fixture
def shelf(app, monkeypatch):
    """The app past its first run at noon today (the character judges in waking hours), with the shelf of its
    home."""
    clock = Clock(monkeypatch, int(datetime.now().replace(hour=12, minute=0, second=0, microsecond=0).timestamp()))
    welcome.save_app_settings(app.workspace.desktop, toured=True)
    return Shelf(app.home / "runtime", clock, monkeypatch)


def test_nothing_is_kept_while_off_and_turning_it_on_goes_through_what_is_found(app, shelf):
    shelf.add("Braised pork: a recipe for the slow cooker", site="kitchen.example", text=FOOD)
    profile.like(shelf.runtime, "food", shelf.clock.now)
    assert app.get("/api/foryou").json() == {"on": False, "count": 0}
    # Something new came in: off, no round goes through it.
    assert app.post("/api/look/toured").status_code == 200
    assert not (shelf.runtime / foryou.FILE).exists() and app.get("/api/home").json()["foryou"] == 0
    assert app.model.asked("keep") == []
    app.model.script(text(json.dumps({"finds": [{"n": 1, "entry": "L1", "words": "food"}]})), purpose="keep")
    assert app.post("/api/foryou", {"on": True}).json() == {"on": True, "count": 1}
    assert app.get("/api/home").json()["foryou"] == 1
    assert len(app.model.asked("keep")) == 1 and app.model.asked() == []
    assert app.post("/api/foryou", {"on": "yes"}).status_code == 400
    assert app.post("/api/foryou", {"on": False}).json() == {"on": False, "count": 0}
    assert app.get("/api/home").json()["foryou"] == 0


def test_the_characters_judgement_is_asked_of_the_model_only_while_finds_are_kept(app, shelf):
    for n in range(judge.JUDGE_MIN):
        shelf.add(f"Harbour notes {n}", site=f"harbour{n}.example", text="Boats came and went.")
    judged = lambda: [item.judged for item in shelf.library.items()]  # noqa: E731
    app.model.script(say("[]"), say("[]"), say("[]"))
    asyncio.run(judge.judge(shelf.runtime, app.home, shelf.clock.now))
    assert not any(judged())
    welcome.save_app_settings(app.workspace.desktop, **{foryou.SWITCH: True})
    asyncio.run(judge.judge(shelf.runtime, app.home, shelf.clock.now))
    assert all(judged())


def test_a_judgement_that_brought_no_answer_marks_nothing_and_does_not_count_for_the_day(app, shelf):
    for n in range(judge.JUDGE_MIN):
        shelf.add(f"Harbour notes {n}", site=f"harbour{n}.example", text="Boats came and went.")
    welcome.save_app_settings(app.workspace.desktop, **{foryou.SWITCH: True})
    app.model.script(say(""), say(""), say(""))
    assert asyncio.run(judge.judge(shelf.runtime, app.home, shelf.clock.now)) == 0
    assert not any(item.judged for item in shelf.library.items())
    spent = judge._judged(judge._calls(shelf.runtime))
    # The time is kept, so the next try waits its gap; the day's count is given back.
    assert spent["today"] == 0 and spent["at"] == shelf.clock.now
