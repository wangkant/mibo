"""A credential goes only to the origin it was made for: on a redirect to another origin (another host, port or
scheme) the guarded fetch drops Authorization, Cookie and any key header, as httpx, requests and the Fetch standard
do, and a key probe never lets urllib carry its Authorization to another site. The ModelScope sync, the one caller
that sends a token, ends without it reaching the other site."""
from __future__ import annotations

import asyncio
import io
import urllib.error
import urllib.request
from email.message import Message
from unittest.mock import patch

import httpx
import pytest

from mibo import ingestion, mcp_market, mcp_tools, setup_wizard

CREDENTIALS = {"Authorization": "Bearer DUMMY", "Cookie": "sid=DUMMY", "X-Api-Key": "DUMMY",
               "User-Agent": "Mibo"}


def fetch_with(first: str, then: str, headers: dict, call):
    seen = []

    def site(request):
        seen.append((str(request.url), dict(request.headers)))
        if len(seen) == 1:
            return httpx.Response(302, headers={"location": then})
        return httpx.Response(401)

    real = httpx.AsyncClient

    async def resolve(url):
        return httpx.URL(url).host, "192.0.2.1", 443

    def build(**kwargs):
        return real(transport=httpx.MockTransport(site), trust_env=False)

    with patch.object(ingestion, "_resolve_public_target", resolve), patch.object(ingestion.httpx, "AsyncClient", build):
        asyncio.run(call(first, headers))
    return seen


def guarded(url, headers):
    return ingestion.safe_fetch_url(url, timeout=5, max_wire_bytes=1000, max_decoded_bytes=1000, headers=headers)


@pytest.mark.parametrize("then", ["https://other.example.test/", "https://api.example.test:8443/",
                                  "http://api.example.test/"])
def test_a_redirect_to_another_origin_leaves_every_credential_behind(then) -> None:
    seen = fetch_with("https://api.example.test/", then, CREDENTIALS, guarded)
    assert len(seen) == 2
    assert seen[0][1]["authorization"] == "Bearer DUMMY" and seen[0][1]["cookie"] == "sid=DUMMY"
    second = {name.lower() for name in seen[1][1]}
    assert not second & {"authorization", "cookie", "x-api-key"}
    assert seen[1][1]["user-agent"] == "Mibo"


def test_a_redirect_within_the_origin_keeps_the_credentials() -> None:
    seen = fetch_with("https://api.example.test/a", "/b", CREDENTIALS, guarded)
    assert seen[1][1]["authorization"] == "Bearer DUMMY"


def test_the_modelscope_sync_never_sends_its_token_to_another_site(tmp_path) -> None:
    seen = []

    def site(request):
        seen.append((request.url.host, request.headers.get("Authorization")))
        if len(seen) == 1:
            return httpx.Response(302, headers={"location": "https://other.example.test/"})
        return httpx.Response(401)

    real = httpx.AsyncClient

    async def resolve(url):
        return httpx.URL(url).host, "192.0.2.1", 443

    def build(**kwargs):
        return real(transport=httpx.MockTransport(site), trust_env=False)

    with patch.object(ingestion, "_resolve_public_target", resolve),             patch.object(ingestion.httpx, "AsyncClient", build), pytest.raises(mcp_tools.ToolsError):
        asyncio.run(mcp_market.sync_modelscope(tmp_path, "DUMMY", lambda *_: None))
    assert seen[0][1] == "Bearer DUMMY"
    assert [token for host, token in seen if host == "other.example.test"] == [None]


def test_a_key_probe_does_not_carry_its_key_to_another_site(monkeypatch) -> None:
    asked = []

    class Hop(urllib.request.BaseHandler):
        handler_order = 100

        def http_open(self, request):
            asked.append((request.full_url, request.get_header("Authorization")))
            if len(asked) == 1:
                moved = Message()
                moved["Location"] = "http://elsewhere.example.test/v1"
                return self.parent.error("http", request, io.BytesIO(b""), 302, "Found", moved)
            raise urllib.error.URLError("elsewhere is not reached")

    real = urllib.request.build_opener
    monkeypatch.setattr(setup_wizard.urllib.request, "build_opener",
                        lambda *handlers: real(*handlers, Hop()))
    status, _ = setup_wizard._post("http://api.example.test/v1/chat/completions", "DUMMY", {}, 5)
    assert status == 302 and [url for url, _ in asked] == ["http://api.example.test/v1/chat/completions"]
