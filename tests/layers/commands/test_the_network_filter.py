"""The network filter (shell/netproxy.py): a command given a lease reaches the network through a proxy on loopback that
checks each host against the person's site rows, as Codex's network proxy does. An allowed site passes, a Never allow
site is refused and wins over every other row, a host no row names is put to the reviewer once with the host in view, and
a private address is refused unless a row names that very address. A stand-in server on loopback plays every site: the
proxy finds each name where the test says and connects to the stand-in, so nothing leaves this computer."""
from __future__ import annotations

import asyncio
import base64
import contextlib
import http.client
import http.server
import json
import socket
import socketserver
import struct
import subprocess
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
from types import SimpleNamespace

import pytest
from harness.folders import granted
from harness.model import call, say, text

from mibo import guards
from mibo.safety.rules import Rules
from mibo.shell import netproxy, panel, read, wall, winfit

# Where each name is found; the stand-in answers for all of them.
FOUND = {"allowed.test": ["93.184.215.14"], "closed.test": ["93.184.215.15"], "unknown.test": ["93.184.215.16"],
         "inside.test": ["10.0.0.5"], "www.allowed.test": ["93.184.215.17"]}


class Answer(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = f"hello {self.headers['Host']} {self.path}".encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def standin():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Answer)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_address[1]
    server.shutdown()
    server.server_close()


@pytest.fixture
def proxy(standin, monkeypatch):
    # No proxy of this computer's own in between unless a test names one (`netproxy._upstream`).
    monkeypatch.setattr(urllib.request, "getproxies", dict)
    made = netproxy.Proxy().start()
    dialed = []

    async def resolve(host, port):
        return FOUND.get(host, [])

    async def dial(addresses, port):
        dialed.append((addresses[0], port))
        return await asyncio.open_connection("127.0.0.1", standin)

    made.resolve, made.dial = resolve, dial
    made.dialed = dialed
    yield made
    made.close()


class Held:
    """A lease held on the test's own loop, in a thread of its own, as the app holds one on its loop while a command runs."""

    def __init__(self, proxy, rows, review=None):
        self.asked = []
        self.ready = threading.Event()
        self.done = threading.Event()
        self.review = review

        async def judged(host, port):
            self.asked.append((host, port))
            return self.review(host, port)

        async def hold():
            with proxy.lease("a command", lambda: rows, judged if review else None) as self.lease:
                self.ready.set()
                await asyncio.to_thread(self.done.wait)

        self.thread = threading.Thread(target=lambda: asyncio.run(hold()), daemon=True)
        self.thread.start()
        self.ready.wait(10)

    def close(self):
        self.done.set()
        self.thread.join(10)


def _get(lease, url):
    """A request through the proxy with the lease's sign-in, as any HTTP client sends one: the status, the body and Codex's
    word for a refusal. Written out, as a client may go around a proxy for a local address by itself."""
    sign_in = base64.b64encode(f"mibo:{lease.token}".encode()).decode()
    with socket.create_connection(("127.0.0.1", lease.port), timeout=10) as sock:
        sock.sendall(f"GET {url} HTTP/1.1\r\nHost: {urllib.parse.urlsplit(url).netloc}\r\nProxy-Authorization: Basic {sign_in}\r\n"
                     "Proxy-Connection: keep-alive\r\n\r\n".encode())
        answer = http.client.HTTPResponse(sock)
        answer.begin()
        return answer.status, answer.read().decode(), answer.getheader("x-proxy-error", "")


def _row(key, decision):
    return {"id": 1, "kind": "site", "key": key, "decision": decision}


def test_an_allowed_site_passes_and_a_never_allow_site_is_refused(proxy):
    held = Held(proxy, [_row("allowed.test", "allow"), _row("closed.test", "deny")])
    try:
        assert _get(held.lease, "http://allowed.test/page?q=1") == (200, "hello allowed.test /page?q=1", "")
        # A row for a site covers its hosts.
        assert _get(held.lease, "http://www.allowed.test/")[0] == 200
        status, body, why = _get(held.lease, "http://closed.test/")
        assert (status, why) == (403, "blocked-by-denylist") and "closed.test" in body
        assert "93.184.215.15" not in {address for address, _ in proxy.dialed}
        assert held.lease.refused == ["closed.test:80 (blocked-by-denylist)"]
    finally:
        held.close()


