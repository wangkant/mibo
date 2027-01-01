"""The optional hardening (shell/netguard.py): with it on, a command not read as using the network cannot connect
anywhere, loopback included, over TCP or UDP, IPv4 or IPv6, while one read as using it, a program's run and a local
connector program can (the owner's decision of 2026-12-09), and one held to the network filter only at its port on
loopback (shell/netproxy.py); no command but a program's run can register a scheduled task; and turning it off leaves Windows' filters and the Task Scheduler's folders as they were. Setting it up needs
administrator rights and changes the machine, so these run only in a step of their own on CI's Windows runner, which
is elevated: elsewhere they skip and say so."""
from __future__ import annotations

import contextlib
import ctypes
import json
import os
import socket
import subprocess
import sys
import threading

import pytest

from mibo.shell import confine, netguard, netproxy
from mibo.shell import run as running

pytestmark = [
    pytest.mark.skipif(sys.platform != "win32", reason="Windows' own network filters"),
    pytest.mark.skipif(sys.platform == "win32" and not ctypes.windll.shell32.IsUserAnAdmin(),
                       reason="needs administrator rights: it adds filters to Windows' network stack"),
    pytest.mark.skipif(os.environ.get("CI") != "true" or os.environ.get("MIBO_HARDENING_TESTS") != "1",
                       reason="changes the machine's network filters and task folders: runs only in CI's own step "
                              "for it (CI=true, MIBO_HARDENING_TESTS=1), alone"),
]


@pytest.fixture(scope="module")
def hardened(tmp_path_factory):
    record = str(tmp_path_factory.mktemp("netguard") / netguard.RECORD)
    before = json.loads(netguard._powershell(netguard._FOLDERS) or "[]")
    sid = netguard.own_sid()
    netguard.apply(True, record, sid)
    try:
        yield {"record": record, "before": before, "sid": sid}
    finally:
        netguard.apply(False, record, sid)


@contextlib.contextmanager
def _listener(family, kind, port=0):
    """A listener of the test's own (which the hardening leaves alone) on loopback: the port, and whether anything
    reached it."""
    host = "::1" if family == socket.AF_INET6 else "127.0.0.1"
    sock = socket.socket(family, kind)
    sock.bind((host, port))
    reached = threading.Event()
    if kind == socket.SOCK_STREAM:
        sock.listen(1)
    # Longer than a command takes on a slow computer: the listener must still be there when it connects.
    sock.settimeout(120)

    def wait():
        with contextlib.suppress(OSError):
            if kind == socket.SOCK_STREAM:
                sock.accept()[0].close()
            else:
                sock.recvfrom(16)
            reached.set()

    thread = threading.Thread(target=wait, daemon=True)
    thread.start()
    try:
        yield host, sock.getsockname()[1], reached
    finally:
        sock.close()
        thread.join(16)


def _connect(host: str, port: int, kind: int) -> str:
    if kind == socket.SOCK_STREAM:
        # A client of the address's own family (one made with no family is IPv4 only), and its own word on
        # whether it connected: a refused Connect ends its statement, not the script.
        family = "InterNetworkV6" if ":" in host else "InterNetwork"
        return (f"$c = New-Object Net.Sockets.TcpClient([Net.Sockets.AddressFamily]::{family}); "
                f"try {{ $c.Connect('{host}', {port}) }} catch {{ }}; "
                "if ($c.Connected) { 'connected' } else { 'refused' }; $c.Close()")
    return (f"$u = New-Object Net.Sockets.UdpClient('{host}', {port}); [void]$u.Send([byte[]](1,2), 2); 'sent'; "
            "$u.Close()")


def _run(command: str, tmp_path, tier: str, online: bool) -> dict:
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(running, "SPARE", running.Spare())
        try:
            return running.run(command, str(tmp_path), tier=tier, online=online, home=tmp_path, limit_s=60)
        finally:
            running.SPARE.close()


CASES = [(socket.AF_INET, socket.SOCK_STREAM), (socket.AF_INET6, socket.SOCK_STREAM), (socket.AF_INET, socket.SOCK_DGRAM)]


