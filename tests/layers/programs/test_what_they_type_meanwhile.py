"""What the person types on the pill while the character works in a program: the loop's model has it at its next call, as
theirs and with one line back to them wanted; an answer that was on its way without it is not taken; and it joins the chat
as their message, where the reviewer reads it."""
from __future__ import annotations

import asyncio
import json
import sys
import threading
from types import SimpleNamespace

import pytest

from mibo.desk import operate
from mibo.safety import acting, cardwait


class Program:
    """A form as the loop sees it; `typed` is what they type once the model was asked so many times."""

    def __init__(self, typed: dict[int, str]) -> None:
        self.typed, self.told, self.calls = typed, [], 0

    async def begin(self, task, program, sight="", also=()):
        return {"status": "ok", "program": "Form", "line": "[ok] using Form"}

    async def look(self):
        return {"status": "ok", "state": '[1] textbox "Date" = "Thursday 7"', "program": "Form", "named": 9, "others": []}

    async def batch(self, actions, look=True):
        return {"status": "ok", "look": await self.look(),
                "results": [{"status": "ok", "proved": True, "line": f"[ok] {a['do']}, read back"} for a in actions]}

    async def words(self):
        return [self.typed.pop(self.calls)] if self.calls in self.typed else []

    async def reply(self, text):
        self.told.append(text)

    async def step(self, n, note):
        return None

    async def end(self, status, note):
        self.ended = status


def _run(program: Program, *answers: dict) -> tuple[dict, list[str]]:
    asked, left = [], list(answers)

    async def model(system, messages):
        asked.append(messages[-1]["content"])
        program.calls += 1
        return json.dumps(left.pop(0))
    return asyncio.run(operate.run(model, program, "Fill in the form for Thursday", "Form", lang="en")), asked


SET = {"note": "Filling in", "actions": [{"do": "set", "id": 1, "text": "Friday 8"}]}
DONE = {"note": "Done", "actions": [{"do": "done", "success": True, "result": "The form is filled in for Friday 8."}]}


def test_a_done_that_knows_nothing_of_it_is_not_taken():
    """They typed while the model thought its last answer: it is asked again with their words, and does them first."""
    program = Program({2: "Make it Friday"})
    outcome, asked = _run(program, SET, DONE, {**SET, "reply": "The date is now Friday."}, DONE)
    assert outcome["status"] == "done" and len(asked) == 4 and program.told == ["The date is now Friday."]
    assert "Make it Friday" not in asked[1]
    assert asked[2].count("Make it Friday") == 1 and '"reply"' in asked[2]
    # It stays with the task, and is answered once.
    assert "Make it Friday" in asked[3] and '"reply"' not in asked[3]


def test_words_of_theirs_count_as_the_tasks_own():
    """A name or a number they added is no invention of the model's (Errand.misaddressed, unshown)."""
    program = Program({0: "send it to Tom, 42 copies"})
    outcome, _ = _run(program, {"actions": [{"do": "press", "name": "Send", "to": "Tom"}], "reply": "I am."},
                      {"actions": [{"do": "done", "success": True, "result": "Sent 42 copies to Tom."}]})
    assert outcome["status"] == "done" and not [line for line in outcome["steps"] if line.startswith("[check]")]


def test_with_a_picture_they_go_beside_it():
    errand = operate.Errand(None, None, "Draw", "Paint", lang="en", on_step=None, model="", eyes="", scale="", who="Mibo")
    errand.words = ["Use blue"]
    (message,) = errand.with_words([{"role": "user", "content": [{"type": "image_url"}]}], True)
    assert [part["type"] for part in message["content"]] == ["image_url", "text"] and "Use blue" in message["content"][1]["text"]


def test_it_joins_the_chat_of_the_reply_under_way_where_the_reviewer_reads_it(app, monkeypatch):
    space = app.workspace
    room = space.main_chat
    assert space.said_meanwhile(room.conversation, {"role": "user", "text": "Friday"}) is None
    space._replying = (room, {}, None)
    seq = space.said_meanwhile(room.conversation, {"role": "user", "text": "Make it Friday"})
    assert space.said_meanwhile("another", {"role": "user", "text": "x"}) is None
    space._replying = None
    kept = app.get("/api/chat/history").json()["messages"][-1]
    assert (kept["seq"], kept["text"], kept["meanwhile"]) == (seq, "Make it Friday", True)
    monkeypatch.setattr(acting.guards, "doing", lambda workspace: {"conversation": room.conversation})
    space._chat_lock = SimpleNamespace(locked=lambda: True, release=lambda: None)
    assert [one["text"] for one in acting.asked(space)] == ["Make it Friday"]


@pytest.mark.skipif(sys.platform != "win32", reason="the app works in other programs on Windows only")
def test_a_run_has_it_once_and_goes_on_and_with_none_it_is_an_ordinary_message(monkeypatch):
    from mibo.desk import panel
    said, went = [], []
    space = SimpleNamespace(said_meanwhile=lambda conversation, entry: said.append((conversation, entry)) or 7, _chat_lock=threading.Lock())
    desk = panel.Desk.__new__(panel.Desk)
    desk.app = SimpleNamespace(state=SimpleNamespace(window=None))
    desk.workspace, desk.conversation, desk.words, desk.hands, desk.heard_out = space, "c1", [], None, ()
    desk.cards = SimpleNamespace(turn_on=lambda conversation: True)
    monkeypatch.setattr(cardwait, "turn_of", lambda workspace: ("c1", "t1"))
    assert asyncio.run(desk.say("Make it Friday", [])) == {"ok": False} and said == []
    desk.hands = SimpleNamespace(program={"name": "Edge"}, strip=SimpleNamespace(doing="Filling in the form", go=lambda: went.append(1)),
                                 step=lambda n, note, reply: went.append(reply))
    assert asyncio.run(desk.say("Make it Friday", [[0, 4]])) == {"ok": True, "seq": 7} and went == [1]
    assert said == [("c1", {"role": "user", "text": "Make it Friday", "pasted": [[0, 4]]})]
    assert cardwait.exchange("c1", "t1") == [{"question": "Edge: Filling in the form", "answer": "Make it Friday"}]
    assert asyncio.run(desk.op("words", {}))["words"] == ["Make it Friday"] and asyncio.run(desk.op("words", {}))["words"] == []
    asyncio.run(desk.op("reply", {"note": "It is Friday now."}))
    assert went[-1] == "It is Friday now." and said[-1][1] == {"role": "assistant", "text": "It is Friday now."}


@pytest.mark.skipif(sys.platform != "win32", reason="the app works in other programs on Windows only")
def test_only_the_apps_own_page_says_anything_to_a_run(app):
    said = []
    app.app.state.window = SimpleNamespace(frame_key="own", is_own_page=lambda key: key == "own")

    async def says(text, pasted):
        said.append((text, pasted))
        return {"ok": True, "seq": 1}
    app.app.state.desk = SimpleNamespace(say=says)
    body = {"text": "Friday", "pasted": []}
    assert app.post("/api/programs/say", body).status_code == 403 and said == []
    assert app.post("/api/programs/say", body, own_page=True).json()["ok"] and said == [("Friday", [])]
    assert app.post("/api/programs/say", {"text": " "}, own_page=True).status_code == 400
