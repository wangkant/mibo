"""show (mibo/engine/showtool.py): what goes to the app, what the model hears of how a lesson ended, that the window is read again
where it may go on and not where it may not, and that a model which was not measured to point marks by refs alone."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from mibo.engine import catalog, places, showtool, surface

CHAT = "page:owner"


@pytest.fixture
def at(monkeypatch, tmp_path):
    """The tool with a stand-in for the app: `ends` is what it answers to each wait, `sent` what it was asked."""
    state = SimpleNamespace(sent=[], ends=["", "done"], shown={"status": "ok"}, eyes=("", ""), looks=0, away=[])

    async def desk(home, op, timeout=90, **fields):
        state.sent.append((op, fields))
        if op == "show_wait":
            status = state.ends.pop(0)
            return {"status": status, "done": 2 if status == "done" else 1}
        return state.shown if op == "show" else {"status": "none"}

    async def on(agent, home, lookups):
        return ""

    async def look(agent, args, lookups):
        state.looks += 1
        return f"look at {args}"
    monkeypatch.setattr(surface, "_desk", desk)
    monkeypatch.setattr(surface, "_programs_on", on)
    monkeypatch.setattr(surface, "look", look)
    monkeypatch.setattr(showtool.today, "runtime_of", lambda agent: tmp_path / "runtime")
    monkeypatch.setattr(showtool.desk_tool, "_eyes", lambda agent, model: state.eyes)
    lookups = SimpleNamespace(conversation=CHAT, trace=[], doing=lambda *a, **k: None, away_s=0.0, away_since=None, away=lambda: 7.0)
    place = places.add(CHAT, "page", 9, "Booking", "example.com", shown=True)
    agent = SimpleNamespace(llm_dm_model="stand-in")
    state.use = lambda **args: asyncio.run(showtool.use(agent, {"place": place.id, **args}, lookups))
    state.lookups, state.place = lookups, place
    yield state
    places.drop(CHAT, place.id)


STEPS = [{"ref": 3, "say": "Open the calendar"}, {"ref": 9, "draw": "circle"}]


def test_a_lesson_waits_outside_the_turn_and_then_reads_the_window_again(at):
    said = at.use(marks=STEPS)
    assert [op for op, _ in at.sent] == ["show", "show_wait", "show_wait"]
    assert at.sent[0][1]["steps"] == STEPS and at.sent[0][1]["hwnd"] == 9 and at.sent[0][1]["together"] is False
    assert "They did 2 of 2" in said and "look at" in said
    assert (at.lookups.away_s, at.lookups.away_since) == (7.0, None), "their time is not the turn's"
    assert at.lookups.trace[0]["status"] == "shown"


@pytest.mark.parametrize(("end", "reads", "word"), [
    ("opened", 1, "something opened"), ("moved", 1, "no mistake"), ("hand", 1, "yourself"), ("wiped", 0, "Do not draw"),
    ("left", 0, "nothing happened"), ("over", 0, "comes to you next"), ("gone", 0, "closed")])
def test_the_model_hears_how_it_ended(at, end, reads, word):
    at.ends = [end]
    said = at.use(marks=STEPS)
    assert word in said and "1 of 2" in said and at.looks == reads


def test_a_drawing_is_not_waited_for(at):
    assert "stays until" in at.use(marks=STEPS, together=True)
    assert [op for op, _ in at.sent] == ["show"] and at.sent[0][1]["together"] is True


def test_a_place_on_the_picture_is_only_for_a_model_measured_to_point(at):
    said = at.use(marks=[{"box": [1, 2, 30, 40], "what": "the red pin"}])
    assert said.startswith("Error: nothing was drawn") and "in words" in said and not at.sent
    at.eyes = ("act", "norm")
    at.use(marks=[{"draw": "route", "points": [[100, 100], [500, 500]]}], together=True)
    assert at.sent[-1][1]["scale"] == "norm"


def test_a_place_a_second_look_does_not_find_is_not_marked(at, monkeypatch):
    at.eyes = ("act", "norm")

    async def unsure(*args):
        return False
    monkeypatch.setattr(showtool, "_sure", unsure)
    said = at.use(marks=[{"box": [1, 2, 30, 40], "what": "the red pin"}])
    assert "did not find the red pin" in said and not at.sent


def test_what_was_not_drawn_is_told_with_its_reason(at):
    at.shown = {"status": "unfit", "line": "mark 1: [3] is not in your latest look"}
    assert "[3] is not in your latest look" in at.use(marks=STEPS)
    at.shown = {"status": "unseen"}
    assert f"look at place {at.place.id} first" in at.use(marks=STEPS)
    assert "at most eight words" in at.use(marks=[{"ref": 1, "say": "word " * 30}])


def test_with_no_marks_the_window_in_front_is_read(at):
    at.use()
    assert [op for op, _ in at.sent] == ["page_front", "place_open"]


@pytest.mark.parametrize(("page", "kind"), [(True, "page"), (False, "window")])
def test_a_browser_with_no_page_to_work_is_read_as_a_browser_and_never_as_a_program(at, monkeypatch, page, kind):
    """A private window of theirs is not read: only the way a page is read knows one."""
    async def desk(home, op, timeout=90, **fields):
        return {"status": "ok", "hwnd": 77, "program": "Chrome", "title": "New tab", "page": page} if op == "place_open" else {"status": "none"}
    monkeypatch.setattr(surface, "_desk", desk)
    at.use()
    (place,) = [one for one in places.all_of(CHAT) if one.handle == 77]
    places.drop(CHAT, place.id)
    assert place.kind == kind


def test_it_is_offered_where_the_pen_draws_and_asks_nothing_of_the_gates():
    offered = "show" in {t["function"]["name"] for t in catalog.definitions()}
    assert offered is bool(showtool.OFFERED)
    assert "show" not in catalog.READS
