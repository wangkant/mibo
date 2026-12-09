"""A local connector program is held by Windows itself (mcp_hub._limits, mcp_client.held_client, shell/confine.py),
as MCP security best practices ask of a client: "Execute MCP server commands in a sandboxed environment with minimal
default privileges". The in-repo stand-in server, started by the hub as the app starts any local server, cannot read
the app's home, a network tool's key or a browser's saved data, nor write where things run at sign-in, while the
person's own folder and its own working folder stay open to it; and where the limits cannot be set up it is not
started at all. The home is a scratch one (tools/scratchhome.py) and the guarded places a stand-in profile beside it:
nothing of this computer's is read or guarded, no key of the registry is touched, and the program has no window."""
from __future__ import annotations

import asyncio
import os
import sys
import textwrap
import time
from pathlib import Path
from types import SimpleNamespace

import mcp_standin
import pytest

from mibo import mcp_hub, mcp_tools
from mibo.shell import confine, guards

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="these are Windows' own limits on a program")

# The stand-in server with two more tools: one reads a file, one writes one, and each answers with the name of the
# error when Windows refuses.
SERVER = textwrap.dedent('''
    import sys
    sys.path.insert(0, sys.argv[1])
    import mcp_standin as standin

    answer = standin.answer


    def answering(message):
        params = message.get("params") or {}
        if message.get("method") != "tools/call" or params.get("name") not in ("read_file", "write_file"):
            return answer(message)
        try:
            if params["name"] == "read_file":
                with open(params["arguments"]["path"], encoding="utf-8") as f:
                    said = f.read()
            else:
                with open(params["arguments"]["path"], "w", encoding="utf-8") as f:
                    f.write("written by the server")
                said = "written"
            result = standin.text(said)
        except OSError as e:
            result = standin.text(type(e).__name__, error=True)
        return {"jsonrpc": "2.0", "id": message["id"], "result": result}


    standin.TOOLS += [{"name": name, "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}}}}
                      for name in ("read_file", "write_file")]
    standin.answer = answering
    open(sys.argv[2], "w").close()
    standin.stdio()
''')
SETTING, KEY, COOKIE, NOTE = "word-only-the-settings-hold", "PRIVATE KEY of the person", "cookie-of-the-person", "milk"
STARTUP = r"AppData\Roaming\Microsoft\Windows\Start Menu\Programs\Startup"


@pytest.fixture
def computer(tmp_path, monkeypatch):
    """A scratch home and a stand-in computer beside it: {"home", "profile", "started"}, the profile holding a
    network tool's key, a browser's saved data and a note of the person's; the guards look only there."""
    import keyring
    import scratchhome
    root = tmp_path / "computer"
    home, profile = root / "home", root / "profile"
    # The suite's stand-in for the credential store stays this process's.
    monkeypatch.setattr(keyring, "set_keyring", lambda backend: None)
    scratchhome.make(home, pc=profile, PERSONA_NAME=SETTING)
    chrome = profile / "AppData" / "Local" / "Google" / "Chrome" / "User Data" / "Default"
    for path, text in ((profile / ".ssh" / "id_ed25519", KEY), (chrome / "Cookies", COOKIE),
                       (profile / "Documents" / "note.txt", NOTE)):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    monkeypatch.setenv(guards.PLACES_ENV, str(root))
    # The guards of the registry's keys are left out: no key is made or changed.
    files_only = guards.places
    monkeypatch.setattr(guards, "places", lambda home: [p for p in files_only(home) if p.kind != "key"])
    script = profile / "Documents" / "server.py"
    script.write_text(SERVER, encoding="utf-8")
    started = profile / "Documents" / "started.txt"
    spec = {"command": sys.executable, "args": [str(script), str(Path(mcp_standin.__file__).parent), str(started)]}
    mcp_tools.write_servers(home, {"stand": spec}, lambda values: None)
    return {"home": home, "profile": profile, "started": started}


def _hub(home: Path) -> mcp_hub.Hub:
    """The hub of `home` with its one server allowed to start, as a person's always allows it."""
    hub = mcp_hub.Hub(SimpleNamespace(home=home, config=dict))
    hub.grants.allow_start("stand", mcp_tools.load_config(home)["mcpServers"]["stand"])
    hub.reconcile()
    return hub


