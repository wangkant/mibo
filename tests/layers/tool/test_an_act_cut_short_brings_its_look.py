"""An act that ended short brings a look at what its place shows now, which its lines tell the model to plan from (engine/surface.py
act): also where a read was to come last, which alone brings none when the steps went through."""
from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace

import pytest

from mibo.engine import places, surface

LINE = "[not done] the 1 step(s) after it: it did not work; plan them from the look below"


@pytest.mark.parametrize("status, last, looked", [("failed", "read", True), ("refused", "read", True), ("failed", "click", True),
                                                  ("ok", "read", False), ("ok", "click", True)])
def test_the_look_below_is_there_wherever_the_lines_say_to_plan_from_it(monkeypatch, tmp_path, status, last, looked):
    place = SimpleNamespace(id="p1", kind="page", handle=7, title="Shop", where="shop.example", shown=False, tab="")

    async def nothing(*args, **more):
        return ""

    async def here(*args):
        return place

    async def look(*args, after=False):
        # The look an act ends with stands on the reading its last step left.
        assert after
        return "[1] button \"Pay\""

    async def desk(home, op, timeout=90, **fields):
        return {"status": status, "lines": [LINE], "url": "https://shop.example/", "title": "Shop", "noticed": ""}

    async def read(agent, home, place, step, lookups):
        return {"status": "ok", "lines": ["[ok] read: 49 euros"], "url": "https://shop.example/", "title": "Shop", "noticed": ""}
    for name, stands in {"_programs_on": nothing, "_place_of": here, "_desk": desk, "_read_step": read, "_look_page": look,
                         "today": SimpleNamespace(runtime_of=lambda agent: tmp_path / "runtime")}.items():
        monkeypatch.setattr(surface, name, stands)
    monkeypatch.setattr(places, "drop", lambda *args: None)
    lookups = SimpleNamespace(conversation="c", desk_held="", at_work=False, doing=lambda *args: None, took=lambda *args: None, trace=[], unfinished=0,
                              crossing=SimpleNamespace(saw=lambda *args: None), away_since=None, away=lambda: time.monotonic(), away_s=0)
    steps = [{"do": "click", "what": "pay", "ref": 1}, {"do": last, "what": "the total", "ref": 1, "question": "the total?"}]
    told = asyncio.run(surface.act(None, {"steps": steps}, lookups))
    assert ("What it shows now:\n[1] button \"Pay\"" in told) is looked


def test_steps_the_app_left_undone_as_the_page_changed_end_the_call_with_the_look_and_no_read(monkeypatch, tmp_path):
    """The steps went through, but the page changed and the app left the rest undone: the read after them is not made, and the look
    its line says to plan from is there, with the count of every later step it skipped, reads included."""
    place = SimpleNamespace(id="p1", kind="page", handle=7, title="Shop", where="shop.example", shown=False, tab="")
    reads = []

    async def nothing(*args, **more):
        return ""

    async def here(*args):
        return place

    async def look(*args, after=False):
        # The look an act ends with stands on the reading its last step left.
        assert after
        return "[1] button \"Pay\""

    async def desk(home, op, timeout=90, **fields):
        return {"status": "ok", "lines": ["[ok] click", "[not done] the 1 step(s) after it: the page changed; plan them from the look below"],
                "url": "https://shop.example/", "title": "Shop", "noticed": "", "left": 1}

    async def read(agent, home, place, step, lookups):
        reads.append(step)
        return {"status": "ok", "lines": ["[ok] read: 49 euros"], "url": "https://shop.example/", "title": "Shop", "noticed": ""}
    for name, stands in {"_programs_on": nothing, "_place_of": here, "_desk": desk, "_read_step": read, "_look_page": look,
                         "today": SimpleNamespace(runtime_of=lambda agent: tmp_path / "runtime")}.items():
        monkeypatch.setattr(surface, name, stands)
    monkeypatch.setattr(places, "drop", lambda *args: None)
    lookups = SimpleNamespace(conversation="c", desk_held="", at_work=False, doing=lambda *args: None, took=lambda *args: None, trace=[], unfinished=0,
                              crossing=SimpleNamespace(saw=lambda *args: None), away_since=None, away=lambda: time.monotonic(), away_s=0)
    steps = [{"do": "click", "what": "size", "ref": 1}, {"do": "click", "what": "pay", "ref": 1},
             {"do": "read", "what": "the total", "ref": 1, "question": "the total?"}, {"do": "click", "what": "add to cart", "ref": 1}]
    told = asyncio.run(surface.act(None, {"steps": steps}, lookups))
    assert "What it shows now:\n[1] button \"Pay\"" in told and reads == [] and "49 euros" not in told
    assert "[not done] the 2 later step(s) of this act, reads included: plan them from the look below" in told
