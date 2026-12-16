"""The step a reply is on, as the page is told it (workspace.history from lookups.ChatLookups' status file): a step
written since this chat's reply began stays however long it runs, and one with no clock of its own says how long it
has run from when it began (`since`); a record nobody's reply wrote, or one an earlier turn left behind, is still
dropped once it is old. Every kind of step the loop writes is told, a helper's with the helper's name."""
from __future__ import annotations

import json
import time
from types import SimpleNamespace

import pytest


def _doing(app, monkeypatch, record: dict, *, replying_for: float | None = None) -> dict | None:
    """What the main chat's history says is under way with `record` as the status file, the chat's lock held as a
    turn holds it; `replying_for`: a reply to a message in the main chat began that many seconds ago."""
    ws = app.workspace
    place = app.home / "runtime" / "desktop"
    place.mkdir(parents=True, exist_ok=True)
    (place / "chat-doing.json").write_text(json.dumps({
        "conversation": ws._main.conversation, "turn": "t1", "entries": [], "read": {}, **record}), encoding="utf-8")
    monkeypatch.setattr(ws, "_chat_lock", SimpleNamespace(locked=lambda: True))
    if replying_for is not None:
        monkeypatch.setattr(ws, "_replying", (ws._main, {}, None))
        monkeypatch.setattr(ws, "_replying_at", time.time() - replying_for)
    return ws.history().get("doing")


def test_a_wait_on_the_model_with_the_reply_under_way_stays_past_two_minutes_and_says_how_long_it_has_run(app, monkeypatch):
    now = time.time()
    doing = _doing(app, monkeypatch, {"tool": "write", "what": "", "since": now - 150, "at": now - 150},
                   replying_for=200)
    assert doing["tool"] == "write" and 150 <= doing["seconds"] <= 160
    # A time alone: the last line printed is a command's.
    assert "last" not in doing


def test_a_step_without_the_time_it_began_is_told_as_before(app, monkeypatch):
    doing = _doing(app, monkeypatch, {"tool": "write", "what": "", "at": time.time() - 30}, replying_for=200)
    assert doing == {"tool": "write", "what": ""}


def test_a_step_that_has_just_begun_carries_no_time(app, monkeypatch):
    now = time.time()
    doing = _doing(app, monkeypatch, {"tool": "search", "what": "tides", "since": now - 3, "at": now - 3},
                   replying_for=200)
    assert doing == {"tool": "search", "what": "tides"}


def test_a_command_keeps_the_time_it_says_itself(app, monkeypatch):
    now = time.time()
    doing = _doing(app, monkeypatch, {"tool": "shell", "what": "Listing", "seconds": 24, "last": "notes.txt",
                                      "since": now - 500, "at": now}, replying_for=600)
    assert 24 <= doing["seconds"] <= 30 and doing["last"] == "notes.txt"


def test_a_step_long_past_with_no_reply_under_way_is_dropped(app, monkeypatch):
    # A scheduled run holds the chat and answers no message: its record keeps the age it always had.
    now = time.time()
    assert _doing(app, monkeypatch, {"tool": "write", "what": "", "since": now - 150, "at": now - 150}) is None
    assert _doing(app, monkeypatch, {"tool": "write", "what": "", "since": now - 60, "at": now - 60})["seconds"] >= 60


def test_a_step_the_turn_before_left_behind_is_dropped_when_long_past_and_never_timed(app, monkeypatch):
    now = time.time()
    # Written before this reply began: old, it is gone; newer, it shows as it did, with no clock of that turn's.
    assert _doing(app, monkeypatch, {"tool": "search", "what": "tides", "since": now - 150, "at": now - 150},
                  replying_for=5) is None
    assert _doing(app, monkeypatch, {"tool": "search", "what": "tides", "since": now - 60, "at": now - 60},
                  replying_for=5) == {"tool": "search", "what": "tides"}


def test_a_step_a_reply_that_ended_left_behind_is_given_no_clock_under_a_run_that_holds_the_chat_next(app, monkeypatch):
    # The reply ended a moment ago; a scheduled run holds the chat and has written no step of its own yet.
    now = time.time()
    monkeypatch.setattr(app.workspace, "_replying_at", now - 1)
    assert _doing(app, monkeypatch, {"tool": "search", "what": "tides", "since": now - 60, "at": now - 60}) == {
        "tool": "search", "what": "tides"}


def test_a_step_of_another_chats_turn_is_not_told(app, monkeypatch):
    assert _doing(app, monkeypatch, {"conversation": "another", "tool": "search", "what": "tides",
                                     "at": time.time()}, replying_for=5) is None


@pytest.mark.parametrize("tool", ["skill", "helper", "chats", "other", "turn_on", "settings"])
def test_every_kind_of_step_the_loop_writes_is_told(app, monkeypatch, tool):
    doing = _doing(app, monkeypatch, {"tool": tool, "what": "tide tables", "at": time.time()})
    assert doing == {"tool": tool, "what": "tide tables"}


def test_a_helper_working_is_given_the_minutes_a_command_is(app, monkeypatch):
    old = {"what": "Researcher", "at": time.time() - 200}
    assert _doing(app, monkeypatch, {"tool": "helper", **old})["what"] == "Researcher"
    assert _doing(app, monkeypatch, {"tool": "skill", **old}) is None


def test_a_helpers_step_names_the_helper_cut_short_and_masked_as_the_chat_is(app, monkeypatch):
    doing = _doing(app, monkeypatch, {"tool": "search", "what": "tides", "helper": "Researcher", "at": time.time()})
    assert doing == {"tool": "search", "what": "tides", "helper": "Researcher"}
    assert len(_doing(app, monkeypatch, {"tool": "search", "what": "", "helper": "R" * 300,
                                         "at": time.time()})["helper"]) == 80
    # A password they typed in this chat is not shown again in a helper's name.
    monkeypatch.setattr(app.workspace._main, "masked", lambda text: text.replace("hunter2-secret", "***"))
    named = _doing(app, monkeypatch, {"tool": "search", "what": "", "helper": "hunter2-secret", "at": time.time()})
    assert named["helper"] == "***"
