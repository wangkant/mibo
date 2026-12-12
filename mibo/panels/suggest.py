"""The message the person would likely send next (mibo/suggest.py): `POST /api/chat/suggest` guesses it for a chat once
a reply has come and `POST /api/chat/suggest/stop` cancels that call, and `GET/POST /api/suggest/settings` is its
switch in Settings › This computer."""
from __future__ import annotations

import asyncio

from fastapi import Request

from .. import suggest
from ..pagechat import MAIN_CHAT

ERRORS: frozenset[str] = frozenset({"suggest_invalid"})


def mount(app, workspace, body) -> None:
    @app.post("/api/chat/suggest")
    async def chat_suggest(request: Request):
        return await workspace.suggest(str((await body(request)).get("chat") or MAIN_CHAT))

    @app.post("/api/chat/suggest/stop")
    async def chat_suggest_stop(request: Request):
        # The page says so when they type or leave the chat: an aborted fetch does not close its connection.
        workspace.stop_suggesting(str((await body(request)).get("chat") or MAIN_CHAT))
        return {"ok": True}

    @app.get("/api/suggest/settings")
    async def suggest_settings():
        return await asyncio.to_thread(suggest.settings, workspace._runtime())

    @app.post("/api/suggest/settings")
    async def suggest_save(request: Request):
        on = (await body(request)).get("on")
        if not isinstance(on, bool):
            raise ValueError("suggest_invalid")
        return await asyncio.to_thread(suggest.save_settings, workspace._runtime(), on)
