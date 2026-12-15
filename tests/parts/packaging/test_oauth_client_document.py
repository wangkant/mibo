"""Mibo's OAuth Client ID Metadata Document (packaging/oauth/mibo-client.json), published at CLIENT_METADATA_URL for
authorization servers to fetch (MCP 2026-07-28 client registration): it names itself by that address, holds no
secret, says what dynamic registration says, and its redirect URI is the callback Settings builds for a sign-in, on
whatever port the page has (RFC 8252 7.3)."""
from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import urlsplit

from mcp.client.auth.utils import is_valid_client_metadata_url

from mibo.connectors import mcp_hub
from mibo.connectors.mcp_client import CLIENT_METADATA_URL, KeptTokens, oauth_client

DOCUMENT = Path(__file__).resolve().parents[3] / "packaging" / "oauth" / "mibo-client.json"


def _document() -> dict:
    return json.loads(DOCUMENT.read_text(encoding="utf-8"))


def test_the_document_names_itself_and_holds_no_secret() -> None:
    document = _document()
    assert document["client_id"] == CLIENT_METADATA_URL and is_valid_client_metadata_url(CLIENT_METADATA_URL)
    # MCP 2026-07-28: at least these three; draft-ietf-oauth-client-id-metadata-document 4.1: no shared secret.
    assert {"client_id", "client_name", "redirect_uris"} <= set(document)
    assert not {"client_secret", "client_secret_expires_at"} & set(document)
    assert document["token_endpoint_auth_method"] == "none"
    # Same draft, 6.6: a server may refuse a document over 5 kilobytes.
    assert DOCUMENT.stat().st_size <= 5000


def test_the_document_says_what_registration_says_and_holds_the_callback(app, monkeypatch) -> None:
    pressed = {}
    monkeypatch.setattr(mcp_hub.Hub, "sign_in", lambda self, name, callback, lang: pressed.update(callback=callback))
    assert app.post("/api/mcp", {"signin": "cloud", "lang": "en"}, own_page=True).status_code == 200
    callback = pressed["callback"]
    provider = oauth_client("https://mcp.example/mcp", KeptTokens(app.home, "cloud", callback))
    assert provider.context.client_metadata_url == CLIENT_METADATA_URL
    registered, document = provider.context.client_metadata.model_dump(mode="json"), _document()
    assert registered["redirect_uris"] == [callback]
    for name in ("client_name", "grant_types", "response_types", "application_type"):
        assert document[name] == registered[name], name
    # A loopback redirect URI with no port, the same as the callback in all else.
    built = urlsplit(callback)
    assert [(u.scheme, u.hostname, u.port, u.path, u.query) for u in map(urlsplit, document["redirect_uris"])] == \
        [(built.scheme, built.hostname, None, built.path, built.query)]
    assert built.hostname in ("localhost", "127.0.0.1", "::1") and built.port
