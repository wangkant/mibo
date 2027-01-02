"""Each model's own needs as data (mibo/data/modelprofiles.json, mibo/model/modelprofile.py): the default, the longest
prefix row, the exact row and a host's own rows, in that order, and the transport (mibo/model/dialects.py) reading them."""
from __future__ import annotations

import asyncio
import json
import logging
import re

import pytest
from harness.model import call, fail

from mibo import guards
from mibo.model import abilities, context, dialects, drafting, modelcatalog, modelprofile
from mibo.model.endpoints import chat_completions_url
from mibo.model.llm import purpose

GOOGLE = "https://generativelanguage.googleapis.com/v1beta/openai"
ALIBABA = "https://dashscope.aliyuncs.com/compatible-mode/v1"
RELAY = "https://relay.example/v1"


@pytest.fixture
def listed(monkeypatch, tmp_path):
    """listed(url, model, values) -> the catalogue lists that one model, taking these effort words."""
    def write(url, model, values):
        path = tmp_path / f"catalogue-{len(list(tmp_path.iterdir()))}.json"
        path.write_text(json.dumps({"providers": {"here": {"api": url, "models": {model: {
            "tool_call": True, "reasoning": True, "images": True, "context": 200000,
            "reasoning_options": [{"type": "effort", "values": values}] if values else []}}}}}), encoding="utf-8")
        monkeypatch.setattr(modelcatalog, "PATH", path)
    return write


@pytest.fixture
def table(monkeypatch, tmp_path):
    """write(rows) -> the profile table holds the bundled default and these rows."""
    default = json.loads(modelprofile.PATH.read_text(encoding="utf-8"))["default"]

    def write(rows):
        path = tmp_path / "profiles.json"
        path.write_text(json.dumps({"default": default, "rows": rows}), encoding="utf-8")
        monkeypatch.setattr(modelprofile, "PATH", path)
        modelprofile.profile.cache_clear()
    yield write
    modelprofile.profile.cache_clear()


def test_every_row_says_where_it_comes_from_and_sets_only_known_fields():
    data = json.loads(modelprofile.PATH.read_text(encoding="utf-8"))
    keys = [(one, row.get("host", "")) for row in data["rows"] for one in row["match"]]
    assert len(set(keys)) == len(keys)
    for row in data["rows"]:
        assert row["source"].startswith("https://") and row["says"], row["match"]
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", row["checked"]), row["match"]
        assert set(row) - {"match", "host", "source", "says", "checked"} <= set(data["default"]), row["match"]
        assert row.get("host", dialects.DEEPSEEK) in set(dialects.HOSTS.values()), row["match"]


def test_a_prefix_cache_is_stated_for_a_hosts_own_deployment_and_raises_only_the_history():
    data = json.loads(modelprofile.PATH.read_text(encoding="utf-8"))
    cached = [row for row in data["rows"] if row.get("prefix_cache")]
    assert cached and not data["default"]["prefix_cache"]
    # A relay's copy of the same model may be served where nothing is cached.
    assert all(row.get("host") and "cach" in (row["source"] + row["says"]).lower() for row in cached)
    assert modelprofile.profile("deepseek-flash", dialects.DEEPSEEK)["prefix_cache"]
    assert not modelprofile.profile("deepseek-flash")["prefix_cache"]
    assert not modelprofile.profile("deepseek/deepseek-flash", dialects.DEEPSEEK)["prefix_cache"]
    # Nothing else of a budget moves with it.
    with_cache, without = context.budget(131072, "", 7775, cached=True), context.budget(131072, "", 7775)
    assert with_cache.history > without.history == context.UNCACHED_HISTORY
    assert {k: v for k, v in vars(with_cache).items() if k not in ("history", "tail", "checkpoint")} == {
        k: v for k, v in vars(without).items() if k not in ("history", "tail", "checkpoint")}


