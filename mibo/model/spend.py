"""What the model calls spent, the account's balance, and the person's monthly limit, past which background work that
spends unasked is paused. Cost is the service's reported cost per call, else tokens times the catalogue's price
(USD per token); with neither, tokens only."""
from __future__ import annotations

import asyncio
import json
import logging
import time
from pathlib import Path
from urllib.parse import urlsplit

from mibo.model import chatgpt, modelcatalog, transport, usage
from mibo.model.abilities import problem_now, runtime_of
from mibo.model.endpoints import PLAN_PROBLEMS, chat_completions_url
from mibo.store.appfiles import json_known, json_to_change
from mibo.store.storage import FileLock, atomic_write_text

logger = logging.getLogger("agent")

FILE = "spend.json"
# The groups the page shows, and the call purposes (usage.PURPOSES) in each.
GROUPS = (("chat", ("reply", "gate", "search", "tools", "proactive")),
          ("memory", ("memory", "learning", "filing")),
          ("recommend", ("recommend", "sorting")),
          ("operate", ("operate",)),
          ("other", ("check", "persona", "other")))
# Spending without being asked: paused at the limit.
UNASKED = ("memory", "learning", "sorting", "proactive")
NEAR = 0.8
BALANCE_EVERY_S = 180
STATE_EVERY_S = 30
TIMEOUT_S = 8

_balances: dict[tuple, tuple[float, dict | None]] = {}
_states: dict[Path, tuple[float, bool]] = {}


def _group(label: str) -> str:
    label = usage.purpose_of(label)
    return next((g for g, labels in GROUPS if label in labels), "other")


def _read(runtime) -> dict:
    """PermissionError while another program has held it since before it was first read (appfiles.json_known): the limit
    is never taken for none."""
    return json_known(Path(runtime) / FILE)


def change(runtime, edit) -> dict:
    path = Path(runtime) / FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    with FileLock(path.with_suffix(".lock"), timeout=10):
        data = json_to_change(path)
        edit(data)
        atomic_write_text(path, json.dumps(data, ensure_ascii=False), fsync=False)
    _states.pop(Path(runtime), None)
    return data


def month_of(now: float) -> str:
    return time.strftime("%Y-%m", time.localtime(now))


# ------------------------------------------------------------------- usage --

def _row_cost(row: dict, price) -> float | None:
    """A model's day row in USD: as reported for every call, else at the listed price."""
    calls = usage._count(row.get("calls"))
    if calls and usage._count(row.get("costed")) >= calls:
        return float(usage._count(row.get("cost")))
    if price:
        # A price kept before cache writes were priced has three parts.
        given, out, read, write = (*price, None)[:4]
        cached, written = usage._count(row.get("cached_tokens")), usage._count(row.get("cache_write_tokens"))
        fresh = max(0, usage._count(row.get("prompt_tokens")) - cached - written)
        return fresh * given + cached * (given if read is None else read) + written * (given if write is None else write) \
            + usage._count(row.get("completion_tokens")) * out
    return None


def _add(into: dict, row: dict, price) -> None:
    tokens = usage._count(row.get("prompt_tokens")) + usage._count(row.get("completion_tokens"))
    cost = _row_cost(row, price)
    into["tokens"] += tokens
    if tokens and cost is None:
        into["unpriced"] += tokens
    into["cost"] += cost or 0.0
    # Split by purpose: tokens as kept per purpose, the cost in proportion to them.
    split_in = row.get("in_by") if isinstance(row.get("in_by"), dict) else {}
    split_out = row.get("out_by") if isinstance(row.get("out_by"), dict) else {}
    named = 0
    for label in set(split_in) | set(split_out):
        n = usage._count(split_in.get(label)) + usage._count(split_out.get(label))
        named += n
        _put(into["by"], _group(label), n, (cost or 0.0) * n / tokens if tokens else 0.0)
    if tokens > named:
        # Tokens from before purposes kept tokens: under the purpose most of the calls had.
        calls = row.get("purposes") if isinstance(row.get("purposes"), dict) else {}
        label = max(calls, key=lambda k: usage._count(calls[k])) if calls else "other"
        rest = tokens - named
        _put(into["by"], _group(label), rest, (cost or 0.0) * rest / tokens)


