"""What each vendor family needs on the wire (mibo/model/dialects.py), against the scripted model in that family's mode
(harness/vendors.py), which refuses what the vendor's page says its service refuses: a two-turn chat with a tool
call in each turn, with thinking on and with thinking off, answered without a refused request, each request in the
family's own spelling. The stand-in's address is given the family's host (dialects.HOSTS)."""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path

import pytest
from harness.app import App, quiet_start
from harness.model import call, say
from harness.turn import run_turn

from mibo.model import abilities, dialects, drafting
from mibo.model.endpoints import chat_completions_url
from mibo.model.llm import purpose

STEPS = [{"step": "pick a beach", "status": "in_progress"}]
# OpenRouter's off switch, as its row has it.
ROUTER_OFF = dialects.host("https://openrouter.ai/api/v1").off["reasoning"]
# family: (a model of that vendor's, the spelling of thinking on the check found it takes)
FAMILIES = {
    "openai": ("gpt-6-luna", "reasoning_effort"),
    "anthropic": ("claude-sonnet-5-5", "thinking"),
    "gemini": ("gemini-3.8-flash", "reasoning_effort"),
    "qwen": ("qwen-plus", "enable_thinking"),
    "siliconflow": ("Qwen/Qwen3-32B", "enable_thinking"),
    "openrouter": ("z-ai/glm-5.2", "reasoning"),
    "kimi": ("kimi-k3", "reasoning_effort"),
    "glm": ("glm-4.7-flash", "thinking"),
    "minimax": ("MiniMax-M3", "thinking"),
    "doubao": ("doubao-seed-2-1-lite-260915", "thinking"),
}


@pytest.fixture
def opened(model, monkeypatch):
    """open(family, thinking) -> the app on that family's model, the stand-in in its mode at its host, the model
    measured to think (with the family's spelling) or not."""
    apps: list[App] = []

    def open_app(family: str, thinking: bool) -> App:
        quiet_start(monkeypatch)
        name, param = FAMILIES[family]
        model.dialect = family
        monkeypatch.setattr(dialects, "HOSTS", {"127.0.0.1": family})
        home = Path(os.environ["AGENT_HOME"])
        url = chat_completions_url(model.url)
        record = ({"thinking": "yes", "thinking_detail": {"reasons": True, "off": True, "param": param}}
                  if thinking else {"thinking": "no"})
        runtime = home / "runtime"
        runtime.mkdir(parents=True, exist_ok=True)
        (runtime / abilities.FILE).write_text(json.dumps({"models": {abilities.key_of(url, name): {
            "url": url, "model": name, "tools": "yes", **record}}}), encoding="utf-8")
        apps.append(App(home, model, LLM_MODEL=name, LLM_MAX_RETRIES="0").open())
        return apps[-1]
    yield open_app
    for app in apps:
        app.close()


def _chat(app) -> list[dict]:
    """Two turns, each with a tool call and then the words; every request of both, in order."""
    first = run_turn(app, "Plan the weekend", [call("update_plan", steps=STEPS)], say("Planned."))
    second = run_turn(app, "And the next one", [call("update_plan", steps=STEPS)], say("Planned again."))
    assert (first.reply, second.reply) == ("Planned.", "Planned again.")
    return first.asked() + second.asked()


def _rounds(sent: list[dict]) -> list[dict]:
    """Each request's last assistant message with tool calls: the round going back."""
    return [next(m for m in reversed(b["messages"]) if m.get("tool_calls")) for b in sent
            if any(m.get("tool_calls") for m in b["messages"])]


