"""The page's own requests to the configured model (remarks, profiles, recommendations,
skills), outside the service, counted beside its tally."""
from __future__ import annotations

import time
from pathlib import Path

from mibo.llm import ModelClient, call_purpose
from mibo.usage import PAGE_USAGE_FILE, UsageBook

LANGUAGE_NAMES = {"en": "English", "zh": "Simplified Chinese", "zh-TW": "Traditional Chinese",
                  "ja": "Japanese", "ko": "Korean", "es": "Spanish", "fr": "French", "de": "German",
                  "pt-BR": "Brazilian Portuguese", "ru": "Russian"}


class PageTally:
    """Each answered request into the tally at `path` under the call's purpose, `other` counted as `unnamed`, or
    every request under `fixed`; keeps the usage the last answer reported. A tally that cannot be kept never costs
    the call."""

    def __init__(self, path: Path, *, unnamed: str = "persona", fixed: str = "") -> None:
        self.path, self.unnamed, self.fixed = path, unnamed, fixed
        self.last: dict = {}

    def __call__(self, model: str, body: dict) -> None:
        try:
            self.last = body["usage"] if isinstance(body, dict) and isinstance(body.get("usage"), dict) else {}
            label = self.fixed or call_purpose.get()
            book = UsageBook(self.path)
            book.add(model, self.last, time.time(), self.unnamed if label == "other" else label)
            book.flush(time.time())
        except Exception:
            pass


def client(base_url: str, api_key: str, model: str, count, runtime: Path | None,
           timeout_s: float = 90.0) -> ModelClient:
    """The service's own model calls, outside the service: one endpoint, no fallback."""
    return ModelClient(base_url, api_key, model, fallback_model="", fallback_base_url="", fallback_api_key="",
                       fallback_thinking=False, timeout_s=timeout_s, max_retries=1, rate_limit_cooldown_s=60,
                       fallback_duration_s=60, context_window=0, runtime=runtime, count=count)


def page_client(home: Path, values: dict, *, timeout_s: float = 90.0, unnamed: str = "persona",
                fixed: str = "") -> ModelClient:
    """The saved model service's client, counted in the page's tally (PageTally)."""
    path = usage_path(Path(home), values)
    return client(values.get("LLM_BASE_URL", "").strip(), values.get("LLM_API_KEY", "").strip(),
                  values.get("LLM_MODEL", "").strip(), PageTally(path, unnamed=unnamed, fixed=fixed), path.parent,
                  timeout_s)


def usage_path(home: Path, values: dict) -> Path:
    # Beside the service's own tally, which the App view reads with it.
    memory = Path(str(values.get("MEMORY_FILE") or "memory.json"))
    memory = memory if memory.is_absolute() else home / "runtime" / memory
    return memory.with_name(PAGE_USAGE_FILE)