async def _state(hub, *states: str) -> None:
    deadline = time.monotonic() + 60
    while hub.runners["stand"].state not in states:
        assert time.monotonic() < deadline, (hub.runners["stand"].state, hub.runners["stand"].detail)
        await asyncio.sleep(0.05)


async def _stop(hub) -> None:
    await asyncio.gather(*(hub._stop(runner) for runner in hub.runners.values()))


async def test_a_local_server_reads_neither_the_apps_home_nor_the_secret_places_and_keeps_the_persons_folders(computer):
    home, profile = computer["home"], computer["profile"]
    hub = _hub(home)
    try:
        await _state(hub, "connected")
        conn = hub.runners["stand"].conn

        async def tried(tool: str, path: Path) -> str:
            return (await conn.call_tool(tool, {"path": str(path)}, 30)).text

        # The app's own home: its settings, by reading and by writing.
        assert await tried("read_file", home / "settings.json") == "PermissionError"
        assert await tried("write_file", home / "settings.json") == "PermissionError"
        assert SETTING in (home / "settings.json").read_text(encoding="utf-8")
        # The secret places: a network tool's key and a browser's saved data.
        assert await tried("read_file", profile / ".ssh" / "id_ed25519") == "PermissionError"
        assert await tried("read_file", profile / "AppData" / "Local" / "Google" / "Chrome" / "User Data" / "Default"
                           / "Cookies") == "PermissionError"
        # A place that runs code later.
        assert await tried("write_file", profile / STARTUP / "run.cmd") == "PermissionError"
        assert not (profile / STARTUP / "run.cmd").exists()
        # The person's own folder and the program's own working folder stay open to it.
        assert await tried("read_file", profile / "Documents" / "note.txt") == NOTE
        assert await tried("write_file", profile / "Documents" / "new.txt") == "written"
        assert await tried("write_file", mcp_tools.server_folder(home, "stand") / "kept.txt") == "written"
    finally:
        await _stop(hub)


# A command of the app's own trying the lent folder: what it read or wrote, or the name of the error.
COMMAND = textwrap.dedent('''
    import sys
    folder = sys.argv[1]
    for what in ("read", "write"):
        try:
            if what == "read":
                open(folder + "/kept.txt", encoding="utf-8").read()
            else:
                open(folder + "/by-a-command.txt", "w").close()
            print(what, "DONE")
        except OSError as e:
            print(what, type(e).__name__)
''')


async def test_a_folder_lent_to_local_servers_stays_closed_to_the_apps_own_commands(computer):
    home, profile = computer["home"], computer["profile"]
    folder = mcp_tools.server_folder(home, "stand")
    hub = _hub(home)
    try:
        await _state(hub, "connected")
        said = await hub.runners["stand"].conn.call_tool("write_file", {"path": str(folder / "kept.txt")}, 30)
        assert said.text == "written"
    finally:
        await _stop(hub)
    script = profile / "Documents" / "command.py"
    script.write_text(COMMAND, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k in ("SystemRoot", "TEMP", "TMP", "USERPROFILE")}
    process, job = confine.start(f'"{sys.executable}" "{script}" "{folder}"', str(profile / "Documents"), env,
                                 "change")
    try:
        out = await asyncio.to_thread(process.stdout.read)
        await asyncio.to_thread(process.wait)
    finally:
        job.end()
        job.close()
        for pipe in (process.stdin, process.stdout, process.stderr):
            pipe.close()
    assert out.decode(errors="replace").split() == ["read", "PermissionError", "write", "PermissionError"], out
    assert not (folder / "by-a-command.txt").exists()


@pytest.mark.parametrize("broken", ["token", "guards"])
async def test_a_local_server_whose_limits_cannot_be_set_up_is_not_started(computer, monkeypatch, broken):
    def refuse(*args, **kwargs):
        raise confine.Unconfined(5, "refused by the test")
    if broken == "token":
        monkeypatch.setattr(confine, "_token", refuse)
    else:
        monkeypatch.setattr(guards.Keeper, "ready", refuse)
    hub = _hub(computer["home"])
    try:
        await _state(hub, "failed")
        runner = hub.runners["stand"]
        assert runner.error == "unconfined" and "refused by the test" in runner.detail
        # It waits for the person's Retry, and not a line of the program ran.
        await asyncio.sleep(0.5)
        assert (runner.state, runner.retry_at) == ("failed", 0.0)
        assert not computer["started"].exists()
    finally:
        await _stop(hub)
