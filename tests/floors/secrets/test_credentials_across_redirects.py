"""A credential goes only to the origin it was made for: on a redirect to another origin (another host, port or
scheme) the guarded fetch drops Authorization, Cookie and any key header, as httpx, requests and the Fetch standard
do, and a key probe never carries its Authorization to another site. The ModelScope sync, the one caller that sends a
token, ends without it reaching the other site."""
from __future__ import annotations

import asyncio
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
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


@pytest.mark.parametrize("code", [302, 307])
def test_a_key_probe_does_not_carry_its_key_to_another_site(code) -> None:
    """Whatever library the probe asks through: two servers, each an origin of its own by its port."""
    asked = []

    class Site(BaseHTTPRequestHandler):
        def log_message(self, *args) -> None:
            pass

        def do_POST(self) -> None:
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            asked.append((self.server.server_address[1], self.headers.get("Authorization")))
            self.send_response(code)
            self.send_header("Location", f"http://127.0.0.1:{elsewhere.server_address[1]}/v1/chat/completions")
            self.send_header("Content-Length", "0")
            self.end_headers()

        do_GET = do_POST

    service, elsewhere = (ThreadingHTTPServer(("127.0.0.1", 0), Site) for _ in range(2))
    try:
        for site in (service, elsewhere):
            threading.Thread(target=site.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        port = service.server_address[1]
        status, _ = setup_wizard._post(f"http://127.0.0.1:{port}/v1/chat/completions", "DUMMY", {}, 5)
    finally:
        for site in (service, elsewhere):
            site.shutdown()
            site.server_close()
    assert status == code and asked == [(port, "Bearer DUMMY")]
