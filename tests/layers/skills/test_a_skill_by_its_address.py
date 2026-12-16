"""A skill added by its address (panels/skills.py, /api/skills/fetch): the host's archive comes through the guarded
fetch, and one larger than MAX_ARCHIVE is refused as an archive that could not be fetched."""
from __future__ import annotations

import httpx

from mibo.panels import skills as panel
from mibo.web import ingestion

CHUNK = 1024 * 1024


def test_an_archive_over_the_limit_is_refused(app, monkeypatch):
    asked = []

    async def body():
        # As a host streams it, with no length said first: a zip's first bytes, then past the limit.
        yield b"PK\x03\x04"
        for _ in range(panel.MAX_ARCHIVE // CHUNK + 1):
            yield bytes(CHUNK)

    def serve(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        return httpx.Response(200, content=body())

    async def public(url: str):
        return httpx.URL(url).host, "192.0.2.1", 443

    monkeypatch.setattr(ingestion, "_resolve_public_target", public)
    monkeypatch.setattr(ingestion, "_PinnedAsyncHTTPTransport", lambda hostname, pinned_ip: httpx.MockTransport(serve))
    answer = app.post("/api/skills/fetch", {"address": "https://github.com/someone/skills"})
    assert asked == ["https://codeload.github.com/someone/skills/zip/HEAD"]
    assert (answer.status_code, answer.json()) == (400, {"error": "skill_fetch_failed"})
