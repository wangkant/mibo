"""Whether the character goes out on its own and how often: walks/walks-on and walks/walks-count of the settings
tool (engine/appmap.py), which Mibo keeps with no page. The time of the day's first walk (ROAM_AT) is read from the home's
settings only.

GET /api/walks is both; POST /api/walks changes {on} or {walks}, written to the home's settings and applied to the
walk loop at once.
"""
from __future__ import annotations

import asyncio

from fastapi import Request

from mibo.store import settingsfile
from mibo.store.config_env import env_bool, env_int

ERRORS: frozenset[str] = frozenset({"walks_invalid"})
WALKS_MAX = 6


def mount(app, workspace, body) -> None:
    def walker():
        agent = workspace.character.agent
        return agent.roam if agent is not None else None

    def view() -> dict:
        values = workspace.config()
        return {"on": env_bool("ROAM_ENABLED", True, env=values),
                "walks": env_int("ROAM_WALKS_A_DAY", 3, minimum=0, maximum=WALKS_MAX, env=values)}

    def change(payload: dict) -> dict:
        roam = walker()
        on, walks = payload.get("on"), payload.get("walks")
        if (on is not None and not isinstance(on, bool)) or (walks is not None and (
                isinstance(walks, bool) or not isinstance(walks, int) or not 0 <= walks <= WALKS_MAX)):
            raise ValueError("walks_invalid")
        changes = {**({"ROAM_ENABLED": "true" if on else "false"} if on is not None else {}),
                   **({"ROAM_WALKS_A_DAY": str(walks)} if walks is not None else {})}
        with workspace.setup_lock:
            settingsfile.write(workspace.home, changes)
        if roam:
            # The walk loop reads its settings as it goes: the change holds from its next look.
            roam.settings.roam_enabled = on if on is not None else roam.settings.roam_enabled
            roam.settings.roam_walks_a_day = walks if walks is not None else roam.settings.roam_walks_a_day
        return view()

    @app.get("/api/walks")
    async def walks_view():
        return await asyncio.to_thread(view)

    @app.post("/api/walks")
    async def walks_change(request: Request):
        shown = await asyncio.to_thread(change, await body(request))
        if walker():
            walker().changed()
        return shown
