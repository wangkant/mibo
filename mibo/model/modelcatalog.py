"""What a model can do, its window and its price, from the bundled snapshot of the models.dev catalogue
(modelcatalog.json, MIT; refreshed per release, never fetched at run time). A match by name alone, at a service the
catalogue does not list, gives the window and abilities only, never a price. A line never says how a request is
spelled: that stays measured and learned from refusals. Prices are USD per token."""
from __future__ import annotations

import functools
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

from mibo.model import chatgpt

PATH = Path(__file__).with_name("modelcatalog.json")
# Effort values that turn reasoning off or to its least.
_OFF_EFFORTS = ("none", "minimal", "low")
# The services' effort values, the least first.
_EFFORTS = ("none", "minimal", "low", "medium", "high", "xhigh", "max")
# A trailing date a service puts on a model's snapshot: MMDD (DeepSeek's deepseek-r1-0528), YYMMDD, YYYYMMDD, or
# YYYY-MM-DD (Alibaba's qwen-plus-2025-04-28, OpenAI's gpt-4o-2024-08-06); a real month and day, at the very end.
_MONTH_DAY = r"(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])"
_DATED = re.compile(rf"-(?:\d{{4}}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])|(?:\d{{2}}|\d{{4}})?{_MONTH_DAY})$")


def _address(url: str) -> tuple[str, str]:
    """(host with any port, base path) of a base or chat-completions URL."""
    parts = urlsplit(url or "")
    host = (parts.hostname or "") + (f":{parts.port}" if parts.port else "")
    return host, parts.path.removesuffix("/chat/completions").rstrip("/")


@functools.cache
def _load(path: Path) -> list[tuple[str, str, dict]]:
    """(host, base path, models) per provider."""
    data = json.loads(path.read_text(encoding="utf-8"))
    return [(*_address(provider["api"]), provider["models"]) for provider in data["providers"].values()]


def entry(url: str, model: str) -> dict | None:
    host, path = _address(url)
    if not host or not model:
        return None
    # The provider at this exact address first (a coding plan shares its host with the pay-as-you-go one).
    for _, _, models in sorted((p for p in _load(PATH) if p[0] == host), key=lambda p: p[1] != path):
        line = models.get(model)
        if line is None:
            line = next((v for k, v in models.items() if k.lower() == model.lower()), None)
        if line is not None:
            return line
    return None


def bare(model: str) -> str:
    """A model id without any vendor/ prefix a router or relay puts before it, in lower case."""
    return str(model or "").rsplit("/", 1)[-1].lower()


def undated(name: str) -> str:
    """`name` without a trailing snapshot date (`_DATED`)."""
    return _DATED.sub("", name)


def listed_name(model: str) -> str:
    """A model id as the list matches it: lower case, no vendor/ prefix, no :suffix, no trailing date
    (modelcatalog's own reduction)."""
    return undated(bare(model).split(":")[0])


def fits(pattern: str, model: str) -> bool:
    """`model` is `pattern`, or starts with it before its one trailing "*" (model/modelprofile.py matches by this too)."""
    name, pattern = listed_name(model), pattern.lower()
    return name.startswith(pattern[:-1]) if pattern.endswith("*") else name == pattern


@functools.cache
def _by_name(path: Path) -> dict[str, list[dict]]:
    """Every service's lines by bare id."""
    found: dict[str, list[dict]] = {}
    for _, _, models in _load(path):
        for name, line in models.items():
            found.setdefault(bare(name), []).append(line)
    return found


def named(model: str) -> dict | None:
    """The exact bare id first, so a dated model the catalogue lists is its own line; else the id without its date.
    Of the services that list it, the smallest window: a larger one would be refused, a smaller only costs room
    [own choice]."""
    lines = _by_name(PATH)
    for name in dict.fromkeys((bare(model), undated(bare(model)))):
        if name and lines.get(name):
            return min(lines[name], key=lambda line: int(line.get("context") or 0) or float("inf"))
    return None


def toggles(line: dict) -> bool:
    return bool(line.get("reasoning")) and any(o.get("type") == "toggle" for o in line.get("reasoning_options") or [])


def lowest_effort(line: dict | None) -> str:
    if not line or not line.get("reasoning") or toggles(line):
        return ""
    values = _effort_values(line)
    return values[0] if values and values[0] in _OFF_EFFORTS else ""


def _effort_values(line: dict) -> list[str]:
    return next((o.get("values") or [] for o in line.get("reasoning_options") or [] if o.get("type") == "effort"), [])


def takes_effort(url: str, model: str) -> bool | None:
    """Whether the model takes an effort word; None for a model the catalogue does not list."""
    line = entry(url, model) or named(model)
    return None if line is None else bool(_effort_values(line))


def nearest_effort(url: str, model: str, word: str) -> str:
    """`word`, or where the model's listed values lack it the next one up, else the highest it takes: a service refuses
    a value it does not list."""
    listed = [v for v in _EFFORTS[1:] if v in _effort_values(entry(url, model) or named(model) or {})]
    return next((v for v in listed if _EFFORTS.index(v) >= _EFFORTS.index(word)), listed[-1] if listed else word)


def abilities(url: str, model: str) -> dict | None:
    line = entry(url, model) or named(model)
    if line is None:
        return None
    reasons = bool(line.get("reasoning"))
    return {"tools": "yes" if line.get("tool_call") else "no",
            "pictures": "yes" if line.get("images") else "no",
            # The catalogue states structured output; plain JSON mode without it is left to the check.
            "json": "yes" if line.get("structured_output") else "",
            "thinking": "yes" if reasons else "no",
            # The parameter that turns thinking on is the check's to find; until then replies do not think.
            "thinking_detail": {"reasons": reasons, "param": "",
                                "off": not reasons or toggles(line) or lowest_effort(line) in ("none", "minimal")},
            "context_catalogue": int(line.get("context") or 0),
            "output_catalogue": int(line.get("output") or 0)}


def fixed_temperature(url: str, model: str) -> bool:
    line = entry(url, model)
    return line is not None and line.get("temperature") is False


def shown_name(url: str, model: str) -> str:
    """The name a model goes by, at its service or at another that lists this very id with its date; "" where none tells."""
    lines = [entry(url, model) or {}, *_by_name(PATH).get(bare(model), [])]
    return next((line["name"] for line in lines if line.get("name")), "")


def facts(url: str, model: str) -> dict:
    """What a list of models tells of one, each fact only where it is known: `name`, `context`, `price` (USD per million tokens in
    and out), `pictures`, `tools`, `chat` (False for one that answers in no words), `retiring`, `released`."""
    line = entry(url, model)
    known = line or named(model) or {}
    found = {"name": shown_name(url, model) or None, "context": known.get("context") or None, "pictures": known.get("images"), "tools": known.get("tool_call"),
             "chat": known.get("chat"), "released": known.get("released"),
             "price": None if chatgpt.serves(url) else ((line or {}).get("cost") or [])[:2] or None,
             "retiring": (line or {}).get("status") == "deprecated" or None}
    return {name: value for name, value in found.items() if value is not None}


def price(url: str, model: str):
    # What a plan includes has no price per token, though the same models have one at the same host.
    cost = None if chatgpt.serves(url) else (entry(url, model) or {}).get("cost")
    if not cost or cost[0] is None or cost[1] is None:
        return None
    # USD per token of input, output, cached input and input written to the cache; a line made before cache writes were
    # kept (tools/modelcatalog.py COSTS) has three.
    return tuple(None if one is None else one / 1e6 for one in (*cost, None)[:4])
