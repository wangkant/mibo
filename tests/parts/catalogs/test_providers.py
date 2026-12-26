"""The model providers the setup offers (setup_wizard.PROVIDERS)."""
from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import urlsplit

from mibo.config import setup_wizard as sw
from mibo.model import modelcatalog, spend
from mibo.store import settingsfile


def test_every_provider_has_an_address_a_model_and_where_keys_come_from() -> None:
    assert [p.key for p in sw.PROVIDERS] == [
        "openrouter", "chatgpt", "deepseek", "siliconflow", "bailian", "zhipu", "moonshot", "ark", "minimax", "qianfan",
        "hunyuan", "openai", "anthropic", "gemini", "xai", "mistral", "groq", "ollama", "lmstudio", "other"]
    for p in sw.PROVIDERS[:-1]:
        assert p.base_url.startswith("https://") or not p.needs_key, p.key
        # The ChatGPT plan's models are the account's own, and no key is asked for.
        assert p.model or p.key == "chatgpt", p.key
        assert p.key_url or not p.needs_key or p.key in sw.SIGN_INS, p.key
        assert sw.provider_for_base(p.base_url) is p, p.key
    assert sw.provider_for_base("https://api.openai.com/").key == "openai"
    deepseek = sw.provider_named("deepseek")
    assert {"LLM_BASE_URL": deepseek.base_url, "LLM_MODEL": deepseek.model} == settingsfile.KEY_ALONE


def test_every_provider_opens_on_a_model_its_service_still_offers_at_both_its_addresses() -> None:
    # The catalogue the app ships (tools/modelcatalog.py), not the suite's stand-in: a refresh that finds a preset retired
    # stops here, before a person meets it as the first thing a new key does.
    shipped = json.loads(Path(modelcatalog.__file__).with_name("modelcatalog.json").read_text(encoding="utf-8"))["providers"]
    hosts = {urlsplit(service["api"]).hostname for service in shipped.values()}
    looked = 0
    for p in sw.PROVIDERS:
        for base in p.bases:
            if urlsplit(base).hostname not in hosts or not p.model:
                continue
            lines = [service["models"][p.model] for service in shipped.values()
                     if urlsplit(service["api"]).hostname == urlsplit(base).hostname and p.model in service["models"]]
            assert lines, (p.key, base, p.model)
            assert all(line.get("status") != "deprecated" and line["tool_call"] for line in lines), (p.key, base, p.model)
            looked += 1
    assert looked >= 15


def test_a_service_with_an_address_abroad_is_the_same_service_at_both() -> None:
    for p in sw.PROVIDERS:
        assert all(sw.provider_for_base(base) is p for base in p.bases if base), p.key
        # The first is the one for the region: a key page in the mainland asks for a phone number from there.
        assert p.addresses("CN")[0] == (p.base_url, p.key_url)
        assert p.addresses("US")[0] == (p.abroad or (p.base_url, p.key_url)), p.key
    assert {p.key for p in sw.PROVIDERS if p.abroad} == {"siliconflow", "bailian", "zhipu", "moonshot", "minimax"}
    assert spend.console_of("https://api.moonshot.ai/v1") == "https://platform.kimi.ai/console/api-keys"
    assert spend.console_of("https://api.moonshot.cn") == "https://platform.kimi.com/console/api-keys"
