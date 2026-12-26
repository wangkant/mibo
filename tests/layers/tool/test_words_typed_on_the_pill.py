"""What the person types on the pill while a page is worked reaches the model that works it (engine/surface.py heard, loop.py):
after the step under way, and before its reply is taken as the answer. A locked screen is said, and a scheduled task that only
reads opens pages and nothing else. (2026-12-25: the pill said "Got it" and the words went nowhere.)"""
from __future__ import annotations

import json
import sys
from types import SimpleNamespace

import pytest
from harness.model import call, say

from mibo.engine import schedule_tool, surface

if sys.platform != "win32":
    pytest.skip("pages of their browser are worked on Windows only", allow_module_level=True)

SHOP = "https://shop.example.com/"
ASKED = "\u770b\u4e00\u4e0b\u8fd9\u4e2a\u9875\u9762"


@pytest.fixture
def page(monkeypatch):
    """The app's side of a page: `typed` is what stands on the pill at each time the loop asks."""
    state = SimpleNamespace(typed=[], ops=[], answer={})

    async def desk(home, op, timeout=90, **fields):
        state.ops.append((op, fields))
        if op == "heard":
            return {"status": "ok", "words": state.typed.pop(0) if state.typed else []}
        return {"status": "ok", "hwnd": 7, "url": SHOP, "title": "Shop", "state": "Open till six", "lines": ["[ok]"], **state.answer}
    monkeypatch.setattr(surface, "WORKS_PAGES", True)
    monkeypatch.setattr(surface, "_desk", desk)
    monkeypatch.setattr(surface.turnon, "off", lambda home: ())
    return state


def _said(request) -> str:
    return json.dumps(request.body["messages"], ensure_ascii=False) if hasattr(request, "body") else json.dumps(request, ensure_ascii=False, default=str)


def test_words_typed_during_a_step_come_with_what_it_brought(turn, page):
    page.typed = [["make it Friday"]]
    done = turn(ASKED, [call("look")], say("Friday it is."))
    assert "Friday it is." in done.reply and "make it Friday" in _said(done.requests[-1]) and "make it Friday" not in _said(done.requests[0])


def test_words_typed_while_the_reply_was_written_are_done_before_it_is_taken(turn, page):
    page.typed = [[], ["and in blue"]]
    done = turn(ASKED, [call("look")], say("It is open till six."), say("In blue, then."))
    assert "In blue, then." in done.reply and "It is open till six." not in done.reply
    assert [fields["last"] for op, fields in page.ops if op == "heard"] == [False, True, True]


def test_a_turn_that_worked_nothing_asks_the_pill_nothing(turn, page):
    turn("Hello", say("Hi."))
    assert page.ops == []


def test_a_locked_screen_is_told_to_the_model(turn, page):
    page.answer = {"status": "locked"}
    done = turn(ASKED, [call("open", name=SHOP)], say("It is locked."))
    assert "computer is locked" in _said(done.requests[-1])


def test_a_run_that_only_reads_opens_a_page_and_no_program(turn, page, monkeypatch):
    assert {"open", "look"} <= set(schedule_tool.UNATTENDED) and "act" not in schedule_tool.UNATTENDED
    monkeypatch.setattr(schedule_tool, "only_reads", lambda: True)
    monkeypatch.setattr(surface.resolve, "find", lambda home, name, *more: SimpleNamespace(kind="page" if "://" in name else "program", target=name, title=name))
    done = turn(ASKED, [call("open", name="notepad")], [call("open", name=SHOP, show=True)], [call("look")], say("Done."))
    assert "only reads" in _said(done.requests[1])
    assert [fields["show"] for op, fields in page.ops if op == "page_open"] == [False] and not any(op == "page_front" for op, _ in page.ops)
