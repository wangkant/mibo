"""What a DeepSeek model needs on the wire, on DeepSeek's own service or behind a relay (mibo/model/dialects.py), against
the scripted model in its DeepSeek mode, which refuses as DeepSeek documents: a request that thinks, carries tools
and has an assistant message without `reasoning_content` is answered 400, and so is a forced tool call while
thinking. Every assistant message of such a request carries reasoning (its own, else LiteLLM's placeholder), a
relay's `reasoning` goes back as `reasoning_content`, a forced call is asked as `auto` at once, a request sent with
thinking off gets nothing new, and an answer DeepSeek stopped for want of capacity is handed on as an outage. The
catalogue finds a relay's dated model by its name, for its window alone."""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path

import pytest
from harness.app import KEY, App, quiet_start
from harness.model import call, say
from harness.turn import run_turn

from mibo.model import abilities, context, dialects, drafting, llm, modelcatalog
from mibo.model.endpoints import chat_completions_url
from mibo.model.llm import purpose

# A DeepSeek model under a relay's own name for it, on a host that is not DeepSeek's.
NAME = "deepseek-v4.1-flash-1017"
STEPS = [{"step": "pick a beach", "status": "in_progress"}]
# What the ability check keeps for a model it saw think, with the spelling it took and the off switch honoured.
THINKS = {"thinking": "yes", "thinking_detail": {"reasons": True, "off": True, "param": "reasoning_effort"}}


def _record(runtime: Path, url: str, **rec) -> None:
    runtime.mkdir(parents=True, exist_ok=True)
    (runtime / abilities.FILE).write_text(json.dumps({"models": {abilities.key_of(url, NAME): {
        "url": url, "model": NAME, "tools": "yes", **rec}}}), encoding="utf-8")


@pytest.fixture
def opened(model, monkeypatch):
    """open(dialect, **settings) -> the app with the DeepSeek-named model, the stand-in in that mode, the model
    measured to think."""
    apps: list[App] = []

    def open_app(dialect: str = "deepseek", **settings) -> App:
        quiet_start(monkeypatch)
        model.dialect = dialect
        home = Path(os.environ["AGENT_HOME"])
        _record(home / "runtime", chat_completions_url(model.url), **THINKS)
        apps.append(App(home, model, LLM_MODEL=NAME, LLM_MAX_RETRIES="0", **settings).open())
        return apps[-1]
    yield open_app
    for app in apps:
        app.close()


def _carried(body: dict) -> list:
    """The reasoning each assistant message of a request carries."""
    return [m.get("reasoning_content") for m in body["messages"] if m.get("role") == "assistant"]


@pytest.mark.parametrize("dialect", ["deepseek", "deepseek-relay"])
def test_a_second_turn_with_tools_carries_every_earlier_answers_reasoning(opened, dialect):
    app = opened(dialect)
    first = run_turn(app, "Plan the weekend", [call("update_plan", steps=STEPS)], say("Planned."))
    second = run_turn(app, "And the next one", [call("update_plan", steps=STEPS)], say("Planned again."))
    assert (first.reply, second.reply) == ("Planned.", "Planned again.")
    # Within a turn the round's own reasoning goes back, also when the relay named it `reasoning`.
    assert _carried(first.asked()[1]) == ["Thought it over."]
    # The earlier turn's answer has no reasoning kept: LiteLLM's placeholder stands in for it.
    opening, again = second.asked()
    assert dialects.PLACEHOLDER in _carried(opening) and all(_carried(opening))
    assert _carried(again)[-1] == "Thought it over." and all(_carried(again))


def _caller(model, tmp_path: Path) -> llm.ModelClient:
    return drafting.client(model.url, KEY, NAME, drafting.PageTally(tmp_path / "runtime" / "usage.json"),
                           tmp_path / "runtime")


def _exchange(caller, convo: list, *, reply: bool = True, choice: str = "auto") -> dict | None:
    async def run():
        with purpose("reply" if reply else "other"):
            return await caller.tool_round("You help.", convo, NAME, [abilities._TOOL], timeout=30, choice=choice)
    return asyncio.run(run())


def test_a_call_the_app_made_before_the_model_first_answered_carries_the_placeholder(model, tmp_path):
    model.dialect = "deepseek"
    _record(tmp_path / "runtime", chat_completions_url(model.url), **THINKS)
    convo = [{"role": "assistant", "content": None, "tool_calls": [
                 {"id": "front_0", "type": "function", "function": {"name": "get_time", "arguments": "{}"}}]},
             {"role": "tool", "tool_call_id": "front_0", "content": "12:00"}]
    model.script(say("It is noon."))
    message = _exchange(_caller(model, tmp_path), [*convo, {"role": "user", "content": "What time is it?"}])
    assert message["content"] == "It is noon."
    (sent,) = model.asked()
    assert _carried(sent["body"]) == [dialects.PLACEHOLDER]
    # The turn's own messages are left as they were.
    assert "reasoning_content" not in convo[0]


