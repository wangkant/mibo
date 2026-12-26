"""The composer's model control and Settings' model page: what the saved model can
do (model/abilities.py), the thinking level, a quick switch to another model of the same
service, and what the calls spent with the account's balance (model/spend.py)."""
from __future__ import annotations

import asyncio
import collections
import time
from pathlib import Path

from fastapi import Request

from mibo import guards
from mibo.config import setup_wizard as sw
from mibo.config import setupform
from mibo.model import abilities, chatgpt, modelcatalog, spend, usage
from mibo.model.endpoints import chat_completions_url
from mibo.model.modelfacts import Facts
from mibo.panels import models as listing
from mibo.store import settingsfile

ERRORS: frozenset[str] = frozenset({"invalid_limit", "invalid_told"})
TOLD = ("near", "reached", "confirmed")
# [own choice] The most models a list recommends.
RECOMMENDED = 6


def _runtime(workspace) -> Path:
    return usage.usage_path(workspace.home, workspace.config()).parent


def _short(model: str) -> str:
    """The name as the composer shows it: without the vendor's prefix."""
    name = model.rsplit("/", 1)[-1].removesuffix(":free")
    return model if name in ("", "free", "auto") else name


def _view(rec: dict | None) -> dict | None:
    if rec is None:
        return None
    return {**{name: abilities.told(rec, name) for name in ("tools", "pictures")}, "error": rec.get("error") or "",
            # The model answered after the check that got no answer.
            "answered": bool(rec.get("answered"))}


def check_at_start(workspace) -> None:
    """At the app's start: the saved model measured once when nothing is kept for it (`state` starts it)."""
    state(workspace)


# The models whose check was started in this run, so one that got no answer is tried again once and not at every look.
_again: set[tuple[str, str]] = set()


def _used(values: dict) -> list[str]:
    """The main model and the one that answers in the chat, which may be one set for direct messages alone: the last."""
    model = values.get("LLM_MODEL", "").strip()
    return list(dict.fromkeys((model, values.get("LLM_DM_MODEL", "").strip() or model)))


def state(workspace) -> dict:
    values = workspace.config()
    base, model = values.get("LLM_BASE_URL", "").strip(), values.get("LLM_MODEL", "").strip()
    if not (base and model and values.get("LLM_API_KEY")):
        return {"configured": False}
    url = chat_completions_url(base)
    for replies in _used(values):
        facts = Facts(url, replies, _runtime(workspace))
        task = abilities.checks.get((url, replies))
        kept = facts.measured
        # A record kept before `listed` was is taken as it is.
        again = bool(kept) and (url, replies) not in _again and bool(
            kept.get("error") or kept.get("listed", now := abilities.listed(url, replies)) != now)
        if task is None and (kept is None or again):
            # Saved or switched elsewhere, or a first start with nothing kept for it: measured once. A check that got
            # no answer at all (kept with its `error`), or made when the catalogue said something else of the model, is
            # run once more in each run of the app.
            _again.add((url, replies))
            task = abilities.start_check(workspace.home, values, url, replies, workspace.character.page_first)
        elif kept and (task is None or task.done()) and (names := abilities.due(kept, time.time())):
            task = abilities.start_check(workspace.home, values, url, replies, workspace.character.page_first, names)
    known = sw.provider_for_base(base)
    # The name of the model that answers in the chat, as its service or the catalogue tells it.
    name = (facts.measured or {}).get("name") or modelcatalog.shown_name(url, replies)
    # What the chat's own control names, and whose abilities it goes by: the model that answers there.
    return {"configured": True, "model": model, "replies": replies, "short": name or _short(replies), "name": name,
            "baseUrl": base,
            "provider": known.key if known else "other", "abilities": _view(facts.record),
            "checking": bool(task and not task.done()),
            "retiring": bool(modelcatalog.facts(url, model).get("retiring")),
            "console": spend.console_of(base),
            # On the ChatGPT plan: whether the person was told of it and asked about background use (modelbar.js askPlan).
            **({"plan": {"asked": spend.plan_unasked(_runtime(workspace)) is not None}} if chatgpt.serves(base) else {})}


