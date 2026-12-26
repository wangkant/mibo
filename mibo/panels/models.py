"""The models the saved service lists, for the model bar to offer. Read on the
server with the saved key, which never reaches the page."""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import math
import re
import threading
import time

import httpx

from mibo.config import setup_wizard as sw
from mibo.model import chatgpt
from mibo.model.abilities import CONTEXT_FIELDS
from mibo.store import proxies

CACHE_S = 300
# A service that did not answer is asked again sooner.
MISS_CACHE_S = 30
TIMEOUT_S = 8
# OpenRouter's listing, descriptions included, is a few megabytes.
MAX_BYTES = 16 * 1024 * 1024
MAX_MODELS = 5000

# What a service lists beside its chat models, told by a part of the name: the catalogue has no line for many of them.
_NO_CHAT = re.compile(r"(?:^|[-_/.\d])(?:embed\w*|rerank\w*|whisper|tts|asr|ocr|speech|transcri\w+|realtime|live|audio|images?|"
                      r"imagen|imagine|dall|video|veo|sora|lyria|moderation|guard|safeguard)(?:$|[-_/.\d])", re.IGNORECASE)

_cache: dict[tuple[str, str], tuple[float, list | None]] = {}
# What the listing last read from each service says of its models, by id.
_told: dict[tuple[str, str], dict[str, dict]] = {}
_lock = threading.Lock()


def _free(row: dict) -> bool:
    if str(row.get("id", "")).endswith(":free"):
        return True
    pricing = row.get("pricing")
    if not isinstance(pricing, dict) or "prompt" not in pricing or "completion" not in pricing:
        return False
    try:
        return float(pricing["prompt"]) == 0 and float(pricing["completion"]) == 0
    except (TypeError, ValueError):
        return False


def _stated(row: dict) -> dict:
    """What the listing itself says of a model, as modelcatalog.facts names it: OpenRouter's fields
    (https://openrouter.ai/docs/api-reference/list-available-models) and Claude's (https://platform.claude.com/docs/en/
    api/models/list), so a model newer than the bundled catalogue is told of too."""
    found: dict = {}
    for field in (*CONTEXT_FIELDS, "max_input_tokens"):
        if isinstance(row.get(field), int) and row[field] > 0:
            found["context"] = row[field]
    makeup, takes, able = row.get("architecture"), row.get("supported_parameters"), row.get("capabilities")
    if isinstance(makeup, dict) and isinstance(makeup.get("input_modalities"), list):
        found["pictures"] = "image" in makeup["input_modalities"]
    elif isinstance(able, dict) and isinstance(able.get("image_input"), dict):
        found["pictures"] = bool(able["image_input"].get("supported"))
    if isinstance(takes, list):
        found["tools"] = "tools" in takes
    with contextlib.suppress(KeyError, TypeError, ValueError):
        price = [round(float(row["pricing"][k]) * 1e6, 4) for k in ("prompt", "completion")]
        # A router's own entry, priced as the model it picks, is written as less than nothing.
        if all(0 <= p < math.inf for p in price):
            found["price"] = price
    if row.get("expiration_date") or row.get("lifecycle") == "deprecated":
        found["retiring"] = True
    return found


def parse(answer, openrouter: bool) -> tuple[list[dict] | None, dict[str, dict]]:
    """(the models that chat, each with whether it is free; what the listing says of each)."""
    rows = answer.get("data") if isinstance(answer, dict) else None
    if not isinstance(rows, list):
        return None, {}
    models, told = [], {}
    for row in rows:
        name = row.get("id") if isinstance(row, dict) else None
        # Google writes its own names as a path.
        name = name.strip().removeprefix("models/") if isinstance(name, str) else ""
        if not name or len(name) > 256 or name in told or _NO_CHAT.search(name):
            continue
        told[name] = _stated(row)
        models.append({"id": name, "free": openrouter and _free(row)})
        if len(models) >= MAX_MODELS:
            break
    if openrouter and "openrouter/free" not in told:
        # The preset's own choice: one of the free models for each request.
        models.append({"id": "openrouter/free", "free": True})
    models.sort(key=lambda m: m["id"].lower())
    return models or None, told


async def capped(answer: httpx.Response, limit: int) -> bytearray | None:
    """A streamed 200 answer's body, or None for another status or a body over `limit` bytes."""
    if answer.status_code != 200:
        return None
    raw = bytearray()
    async for chunk in answer.aiter_bytes():
        raw.extend(chunk)
        if len(raw) > limit:
            return None
    return raw


async def _fetch(base: str, key: str, openrouter: bool) -> tuple[list[dict] | None, dict[str, dict]]:
    url = base.rstrip("/") + "/models"
    async with (httpx.AsyncClient(trust_env=not proxies.loopback(url), timeout=TIMEOUT_S) as client,
                client.stream("GET", url, headers={"Authorization": f"Bearer {key}"}) as answer):
        raw = await capped(answer, MAX_BYTES)
    if raw is None:
        return None, {}
    try:
        return parse(json.loads(raw), openrouter)
    except (ValueError, RecursionError):
        return None, {}


def _plan_rows(home) -> tuple[list[dict] | None, dict[str, dict]]:
    """The same of the ChatGPT account's own list, in its order."""
    try:
        rows = chatgpt.models(home)
    except (chatgpt.SignedOut, chatgpt.Unreachable):
        return None, {}
    told = {row["id"]: {"tools": True, **{key: row[key] for key in ("name", "context", "pictures") if key in row}}
            for row in rows}
    return [{"id": row["id"], "free": False} for row in rows] or None, told


def _slot(base: str, key: str) -> tuple[str, str]:
    return base, hashlib.sha256(key.encode()).hexdigest()


def _saved(workspace) -> tuple[str, str]:
    """The saved service's address and key; on the ChatGPT plan the account in the key's place, as the list is its own."""
    values = workspace.config()
    base, key = values.get("LLM_BASE_URL", "").strip(), values.get("LLM_API_KEY", "")
    return base, (chatgpt.account(workspace.home) or {"client": key})["client"] if chatgpt.serves(base) else key


def stated(workspace) -> dict[str, dict]:
    """What the saved service's own listing, as last read, says of each model (`_stated`)."""
    return _told.get(_slot(*_saved(workspace)), {})


async def listing(workspace) -> dict:
    base, key = _saved(workspace)
    if not base or not key:
        return {"baseUrl": base, "models": None}
    known = sw.provider_for_base(base)
    openrouter = bool(known and known.key == "openrouter")
    slot = _slot(base, key)
    with _lock:
        kept = _cache.get(slot)
    if kept and time.monotonic() < kept[0]:
        return {"baseUrl": base, "models": kept[1]}
    try:
        # The whole read is bounded, not only each wait for a byte.
        models, told = await asyncio.wait_for(asyncio.to_thread(_plan_rows, workspace.home) if chatgpt.serves(base)
                                              else _fetch(base, key, openrouter), TIMEOUT_S * 2)
    except (httpx.HTTPError, asyncio.TimeoutError, OSError, ValueError):
        models, told = None, {}
    with _lock:
        now = time.monotonic()
        for old in [s for s, (until, _m) in _cache.items() if until < now]:
            _cache.pop(old, None)
            _told.pop(old, None)
        _told[slot] = told
        _cache[slot] = (now + (CACHE_S if models else MISS_CACHE_S), models)
    return {"baseUrl": base, "models": models}