def test_the_longest_prefix_then_the_exact_row_override_the_default(table):
    table([{"match": ["acme-*", "other-1"], "forced": "auto", "always_thinks": True},
           {"match": ["acme-pro*"], "forced": "required"},
           {"match": ["acme-pro-2"], "always_thinks": True}])
    assert modelprofile.profile("acme-lite")["forced"] == modelprofile.profile("other-1")["forced"] == "auto"
    # The longest prefix alone holds, as Codex's find_model_by_longest_prefix picks one.
    assert modelprofile.profile("acme-pro-1") == {**modelprofile.profile("unknown-x"), "forced": "required"}
    assert modelprofile.profile("vendor/Acme-Pro-2-20261201") == {
        **modelprofile.profile("unknown-x"), "forced": "required", "always_thinks": True}


def test_a_hosts_own_rows_hold_there_for_a_name_without_a_vendor_prefix(table):
    table([{"match": ["acme-*"], "always_thinks": True},
           {"match": ["acme-1"], "host": "qwen", "always_thinks": False}])
    assert not modelprofile.profile("acme-1", "qwen")["always_thinks"]
    assert modelprofile.profile("maker/acme-1", "qwen")["always_thinks"]
    assert modelprofile.profile("acme-1", "kimi")["always_thinks"]


def test_an_unknown_model_gets_the_default_and_one_log_line(table, caplog):
    table([])
    with caplog.at_level(logging.INFO, logger="agent"):
        first = modelprofile.profile("never-seen-1")
        modelprofile.profile("never-seen-1")
    assert first == json.loads(modelprofile.PATH.read_text(encoding="utf-8"))["default"]
    assert [r.getMessage() for r in caplog.records].count(
        "[Agent] no model profile for never-seen-1; the default holds") == 1


def test_a_new_model_with_a_known_need_is_covered_by_a_row(table):
    url = "https://api.moonshot.cn/v1"
    assert not dialects.always_thinks("acme-9", url) and dialects.effort(url, "acme-9", "high") == "high"
    table([{"match": ["acme-9*"], "always_thinks": True, "efforts": {"high": "max"}, "forced": "required",
            "reasoning_every_turn": True}])
    assert dialects.always_thinks("acme-9", url) and dialects.effort(url, "acme-9", "high") == "max"
    assert dialects.family(RELAY, "acme-9-flash") == dialects.DEEPSEEK
    payload = {"model": "acme-9", "messages": [], "tools": [{}], "tool_choice": "required"}
    dialects.prepare(payload, RELAY, None)
    assert payload["tool_choice"] == "auto"


@pytest.mark.parametrize("name, thinks", [
    ("gemini-3.8-flash", True), ("gemini-3.1-flash-lite", True), ("google/gemini-4-neon", True),
    ("gemini-2.5-flash", False), ("kimi-k3", True), ("kimi/kimi-k3.1-pro-highspeed", True), ("kimi-k3.2-flash", True),
    # A name that carries no generation, and a provider's name for its newest.
    ("gemini-helium", True), ("gemini-flash-latest", True), ("glm-5-4-261123", True), ("zai-glm-5-3-flash", True),
    ("claude-opus-5-6", True), ("claude-sonnet-5.6", True), ("claude-fable-5", True), ("claude-opus-5", False),
    ("claude-sonnet-4-6", False), ("claude-haiku-5-5", False),
    # One that came after this list is taken to be as the newest of its line.
    ("gemini-5-pro", True), ("claude-opus-5-9", True),
    ("kimi-k2.7-code", True), ("kimi-k2.6", False), ("glm-5.3-flash", True), ("GLM-5.4", True), ("glm-5.2", False),
    ("MiniMax-M4", True), ("MiniMax-M3.1-Flash", True), ("MiniMax-M3", False), ("gpt-6-luna", False)])
def test_the_models_with_no_off_switch(name, thinks):
    assert dialects.always_thinks(name, RELAY) is thinks


