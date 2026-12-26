"""Whom the page's server answers, past the floors on its routes (tests/floors/boundary/test_local_routes.py): a request
is judged by its own path and whole Host header, and no other site takes a file of the page or holds its window."""
from __future__ import annotations

import socket
import types

import pytest


def ask(app, line: str, host: str) -> bytes:
    """One request as another program on this computer may write it, its Host header as given; the status line."""
    port = int(app.url.rpartition(":")[2])
    with socket.create_connection(("127.0.0.1", port), timeout=30) as sent:
        sent.sendall(f"{line} HTTP/1.1\r\nHost: {host.format(port=port)}\r\nConnection: close\r\n\r\n".encode())
        return sent.makefile("rb").readline()


@pytest.mark.parametrize("host", ["localhost/?", "localhost/x?", "127.0.0.1:{port}/#", "127.0.0.1?", "me@localhost",
                                  "localhost:x", ""])
def test_a_host_header_that_holds_more_than_a_name_is_refused_on_every_path(app, host):
    # Read into request.url, a "?" or "#" in it hides the path from what looks there for "/api/" (CVE-2026-48710).
    for line in ("GET /api/state", "POST /api/config", "GET /health"):
        assert b" 403 " in ask(app, line, host), line


def test_the_page_is_reached_by_each_name_of_this_computer(app):
    for host in ("127.0.0.1:{port}", "localhost:{port}", "LOCALHOST", "[::1]:{port}"):
        assert b" 200 " in ask(app, "GET /health", host), host


def test_no_other_site_takes_a_file_of_the_page_or_holds_its_window(client):
    for path in ("/", "/locale.js", "/assets/app.js", "/api/state"):
        answer = client.get(path)
        assert answer.headers["cross-origin-resource-policy"] == "same-origin", path
        assert answer.headers["cross-origin-opener-policy"] == "same-origin", path


def test_in_the_apps_own_window_the_page_keeps_the_way_to_it_and_no_other_site_holds_it(client):
    # WebView2 gives a page under an opener policy no chrome.webview, which pywebview's bridge posts to.
    client.app.state.window = types.SimpleNamespace()
    for path in ("/", "/pet", "/compact", "/pill"):
        for site, held in (("none", False), ("same-origin", False), ("cross-site", True), ("same-site", True)):
            answer = client.get(path, headers={"Sec-Fetch-Site": site})
            assert ("cross-origin-opener-policy" in answer.headers) is held, (path, site)