def test_never_allow_wins_over_a_row_for_every_site_and_over_the_reviewer(proxy):
    held = Held(proxy, [_row("*", "allow"), _row("closed.test", "deny")], review=lambda host, port: True)
    try:
        assert _get(held.lease, "http://unknown.test/")[0] == 200
        assert _get(held.lease, "http://closed.test/")[2] == "blocked-by-denylist"
        assert held.asked == []
    finally:
        held.close()


def test_a_host_no_row_names_goes_to_the_reviewer_once_and_only_its_yes_connects(proxy):
    held = Held(proxy, [], review=lambda host, port: host == "unknown.test")
    try:
        assert _get(held.lease, "http://unknown.test/one")[0] == 200
        assert _get(held.lease, "http://unknown.test/two")[0] == 200
        assert _get(held.lease, "http://allowed.test/")[:3:2] == (403, "blocked-by-allowlist")
        assert held.asked == [("unknown.test", 80), ("allowed.test", 80)]
    finally:
        held.close()


def test_ask_every_time_refuses_as_nobody_can_be_asked_while_a_command_runs(proxy):
    held = Held(proxy, [_row("allowed.test", "ask")], review=lambda host, port: True)
    try:
        assert _get(held.lease, "http://allowed.test/")[:3:2] == (403, "blocked-by-policy")
        assert held.asked == []
    finally:
        held.close()


def test_a_private_address_is_refused_unless_a_row_names_that_very_address(proxy):
    rows = [_row("inside.test", "allow"), _row("*", "allow")]
    held = Held(proxy, rows, review=lambda host, port: True)
    try:
        # A name that finds a private address stays closed even where a row allows it, and so does a literal one.
        assert _get(held.lease, "http://inside.test/")[:3:2] == (403, "blocked-by-policy")
        assert _get(held.lease, "http://127.0.0.1:8000/")[:3:2] == (403, "blocked-by-policy")
        assert _get(held.lease, "http://localhost/")[:3:2] == (403, "blocked-by-policy")
        rows.append(_row("127.0.0.1:8000", "allow"))
        assert _get(held.lease, "http://127.0.0.1:8000/")[0] == 200
        assert held.asked == []
    finally:
        held.close()


def test_a_local_connector_program_s_lease_is_refused_only_what_never_allow_names(proxy):
    async def held():
        with proxy.lease("npx notes-server", lambda: [_row("closed.test", "deny")], only_denials=True) as lease:
            return [await asyncio.to_thread(_get, lease, url) for url in
                    ("http://closed.test/", "http://unknown.test/", "http://inside.test/")]
    closed, unknown, inside = asyncio.run(held())
    assert closed[:3:2] == (403, "blocked-by-denylist")
    # Its own program often serves from this computer or the person's network, and no reviewer is asked.
    assert unknown[0] == 200 and inside[0] == 200


def test_a_connection_without_a_lease_reaches_nothing_and_is_asked_for_the_sign_in(proxy):
    held = Held(proxy, [_row("*", "allow")])
    try:
        with socket.create_connection(("127.0.0.1", proxy.port), timeout=10) as sock:
            sock.sendall(b"GET http://allowed.test/ HTTP/1.1\r\nHost: allowed.test\r\n\r\n")
            answer = http.client.HTTPResponse(sock)
            answer.begin()
        assert (answer.status, answer.getheader("x-proxy-error")) == (407, "blocked-by-allowlist")
        assert answer.getheader("Proxy-Authenticate") == 'Basic realm="mibo"'
        assert proxy.dialed == []
    finally:
        held.close()


def test_a_client_that_signs_in_only_when_asked_gets_through(proxy, monkeypatch):
    # As .NET's clients do, Windows PowerShell's Invoke-WebRequest among them; the system's own list of hosts to go around a
    # proxy for is not read.
    monkeypatch.setattr(urllib.request, "proxy_bypass", lambda host: False)
    held = Held(proxy, [_row("allowed.test", "allow")])
    try:
        keys = urllib.request.HTTPPasswordMgrWithDefaultRealm()
        keys.add_password(None, f"127.0.0.1:{held.lease.port}", "mibo", held.lease.token)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({"http": f"http://127.0.0.1:{held.lease.port}"}),
                                             urllib.request.ProxyBasicAuthHandler(keys))
        assert opener.open("http://allowed.test/asked", timeout=10).read() == b"hello allowed.test /asked"
    finally:
        held.close()


