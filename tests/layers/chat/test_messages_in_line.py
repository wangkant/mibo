"""One turn runs at a time in the whole app, so a message sent in another chat meanwhile waits for it
(workspace.InLine). While it waits its chat holds nothing of it, so no turn under way reads it as what the person
asked; the page is told which turn it waits for and can stop that one alone; and stopped, it is never carried out.
Making, opening and renaming a chat wait for no turn, a question waiting in a chat is told with the list of chats, and
the stream of a chat's reasoning is not held open while another chat replies. Should the app end suddenly meanwhile, the
next start shows the message as not answered, its files with it."""
from __future__ import annotations

import json
import threading
import time

import pytest
from harness.app import App
from harness.folders import Profile
from harness.home import as_it_lies
from harness.model import call, fail, hang, held, say
from harness.wait import until

from mibo.app import workspace
from mibo.safety import acting
from mibo.safety.acting import Modes

TIDES = {"title": "Tides", "kind": "task", "request": "Read the tide table", "rule": {"repeat": "daily", "time": "08:00"}}


class Sent(threading.Thread):
    """A message posted as the page posts it, with the page's mark of it; `answer` once the app has answered."""

    def __init__(self, app, text: str, chat: str = "main", **more) -> None:
        super().__init__(daemon=True)
        self.app, self.mark, self.answer = app, f"mark-{text}", None
        self.chat, self.payload = chat, {"text": text, "chat": chat, "attachments": [], "mark": self.mark, **more}
        self.start()

    def run(self) -> None:
        self.answer = self.app.post("/api/chat", self.payload)

    def waiting(self) -> dict | None:
        return self.app.get(f"/api/chat/history?chat={self.chat}&mark={self.mark}").json().get("waiting")

    def in_line(self) -> dict:
        until(lambda: self.waiting() is not None, 10, 0.02, "the message in line")
        return self.waiting()

    def stop(self) -> dict:
        return self.app.post("/api/chat/stop", {"chat": self.chat, "mark": self.mark}).json()

    def ended(self) -> dict:
        self.join(30)
        assert not self.is_alive()
        return self.answer.json()


@pytest.fixture
def gate():
    value = threading.Event()
    yield value
    value.set()


def _busy(app, gate, text: str = "Write the long report", chat: str = "main") -> Sent:
    """A reply under way in `chat` until the test sets `gate`."""
    app.model.script(held(gate, say("The report is written.")))
    sent = Sent(app, text, chat)
    until(lambda: len(app.model.asked()) == 1, 10, 0.02, "the reply under way")
    return sent


def _plain(app) -> str:
    return app.post("/api/chats").json()["id"]


def _agent(app, name: str = "Reviewer") -> str:
    """An agent of theirs, and the id of its own chat."""
    ident = app.post("/api/agents", {"name": name, "task": "Check the evidence."}, own_page=True).json()["id"]
    return app.post("/api/agents/chat", {"id": ident}).json()["chat"]["id"]


def _messages(app, chat: str = "main") -> list[dict]:
    return app.get(f"/api/chat/history?chat={chat}").json()["messages"]


def _asked(app) -> list[str]:
    return [json.dumps(one["body"]["messages"][-1], ensure_ascii=False) for one in app.model.asked()]


def test_a_message_stopped_while_it_waits_is_never_carried_out_and_its_chat_holds_nothing_of_it(app, gate):
    first = _busy(app, gate)
    side = _plain(app)
    wrong = Sent(app, "Delete the old folder", side)
    wrong.in_line()
    assert _messages(app, side) == []
    assert wrong.stop() == {"stopped": True}
    assert wrong.ended() == {"error": "stopped"}
    # Sent again in other words, that one alone is answered, once the reply before it has ended by itself.
    app.model.script(say("The new folder is gone."))
    right = Sent(app, "Delete the new folder", side)
    right.in_line()
    gate.set()
    assert first.ended()["reply"] == "The report is written." and right.ended()["reply"] == "The new folder is gone."
    assert [m["text"] for m in _messages(app, side)] == ["Delete the new folder", "The new folder is gone."]
    assert len(app.model.asked()) == 2 and not any("old folder" in said for said in _asked(app))


