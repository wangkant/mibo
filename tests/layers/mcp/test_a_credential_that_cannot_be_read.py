"""A credential the store cannot give back costs one server its start, not its keeper: a read the store refuses
leaves that server failed and waiting for the person, whose Retry reaches it once the store answers again, while the
other servers connect; and a sign-in record cut short, as when the app closed between the parts of a write, reads as
signed out. (Before, the refusal ended the keeper's task: the server said "starting" until the app was started again,
each call to it waiting out the whole start time.)

Remote servers are tests/mcp_standin.py in this process; "cloud" wants `Bearer letmein`."""
from __future__ import annotations

import asyncio
import json
import time
from types import SimpleNamespace

import keyring
import mcp_standin
import pytest

from mibo.connectors import mcp_hub, mcp_tools
from mibo.connectors.mcp_client import KeptTokens
from mibo.store import secretstore

KEPT = "MIBO_MCP_CLOUD_H_AUTHORIZATION"


def _url(server) -> str:
    return f"http://127.0.0.1:{server.server_address[1]}/mcp"


@pytest.fixture
def stand_ins():
    servers = mcp_standin.serve(["--auth"]), mcp_standin.serve()
    yield servers
    for server in servers:
        server.shutdown()


async def _state(hub, name: str, *states: str, seconds: float = 30) -> mcp_hub.Runner:
    deadline = time.monotonic() + seconds
    while hub.runners[name].state not in states:
        assert time.monotonic() < deadline, (hub.runners[name].state, hub.runners[name].error)
        await asyncio.sleep(0.05)
    return hub.runners[name]


async def test_a_value_the_store_refuses_to_read_fails_its_server_alone_until_a_retry_reads_it(tmp_path, monkeypatch,
                                                                                               stand_ins):
    cloud, notes = stand_ins
    home = tmp_path / "home"
    # A home from before binding: its kept value is its server's.
    path = mcp_tools.config_path(home)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"mcpServers": {
        "cloud": {"url": _url(cloud), "headers": {"Authorization": "${" + KEPT + "}"}},
        "notes": {"url": _url(notes)}}}), encoding="utf-8")
    secretstore.put(home, KEPT, "Bearer letmein")
    hub = mcp_hub.Hub(SimpleNamespace(home=home))
    read, refused = secretstore.get, []

    def locked(home, name: str) -> str:
        if name == KEPT and not refused:
            raise OSError("the credential store is locked")
        return read(home, name)
    monkeypatch.setattr(secretstore, "get", locked)
    hub.reconcile()
    try:
        failed = await _state(hub, "cloud", "failed")
        assert (failed.error, failed.detail) == ("protocol", "OSError") and not cloud.seen
        await _state(hub, "notes", "connected")
        # Its keeper still waits for the person: nothing is tried meanwhile, and their Retry starts it.
        await asyncio.sleep(0.2)
        assert not failed.task.done() and failed.state == "failed" and not failed.retry_at
        refused.append("no more")
        hub.poke("cloud")
        await _state(hub, "cloud", "connected")
        assert "Bearer letmein" in cloud.seen
    finally:
        await asyncio.gather(*(hub._stop(r) for r in hub.runners.values()))


async def test_a_sign_in_under_way_when_the_store_refuses_a_read_is_ended_with_the_start(tmp_path, monkeypatch):
    hub = mcp_hub.Hub(SimpleNamespace(home=tmp_path / "home"))
    runner = hub.runners["cloud"] = mcp_hub.Runner("cloud", {"url": "http://127.0.0.1:9/mcp"})
    attempt = runner.attempt = mcp_hub.Attempt("http://127.0.0.1:9/signin/mcp", "en")

    async def refused(runner):
        raise OSError("the credential store is locked")
    monkeypatch.setattr(hub, "_startable", refused)
    runner.task = asyncio.ensure_future(hub._keep(runner))
    try:
        await asyncio.wait_for(attempt.done.wait(), 5)
        assert runner.attempt is None and attempt.error == "protocol"
        assert (runner.state, runner.error) == ("failed", "protocol") and not runner.task.done()
    finally:
        await hub._stop(runner)


def test_a_sign_in_record_cut_short_reads_as_signed_out(tmp_path):
    record = json.dumps({"tokens": {"access_token": "a" * (3 * secretstore.PART), "token_type": "Bearer"}})
    secretstore.put(tmp_path, "MIBO_OAUTH_notes", record)
    store = KeptTokens(tmp_path, "notes")
    assert store.signed_in()
    # The app closed after the first part of a later write: the parts after it are not there.
    where = secretstore.service(tmp_path)
    parts = len(record) // secretstore.PART + 1
    for i in range(1, parts):
        keyring.delete_password(where, f"MIBO_OAUTH_notes#{i}")
    assert secretstore.get(tmp_path, "MIBO_OAUTH_notes") == record[:secretstore.PART]
    assert store.read() == {} and not store.signed_in()
    # Neither does a record that is no object.
    secretstore.put(tmp_path, "MIBO_OAUTH_other", "[1]")
    other = KeptTokens(tmp_path, "other")
    assert other.read() == {} and not other.signed_in()
