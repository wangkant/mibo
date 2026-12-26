"""A model whose service caches a prompt only at marks (Claude's, and Alibaba's Qwen on OpenRouter) is asked with them
(mibo/model/dialects.py, cached), proved on the requests that reach the service: what is marked in one request stands
byte for byte at the head of the next, so the service reads it from its cache. An address no row knows is asked without
marks once it refuses them, and no chat is lost to them."""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path

import pytest
from harness.app import App, quiet_start
from harness.model import call, fail, say
from harness.turn import run_turn

from mibo.model import abilities, dialects, drafting
from mibo.model.llm import purpose

CLAUDE = "anthropic/claude-sonnet-5.5"
STEPS = [{"step": "pick a beach", "status": "in_progress"}]
MARK = {"type": "ephemeral"}
# How far back from a mark Anthropic looks for what an earlier request wrote.
LOOK_BACK = 20


def _marks(message: dict) -> list[dict]:
    content = message.get("content")
    return [p for p in content if "cache_control" in p] if isinstance(content, list) else []


def _bare(message: dict) -> dict:
    """The message as the model reads it: a text alone is the same as its one text part."""
    content = message.get("content")
    if isinstance(content, str):
        content = [{"type": "text", "text": content}] if content else []
    return {**message, "content": [{k: v for k, v in part.items() if k != "cache_control"} for part in content or []]}


def _heads(body: dict) -> dict[int, str]:
    """{place of a marked message: the bytes from the tools to it}: what the service writes to its cache."""
    return {n: json.dumps([body["tools"], [_bare(m) for m in body["messages"][:n + 1]]], ensure_ascii=False)
            for n, message in enumerate(body["messages"]) if _marks(message)}


def _read(body: dict, before: list[dict]) -> int:
    """The place of the last message this request finds in the cache the requests `before` it wrote; -1 for none."""
    written = {head for one in before for head in _heads(one).values()}
    return max((n for mark in _heads(body) for n in range(max(0, mark - LOOK_BACK + 1), mark + 1)
                if json.dumps([body["tools"], [_bare(m) for m in body["messages"][:n + 1]]],
                              ensure_ascii=False) in written), default=-1)


@pytest.fixture
def chat(model, monkeypatch):
    """The app on Claude through OpenRouter."""
    quiet_start(monkeypatch)
    model.dialect = "openrouter"
    monkeypatch.setattr(dialects, "HOSTS", {"127.0.0.1": "openrouter"})
    served = App(Path(os.environ["AGENT_HOME"]), model, LLM_MODEL=CLAUDE, LLM_MAX_RETRIES="0").open()
    yield served
    served.close()


def test_every_request_of_a_task_and_every_turn_reads_what_the_earlier_ones_wrote(chat):
    first = run_turn(chat, "Plan the weekend", [call("update_plan", steps=STEPS)],
                     [call("update_plan", steps=[{**STEPS[0], "status": "completed"}])], say("Planned.")).asked()
    second = run_turn(chat, "And the next one", say("Planned again.")).asked()
    third = run_turn(chat, "Thank you", say("Gladly.")).asked()
    sent = first + second + third
    assert len(sent) == 5
    for body in sent:
        # OpenRouter takes four at most, and the marks change nothing the model reads.
        assert 1 <= len(_heads(body)) <= 3
        assert all(p["cache_control"] == MARK for m in body["messages"] for p in _marks(m))
        assert body["messages"][0]["role"] == "system" and _marks(body["messages"][0])
    # Within a task each round reads all up to the result before it, the person's message and its context among it.
    asked, once, twice = first
    assert _read(once, [asked]) == 0
    assert _read(twice, [asked, once]) == len(once["messages"]) - 1
    # The system prompt and the tools hold from turn to turn, and so does the chat but its newest exchange.
    assert _read(second[0], first) == 0
    assert _read(third[0], first + second) == len(second[0]["messages"]) - 2 > 0
    # The person's newest message carries the turn's changing context: nothing is written there for one answer.
    assert not any(_marks(body["messages"][-1]) for body in (asked, second[0], third[0]))
    # Every request with one head goes to the upstream that holds it.
    assert len({body["session_id"] for body in sent}) == 1


def test_a_request_without_tools_is_not_written_to_the_cache(chat):
    done = run_turn(chat, "hello", say("Hello."))
    inner = [r["body"] for r in chat.model.requests if "body" in r and not r["body"].get("tools")]
    assert done.reply == "Hello."
    assert not any(_marks(m) for body in inner for m in body["messages"])
    assert not any("session_id" in body for body in inner)


@pytest.mark.parametrize("url, model, marked", [
    ("https://openrouter.ai/api/v1", CLAUDE, True),
    ("https://openrouter.ai/api/v1", "qwen/qwen3.8-flash", True),
    ("https://openrouter.ai/api/v1", "deepseek/deepseek-v4.1-flash", False),
    ("https://openrouter.ai/api/v1", "openrouter/free", False),
    ("http://localhost:4000/v1", "claude-opus-5-5", True),
    ("http://localhost:4000/v1", "qwen3", False),
    ("https://api.anthropic.com/v1", "claude-haiku-5-5", False),
    ("https://ai-gateway.vercel.sh/v1", CLAUDE, False),
    ("https://dashscope.aliyuncs.com/compatible-mode/v1", "qwen-plus", False),
    ("https://api.openai.com/v1", "gpt-6-luna", False)])
def test_only_a_model_cached_at_marks_is_sent_them(url, model, marked):
    assert dialects.caches(url, model) is marked


def test_a_gateway_that_places_the_marks_itself_is_told_to():
    payload = {"model": CLAUDE, "messages": [{"role": "user", "content": "hi"}]}
    dialects.prepare(payload, "https://ai-gateway.vercel.sh/v1", None)
    assert payload["providerOptions"] == {"gateway": {"caching": "auto"}}