def test_a_review_under_way_is_called_off_when_its_command_ends(proxy):
    seen = {}

    async def main():
        started = asyncio.Event()

        async def review(host, port):
            started.set()
            try:
                await asyncio.sleep(3600)
            except asyncio.CancelledError:
                seen["called_off"] = True
                raise
        with proxy.lease("a command", list, review) as lease:
            asking = asyncio.create_task(asyncio.to_thread(_get, lease, "http://unknown.test/"))
            await started.wait()
        seen["answer"] = await asyncio.wait_for(asking, 10)
    asyncio.run(main())
    assert seen["called_off"] and seen["answer"][:3:2] == (403, "blocked-by-allowlist")


def test_the_reviewer_judges_in_the_command_s_own_context(proxy):
    async def main():
        # The turn's guard set, as the agent's round sets it (guards.ROUND): the review reads it, not the proxy's default.
        guards.ROUND.set(guards.LEAN)

        async def review(host, port):
            return guards.now() == guards.LEAN
        with proxy.lease("a command", list, review) as lease:
            return await asyncio.to_thread(_get, lease, "http://unknown.test/")
    assert asyncio.run(main())[0] == 200


class Upstream(socketserver.StreamRequestHandler):
    """The computer's own proxy: keeps each head it was sent and answers for every site itself, inside a tunnel too."""

    def _head(self) -> str:
        lines = []
        while (line := self.rfile.readline()) not in (b"\r\n", b""):
            lines.append(line.decode("latin-1").rstrip("\r\n"))
        return "\n".join(lines)

    def handle(self):
        head = self._head()
        self.server.heads.append(head)
        if head.startswith("CONNECT "):
            self.wfile.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
            self.server.heads.append(self._head())
        self.wfile.write(b"HTTP/1.1 200 OK\r\nContent-Length: 8\r\nConnection: close\r\n\r\nupstream")


@pytest.fixture
def upstream(monkeypatch):
    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Upstream)
    server.heads = []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    address = f"http://me%40work:pa%3Ass@127.0.0.1:{server.server_address[1]}"
    monkeypatch.setattr(urllib.request, "getproxies", lambda: {"http": address, "https": address})
    yield server.heads
    server.shutdown()
    server.server_close()


def test_the_filter_goes_through_the_computer_s_own_proxy_as_codex_s_does(proxy, upstream, standin):
    held = Held(proxy, [_row("allowed.test", "allow"), _row("closed.test", "deny"), _row(f"127.0.0.1:{standin}", "allow")])
    own = "Proxy-Authorization: Basic " + base64.b64encode(b"me@work:pa:ss").decode()
    try:
        assert _get(held.lease, "http://allowed.test/page?q=1")[:2] == (200, "upstream")
        said, back = _tunnel(held.lease, "allowed.test:443")
        assert said.startswith("HTTP/1.1 200") and back.endswith("upstream")
        # A refused site reaches nothing, and an allowed local address goes straight to it.
        assert _get(held.lease, "http://closed.test/")[2] == "blocked-by-denylist"
        assert _get(held.lease, f"http://127.0.0.1:{standin}/")[:2] == (200, f"hello 127.0.0.1:{standin} /")
    finally:
        held.close()
    plain, tunnel, inside = upstream
    # Its own sign-in goes, the lease's does not, and the name goes as the command gave it, as Codex's proxy sends it.
    assert plain.startswith("GET http://allowed.test/page?q=1 HTTP/1.1\n") and own in plain and held.lease.token not in plain
    assert tunnel.startswith("CONNECT allowed.test:443 HTTP/1.1\n") and own in tunnel
    assert inside.startswith("GET /inside HTTP/1.1")
    assert proxy.dialed == [("127.0.0.1", standin)]


def _tunnel(lease, target):
    """A CONNECT through the proxy, then a request inside it: the proxy's answer and what came back through the tunnel."""
    with socket.create_connection(("127.0.0.1", lease.port), timeout=10) as sock:
        sign_in = base64.b64encode(f"mibo:{lease.token}".encode()).decode()
        sock.sendall(f"CONNECT {target} HTTP/1.1\r\nHost: {target}\r\nProxy-Authorization: Basic {sign_in}\r\n\r\n".encode())
        said = sock.recv(4096).decode()
        if " 200 " not in said.split("\r\n")[0]:
            return said, ""
        sock.sendall(b"GET /inside HTTP/1.1\r\nHost: tunnelled\r\nConnection: close\r\n\r\n")
        back = b""
        while chunk := sock.recv(4096):
            back += chunk
        return said, back.decode()