def test_a_message_in_line_as_the_app_ends_suddenly_stands_in_its_chat_to_be_sent_again(app, gate, tmp_path):
    first = _busy(app, gate)
    side, gone = _plain(app), app.post("/api/chats", {"private": True}).json()["id"]
    note = {"kind": "file", "name": "tides.txt", "data": "bG93IHdhdGVy"}
    sent = []
    for chat, text, more in ((side, "Is it low tide? my password is hunter2222", {"attachments": [note], "choices": ["computer"]}),
                             (side, "And tomorrow?", {}), (side, "Forget this", {}), (gone, "Only here", {})):
        sent.append(Sent(app, text, chat, **more))
        sent[-1].in_line()
    sent[2].stop()
    sent[2].ended()
    store = app.workspace.db
    until(lambda: "tides.txt" in str(store.read("SELECT body FROM page_messages WHERE kind = 'waiting'")), 10, 0.02, "the file")
    home = as_it_lies(app, tmp_path / "as-it-lay")
    app.model.script(*[say("Yes.")] * 3)
    gate.set()
    for one in (first, sent[0], sent[1], sent[3]):
        one.ended()
    # Answered, nothing is left of them for the next start.
    assert store.read("SELECT * FROM page_messages WHERE kind = 'waiting'") == []
    app.close()
    again = App(home, app.model, LLM_MAX_RETRIES="0").open()
    try:
        asked = _messages(again, side)
        assert [(m["text"], m["failed"]) for m in asked] == [
            ("Is it low tide? my password is ****", "interrupted"), ("And tomorrow?", "interrupted")]
        assert asked[0]["attachments"][0]["file"] == "tides.txt" and asked[0]["choices"] == ["computer"]
        app.model.script(say("Yes."))
        assert again.post("/api/chat", {"text": asked[0]["text"], "chat": side, "retry": asked[0]["seq"]}).json()["reply"] == "Yes."
        assert "low water" in _asked(again)[-1]
    finally:
        again.close()


def test_a_page_that_asks_not_to_wait_is_told_at_once_what_its_message_waits_for_and_fetches_the_answer(app, gate):
    first = _busy(app, gate)
    side = _plain(app)
    sent = Sent(app, "Hello?", side, wait=False)
    turn = {"chat": "main", "name": "", "turn": "1"}
    assert sent.ended() == {"waiting": turn} and first.is_alive()
    # Asked for before its turn, the answer holds no connection either; the chat still holds nothing of the message.
    assert app.get(f"/api/chat/answer?mark={sent.mark}").json() == {"waiting": turn} and _messages(app, side) == []
    app.model.script(say("Hello."))
    gate.set()
    first.ended()
    until(lambda: sent.waiting() is None, 10, 0.02, "its turn")
    answer = app.get(f"/api/chat/answer?mark={sent.mark}").json()
    assert answer["reply"] == "Hello." and [m["text"] for m in answer["messages"]] == ["Hello?", "Hello."]
    assert app.get("/api/chat/answer?mark=another").json() == {"error": "generic"}


def test_what_went_wrong_with_a_message_that_waited_is_told_to_the_page_that_fetches_its_answer(app, gate):
    first = _busy(app, gate)
    sent = Sent(app, "Hello?", _plain(app), wait=False)
    sent.ended()
    app.model.script(fail(500))
    gate.set()
    first.ended()
    until(lambda: sent.waiting() is None, 10, 0.02, "its turn")
    answer = app.get(f"/api/chat/answer?mark={sent.mark}")
    assert (answer.status_code, answer.json()) == (502, {"error": "model_down"})
    # A message that needs no line is answered by the request that brought it.
    app.model.script(say("Hello again."))
    assert Sent(app, "Hello once more?", wait=False).ended()["reply"] == "Hello again."


def test_a_page_opened_meanwhile_is_given_the_messages_on_their_way_apart_from_the_chat(app, gate):
    first = _busy(app, gate)
    note = {"kind": "file", "name": "tides.txt", "data": "bG93IHdhdGVy"}
    sent = Sent(app, "Hello?", attachments=[note], choices=["computer"])
    sent.in_line()

    def on_way(query: str = "") -> list | None:
        return app.get(f"/api/chat/history?chat=main{query}").json().get("sent")
    assert on_way() == [{"mark": first.mark, "seq": 1},
                        {"mark": sent.mark, "text": "Hello?", "attachments": [note], "choices": ["computer"], "retry": None,
                         "quote": None}]
    assert on_way("&after=0") is None and [m["text"] for m in _messages(app)] == ["Write the long report"]
    assert sent.stop() == {"stopped": True} and on_way() == [{"mark": first.mark, "seq": 1}]
    gate.set()
    first.ended()
    assert on_way() is None


def test_the_end_of_a_long_chat_reaches_back_to_what_is_on_its_way_and_to_a_question_that_waits(app, gate):
    room = app.workspace.main_chat
    question = {"id": "q2", "state": "waiting", "what": "shell"}
    room.append([{"role": "user", "text": "An earlier question", "failed": "chat_failed"},
                 {"role": "user", "text": "Use the other folder", "answers": "q1", "failed": "interrupted"},
                 {"role": "assistant", "text": "May I?", "ask": question},
                 *({"role": "user", "text": f"Note {n}"} for n in range(20))])

    def first() -> int:
        value = app.get("/api/chat/history?chat=main&most=5").json()
        assert value.get("more", False) is (value["messages"][0]["seq"] > 1)
        return value["messages"][0]["seq"]
    # The one waiting on the person is answered from the page, so the page has it.
    assert first() == 2
    question["state"] = "no"
    assert first() == 19
    working = _busy(app, gate, chat=_plain(app))
    typed = Sent(app, "Use the other folder", answering=2)
    typed.in_line()
    assert first() == 2
    again = Sent(app, "An earlier question", retry=1)
    again.in_line()
    assert first() == 1
    for one in (typed, again):
        one.stop()
        one.ended()
    gate.set()
    working.ended()