def _put(by: dict, group: str, tokens: float, cost: float) -> None:
    slot = by.setdefault(group, {"tokens": 0, "cost": 0.0})
    slot["tokens"] += tokens
    slot["cost"] += cost


def _empty() -> dict:
    return {"tokens": 0, "cost": 0.0, "unpriced": 0, "by": {}}


def _out(total: dict) -> dict:
    """`cost` None when some of the tokens have no known price; `known` what the rest cost."""
    priced = total["unpriced"] == 0
    return {"tokens": int(total["tokens"]), "cost": round(total["cost"], 6) if priced and total["tokens"] else
            (0.0 if not total["tokens"] else None), "known": round(total["cost"], 6),
            "by": [{"group": g, "tokens": int(total["by"][g]["tokens"]),
                    "cost": round(total["by"][g]["cost"], 6) if priced else None}
                   for g, _ in GROUPS if total["by"].get(g, {}).get("tokens")]}


def month_view(runtime, prices: dict | None = None, now: float | None = None) -> dict:
    """Today's and this month's tokens and cost, each split by group; a cost is None
    when any of its tokens has no known price."""
    now = time.time() if now is None else now
    runtime = Path(runtime)
    days = usage.merged(usage.load(runtime / usage.USAGE_FILE),
                        usage.load(runtime / usage.PAGE_USAGE_FILE))
    prices = prices if prices is not None else {m: tuple(p) for m, p in (_read(runtime).get("prices") or {}).items()}
    today, month = usage.day_of(now), month_of(now)
    totals = {"today": _empty(), "month": _empty()}
    for day, models in days.items():
        if not day.startswith(month):
            continue
        for model, row in models.items():
            price = prices.get(model)
            _add(totals["month"], row, price)
            if day == today:
                _add(totals["today"], row, price)
    return {"today": _out(totals["today"]), "month": _out(totals["month"]), "currency": "USD"}


def prices_of(values: dict, models: set) -> dict:
    """{model: (input, output, cached input or None, cache write or None)} per token for the models used, at the saved service or the
    fallback's own, as the catalogue lists them."""
    bases = [values.get(k, "").strip() for k in ("LLM_BASE_URL", "LLM_FALLBACK_BASE_URL")]
    found = {}
    for model in models:
        price = next((p for p in (modelcatalog.price(b, model) for b in bases if b) if p), None)
        if price:
            found[model] = price
    return found


def keep_prices(runtime, prices: dict, models: set) -> None:
    """The prices of the models used, for the limit's check in the service process."""
    used = {m: list(p) for m, p in prices.items() if m in models}
    if used and used != (_read(runtime).get("prices") or {}):
        change(runtime, lambda data: data.__setitem__("prices", used))


# ----------------------------------------------------------------- balance --

