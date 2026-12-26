"""Every round of a reply is read as it is written (`stream`), whether or not the model is known to reason: the
service's silence is then timed between pieces, so a long tool argument is not cut at the read timeout and asked for
again. A model not known to reason has a refused request read as the stream's refusal when the service says so; a 400
that names nothing is asked whole once, the stream's refusal when that is answered and the request's own fault, with
nothing learned, when it is not. A 400 the app knows the cause of is asked once."""
from __future__ import annotations

import asyncio
import json
import os
import threading
import types
from pathlib import Path

import httpx2
import openai
import pytest
from harness.app import KEY, App, quiet_start
from harness.folders import granted
from harness.model import MODEL, call, fail, paused, say
from harness.turn import run_turn

from mibo.model import abilities, drafting, llm, llmstream
from mibo.model.endpoints import chat_completions_url

# Longer than one piece of anything: the harness sends a call's arguments in two halves.
LONG = "".join(f"Line {n} of the report.\n" for n in range(400))


@pytest.fixture
def backed(model, monkeypatch):
    """The app with a backup model beside the scripted one, both on the scripted service."""
    quiet_start(monkeypatch)
    served = App(Path(os.environ["AGENT_HOME"]), model, LLM_MAX_RETRIES="2", LLM_FALLBACK_MODEL="backup").open()
    yield served
    served.close()


def thinks(app) -> None:
    """The model's ability record as the start's measure writes it for one seen to think."""
    url = chat_completions_url(app.model.url)
    path = app.home / "runtime" / abilities.FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"models": {abilities.key_of(url, MODEL): {
        "url": url, "model": MODEL, "thinking": "yes", "thinking_detail": {"param": "reasoning_effort", "reasons": True}}}}),
        encoding="utf-8")


def streams(done) -> list:
    """Whether each reply request of a turn asked for a stream, in order."""
    return [body.get("stream") for body in done.asked()]


def test_a_long_file_written_in_one_call_by_a_model_not_seen_to_think_comes_as_a_stream(app, turn, tmp_path):
    folder = tmp_path / "work"
    folder.mkdir()
    granted(app, folder)
    done = turn("write the report", call("write_file", path="report.md", content=LONG, folder=str(folder)),
                say("Written."))
    assert streams(done) == [True, True]
    assert all(body["stream_options"] == {"include_usage": True} for body in done.asked())
    assert (folder / "report.md").read_text(encoding="utf-8") == LONG
    assert done.reply == "Written." and "thinking" not in done.entries[-1]


def test_a_400_whose_cause_is_known_is_not_asked_again_whole_by_a_model_not_seen_to_think(backed):
    run_turn(backed, "hi", say("Hi."))
    refused = run_turn(backed, "hello", fail(400, {"error": {"message": "Input data may contain inappropriate content."}}),
                       say("From the backup."))
    assert [body["model"] for body in refused.asked()] == ["scripted", "backup"]
    assert streams(refused) == [True, True]
    # Nothing was learned of the stream from it.
    assert streams(run_turn(backed, "and now?", say("Back."))) == [True]


# A proxy's wording: its "upstream" does not name the stream.
UNNAMED = {"error": {"message": "bad response status code 400 from upstream"}}


def test_a_400_that_names_nothing_is_asked_again_whole_and_remembered_once_that_is_answered(backed):
    run_turn(backed, "hi", say("Hi."))
    first = run_turn(backed, "hello", fail(400, UNNAMED), say("Hello."))
    second = run_turn(backed, "again", say("Hello again."))
    assert [body["model"] for body in first.asked()] == ["scripted", "scripted"]
    assert streams(first) == [True, None] and streams(second) == [None]
    assert (first.reply, second.reply) == ("Hello.", "Hello again.")


def test_a_400_that_names_nothing_and_is_refused_whole_too_is_the_requests_own_fault(backed):
    run_turn(backed, "hi", say("Hi."))
    refused = run_turn(backed, "hello", fail(400, UNNAMED), fail(400, UNNAMED), say("From the backup."))
    # Whole once, and no more: then the backup, as for any request refused for itself.
    assert [body["model"] for body in refused.asked()] == ["scripted", "scripted", "backup"]
    assert streams(refused) == [True, None, True]
    # Nothing was learned of the stream from it.
    assert streams(run_turn(backed, "and now?", say("Back."))) == [True]