def recommended(facts: dict[str, dict], preset: str) -> list[str]:
    """The models to choose from without knowing their names: those the strong list places (guards.placed) that call
    tools and are not being retired, the newest first, each once and at most two of one maker's at a router; then the
    service's preset."""
    fit = [m for m, known in facts.items() if m != preset and guards.placed(m) and ":" not in m and not m.startswith("~")
           and known.get("tools") is not False and not known.get("retiring")]
    picked: dict[str, str] = {}
    makers: collections.Counter = collections.Counter()
    for model in sorted(fit, key=lambda m: facts[m].get("released", ""), reverse=True):
        maker, _, name = model.rpartition("/")
        name = modelcatalog.listed_name(name)
        if name in picked or (maker and makers[maker] == 2):
            continue
        picked[name] = model
        makers[maker] += 1
    kept = [preset] if preset in facts else []
    return [*list(picked.values())[:RECOMMENDED - len(kept)], *kept]


async def model_list(workspace) -> dict:
    """The service's models: recently used first, then its /models listing, else the preset's own; which of them to
    recommend, and what is known of each (modelcatalog.facts, with what the listing itself says over it)."""
    values = workspace.config()
    base, model = values.get("LLM_BASE_URL", "").strip(), values.get("LLM_MODEL", "").strip()
    recent = [m for m in abilities.recent(_runtime(workspace), base) if m != model]
    found = (await listing.listing(workspace)).get("models")
    known = sw.provider_for_base(base)
    rows = found or [{"id": known.model} if known and known.model else {"id": model}]
    told = listing.stated(workspace)
    facts = {row["id"]: {**modelcatalog.facts(chat_completions_url(base), row["id"]), **told.get(row["id"], {})}
             for row in rows}
    names = [m for m, known_of in facts.items() if known_of.get("chat") is not False]
    good = recommended({m: facts[m] for m in names if m != model}, known.model if known else "")
    for one in (model, *recent):
        facts.setdefault(one, modelcatalog.facts(chat_completions_url(base), one))
    return {"current": model, "recent": recent[:5], "models": [m for m in names if m != model], "good": good,
            "free": sorted(m["id"] for m in rows if m.get("free")), "facts": facts, "listed": bool(found)}


def switch(workspace, model: str, chat: bool = False) -> None:
    """Save another model of the saved service, as Settings saves one: tried first, then saved and the character built
    again to read it. Chosen in the `chat`, it answers there: a model set for direct messages alone gives way."""
    model = str(model or "").strip()
    if not model or len(model) > 256:
        raise ValueError("model_required")
    with workspace.setup_lock:
        values = workspace.config()
        base, key = values.get("LLM_BASE_URL", "").strip(), values.get("LLM_API_KEY", "")
        if not base or not key:
            raise ValueError("key_required")
        try:
            probe = sw.probe_key(base, key, model, timeout=20)
        except Exception:
            raise ValueError("model_unreachable") from None
        if not probe.ok:
            raise ValueError(setupform.probe_error(probe))
        settingsfile.write(workspace.home, {"LLM_MODEL": model, **({"LLM_DM_MODEL": ""} if chat else {})})
        abilities.add_recent(_runtime(workspace), base, model)
        workspace.character.reload()
        workspace.model_answered()


def mount(app, workspace, body) -> None:
    @app.get("/api/modelbar")
    async def read():
        return state(workspace)

    @app.get("/api/modelbar/models")
    async def models():
        return await model_list(workspace)

    @app.post("/api/modelbar/model")
    async def choose(request: Request):
        payload = await body(request)
        values = workspace.config()
        await abilities.load(values.get("LLM_BASE_URL", ""), values.get("LLM_API_KEY", ""), str(payload.get("model") or ""))
        await asyncio.to_thread(switch, workspace, payload.get("model"), bool(payload.get("chat")))
        return state(workspace)

    @app.get("/api/usage")
    async def usage_view(fresh: int = 0):
        # The balance is read with the model's library, which would hold up a page that is opening.
        await workspace.character.page_first()
        return await spend.view(workspace.home, workspace.config(), fresh=bool(fresh))

    @app.post("/api/usage/limit")
    async def limit(request: Request):
        payload = await body(request)
        await asyncio.to_thread(spend.set_limit, _runtime(workspace), payload.get("limit"))
        return await spend.view(workspace.home, workspace.config())

    @app.post("/api/usage/told")
    async def told(request: Request):
        payload = await body(request)
        what = str(payload.get("what") or "")
        if what not in TOLD:
            raise ValueError("invalid_told")
        await asyncio.to_thread(spend.tell, _runtime(workspace), what)
        return {"ok": True}