def test_a_tunnel_is_checked_as_a_request_is(proxy):
    held = Held(proxy, [_row("allowed.test", "allow"), _row("closed.test", "deny")])
    try:
        said, back = _tunnel(held.lease, "allowed.test:443")
        assert said.startswith("HTTP/1.1 200") and back.endswith("hello tunnelled /inside")
        said, back = _tunnel(held.lease, "closed.test:443")
        assert said.startswith("HTTP/1.1 403") and "x-proxy-error: blocked-by-denylist" in said and back == ""
    finally:
        held.close()


def _socks(lease, host, port, token=None):
    """A SOCKS5 CONNECT by name with the lease's sign-in (RFC 1928, RFC 1929): the reply's code, or the sign-in's refusal."""
    with socket.create_connection(("127.0.0.1", lease.port), timeout=10) as sock:
        sock.sendall(b"\x05\x01\x02")
        assert sock.recv(2) == b"\x05\x02"
        user, secret = b"mibo", (token or lease.token).encode()
        sock.sendall(bytes([1, len(user)]) + user + bytes([len(secret)]) + secret)
        if sock.recv(2) != b"\x01\x00":
            return "refused sign-in"
        name = host.encode()
        sock.sendall(b"\x05\x01\x00\x03" + bytes([len(name)]) + name + struct.pack("!H", port))
        return sock.recv(10)[1]


def test_socks_is_held_to_the_same_rows(proxy):
    held = Held(proxy, [_row("allowed.test", "allow"), _row("closed.test", "deny")])
    try:
        assert _socks(held.lease, "allowed.test", 443) == netproxy.SOCKS_DONE
        assert _socks(held.lease, "closed.test", 443) == netproxy.SOCKS_RULES
        assert _socks(held.lease, "inside.test", 443) == netproxy.SOCKS_RULES
        assert _socks(held.lease, "allowed.test", 443, token="guessed") == "refused sign-in"
    finally:
        held.close()


def test_the_rows_are_the_ones_the_browser_reads(proxy, tmp_path):
    table = Rules(tmp_path)
    table.put({"kind": "site", "key": "closed.test", "decision": "deny", "by": "settings"})
    held = Held(proxy, [])
    held.lease.rows = netproxy.site_rows(tmp_path)
    try:
        assert _get(held.lease, "http://closed.test/")[2] == "blocked-by-denylist"
        table.put({"kind": "site", "key": "allowed.test", "decision": "allow", "by": "settings"})
        assert _get(held.lease, "http://allowed.test/")[0] == 200
    finally:
        held.close()


def test_a_program_started_with_the_lease_s_variables_goes_through_it(proxy):
    held = Held(proxy, [_row("allowed.test", "allow"), _row("closed.test", "deny")])
    code = ("import urllib.request, urllib.error\n"
            "for site in ('allowed', 'closed'):\n"
            "    try:\n"
            "        print(urllib.request.urlopen(f'http://{site}.test/', timeout=10).read().decode())\n"
            "    except urllib.error.HTTPError as e:\n"
            "        print(e.code, e.headers['x-proxy-error'])\n")
    try:
        env = {k: v for k, v in __import__("os").environ.items() if k.upper() in ("SYSTEMROOT", "PATH", "TEMP", "TMP")}
        done = subprocess.run([sys.executable, "-c", code], env={**env, **held.lease.env()}, capture_output=True, text=True,
                              timeout=60)
        assert done.stdout.split("\n")[:2] == ["hello allowed.test /", "403 blocked-by-denylist"], done
    finally:
        held.close()


def test_each_account_has_its_own_port_in_the_range():
    first, count = netproxy.SETTINGS["port_first"], netproxy.SETTINGS["port_count"]
    ports = {netproxy.port_for(f"S-1-5-21-1-2-3-{n}") for n in range(1000, 1040)}
    assert all(first <= port < first + count for port in ports) and len(ports) > 1
    assert netproxy.port_for("S-1-5-21-1-2-3-1000") == netproxy.port_for("S-1-5-21-1-2-3-1000")


GET = ("import urllib.request, urllib.error\n"
       "for site in ('allowed', 'closed'):\n"
       "    try:\n"
       "        print(urllib.request.urlopen(f'http://{site}.test/', timeout=10).read().decode())\n"
       "    except urllib.error.HTTPError as e:\n"
       "        print(e.code, e.headers['x-proxy-error'])\n")


