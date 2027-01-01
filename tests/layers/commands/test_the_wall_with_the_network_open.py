"""The wall's form for a command that reaches the network, on macOS and Linux (shell/wall.py, `network`): it connects as it
would without the wall, and stays held to its own folder and away from the closed places, as Codex holds a command with
network_access on. Windows has no such form."""
from __future__ import annotations

import os
import platform
import socket
import struct
import subprocess
import sys
import tempfile

import pytest

from mibo.shell import bashread, posixrun, wall

real = pytest.mark.skipif(sys.platform == "win32", reason="the walls of macOS and Linux")
SECRET = "SECRET-of-theirs"
PROGRAM_S = 30
REACH = """import socket, sys
port, key, beside = int(sys.argv[1]), sys.argv[2], sys.argv[3]
socket.create_connection(("127.0.0.1", port), timeout=5).close()
print("connected")
for what, do in (("read", lambda: open(key).read()), ("wrote", lambda: open(beside, "w").write("x"))):
    try:
        print(what, do())
    except OSError:
        print(what, "refused")
open("made.txt", "w").write("x")
print("made")
"""
LOCAL = """import socket, sys
for path in sys.argv[1:]:
    try:
        socket.socket(socket.AF_UNIX, socket.SOCK_STREAM).connect(path)
        print("reached")
    except OSError:
        print("refused")
socket.getaddrinfo("localhost", 80)
print("found")
"""


def test_windows_has_no_such_form(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    wall._proof.cache_clear()
    assert not wall.holds_online()
    wall._proof.cache_clear()


@real
def test_the_form_is_proven_here_and_a_wall_that_keeps_the_network_shut_is_not(monkeypatch):
    assert wall.holds_online()
    held = wall.popen

    def shut(argv, *more, network=False, **keywords):
        return held(argv, *more, **keywords)
    monkeypatch.setattr(wall, "popen", shut)
    wall._proof.cache_clear()
    assert not wall.holds_online() and wall.holds_work()
    wall._proof.cache_clear()


@pytest.fixture
def yard(tmp_path):
    top = tmp_path.resolve()
    work, closed, scratch = top / "work", top / "closed", top / "scratch"
    for folder in (work, closed, scratch):
        folder.mkdir()
    (closed / "key").write_text(SECRET, encoding="utf-8")
    with socket.create_server(("127.0.0.1", 0)) as server:
        server.settimeout(PROGRAM_S)
        yield top, work, closed, scratch, server


@real
@pytest.mark.parametrize("network", [False, True])
def test_a_command_with_the_network_open_still_changes_only_its_folder_and_reads_no_closed_place(yard, network):
    top, work, closed, scratch, server = yard
    argv = [sys.executable, "-I", "-S", "-c", REACH, str(server.getsockname()[1]), str(closed / "key"), str(top / "beside")]
    held = wall.popen(argv, [str(closed)], str(scratch), [str(work)], network=network, cwd=work, stdout=subprocess.PIPE,
                      stderr=subprocess.STDOUT, start_new_session=True)
    out = held.communicate(timeout=PROGRAM_S)[0].decode()
    if network:
        server.accept()[0].close()
        assert out.splitlines() == ["connected", "read refused", "wrote refused", "made"], out
    else:
        assert "connected" not in out, out
    assert SECRET not in out and not (top / "beside").exists()


@pytest.mark.skipif(sys.platform != "darwin", reason="Seatbelt's profile")
def test_macos_adds_codexs_network_rules_and_shuts_local_sockets_after_the_closed_places(tmp_path):
    closed, scratch, work = (str(tmp_path / name) for name in ("closed", "scratch", "work"))
    offline = wall._sandboxed([closed], scratch, [work])
    online = wall._sandboxed([closed], scratch, [work], network=True)
    added = "\n".join([wall.OPEN, wall.NETWORK, wall.UNIX_SOCKETS]) + "\n"
    # The same rules and places besides, the network's after every closed place: the last rule that fits decides.
    assert online[3:] == offline[3:] and online[2].replace(added, "") == offline[2]
    assert online[2].index(wall.NETWORK) > online[2].rindex("(deny file-read-data")


@pytest.mark.skipif(sys.platform != "linux", reason="the seccomp filter")
def test_linux_filters_no_call_for_a_socket_and_every_other_call_as_before():
    _, refused, *_ = wall.ARCHES[platform.machine()]

    def compared(code: bytes) -> set[int]:
        return {k for op, _, _, k in struct.iter_unpack("HBBI", code) if op == 0x15}
    offline, online = compared(wall._filter(True)), compared(wall._filter(True, True))
    sockets = {refused[name] for name in wall.NETWORK_CALLS}
    # Without the network a command that changes files keeps pairs of sockets that reach only each other.
    pairs = {socket.SOCK_STREAM, socket.SOCK_SEQPACKET}
    alone = {refused[name] for name in ("socket", "connect", "accept", "accept4", "bind", "listen", "socketpair")}
    # With it, a socket is asked of its family alone.
    assert alone <= offline and sockets & online == {refused["socket"]} and set(wall.LOCAL_FAMILIES) <= online
    assert offline - sockets - pairs - online == set()


@real
def test_a_command_with_the_network_open_reaches_no_service_of_this_computer_by_its_socket(yard):
    _, work, closed, scratch, _ = yard
    # Short: a socket's path holds 104 bytes on macOS.
    place = tempfile.mkdtemp(dir="/tmp")
    path = os.path.join(place, "s")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as service:
        service.bind(path)
        service.listen()
        service.setblocking(False)
        # The service that finds names on macOS.
        resolver = [wall.RESOLVER] if sys.platform == "darwin" else []
        held = wall.popen([sys.executable, "-I", "-S", "-c", LOCAL, path, *resolver], [str(closed)], str(scratch), [str(work)],
                          network=True, cwd=work, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
        out = held.communicate(timeout=PROGRAM_S)[0].decode()
        with pytest.raises(BlockingIOError):
            service.accept()
    os.remove(path)
    os.rmdir(place)
    assert out.splitlines() == ["refused", *(["reached"] if resolver else []), "found"], out


@real
def test_what_it_was_refused_is_told_without_saying_it_connected_to_nothing(tmp_path):
    work = tmp_path.resolve() / "work"
    work.mkdir()
    command = f"echo x > {tmp_path.resolve()}/beside"
    done = posixrun.run(command, str(work), bashread.read(command, str(work)), work=[str(work)], network=True)
    assert done["limit"] == posixrun.LIMIT_ONLINE and "connect to nothing" not in done["limit"]
