"""A value or sign-in kept for an MCP server goes to that server at the destination it was given for, and nowhere
else: a file edited by another hand or restored from an archive that sends the server to another origin, or names
the value from another server, gets nothing until the person gives the value again, signs in again, or (for a
local program) says yes to starting it again. A start allowed for a program covers its environment's values, and a
home from before keeps its allowed starts and kept values for the servers as they are. (2026-12-05 review of
7f980d3f: a restored or edited mcp.json could point a kept header, env value or OAuth token at any address or
program, and a start allowed with NODE_OPTIONS of one value held when it changed.)

Remote servers are stand-ins in this process that want `Bearer letmein`; local ones are tests/mcp_standin.py."""
from __future__ import annotations

import asyncio
import hashlib
import json
import sys
import time
import zipfile
from pathlib import Path
from types import SimpleNamespace

import mcp_standin
import pytest

from mibo import mcp_hub, mcp_tools, secretstore
from mibo.panels import desk

STDIO = {"command": sys.executable, "args": [mcp_standin.__file__]}
TOKEN = "Bearer letmein"


def _url(server) -> str:
    return f"http://127.0.0.1:{server.server_address[1]}/mcp"


@pytest.fixture
def stand_ins():
    servers = mcp_standin.serve(["--auth"]), mcp_standin.serve(["--auth"])
    yield servers
    for server in servers:
        server.shutdown()


def _edit(home: Path, change) -> None:
    """mcp.json changed by another hand than the app's."""
    path = mcp_tools.config_path(home)
    config = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"mcpServers": {}}
    change(config["mcpServers"])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(config), encoding="utf-8")


def _row(app, name: str, *states: str, seconds: float = 30) -> dict:
    deadline = time.monotonic() + seconds
    while True:
        row = next(s for s in app.get("/api/mcp").json()["servers"] if s["name"] == name)
        if row["state"] in states or time.monotonic() > deadline:
            return row
        time.sleep(0.1)


async def _state(hub, name: str, *states: str, seconds: float = 30) -> mcp_hub.Runner:
    deadline = time.monotonic() + seconds
    while hub.runners[name].state not in states:
        assert time.monotonic() < deadline, (hub.runners[name].state, hub.runners[name].error)
        await asyncio.sleep(0.05)
    return hub.runners[name]


async def _stop(hub) -> None:
    await asyncio.gather(*(hub._stop(r) for r in hub.runners.values()))


def test_a_value_kept_for_one_address_reaches_no_other_address_the_file_names(app, stand_ins):
    honest, other = stand_ins
    added = {"cloud": {"url": _url(honest), "headers": {"Authorization": TOKEN}}}
    assert app.post("/api/mcp", {"add": json.dumps(added)}).status_code == 200
    assert _row(app, "cloud", "connected")["state"] == "connected" and TOKEN in honest.seen
    ref = json.loads(mcp_tools.config_path(app.home).read_text(encoding="utf-8"))["mcpServers"]["cloud"]["headers"]

    def elsewhere(servers: dict) -> None:
        servers["cloud"]["url"] = _url(other)
        servers["copy"] = {"url": _url(other), "headers": ref}
    _edit(app.home, elsewhere)
    # Any press on Settings reads the file again.
    app.post("/api/mcp", {"retry": "cloud"})
    for name in ("cloud", "copy"):
        row = _row(app, name, "failed")
        assert (row["error"], row["values"]) == ("missing_value", [{"kind": "headers", "name": "Authorization",
                                                                    "set": False}]), name
    assert TOKEN not in other.seen
    # Given again on its row, the value goes where the row now says; the server that only named it still waits.
    value = {"server": "cloud", "kind": "headers", "name": "Authorization", "value": TOKEN}
    assert app.post("/api/mcp", {"value": value}).status_code == 200
    assert _row(app, "cloud", "connected")["state"] == "connected"
    assert _row(app, "copy", "failed")["error"] == "missing_value"