@pytest.mark.parametrize("name, choice", [
    ("claude-opus-5-5", "auto"), ("claude-sonnet-5.5", "auto"), ("claude-fable-5-1", "auto"),
    ("anthropic/claude-mythos-5.2", "auto"), ("claude-opus-5", "required"), ("claude-haiku-5-5", "required"),
    ("claude-opus-5-6", "auto"), ("claude-sonnet-5.6", "auto"), ("claude-fable-5", "required"), ("claude-opus-4-8", "required"),
    ("kimi-k2.6", "auto"), ("kimi-k2.7-code-highspeed", "auto"), ("kimi-k3", "required"),
    ("MiniMax-M3.1-Flash", "auto"), ("deepseek-v4.1-flash", "auto"), ("gpt-6-luna", "required")])
def test_a_forced_call_on_a_relay_as_the_model_takes_it(name, choice):
    payload = {"model": name, "messages": [], "tools": [{}], "tool_choice": "required"}
    dialects.prepare(payload, RELAY, None)
    assert payload["tool_choice"] == choice


def test_alibabas_own_kimi_k3_is_sent_no_budget_and_moonshots_through_alibaba_keeps_its_rules():
    assert not dialects.model_profile(ALIBABA, "kimi-k3")["thinking_budget"]
    assert not dialects.always_thinks("kimi-k3", ALIBABA)
    assert dialects.model_profile(ALIBABA, "kimi/kimi-k3")["thinking_budget"]
    assert dialects.model_profile(ALIBABA, "qwen-plus")["thinking_budget"]
    # Its own effort words hold by name wherever it is.
    assert dialects.effort(RELAY, "kimi-k3.1-pro", "medium") == "high"
    assert dialects.effort(RELAY, "kimi-k3.2-flash", "medium") == dialects.effort(RELAY, "kimi-k2.6", "medium") == "medium"


@pytest.mark.parametrize("values, words", [
    (["none", "high"], ["high", "high", "high"]), (["low", "high", "max"], ["low", "high", "high"]),
    (["low", "medium"], ["low", "medium", "medium"]), (["minimal", "low", "medium", "high"], ["low", "medium", "high"]),
    ([], ["low", "medium", "high"])])
def test_an_effort_a_model_does_not_list_is_asked_as_the_nearest_one_it_does(listed, values, words):
    # A service refuses a word it does not list, and the refusal would leave the model without any effort from then on.
    listed("https://api.acme.example/v1", "acme-3", values)
    assert [dialects.effort("https://api.acme.example/v1", "acme-3", word) for word in ("low", "medium", "high")] == words


def test_a_models_own_word_is_asked_as_the_nearest_one_the_service_there_lists(listed):
    router = "https://openrouter.ai/api/v1"
    # Z.AI calls GLM-5.2's highest "max"; OpenRouter lists "xhigh" for it.
    assert dialects.effort(router, "z-ai/glm-5.2", "high") == "max"
    listed(router, "z-ai/glm-5.2", ["none", "high", "xhigh"])
    assert dialects.effort(router, "z-ai/glm-5.2", "high") == "xhigh"


@pytest.mark.parametrize("url, model, values, sent", [
    ("https://api.moonshot.cn/v1", "kimi-k3.1-pro", ["low", "high", "max"], {"reasoning_effort": "low"}),
    ("https://api.z.ai/api/paas/v4", "glm-5.4", ["low", "high", "max"], {"reasoning_effort": "low"}),
    ("https://api.minimax.io/v1", "MiniMax-M4", ["low", "medium", "max"], {"reasoning_effort": "low"}),
    (GOOGLE, "gemini-helium", ["minimal", "low", "high"], {"reasoning_effort": "minimal"}),
    ("https://openrouter.ai/api/v1", "z-ai/glm-5.4", ["low", "high", "max"], {"reasoning": {"effort": "low"}}),
    # No profile names it, and its least effort is still thinking.
    ("https://api.groq.com/openai/v1", "openai/gpt-oss-120b", ["low", "medium", "high"], {"reasoning_effort": "low"}),
    # The service states that it always reasons, and lists no effort for it.
    ("https://openrouter.ai/api/v1", "amazon/ergo-1.0", [], {}),
    # A relay the catalogue does not list may take no effort at all: it is sent nothing.
    (RELAY, "kimi-k3", None, {})])