def _num(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _openrouter(body: dict) -> dict | None:
    data = body.get("data") if isinstance(body.get("data"), dict) else None
    if data is None:
        return None
    free = data.get("free_model_daily_requests") if isinstance(data.get("free_model_daily_requests"), dict) else {}
    left = _num(data.get("limit_remaining"))
    return {"currency": "USD", "remaining": left, "limit": _num(data.get("limit")),
            "usedMonth": _num(data.get("usage_monthly")),
            "freeLeft": free.get("remaining") if isinstance(free.get("remaining"), int) else None,
            "freeLimit": free.get("limit") if isinstance(free.get("limit"), int) else None,
            "kind": "key" if left is not None else "usage"}


def _deepseek(body: dict) -> dict | None:
    infos = [i for i in body.get("balance_infos") or [] if isinstance(i, dict)]
    if not infos:
        return None
    first = next((i for i in infos if _num(i.get("total_balance"))), infos[0])
    return {"currency": str(first.get("currency") or "CNY"), "remaining": _num(first.get("total_balance")),
            "kind": "balance"}


def _siliconflow(body: dict, base: str) -> dict | None:
    data = body.get("data") if isinstance(body.get("data"), dict) else None
    if data is None:
        return None
    return {"currency": "USD" if ".com" in base else "CNY", "remaining": _num(data.get("totalBalance")),
            "kind": "balance"}


def _moonshot(body: dict, base: str) -> dict | None:
    data = body.get("data") if isinstance(body.get("data"), dict) else None
    if data is None:
        return None
    return {"currency": "USD" if "moonshot.ai" in base else "CNY",
            "remaining": _num(data.get("available_balance")), "kind": "balance"}


# Each service's own balance endpoint, as its documentation gives it: (path beside the base, reader).
# OpenRouter GET /api/v1/key; DeepSeek GET /user/balance; SiliconFlow GET /v1/user/info;
# Moonshot GET /v1/users/me/balance (platform.kimi.com and platform.kimi.ai alike).
BALANCE = {
    "openrouter": ("/key", lambda body, base: _openrouter(body)),
    "deepseek": ("/user/balance", lambda body, base: _deepseek(body)),
    "siliconflow": ("/user/info", _siliconflow),
    "moonshot": ("/users/me/balance", _moonshot),
}
# Where the account's spending is shown, for services whose console page for it is known.
CONSOLE = {
    "openrouter": "https://openrouter.ai/settings/credits",
    "deepseek": "https://platform.deepseek.com/usage",
    "openai": "https://platform.openai.com/usage",
    "chatgpt": chatgpt.USAGE_PAGE,
}


def service_of(base: str):
    from mibo.config import setup_wizard as sw  # noqa: PLC0415 up
    return sw.provider_for_base(base)


def console_of(base: str) -> str:
    known = service_of(base)
    if known is None:
        return ""
    abroad = bool(known.abroad) and urlsplit(base).hostname == urlsplit(known.abroad[0]).hostname
    return CONSOLE.get(known.key) or (known.abroad[1] if abroad else known.key_url)


async def balance(values: dict, *, fresh: bool = False) -> dict | None:
    """The balance from the saved service's own endpoint, at most every BALANCE_EVERY_S;
    None where the service has no such endpoint or it did not answer."""
    base, key = values.get("LLM_BASE_URL", "").strip(), values.get("LLM_API_KEY", "")
    known = service_of(base)
    if not base or not key or known is None or known.key not in BALANCE:
        return None
    slot = (base, key[-8:])
    kept = _balances.get(slot)
    if kept and time.monotonic() - kept[0] < (60 if fresh else BALANCE_EVERY_S):
        return kept[1]
    await transport.loaded()
    import openai  # noqa: PLC0415 heavy

    path, read = BALANCE[known.key]
    # DeepSeek documents the path at its root, beside no /v1.
    root = base.rstrip("/")
    if known.key == "deepseek":
        root = root.removesuffix("/v1")
    found = None
    try:
        body = await transport.client(chat_completions_url(base), key).get(
            root + path, cast_to=object, options={"timeout": TIMEOUT_S})
        found = read(body, base)
    except (openai.APIError, AttributeError) as e:
        logger.info("[Agent] balance not read: %s", type(e).__name__)
    if found is not None:
        found["at"] = time.time()
    _balances[slot] = (time.monotonic(), found)
    return found


# ------------------------------------------------------------------- limit --

def limit_of(runtime) -> dict | None:
    """{"kind": "cost" (USD) or "tokens", "value"}, or None when the person set none."""
    value = _read(runtime).get("limit")
    if not isinstance(value, dict) or value.get("kind") not in ("cost", "tokens"):
        return None
    amount = _num(value.get("value"))
    return {"kind": value["kind"], "value": amount} if amount and amount > 0 else None


def set_limit(runtime, value) -> None:
    if value is None:
        change(runtime, lambda data: data.pop("limit", None))
        return
    if not isinstance(value, dict) or value.get("kind") not in ("cost", "tokens") \
            or not (_num(value.get("value")) or 0) > 0 or _num(value.get("value")) > 1e12:
        raise ValueError("invalid_limit")
    change(runtime, lambda data: data.__setitem__("limit", {"kind": value["kind"], "value": _num(value["value"])}))


def limit_state(runtime, view: dict | None = None, now: float | None = None) -> dict | None:
    """The limit with the share of it used this month: "ok", "near" (from 80 percent) or
    "reached"; and which notices were already shown this month."""
    limit = limit_of(runtime)
    if limit is None:
        return None
    now = time.time() if now is None else now
    view = view or month_view(runtime, now=now)
    # Where some tokens have no price, what the rest cost is all that is known.
    used = view["month"]["known"] if limit["kind"] == "cost" else view["month"]["tokens"]
    share = used / limit["value"]
    told = _read(runtime).get("told") or {}
    month = month_of(now)
    return {**limit, "used": used, "share": round(share, 4),
            "state": "reached" if share >= 1 else "near" if share >= NEAR else "ok",
            "told": [k for k, v in told.items() if v == month]}


def tell(runtime, what: str, now: float | None = None) -> None:
    month = month_of(time.time() if now is None else now)

    def edit(data):
        told = dict(data.get("told") or {})
        told[what] = month
        data["told"] = told
    change(runtime, edit)


def paused(runtime) -> bool:
    runtime = Path(runtime)
    kept = _states.get(runtime)
    if kept and time.monotonic() - kept[0] < STATE_EVERY_S:
        return kept[1]
    try:
        state = limit_state(runtime)
    except PermissionError:
        # What is left of the limit is not known: what spends unasked waits.
        return True
    value = bool(state and state["state"] == "reached")
    _states[runtime] = (time.monotonic(), value)
    return value


def plan_unasked(runtime) -> bool | None:
    """Whether the person lets work they did not ask for use their ChatGPT plan; None before they were asked. While another
    program holds what they said and it is not known, it waits and nobody is asked."""
    try:
        allowed = _read(runtime).get("plan_unasked")
    except PermissionError:
        return False
    return allowed if isinstance(allowed, bool) else None


def allow_plan(runtime, allowed: bool) -> None:
    change(runtime, lambda data: data.__setitem__("plan_unasked", bool(allowed)))


def ask_about_plan(runtime) -> None:
    """The person is asked at the plan's next use: its account is not the one they answered for, if they did."""
    change(runtime, lambda data: data.pop("plan_unasked", None))


def paused_for(caller, label: str, model: str) -> bool:
    """Before a call to `model`: the work that spends unasked waits while the limit is reached, and on a ChatGPT plan
    until the person has allowed it ("Obtain express consent before background use", openai.com/policies/
    sign-in-with-chatgpt-terms, 3.1). The caller answers as it does without a model ("" or None)."""
    if usage.purpose_of(label) not in UNASKED:
        return False
    runtime = runtime_of(caller)
    if runtime is None:
        return False
    url = caller.endpoint_for(model)[0]
    why = ""
    if chatgpt.serves(url) and not plan_unasked(runtime):
        why = "background use of the ChatGPT plan is not allowed in Settings"
    elif chatgpt.serves(url) and problem_now(runtime, url, model) in PLAN_PROBLEMS:
        # At the limit "pause new requests", and an account not allowed is not asked again (errors-and-recovery): until a
        # message of the person's is answered.
        why = "the ChatGPT plan refused the last request, for its limit, the account or the sign-in"
    elif paused(runtime):
        why = "the monthly limit set in Settings is reached, until next month or a higher limit"
    if why and not caller.paused_said:
        caller.paused_said = True
        logger.info("[Agent] %s; memory folds, the sorting of finds and remarks of its own wait", why)
    return bool(why)


def _spent(home: Path, values: dict) -> tuple[dict, dict | None]:
    """This month's use and the limit's state, read from the tallies on disk; the prices of the models used are kept
    for the limit's check in the service process."""
    runtime = usage.usage_path(Path(home), values).parent
    days = usage.merged(usage.load(runtime / usage.USAGE_FILE), usage.load(runtime / usage.PAGE_USAGE_FILE))
    used_models = {m for models in days.values() for m in models}
    # A model of a service left this month keeps the price it was used at.
    kept = {m: tuple(p) for m, p in (_read(runtime).get("prices") or {}).items() if m in used_models}
    prices = {**kept, **prices_of(values, used_models)}
    if prices:
        keep_prices(runtime, prices, used_models)
    month = month_view(runtime, prices or None)
    return month, limit_state(runtime, month)


async def view(home: Path, values: dict, *, fresh: bool = False) -> dict:
    """Everything the usage popover and the Settings section show; the files are read off the event loop."""
    base = values.get("LLM_BASE_URL", "").strip()
    known = service_of(base)
    month, limit = await asyncio.to_thread(_spent, home, values)
    return {"usage": month, "balance": await balance(values, fresh=fresh),
            "balanceKnown": bool(known and known.key in BALANCE),
            "local": bool(known and not known.needs_key), "plan": chatgpt.serves(base),
            "console": console_of(base), "service": known.key if known else "other",
            "limit": limit}
