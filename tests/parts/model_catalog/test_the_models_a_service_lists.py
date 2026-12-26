"""What the list of a service's models tells (panels/models.py, panels/modelbar.py): only models that chat, under the name
the catalogue knows, what the service itself says of each over what the catalogue does, and which to choose without
knowing the names."""
from __future__ import annotations

import asyncio
import json

import pytest

from mibo.model import modelcatalog
from mibo.panels import modelbar
from mibo.panels import models as listing
from mibo.store import settingsfile

BASE = "https://openrouter.ai/api/v1"


@pytest.fixture
def listed(workspace, monkeypatch, tmp_path):
    """listed(rows, **lines) -> the model list of a saved service whose listing has `rows`, the catalogue holding `lines`."""
    monkeypatch.setattr(listing, "_cache", {})
    monkeypatch.setattr(listing, "_told", {})

    def told(rows: list[dict], lines: dict | None = None) -> dict:
        path = tmp_path / "catalogue.json"
        path.write_text(json.dumps({"providers": {"here": {"api": BASE, "models": lines or {}}}}), encoding="utf-8")
        monkeypatch.setattr(modelcatalog, "PATH", path)
        settingsfile.write(workspace.home, {"LLM_BASE_URL": BASE, "LLM_API_KEY": "sk-standin-0123456789", "LLM_MODEL": "acme/plain"})

        async def fetch(base, key, openrouter):
            return listing.parse({"data": rows}, openrouter)
        monkeypatch.setattr(listing, "_fetch", fetch)
        return asyncio.run(modelbar.model_list(workspace))
    return told


def test_only_models_that_chat_are_offered_and_under_the_name_the_catalogue_knows() -> None:
    names = ["gpt-6-luna", "whisper-1", "gpt-4o-mini-tts", "gpt-image-2", "text-embedding-3-small", "gpt-realtime-2.1", "dall-e-3",
             "omni-moderation-latest", "gemini-3.1-flash-live-preview", "qwen3-asr-flash", "BAAI/bge-reranker-v2-m3",
             "deepseek-ai/DeepSeek-OCR", "models/gemini-4-carbon", "Qwen/Qwen3-VL-32B-Instruct", "olive-13b", "guardian-7b"]
    models, _ = listing.parse({"data": [{"id": name} for name in names]}, False)
    assert [m["id"] for m in models] == ["gemini-4-carbon", "gpt-6-luna", "guardian-7b", "olive-13b", "Qwen/Qwen3-VL-32B-Instruct"]


def test_what_the_service_says_of_a_model_stands_over_the_catalogues_line(listed) -> None:
    told = listed([
        {"id": "z-ai/glm-9", "pricing": {"prompt": "0.0000004", "completion": "0.0000015"}, "context_length": 202752,
         "architecture": {"input_modalities": ["text", "image"]}, "supported_parameters": ["tools"], "expiration_date": "2027-01-31"},
        {"id": "router/any", "pricing": {"prompt": "-1", "completion": "-1"}},
        {"id": "acme/known"}],
        {"z-ai/glm-9": {"context": 1000, "images": False, "cost": [9, 9, None]},
         "acme/known": {"context": 1000, "images": False, "tool_call": True, "cost": [1, 2, None]}})
    assert told["facts"]["z-ai/glm-9"] == {"context": 202752, "pictures": True, "tools": True, "price": [0.4, 1.5], "retiring": True}
    assert told["facts"]["acme/known"] == {"context": 1000, "pictures": False, "tools": True, "price": [1, 2]}
    assert told["facts"]["router/any"] == {}
    # The model in use is told of as well, known or not.
    assert told["current"] == "acme/plain" and told["facts"]["acme/plain"] == {}


def test_a_price_that_is_no_amount_is_not_told_and_a_model_listed_twice_stands_once() -> None:
    # Python's JSON reads both, and an answer to the page may hold neither.
    rows = [{"id": "a", "pricing": {"prompt": "1e999", "completion": "0"}}, {"id": "b", "pricing": {"prompt": 0.1, "completion": float("nan")}},
            {"id": "gemini-9", "context_length": 0}, {"id": "models/gemini-9"}]
    models, told = listing.parse({"data": rows}, True)
    assert told == {"a": {}, "b": {}, "gemini-9": {}}
    assert [m["id"] for m in models] == ["a", "b", "gemini-9", "openrouter/free"]


def test_claudes_own_listing_tells_a_models_window_pictures_and_its_withdrawal() -> None:
    # The fields of https://platform.claude.com/docs/en/api/models/list.
    _, told = listing.parse({"data": [{"id": "claude-9", "type": "model", "max_input_tokens": 1000000, "lifecycle": "deprecated",
                                       "capabilities": {"image_input": {"supported": True}}}]}, False)
    assert told == {"claude-9": {"context": 1000000, "pictures": True, "retiring": True}}


def test_the_list_recommends_the_newest_able_models_once_each_and_the_services_preset(listed, monkeypatch) -> None:
    monkeypatch.setattr(modelbar.guards, "placed", lambda name: "top" in name)
    line = {"tool_call": True, "images": True, "context": 1000}
    lines = {"acme/top-2": {**line, "released": "2026-12-01"}, "acme/top-1": {**line, "released": "2026-10-01"},
             "acme/top-0": {**line, "released": "2026-09-01"}, "other/top-7": {**line, "released": "2026-08-01"},
             "other/top-2": {**line, "released": "2026-11-30"},
             "acme/top-leaving": {**line, "released": "2026-12-02", "status": "deprecated"},
             "acme/top-mute": {**line, "released": "2026-12-03", "tool_call": False},
             "acme/top-voice": {"images": False, "context": 0, "chat": False}}
    told = listed([{"id": name} for name in ("acme/plain", *lines, "acme/top-2:free", "zoo/weak")], lines)
    # Two of one maker's at most, the same model at another maker once, none being retired or without tools.
    assert told["good"] == ["acme/top-2", "acme/top-1", "other/top-7", "openrouter/free"]
    assert "acme/top-voice" not in told["models"] and {"acme/top-leaving", "zoo/weak"} <= set(told["models"])