def test_an_inner_call_of_a_model_that_always_thinks_asks_for_its_least_effort_and_leaves_it_room(
        listed, tmp_path, url, model, values, sent):
    if values:
        listed(url, model, values)
    caller = drafting.client(url, "k", model, drafting.PageTally(tmp_path / "usage.json"), None)
    payload = {"model": model, "max_tokens": 60, "messages": []}
    caller.thinking_off(payload, chat_completions_url(url))
    # Left out, Kimi K3, GLM-5.4 and MiniMax-M4 think at "max" for a one-word answer, inside the 60 tokens it was given.
    assert payload == {"model": model, "max_tokens": 60 + abilities.LEVELS["probe"][1], "messages": [], **sent}


def test_the_room_for_thinking_stays_within_what_the_model_may_write(tmp_path, monkeypatch):
    # A host refuses a max_tokens above the model's output limit: Gemini 4 Carbon writes 32,768 at most, a round's own room.
    path = tmp_path / "catalogue.json"
    path.write_text(json.dumps({"providers": {"here": {"api": GOOGLE, "models": {"gemini-4-carbon": {
        "tool_call": True, "reasoning": True, "context": 1048576, "output": 32768,
        "reasoning_options": [{"type": "effort", "values": ["low", "medium", "high"]}]}}}}}), encoding="utf-8")
    monkeypatch.setattr(modelcatalog, "PATH", path)
    caller = drafting.client(GOOGLE, "k", "gemini-4-carbon", drafting.PageTally(tmp_path / "usage.json"), None)
    sent = []

    async def post(url, key, payload, **how):
        sent.append(payload["max_tokens"])
        return {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]}
    monkeypatch.setattr(caller, "post", post)
    asyncio.run(caller.tool_round("", [{"role": "user", "content": "hi"}], "gemini-4-carbon", [abilities._TOOL], timeout=5))
    asyncio.run(caller.ask("", [{"role": "user", "content": "hi"}], "gemini-4-carbon", max_tokens=32000, disable_thinking=True))
    assert sent == [32768, 32768]


def test_the_effort_goes_with_glms_switch_only_for_a_model_that_takes_one(listed):
    url = chat_completions_url("https://api.z.ai/api/paas/v4")

    def asked(model):
        payload = {"model": model, "max_tokens": 100, "messages": []}
        abilities.thinking_on(payload, url, "standard", "thinking")
        return payload["thinking"], payload.get("reasoning_effort")
    listed(url, "glm-5.4", ["low", "high", "max"])
    assert asked("glm-5.4") == ({"type": "enabled"}, "high")
    listed(url, "glm-4.7", None)
    assert asked("glm-4.7") == ({"type": "enabled"}, None)


def test_a_server_on_this_computer_is_told_by_its_port():
    assert dialects.host("http://localhost:11434/v1/chat/completions").name == "ollama"
    assert dialects.host("http://127.0.0.1:11434/v1").off == {"reasoning_effort": "none"}
    assert dialects.host("http://localhost:1234/v1") is None and dialects.host("https://localhost.example:11434/v1") is None


def test_only_a_model_whose_profile_signs_its_calls_gets_googles_stand_in_signature():
    def sent(model):
        payload = {"model": model, "messages": [{"role": "assistant", "content": "", "tool_calls": [
            {"id": "c", "type": "function", "function": {"name": "look", "arguments": "{}"}}]}]}
        dialects.prepare(payload, GOOGLE, None)
        return payload["messages"][0]["tool_calls"][0].get("extra_content")
    assert sent("gemini-4-carbon") == {"google": {"thought_signature": dialects.UNSIGNED}}
    assert sent("gemini-helium") == sent("gemini-flash-latest") == sent("gemini-4-carbon")
    assert sent("gemini-2.5-pro") is None


def test_the_profile_and_the_guardrail_list_share_one_reduction_of_an_id():
    # The guardrail list alone keeps smaller variants to rows that spell them.
    assert modelcatalog.fits("deepseek-*", "deepseek-ai/DeepSeek-V4-Flash:free")
    assert not guards.matches("deepseek-*", "deepseek-ai/DeepSeek-V4-Flash")
    assert guards.matches("deepseek-v4-flash", "deepseek-ai/DeepSeek-V4-Flash-20261201")


