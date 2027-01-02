"""A message typed while a reply is under way goes to that reply once its current calls end (workspace.steer,
surface.heard), as Claude Code passes a message queued while tools run and Codex a pending steer: it joins the chat after
the step it came behind and before the answer, and later turns read it where it came. Typed while the answer is written,
or taken back, or sent to another reply, it is not read and the page sends it after the reply; a stop still stops."""
from __future__ import annotations

import json
import threading

import pytest
from harness.home import holding, restarted
from harness.model import call, hang, held, say
from harness.wait import until

BLUE = "Make the chart blue"
PLAN = [{"step": "Read the tide table", "status": "in_progress"}, {"step": "Draw the chart", "status": "pending"}]


class Sent(threading.Thread):
    """A message posted as the page posts it, with the page's mark of it."""

    def __init__(self, app, text: str, mark: str = "first") -> None:
        super().__init__(daemon=True)
        self.app, self.mark, self.text, self.answer = app, mark, text, None
        self.start()

    def run(self) -> None:
        self.answer = self.app.post("/api/chat", {"text": self.text, "chat": "main", "attachments": [], "mark": self.mark})

    def steer(self, text: str, ident: str = "s1", mark: str | None = None) -> dict:
        return self.app.post("/api/chat/steer", {"chat": "main", "mark": self.mark if mark is None else mark,
                                                 "id": ident, "text": text}).json()

    def withdraw(self, ident: str = "s1") -> dict:
        return self.app.post("/api/chat/steer", {"chat": "main", "mark": self.mark, "id": ident, "withdraw": True}).json()

    def ended(self) -> dict:
        self.join(30)
        assert not self.is_alive()
        return self.answer.json()


@pytest.fixture
def gate():
    value = threading.Event()
    yield value
    value.set()


def _asked(app) -> list[str]:
    return [json.dumps(one["body"]["messages"], ensure_ascii=False) for one in app.model.asked()]


def _messages(app) -> list[dict]:
    return app.get("/api/chat/history").json()["messages"]


def _under_way(app, gate, *after) -> Sent:
    """A reply whose first round, a plan, waits for `gate`; `after` are its later rounds."""
    app.model.script(held(gate, call("update_plan", steps=PLAN)), *after)
    sent = Sent(app, "Chart the tides")
    until(lambda: len(app.model.asked()) == 1, 10, 0.02, "the reply under way")
    return sent


def test_a_message_sent_during_a_step_reaches_the_reply_after_it_and_before_its_answer(app, turn, gate):
    sent = _under_way(app, gate, say("The chart is drawn in blue."))
    assert sent.steer(BLUE) == {"ok": True}
    gate.set()
    assert sent.ended()["reply"] == "The chart is drawn in blue."
    first, second = _asked(app)
    assert BLUE not in first and BLUE in second
    said = _messages(app)
    assert [m["text"] for m in said] == ["Chart the tides", BLUE, "The chart is drawn in blue."]
    assert said[1]["steer"] == "s1" and said[1]["role"] == "user"
    # The next turn reads it where it came, after the step it came behind.
    later = turn("Thanks", say("You are welcome."))
    history = json.dumps(later.asked()[0]["messages"], ensure_ascii=False)
    assert history.index("Chart the tides") < history.index(BLUE) < history.index("The chart is drawn in blue.")


def test_a_message_sent_while_the_answer_is_written_waits_for_the_next_turn(app, gate):
    app.model.script(held(gate, say("Low tide is at six.")))
    sent = Sent(app, "When is low tide?")
    until(lambda: len(app.model.asked()) == 1, 10, 0.02, "the reply under way")
    assert sent.steer(BLUE) == {"ok": True}
    gate.set()
    assert sent.ended()["reply"] == "Low tide is at six."
    assert len(app.model.asked()) == 1 and BLUE not in _asked(app)[0]
    assert [m["text"] for m in _messages(app)] == ["When is low tide?", "Low tide is at six."]
    # Nothing is taken once that reply is over.
    assert sent.steer(BLUE, "s2") == {"ok": False}


def test_a_message_taken_back_before_the_step_ends_is_not_read(app, gate):
    sent = _under_way(app, gate, say("The chart is drawn."))
    assert sent.steer(BLUE) == {"ok": True}
    assert sent.withdraw() == {"ok": True}
    assert sent.withdraw() == {"ok": False}
    gate.set()
    sent.ended()
    assert all(BLUE not in said for said in _asked(app)) and BLUE not in [m["text"] for m in _messages(app)]


def test_a_message_for_another_reply_or_for_none_is_refused(app, gate):
    assert app.post("/api/chat/steer", {"chat": "main", "mark": "first", "id": "s0", "text": BLUE}).json() == {"ok": False}
    sent = _under_way(app, gate, say("The chart is drawn."))
    assert sent.steer(BLUE, mark="an earlier message") == {"ok": False}
    assert sent.steer("   ", "s2") == {"ok": False}
    gate.set()
    sent.ended()
    assert all(BLUE not in said for said in _asked(app))


def test_a_stop_still_stops_the_reply_and_the_words_it_did_not_read_go_nowhere(app):
    app.model.script(hang())
    sent = Sent(app, "Chart the tides")
    until(lambda: len(app.model.asked()) == 1, 10, 0.02, "the reply under way")
    assert sent.steer(BLUE) == {"ok": True}
    assert app.post("/api/chat/stop", {"chat": "main", "mark": sent.mark}).json() == {"stopped": True}
    assert sent.ended().get("stopped") is True
    assert BLUE not in [m["text"] for m in _messages(app)] and sent.steer(BLUE, "s2") == {"ok": False}


def test_words_the_reply_read_leave_the_kept_box_and_those_it_did_not_stay_the_replys(app, gate):
    # The page keeps its queue with the chat (chatdraft.js), each row given to the reply with its steer.
    row = {"text": BLUE, "pasted": [], "reply_to": "", "choices": [], "files": [], "queued": True}
    sent = _under_way(app, gate, say("The chart is drawn in blue."))
    assert sent.steer(BLUE) == {"ok": True}
    kept = [{**row, "steer": "s1"}, {**row, "text": "And label it", "steer": "s2"}]
    assert app.post("/api/chat/draft", {"chat": "main", "box": "window", "said": kept}).json() == {"ok": True}
    gate.set()
    sent.ended()
    # Read, it stands in the chat alone; one the reply never had is still in the box, as the page left it.
    said = app.get("/api/chat/draft?chat=main&box=window").json()["said"]
    assert [(m["text"], m["steer"]) for m in said] == [("And label it", "s2")]


def test_a_card_number_sent_into_a_reply_is_heard_by_it_and_kept_nowhere(app, turn, gate):
    card = "4111 1111 1111 1111"
    sent = _under_way(app, gate, say("Noted."))
    assert sent.steer(f"My card is {card}") == {"ok": True}
    gate.set()
    sent.ended()
    assert card in _asked(app)[1]
    later = turn("Thanks", say("You are welcome."))
    assert card not in json.dumps(later.asked(), ensure_ascii=False)
    # As the app leaves its home once it closes.
    restarted(app).close()
    assert holding(app.home, [card, card.replace(" ", "")]) == {card: [], card.replace(" ", ""): []}