def test_a_message_waiting_behind_a_scheduled_run_is_never_read_as_what_the_run_was_asked(app, gate):
    (task,) = app.post("/api/schedule", {"action": "create", "fields": TIDES}).json()["tasks"]
    app.model.script(held(gate, say("High tide at 7.")))
    app.post("/api/schedule", {"action": "run", "id": task["id"]})
    until(lambda: app.model.asked(), 10, 0.02, "the run under way")
    sent = Sent(app, "Post my photos")
    # The run is named by its task: it answers no message of the main chat it runs in.
    assert sent.in_line() == {"chat": "", "name": "Tides", "turn": task["id"]}

    def asked() -> list[str]:
        return [one["text"] for one in acting.asked(app.workspace)]
    assert "Post my photos" not in asked()
    sent.stop()
    assert sent.ended() == {"error": "stopped"} and "Post my photos" not in asked()
    assert _messages(app) == []


def test_stopping_the_scheduled_run_a_message_waits_for_lets_the_message_go(app):
    (task,) = app.post("/api/schedule", {"action": "create", "fields": TIDES}).json()["tasks"]
    app.model.script(hang())
    app.post("/api/schedule", {"action": "run", "id": task["id"]})
    until(lambda: app.model.asked(), 10, 0.02, "the run under way")
    app.model.script(say("Hello."))
    sent = Sent(app, "Hello?")
    held_by = sent.in_line()
    assert app.post("/api/chat/stop", {"chat": held_by["chat"], "turn": held_by["turn"]}).json() == {"stopped": True}
    assert sent.ended()["reply"] == "Hello."
    # Stopped, not failed: the run is not tried again.
    (kept,) = app.get("/api/schedule").json()["tasks"]
    assert [run["state"] for run in kept["runs"]] != ["retry"]


def test_a_waiting_message_names_the_agent_it_waits_for_and_a_stop_of_that_turn_ends_no_other(app, gate):
    chat = _agent(app)
    app.model.script(hang())
    working = Sent(app, "Review item A", chat)
    until(lambda: app.model.asked(), 10, 0.02, "the agent under way")
    sent = Sent(app, "Hello?")
    held_by = sent.in_line()
    assert (held_by["chat"], held_by["name"]) == (chat, "Reviewer")
    # A turn that is not the one under way (it ended, another began) is not stopped by a late press.
    late = {"chat": chat, "turn": str(int(held_by["turn"]) + 1)}
    assert app.post("/api/chat/stop", late).json() == {"stopped": False} and working.is_alive()
    app.model.script(held(gate, say("Hello.")))
    assert app.post("/api/chat/stop", {"chat": chat, "turn": held_by["turn"]}).json() == {"stopped": True}
    assert working.ended()["stopped"] is True
    assert _messages(app, chat)[0]["failed"] == "stopped"
    until(lambda: len(app.model.asked()) == 2, 10, 0.02, "the waiting message's turn")
    assert sent.waiting() is None
    gate.set()
    assert sent.ended()["reply"] == "Hello."


def test_a_stop_in_the_chat_whose_reply_is_under_way_leaves_the_messages_waiting_elsewhere(app):
    app.model.script(hang())
    first = Sent(app, "Write the long report")
    until(lambda: app.model.asked(), 10, 0.02, "the reply under way")
    app.model.script(say("Hello."))
    sent = Sent(app, "Hello?", _plain(app))
    sent.in_line()
    assert first.stop() == {"stopped": True} and first.ended()["stopped"] is True
    assert sent.ended()["reply"] == "Hello."


def test_a_stop_leaves_the_reply_to_another_pages_message_in_the_same_chat(app, gate, monkeypatch):
    # The window and the small chat by the pet show the one main chat: a stop of a message that is no longer there.
    monkeypatch.setattr(workspace, "STOP_AWAITS_S", 0)
    first = _busy(app, gate)
    gone = app.post("/api/chat/stop", {"chat": "main", "mark": "another page's"}).json()
    assert gone == {"stopped": False} and first.is_alive()
    gate.set()
    assert first.ended()["reply"] == "The report is written."


