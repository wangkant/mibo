"""Signing in to a remote MCP server (MCP 2026-07-28 client registration): an authorization server that says
client_id_metadata_document_supported gets the address of Mibo's Client ID Metadata Document as the client_id and no
registration; one that does not still gets a dynamic registration. PKCE, the resource and the issuer are the SDK's
either way. The authorization server is the in-repo stand-in (tools/fixtures/mcp_oauth_server.py, the SDK's own) in this
process; where it takes the documents, it reads Mibo's from packaging/oauth/ in place of fetching its address (no
network in tests) and matches a loopback callback on any port (RFC 8252 7.3)."""
from __future__ import annotations

import json
import socket
import threading
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import mcp_oauth_server
import pytest
import uvicorn
from mcp.server.auth import routes
from mcp.shared.auth import AuthorizationCodeResult, OAuthClientInformationFull

from mibo.connectors.mcp_client import CLIENT_METADATA_URL, Connection, KeptTokens, oauth_client

DOCUMENT = json.loads((Path(__file__).resolve().parents[3] / "packaging" / "oauth" / "mibo-client.json")
                      .read_text(encoding="utf-8"))
# RFC 8252 7.3 and 8.3: the loopback IP literals, and the name localhost.
LOOPBACK = ("127.0.0.1", "::1", "localhost")


class _Fetched(OAuthClientInformationFull):
    """The document as an authorization server holds it once fetched: a loopback redirect URI matches with any
    port (OAuth 2.1 draft 13, 2.3.1 and 4.1.1; RFC 8252 7.3), the rest exactly."""

    def validate_redirect_uri(self, redirect_uri):
        if redirect_uri is not None:
            asked = urlsplit(str(redirect_uri))
            for kept in map(urlsplit, map(str, self.redirect_uris or ())):
                if kept.hostname in LOOPBACK and (asked.scheme, asked.hostname, asked.path, asked.query) == \
                        (kept.scheme, kept.hostname, kept.path, kept.query):
                    return redirect_uri
        return super().validate_redirect_uri(redirect_uri)


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(params=[True, False], ids=["documents", "registration"])
def authorization_server(request, monkeypatch) -> Iterator[tuple[str, bool]]:
    """The stand-in on a free port: (its address, whether it takes Client ID Metadata Documents)."""
    documents = request.param
    if documents:
        build = routes.build_metadata

        def advertised(*args, **named):
            metadata = build(*args, **named)
            metadata.client_id_metadata_document_supported = True
            return metadata
        monkeypatch.setattr(routes, "build_metadata", advertised)
        known = mcp_oauth_server.Provider.get_client

        async def get_client(self, client_id):
            if client_id == DOCUMENT["client_id"]:
                # The scope is what this server grants any client.
                return _Fetched.model_validate({**DOCUMENT, "scope": "tools"})
            return await known(self, client_id)
        monkeypatch.setattr(mcp_oauth_server.Provider, "get_client", get_client)
    port = _free_port()
    app = mcp_oauth_server.build(port, 600).streamable_http_app()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        assert thread.is_alive(), "the stand-in did not start"
        thread.join(0.02)
    try:
        yield f"http://127.0.0.1:{port}", documents
    finally:
        server.should_exit = True
        thread.join(30)


class _Consent:
    """The person's browser on the consent page: it follows the authorization address, presses Allow, and hands
    back what the callback would have received."""

    def __init__(self, base: str) -> None:
        self.base, self.opened, self.code = base, "", None

    async def open(self, url: str) -> None:
        self.opened = url
        async with httpx.AsyncClient(trust_env=False) as http:
            page = await http.get(url)
            assert page.status_code == 302, page.text
            ident = parse_qs(urlsplit(page.headers["location"]).query)["id"][0]
            back = await http.post(f"{self.base}/consent", data={"id": ident, "answer": "allow"})
        query = parse_qs(urlsplit(back.headers["location"]).query)
        self.code = AuthorizationCodeResult(code=query["code"][0], state=query["state"][0])

    async def returned(self) -> AuthorizationCodeResult:
        return self.code


