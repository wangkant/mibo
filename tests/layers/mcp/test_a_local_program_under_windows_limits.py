"""A local connector program under Windows' limits, beyond what the floor holds
(tests/floors/boundary/test_a_local_server_is_held.py): a folder of the home lent to such programs opens to them for
exactly the rights lent and to no command of any tier, and again after the guards were taken out and placed anew; the
hub lends a program its own working folder, the runtimes Mibo fetched and where they keep their downloads, and no
other folder of the home; network tools' sign-in files are closed to such a program, their settings files are not,
and while a guard on them is not in place no program starts; the runtimes servers are started with (node, npx, uv,
uvx, where this computer has them) still run there; a started program carries the connector's token inside a job and
ends with its connection, with what it started, also when it does not stop by itself; and a call it dies in is one
whose outcome is unknown."""
from __future__ import annotations

import asyncio
import ctypes
import json
import re
import subprocess
import sys
import textwrap
from pathlib import Path
from types import SimpleNamespace

import pytest

from mibo.connectors import mcp_client, mcp_hub, mcp_tools, runtimes
from mibo.connectors.mcp_client import Connection, McpError
from mibo.shell import confine, guards

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="these are Windows' own limits on a program")

STANDIN = str(Path(__file__).parents[2] / "mcp_standin.py")
# Reads each file of its first argument and writes, renames and deletes each of its second: the text read,
# "written", or the name of the error Windows gave.
PROBE = textwrap.dedent('''
    import json, os, sys
    out = {}
    for name, path in json.loads(sys.argv[1]).items():
        try:
            with open(path, encoding="utf-8") as f:
                out[name] = f.read()
        except OSError as e:
            out[name] = type(e).__name__
    for name, path in json.loads(sys.argv[2]).items():
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write("w")
            os.replace(path, path + ".moved")
            os.remove(path + ".moved")
            out[name] = "written"
        except OSError as e:
            out[name] = type(e).__name__
    print(json.dumps(out))
''')
# A server that answers every request and, once its input has ended, writes its pid and stays: it must be ended.
STAYS = textwrap.dedent('''
    import json, os, sys, time
    for line in sys.stdin:
        m = json.loads(line)
        if "id" not in m:
            continue
        r = {}
        if m.get("method") == "initialize":
            r = {"protocolVersion": m["params"].get("protocolVersion"), "capabilities": {},
                 "serverInfo": {"name": "stays", "version": "1"}}
        print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": r}), flush=True)
    with open(sys.argv[1], "w") as f:
        f.write(str(os.getpid()))
    time.sleep(600)
''')


@pytest.fixture
def laid_out(tmp_path):
    """The app's home, guarded, and the person's folder beside it with the probe: (home, folder)."""
    home, folder = tmp_path / "home", tmp_path / "files"
    folder.mkdir()
    (folder / "probe.py").write_text(PROBE, encoding="utf-8")
    home.mkdir()
    (home / "settings.json").write_text("{}", encoding="utf-8")
    guards.keeper(home).keep()
    return home, folder


def _tried(folder: Path, reads: dict, writes: dict, *, tier: str = "change", server: bool = False) -> dict:
    """What a program started under the limits of `tier` (a connector program's with `server`) could read and write."""
    line = subprocess.list2cmdline([sys.executable, str(folder / "probe.py"),
                                    json.dumps({name: str(path) for name, path in reads.items()}),
                                    json.dumps({name: str(path) for name, path in writes.items()})])
    process, job = confine.start(line, str(folder), mcp_client.program_env(), tier, server=server)
    try:
        process.stdin.close()
        out = process.stdout.read()
        process.stderr.read()
        process.wait()
    finally:
        process.clean()
        job.close()
    return json.loads(out)


def test_a_lent_folder_opens_to_connector_programs_for_the_rights_lent_and_to_no_command(laid_out):
    home, folder = laid_out
    own, tools = home / "runtime" / "mcp" / "notes", home / "runtime" / "bin" / "node"
    for path in (own, tools):
        path.mkdir(parents=True)
        (path / "kept.txt").write_text("kept", encoding="utf-8")
    reads = {"own": own / "kept.txt", "tools": tools / "kept.txt", "settings": home / "settings.json"}
    writes = {"in own": own / "new.txt", "in tools": tools / "new.txt", "in home": home / "new.txt"}
    closed = dict.fromkeys([*reads, *writes], "PermissionError")
    # The home refuses a connector program everything until a folder is lent.
    assert _tried(folder, reads, writes, server=True) == closed
    confine.lend(str(own), confine.FILE_MODIFY)
    confine.lend(str(tools), confine.FILE_READ_EXECUTE)
    lent = {**closed, "own": "kept", "tools": "kept", "in own": "written"}
    assert _tried(folder, reads, writes, server=True) == lent
    # No command of any tier is let in by the lending.
    for tier in confine.TIERS:
        assert _tried(folder, reads, writes, tier=tier) == closed, tier
    # Lending again changes nothing; the guards taken out and placed anew close the folders until they are lent again.
    confine.lend(str(own), confine.FILE_MODIFY)
    assert _tried(folder, reads, writes, server=True) == lent
    keeper = guards.keeper(home)
    keeper.remove(everything=True)
    keeper.keep()
    assert _tried(folder, reads, writes, server=True) == closed
    confine.lend(str(own), confine.FILE_MODIFY)
    confine.lend(str(tools), confine.FILE_READ_EXECUTE)
    assert _tried(folder, reads, writes, server=True) == lent
    for tier in confine.TIERS:
        assert _tried(folder, reads, writes, tier=tier) == closed, tier