@pytest.mark.parametrize(("family", "kind"), CASES, ids=["tcp4", "tcp6", "udp4"])
def test_a_command_not_read_as_using_the_network_cannot_reach_it(hardened, tmp_path, family, kind):
    # The scratch tier is offline even when it is told it may go online.
    for tier, online, allowed in (("change", False, False), ("read", False, False), ("scratch", True, False),
                                  ("change", True, True), ("install", False, True), ("program", False, True)):
        with _listener(family, kind) as (host, port, reached):
            done = _run(_connect(host, port, kind), tmp_path, tier, online)
            reached.wait(5 if allowed else 2)
        # What the command says of its own connection counts too: the listener's thread may be late to say so.
        got = reached.is_set() or done["out"] == "connected"
        assert got == allowed, (tier, online, done)


def test_a_local_connector_program_reaches_the_network(hardened, tmp_path):
    with _listener(socket.AF_INET, socket.SOCK_STREAM) as (host, port, reached):
        code = f"import socket; socket.create_connection(('{host}', {port}), 10).close(); print('connected')"
        env = {k: v for k, v in os.environ.items() if k.upper() in ("SYSTEMROOT", "TEMP", "TMP", "PATH")}
        # Started as mcp_client.held_client starts one.
        process, job = confine.start(f'"{sys.executable}" -c "{code}"', str(tmp_path), env, "change", server=True)
        try:
            out = process.stdout.read().decode("utf-8", "replace")
            process.wait()
        finally:
            job.end()
            job.close()
            for pipe in (process.stdin, process.stdout, process.stderr):
                pipe.close()
        reached.wait(5)
    assert reached.is_set() or out.strip() == "connected", out


@pytest.mark.parametrize("tier", ["change", "install"])
def test_a_command_held_to_the_network_filter_reaches_its_port_and_nothing_else(hardened, tmp_path, tier):
    # A stand-in listens on the account's port of the filter, as the app's own proxy would.
    with _listener(socket.AF_INET, socket.SOCK_STREAM, netproxy.port_for(hardened["sid"])) as (host, port, at_filter), \
            _listener(socket.AF_INET, socket.SOCK_STREAM) as (_, other, elsewhere):
        code = f"import socket; print([socket.socket().connect_ex(('{host}', p)) for p in ({port}, {other})])"
        env = {k: v for k, v in os.environ.items() if k.upper() in ("SYSTEMROOT", "TEMP", "TMP", "PATH")}
        process, job = confine.start(f'"{sys.executable}" -c "{code}"', str(tmp_path), env, tier, online=True, proxied=True)
        try:
            out = process.stdout.read().decode("utf-8", "replace")
            process.wait()
        finally:
            job.end()
            job.close()
            for pipe in (process.stdin, process.stdout, process.stderr):
                pipe.close()
        at_filter.wait(5)
        elsewhere.wait(2)
    first, second = (int(code) for code in out.strip().strip("[]").split(","))
    assert first == 0 and at_filter.is_set(), out
    assert second != 0 and not elsewhere.is_set(), out


def test_no_command_but_a_programs_run_registers_a_scheduled_task(hardened, tmp_path):
    name = f"mibo-test-{os.getpid()}"
    done = _run(f"schtasks /create /tn {name} /tr cmd.exe /sc once /st 23:59 /f", tmp_path, "change", True)
    assert done["code"] != 0 and "denied" in (done["err"] + done["out"]).lower(), done
    assert subprocess.run(["schtasks", "/query", "/tn", name], capture_output=True).returncode != 0


def _entries(folders: list) -> list:
    """Each folder's list as its entries: the Task Scheduler marks a list it is given as inherited where it can
    (the AI flag), which refuses and allows nothing."""
    return [(f["path"], f["sddl"].replace("D:PAI(", "D:P(").replace("D:AI(", "D:(")) for f in folders]


def _own(engine, layer) -> list:
    """The app's own filters on a layer (other programs add and remove theirs all the time)."""
    return sorted(str(f["key"]) for f in engine.filters(layer) if f["sublayer"] == netguard.SUBLAYER)