# Windows PowerShell's own cmdlet, which reads .NET's default proxy and no variable.
# The stand-in names no type, so the answer comes as bytes.
IWR = ("foreach ($site in 'allowed', 'closed') { try { "
       "-join [char[]](Invoke-WebRequest -UseBasicParsing \"http://$site.test/\").Content } "
       "catch { [int]$_.Exception.Response.StatusCode } }")


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' confined PowerShell")
@pytest.mark.parametrize("client", ["python", "powershell"])
def test_a_command_online_on_windows_is_given_the_lease_and_its_own_token(proxy, tmp_path, client):
    from mibo.shell import run as running
    work, home = tmp_path / "work", tmp_path / "home"
    work.mkdir()
    home.mkdir()
    (work / "get.py").write_text(GET, encoding="utf-8")
    command = f"& '{sys.executable}' -I get.py" if client == "python" else IWR

    async def ran():
        with proxy.lease(command, lambda: [_row("allowed.test", "allow"), _row("closed.test", "deny")]) as lease:
            return await asyncio.to_thread(running.run, command, str(work), tier="change", online=True, home=home,
                                           limit_s=60, lease=lease)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(running, "SPARE", running.Spare())
        try:
            done = asyncio.run(ran())
        finally:
            running.SPARE.close()
    assert done["out"].splitlines()[:2] == ["hello allowed.test /", "403 blocked-by-denylist" if client == "python" else "403"], done


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' filter holds a command to the port")
def test_git_s_connections_on_windows_are_not_held_to_the_filter(tmp_path):
    # SSH goes by no proxy: a pull would fail at the port as a push would.
    shell = SimpleNamespace(desktop=tmp_path, mode=lambda: "off")

    def leased(command: str) -> bool:
        context = {"read": read.read(command, str(tmp_path)), "tier": "change", "online": True, "cwd": str(tmp_path)}
        return not isinstance(panel.Shell._filter(shell, command, context), contextlib.nullcontext)
    assert [leased(command) for command in ("git pull origin main", "git clone git@github.com:a/b.git", "git push",
                                            "curl -s https://example.com -o page.html")] == [False, False, False, True]


GO = text(json.dumps({"does": "the step", "costly": "", **dict.fromkeys(("kind_asked", "target_named", "text_given",
                                                                        "nothing_added"), True),
                      "decision": "go", "reason": "stand-in"}))


@pytest.fixture
def through(monkeypatch):
    """A system that holds commands, whose command asks the app's filter for each of `hosts` as it runs, on port 443: the
    lease each run was given and what the filter answered."""
    seen = SimpleNamespace(hosts=[], got=[], leases=[])
    app_filter = netproxy.app()

    async def resolve(host, port):
        return ["93.184.215.14"]

    def run(command: str, cwd: str, **more) -> dict:
        seen.leases.append(more.get("lease"))
        seen.got += [asyncio.run(app_filter.decide(host, 443, more.get("lease"))) for host in seen.hosts]
        return {"code": 0, "out": "", "err": "", "seconds": 0.1, "timed_out": False, "stopped": False, "unready": False,
                "recycled": [], "unbinned": []}
    monkeypatch.setattr(app_filter, "resolve", resolve)
    monkeypatch.setattr(wall, "holds_work", lambda: True)
    monkeypatch.setattr(wall, "holds_online", lambda: True)
    monkeypatch.setattr(winfit, "fits", lambda *_: True)
    monkeypatch.setattr(panel.running, "run", run)
    return seen


def test_a_command_that_reaches_the_network_goes_through_the_filter_and_the_reviewer_judges_a_host_no_row_names(
        app, turn, tmp_path, through):
    folder = tmp_path / "notes"
    folder.mkdir()
    place = granted(app, folder)
    Rules(app.workspace.desktop).put({"kind": "site", "key": "closed.example", "decision": "deny", "by": "settings"})
    through.hosts = ["files.example", "closed.example"]
    app.model.script(*[GO] * 6, purpose="reviewer")
    done = turn("Fetch my notes from files.example",
                call("use_computer", command="curl -s https://files.example/notes.txt -o notes.txt", folder=str(place)),
                say("Done."), cards="yes")
    (lease,) = through.leases
    assert lease is not None and lease.review is not None
    assert [(bool(addresses), why) for addresses, why in through.got] == [(True, ""), (False, "blocked-by-denylist")]
    pending = [json.loads(one["messages"][-1]["content"]) for one in done.asked("reviewer")]
    assert [one["host"] for one in pending if "which no site rule" in " ".join(one.get("effects", []))] == ["files.example"]
    told = done.result_of(done.calls()[0]["id"])
    assert "closed.example:443 (blocked-by-denylist)" in told and "Do not try to reach them another way" in told
