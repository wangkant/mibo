"""A reply's words reach the page while the model writes them (GET /api/chat/thinking), and only those the finished
reply will hold: never a secret, a call written into the words, a PASS, what stands beside a call, nor anything under
filter rules of the person's own. An answer asked for again leaves the words of the one before it until it has its own,
and a stop keeps the words as they were shown."""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

import pytest
from harness.app import TOKEN, App, quiet_start
from harness.model import call, cut, failed_choice, held, say, text, think, written
from harness.turn import run_turn
from harness.wait import until

from mibo.app import welcome

CARD = "4111 1111 1111 1111"


@pytest.fixture
def gate():
    value = threading.Semaphore(0)
    yield value
    value.release(100)


class Heard:
    """A message sent in the main chat and the page's stream of its reply: `words` and `text` so far, every state of
    either in `states`, and the finished turn in `done`."""

    def __init__(self, app, message: str, *script) -> None:
        self.words = self.text = ""
        self.states: list[str] = []
        self.done = None
        self._app = app
        model = app.model.script(*script)
        before = len(model.asked())
        self._sending = threading.Thread(target=self._send, args=(message,), daemon=True)
        self._sending.start()
        until(lambda: len(model.asked()) > before, 30, what="the model asked")
        self._reading = threading.Thread(target=self._read, daemon=True)
        self._reading.start()

    def _send(self, message: str) -> None:
        self.done = run_turn(self._app, message)

    def _read(self) -> None:
        with self._app._client.stream("GET", f"{self._app.url}/api/chat/thinking?chat=main",
                                      headers={welcome.TOKEN_HEADER: TOKEN}, timeout=60) as response:
            for line in response.iter_lines():
                if line:
                    event = json.loads(line.removeprefix("data: "))
                    self.words = event.get("words", self.words + event.get("wordsAdd", ""))
                    self.text = event.get("text", self.text + event.get("textAdd", ""))
                    self.states += [self.words, self.text]

    def says(self, words: str) -> None:
        until(lambda: self.words == words, 30, what=f"the words {words!r}")

    def ended(self):
        self._sending.join(30)
        self._reading.join(30)
        return self.done


def test_the_words_are_heard_while_the_model_still_writes_them(app, gate):
    reply = Heard(app, "What are tide pools?", written(gate, "Tide pools fill at high wat", "er. They", " empty."))
    reply.says("Tide pools fill at high")
    # The last word may still grow into another, so it waits for its end.
    gate.release()
    reply.says("Tide pools fill at high water.")
    assert reply.done is None
    gate.release()
    assert reply.ended().reply == "Tide pools fill at high water. They empty."
    assert "stopped" not in reply.done.entries[-1]


def test_a_number_a_password_or_a_code_is_never_heard_whole_nor_in_part(app, gate):
    app.model.script(say("Kept in mind."))
    run_turn(app, "my password is hunter2x#wave")
    reply = Heard(app, "What did I tell you?",
                  [think(f"They gave the card {CARD} and more. "),
                   written(gate, "The card is 4111 1111 1111\u2066 ", "1111, the word hunter2x#", "wave, the ID 1101051949123",
                           "1002X and the verification code is 48", "2913. Anything else?")])
    until(lambda: "41****11" in reply.text, 30, what="the card masked in the reasoning")
    reply.says("The card is")
    gate.release()
    reply.says("The card is 41****11, the word")
    gate.release()
    reply.says("The card is 41****11, the word ****, the ID")
    gate.release()
    reply.says("The card is 41****11, the word ****, the ID 11****02 and the verification code is")
    gate.release()
    done = reply.ended()
    assert all(part not in state for state in reply.states for part in ("4111", "hunter2x", "110105", "482"))
    assert done.reply.endswith("Anything else?")
    assert not any(secret in json.dumps(done.messages[-1]) for secret in (CARD, "hunter2x", "11010519491231002X", "482913"))


def test_words_beside_a_call_go_as_the_step_starts_and_are_no_part_of_the_reply(app, gate):
    ready = threading.Event()
    reply = Heard(app, "Plan the weekend",
                  [written(gate, "I will write a plan first. ", "Then"),
                   call("update_plan", steps=[{"step": "Pick a beach", "status": "in_progress"}])],
                  held(ready, say("Done.")))
    reply.says("I will write a plan first.")
    gate.release()
    reply.says("")
    ready.set()
    assert reply.ended().reply == "Done."


@pytest.mark.parametrize("pieces", [
    ("Let me look. <tool_", 'call>{"name": "update_plan", "arguments": {"steps": [', "]}}</tool_call>"),
    ('Let me look.\n{"name": "update_plan", ', '"arguments": {"steps": []', "}}"),
    ("Let me look.\n<｜DSM", 'L｜invoke name="update_plan">', "</｜DSML｜invoke>"),
], ids=["block", "object", "markup"])
def test_a_call_written_into_the_words_is_never_heard(app, gate, pieces):
    reply = Heard(app, "Plan the weekend", written(gate, *pieces), say("Done."))
    reply.says("Let me look.")
    gate.release(len(pieces) - 1)
    assert reply.ended().reply == "Done."
    assert not any(mark in state for state in reply.states for mark in ("<", "{", "update_plan"))


