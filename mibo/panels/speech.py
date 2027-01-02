"""The message box's microphone (voice.js): POST /api/speech takes a recording as its body and answers the words heard;
GET /api/speech (and GET /api/state, workspace.summary) says which recognizer it would go to and the local model's
preparation, which POST /api/speech/prepare starts. Nothing of a recording is kept and no message is sent: the words go
into the person's draft (dsh: recognition writes no session event). A page that gives up on its request (Esc, Cancel)
cancels the transcription, as dsh's transcribe() takes the client's AbortSignal."""
from __future__ import annotations

import asyncio
import logging

from fastapi import Request, Response

from mibo.model import speech
from mibo.panels.vrm import read_upload

ERRORS: frozenset[str] = frozenset({
    "speech_unavailable", "speech_unprepared", "speech_invalid", "speech_too_long", "speech_failed"})
logger = logging.getLogger("agent")


async def _gone(request: Request) -> None:
    """Returns once the page closed the request's connection; its body is read already."""
    while (await request.receive())["type"] != "http.disconnect":
        pass


def mount(app, workspace, body) -> None:
    heard = workspace.recognizer

    @app.get("/api/speech")
    def speech_state():
        return heard.state(workspace.config())

    @app.post("/api/speech/prepare")
    def speech_prepare():
        heard.prepare()
        return heard.state(workspace.config())

    @app.post("/api/speech")
    async def speech_transcribe(request: Request):
        audio = await read_upload(request, speech.MAX_BYTES, "speech_too_long")
        values = workspace.config()
        work = asyncio.ensure_future(heard.transcribe(values, audio))
        left = asyncio.ensure_future(_gone(request))
        await asyncio.wait((work, left), return_when=asyncio.FIRST_COMPLETED)
        left.cancel()
        if not work.done():
            work.cancel()
            return Response(status_code=204)
        try:
            return {"text": work.result()}
        except ValueError:
            raise
        except Exception:
            # A provider that refused or did not answer, or a local model that could not load: said as one failure.
            logger.exception("[Speech] %s could not transcribe", heard.which(values) or "no recognizer")
            raise ValueError("speech_failed") from None
