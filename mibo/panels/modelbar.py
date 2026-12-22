"""The composer's model control and Settings' model page: what the saved model can
do (model/abilities.py), the thinking level, a quick switch to another model of the same
service, and what the calls spent with the account's balance (model/spend.py)."""
from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi import Request

from mibo.config import setup_wizard as sw
from mibo.model import abilities, spend, usage
from mibo.model.endpoints import chat_completions_url, model_problem
from mibo.model.modelfacts import Facts
from mibo.panels import models as listing
from mibo.store import settingsfile

ERRORS: frozenset[str] = frozenset({"invalid_limit", "invalid_told"})
TOLD = ("near", "reached", "confirmed")
# endpoints.model_problem's kinds as the save's error codes.
PROBE_ERRORS = {"key": "key_rejected", "limited": "model_limited", "no_balance": "model_no_balance",
                "not_found": "model_not_found"}


def _runtime(workspace) -> Path:
    return usage.usage_path(workspace.home, workspace.config()).parent


def _short(model: str) -> str:
    """The name as the composer shows it: without the vendor's prefix."""
    name = model.rsplit("/", 1)[-1].removesuffix(":free")
    return model if name in ("", "free", "auto") else name


def _view(rec: dict | None) -> dict | None:
    if rec is None:
        return None
    return {**{n: rec.get(n) or "" for n in abilities.NAMES}, "at": rec.get("at"), "error": rec.get("error") or "",
            # The model answered after the check that got no answer.
            "answered": bool(rec.get("answered")), "efforts": abilities.efforts(rec)}


def check_at_start(workspace) -> None:
    """At the app's start: the saved model measured once when nothing is kept for it (`state` starts it)."""
    state(workspace)


# The models whose check was started in this run, so one that got no answer is tried again once and not at every look.
_again: set[tuple[str, str]] = set()


def state(workspace) -> dict:
    values = workspace.config()
    base, model = values.get("LLM_BASE_URL", "").strip(), values.get("LLM_MODEL", "").strip()
    if not (base and model and values.get("LLM_API_KEY")):
        return {"configured": False}
    url = chat_completions_url(base)
    facts = Facts(url, model, _runtime(workspace))
    task = abilities.checks.get((url, model))
    kept = facts.measured
    again = bool(kept and kept.get("error")) and (url, model) not in _again
    if task is None and (kept is None or again):
        # Saved or switched elsewhere, or a first start with nothing kept for it: measured once. A check that got
        # no answer at all (kept with its `error`) is run once more in each run of the app.
        _again.add((url, model))
        task = abilities.start_check(workspace.home, values, url, model)
    known = sw.provider_for_base(base)
    return {"configured": True, "model": model, "short": _short(model), "baseUrl": base,
            "provider": known.key if known else "other", "abilities": _view(facts.record),
            "checking": bool(task and not task.done()),
            "console": spend.console_of(base)}


async def model_list(workspace) -> dict:
    """The service's models: recently used first, then its /models listing, else the preset's own."""
    values = workspace.config()
    base, model = values.get("LLM_BASE_URL", "").strip(), values.get("LLM_MODEL", "").strip()
    recent = [m for m in abilities.recent(_runtime(workspace), base) if m != model]
    found = (await listing.listing(workspace)).get("models")
    known = sw.provider_for_base(base)
    names = [m["id"] for m in found] if found else ([known.model] if known and known.model else [])
    free = {m["id"] for m in found or [] if m.get("free")}
    return {"current": model, "recent": recent[:5], "models": [m for m in names if m != model],
            "free": sorted(free), "listed": bool(found)}


def probe_error(probe) -> str:
    """The code for a model probe that failed (an empty balance included); never the service's own text, which
    may echo a key."""
    problem = model_problem(probe.status, probe.detail) if probe.status else ""
    return PROBE_ERRORS.get(problem, "model_unreachable")


def switch(workspace, model: str) -> None:
    """Save another model of the saved service, as Settings saves one: tried first,
    then saved and the character built again to read it."""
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
            raise ValueError(probe_error(probe))
        settingsfile.write(workspace.home, {"LLM_MODEL": model})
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
        await asyncio.to_thread(switch, workspace, payload.get("model"))
        return state(workspace)

    @app.post("/api/modelbar/check")
    async def check(request: Request):
        await body(request)
        values = workspace.config()
        if not values.get("LLM_API_KEY"):
            raise ValueError("key_required")
        url, model = chat_completions_url(values.get("LLM_BASE_URL", "")), values.get("LLM_MODEL", "").strip()
        task = abilities.checks.get((url, model))
        if task is not None and task.done():
            abilities.checks.pop((url, model))
        await asyncio.shield(abilities.start_check(workspace.home, values, url, model))
        return state(workspace)

    @app.get("/api/usage")
    async def usage_view(fresh: int = 0):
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
