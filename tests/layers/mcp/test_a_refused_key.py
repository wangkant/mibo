"""A remote server that answers 401 (mcp_client.Connection.failure): with a key or a token of theirs in a header it is that
value it did not take, which no sign-in puts right; with none it wants a sign-in, over either transport."""
from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from mibo.connectors.mcp_client import Connection, McpError


@pytest.fixture
def refusing():
    """The address of a server on this computer that answers every request 401."""
    class Refuse(BaseHTTPRequestHandler):
        def _answer(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            self.send_response(401)
            self.send_header("Content-Length", "0")
            self.end_headers()
        do_GET = do_POST = do_DELETE = _answer

        def log_message(self, *args):
            pass
    server = ThreadingHTTPServer(("127.0.0.1", 0), Refuse)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}/mcp"
    server.shutdown()
    server.server_close()


@pytest.mark.parametrize("kind", ["http", "sse"])
@pytest.mark.parametrize(("headers", "code"), [({}, "oauth"), ({"X-Region": "eu"}, "oauth"), ({"X-API-Key": "wrong"}, "http"),
                                               ({"Authorization": "Bearer wrong"}, "http")])
async def test_a_401_is_a_refused_key_where_one_was_sent_and_a_sign_in_where_none_was(tmp_path, refusing, kind, headers,
                                                                                      code):
    conn = Connection({"url": refusing, "type": kind, "headers": headers}, folder=tmp_path)
    with pytest.raises(McpError) as failed:
        await conn.open(20)
    assert (failed.value.code, failed.value.detail) == (code, "401")
