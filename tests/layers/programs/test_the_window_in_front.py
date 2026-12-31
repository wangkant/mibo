"""Only a `program` left out means the window in front (the tool says "Left out for the window in front"); a name
such as "this window" or "当前窗口" is looked for like any other, and when nothing answers to it the result says how
to mean the window in front, so the model learns it from the answer and not from a list of such words. look with no
place reads the page in front, else the program's window in front through the same switch, grants and never lists, else the
place last shown; the switch's question comes only when nothing else answers. The programs on this computer are stand-ins;
nothing is started."""
from __future__ import annotations

import asyncio
import sys
from types import SimpleNamespace

import pytest
from harness.model import call, say

if sys.platform != "win32":
    pytest.skip("the app operates other programs on Windows only", allow_module_level=True)

from mibo.desk import names
from mibo.desk.panel import STEPS_MAX, Desk
from mibo.engine import places, surface
from mibo.system import win32

CHAT = "page:owner"


@pytest.mark.parametrize("found", [names.Found(names=["Notepad"]), names.Found(names=["Notepad", "Paint"],
                                                                                 several=True)])
@pytest.mark.parametrize("said", ["this window", "当前窗口"])
def test_a_name_nothing_answers_to_says_to_leave_program_out_for_the_window_in_front(monkeypatch, found, said):
    asked = []
    monkeypatch.setattr(names, "find", lambda name: asked.append(name) or found)
    monkeypatch.setattr(win32, "ui_language", lambda: "en_US")
    done = Desk._window(SimpleNamespace(front=0), said)
    assert asked == [said] and done["status"] == "unfound"
    assert "window in front of them, use the tool again with program left out" in done["line"], done["line"]


@pytest.fixture
def front(monkeypatch):
    """The app's side: `page` answers page_front, `window` place_open; every op asked is kept in `ops`."""
    state = SimpleNamespace(ops=[], page={"status": "none"}, window={"status": "ok", "hwnd": 77, "program": "Excel",
                                                                      "title": "Book1 - Excel", "page": False})

    async def desk(home, op, timeout=90, **fields):
        state.ops.append((op, fields.get("program", fields.get("hwnd"))))
        if op == "heard":
            return {"status": "ok", "words": []}
        if op in ("page_front", "place_open"):
            return state.page if op == "page_front" else state.window
        return {"status": "ok", "url": "https://shop.example.com/", "title": "Shop", "snapshot": 1, "omitted": "", "noticed": "",
                "state": '[state] Book1 - Excel\n[3] cell "C2" = "#DIV/0!"\n[/state]'}
    monkeypatch.setattr(surface, "WORKS_PAGES", True)
    monkeypatch.setattr(surface, "_desk", desk)
    monkeypatch.setattr(surface.turnon, "off", lambda home: [])
    return state


def test_look_with_no_place_reads_the_programs_window_in_front_when_no_page_is(turn, front):
    done = turn("这个错误是什么意思？", call("look"), say("C2 除以了零。"))
    result = done.result_of(done.calls()[0]["id"])
    assert [op for op in front.ops if op[0] != "heard"] == [("page_front", None), ("place_open", ""), ("place_look", 77)]
    assert "· window · Excel · in front · snapshot 1" in result and "#DIV/0!" in result


def test_a_page_in_front_is_read_as_the_page_and_no_window_is_looked_for(turn, front):
    front.page = {"status": "ok", "hwnd": 7, "url": "https://shop.example.com/", "title": "Shop"}
    done = turn("这个页面写了什么？", call("look"), say("一个商店。"))
    assert [op for op, _ in front.ops if op != "heard"] == ["page_front", "page_look"]
    assert "· page · https://shop.example.com/ · snapshot 1" in done.result_of(done.calls()[0]["id"])


@pytest.mark.parametrize("answer", [{"status": "refused", "line": "[refused] KeePass is never operated: it holds passwords"},
                                    {"status": "declined", "line": "[declined] the person did not let it be operated"}])
def test_a_never_listed_or_refused_program_in_front_is_not_read(turn, front, answer):
    front.window = answer
    done = turn("这个窗口里是什么？", call("look"), say("这个我读不了。"))
    result = done.result_of(done.calls()[0]["id"])
    assert result.startswith(f"Error: not read: {answer['line']}") and not any(op == "place_look" for op, _ in front.ops)


@pytest.mark.parametrize(("page", "kind"), [(True, "page"), (False, "window")])
def test_a_browser_with_no_page_to_work_is_read_as_a_browser_and_never_as_a_program(front, tmp_path, page, kind):
    """A private window of theirs is not read: only the way a page is read knows one."""
    front.window = {**front.window, "hwnd": 78, "program": "Chrome", "title": "New tab", "page": page}
    found = asyncio.run(surface._window_front(None, tmp_path, SimpleNamespace(conversation=CHAT), False))
    places.drop(CHAT, found.id)
    assert (found.kind, found.handle, found.shown) == (kind, 78, True)


def test_with_the_switch_off_a_place_shown_is_read_and_the_question_comes_only_when_nothing_else_answers(front):
    asked = []

    async def window(ask):
        asked.append(ask)
    front.page = {"status": "off"}
    shown = places.add(CHAT, "file", "C:/notes.txt", "notes.txt", shown=True)
    assert asyncio.run(surface._place_of(None, CHAT, "", window)) is shown and asked == [False]
    places.drop(CHAT, shown.id)
    said = asyncio.run(surface._place_of(None, CHAT, "", window))
    assert asked == [False, False, True] and said.startswith("Nothing is in front of them that can be read")


@pytest.mark.parametrize(("yes", "read"), [(True, True), (False, False)])
def test_the_switch_off_is_asked_about_on_the_second_try_alone(front, monkeypatch, tmp_path, yes, read):
    questions = []

    async def use(agent, feature, lookups):
        questions.append(feature)
        return "" if yes else "Error: programs is off; they chose to leave it off. Tell them in a sentence."
    monkeypatch.setattr(surface.turnon, "off", lambda home: ["programs"])
    monkeypatch.setattr(surface.turnon, "use", use)
    lookups = SimpleNamespace(conversation=CHAT)
    assert asyncio.run(surface._window_front(None, tmp_path, lookups, False)) is None and not front.ops and not questions
    found = asyncio.run(surface._window_front(None, tmp_path, lookups, True))
    assert questions == ["programs"] and isinstance(found, places.Place) is read
    if read:
        places.drop(CHAT, found.id)
    else:
        assert found.startswith("Error: programs is off") and not front.ops


def test_the_app_takes_as_many_steps_a_call_as_act_offers():
    # panels/programs.py turns away an act of more steps than STEPS_MAX.
    assert STEPS_MAX == surface.ACT["function"]["parameters"]["properties"]["steps"]["maxItems"] == 20
