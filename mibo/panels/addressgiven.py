"""Whether an address the character wrote is given (safety/given.py), asked from its turn through the page's process."""
from __future__ import annotations

from fastapi import Request
from fastapi.responses import JSONResponse

from mibo.safety.given import chat_record, composed, form, given, kept, typed


def mount(app, workspace, body) -> None:
    @app.post("/api/address/given")
    async def address_given(request: Request):
        """{"given", "typed"} for an address the character wrote, against the chat's record and the scheduled run's
        request; with `review`, one not given is also read by the reviewer ({"passed"} or the "line" for the model).
        `followed`: the addresses of its site this turn opened already on its own pages' word alone, so that being listed
        there gives it no more."""
        payload = await body(request)
        url, conversation, run = payload.get("url"), payload.get("conversation"), payload.get("run")
        followed = payload.get("followed", [])
        if not (isinstance(url, str) and form(url) and isinstance(conversation, str)
                and (run is None or isinstance(run, str)) and isinstance(followed, list)):
            return JSONResponse({"error": "generic"}, status_code=400)
        cards, words = chat_record(workspace, conversation)
        words += [run] if run else []
        listed = set() if followed else kept(workspace.desktop).hashes(conversation)
        found = {"given": given(url, listed | cards, words),
                 "typed": typed(url, words)}
        if found["given"] or payload.get("review") is not True:
            return found
        return {**found, **await composed(workspace, url, bool(run), followed)}
