"""The profile panel: what the character knows of its owner, for the owner to read and edit.

An edit that changes a text, and the first run's free-text answer, are rewritten by the model at once, so a "not this"
becomes a rule.
"""
from __future__ import annotations

import asyncio

from fastapi import Request

from mibo.feed import profile

ERRORS: frozenset[str] = frozenset({"profile_invalid"})


class Profile:
    def __init__(self, workspace):
        self.ws = workspace

    def view(self) -> dict:
        runtime = self.ws.runtime()
        return {**profile.load(runtime),
                "sources": [{"key": s.key, "name": s.name, "about": s.about}
                            for s in profile.readable_sources(runtime).values()],
                "calls": profile.calls(runtime)}

    async def edit(self, payload: dict) -> dict:
        if not isinstance(payload, dict):
            raise ValueError("profile_invalid")
        changed = await asyncio.to_thread(profile.edit, self.ws.runtime(), payload)
        rewritten = changed and await profile.rewrite(self.ws.runtime(), self.ws.home)
        return {**await asyncio.to_thread(self.view), "rewritten": rewritten}

    async def answer(self, payload: dict) -> dict:
        rewritten = await profile.answer(self.ws.runtime(), self.ws.home, (payload or {}).get("text"))
        return {**await asyncio.to_thread(self.view), "rewritten": rewritten}


def mount(app, workspace, body) -> None:
    panel = Profile(workspace)

    @app.get("/api/profile")
    async def profile_view():
        return await asyncio.to_thread(panel.view)

    @app.post("/api/profile")
    async def profile_edit(request: Request):
        return await panel.edit(await body(request))

    @app.post("/api/profile/answer")
    async def profile_answer(request: Request):
        return await panel.answer(await body(request))