def test_a_message_waiting_in_a_deleted_chat_goes_with_it_and_the_chat_is_not_given_as_a_new_one(app, gate):
    first = _busy(app, gate)
    side = _plain(app)
    sent = Sent(app, "Delete the old folder", side)
    sent.in_line()
    # Nothing is written in that chat yet, but it is taken.
    fresh = _plain(app)
    assert fresh != side
    gone = threading.Thread(target=lambda: app.post("/api/chats/delete", {"id": side}), daemon=True)
    gone.start()
    assert sent.ended() == {"error": "stopped"} and first.is_alive()
    gate.set()
    first.ended()
    gone.join(30)
    assert [chat["id"] for chat in app.get("/api/chats").json()["chats"]] == [fresh]
    assert len(app.model.asked()) == 1


def test_a_scheduled_run_whose_task_was_undone_meanwhile_is_still_named_and_stopped(app):
    (task,) = app.post("/api/schedule", {"action": "create", "fields": TIDES}).json()["tasks"]
    app.model.script(hang())
    app.post("/api/schedule", {"action": "run", "id": task["id"]})
    until(lambda: app.model.asked(), 10, 0.02, "the run under way")
    # As a task a reply made: its Undo takes it away, whatever it is doing.
    board = app.workspace.schedule
    board._changing(task["id"], None)
    app.post("/api/schedule/undo", {"id": task["id"], "reply": board.reply})
    assert app.get("/api/schedule").json()["tasks"] == []
    app.model.script(say("Hello."))
    sent = Sent(app, "Hello?")
    held_by = sent.in_line()
    assert held_by["name"] == "Tides"
    assert app.post("/api/chat/stop", {"chat": "", "turn": held_by["turn"]}).json() == {"stopped": True}
    assert sent.ended()["reply"] == "Hello."


def test_a_no_answered_as_a_message_is_marked_stopped_where_the_chat_holds_it(app, gate):
    room = app.workspace.main_chat
    room.append([{"role": "user", "text": "Use the other folder", "answers": "q1", "pending": True}])
    working = _busy(app, gate, chat=_plain(app))
    sent = Sent(app, "Use the other folder", answering=1)
    sent.in_line()
    assert sent.stop() == {"stopped": True} and sent.ended() == {"error": "stopped"}
    (said,) = _messages(app)
    assert said["failed"] == "stopped" and "pending" not in said
    gate.set()
    working.ended()
    assert len(app.model.asked()) == 1


def test_a_chat_is_made_opened_and_renamed_while_a_reply_is_under_way(app, gate):
    side = _plain(app)
    app.model.script(say("Yes."))
    Sent(app, "Are you there?", side).ended()
    before = len(app.model.asked())
    app.model.script(held(gate, say("The report is written.")))
    working = Sent(app, "Write the long report")
    until(lambda: len(app.model.asked()) > before, 10, 0.02, "the reply under way")
    ident = app.post("/api/agents", {"name": "Reviewer", "task": "Check."}, own_page=True).json()["id"]
    made = app.post("/api/chats", {"private": True}, timeout=5)
    opened = app.post("/api/agents/chat", {"id": ident}, timeout=5)
    renamed = app.post("/api/chats/rename", {"id": side, "title": "Checks"}, timeout=5)
    assert made.json()["private"] and opened.json()["chat"]["id"] and renamed.json() == {"ok": True}
    assert working.is_alive()
    titles = {chat["id"]: chat["title"] for chat in app.get("/api/chats").json()["chats"]}
    assert titles[side] == "Checks"
    gate.set()
    assert working.ended()["reply"] == "The report is written."


def test_a_question_waiting_in_an_agents_chat_is_told_with_the_list_of_chats_until_it_is_answered(app, tmp_path,
                                                                                                   monkeypatch):
    person = Profile(tmp_path / "profile", monkeypatch)
    Modes(app.workspace.desktop).set("off")
    chat, side = _agent(app), _plain(app)

    def told() -> tuple:
        value = app.get("/api/chats").json()
        (agent,) = value["agents"]
        return agent.get("asking"), value["main"].get("asking"), [c.get("asking") for c in value["chats"]]
    app.model.script(call("list_files", path=str(person.root / "Desktop")), say("I left it."))
    sent = Sent(app, "What is on my desktop?", chat)
    until(lambda: told()[0], 20, 0.05, "the question told")
    assert side and told() == (True, None, [None])
    sent.stop()
    sent.ended()
    until(lambda: told() == (None, None, [None]), 10, 0.05, "the question gone")


def test_the_stream_of_a_chats_reasoning_ends_at_once_while_another_chat_replies(app, gate):
    _busy(app, gate)
    side = _plain(app)
    Sent(app, "Hello?", side).in_line()
    began = time.monotonic()
    assert app.get(f"/api/chat/thinking?chat={side}", timeout=10).text == ""
    assert time.monotonic() - began < 2
    app.model.script(say("Hello."))
    gate.set()
    until(lambda: len(_messages(app, side)) == 2, 10, 0.02, "the waiting message answered")
