"""A reasoning model's reply is read as it is written (`stream`): the page hears the reasoning while the reply is
under way (GET /api/chat/thinking), the reply is kept as before, and a service that refuses the stream is asked
whole."""
from __future__ import annotations

import json
import threading

import pytest
from harness.app import TOKEN
from harness.model import call, fail, paused, say, think
from harness.turn import run_turn

from mibo.app import welcome
from mibo.model import abilities, llmstream
from mibo.model.endpoints import chat_completions_url

REASONING = "17 x 23 is 17 x 20 and 17 x 3, so 340 + 51 = 391."


@pytest.fixture
def thinks(app):
    """The model's ability record as the start's measure writes it for one seen to think."""
    url = chat_completions_url(app.model.url)
    record = {"url": url, "model": "scripted", "thinking": "yes", "context": 400_000,
              "thinking_detail": {"param": "reasoning_effort", "reasons": True}}
    path = app.home / "runtime" / abilities.FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"models": {abilities.key_of(url, "scripted"): record}}), encoding="utf-8")


def _heard(app, chat: str = "main"):
    """The page's stream of the reasoning under way, its events in turn."""
    with app._client.stream("GET", f"{app.url}/api/chat/thinking?chat={chat}", headers={welcome.TOKEN_HEADER: TOKEN},
                            timeout=60) as response:
        assert response.headers["content-type"].startswith("text/event-stream")
        for line in response.iter_lines():
            if line:
                yield json.loads(line.removeprefix("data: "))


def test_the_page_hears_the_reasoning_while_the_reply_is_under_way(app, thinks):
    gate, done = threading.Event(), {}
    sending = threading.Thread(
        target=lambda: done.update(turn=run_turn(app, "what is 17 times 23?", paused(gate, [think(REASONING),
                                                                                             say("391.")]))),
        daemon=True)
    sending.start()
    text, events = "", _heard(app)
    for event in events:
        text = event.get("text", text + event.get("textAdd", ""))
        if text == REASONING:
            break
    # All of it has come, and the model has not yet moved on to its words: the reply is not in.
    assert event["going"] and not done
    gate.set()
    list(events)
    sending.join(30)
    turn = done["turn"]
    (body,) = turn.asked()
    assert body["stream"] is True and body["stream_options"] == {"include_usage": True}
    assert turn.reply == "391."
    assert turn.entries[-1]["thinking"]["text"] == REASONING


def test_a_model_not_seen_to_think_is_read_as_it_writes_too_and_shows_no_reasoning(turn):
    # A long call of such a model: tests/parts/model_transport/test_a_reply_is_read_as_it_comes.py.
    done = turn("hello", say("Hello."))
    (body,) = done.asked()
    assert body["stream"] is True and done.reply == "Hello." and "thinking" not in done.entries[-1]


def test_a_service_that_refuses_a_stream_is_asked_whole_from_then_on(turn, thinks):
    first = turn("hello", fail(400, {"error": {"message": "this model takes no stream"}}), say("Hello."))
    second = turn("again", say("Hello again."))
    assert [body.get("stream") for body in first.asked()] == [True, None]
    assert [body.get("stream") for body in second.asked()] == [None]
    assert (first.reply, second.reply) == ("Hello.", "Hello again.")


def test_reasoning_a_model_does_not_open_is_not_its_reply(turn):
    done = turn("is 391 prime", say("Wait, 17 times 23.\nSo no.\n</think>\n\nNo, it is 17 times 23."))
    assert done.reply == "No, it is 17 times 23."
    assert done.entries[-1]["thinking"]["text"] == "Wait, 17 times 23.\nSo no."


def test_a_helpers_reasoning_is_not_shown_as_the_replys(turn, thinks):
    done = turn("look into it",
                [think("A helper can look."), call("subagent", task="Find the number.", name="finder")],
                [think("The helper's own steps."), say("It is 391.")],
                [think("The helper found it."), say("391.")])
    assert done.reply == "391."
    assert done.entries[-1]["thinking"]["text"] == "A helper can look.\n\nThe helper found it."


def test_a_chat_that_is_not_there_has_no_stream(app):
    assert app.get("/api/chat/thinking?chat=nowhere").status_code == 400


@pytest.mark.parametrize("message, said", [
    ({"reasoning_content": "so", "content": ""}, ("so", "", False)),
    ({"reasoning": "so", "content": "391"}, ("so", "391", True)),
    ({"reasoning_content": "so", "content": "", "tool_calls": [{}]}, ("so", "", True)),
    ({"content": "Let me look.", "tool_calls": [{}]}, ("", "", True)),
    ({"content": "<thi"}, ("", "", False)),
    ({"content": "<think>so"}, ("so", "", False)),
    ({"content": "<think>so</think>391"}, ("so", "391", True)),
    # The model's own template opens the block: taken for words until the tag that closes it comes.
    ({"content": "So it is.\n</think>\n\n391"}, ("So it is.", "391", True)),
    ({"content": "So it is.\n</think>"}, ("So it is.", "", True)),
    ({"content": [{"type": "thinking", "thinking": [{"type": "text", "text": "so"}]}]}, ("so", "", False)),
    ({"content": "391"}, ("", "391", True)),
])
def test_what_an_answer_holds_so_far(message, said):
    assert llmstream.so_far(message) == said
