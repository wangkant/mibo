"""A fault of the app's own in a turn. The blocks of the turn's context that are beside the message (their memory,
their earlier chats, the day; the finds are in recommend/test_finds_in_chat.py) are read from data kept over many
versions: when one cannot be built the turn is answered without it, as it is with memory paused, and the log says
where it failed. A fault anywhere else in the turn leaves the message unanswered with a line of its own, which
names the app; the line that names the key, the balance and the network is for a model that did not answer."""
from __future__ import annotations

import pytest
from harness.model import fail, say

from mibo import today, turnctx
from mibo.retrieval import Retrieval


def _broken(*args, **kwargs):
    raise KeyError("src:ted-talks")


@pytest.mark.parametrize("what, owner, name", [
    ("memory", Retrieval, "_person_block"),
    ("past chats", Retrieval, "_past_block"),
    ("day", today, "Day"),
    ("day", today.Day, "fill"),
])
def test_a_block_beside_the_message_that_cannot_be_built_is_left_out_and_the_message_is_answered(
        turn, monkeypatch, caplog, what, owner, name):
    monkeypatch.setattr(owner, name, _broken)
    with caplog.at_level("WARNING", logger="agent"):
        done = turn("what shall we cook tonight?", say("Noodles."))
    assert done.status == 200 and done.reply == "Noodles."
    assert f"the turn's {what} could not be built" in caplog.text and "KeyError: 'src:ted-talks'" in caplog.text
    assert "the turn failed" not in caplog.text and "model call failed" not in caplog.text


def _failure(app, text: str) -> tuple:
    answer = app.post("/api/chat", {"text": text, "chat": "main", "attachments": []}, timeout=300)
    return answer.status_code, answer.json(), app.get("/api/chat/history").json()["messages"][-1].get("failed")


def test_a_fault_of_the_apps_own_is_reported_as_the_apps_and_a_model_that_fails_as_the_models(
        app, turn, monkeypatch, caplog):
    with monkeypatch.context() as broken, caplog.at_level("WARNING", logger="agent"):
        broken.setattr(turnctx, "lines", _broken)
        assert _failure(app, "hello") == (502, {"error": "app_failed"}, "app_failed")
    assert "the turn failed in the app: KeyError('src:ted-talks')" in caplog.text and "Traceback" in caplog.text
    assert "model call failed" not in caplog.text
    # The same message, sent again once the fault is gone, is answered.
    assert turn("hello", say("Hi.")).reply == "Hi."
    app.model.script(fail(500))
    assert _failure(app, "and now?") == (502, {"error": "chat_failed"}, "chat_failed")
    assert "model call failed" in caplog.text