def test_turning_the_hardening_off_leaves_windows_as_it_was(tmp_path_factory):
    record = str(tmp_path_factory.mktemp("netguard-off") / netguard.RECORD)
    before = json.loads(netguard._powershell(netguard._FOLDERS) or "[]")
    sid = netguard.own_sid()
    assert netguard.apply(True, record, sid)["present"]
    assert netguard.apply(True, record, sid)["present"]  # twice is once
    assert not netguard.apply(False, record, sid)["present"]
    assert _entries(json.loads(netguard._powershell(netguard._FOLDERS) or "[]")) == _entries(before)
    engine = netguard.Engine()
    try:
        assert {name: _own(engine, layer) for name, layer in netguard.LAYERS.items()} == {name: [] for name in netguard.LAYERS}
    finally:
        engine.close()


def test_another_account_s_limits_are_its_own_and_stay_when_this_one_turns_its_off(tmp_path_factory):
    folder = tmp_path_factory.mktemp("netguard-two")
    before = json.loads(netguard._powershell(netguard._FOLDERS) or "[]")
    # An account of another computer stands for a second one of this.
    mine, other = netguard.own_sid(), "S-1-5-21-1004336348-1177238915-682003330-1004"
    records = {sid: str(folder / f"{name}.json") for name, sid in (("mine", mine), ("other", other))}
    engine = netguard.Engine()
    try:
        assert netguard.apply(True, records[mine], mine)["present"] and not engine.present(other)
        assert netguard.apply(True, records[other], other)["present"] and engine.present(mine)
        assert not netguard.apply(False, records[mine], mine)["present"]
        assert engine.present(other), "the other account's commands stay held"
        held = json.loads(netguard._powershell(netguard._FOLDERS) or "[]")
        assert all(netguard.GUARD_SID in one["sddl"] for one in held), "and its scheduled tasks too"
        netguard.apply(False, records[other], other)
        assert not engine.others(mine)
    finally:
        engine.close()
    # The denial `hardened` had made by then is gone with the last account's, and nothing else.
    clean = [{**one, "sddl": one["sddl"].replace(netguard.TASK_FOLDER_DENY, "")} for one in before]
    assert _entries(json.loads(netguard._powershell(netguard._FOLDERS) or "[]")) == _entries(clean)


@pytest.mark.parametrize("filters", ["this version's", "0.5.0's"])
def test_the_uninstaller_takes_away_the_limits_of_the_account_the_record_names(tmp_path_factory, monkeypatch, filters):
    """(2026-12-24: it names no account, so every filter and the task folders' denial stayed in Windows.)"""
    record = str(tmp_path_factory.mktemp("netguard-uninstalled") / netguard.RECORD)
    before = json.loads(netguard._powershell(netguard._FOLDERS) or "[]")
    with monkeypatch.context() as then:
        if filters == "0.5.0's":
            then.setattr(netguard, "keys", lambda user_sid: netguard.FIRST)
        assert netguard.apply(True, record, netguard.own_sid())["present"]
    assert not netguard.apply(False, record, "-")["present"]
    assert _entries(json.loads(netguard._powershell(netguard._FOLDERS) or "[]")) == _entries(before)
    engine = netguard.Engine()
    try:
        assert [_own(engine, layer) for layer in netguard.LAYERS.values()] == [[]] * len(netguard.LAYERS)
    finally:
        engine.close()


def test_limits_that_cannot_be_set_up_whole_leave_nothing_in_windows(tmp_path_factory, monkeypatch):
    record = tmp_path_factory.mktemp("netguard-half") / netguard.RECORD

    def refused(record: dict) -> list[str]:
        raise OSError("task folders Windows did not change")
    monkeypatch.setattr(netguard, "tasks_on", refused)
    with pytest.raises(OSError, match="did not change"):
        netguard.apply(True, str(record), netguard.own_sid())
    assert not record.exists(), "and Settings says off"
    engine = netguard.Engine()
    try:
        assert [_own(engine, layer) for layer in netguard.LAYERS.values()] == [[]] * len(netguard.LAYERS)
    finally:
        engine.close()
