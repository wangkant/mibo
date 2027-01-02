"""A part of the task handed to the person on a page (desk/pagehands.py hand_over): the window is theirs and the pill says so while
the run waits, and the same task goes on once they press Continue, or by itself once the page no longer asks it of them, moved on or
was closed, twice read the same while they rest. Nothing of it is typed or pressed for them.
(2027-01-01 real-use trials: reaching github.com/login ended the task; a person who signed in had to come back to the chat.)"""
from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest

if sys.platform != "win32":
    pytest.skip("pages of their browser are worked on Windows only", allow_module_level=True)

from harness.theirpage import Element, Hands, form

from mibo.desk import pagehands
from mibo.system import win32

LOGIN = "https://github.com/login"


@pytest.fixture
def turn(monkeypatch, tmp_path, guard_set):
    """The hands on GitHub's sign-in page, with the run as the pill shows it: `held` its state, `ticks` the person's doings by second."""
    hands = Hands(monkeypatch, tmp_path, LOGIN, form(Element("textbox", "Username or email address"),
                                                     Element("textbox", "Password", secret=True), Element("button", "Sign in")))
    run = SimpleNamespace(held="", turns=[], went=0, idle=10.0, alive=True, ticks={}, second=0)

    def their_turn(hwnd: int, tab: str, what: str) -> None:
        run.turns.append(what)
        run.held = "paused"

    def go_on() -> None:
        run.went += 1
        run.held = ""

    def tick(seconds: float) -> None:
        run.second += 1
        run.ticks.get(run.second, lambda: None)()
    hands.page.desk.__dict__.update(held=lambda: run.held, their_turn=their_turn, go_on=go_on)
    monkeypatch.setattr(pagehands.time, "sleep", tick)
    monkeypatch.setattr(win32, "idle_s", lambda: run.idle)
    monkeypatch.setattr(win32, "alive", lambda hwnd: run.alive)
    run.hands = hands
    return run


def _left(turn, url: str, *kids: Element) -> None:
    """The page as their signing in left it."""
    turn.hands.doc.value, turn.hands.doc.kids = url, list(kids)
    # A read keeps the document it printed in the shell.
    turn.hands.shell.doc = turn.hands.doc
    for kid in kids:
        kid.parent, kid.rect = turn.hands.doc, (20, 100, 200, 24)


def _handed(turn) -> dict:
    return turn.hands.page.steps([{"do": "hand_over", "what": "Sign in to GitHub"}, {"do": "click", "what": "Issues", "ref": 1}])


def test_signed_in_the_same_task_goes_on_by_itself_with_the_rest_planned_anew(turn):
    turn.ticks = {3: lambda: _left(turn, "https://github.com/", Element("link", "Issues"))}
    got = _handed(turn)
    assert turn.turns == ["Sign in to GitHub"] and turn.went == 1
    assert got["status"] == "ok" and got["lines"][0] == "[ok] their turn is over: the page no longer asks it of them; plan the rest from the look below"
    assert got["lines"][1].startswith("[not done] the 1 step(s) after it: the page changed")
    assert turn.hands.did == [] and turn.hands.reviews == [] and turn.hands.cards == []


def test_while_they_are_at_it_or_the_page_still_asks_nothing_goes_on(turn):
    """Typing their name, a wrong password that lands on another sign-in page, the page between two of its own steps."""
    turn.idle = 0.5
    turn.ticks = {2: lambda: _left(turn, "https://github.com/"), 5: lambda: setattr(turn, "idle", 10.0),
                  6: lambda: _left(turn, "https://github.com/session", Element("textbox", "Password", secret=True)),
                  9: lambda: _left(turn, "https://github.com/"), 10: lambda: _left(turn, LOGIN, Element("textbox", "Password", secret=True)),
                  14: lambda: setattr(turn, "held", "")}
    got = _handed(turn)
    assert got["lines"][0] == "[ok] their turn is over: they pressed Continue; plan the rest from the look below" and turn.went == 0