async def test_the_client_id_is_the_document_where_the_server_takes_it(tmp_path: Path, authorization_server) -> None:
    base, documents = authorization_server
    registered, consented = mcp_oauth_server.STATS["registered"], mcp_oauth_server.STATS["consented"]
    callback = f"http://localhost:{_free_port()}/signin/mcp"
    store, consent = KeptTokens(tmp_path / "home", "cloud", callback), _Consent(base)
    conn = Connection({"url": f"{base}/mcp"}, folder=tmp_path / "cloud",
                      auth=oauth_client(f"{base}/mcp", store, consent.open, consent.returned))
    await conn.open(60)
    try:
        assert [t["name"] for t in await conn.list_tools(10, 50)] == ["whoami"]
        assert (await conn.call_tool("whoami", {}, 10)).text == "signed in to oauth-check"
    finally:
        await conn.close()
    asked = parse_qs(urlsplit(consent.opened).query)
    client = store.read()["client"]
    assert asked["client_id"] == [client["client_id"]] and asked["redirect_uri"] == [callback]
    assert asked["code_challenge_method"] == ["S256"] and asked["resource"] == [f"{base}/mcp"]
    if documents:
        assert client["client_id"] == CLIENT_METADATA_URL and "client_secret" not in client
        assert mcp_oauth_server.STATS["registered"] == registered
    else:
        assert client["client_id"] != CLIENT_METADATA_URL
        assert mcp_oauth_server.STATS["registered"] == registered + 1
    # A later start, with no sign-in under way, goes on with what was kept: its callback, client and tokens.
    assert client["redirect_uris"] == [callback]
    again = Connection({"url": f"{base}/mcp"}, folder=tmp_path / "cloud",
                       auth=oauth_client(f"{base}/mcp", KeptTokens(tmp_path / "home", "cloud")))
    await again.open(60)
    try:
        assert (await again.call_tool("whoami", {}, 10)).text == "signed in to oauth-check"
    finally:
        await again.close()
    assert mcp_oauth_server.STATS["consented"] == consented + 1
    assert mcp_oauth_server.STATS["registered"] == registered + (0 if documents else 1)


async def test_a_sign_in_app_the_person_registered_is_used_with_no_registration(tmp_path: Path, authorization_server,
                                                                                monkeypatch) -> None:
    # The service knows the app by the ID and secret it gave the person, and its fixed callback (Claude Code's
    # --client-id, --client-secret and --callback-port).
    base, _ = authorization_server
    callback = f"http://localhost:{_free_port()}/callback"
    app = OAuthClientInformationFull(client_id="my-app", client_secret="s3cret", redirect_uris=[callback],
                                     token_endpoint_auth_method="client_secret_basic", scope="tools",
                                     grant_types=["authorization_code", "refresh_token"], response_types=["code"])
    known = mcp_oauth_server.Provider.get_client

    async def get_client(self, client_id):
        return app if client_id == "my-app" else await known(self, client_id)
    monkeypatch.setattr(mcp_oauth_server.Provider, "get_client", get_client)
    registered, consented = mcp_oauth_server.STATS["registered"], mcp_oauth_server.STATS["consented"]
    mine = {"client_id": "my-app", "client_secret": "s3cret"}
    store, consent = KeptTokens(tmp_path / "home", "cloud", callback, mine), _Consent(base)
    conn = Connection({"url": f"{base}/mcp"}, folder=tmp_path / "cloud",
                      auth=oauth_client(f"{base}/mcp", store, consent.open, consent.returned))
    await conn.open(60)
    try:
        assert (await conn.call_tool("whoami", {}, 10)).text == "signed in to oauth-check"
    finally:
        await conn.close()
    asked = parse_qs(urlsplit(consent.opened).query)
    assert asked["client_id"] == ["my-app"] and asked["redirect_uri"] == [callback]
    assert mcp_oauth_server.STATS["registered"] == registered
    assert mcp_oauth_server.STATS["consented"] == consented + 1
    # Nothing of the app is copied into the sign-in's record; a later start goes on with its tokens and callback.
    assert "client" not in store.read() and store.read()["redirect"] == callback
    again = Connection({"url": f"{base}/mcp"}, folder=tmp_path / "cloud",
                       auth=oauth_client(f"{base}/mcp", KeptTokens(tmp_path / "home", "cloud", client=mine)))
    await again.open(60)
    try:
        assert (await again.call_tool("whoami", {}, 10)).text == "signed in to oauth-check"
    finally:
        await again.close()
    assert mcp_oauth_server.STATS["consented"] == consented + 1