@pytest.mark.parametrize("sample", ['{\n  "tide": "low",\n  "sun": true,', '{"name": "shore", "version": 2,'])
def test_an_object_an_answer_shows_is_heard_as_it_is_written(app, gate, sample):
    reply = Heard(app, "Show me the file", written(gate, f"```json\n{sample}\n", "}\n```\nThat is all."))
    reply.says(f"```json\n{sample}")
    gate.release()
    assert reply.ended().reply.endswith("That is all.")


def test_a_pass_is_never_heard(app, gate):
    reply = Heard(app, "ok", written(gate, "PASS.", "\n"))
    gate.release()
    reply.ended()
    assert "".join(reply.states) == ""


def test_nothing_is_heard_before_the_end_under_filter_rules_of_their_own(request, model, gate):
    # Read as the app starts (test_reply_filter.py).
    rules = Path(os.environ["AGENT_HOME"]) / "data" / "output_filter.json"
    rules.parent.mkdir(parents=True, exist_ok=True)
    rules.write_text(json.dumps([{"name": "kept out", "pattern": "at the plover inn"}]), encoding="utf-8")
    reply = Heard(request.getfixturevalue("app"), "where is it?", written(gate, "Booked at the plover ", "inn."))
    gate.release()
    assert reply.ended().reply == "Booked ." and "".join(reply.states) == ""


@pytest.fixture
def asking_again(model, monkeypatch):
    """The app, asking a failed model call once more."""
    quiet_start(monkeypatch)
    served = App(Path(os.environ["AGENT_HOME"]), model, LLM_MAX_RETRIES="1").open()
    yield served
    served.close()


def test_an_answer_that_broke_off_is_heard_until_the_one_asked_for_again_has_words(asking_again, model):
    ready = threading.Event()
    reply = Heard(asking_again, "What are tide pools?", failed_choice(), held(ready, say("Tide pools fill at high water.")))
    until(lambda: len(model.asked()) == 2, 30, what="asked again")
    reply.says("partial output...")
    ready.set()
    assert reply.ended().reply == "Tide pools fill at high water."
    # Every state holds words of one or the other; the reasoning, every second state, has none.
    assert all(reply.states[::2])


def test_an_answer_cut_off_at_its_length_limit_is_heard_on_from_where_it_stopped(app, gate):
    reply = Heard(app, "What are tide pools?", cut("Tide pools fill at high "), written(gate, "water. They", " empty."))
    reply.says("Tide pools fill at high water.")
    gate.release()
    assert reply.ended().reply == "Tide pools fill at high water. They empty."


def test_a_stop_keeps_the_words_as_they_were_shown_and_the_model_is_told(app, gate):
    reply = Heard(app, "What are tide pools?", written(gate, "Tide pools fill at high water. The card is 4111 1111", " x"))
    reply.says("Tide pools fill at high water. The card is")
    assert app.post("/api/chat/stop", {"chat": "main"}).json() == {"stopped": True}
    reply.ended()
    asked, said = app.get("/api/chat/history").json()["messages"]
    assert said["text"] == "Tide pools fill at high water. The card is" and said["stopped"] is True
    assert "failed" not in asked and "pending" not in asked
    after = run_turn(app, "Go on", say("They empty at low water."))
    (kept,) = [m["content"] for m in after.asked()[0]["messages"] if m["role"] == "assistant"]
    assert kept.startswith(said["text"]) and "This reply was stopped here" in kept and "4111" not in kept


def test_a_stop_after_steps_keeps_the_words_of_the_answer_alone_with_the_steps_done(app, gate):
    code = "Here it is:\n\n```python\nimport csv"
    reply = Heard(app, "Plan the weekend",
                  [text("Let me plan it first."), call("update_plan", steps=[{"step": "Pick a beach", "status": "in_progress"}])],
                  written(gate, code + "\n", "x"))
    reply.says(code)
    app.post("/api/chat/stop", {"chat": "main"})
    reply.ended()
    said = app.get("/api/chat/history").json()["messages"][-1]
    # No line of the app's in the code block the words left open.
    assert said["text"] == code and said["stopped"] is True and [step["tool"] for step in said["trace"]] == ["plan"]


def test_a_reply_the_page_gave_up_on_keeps_its_words_too(app, gate):
    reply = Heard(app, "What are tide pools?", written(gate, "Tide pools fill at high water. ", "x"))
    reply.says("Tide pools fill at high water.")
    app.post("/api/chat/stop", {"chat": "main", "why": "timeout"})
    reply.ended()
    assert app.get("/api/chat/history").json()["messages"][-1]["text"] == "Tide pools fill at high water."


def test_a_stop_before_any_word_leaves_the_message_to_be_sent_again(app, gate):
    ready = threading.Event()
    reply = Heard(app, "What are tide pools?", held(ready, text("late")))
    app.post("/api/chat/stop", {"chat": "main"})
    ready.set()
    reply.ended()
    (asked,) = app.get("/api/chat/history").json()["messages"]
    assert asked["failed"] == "stopped"