@pytest.mark.parametrize("thinking", [True, False], ids=["thinking", "not thinking"])
@pytest.mark.parametrize("family", list(FAMILIES))
def test_a_two_turn_chat_with_tools_goes_through_in_each_familys_spelling(opened, family, thinking):
    sent = _chat(opened(family, thinking))
    assert all(b["tools"] and b.get("tool_choice", "auto") == "auto" for b in sent)
    length = dialects.host("http://127.0.0.1/v1").length or "max_tokens"
    assert all(length in b and ("max_tokens" not in b or length == "max_tokens") for b in sent)
    on = FAMILIES[family][1]
    if thinking:
        assert all(on in b for b in sent)
    if family == "openai":
        assert not any("thinking" in b for b in sent)
    elif family == "anthropic" and thinking:
        # Its Messages API: adaptive thinking, the level as the effort.
        assert all(b["thinking"]["type"] == "adaptive" and "budget_tokens" not in b["thinking"] for b in sent)
        assert all(b["output_config"]["effort"] for b in sent)
    elif family == "gemini":
        # Gemini 3 cannot be turned off: no off switch is sent.
        assert not any(b.get("reasoning_effort") == "none" for b in sent)
    elif family in ("qwen", "siliconflow"):
        assert all(b["enable_thinking"] is thinking for b in sent)
    elif family == "openrouter":
        # Tools asked of an upstream that takes them; the round's reasoning_details back as they came.
        assert all(b["provider"] == {"require_parameters": True} for b in sent)
        if thinking:
            assert all(r["reasoning_details"][0]["signature"] == "sig-1" for r in _rounds(sent))
        else:
            assert all(b["reasoning"] == ROUTER_OFF for b in sent)
            assert not any("reasoning_details" in r for r in _rounds(sent))
    elif family == "kimi":
        # The K3 series always reasons and takes no `thinking`; its reasoning goes back with its round.
        assert not any("thinking" in b for b in sent)
        assert all(r["reasoning_content"] for r in _rounds(sent))
        if thinking:
            # The standard level in K3's own words: it takes low, high and max.
            assert all(b["reasoning_effort"] == "high" for b in sent)
    elif family == "minimax":
        assert all(b["reasoning_split"] is True for b in sent)
        assert all(b["thinking"] == {"type": "adaptive" if thinking else "disabled"} for b in sent)
        # The standard level goes with the switch; left out, M4 and M3.1-Flash run at max.
        assert all(b.get("reasoning_effort") == ("medium" if thinking else None) for b in sent)
    elif family == "doubao" and thinking:
        assert all(r["encrypted_content"] == "enc-1" and r["reasoning_content"] for r in _rounds(sent))
    if family in ("glm", "doubao") and not thinking:
        assert all(b["thinking"] == {"type": "disabled"} for b in sent)


@pytest.mark.parametrize("family, model_name, refused", [
    ("glm", "glm-4.7-flash", "required"), ("qwen", "qwen-plus", "required"),
    ("anthropic", "claude-opus-5-5", "required"), ("kimi", "kimi-k2.6", "required")])
def test_a_forced_call_is_asked_as_the_family_takes_it(model, monkeypatch, tmp_path, family, model_name, refused):
    model.dialect = family
    monkeypatch.setattr(dialects, "HOSTS", {"127.0.0.1": family})
    caller = drafting.client(model.url, "k", model_name, drafting.PageTally(tmp_path / "usage.json"), tmp_path)
    model.script(call("get_time"))

    async def run():
        with purpose("other"):
            return await caller.tool_round("You help.", [{"role": "user", "content": "Call get_time."}],
                                           model_name, [abilities._TOOL], timeout=30, choice=refused)
    message = asyncio.run(run())
    assert message["tool_calls"][0]["function"]["name"] == "get_time"
    (sent,) = model.asked()
    assert sent["body"]["tool_choice"] == "auto"


def test_kept_reasoning_fields_go_to_their_own_host_alone():
    round_ = {"role": "assistant", "content": "", "tool_calls": [], "reasoning_details": [{"type": "x"}],
              "encrypted_content": "enc-1"}
    for url, kept in (("https://openrouter.ai/api/v1", {"reasoning_details"}),
                      ("https://ark.cn-beijing.volces.com/api/v3", {"encrypted_content"}),
                      ("https://relay.example/v1", set())):
        payload = {"model": "m", "messages": [dict(round_)]}
        dialects.prepare(payload, url, None)
        assert {"reasoning_details", "encrypted_content"} & set(payload["messages"][0]) == kept, url
    # The turn's own message is left as it was.
    assert "reasoning_details" in round_


