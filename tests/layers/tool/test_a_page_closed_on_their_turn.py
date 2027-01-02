"""A page the person closed on their turn (pagehands hand_over) ends no task: the act says it is closed and goes on with a look at
the page they have in front now (engine/surface.py act). One closed any other way brings no look in its place."""
from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace

import pytest

from mibo.engine import places, surface


@pytest.mark.parametrize("theirs", [True, False])
def test_the_task_goes_on_from_the_page_in_front_of_them(monkeypatch, tmp_path, theirs):
    place, looked, asked = SimpleNamespace(id="p2", kind="page", handle=7, title="Sign in", where="github.com", shown=True, tab="t2"), [], []

    async def nothing(*args, **more):
        return ""

    async def here(*args):
        return place

    async def look(agent, home, front, args, lookups):
        looked.append(front)
        return f"Place {front.id} · page · https://shop.example/"

    async def desk(home, op, timeout=90, **fields):
        asked.append(op)
        if op == "page_front":
            return {"status": "ok", "hwnd": 7, "url": "https://shop.example/", "title": "Shop", "tab": "t1"}
        return {"status": "gone", "lines": ["[gone] their turn is over: they closed the page"], "url": "https://github.com/login", "title": "Sign in",
                "noticed": "", "theirs": theirs}
    for name, stands in {"_programs_on": nothing, "_place_of": here, "_desk": desk, "_look_page": look,
                         "today": SimpleNamespace(runtime_of=lambda agent: tmp_path / "runtime")}.items():
        monkeypatch.setattr(surface, name, stands)
    lookups = SimpleNamespace(conversation="their-turn", desk_held="", at_work=False, doing=lambda *args: None, took=lambda *args: None, trace=[],
                              unfinished=0, crossing=SimpleNamespace(saw=lambda *args: None), away_since=None, away=lambda: time.monotonic(), away_s=0)
    told = asyncio.run(surface.act(None, {"steps": [{"do": "hand_over", "what": "Sign in to GitHub"}]}, lookups))
    assert surface.GONE.format(id="p2") in told and lookups.desk_held == ""
    if theirs:
        (front,) = looked
        assert (front.handle, front.tab, front.where) == (7, "t1", "shop.example") and told.endswith(f"In front of them now:\nPlace {front.id} · page · https://shop.example/")
    else:
        assert looked == [] and "page_front" not in asked
    places.drop("their-turn", "p1")
