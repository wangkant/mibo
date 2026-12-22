"""A connector's call that takes long: it has ten minutes from its start or its server's last progress notice, thirty
in all, or the `timeout` its entry in mcp.json gives; its HTTP connection waits as long; and the end of the person's
turn ends the wait. The clock is a stand-in: nothing here waits."""
from __future__ import annotations

import asyncio
import contextlib
import json
from types import SimpleNamespace

import httpx2
import mcp_types
import pytest

from mibo.connectors import mcp_client, mcp_hub, mcp_tools
from mibo.connectors.mcp_client import Connection, McpError, ToolResult


class Clock:
    """The client's clock and its waits: time goes to whichever comes first, a sleep of the server's or the end of a
    wait of the client's."""

    def __init__(self, monkeypatch) -> None:
        self.now, self.sleeping = 1000.0, []
        monkeypatch.setattr(mcp_client, "time", SimpleNamespace(monotonic=lambda: self.now))
        monkeypatch.setattr(mcp_client, "asyncio", SimpleNamespace(**{**vars(asyncio), "wait": self.wait}))

    async def sleep(self, seconds: float) -> None:
        up = asyncio.get_running_loop().create_future()
        self.sleeping.append((self.now + seconds, up))
        await up

    async def wait(self, tasks: set, timeout: float) -> tuple[set, set]:
        end = self.now + timeout
        while True:
            for _ in range(5):
                await asyncio.sleep(0)
            done = {task for task in tasks if task.done()}
            if done:
                return done, tasks - done
            at, up = min(self.sleeping, key=lambda one: one[0], default=(end + 1, None))
            if at > end:
                self.now = end
                return set(), tasks
            self.now = at
            self.sleeping.remove((at, up))
            up.set_result(None)


def connection(tmp_path, clock: Clock, steps: list[float], told: bool) -> Connection:
    """A connection to a server that works for each of `steps` seconds, telling its progress after each when `told`."""
    async def call_tool(name, arguments, progress_callback):
        for n, seconds in enumerate(steps):
            await clock.sleep(seconds)
            if told:
                await progress_callback(n + 1, len(steps), "drawing")
        return mcp_types.CallToolResult(content=[mcp_types.TextContent(type="text", text="drawn")])
    conn = Connection({"command": "x"}, folder=tmp_path)
    conn.client = SimpleNamespace(call_tool=call_tool)
    return conn


async def test_a_call_whose_server_tells_its_progress_goes_on_and_one_in_silence_ends(tmp_path, monkeypatch):
    clock = Clock(monkeypatch)
    within = mcp_hub.CALL_TIMEOUT_S
    done = await connection(tmp_path, clock, [within * 0.9] * 3, True).call_tool("draw", {}, within)
    assert done.text == "drawn" and clock.now == pytest.approx(1000 + within * 2.7)
    with pytest.raises(McpError) as caught:
        await connection(tmp_path, clock, [within * 0.9] * 3, False).call_tool("draw", {}, within)
    assert caught.value.code == "timeout"
    # Two minutes without a word are no reason to give up.
    assert (await connection(tmp_path, clock, [120], False).call_tool("draw", {}, within)).text == "drawn"


async def test_progress_does_not_carry_a_call_past_the_most_one_may_take(tmp_path, monkeypatch):
    clock = Clock(monkeypatch)
    with pytest.raises(McpError) as caught:
        await connection(tmp_path, clock, [60] * 1000, True).call_tool("draw", {}, mcp_hub.CALL_TIMEOUT_S)
    assert caught.value.code == "timeout" and clock.now == pytest.approx(1000 + mcp_client.CALL_MOST_S, abs=1)


async def test_an_http_connection_waits_for_a_silent_answer_as_long_as_a_call_may_take(tmp_path, monkeypatch):
    from mcp.client import streamable_http
    given = []
    monkeypatch.setattr(streamable_http, "streamable_http_client", lambda url, http_client: given.append(http_client))
    async with contextlib.AsyncExitStack() as stack:
        Connection({"url": "https://draw.example/mcp"}, folder=tmp_path)._transport(stack)
    (client,) = given
    assert isinstance(client, httpx2.AsyncClient)
    assert client.timeout.read >= mcp_client.CALL_MOST_S and client.timeout.connect == 30


def hub_with(tmp_path, spec: dict, call_tool) -> tuple:
    hub = mcp_hub.Hub(SimpleNamespace(home=tmp_path))
    runner = mcp_hub.Runner("draw", spec)
    runner.conn, runner.state = SimpleNamespace(call_tool=call_tool, closed=asyncio.Event()), "connected"
    runner.tools = mcp_tools.clean_tools([{"name": "draw", "description": "", "inputSchema": {
        "type": "object", "properties": {}}}])
    return hub, runner


async def test_a_servers_own_timeout_in_mcp_json_is_kept_and_is_the_whole_calls(tmp_path):
    seen = []

    async def call_tool(name, arguments, timeout, most):
        seen.append((timeout, most))
        return ToolResult("drawn")
    pasted = {"mcpServers": {"slow": {"command": "uvx", "args": ["draw"], "timeout": 1_200_000},
                             "far": {"url": "https://draw.example/mcp", "timeout": 5000},
                             "endless": {"command": "uvx", "args": ["draw"], "timeout": 86_400_000},
                             "plain": {"command": "uvx", "args": ["draw"]},
                             "seconds": {"command": "uvx", "args": ["draw"], "timeout": 60}}}
    mcp_tools.write_servers(tmp_path, mcp_tools.parse_snippet(json.dumps(pasted)), lambda values: None)
    for spec in mcp_tools.load_config(tmp_path)["mcpServers"].values():
        hub, runner = hub_with(tmp_path, spec, call_tool)
        assert (await hub._run(runner, runner.tools[0], {}, "review", "c1"))["status"] == "done"
    most, usual = mcp_client.CALL_MOST_S, (mcp_hub.CALL_TIMEOUT_S, mcp_client.CALL_MOST_S)
    # In milliseconds, as Claude Code reads it; one under a second is none.
    assert seen == [(1200, 1200), (5, 5), (most, most), usual, usual]


async def test_the_end_of_the_persons_turn_ends_the_wait_for_a_call(tmp_path, monkeypatch):
    monkeypatch.setattr(mcp_hub, "TICK_S", 0.01)
    ended = []

    async def call_tool(name, arguments, timeout, most):
        try:
            await asyncio.Event().wait()
        finally:
            ended.append(True)
    hub, runner = hub_with(tmp_path, {"command": "uvx"}, call_tool)
    looks = iter([True, True, False])
    monkeypatch.setattr(hub, "turn_on", lambda conversation: next(looks))
    done = await hub._run(runner, runner.tools[0], {}, "review", "c1")
    # Its outcome is not known: it was sent.
    assert done == {"status": "failed", "error": "closed"}
    await asyncio.sleep(0)
    assert ended == [True] and runner.calling is None
