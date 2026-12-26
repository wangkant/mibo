"""Pictures for someone's work (web/pictures.py) come with who made them and under which licence, from Openverse and, when
that has none or does not answer, from Wikimedia Commons; one that does not come or is no picture is left out, and an
address inside this computer or its network is never fetched. The services are stand-ins."""
from __future__ import annotations

import asyncio
import io

import httpx
import pytest
from PIL import Image

from mibo.web import pictures


def _png(size=(3000, 200)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, "#C0392B").save(out, "PNG")
    return out.getvalue()


OPEN = {"title": "Night train", "url": "https://live.example/one.png", "foreign_landing_url": "https://site.example/1", "creator": "Ada",
        "license": "by-sa", "license_version": "4.0", "license_url": "https://creativecommons.org/licenses/by-sa/4.0/"}
COMMONS = {"query": {"pages": [{"index": 1, "title": "File:Station.jpg", "imageinfo": [{
    "url": "https://upload.example/s.jpg", "descriptionurl": "https://commons.example/Station", "extmetadata": {
        "LicenseShortName": {"value": "CC BY 2.0"}, "Artist": {"value": '<a href="#">Bo &amp; Co</a>'}}}]}]}}


@pytest.fixture
def web(monkeypatch):
    """The web as `answers`: (host, how) -> response; and the addresses asked for."""
    asked, answers = [], {}

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        return answers[request.url.host](request)
    real = httpx.AsyncClient
    monkeypatch.setattr(pictures.httpx, "AsyncClient", lambda **more: real(**more, transport=httpx.MockTransport(handler)))
    return asked, answers


def test_each_comes_with_its_author_and_licence_and_no_larger_than_a_slide_needs(web):
    asked, answers = web
    answers["api.openverse.org"] = lambda request: httpx.Response(200, json={"results": [OPEN, {**OPEN, "url": "https://live.example/gone.png"},
                                                                                        {**OPEN, "url": "https://127.0.0.1/inside.png"}]})
    answers["live.example"] = lambda request: httpx.Response(200, content=_png()) if request.url.path == "/one.png" else httpx.Response(200, content=b"<html>")
    found = asyncio.run(pictures.found("night train", 3))
    assert [(one["title"], one["by"], one["licence"], one["page"], one["ending"]) for one in found] == [
        ("Night train", "Ada", "CC BY-SA 4.0", "https://site.example/1", ".jpg")]
    assert found[0]["size"][0] == pictures.SIDE and not any("127.0.0.1" in one for one in asked)
    assert "license_type=commercial%2Cmodification" in asked[0]


def test_commons_answers_when_openverse_does_not(web):
    _, answers = web
    answers["api.openverse.org"] = lambda request: httpx.Response(429)
    answers["commons.wikimedia.org"] = lambda request: httpx.Response(200, json=COMMONS)
    answers["upload.example"] = lambda request: httpx.Response(200, content=_png((40, 30)))
    found = asyncio.run(pictures.found("station", 2))
    assert [(one["title"], one["by"], one["licence"]) for one in found] == [("Station.jpg", "Bo & Co", "CC BY 2.0")]
    answers["commons.wikimedia.org"] = lambda request: httpx.Response(503)
    with pytest.raises(ConnectionError):
        asyncio.run(pictures.found("station", 2))