def test_words_are_marked_and_pictures_and_empty_messages_left_as_they_are():
    picture = {"type": "image_url", "image_url": {"url": "data:image/png;base64,AA=="}}
    messages = [{"role": "system", "content": "You help."},
                {"role": "user", "content": [{"type": "text", "text": "Look."}, picture]},
                {"role": "assistant", "content": ""},
                {"role": "user", "content": "And now?"}]
    payload = {"model": CLAUDE, "tools": [abilities._TOOL], "messages": messages}
    before = json.dumps(payload)
    system, shown, empty, newest = dialects.cached(payload, "http://localhost:4000/v1")["messages"]
    assert system["content"] == [{"type": "text", "text": "You help.", "cache_control": MARK}]
    assert shown["content"] == [{"type": "text", "text": "Look.", "cache_control": MARK}, picture]
    assert (empty, newest) == tuple(messages[2:])
    assert json.dumps(payload) == before


def _asked(model, caller, times: int = 1) -> list[dict]:
    async def run():
        with purpose("other"):
            for _ in range(times):
                message = await caller.tool_round("You help.", [{"role": "user", "content": "Call get_time."}],
                                                  caller.model, [abilities._TOOL], timeout=30)
                assert message["tool_calls"]
    asyncio.run(run())
    return [r["body"] for r in model.asked()]


def _marked(body: dict) -> bool:
    return any(_marks(m) for m in body["messages"])


@pytest.mark.parametrize("status, words", [
    (400, "messages.0.content.0.cache_control: Extra inputs are not permitted"),
    (400, "tool messages must have string content"), (422, "bad body"), (500, "cannot unmarshal array")])
def test_a_relay_that_takes_no_marks_is_asked_without_them_from_then_on(model, tmp_path, status, words):
    model.script(fail(status, {"error": {"message": words}}), call("get_time"), call("get_time"))
    caller = drafting.client(model.url, "k", "claude-opus-5-5", drafting.PageTally(tmp_path / "usage.json"), tmp_path)
    assert [_marked(body) for body in _asked(model, caller, times=2)] == [True, False, False]


def _rounds(caller, count: int) -> None:
    """`count` rounds of one task, each with the results of those before it."""
    async def run():
        messages = [{"role": "user", "content": "Call get_time."}]
        with purpose("other"):
            for _ in range(count):
                message = await caller.tool_round("You help.", messages, caller.model, [abilities._TOOL], timeout=30)
                messages += [message, {"role": "tool", "tool_call_id": message["tool_calls"][0]["id"], "content": "9:00"}]
    asyncio.run(run())


def test_a_relay_that_takes_marks_but_not_on_a_result_does_not_end_the_task(model, tmp_path):
    model.script(call("get_time"), fail(400, {"error": {"message": "tool messages must have string content"}}),
                 call("get_time"), call("get_time"))
    caller = drafting.client(model.url, "k", "claude-opus-5-5", drafting.PageTally(tmp_path / "usage.json"), tmp_path)
    _rounds(caller, 3)
    assert [_marked(r["body"]) for r in model.asked()] == [True, True, False, False]


def test_a_request_refused_without_marks_too_does_not_cost_them(model, tmp_path):
    broken = {"error": {"message": "something in the request is wrong"}}
    model.script(fail(400, broken), fail(400, broken), call("get_time"), call("get_time"))
    caller = drafting.client(model.url, "k", "claude-opus-5-5", drafting.PageTally(tmp_path / "usage.json"), tmp_path)

    async def run():
        # A reply, read as it comes: asked without marks, then whole, which is what this address wanted.
        with purpose("reply"):
            for _ in range(2):
                await caller.tool_round("You help.", [{"role": "user", "content": "Call get_time."}], caller.model,
                                        [abilities._TOOL], timeout=30)
    asyncio.run(run())
    assert [(_marked(r["body"]), bool(r["body"].get("stream"))) for r in model.asked()] == [
        (True, True), (False, True), (False, False), (True, False)]


def test_a_refusal_of_something_else_does_not_cost_the_marks(model, tmp_path):
    model.script(fail(400, {"error": {"message": "Unsupported parameter: 'max_tokens'. Use 'max_completion_tokens'."}}),
                 call("get_time"), call("get_time"))
    caller = drafting.client(model.url, "k", "claude-opus-5-5", drafting.PageTally(tmp_path / "usage.json"), tmp_path)
    sent = _asked(model, caller, times=2)
    assert [_marked(body) for body in sent] == [True, True, True] and "max_completion_tokens" in sent[1]


def test_an_outage_of_a_service_that_took_marks_is_an_outage(model, tmp_path):
    import openai

    model.script(call("get_time"), fail(400, {"error": {"message": "something broke"}}), call("get_time"))
    caller = drafting.client(model.url, "k", "claude-opus-5-5", drafting.PageTally(tmp_path / "usage.json"), tmp_path)
    _asked(model, caller)
    with pytest.raises(openai.APIStatusError):
        _asked(model, caller)
    assert [_marked(body) for body in _asked(model, caller)] == [True, True, True]


def test_the_reviewers_unchanged_head_is_marked_and_nothing_after_it():
    payload = {"model": CLAUDE, "messages": [{"role": "system", "content": "You review."}, {"role": "user", "content": "go to the shop"},
                                             {"role": "user", "content": "press Grey"}]}
    sent = dialects.cached(payload, "https://openrouter.ai/api/v1", repeats=True)
    assert [bool(_marks(message)) for message in sent["messages"]] == [True, False, False] and sent["session_id"]
    assert dialects.cached(payload, "https://openrouter.ai/api/v1") is payload