def test_a_forced_call_while_thinking_is_asked_as_auto_without_a_refused_call_first(model, tmp_path):
    model.dialect = "deepseek"
    _record(tmp_path / "runtime", chat_completions_url(model.url), **THINKS)
    model.script(call("get_time"))
    message = _exchange(_caller(model, tmp_path), [{"role": "user", "content": "Call get_time."}], choice="required")
    assert message["tool_calls"][0]["function"]["name"] == "get_time"
    (sent,) = model.asked()
    assert sent["body"]["tool_choice"] == "auto"


@pytest.mark.parametrize("off_honoured", [True, False])
def test_a_request_sent_with_thinking_off_gets_nothing_new_unless_the_check_saw_the_switch_ignored(
        model, tmp_path, off_honoured):
    _record(tmp_path / "runtime", chat_completions_url(model.url), **{
        **THINKS, "thinking_detail": {**THINKS["thinking_detail"], "off": off_honoured}})
    model.script(call("get_time"))
    earlier = [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "Hello."},
               {"role": "user", "content": "Call get_time."}]
    _exchange(_caller(model, tmp_path), earlier, reply=False, choice="required")
    (sent,) = model.asked()
    assert sent["body"]["thinking"] == {"type": "disabled"}
    if off_honoured:
        assert _carried(sent["body"]) == [None] and sent["body"]["tool_choice"] == "required"
    else:
        # The service thinks whatever the switch says: the request is made as for thinking on.
        assert _carried(sent["body"]) == [dialects.PLACEHOLDER] and sent["body"]["tool_choice"] == "auto"


def test_an_answer_stopped_for_want_of_capacity_is_handed_to_the_backup_as_an_outage(opened):
    app = opened(LLM_FALLBACK_MODEL="backup")
    done = run_turn(app, "hello", {"content": "", "finish": "insufficient_system_resource"}, say("From the backup."))
    assert done.status == 200 and done.reply == "From the backup."
    assert [body["model"] for body in done.asked()] == [NAME, "backup"]


def test_the_family_is_known_by_its_host_or_by_its_models_name():
    relay = "https://relay.example/v1/chat/completions"
    assert dialects.family("https://api.deepseek.com/chat/completions", "any-name") == dialects.DEEPSEEK
    for name in (NAME, "deepseek/deepseek-v4.1-flash", "deepseek-ai/DeepSeek-V4-Flash", "Pro/deepseek-ai/DeepSeek-V4"):
        assert dialects.family(relay, name) == dialects.DEEPSEEK, name
    for name in ("gpt-luna", "qwen-plus", "mydeepseek-v4", "deepseekish"):
        assert dialects.family(relay, name) == "", name


@pytest.fixture
def listed(monkeypatch, tmp_path):
    """A catalogue that lists DeepSeek's model under another service, a dated model beside its undated one, and a
    model whose name ends in digits."""
    path = tmp_path / "catalogue.json"
    line = {"tool_call": True, "reasoning": True, "reasoning_options": [{"type": "toggle"}], "temperature": True,
            "images": False, "cost": [1.0, 2.0, None]}
    path.write_text(json.dumps({"providers": {
        "elsewhere": {"api": "https://elsewhere.example/v1", "models": {
            "deepseek-v4.1-flash": {**line, "context": 1_000_000},
            "deepseek-v4": {**line, "context": 128_000},
            "x-model": {**line, "context": 100_000},
            "x-model-1017": {**line, "context": 200_000}}},
        "router": {"api": "https://router.example/api/v1", "models": {
            "deepseek/deepseek-v4.1-flash": {**line, "context": 1_048_576}}}}}), encoding="utf-8")
    monkeypatch.setattr(modelcatalog, "PATH", path)


RELAY = "https://relay.example/v1/chat/completions"


def test_a_relays_dated_model_gets_the_window_of_its_catalogued_name_and_nothing_else(listed):
    for name in (NAME, "deepseek/" + NAME, "DeepSeek-V4.1-Flash"):
        rec = abilities.record(None, RELAY, name)
        # Of the services that list it, the smaller window.
        assert context.window(rec) == (1_000_000, "catalogue"), name
    # Not its prices, nor what the host lookup feeds the request's spelling (ModelClient.thinking_verdict, temperature).
    assert modelcatalog.price(RELAY, NAME) is None and modelcatalog.entry(RELAY, NAME) is None
    assert not modelcatalog.fixed_temperature(RELAY, NAME)


@pytest.mark.parametrize("name", ["deepseek-v4.1-flash-lite", "deepseek-v4.1-flashy-1017", "deepseek-v4-1017b",
                                  "deepseek-v4.1-flash-2048", "deepseek-v4.1"])
def test_a_name_that_only_looks_like_a_listed_one_stays_unmatched(listed, name):
    assert abilities.record(None, RELAY, name) is None


def test_a_dated_model_the_catalogue_lists_is_its_own_line(listed):
    assert context.window(abilities.record(None, RELAY, "x-model-1017")) == (200_000, "catalogue")
    assert context.window(abilities.record(None, RELAY, "x-model-0101")) == (100_000, "catalogue")
