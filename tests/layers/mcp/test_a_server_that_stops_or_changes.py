"""How the hub keeps a server, after Claude Code's MCP client: a remote server that drops is reached again up to five
times, one second apart and doubling, then waits as failed; a first connection is tried again up to three times, only
after a refused connection, a timeout or a 5xx answer; a failure that needs the person waits at once; and a tool list
said to have changed that cannot be read keeps the tools read before until the next change reads."""
from __future__ import annotations

import asyncio
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from harness.wait import until_async

from mibo.connectors import mcp_hub, mcp_tools
from mibo.connectors.mcp_client import McpError

REMOTE = {"url": "https://notes.example/mcp"}


async def _kept(tmp_path: Path, monkeypatch, ends: list) -> tuple:
    """The hub keeping one remote server whose sessions end as `ends` says, (code, detail, seconds connected or None)
    each, the last again after them; (the hub, the sessions run, the pauses before each try again) once the server waits
    for the person."""
    mcp_tools.write_servers(tmp_path, {"notes": REMOTE}, lambda values: None)
    hub = mcp_hub.Hub(SimpleNamespace(home=tmp_path))
    sessions, pauses = [], []

    async def session(runner, spec):
        sessions.append(spec["url"])
        return ends[min(len(sessions), len(ends)) - 1]

    def warning(message, *args):
        if "trying again" in message:
            pauses.append(args[-1])
    monkeypatch.setattr(hub, "_session", session)
    monkeypatch.setattr(mcp_hub, "BACKOFF_S", 0.001)
    monkeypatch.setattr(mcp_hub.logger, "warning", warning)
    hub.reconcile()
    runner = hub.runners["notes"]
    await until_async(lambda: len(sessions) == len(ends) and runner.state in ("failed", "signin") and not runner.retry_at,
                      step=0.01)
    return hub, sessions, pauses


async def _stop(hub) -> None:
    await asyncio.gather(*(hub._stop(r) for r in hub.runners.values()))


async def test_a_remote_server_that_drops_is_reached_again_five_times_doubling_then_waits(tmp_path, monkeypatch):
    ends = [("exited", "", mcp_hub.HEALTHY_S)] + [("refused", "", None)] * 5
    hub, sessions, pauses = await _kept(tmp_path, monkeypatch, ends)
    try:
        assert len(sessions) == 6 and pauses == [0.001, 0.002, 0.004, 0.008, 0.016]
        await asyncio.sleep(0.1)
        assert len(sessions) == 6 and hub.runners["notes"].error == "refused"
    finally:
        await _stop(hub)


@pytest.mark.parametrize(("end", "tries"), [(("refused", "", None), 4), (("timeout", "", None), 4),
                                            (("http", "503", None), 4), (("http", "404", None), 1),
                                            (("protocol", "", None), 1), (("oauth", "", None), 1)])
async def test_a_first_connection_is_tried_again_three_times_only_after_a_transient_failure(tmp_path, monkeypatch, end,
                                                                                            tries):
    hub, sessions, _ = await _kept(tmp_path, monkeypatch, [end] * tries)
    try:
        await asyncio.sleep(0.1)
        runner = hub.runners["notes"]
        assert len(sessions) == tries and runner.state == ("signin" if end[0] == "oauth" else "failed")
        # The person's Retry starts it over, its tries again; a count between could pass unseen on a fine clock.
        hub.poke("notes")
        await until_async(lambda: len(sessions) == 2 * tries and runner.state in ("failed", "signin")
                          and not runner.retry_at, step=0.01)
    finally:
        await _stop(hub)


class _Listing:
    """A connection whose second listing fails, as a server's may after it says its tools changed."""

    def __init__(self) -> None:
        self.closed, self.changed = asyncio.Event(), asyncio.Event()
        self.lists = 0

    async def list_resources(self, timeout: float, limit: int) -> tuple:
        return [], []

    async def list_prompts(self, timeout: float, limit: int) -> list:
        return []

    async def list_tools(self, timeout: float, limit: int) -> list:
        self.lists += 1
        if self.lists == 1:
            raise McpError("timeout", "30 s")
        self.changed.clear()
        return [{"name": "add_note", "inputSchema": {"type": "object"}}]


async def test_a_tool_list_that_cannot_be_read_again_keeps_the_tools_read_before(tmp_path, monkeypatch):
    monkeypatch.setattr(mcp_hub, "RELIST_S", 0)
    hub = mcp_hub.Hub(SimpleNamespace(home=tmp_path))
    runner = mcp_hub.Runner("notes", REMOTE)
    runner.conn, runner.tools = _Listing(), mcp_tools.clean_tools([{"name": "list_notes"}])
    following = asyncio.ensure_future(hub._follow(runner))
    try:
        runner.conn.changed.set()
        await until_async(lambda: runner.conn.lists == 1, step=0.01)
        await asyncio.sleep(0.05)
        assert [t["name"] for t in runner.tools] == ["list_notes"] and not following.done()
        # The next change reads again.
        runner.conn.changed.set()
        await until_async(lambda: [t["name"] for t in runner.tools] == ["add_note"], step=0.01)
    finally:
        runner.conn.closed.set()
        await asyncio.wait_for(following, 5)


async def test_a_remote_server_that_drops_within_one_tick_of_the_clock_is_reached_again(tmp_path, monkeypatch):
    opened: list = []

    class Brief:
        """A connection that lists one tool and drops at once."""

        def __init__(self, spec, **kwargs) -> None:
            opened.append(spec["url"])
            self.closed, self.changed, self.instructions = asyncio.Event(), asyncio.Event(), ""

        async def open(self, timeout: float) -> None:
            pass

        async def list_resources(self, timeout: float, limit: int) -> tuple:
            return [], []

        async def list_prompts(self, timeout: float, limit: int) -> list:
            return []

        async def list_tools(self, timeout: float, limit: int) -> list:
            self.closed.set()
            return [{"name": "list_notes", "inputSchema": {"type": "object"}}]

        async def close(self) -> None:
            pass
    monkeypatch.setattr(mcp_hub, "Connection", Brief)
    # A coarse clock (Windows' monotonic one moves in 15.6 ms steps) reads such a session as 0 s connected.
    monkeypatch.setattr(mcp_hub, "time", SimpleNamespace(monotonic=lambda: 100.0, time=time.time))
    monkeypatch.setattr(mcp_hub, "BACKOFF_S", 0.001)
    mcp_tools.write_servers(tmp_path, {"notes": REMOTE}, lambda values: None)
    hub = mcp_hub.Hub(SimpleNamespace(home=tmp_path))
    hub.reconcile()
    runner = hub.runners["notes"]
    try:
        await until_async(lambda: len(opened) == 1 + mcp_hub.RECONNECTS and runner.state == "failed"
                          and not runner.retry_at, step=0.01)
        await asyncio.sleep(0.1)
        assert len(opened) == 1 + mcp_hub.RECONNECTS
    finally:
        await _stop(hub)
