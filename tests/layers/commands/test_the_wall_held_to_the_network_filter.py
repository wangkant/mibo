"""The wall's form held to the network filter, on macOS and Linux (shell/wall.py `proxy`, posixrun.run with a lease): a command
behind it connects to the filter's port on loopback and nowhere else, sends no datagram, and gets the filter's variables, so
an allowed site is reached through it and a Never allow site is refused, as Codex holds a command to its managed proxy. A
stand-in server on loopback plays every site; nothing leaves this computer."""
from __future__ import annotations

import asyncio
import ctypes
import http.server
import socket
import subprocess
import sys
import threading

import pytest

from mibo.shell import bashread, netproxy, posixrun, wall

real = pytest.mark.skipif(sys.platform == "win32", reason="the walls of macOS and Linux")
PROGRAM_S = 30
TRIED = """import socket, sys
proxy, other = int(sys.argv[1]), int(sys.argv[2])
def tried(do):
    try:
        do()
        return "ok"
    except OSError:
        return "refused"
print(tried(lambda: socket.create_connection(("127.0.0.1", proxy), 5).close()))
print(tried(lambda: socket.create_connection(("127.0.0.1", other), 5).close()))
print(tried(lambda: socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(b"x", ("127.0.0.1", other))))
if sys.platform == "linux":
    print(tried(lambda: socket.socket().sendto(b"x", 0x20000000, ("127.0.0.1", other))))
"""


def _landlock() -> int:
    """This kernel's Landlock version, 0 for none (docs.kernel.org/userspace-api/landlock.html)."""
    return max(0, ctypes.CDLL(None, use_errno=True).syscall(wall.CREATE_RULESET, None, 0, wall.CREATE_RULESET_VERSION))


def test_windows_has_no_such_form(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    assert not wall.holds_proxied()


@pytest.mark.skipif(sys.platform != "darwin", reason="Seatbelt's profile")
def test_macos_lets_out_the_filter_s_port_alone(tmp_path):
    scratch, work = str(tmp_path / "scratch"), str(tmp_path / "work")
    held = wall._sandboxed([], scratch, [work], network=True, proxy=4711)[2]
    assert '(allow network-outbound (remote ip "localhost:4711"))' in held and wall.NETWORK in held
    assert wall.OPEN not in held and wall.RESOLVER not in held
    assert wall.OPEN in wall._sandboxed([], scratch, [work], network=True)[2]


@real
def test_the_form_is_proven_where_the_system_holds_a_connection_by_its_port():
    assert wall.holds_proxied() == (sys.platform == "darwin" or _landlock() >= wall.NET_VERSION)


@pytest.fixture
def listening():
    with socket.create_server(("127.0.0.1", 0)) as proxy, socket.create_server(("127.0.0.1", 0)) as other:
        for one in (proxy, other):
            one.setblocking(False)
        yield proxy, other


def _reached(server) -> bool:
    try:
        server.accept()[0].close()
        return True
    except BlockingIOError:
        return False


@real
def test_a_command_held_to_the_filter_connects_to_its_port_and_nowhere_else(tmp_path, listening):
    if not wall.holds_proxied():
        pytest.skip("this kernel's Landlock holds no connection")
    proxy, other = listening
    work, scratch = tmp_path.resolve() / "work", tmp_path.resolve() / "scratch"
    work.mkdir()
    scratch.mkdir()
    ports = [str(one.getsockname()[1]) for one in (proxy, other)]
    held = wall.popen([sys.executable, "-I", "-S", "-c", TRIED, *ports], [], str(scratch), [str(work)], network=True,
                      proxy=int(ports[0]), cwd=work, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
    out = held.communicate(timeout=PROGRAM_S)[0].decode()
    assert out.splitlines() == ["ok", "refused", "refused", *(["refused"] if sys.platform == "linux" else [])], out
    assert _reached(proxy) and not _reached(other)


@pytest.mark.skipif(sys.platform != "linux", reason="the seccomp filter")
def test_linux_asks_a_socket_of_its_kind_and_a_send_of_its_flags_when_held_to_the_filter():
    def compared(code: bytes) -> set[int]:
        return {k for op, _, _, k in __import__("struct").iter_unpack("HBBI", code) if op == 0x15}
    _, refused, *_ = wall.ARCHES[__import__("platform").machine()]
    held, open_ = compared(wall._filter(True, True, True)), compared(wall._filter(True, True))
    assert {*wall.INET_FAMILIES, socket.SOCK_STREAM, wall.IPPROTO_TCP} <= held
    assert {refused[name] for name in wall.FLAGS_AT} <= held - open_


class Answer(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = f"hello {self.headers['Host']}".encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@real
def test_through_posixrun_an_allowed_site_is_reached_and_a_never_allow_site_is_not(tmp_path):
    if not wall.holds_proxied():
        pytest.skip("this kernel's Landlock holds no connection")
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Answer)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    proxy = netproxy.Proxy().start()

    async def resolve(host, port):
        return ["93.184.215.14"]

    async def dial(addresses, port):
        return await asyncio.open_connection("127.0.0.1", server.server_address[1])

    proxy.resolve, proxy.dial = resolve, dial
    rows = [{"id": 1, "kind": "site", "key": "allowed.test", "decision": "allow"},
            {"id": 2, "kind": "site", "key": "closed.test", "decision": "deny"}]
    work = tmp_path.resolve() / "work"
    work.mkdir()
    (work / "get.py").write_text(
        "import urllib.request, urllib.error\n"
        "for site in ('allowed', 'closed'):\n"
        "    try:\n"
        "        print(urllib.request.urlopen(f'http://{site}.test/', timeout=10).read().decode())\n"
        "    except urllib.error.HTTPError as e:\n"
        "        print(e.code, e.headers['x-proxy-error'])\n", encoding="utf-8")
    command = f"{sys.executable} -I get.py"

    async def ran():
        with proxy.lease(command, lambda: rows) as lease:
            return await asyncio.to_thread(posixrun.run, command, str(work), bashread.read(command, str(work)),
                                           work=[str(work)], network=True, lease=lease), list(lease.refused)
    try:
        done, refused = asyncio.run(ran())
    finally:
        proxy.close()
        server.shutdown()
        server.server_close()
    assert done["out"].splitlines()[:2] == ["hello allowed.test", "403 blocked-by-denylist"], done
    assert refused == ["closed.test:80 (blocked-by-denylist)"]
