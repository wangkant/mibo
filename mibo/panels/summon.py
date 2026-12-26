"""Settings' “Shortcut for the small chat” (window/summon.py): on or off, its keys, and why it does not hold them."""
from __future__ import annotations

import asyncio

from fastapi import Request

ERRORS: frozenset[str] = frozenset({
    "summon_unavailable", "summon_invalid", "summon_invalid_mac", "summon_taken", "summon_types"})


def mount(app, workspace, body) -> None:
    def here():
        return getattr(getattr(app.state, "window", None), "summon", None)

    def state() -> dict:
        keys = here()
        return {"available": keys is not None, **(keys.state() if keys else {})}

    @app.get("/api/summon")
    async def summon_state():
        return await asyncio.to_thread(state)

    @app.post("/api/summon")
    async def summon_save(request: Request):
        """{"on": bool}, or {"keys": "Ctrl+Alt+M"}, which turns it on too."""
        change = await body(request)
        if here() is None:
            raise ValueError("summon_unavailable")
        if isinstance(change.get("on"), bool):
            await asyncio.to_thread(here().turn, change["on"])
        else:
            await asyncio.to_thread(here().change, str(change.get("keys") or ""))
        return await asyncio.to_thread(state)
