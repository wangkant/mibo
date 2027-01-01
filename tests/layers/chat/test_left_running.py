"""A long task left running (app/chatroutes.py, panels/schedule.py): the computer is kept awake from the message to its
reply, however the turn ends, and while a scheduled task runs; a reply that finished is told by a notification for when
the app is not in front, its words as plain text, a press on which opens its chat. A stopped or failed turn tells
nothing, and each is off with its switch in Settings › General (Codex: prevent_idle_sleep, agent-turn-complete)."""
from __future__ import annotations

import threading
from types import SimpleNamespace

import pytest
from harness.model import call, fail, hang, say
from harness.wait import until

from mibo.system import awake

FARES = {"title": "Fares", "kind": "task", "request": "Look up the fares", "when": "every day at 8",
         "rule": {"repeat": "daily", "time": "08:00"}}


@pytest.fixture
def holds(monkeypatch):
    seen = []

    def hold():
        seen.append("taken")
        return lambda: seen.append("given")
    monkeypatch.setattr(awake, "_hold", hold)
    return seen


@pytest.fixture
def told(app):
    said = []
    app.app.state.window = SimpleNamespace(notify=lambda text, **named: said.append((text, named)), pet_look=lambda: None,
                                           is_own_page=lambda key: False, can_hide=False)
    return said


def _sent(app, text: str) -> threading.Thread:
    """A message whose reply the test waits for itself."""
    sending = threading.Thread(target=lambda: app.post("/api/chat", {"text": text}, timeout=60), daemon=True)
    sending.start()
    return sending


def test_a_finished_reply_is_told_with_its_words_and_opens_its_chat_the_computer_awake_meanwhile(app, turn, holds, told):
    assert turn("Fares to Lisbon?", say("**Lisbon**: 40 euros.")).reply == "**Lisbon**: 40 euros."
    assert until(lambda: told, 10, 0.02, "the notification") == [("Lisbon: 40 euros.", {"to": "chat", "away": True})]
    assert holds == ["taken", "given"]
    other = app.post("/api/chats", {}).json()["id"]
    turn("And to Porto?", say("Porto: 30 euros."), conversation=other)
    until(lambda: len(told) == 2, 10, 0.02, "the second notification")
    assert told[1] == ("Porto: 30 euros.", {"to": f"chat/{other}", "away": True})


def test_with_both_switches_off_nothing_is_told_or_held(app, turn, holds, told):
    before = app.get("/api/runtime").json()
    assert (before["notifyDone"], before["awake"]) == (True, True)
    app.post("/api/runtime/notify", {"on": False})
    shown = app.post("/api/runtime/awake", {"on": False}).json()
    assert (shown["notifyDone"], shown["awake"]) == (False, False)
    turn("Fares to Lisbon?", say("Lisbon: 40 euros."))
    app.post("/api/runtime/notify", {"on": True})
    turn("And to Porto?", say("Porto: 30 euros."))
    assert until(lambda: told, 10, 0.02, "the notification") == [("Porto: 30 euros.", {"to": "chat", "away": True})]
    assert holds == []


def test_a_stopped_turn_lets_the_computer_sleep_and_tells_nothing(app, holds, told):
    asked = len(app.model.asked())
    app.model.script(hang())
    sending = _sent(app, "Fares to Lisbon?")
    until(lambda: len(app.model.asked()) > asked, 30, 0.05, "the turn under way")
    assert holds == ["taken"]
    assert app.post("/api/chat/stop", {"chat": "main"}).json() == {"stopped": True}
    sending.join(30)
    assert holds == ["taken", "given"] and told == []


def test_a_failed_turn_lets_the_computer_sleep_and_tells_nothing(app, holds, told):
    app.model.script(fail(500))
    assert app.post("/api/chat", {"text": "Fares to Lisbon?"}).status_code == 502
    assert holds == ["taken", "given"] and told == []


def test_a_scheduled_run_keeps_the_computer_awake_until_it_is_stopped(app, turn, holds, told):
    turn("Look up the fares every day at 8", call("schedule_create", **FARES), say("Every day at 8."))
    holds.clear()
    task, asked = app.get("/api/schedule").json()["tasks"][0]["id"], len(app.model.asked())
    app.model.script(hang())
    app.post("/api/schedule", {"action": "run", "id": task})
    until(lambda: len(app.model.asked()) > asked, 30, 0.05, "the run under way")
    assert holds == ["taken"]
    assert app.post("/api/chat/stop", {"chat": "", "turn": task}).json() == {"stopped": True}
    until(lambda: holds == ["taken", "given"], 30, 0.05, "the hold let go")