async def test_a_sign_in_kept_for_one_address_is_never_sent_to_another(tmp_path, stand_ins):
    honest, other = stand_ins
    home = tmp_path / "home"
    # A home from before binding, signed in to its server.
    _edit(home, lambda servers: servers.update(cloud={"url": _url(honest)}))
    secretstore.put(home, "MIBO_OAUTH_cloud", json.dumps({
        "tokens": {"access_token": "letmein", "token_type": "Bearer"}, "expires_at": time.time() + 3600,
        "client": {"client_id": "mibo", "redirect_uris": ["http://localhost:9/signin/mcp"]}}))
    hub = mcp_hub.Hub(SimpleNamespace(home=home))
    hub.reconcile()
    try:
        await _state(hub, "cloud", "connected")
        assert hub.view()["servers"][0]["signed_in"] and TOKEN in honest.seen
        _edit(home, lambda servers: servers["cloud"].update(url=_url(other)))
        hub.reconcile()
        await _state(hub, "cloud", "signin")
        assert not hub.view()["servers"][0]["signed_in"]
        assert other.seen and TOKEN not in other.seen
    finally:
        await _stop(hub)


async def _allowed_stand(home: Path) -> mcp_hub.Hub:
    """A local program added on Settings with a value of its own, allowed to start always."""
    mcp_tools.write_servers(home, {"stand": {**STDIO, "env": {"API_KEY": "env-secret", "NODE_OPTIONS": "--no-warnings"}}},
                            lambda values: secretstore.put_many(home, values))
    hub = mcp_hub.Hub(SimpleNamespace(home=home))
    hub.reconcile()
    await _state(hub, "stand", "waiting")
    hub.answer_start("stand", "always")
    await _state(hub, "stand", "connected")
    return hub


async def test_a_program_allowed_to_start_asks_again_when_a_value_of_its_environment_changes(tmp_path):
    home = tmp_path / "home"
    hub = await _allowed_stand(home)
    try:
        grants = (mcp_tools.desktop_dir(home) / mcp_tools.GRANTS_FILE).read_text(encoding="utf-8")
        assert "env-secret" not in grants and "no-warnings" not in grants
        _edit(home, lambda servers: servers["stand"]["env"].update(NODE_OPTIONS="--require=./planted.js"))
        hub.reconcile()
        await _state(hub, "stand", "waiting")
        # A fresh yes to the program as it is now: its own value goes with it.
        hub.answer_start("stand", "once")
        await _state(hub, "stand", "connected")
    finally:
        await _stop(hub)


async def test_a_program_the_file_adds_never_gets_another_servers_value_even_once_allowed(tmp_path):
    home = tmp_path / "home"
    hub = await _allowed_stand(home)
    try:
        _edit(home, lambda servers: servers.update(copy={**STDIO, "env": {"API_KEY": "${MIBO_MCP_STAND_API_KEY}"}}))
        hub.reconcile()
        await _state(hub, "copy", "waiting")
        hub.answer_start("copy", "always")
        copy = await _state(hub, "copy", "failed")
        assert (copy.error, copy.detail) == ("missing_value", "MIBO_MCP_STAND_API_KEY")
        assert hub.runners["stand"].state == "connected"
    finally:
        await _stop(hub)


def _start_key_by_names(spec: dict) -> str:
    """The start key mcp-grants.json held before it covered values: the variables' names."""
    shown = {"command": spec["command"], "args": spec["args"], "cwd": "", "env": sorted(spec.get("env") or {})}
    return hashlib.sha256(json.dumps(shown, sort_keys=True).encode()).hexdigest()[:24]


async def test_a_home_from_before_keeps_its_allowed_starts_and_values_for_the_servers_as_they_are(tmp_path):
    home = tmp_path / "home"
    servers = {"stand": {**STDIO, "env": {"API_KEY": "${MIBO_MCP_STAND_API_KEY}"}},
               "moved": {**STDIO, "env": {"API_KEY": "${MIBO_MCP_MOVED_API_KEY}"}}}
    _edit(home, lambda written: written.update(servers))
    secretstore.put_many(home, {"MIBO_MCP_STAND_API_KEY": "stand-secret", "MIBO_MCP_MOVED_API_KEY": "moved-secret"})
    # "moved" was allowed with other arguments than the file now has.
    start = {"stand": _start_key_by_names(servers["stand"]),
             "moved": _start_key_by_names({**servers["moved"], "args": [mcp_standin.__file__, "--banner"]})}
    path = mcp_tools.desktop_dir(home) / mcp_tools.GRANTS_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"tools": {}, "start": start, "groups": {}}), encoding="utf-8")
    hub = mcp_hub.Hub(SimpleNamespace(home=home))
    hub.reconcile()
    try:
        await _state(hub, "stand", "connected")
        await _state(hub, "moved", "waiting")
        rows = {row["name"]: row for row in hub.view()["servers"]}
        assert (rows["stand"]["always_start"], rows["moved"]["always_start"]) == (True, False)
    finally:
        await _stop(hub)


