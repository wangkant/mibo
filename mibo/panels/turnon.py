"""The question that turns a switched-off ability on from the chat (engine/turnon.py): its routes."""
from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi import Request
from fastapi.responses import JSONResponse

from mibo.engine import turnon
from mibo.safety.cardwait import Card
from mibo.text.chatlangs import CODES


def mount(app, workspace, body) -> None:
    cards = Card(workspace, lambda: getattr(app.state, "window", None))
    home = Path(workspace.home)

    @app.post("/api/turnon/ask")
    async def turnon_ask(request: Request):
        """From the character's turn: the question for one ability, and the person's answer. Waits for it."""
        payload = await body(request)
        feature, conversation = payload.get("feature"), payload.get("conversation")
        if feature not in turnon.FEATURES or not isinstance(conversation, str):
            return JSONResponse({"error": "generic"}, status_code=400)
        if feature not in await asyncio.to_thread(turnon.off, home):
            return {"status": "on"}
        card = turnon.card_of(feature)
        yes = await cards.ask(card, conversation, {code: card[code]["title"] for code in CODES}, alone=True)
        if yes:
            await asyncio.to_thread(turnon.switch, home)
        return {"status": "on" if yes else "declined" if yes is False else "unanswered"}

    @app.get("/api/turnon/card")
    async def turnon_card():
        """The gate's reading of the question waiting, if any (said in the chat as the character's message (safety/cardwait.py); /api/confirm answers it)."""
        return {"card": cards.card}
