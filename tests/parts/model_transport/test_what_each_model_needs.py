"""Each model's own needs as data (mibo/data/modelprofiles.json, mibo/model/modelprofile.py): the default, the longest
prefix row, the exact row and a host's own rows, in that order, and the transport (mibo/model/dialects.py) reading them."""
from __future__ import annotations

import json
import logging
import re

import pytest

from mibo import guards
from mibo.model import dialects, modelcatalog, modelprofile

GOOGLE = "https://generativelanguage.googleapis.com/v1beta/openai"
ALIBABA = "https://dashscope.aliyuncs.com/compatible-mode/v1"
RELAY = "https://relay.example/v1"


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
    keys = {(row["match"], row.get("host", "")) for row in data["rows"]}
    assert len(keys) == len(data["rows"])
    for row in data["rows"]:
        assert row["source"].startswith("https://") and row["says"], row["match"]
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", row["checked"]), row["match"]
        assert set(row) - {"match", "host", "source", "says", "checked"} <= set(data["default"]), row["match"]
        assert row.get("host", dialects.DEEPSEEK) in set(dialects.HOSTS.values()), row["match"]


def test_the_longest_prefix_then_the_exact_row_override_the_default(table):
    table([{"match": "acme-*", "forced": "auto", "always_thinks": True},
           {"match": "acme-pro*", "forced": "required"},
           {"match": "acme-pro-2", "always_thinks": True}])
    assert modelprofile.profile("acme-lite")["forced"] == "auto"
    # The longest prefix alone holds, as Codex's find_model_by_longest_prefix picks one.
    assert modelprofile.profile("acme-pro-1") == {**modelprofile.profile("unknown-x"), "forced": "required"}
    assert modelprofile.profile("vendor/Acme-Pro-2-20261201") == {
        **modelprofile.profile("unknown-x"), "forced": "required", "always_thinks": True}


def test_a_hosts_own_rows_hold_there_for_a_name_without_a_vendor_prefix(table):
    table([{"match": "acme-*", "always_thinks": True},
           {"match": "acme-1", "host": "qwen", "always_thinks": False}])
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
    assert not dialects.always_thinks("acme-9", url) and dialects.effort("acme-9", "high") == "high"
    table([{"match": "acme-9*", "always_thinks": True, "efforts": {"high": "max"}, "forced": "required",
            "reasoning_every_turn": True}])
    assert dialects.always_thinks("acme-9", url) and dialects.effort("acme-9", "high") == "max"
    assert dialects.family(RELAY, "acme-9-flash") == dialects.DEEPSEEK
    payload = {"model": "acme-9", "messages": [], "tools": [{}], "tool_choice": "required"}
    dialects.prepare(payload, RELAY, None)
    assert payload["tool_choice"] == "auto"


@pytest.mark.parametrize("name, thinks", [
    ("gemini-3.8-flash", True), ("gemini-3.1-flash-lite", True), ("google/gemini-4-neon", True),
    ("gemini-2.5-flash", False), ("gemini-5-pro", False), ("kimi-k3", True), ("kimi/kimi-k3.1-pro-highspeed", True),
    ("kimi-k2.7-code", True), ("kimi-k2.6", False), ("glm-5.3-flash", True), ("GLM-5.4", True), ("glm-5.2", False),
    ("MiniMax-M4", True), ("MiniMax-M3.1-Flash", True), ("MiniMax-M3", False), ("gpt-6-luna", False)])
def test_the_models_with_no_off_switch(name, thinks):
    assert dialects.always_thinks(name, RELAY) is thinks


@pytest.mark.parametrize("name, choice", [
    ("claude-opus-5-5", "auto"), ("claude-sonnet-5.5", "auto"), ("claude-fable-5-1", "auto"),
    ("anthropic/claude-mythos-5.2", "auto"), ("claude-opus-5", "required"), ("claude-haiku-5-5", "required"),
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
    assert dialects.effort("kimi-k3.1-pro", "medium") == "high" and dialects.effort("kimi-k2.6", "medium") == "medium"


def test_only_a_model_whose_profile_signs_its_calls_gets_googles_stand_in_signature():
    def sent(model):
        payload = {"model": model, "messages": [{"role": "assistant", "content": "", "tool_calls": [
            {"id": "c", "type": "function", "function": {"name": "look", "arguments": "{}"}}]}]}
        dialects.prepare(payload, GOOGLE, None)
        return payload["messages"][0]["tool_calls"][0].get("extra_content")
    assert sent("gemini-4-carbon") == {"google": {"thought_signature": dialects.UNSIGNED}}
    assert sent("gemini-2.5-pro") is None
    # Google's page names Gemini 3 and 4 only; a later generation waits for its own row.
    assert sent("gemini-5-pro") is None


def test_the_profile_and_the_guardrail_list_share_one_reduction_of_an_id():
    # The guardrail list alone keeps smaller variants to rows that spell them.
    assert modelcatalog.fits("deepseek-*", "deepseek-ai/DeepSeek-V4-Flash:free")
    assert not guards.matches("deepseek-*", "deepseek-ai/DeepSeek-V4-Flash")
    assert guards.matches("deepseek-v4-flash", "deepseek-ai/DeepSeek-V4-Flash-20261201")
