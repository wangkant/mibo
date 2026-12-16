"""The person's standing rules (safety/standing.py): listed and removed in Settings, added by the settings tool."""
from __future__ import annotations

import asyncio

from fastapi import Request
from fastapi.responses import JSONResponse

from mibo import guards
from mibo.safety import crossing, standing


def mount(app, workspace, body) -> None:
    @app.get("/api/standing")
    async def standing_list():
        """Settings › Privacy & security's list, and the settings tool's reading of it."""
        return {"rules": await asyncio.to_thread(standing.rules, workspace)}

    @app.post("/api/standing")
    async def standing_change(request: Request):
        """{"remove": id} from Settings or the settings tool; {"add": text, "restricts": True for a limit} from the
        settings tool alone, past its gate (engine/appmap.py), kept with the chat of the turn under way. The text is checked
        here again to be the person's whole message of that turn or one whole sentence of it, so no caller of this route keeps a part of
        one or words of anyone else. -> {"rules"}."""
        payload = await body(request)
        if isinstance(payload.get("remove"), int):
            left = await asyncio.to_thread(standing.remove, workspace, payload["remove"])
            if left is None:
                return JSONResponse({"error": "no rule by that number"}, status_code=404)
            return {"rules": left}
        text = payload.get("add")
        if not isinstance(text, str) or not 0 < len(text) <= standing.LONGEST:
            return JSONResponse({"error": "generic"}, status_code=400)
        if not crossing.said_in(workspace, text):
            return JSONResponse({"error": "not their words in this turn"}, status_code=403)
        kept = await asyncio.to_thread(standing.add, workspace, text, str(guards.doing(workspace).get("conversation") or ""),
                                       standing.asked_before(workspace), payload.get("restricts") is True)
        if kept is None:
            return JSONResponse({"error": f"full: {standing.MOST} rules are kept; one must be removed first"},
                                status_code=409)
        return {"rules": kept}
