"""The chat's pages are tabs of one window (desk/panel.py): each is a place of its own, the model is told that a page opened beside
the others is a tab of that window, and every call on a place names its tab, which the app brings in front first
(engine/surface.py, engine/places.py). A page whose tab stood behind the one shown to the person, opened anew in a window of its own,
is that place from then on."""
from __future__ import annotations

import json
import re
import sys
from types import SimpleNamespace

import pytest
from harness.model import call, say

from mibo.engine import places, surface

if sys.platform != "win32":
    pytest.skip("pages of their browser are worked on Windows only", allow_module_level=True)

SHOP, NEWS = "https://shop.example.com/", "https://news.example.com/"
ASKED = f"Compare {SHOP} with {NEWS}"


@pytest.fixture
def page(monkeypatch):
    """The app's side: the first page opens a window, the next a tab of it."""
    state = SimpleNamespace(ops=[], moves=False)

    async def desk(home, op, timeout=90, **fields):
        state.ops.append((op, fields))
        if op == "heard":
            return {"status": "ok", "words": []}
        if op == "page_act" and state.moves:
            return {"status": "failed", "lines": ["[moved] opened anew in a window of its own"], "moved": True, "hwnd": 9, "tab": "n1",
                    "url": SHOP, "title": "Page", "texts": []}
        tabs = [one for one, _ in state.ops].count("page_open")
        tab = fields.get("tab") or f"t{tabs}"
        return {"status": "ok", "hwnd": 7, "tab": tab, "joined": op == "page_open" and tabs > 1, "url": fields.get("url") or SHOP,
                "title": "Page", "state": f"the page of {tab}", "lines": ["[ok]"]}
    monkeypatch.setattr(surface, "WORKS_PAGES", True)
    monkeypatch.setattr(surface, "_desk", desk)
    monkeypatch.setattr(surface.turnon, "off", lambda home: ())
    monkeypatch.setattr(surface.resolve, "find", lambda home, name, *more: SimpleNamespace(kind="page", target=name, title=name))
    return state


def _said(request) -> str:
    return json.dumps(request.body["messages"], ensure_ascii=False) if hasattr(request, "body") else json.dumps(request, ensure_ascii=False, default=str)


def test_a_second_page_is_a_tab_of_the_first_ones_window_and_each_place_names_its_tab(turn, page):
    done = turn(ASKED, [call("open", name=SHOP)], [call("open", name=NEWS)], [call("look", place="p1")], say("Done."))
    told = {line for request in done.requests for line in re.findall(r"Opened [^\\]*", _said(request))}
    assert {f"Opened {SHOP} as place p1 in a window of your own in their browser, behind what they are in.",
            f"Opened {NEWS} as place p2 in a new tab of your window that holds p1 in their browser, behind what they are in."} == told
    looked = [fields for op, fields in page.ops if op == "page_look"]
    assert [(one["hwnd"], one["tab"]) for one in looked] == [(7, "t1")] and "the page of t1" in _said(done.requests[-1])


def test_a_place_is_one_tab_and_the_same_window_holds_several():
    chat = "tabs:places"
    try:
        one = places.add(chat, "page", 7, "Shop", tab="t1")
        two = places.add(chat, "page", 7, "News", tab="t2")
        assert one.id != two.id and places.add(chat, "page", 7, "Shop again", tab="t1") is one
        assert places.add(chat, "page", 7, "Their page in front") not in (one, two)
    finally:
        for place in places.all_of(chat):
            places.drop(chat, place.id)


def test_a_page_opened_anew_in_a_window_of_its_own_is_its_place_from_then_on(turn, page):
    page.moves = True
    turn(ASKED, [call("open", name=SHOP)], [call("open", name=NEWS)],
         [call("act", place="p1", steps=[{"do": "click", "what": "Book", "ref": 3}])], [call("look", place="p1")], say("Done."))
    acted = next(n for n, (op, _fields) in enumerate(page.ops) if op == "page_act")
    assert (page.ops[acted][1]["hwnd"], page.ops[acted][1]["tab"]) == (7, "t1")
    looked = [(fields["hwnd"], fields["tab"]) for op, fields in page.ops[acted:] if op == "page_look"]
    assert looked == [(9, "n1"), (9, "n1")], "what it shows after the act, and the next look"