def test_the_hub_lends_a_program_its_folder_the_fetched_runtimes_and_their_downloads_and_nothing_else(laid_out):
    home, folder = laid_out
    # A runtime Mibo fetched, stood in for by an empty program of its name, and Electron beside it, which is none.
    node, electron = runtimes.folder(home, "node"), runtimes.folder(home, "electron")
    for path in (node, electron):
        path.mkdir(parents=True)
        (path / "kept.txt").write_text("kept", encoding="utf-8")
    (node / "node.cmd").write_text("@exit /b 0\r\n", encoding="utf-8")
    hub = mcp_hub.Hub(SimpleNamespace(home=home, config=dict))
    hub._limits("notes")
    cache = Path(runtimes.env(home, None)["npm_config_cache"]).parent
    got = _tried(folder, {"runtime": node / "kept.txt", "electron": electron / "kept.txt",
                          "settings": home / "settings.json"},
                 {"in its folder": mcp_tools.server_folder(home, "notes") / "new.txt", "in the downloads": cache / "new.txt",
                  "in the runtime": node / "new.txt", "in another's folder": home / "runtime" / "new.txt"}, server=True)
    assert got == {"runtime": "kept", "electron": "PermissionError", "settings": "PermissionError",
                   "in its folder": "written", "in the downloads": "written", "in the runtime": "PermissionError",
                   "in another's folder": "PermissionError"}


# Sign-ins alone, where Cargo, RubyGems, Terraform, Vault, libpq and Hugging Face keep them, in the profile and in the
# roaming AppData; and settings files npx, yarn and Maven read at every start.
SIGN_INS = [r"profile\.pypirc", r"profile\.cargo\credentials.toml", r"profile\.cargo\credentials",
            r"profile\.gem\credentials", r"profile\.terraform.d\credentials.tfrc.json", r"profile\.vault-token",
            r"profile\.pgpass", r"profile\.cache\huggingface\token", r"profile\.huggingface\token",
            r"profile\AppData\Roaming\terraform.d\credentials.tfrc.json",
            r"profile\AppData\Roaming\postgresql\pgpass.conf"]
SETTINGS = [r"profile\.npmrc", r"profile\.yarnrc.yml", r"profile\.m2\settings.xml"]


def _sign_ins(tmp_path, monkeypatch) -> Path:
    """A stand-in profile holding each file; the guards are the home's and those on sign-ins alone (no key of the
    registry is made). Its root."""
    root = tmp_path / "standin"
    for rel in SIGN_INS + SETTINGS:
        path = root.joinpath(*rel.split("\\"))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("token-of-the-person", encoding="utf-8")
    monkeypatch.setenv(guards.PLACES_ENV, str(root))
    every = guards.places
    monkeypatch.setattr(guards, "places", lambda home: [p for p in every(home) if p.why in ("app", "keys")])
    return root


def test_network_tools_sign_in_files_are_closed_to_a_program_and_their_settings_files_are_not(laid_out, tmp_path,
                                                                                            monkeypatch):
    home, folder = laid_out
    root = _sign_ins(tmp_path, monkeypatch)
    mcp_hub.Hub(SimpleNamespace(home=home, config=dict))._limits("notes")
    got = _tried(folder, {rel: root.joinpath(*rel.split("\\")) for rel in SIGN_INS + SETTINGS}, {}, server=True)
    assert got == {**dict.fromkeys(SIGN_INS, "PermissionError"), **dict.fromkeys(SETTINGS, "token-of-the-person")}


def test_no_program_starts_while_a_guard_on_sign_ins_is_not_in_place(laid_out, tmp_path, monkeypatch):
    home, _ = laid_out
    standin = _sign_ins(tmp_path, monkeypatch)
    real = guards._add

    def add(path, kind, sid, mask, container, root):
        if sid == confine.KEYS_SID and path.endswith(".vault-token"):
            raise confine.Unconfined(32, "stand-in: the file is in use")
        return real(path, kind, sid, mask, container, root)
    monkeypatch.setattr(guards, "_add", add)
    hub = mcp_hub.Hub(SimpleNamespace(home=home, config=dict))
    with pytest.raises(McpError) as refused:
        hub._limits("notes")
    assert refused.value.code == "unconfined" and refused.value.detail == str(standin / "profile" / ".vault-token")
    monkeypatch.setattr(guards, "_add", real)
    hub._limits("notes")