def test_a_page_that_asked_nothing_of_them_goes_on_once_its_address_moved(turn):
    _left(turn, "https://github.com/python/cpython", Element("link", "Issues"))
    turn.hands.page.view.read()
    turn.ticks = {2: lambda: _left(turn, "https://github.com/python/cpython/issues", Element("link", "Issues"))}
    assert _handed(turn)["lines"][0].startswith("[ok] their turn is over: the address is now https://github.com/python/cpython/issues;")


def test_a_page_they_closed_ends_their_turn_once_they_rest_where_they_went(turn):
    """Ctrl+W and a click on their own window: the page in front once they rest is where the task goes on."""
    turn.ticks = {2: lambda: (setattr(turn, "alive", False), setattr(turn, "idle", 0.2)), 6: lambda: setattr(turn, "idle", 10.0)}
    got = _handed(turn)
    assert (got["status"], got["theirs"], got["lines"]) == ("gone", True, [f"[gone] their turn is over: {pagehands.CLOSED_NOW}"])
    assert turn.second == 6 and turn.went == 1


def test_a_window_closed_while_it_is_looked_at_is_a_page_they_closed(monkeypatch, turn):
    """Ctrl+W between two looks: what Windows answers of a window that is gone raises, and the turn still ends as theirs.
    (2027-01-02 on github.com/login in Edge and Chrome, run 53180167301: it came back "[failed] hand_over".)"""
    def covered(hwnd: int) -> bool:
        if not turn.alive:
            raise OSError("invalid window handle")
        return False
    monkeypatch.setattr(win32, "covered_whole", covered)
    turn.ticks = {2: lambda: setattr(turn, "alive", False)}
    got = _handed(turn)
    assert (got["status"], got["theirs"], got["lines"]) == ("gone", True, [f"[gone] their turn is over: {pagehands.CLOSED_NOW}"])


def test_after_they_closed_the_page_their_stop_stops_it_and_continue_goes_on_at_once(turn):
    """Ctrl+W, then Stop or Esc twice before they rest: nothing goes on; Continue there needs no rest.
    (2027-01-02 check of hand_over: the close was waited on past their Stop and their Continue.)"""
    closed = {2: lambda: (setattr(turn, "alive", False), setattr(turn, "idle", 0.2)), 6: lambda: setattr(turn, "idle", 10.0)}
    turn.ticks = {**closed, 3: lambda: setattr(turn, "held", "stopped")}
    assert _handed(turn)["status"] == "stopped" and turn.went == 0
    turn.held, turn.alive, turn.idle, turn.second = "", True, 10.0, 0
    turn.ticks = {**closed, 3: lambda: setattr(turn, "held", ""), 6: lambda: None}
    got = _handed(turn)
    assert (got["status"], got["theirs"], turn.second) == ("gone", True, 3)


def test_stopped_on_their_turn_it_stops_and_unanswered_it_asks_again(monkeypatch, turn):
    turn.ticks = {2: lambda: setattr(turn, "held", "stopped")}
    assert _handed(turn)["status"] == "stopped"
    turn.held = ""
    monkeypatch.setattr(pagehands.cardwait, "WAIT_S", 0.0)
    got = _handed(turn)
    assert got["status"] == "failed" and got["lines"][0].startswith("[failed] their turn: nothing came of it") and turn.held == ""


def test_a_check_for_people_and_a_page_read_only_may_be_handed_over(monkeypatch, tmp_path, guard_set):
    for url, mode in (("https://on.substack.com/cdn-cgi/challenge-platform/h/g/orchestrate", "auto"), (LOGIN, "read")):
        hands = Hands(monkeypatch, tmp_path, url, Element("button", "Verify"), mode=mode)
        hands.page.desk.__dict__.update(held=lambda: "", their_turn=lambda *args: None, go_on=lambda: None)
        got = hands.page.steps([{"do": "hand_over", "what": "Prove you are human"}])
        assert got["lines"] == ["[ok] their turn is over: they pressed Continue; plan the rest from the look below"] and hands.did == []
