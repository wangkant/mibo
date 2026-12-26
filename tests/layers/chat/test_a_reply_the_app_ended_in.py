"""A reply the app ended in the middle of, beside what tests/floors/asked/test_what_the_app_ended_on_is_not_done_twice.py
holds: told once; no password in what is kept of it; an act that waited for their answer told as not done; and a message
nothing was done for there to send again."""
from __future__ import annotations

import json
import threading
from pathlib import Path

import pytest
from harness.ended import Ended, messages, post_office, reviewed, send, sent_as_told, told
from harness.folders import granted
from harness.home import holding, restarted
from harness.model import call, held, say
from harness.wait import until

from mibo import guards

LOG = {"title": "Log", "kind": "task", "request": "Append today's row to log.txt", "rule": {"repeat": "daily", "time": "08:00"}}


@pytest.fixture
def ended(app, tmp_path):
    value = Ended(app, tmp_path)
    yield value
    value.closed()


@pytest.fixture
def work(app, tmp_path) -> Path:
    place = tmp_path / "work"
    place.mkdir()
    return granted(app, place)


@pytest.fixture
def sent(app, tmp_path):
    return post_office(app, tmp_path)


def test_it_is_told_once_however_often_the_app_starts(ended, work):
    ended.asked("Write my two notes", call("write_file", path="first.txt", content="one", folder=str(work)))
    app = ended.killed()
    told(app)
    said = [m["text"] for m in messages(app)]
    again = restarted(app)
    try:
        assert [m["text"] for m in messages(again)] == said == ["Write my two notes", said[1], "Go on", "Going on."]
    finally:
        again.close()


def test_a_reply_under_way_sends_nothing_more_once_they_quit(ended, sent):
    reviewed(ended.app, "go", "go")
    ended.asked("Send my notes", send("invoice 1"), held(ended.gate, send("invoice 2")),
                until_=lambda: len(ended.app.model.asked()) == 2)
    # The model asks for the second as the app is closing.
    threading.Timer(1, ended.gate.set).start()
    reply = messages(ended.quit())[-1]
    assert sent() == ["invoice 1"] and reply["why"] == {"code": "interrupted"}


def test_another_message_stopped_in_line_takes_nothing_of_the_reply_under_way(ended):
    app = ended.app
    app.workspace.main_chat.append([{"role": "user", "text": "Use the other folder", "answers": "q1", "pending": True}])
    ended.asked("Plan the weekend", call("update_plan", steps=[{"step": "pick a beach", "status": "in_progress"}]))
    waits = threading.Thread(target=app.post, daemon=True, args=("/api/chat", {"text": "Use the other folder", "answering": 1, "mark": "no"}))
    waits.start()
    until(lambda: app.get("/api/chat/history?chat=main&mark=no").json().get("waiting"), 10, 0.02, "the message in line")
    app.post("/api/chat/stop", {"chat": "main", "mark": "no"})
    waits.join(30)
    assert [(m["text"], m.get("failed")) for m in messages(app)] == [("Use the other folder", "stopped"), ("Plan the weekend", None)]
    ended.gate.set()
    reply = until(lambda: (m := messages(app)[-1])["text"] == "Done." and m, 30, 0.05, "the reply")
    assert [step["tool"] for step in reply["trace"]] == ["plan"]


def test_what_a_helper_did_is_told_with_the_turns(ended, work):
    ended.asked("Have a helper write my note", call("subagent", name="Scribe", task="Write the note"),
                call("write_file", path="note.txt", content="one", folder=str(work)))
    app = ended.killed()
    reply = messages(app)[-1]
    assert [(step["tool"], step.get("status")) for step in reply["trace"] if step["tool"] == "helper"] == [("helper", "no_answer")]
    assert any(step["tool"] == "changes" for step in reply["trace"]) and "write_file: note.txt (ok)" in told(app)


def test_a_password_said_is_in_nothing_kept_of_the_reply(ended, work):
    ended.asked("My password is hunter2222, write that down", call("write_file", path="a.txt", content="x", folder=str(work)))
    app = ended.killed()
    assert "hunter2222" not in json.dumps(messages(app)) and "hunter2222" not in told(app)
    app.close()
    assert holding(app.home, ["hunter2222"]) == {"hunter2222": []}


@pytest.mark.parametrize("how", ["quit", "killed"])
def test_a_send_that_waited_for_their_answer_is_told_as_not_done(ended, sent, how):
    reviewed(ended.app, "go", "ask")
    ended.asked("Send my notes", send("invoice 1"), send("invoice 2"),
                until_=lambda: ended.app.get("/api/mcp/card").json()["card"])
    app = getattr(ended, how)()
    question, reply = messages(app)[-2:]
    assert question["ask"]["state"] == "unanswered"
    assert [(step["tool"], step["status"]) for step in reply["trace"]] == [("mcp", "done"), ("mcp", "unanswered")]
    known = told(app)
    assert known.count("Send my notes") == 1 and "outcome unknown" not in known and sent() == ["invoice 1"]
    if how == "killed":
        assert sent_as_told("invoice 2", "not done: they had not answered your question about it") in known


def test_a_first_act_that_waited_for_their_answer_leaves_the_message_to_send_again(ended, sent):
    reviewed(ended.app, "ask")
    ended.asked("Send my note", send("invoice 1"), until_=lambda: ended.app.get("/api/mcp/card").json()["card"])
    asked = messages(ended.killed())[0]
    assert asked["failed"] == "interrupted" and sent() == []


def test_what_a_scheduled_run_changed_can_be_undone_though_the_app_ended_in_it(ended, work):
    app = ended.app
    (task,) = app.post("/api/schedule", {"action": "create", "fields": LOG}).json()["tasks"]
    app.workspace.schedule.store.tasks[0]["acts"] = ["commands"]
    app.model.script(call("write_file", path="log.txt", content="8 December", folder=str(work)), held(ended.gate, say("Done.")))
    app.post("/api/schedule", {"action": "run", "id": task["id"]})
    until(lambda: len(app.model.asked()) == 2, 30, 0.05, "the file written")
    again = ended.killed()
    said = until(lambda: len(m := messages(again)) == 2 and m, 30, 0.05, "what the run did")
    # Which run it was is said by its Board (test_a_run_that_acted.py).
    assert sorted(bool(m.get("task")) for m in said) == [False, True]
    turn = next(step["what"] for m in said for step in m.get("trace") or ())
    assert again.post("/api/shell/undo", {"turn": turn}, own_page=True).json()["left"] == [] and list(work.iterdir()) == []


def test_nothing_done_leaves_the_message_to_send_again(ended):
    ended.asked("Hello?")
    app = ended.killed()
    (asked,) = messages(app)
    assert asked["failed"] == "interrupted"
    # Nor does the turn that ended say anything of what is under way now: its full set would pause the frequent tasks.
    assert guards.doing(app.workspace) == {}
    app.model.script(say("Hello."))
    assert app.post("/api/chat", {"text": "Hello?", "retry": asked["seq"]}).json()["reply"] == "Hello."
    assert [m["text"] for m in messages(app)] == ["Hello?", "Hello."]