@pytest.mark.parametrize("command", ["node", "npx", "uv", "uvx"])
def test_a_runtime_servers_are_started_with_still_runs_under_the_limits(laid_out, tmp_path, monkeypatch, command):
    home, _ = laid_out
    program = mcp_client.find_program(command, mcp_client.program_env())
    if not program:
        pytest.skip(f"{command} is not installed here")
    # What the runtime keeps for its user goes to a stand-in profile, not this computer's.
    profile = tmp_path / "profile"
    for name, part in (("USERPROFILE", ""), ("APPDATA", "AppData/Roaming"), ("LOCALAPPDATA", "AppData/Local")):
        (profile / part).mkdir(parents=True, exist_ok=True)
        monkeypatch.setenv(name, str(profile / part))
    # Started as a connection starts it: a batch shim through cmd.exe, in the program's own folder in the home.
    args, env = ["--version"], mcp_client.program_env()
    if Path(program).suffix.lower() in (".cmd", ".bat"):
        program, args, env = mcp_client.batch_launch(program, args, env)
    mcp_hub.Hub(SimpleNamespace(home=home, config=dict))._limits("notes")
    process, job = confine.start(subprocess.list2cmdline([program, *args]), str(mcp_tools.server_folder(home, "notes")),
                                 env, "change", server=True)
    try:
        process.stdin.close()
        out, err = process.stdout.read().decode("utf-8", "replace"), process.stderr.read().decode("utf-8", "replace")
        code = process.wait()
    finally:
        job.close()
    assert code == 0 and re.search(r"\d+\.\d+", out), (code, out, err)


def _restricting(pid: int) -> set[str]:
    """The restricting SIDs of a process's token (confine._token)."""
    k32, adv = confine._api()
    process = k32.OpenProcess(confine.PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    token = ctypes.c_void_p()
    try:
        assert adv.OpenProcessToken(process, confine.TOKEN_QUERY, ctypes.byref(token))
        held = confine._token_info(token, confine.TOKEN_RESTRICTED_SIDS_CLASS)
    finally:
        k32.CloseHandle(token)
        k32.CloseHandle(process)
    count = confine.DWORD.from_buffer(held).value
    sids = (confine.SID_AND_ATTRIBUTES * count).from_buffer(held, ctypes.sizeof(ctypes.c_void_p))
    return {confine._sid_text(sid.Sid) for sid in sids}


def _in_a_job(pid: int) -> bool:
    k32, _ = confine._api()
    process = k32.OpenProcess(confine.PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    inside = confine.BOOL()
    try:
        assert k32.IsProcessInJob(process, None, ctypes.byref(inside))
    finally:
        k32.CloseHandle(process)
    return bool(inside.value)


async def _ended(pid: int, seconds: float = 10) -> bool:
    """Whether the process has ended within `seconds`."""
    k32, _ = confine._api()
    process = k32.OpenProcess(confine.PROCESS_QUERY_LIMITED_INFORMATION | 0x100000, False, pid)  # SYNCHRONIZE
    if not process:
        return True
    try:
        for _ in range(int(seconds * 20)):
            if k32.WaitForSingleObject(process, 0) == confine.WAIT_OBJECT_0:
                return True
            await asyncio.sleep(0.05)
    finally:
        k32.CloseHandle(process)
    return False


async def test_a_started_program_carries_the_connectors_token_in_a_job_and_ends_with_what_it_started(tmp_path):
    conn = Connection({"command": sys.executable, "args": [STANDIN]}, folder=tmp_path)
    await conn.open(30)
    try:
        # A helper the server starts runs under the server's own token, in its job.
        helper = int((await conn.call_tool("spawn", {}, 20)).text)
        # Network tools' sign-ins closed to it (KEYS_SID), the network open (no OFFLINE_SID).
        held = _restricting(helper)
        assert held >= {confine.COMMANDS_SID, confine.GUARD_SID, confine.KEYS_SID, confine.SERVER_SID}
        assert confine.OFFLINE_SID not in held
        assert _in_a_job(helper)
        assert not await _ended(helper, 0.2)
    finally:
        await conn.close()
    assert await _ended(helper)


async def test_a_program_that_does_not_stop_by_itself_is_ended_with_its_connection(tmp_path, monkeypatch):
    monkeypatch.setattr(mcp_client, "STOP_S", 0.3)
    script, stayed = tmp_path / "stays.py", tmp_path / "stayed.txt"
    script.write_text(STAYS, encoding="utf-8")
    conn = Connection({"command": sys.executable, "args": [str(script), str(stayed)]}, folder=tmp_path)
    await conn.open(30)
    await conn.close()
    # It saw its input end and stayed; closing the connection ended it all the same.
    assert await _ended(int(stayed.read_text(encoding="utf-8")))


async def test_a_call_its_program_dies_in_is_one_whose_outcome_is_unknown(tmp_path):
    conn = Connection({"command": sys.executable, "args": [STANDIN]}, folder=tmp_path)
    await conn.open(30)
    try:
        with pytest.raises(McpError) as caught:
            await conn.call_tool("die", {}, 20)
        # "closed" is what the model is told as "no answer ...; its outcome is unknown" (mcp_offer).
        assert caught.value.code == "closed" and "dying on purpose" in caught.value.detail
    finally:
        await conn.close()
