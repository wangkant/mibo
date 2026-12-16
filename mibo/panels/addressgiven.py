"""Whether an address the character wrote is given (safety/given.py), asked from its turn through the page's process."""
from __future__ import annotations

from fastapi import Request
from fastapi.responses import JSONResponse

from mibo.safety.given import chat_record, composed, form, given, kept, typed


def mount(app, workspace, body) -> None:
    @app.post("/api/address/given")
    async def address_given(request: Request):
        """From the character's turn, for an address it wrote after the conversation read outside material:
        {"given": true} when it is given by the chat's record, what the conversation was handed, or the stored request
        of the scheduled task being run (`run`); and for an address that carries a credential, {"typed": true} when
        the person's own messages there, or that stored request, hold it (`typed`). With `review`, an address that is
        not given is read by the reviewer in the lean set (`composed`): {"passed": true} on its pass, else the
        "line" the model is told."""
        payload = await body(request)
        url, conversation, run = payload.get("url"), payload.get("conversation"), payload.get("run")
        if not (isinstance(url, str) and form(url) and isinstance(conversation, str)
                and (run is None or isinstance(run, str))):
            return JSONResponse({"error": "generic"}, status_code=400)
        cards, words = chat_record(workspace, conversation)
        words += [run] if run else []
        found = {"given": given(url, kept(workspace.desktop).hashes(conversation) | cards, words),
                 "typed": typed(url, words)}
        if found["given"] or payload.get("review") is not True:
            return found
        return {**found, **await composed(workspace, url, bool(run))}
