"""How the page's server speaks to a page (app/welcome.py)."""
from __future__ import annotations

import socket


def test_an_answer_leaves_at_once_and_not_when_its_first_part_is_received(app) -> None:
    """On Linux each kept connection held an answer's body back 40 ms, and a page asks for a hundred files."""
    assert app.get("/health").status_code == 200
    (connection,) = app.server.server_state.connections
    kept = connection.transport.get_extra_info("socket")
    assert kept.getsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY) != 0
