"""Why a local server stopped is read from the end of its stderr log, never the whole of it: the program writes that
log for as long as it runs, and the reading is done on the event loop. What is said is what reading it whole said."""
from __future__ import annotations

from pathlib import Path

from mibo.connectors import mcp_client
from mibo.connectors.mcp_client import Connection


def _whole(text: str) -> str:
    """The tail as it was taken from the whole log."""
    lines = [line.rstrip() for line in text.splitlines() if line.strip()]
    return "\n".join(lines)[-mcp_client.STDERR_TAIL:]


def test_a_log_of_megabytes_gives_the_same_last_lines_without_being_read_whole(tmp_path, monkeypatch):
    lines = [f"request {i} handled  \r\n" if i % 7 else "\r\n" for i in range(200_000)]
    text = "".join(lines) + "Traceback (most recent call last):\n  cannot open the database (accès refusé)\n\n"
    data = text.encode("utf-8")
    assert len(data) > 4_000_000
    (tmp_path / "stderr.log").write_bytes(data)
    conn = Connection({"command": "stand"}, folder=tmp_path)

    def whole(*args, **kwargs):
        raise AssertionError("the whole log was read")
    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_text", whole)
        patch.setattr(Path, "read_bytes", whole)
        tail = conn.stderr_tail()
    assert tail == _whole(text) and tail.endswith("cannot open the database (accès refusé)")
    assert len(tail) == mcp_client.STDERR_TAIL


def test_a_short_log_and_no_log_read_as_before(tmp_path):
    conn = Connection({"command": "stand"}, folder=tmp_path)
    assert conn.stderr_tail() == ""
    text = "\n  starting  \n\ncannot open the database\n"
    conn.stderr_path.write_text(text, encoding="utf-8")
    assert conn.stderr_tail() == _whole(text) == "  starting\ncannot open the database"
