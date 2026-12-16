"""The model providers the setup offers (setup_wizard.PROVIDERS)."""
from __future__ import annotations

import pytest

from mibo.config import setup_wizard as sw
from mibo.store import situation
from mibo.store.config_env import KEY_ONLY_BASE_URL, KEY_ONLY_MODEL


@pytest.fixture(autouse=True)
def _system_names_no_region(monkeypatch) -> None:
    """The interface language's region, whatever the region of the computer running the suite."""
    monkeypatch.setattr(situation, "os_region", lambda: "")


def test_every_provider_has_an_address_a_model_and_where_keys_come_from() -> None:
    assert [p.key for p in sw.PROVIDERS] == [
        "openrouter", "deepseek", "siliconflow", "bailian", "zhipu", "moonshot", "ark", "minimax", "qianfan",
        "hunyuan", "openai", "anthropic", "gemini", "xai", "mistral", "groq", "ollama", "lmstudio", "other"]
    # DeepSeek first for Chinese, OpenRouter first elsewhere.
    assert sw.providers_for("zh")[0].key == "deepseek" and sw.providers_for("en")[0].key == "openrouter"
    for p in sw.PROVIDERS[:-1]:
        assert p.base_url.startswith("https://") or not p.needs_key, p.key
        assert p.model, p.key
        assert p.key_url or not p.needs_key, p.key
        assert sw.provider_for_base(p.base_url) is p, p.key
    assert sw.provider_for_base("https://api.openai.com/").key == "openai"
    deepseek = sw.provider_named("deepseek")
    assert (deepseek.base_url, deepseek.model) == (KEY_ONLY_BASE_URL, KEY_ONLY_MODEL)


def test_each_language_sees_the_services_of_its_region_then_the_free_ones_and_the_rest_keep_their_place() -> None:
    for lang in sw.LANGS:
        region = sw._REGION[lang]
        base = sw._ORDER_ZH if lang.startswith("zh") else sw._ORDER
        order = [p.key for p in sw.providers_for(lang)]
        known = [key for key in base if region in sw._REACHES.get(key, {}) and key in sw._FREE]
        # A service with a fact missing keeps its place; the rest are in the rule's order in the places they held.
        assert [key for key in order if key not in known] == [key for key in base if key not in known], lang
        assert [i for i, key in enumerate(order) if key in known] == [i for i, key in enumerate(base) if key in known]
        ranks = [(not sw._REACHES[key][region], not sw._FREE[key], key) for key in order if key in known]
        assert ranks == sorted(ranks), lang
        assert order[-3:] == ["ollama", "lmstudio", "other"], lang
    assert [p.key for p in sw.providers_for("zh")][:4] == ["deepseek", "moonshot", "zhipu", "bailian"]
    assert [p.key for p in sw.providers_for("en")][2:5] == ["openai", "gemini", "anthropic"]
    # A browser's Accept-Language counts by its first tag.
    assert sw.providers_for("zh-CN,zh;q=0.9") == sw.providers_for("zh")
    assert sw.providers_for("zh-TW,zh;q=0.9") == sw.providers_for("zh-TW")


def test_the_region_is_the_one_the_system_is_set_to_and_the_language_s_only_without_one(monkeypatch) -> None:
    def order(lang: str, region: str) -> list[str]:
        monkeypatch.setattr(situation, "os_region", lambda: region)
        return [p.key for p in sw.providers_for(lang)]

    mainland = order("zh", "")
    assert order("zh", "CN") == mainland
    # A Chinese interface in Taiwan sees Taiwan's order, the one a Traditional Chinese interface sees there: the
    # mainland's services keep their places and the ones Taiwan reaches rank.
    taiwan = order("zh", "TW")
    assert taiwan == order("zh-TW", "TW") == order("zh-TW", "") != mainland
    assert taiwan[:4] == ["deepseek", "bailian", "zhipu", "moonshot"]
    assert taiwan.index("gemini") < taiwan.index("anthropic")
    # Singapore: no page read states a service's reach there, so every service keeps its place.
    assert order("zh", "SG") == list(sw._ORDER_ZH)
    # An English interface in mainland China: the services reachable there first.
    assert order("en", "CN")[:5] == ["openrouter", "deepseek", "openai", "moonshot", "bailian"]