def test_a_request_refused_whole_too_fails_with_the_words_it_was_first_refused_in(model, tmp_path):
    caller = drafting.page_client(tmp_path, {"LLM_BASE_URL": model.url, "LLM_API_KEY": KEY, "LLM_MODEL": MODEL})
    url = chat_completions_url(model.url)
    model.script(fail(400, {"error": {"message": "the first refusal"}}),
                 fail(400, {"error": {"message": "the second refusal"}}))
    with llm.purpose("reply"), pytest.raises(openai.APIStatusError, match="the first refusal"):
        asyncio.run(caller.post(url, KEY, {"model": MODEL, "messages": [{"role": "user", "content": "hi"}]},
                                timeout=10, shown=True))
    assert [one["body"].get("stream") for one in model.asked()] == [True, None]
    assert ("stream", url, MODEL) not in caller.quirks


def test_a_failure_that_is_no_400_is_not_asked_again_whole(backed):
    run_turn(backed, "hi", say("Hi."))
    failed = run_turn(backed, "hello", *[fail(500)] * 3, say("From the backup."))
    assert None not in streams(failed) and failed.reply == "From the backup."
    assert streams(run_turn(backed, "and now?", say("Back."))) == [True]


def test_a_400_that_names_the_stream_is_asked_again_whole_and_remembered(backed):
    run_turn(backed, "hi", say("Hi."))
    first = run_turn(backed, "hello", fail(400, {"error": {"message": "stream is not supported for this model"}}),
                     say("Hello."))
    second = run_turn(backed, "again", say("Hello again."))
    assert [body["model"] for body in first.asked()] == ["scripted", "scripted"]
    assert streams(first) == [True, None] and streams(second) == [None]
    assert (first.reply, second.reply) == ("Hello.", "Hello again.")


def test_a_model_that_reasons_unseen_is_not_asked_again_while_it_thinks(model, monkeypatch):
    # A service that shows no reasoning says nothing between the start of its answer and the first word: asked again
    # after the wait for an answer to begin, it was paid for the same thinking three times.
    quiet_start(monkeypatch)
    app = App(Path(os.environ["AGENT_HOME"]), model, LLM_MAX_RETRIES="2", LLM_TIMEOUT_S="1").open()
    try:
        thinks(app)
        gate = threading.Event()
        threading.Timer(2.5, gate.set).start()
        done = run_turn(app, "hello", paused(gate, say("Hi.")))
        assert done.reply == "Hi." and len(done.asked()) == 1
    finally:
        app.close()


def test_a_service_that_only_says_it_is_still_there_is_not_waited_for_without_end(monkeypatch):
    # Comments keep a stream's connection open while a request waits for its turn (llmstream.QUEUED_S).
    monkeypatch.setattr(llmstream, "QUEUED_S", 0.05)

    class Stream:
        response = httpx2.Response(200, headers={"content-type": "text/event-stream"},
                                   request=httpx2.Request("POST", "http://127.0.0.1/v1", extensions={"timeout": {}}))

        async def __aiter__(self):
            await asyncio.sleep(30)
            yield None

        async def close(self) -> None:
            pass

    async def create(**args):
        return Stream()
    with pytest.raises(openai.APITimeoutError):
        asyncio.run(asyncio.wait_for(llmstream.completion(types.SimpleNamespace(create=create), {}, 1, lambda *_: None), 10))


def test_a_stream_handed_on_under_another_content_type_is_still_read():
    # 2026-12-12: a relay that answered a streamed request with the service's events labelled application/json
    # ended every turn at once, the events read as one JSON body.
    events = (b'data: {"id":"c1","choices":[{"index":0,"delta":{"role":"assistant","content":"Hel"}}]}\n\n'
              b'data: {"choices":[{"index":0,"delta":{"content":"lo"},"finish_reason":"stop"}],'
              b'"usage":{"prompt_tokens":3,"completion_tokens":2}}\n\ndata: [DONE]\n\n')
    body = llmstream.answered_whole(events)
    assert body["choices"][0]["message"]["content"] == "Hello" and body["usage"]["completion_tokens"] == 2
    assert llmstream.answered_whole(b'{"choices": []}') == {"choices": []}
    assert llmstream.answered_whole(b'data: {"error":{"message":"no"}}\n\n') == {"error": {"message": "no"}}
    with pytest.raises(ValueError):
        llmstream.answered_whole(b"<html>bad gateway</html>")