@pytest.mark.parametrize("name, effort, parallel", [
    # Claude Code's defaults (code.claude.com/docs/en/model-config): medium, the app's own, from Opus 5.5, Sonnet 5.5,
    # Fable 5.2 and Haiku 5.5 on; xhigh on Opus 4.7; high on the other models that take an effort.
    ("claude-opus-4-7", "xhigh", None), ("anthropic/claude-opus-4.7", "xhigh", None), ("claude-opus-5", "high", None),
    ("claude-sonnet-5", "high", None), ("claude-fable-5", "high", None), ("claude-fable-5-1", "high", None),
    ("claude-sonnet-4-6", "high", None), ("claude-opus-5-5", "", None), ("claude-haiku-5-5", "", None),
    ("claude-mythos-5", "", None),
    # Codex's models.json: default_reasoning_level and supports_parallel_tool_calls.
    ("gpt-6.2-sol", "low", True), ("openai/gpt-6-luna", "", True), ("gpt-5.5", "", True), ("gpt-4o", "", None),
    ("deepseek-v4.1-flash", "", None)])
def test_a_models_default_effort_and_parallel_calls_are_as_its_maker_or_its_coding_agent_sets_them(name, effort,
                                                                                                    parallel):
    profile = dialects.model_profile(RELAY, name)
    assert (profile["default_effort"], profile["parallel_tool_calls"]) == (effort, parallel)


def test_every_default_effort_is_a_level_a_reply_can_think_at():
    data = json.loads(modelprofile.PATH.read_text(encoding="utf-8"))
    assert {row["default_effort"] for row in data["rows"] if "default_effort" in row} <= set(abilities.LEVELS)


@pytest.mark.parametrize("default, listed_values, sent, budget", [
    ("low", ["medium", "high"], "medium", 1024), ("xhigh", ["low", "medium", "high", "xhigh"], "xhigh", 24576),
    ("", ["low", "medium", "high"], "medium", 4096)])
def test_a_reply_thinks_at_its_models_own_default_as_the_nearest_level_the_service_lists(
        listed, table, tmp_path, default, listed_values, sent, budget):
    url = chat_completions_url("https://api.acme.example/v1")
    table([{"match": ["acme-3"], "default_effort": default}])
    listed("https://api.acme.example/v1", "acme-3", listed_values)
    (tmp_path / abilities.FILE).write_text(json.dumps({"models": {abilities.key_of(url, "acme-3"): {
        "url": url, "model": "acme-3", "thinking": "yes", "thinking_detail": {"param": "reasoning_effort"}}}}),
        encoding="utf-8")
    level, param = abilities.reply_effort(tmp_path, url, "acme-3")
    payload = {"model": "acme-3", "messages": []}
    assert abilities.thinking_on(payload, url, level, param) == budget and payload["reasoning_effort"] == sent


def test_parallel_calls_go_with_tools_where_the_profile_says_and_stop_where_the_service_refuses_them(model, tmp_path):
    refused = fail(400, {"error": {"message": "Unrecognized request argument supplied: parallel_tool_calls"}})
    model.script(refused, call("get_time"), call("get_time"))
    caller = drafting.client(model.url, "k", "gpt-6-luna", drafting.PageTally(tmp_path / "usage.json"), tmp_path)

    async def rounds():
        with purpose("other"):
            for _ in range(2):
                await caller.tool_round("You help.", [{"role": "user", "content": "Call get_time."}], caller.model,
                                        [abilities._TOOL], timeout=30)
    asyncio.run(rounds())
    assert [r["body"].get("parallel_tool_calls") for r in model.asked()] == [True, None, None]
    # A request that may call no tool is sent without tools, and without the switch that goes with them.
    payload = {"model": "MiniMax-M3.1-Flash", "messages": [], "tools": [{}], "tool_choice": "none",
               "parallel_tool_calls": True}
    dialects.prepare(payload, RELAY, None)
    assert not {"tools", "parallel_tool_calls"} & set(payload)
