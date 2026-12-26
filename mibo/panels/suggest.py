"""The message the person would likely send next (mibo/feed/suggest.py): `POST /api/chat/suggest` gives the one that came
with a chat's last reply, once."""
from __future__ import annotations

from fastapi import Request

from mibo.engine.pagechat import MAIN_CHAT

ERRORS: frozenset[str] = frozenset()


def mount(app, workspace, body) -> None:
    @app.post("/api/chat/suggest")
    async def chat_suggest(request: Request):
        return workspace.suggest(str((await body(request)).get("chat") or MAIN_CHAT))
