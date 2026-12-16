"""A question a step of a scheduled run waits on (safety/cardwait.py, in the full guardrail set) is said in the main chat,
where the run works, though no message of the person's is being answered (workspace.question_said): their answer
there lets the run go on, and one nobody answers is kept as unanswered. A question of any other conversation, with
no reply under way, joins no chat."""
from __future__ import annotations

import time

from harness.folders import Profile
from harness.model import call, reading, say

from mibo.safety import cardwait
from mibo.safety.acting import Modes

TIDES = {"title": "Tides", "kind": "task", "request": "Read the tide table on my desktop",
         "rule": {"repeat": "daily", "time": "08:00"}}


def _until(found, seconds: float = 30):
    """What `found()` gives once it gives something, looked for until `seconds` have passed."""
    waited = time.monotonic() + seconds
    while not (value := found()) and time.monotonic() < waited:
        time.sleep(0.05)
    return value


def _questions(app) -> list[dict]:
    return [m for m in app.get("/api/chat/history").json()["messages"] if m.get("ask")]


def _run_listing_the_desktop(app, tmp_path, monkeypatch, *after) -> dict:
    """A task made and run by hand whose turn lists their desktop while acting on this computer is off: turning
    it on is a question for the person (tests/interface/scripts/test_questions.py `desktop`)."""
    person = Profile(tmp_path / "profile", monkeypatch)
    Modes(app.home / "runtime" / "desktop").set("off")
    (task,) = app.post("/api/schedule", {"action": "create", "fields": TIDES}).json()["tasks"]
    app.model.script(call("list_files", path=str(person.root / "Desktop")), *after)
    app.post("/api/schedule", {"action": "run", "id": task["id"]})
    return task


def _runs(app) -> list[dict]:
    return app.get("/api/schedule").json()["tasks"][0]["runs"]


def test_a_question_of_a_scheduled_run_is_said_in_the_main_chat_and_a_yes_there_lets_the_run_finish(app, tmp_path,
                                                                                                         monkeypatch):
    _run_listing_the_desktop(app, tmp_path, monkeypatch, say("High tide at 7 today."))
    (question,) = _until(lambda: _questions(app))
    # Asked while the run is under way, in the chat the run works in.
    assert question["role"] == "assistant" and question["ask"]["state"] == "waiting"
    assert app.workspace.schedule.running and app.get("/api/chat/doing").json()["asked"] is True
    app.model.script(reading(True), purpose="answer")
    assert app.post("/api/confirm", {"id": question["ask"]["id"], "text": "OK"}, own_page=True).json()["ok"]
    (run,) = _until(lambda: _runs(app))
    assert run["state"] == "done"
    (asked,) = _questions(app)
    assert asked["ask"]["state"] == "yes"
    assert app.get("/api/chat/history").json()["messages"][-1]["text"] == "High tide at 7 today."


def test_a_question_of_a_scheduled_run_nobody_answers_is_kept_as_unanswered(app, tmp_path, monkeypatch):
    # The wait on the person cut short: nobody is there.
    monkeypatch.setattr(cardwait, "WAIT_S", 0.5)
    _run_listing_the_desktop(app, tmp_path, monkeypatch, say("I could not read it."))
    (run,) = _until(lambda: _runs(app))
    assert run["state"] == "done"
    (question,) = _questions(app)
    assert question["ask"]["state"] == "unanswered"


def test_a_question_of_another_conversation_joins_no_chat_while_no_reply_is_under_way(app):
    ws = app.workspace
    entry = {"role": "assistant", "text": "May I?", "ask": {"id": "q1", "state": "waiting", "detail": {}}}
    ws.question_said(ws._main.conversation, dict(entry))
    assert ws._main.history == [] and ws._asked == {}
    # A run under way asks only in its own chat, the main one.
    ws.schedule.running = "t1"
    try:
        ws.question_said("somewhere-else", dict(entry))
        assert ws._main.history == [] and ws._asked == {}
    finally:
        ws.schedule.running = None
