"""The person's answer to a step waiting on their yes (safety/cardwait.py), as the app's page sends it."""
from __future__ import annotations

from fastapi import Request
from fastapi.responses import JSONResponse

from mibo.panels.page import error_response, own_page
from mibo.safety.cardwait import OTHERS, asking


def mount(app, workspace, body) -> None:
    @app.post("/api/confirm")
    async def confirm(request: Request):
        """From the app's own page on this computer alone, never from the service. {"id", "text"}: what they typed
        in the chat box, with the stretches they "pasted" of it (crossing.PASTED); or {"id", "choice": "yes" | "no"}: a card's button; {"id", "choice": "always" | "once"}: the other
        reply of a question that offers it (cardwait.OTHERS). -> {"ok", "yes", "seq"}: their message joins the chat as number
        `seq`. A message not read as a yes (safety/answered.py) is a no for that step, and the page then sends it on with
        `answering` = seq, to be answered as the ordinary message it is (workspace.chat)."""
        if not own_page(request):
            return error_response("local_only", 403)
        payload = await body(request)
        ident, text, choice = payload.get("id"), payload.get("text"), payload.get("choice")
        if not isinstance(ident, str) or (choice not in ("yes", "no", *OTHERS) if "choice" in payload
                                          else not isinstance(text, str)):
            return JSONResponse({"error": "generic"}, status_code=400)
        # Held to the length of any message, as a no is then sent on to the model (workspace.chat).
        if isinstance(text, str) and len(text) > 8000:
            return JSONResponse({"error": "invalid_message"}, status_code=400)
        return await asking(workspace).answer(ident, text if choice is None else None, choice,
                                               payload.get("pasted"))