def test_a_router_request_without_tools_and_with_thinking_off_names_no_provider_rule():
    payload = {"model": "m", "messages": [], "reasoning": dict(ROUTER_OFF)}
    dialects.prepare(payload, "https://openrouter.ai/api/v1", None)
    assert "provider" not in payload
    payload = {"model": "m", "messages": [], "reasoning": {"effort": "medium"}}
    dialects.prepare(payload, "https://openrouter.ai/api/v1", None)
    assert payload["provider"] == {"require_parameters": True}


def test_a_call_gemini_did_not_sign_goes_to_google_with_the_stand_in_signature():
    def unsigned():
        return {"role": "assistant", "content": "", "tool_calls": [
            {"id": "live_0", "type": "function", "function": {"name": "read_page", "arguments": "{}"}},
            {"id": "live_1", "type": "function", "function": {"name": "look", "arguments": "{}"}}]}
    own = {"role": "assistant", "content": "", "tool_calls": [
        {"id": "c1", "type": "function", "function": {"name": "look", "arguments": "{}"},
         "extra_content": {"google": {"thought_signature": "sig-1"}}}]}
    google = "https://generativelanguage.googleapis.com/v1beta/openai"
    payload = {"model": "gemini-3.8-flash", "messages": [unsigned(), dict(own)]}
    dialects.prepare(payload, google, None)
    first, second = payload["messages"][0]["tool_calls"]
    assert first["extra_content"] == {"google": {"thought_signature": dialects.UNSIGNED}}
    assert "extra_content" not in second
    assert payload["messages"][1] == own
    # A model that can run without thinking, and any other host, get the message as it was.
    for model, url in (("gemini-2.5-flash", google), ("gemini-3.8-flash", "https://relay.example/v1")):
        payload = {"model": model, "messages": [unsigned()]}
        dialects.prepare(payload, url, None)
        assert payload["messages"] == [unsigned()], (model, url)


def test_a_router_with_no_upstream_for_the_off_switch_is_asked_again_without_it_from_then_on(opened, monkeypatch):
    # A model that does not reason, with tools: the router wants upstreams taking every parameter, and none takes
    # `reasoning`. The switch goes, the request is answered, and the next one is sent without it the first time.
    monkeypatch.setitem(FAMILIES, "openrouter", ("vendor/plain-chat", "reasoning"))
    app = opened("openrouter", False)
    sent = _chat(app)
    assert all(b["tools"] for b in sent)
    # The first request alone carried the switch, and was the one refused.
    assert [b.get("reasoning") for b in sent] == [ROUTER_OFF] + [None] * (len(sent) - 1) and len(sent) == 5


@pytest.mark.parametrize("thinking", [True, False], ids=["thinking", "not thinking"])
def test_alibabas_own_kimi_k3_is_turned_on_without_a_budget_and_off_with_its_switch(opened, monkeypatch, thinking):
    # Named with no vendor prefix at Alibaba's host: its own deployment, which Moonshot's rules do not hold for.
    monkeypatch.setitem(FAMILIES, "qwen", ("kimi-k3.1-pro", "enable_thinking"))
    sent = _chat(opened("qwen", thinking))
    assert all(b["enable_thinking"] is thinking and "thinking_budget" not in b for b in sent)
    assert not dialects.always_thinks("kimi-k3.1-pro", "http://127.0.0.1/v1")
    assert dialects.always_thinks("kimi/kimi-k3.1-pro", "http://127.0.0.1/v1")
    assert dialects.always_thinks("kimi-k3.1-pro", "https://api.moonshot.cn/v1")
