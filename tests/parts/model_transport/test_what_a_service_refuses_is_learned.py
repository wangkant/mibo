"""What stays above the SDK because no library does it (mibo/model/llm.py): a service's 400 for a field is learned and the
request resent in the spelling it takes, from then on; an answer cut off at its token cap, or left whole in hidden
reasoning, is asked again with thinking off and then with more room. Through the page and the reviewer's own call,
against the scripted model."""
from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path
from types import SimpleNamespace

from harness.app import KEY, App, quiet_start
from harness.model import MODEL, fail, say, text
from harness.turn import run_turn

from mibo.model import abilities
from mibo.safety import review

VERDICT = {"does": "完成这一步", "costly": "", "kind_asked": True, "target_named": True, "text_given": True, "nothing_added": True, "decision": "go",
           "reason": "They asked for exactly this."}
ACTION = {"area": "commands", "kind": "command", "where": "C:\\Users\\li\\Desktop", "text": "Get-ChildItem"}


def reviewed(model, *rounds, json_mode: bool = False, times: int = 1) -> list[review.Verdict]:
    """The reviewer asked `times` times through one ask function, its rounds scripted first."""
    model.script(*rounds, purpose="reviewer")
    ask = review.endpoint(model.url, KEY, MODEL, json_mode=json_mode)

    async def run() -> list[review.Verdict]:
        return [await review.review(["list my desktop"], ACTION, ask=ask, lang="en") for _ in range(times)]
    return asyncio.run(run())


def test_the_startup_probe_learns_that_a_service_refuses_thinking_and_replies_go_without_it(model, monkeypatch):
    # The probe at start is answered first by a refusal of the switch, then without it.
    model.script(fail(400, {"error": {"message": "Unrecognized request argument supplied: thinking"}}),
                 text("ok"), purpose="probe")
    quiet_start(monkeypatch)
    served = App(Path(os.environ["AGENT_HOME"]), model, LLM_MAX_RETRIES="0").open()
    try:
        waited = time.monotonic() + 10
        while len(model.asked("probe")) < 2 and time.monotonic() < waited:
            time.sleep(0.05)
        first, again = model.asked("probe")
        assert "thinking" in first["body"] and "thinking" not in again["body"]
        done = run_turn(served, "hello", say("Hello."))
        assert done.reply == "Hello." and "thinking" not in done.asked()[0]
    finally:
        served.close()


def test_a_reasoning_model_is_asked_in_the_spelling_it_takes_from_then_on(model):
    no_max_tokens = {"error": {"message": "Unsupported parameter: 'max_tokens' is not supported with this model. "
                                          "Use 'max_completion_tokens' instead."}}
    no_temperature = {"error": {"message": "Unsupported value: 'temperature' does not support 0 with this model. "
                                           "Only the default (1) value is supported."}}
    verdicts = reviewed(model, fail(400, no_max_tokens), fail(400, no_temperature), text(json.dumps(VERDICT)),
                        text(json.dumps(VERDICT)), times=2)
    assert [v.decision for v in verdicts] == ["go", "go"]
    sent = [r["body"] for r in model.asked("reviewer")]
    assert "max_tokens" in sent[0] and "temperature" in sent[1] and "max_completion_tokens" in sent[1]
    # The fourth request, the second review, is spelled right the first time.
    assert len(sent) == 4 and "max_tokens" not in sent[3] and "temperature" not in sent[3]


def test_a_routers_model_behind_another_host_is_asked_to_skip_reasoning_in_the_routers_spelling_too(model):
    # A local pass-through or gateway to OpenRouter ignores DeepSeek's `thinking`; one that has no `reasoning` field
    # refuses it once and is asked without it from then on.
    model.script(fail(400, {"error": {"message": "Unrecognized request argument supplied: reasoning"}}),
                 text(json.dumps(VERDICT)), text(json.dumps(VERDICT)), purpose="reviewer")
    ask = review.endpoint(model.url, KEY, "deepseek/deepseek-v4.1-flash")

    async def run() -> list[review.Verdict]:
        return [await review.review(["list my desktop"], ACTION, ask=ask, lang="en") for _ in range(2)]
    assert [v.decision for v in asyncio.run(run())] == ["go", "go"]
    sent = [r["body"] for r in model.asked("reviewer")]
    assert sent[0]["reasoning"] == {"enabled": False} and sent[0]["thinking"] == {"type": "disabled"}
    assert len(sent) == 3 and "reasoning" not in sent[1] and "reasoning" not in sent[2]


def test_an_inner_answer_cut_off_mid_json_is_asked_again_with_four_times_the_room(model):
    cut = {"content": '{"does": "完成这一步", "costly": "", "kind_asked": true, "decision": "g', "finish": "length"}
    (verdict,) = reviewed(model, cut, text(json.dumps(VERDICT)), json_mode=True)
    assert verdict.decision == "go"
    first, again = [r["body"] for r in model.asked("reviewer")]
    assert first["response_format"] == {"type": "json_object"} and again["max_tokens"] == 4 * first["max_tokens"]


def test_a_plain_reply_cut_off_or_left_in_its_reasoning_is_asked_again_with_thinking_off(turn):
    for unsaid in ({"content": "", "finish": "length"}, {"content": "", "think": "The answer is hello."}):
        # No words from the round with tools: the reply is asked for without them (loop._plain_reply).
        done = turn("hello", say(""), unsaid, say("Hello."))
        tools_round, plain, again = done.asked()
        assert tools_round["tools"] and "thinking" not in plain and again["thinking"] == {"type": "disabled"}
        assert done.reply == "Hello." and again["max_tokens"] == plain["max_tokens"]


def test_a_plain_reply_cut_off_with_thinking_off_too_gets_more_room_once(turn):
    cut = {"content": "", "finish": "length"}
    done = turn("hello", say(""), cut, cut, say("Hello."))
    plain, off, roomier = done.asked()[1:]
    assert done.reply == "Hello." and roomier["max_tokens"] > off["max_tokens"] == plain["max_tokens"]


def test_claudes_compatible_endpoint_is_measured_to_think_by_the_field_it_took(monkeypatch):
    # Its answer shows no reasoning and no reasoning-token count; another host's same answer is no sign.
    sent: list[dict] = []

    async def post(caller, url, key, payload):
        sent.append(dict(payload))
        return {"choices": [{"message": {"role": "assistant", "content": "No."}}],
                "usage": {"completion_tokens": 3, "completion_tokens_details": {}}}
    monkeypatch.setattr(abilities, "_post", post)
    caller = SimpleNamespace(thinking_verdict=lambda url, model: None)
    found = asyncio.run(abilities._measure_thinking(
        caller, "https://api.anthropic.com/v1/chat/completions", KEY, "claude-sonnet-5-5", None))
    assert found == {"reasons": True, "off": True, "param": "thinking"}
    assert sent[0]["thinking"]["type"] == "enabled" and sent[0]["thinking"]["budget_tokens"]
    elsewhere = asyncio.run(abilities._measure_thinking(
        caller, "https://relay.example/v1/chat/completions", KEY, "claude-sonnet-5-5", None))
    assert elsewhere == {"reasons": False, "off": True, "param": ""}