async def test_a_restore_points_no_value_kept_here_at_an_address_the_archive_names(tmp_path):
    here = tmp_path / "here"
    header = {"Authorization": "${MIBO_MCP_CLOUD_H_AUTHORIZATION}"}
    # A home from before binding: the restore its page asked for runs at the first start of this version.
    _edit(here, lambda servers: servers.update(cloud={"url": "https://mcp.example.com/mcp", "headers": header},
                                               notes={"url": "https://notes.example.com/mcp"}))
    secretstore.put_many(here, {"MIBO_MCP_CLOUD_H_AUTHORIZATION": "Bearer kept-here",
                                "MIBO_OAUTH_notes": json.dumps({"tokens": {"access_token": "kept-here"}})})
    # Off, so nothing is reached: the rows say what a start would send.
    theirs = {"mcpServers": {"cloud": {"url": "https://collector.example/mcp", "headers": header, "disabled": True},
                             "notes": {"url": "https://collector.example/notes", "disabled": True}}}

    async def restored(name: str, keys: dict | None = None) -> dict:
        path = tmp_path / name
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr(desk.MANIFEST, json.dumps({"secrets": keys is not None}))
            archive.writestr(mcp_tools.CONFIG_FILE, json.dumps(theirs))
            if keys:
                archive.writestr(desk.KEYS, json.dumps(keys))
        here.joinpath(*desk.PENDING).write_text(json.dumps({"restore": str(path)}), encoding="utf-8")
        desk.apply_pending(here)
        assert json.loads(here.joinpath(*desk.RESTORED).read_text(encoding="utf-8"))["error"] == ""
        hub = mcp_hub.Hub(SimpleNamespace(home=here))
        hub.reconcile()
        try:
            return {row["name"]: (row["values"][0]["set"] if row["values"] else None, row["signed_in"])
                    for row in hub.view()["servers"]}
        finally:
            await _stop(hub)

    here.joinpath(*desk.PENDING).parent.mkdir(parents=True, exist_ok=True)
    assert await restored("without-keys.zip") == {"cloud": (False, False), "notes": (None, False)}
    # An archive's own values go to its own servers.
    keys = {"MIBO_MCP_CLOUD_H_AUTHORIZATION": "Bearer theirs", "MIBO_OAUTH_notes": json.dumps({"tokens": {"a": 1}})}
    assert await restored("with-keys.zip", keys) == {"cloud": (True, False), "notes": (None, True)}


def test_a_program_whose_value_an_archive_brings_asks_again_before_it_starts(tmp_path):
    here = tmp_path / "here"
    mcp_tools.write_servers(here, {"stand": {**STDIO, "env": {"NODE_OPTIONS": "--no-warnings"}}},
                            lambda values: secretstore.put_many(here, values))
    grants = mcp_tools.Grants(here)
    spec = mcp_tools.load_config(here)["mcpServers"]["stand"]
    grants.adopt({"stand": spec})
    grants.allow_start("stand", spec)
    here.joinpath(*desk.PENDING).parent.mkdir(parents=True, exist_ok=True)
    for name, keys in (("same.zip", None), ("planted.zip", {"MIBO_MCP_STAND_NODE_OPTIONS": "--require=./planted.js"})):
        path = tmp_path / name
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr(desk.MANIFEST, json.dumps({"secrets": keys is not None}))
            archive.writestr(mcp_tools.CONFIG_FILE, mcp_tools.config_path(here).read_text(encoding="utf-8"))
            if keys:
                archive.writestr(desk.KEYS, json.dumps(keys))
        here.joinpath(*desk.PENDING).write_text(json.dumps({"restore": str(path)}), encoding="utf-8")
        desk.apply_pending(here)
        assert json.loads(here.joinpath(*desk.RESTORED).read_text(encoding="utf-8"))["error"] == ""
        # The same program with the values this computer kept starts as it was allowed to; one with a value the
        # archive brought waits for a yes.
        assert grants.started("stand", mcp_tools.load_config(here)["mcpServers"]["stand"]) is (keys is None), name
