"""The network filter: a proxy on this computer's loopback, HTTP and SOCKS5 on one port, that a command held with the
network open reaches the network through (data/netproxy.json). Each connection names its lease (`Proxy.lease`) by the
sign-in in its proxy address; one without a lease is refused, and asked for it. The host is checked before anything connects, as Codex's
network proxy checks it (codex-rs/network-proxy/README.md): a Never allow site row wins; a private or loopback address
is refused unless a row allows that very address, and so is a name that finds one; an allowed site passes; Ask every
time refuses, since nobody can be asked while a command runs; any other host goes to the lease's reviewer with the host
in view, once a run, and only its yes connects (with no reviewer, the rows alone: it passes). A local connector program's
lease (`only_denials`) is refused only what a Never allow row names: it is the person's own program, which often serves
from this computer, and Windows does not hold it to the port (the owner's decision of 2026-12-09 that it reaches the
network), so its programs go through the filter only where they honour the variables. What passes goes out through the
computer's own proxy where it has one (`_upstream`), as Codex's does, which then finds the name again.

What holds a command to the port: Windows' filter with the hardening on (netguard.py, confine.PROXIED_SID), the wall's
form for it on macOS and Linux (wall.py `proxy`)."""
from __future__ import annotations

import asyncio
import base64
import binascii
import contextlib
import contextvars
import hashlib
import ipaddress
import json
import secrets
import socket
import struct
import sys
import threading
import urllib.request
from collections.abc import Awaitable, Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote, urlsplit

from mibo.safety.rules import Rules, strongest
from mibo.web.gate import decision_among
from mibo.web.sites import key_of

SETTINGS = json.loads((Path(__file__).resolve().parents[1] / "data" / "netproxy.json").read_text(encoding="utf-8"))
ERRORS = SETTINGS["errors"]
# The name half of a lease's sign-in; the token is the other.
USER = "mibo"
# RFC 1928's replies: succeeded, not allowed by the rule set, refused, command and address type not supported.
SOCKS_DONE, SOCKS_RULES, SOCKS_REFUSED, SOCKS_COMMAND, SOCKS_ADDRESS = 0, 2, 5, 7, 8
COPY_BYTES = 65536

Review = Callable[[str, int], Awaitable[bool]]


def port_for(account: str) -> int:
    """The account's port in the range: the same in the app and in the elevated helper that writes Windows' filter."""
    digest = hashlib.sha256(account.encode("utf-8")).digest()
    return SETTINGS["port_first"] + int.from_bytes(digest[:4], "big") % SETTINGS["port_count"]


def local(address: str) -> bool:
    """Not an address of the public internet: loopback, private, link-local, shared or reserved (Python's is_global)."""
    ip = ipaddress.ip_address(address.split("%")[0])
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return not ip.is_global


def _literal(host: str) -> str:
    if host == "localhost":
        return "127.0.0.1"
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        return ""


@dataclass(eq=False)
class Lease:
    """One command's or program's way through: its rows, its reviewer (run on `loop`), and the hosts it was refused."""
    label: str
    rows: Callable[[], list[dict]]
    review: Review | None = None
    loop: asyncio.AbstractEventLoop | None = None
    only_denials: bool = False
    port: int = 0
    # The caller's context, which the reviewer runs in: the turn's guard set and verdicts (guards.now, review.turn_verdicts).
    context: contextvars.Context | None = None
    token: str = field(default_factory=lambda: secrets.token_urlsafe(18))
    user: str = USER
    decided: dict = field(default_factory=dict)
    refused: list[str] = field(default_factory=list)

    def env(self) -> dict[str, str]:
        """The variables that point its programs at the proxy (Codex's README, "Point a client at it")."""
        http = f"http://{self.user}:{self.token}@127.0.0.1:{self.port}"
        socks = f"socks5h://{self.user}:{self.token}@127.0.0.1:{self.port}"
        return {**dict.fromkeys(SETTINGS["http_variables"], http), **dict.fromkeys(SETTINGS["socks_variables"], socks),
                **SETTINGS["more_variables"]}


def _refusal(why: str, host: str, signed: bool = True) -> bytes:
    """A 403 with Codex's word; a 407 that asks for the sign-in where none came (RFC 9110 15.5.8), as .NET's clients send
    theirs only when asked."""
    body = f"Mibo's network filter refused {host}: {why}\n".encode()
    status = "403 Forbidden" if signed else f"407 Proxy Authentication Required\r\nProxy-Authenticate: Basic realm=\"{USER}\""
    return (f"HTTP/1.1 {status}\r\nx-proxy-error: {why}\r\nContent-Type: text/plain\r\nContent-Length: {len(body)}\r\n"
            "Connection: close\r\n\r\n").encode() + body


def _socks_reply(code: int) -> bytes:
    return bytes([5, code, 0, 1, 0, 0, 0, 0, 0, 0])


def _host_port(target: str, default: int) -> tuple[str, int]:
    parts = urlsplit("//" + target)
    return parts.hostname or "", parts.port or default


def _upstream(secure: bool) -> tuple[str, int, list[str]] | None:
    """The HTTP proxy this app itself goes through, as Codex's proxy takes one from its environment (allow_upstream_proxy,
    codex-rs/network-proxy/src/upstream.rs: HTTPS_PROXY, then HTTP_PROXY, then ALL_PROXY, HTTP ones alone): its host, port
    and its Proxy-Authorization, if any. Read by Python's urllib, which falls back to the system's settings on Windows and macOS,
    since the programs given the filter's variables no longer read those themselves."""
    found = urllib.request.getproxies()
    url = (found.get("https") if secure else "") or found.get("http") or found.get("all")
    if not url:
        return None
    parts = urlsplit(url if "://" in url else f"http://{url}")
    if parts.scheme != "http" or not parts.hostname:
        return None
    sign_in = base64.b64encode(f"{unquote(parts.username)}:{unquote(parts.password or '')}".encode()).decode() if (
        parts.username) else ""
    return parts.hostname, parts.port or 80, [f"Proxy-Authorization: Basic {sign_in}"] if sign_in else []


def _authority(host: str, port: int) -> str:
    return f"[{host}]:{port}" if ":" in host else f"{host}:{port}"


class Proxy:
    def __init__(self, port: int = 0):
        self.wanted = port
        self.port = 0
        self.leases: dict[str, Lease] = {}
        self.lock = threading.Lock()
        self.loop: asyncio.AbstractEventLoop | None = None
        self.server: asyncio.Server | None = None

    def start(self) -> Proxy:
        """Listening, on a thread and loop of its own; OSError when it cannot."""
        ready, failed = threading.Event(), []

        def serve() -> None:
            loop = self.loop = asyncio.new_event_loop()
            try:
                self.server = loop.run_until_complete(self._listen())
            except OSError as e:
                failed.append(e)
                loop.close()
                return
            finally:
                ready.set()
            loop.run_forever()
            loop.close()

        threading.Thread(target=serve, name="mibo-netproxy", daemon=True).start()
        ready.wait()
        if failed:
            raise failed[0]
        return self

    async def _listen(self) -> asyncio.Server:
        try:
            server = await asyncio.start_server(self._client, "127.0.0.1", self.wanted, limit=SETTINGS["head_bytes"])
        except OSError:
            if not self.wanted:
                raise
            # Another program holds the account's port: Windows' filter then refuses this one, and commands connect to nothing.
            server = await asyncio.start_server(self._client, "127.0.0.1", 0, limit=SETTINGS["head_bytes"])
        self.port = server.sockets[0].getsockname()[1]
        return server

    def close(self) -> None:
        def end() -> None:
            self.server.close()
            for task in asyncio.all_tasks(self.loop):
                task.cancel()
            self.loop.call_soon(self.loop.stop)
        if self.loop and self.loop.is_running():
            self.loop.call_soon_threadsafe(end)

    @contextlib.contextmanager
    def lease(self, label: str, rows: Callable[[], list[dict]], review: Review | None = None,
              only_denials: bool = False) -> Iterator[Lease]:
        """A lease for one command or program while it runs: `review`, a coroutine of the caller's loop, judges a host no row
        names."""
        given = Lease(label, rows, review, asyncio.get_running_loop() if review else None, only_denials, self.port,
                      contextvars.copy_context() if review else None)
        with self.lock:
            self.leases[given.token] = given
        try:
            yield given
        finally:
            with self.lock:
                self.leases.pop(given.token, None)
                # A review still under way when the command ended or was stopped is not left spending.
                for asked in given.decided.values():
                    asked.cancel()

    async def resolve(self, host: str, port: int) -> list[str]:
        try:
            found = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except (OSError, UnicodeError):
            return []
        return list(dict.fromkeys(info[4][0] for info in found))

    async def reach(self, host: str, addresses: list[str], port: int,
                    secure: bool) -> tuple[tuple[asyncio.StreamReader, asyncio.StreamWriter], list[str] | None]:
        """A connection to the host, a tunnel where `secure`: through the app's own proxy where it has one (`_upstream`),
        which finds the name again, as Codex's does, with the lines a plain request then adds for it; a local address never
        goes there. Directly to the checked addresses otherwise, with None."""
        through = None if any(map(local, addresses)) else _upstream(secure)
        if through is None:
            return await self.dial(addresses, port), None
        upstream_host, upstream_port, sign_in = through
        far = await asyncio.open_connection(upstream_host, upstream_port)
        if not secure:
            return far, sign_in
        far[1].write(("\r\n".join([f"CONNECT {_authority(host, port)} HTTP/1.1", f"Host: {_authority(host, port)}", *sign_in])
                      + "\r\n\r\n").encode())
        answer = await far[0].readuntil(b"\r\n\r\n")
        if answer.split(b" ", 2)[1:2] != [b"200"]:
            far[1].close()
            raise OSError("the app's own proxy refused the tunnel")
        return far, None

    async def dial(self, addresses: list[str], port: int) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        """A connection to the first of `addresses` that answers: those checked, so a name is not looked up again."""
        last: OSError = OSError("no address")
        for address in addresses:
            try:
                return await asyncio.open_connection(address, port)
            except OSError as e:
                last = e
        raise last

    async def decide(self, host: str, port: int, lease: Lease | None) -> tuple[list[str], str]:
        """The addresses to connect to, or none and Codex's word for why."""
        host = host.strip("[]").rstrip(".").lower()
        if lease is None:
            return [], ERRORS["unknown"]
        rows, site = lease.rows(), key_of(host)
        exact = (host, f"{host}:{port}")
        decision = decision_among(rows, site, f"{site}:{port}", *exact)
        if decision == "deny":
            return self._refused(lease, host, port, ERRORS["deny"])
        literal = _literal(host)
        if lease.only_denials:
            addresses = [literal] if literal else await self.resolve(host, port)
            return (addresses, "") if addresses else self._refused(lease, host, port, ERRORS["unresolved"])
        if literal and local(literal):
            # Only a row for that very address opens a local one; a row for every site does not.
            if strongest(row["decision"] for row in rows if row["key"].lower() in exact) == "allow":
                return [literal], ""
            return self._refused(lease, host, port, ERRORS["local"])
        addresses = [literal] if literal else await self.resolve(host, port)
        if not addresses:
            return self._refused(lease, host, port, ERRORS["unresolved"])
        if any(map(local, addresses)):
            # A name that finds a local address stays closed even where a row allows it (Codex's README).
            return self._refused(lease, host, port, ERRORS["local"])
        if decision == "allow" or (not decision and lease.review is None):
            return addresses, ""
        if decision == "ask" or not await self._reviewed(host, port, lease):
            return self._refused(lease, host, port, ERRORS["ask" if decision == "ask" else "unknown"])
        return addresses, ""

    @staticmethod
    def _refused(lease: Lease, host: str, port: int, why: str) -> tuple[list[str], str]:
        lease.refused.append(f"{host}:{port} ({why})")
        return [], why

    async def _reviewed(self, host: str, port: int, lease: Lease) -> bool:
        """The reviewer's yes for the host, asked once a lease however many connections wait for it."""
        with self.lock:
            asked = lease.decided.get((host, port))
            if asked is None:
                asked = lease.decided[host, port] = lease.context.run(asyncio.run_coroutine_threadsafe,
                                                                      lease.review(host, port), lease.loop)
        try:
            return bool(await asyncio.wait_for(asyncio.shield(asyncio.wrap_future(asked)), SETTINGS["review_s"]))
        except (Exception, asyncio.CancelledError):
            # A reviewer that failed, ran past its time or was called off with its command refuses.
            return False

    def _lease_of(self, token: str) -> Lease | None:
        with self.lock:
            return self.leases.get(token)

    async def _client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            first = await reader.readexactly(1)
            if first == b"\x05":
                await self._socks(reader, writer)
            else:
                await self._http(first, reader, writer)
        except (OSError, ValueError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
            pass
        finally:
            writer.close()

    async def _http(self, first: bytes, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        head = (first + await reader.readuntil(b"\r\n\r\n")).decode("latin-1")
        line, *fields = head.split("\r\n")[:-2]
        method, target, version = line.split(" ", 2)
        lease, kept = None, []
        for one in fields:
            name, _, value = one.partition(":")
            name, value = name.strip().lower(), value.strip()
            if name == "proxy-authorization":
                scheme, _, given = value.partition(" ")
                with contextlib.suppress(binascii.Error, UnicodeDecodeError):
                    lease = self._lease_of(base64.b64decode(given).decode("utf-8").partition(":")[2]) if (
                        scheme.lower() == "basic") else None
            elif name not in ("proxy-connection", "connection", "keep-alive"):
                kept.append(one)
        connect = method.upper() == "CONNECT"
        if connect:
            host, port = _host_port(target, 443)
        else:
            parts = urlsplit(target)
            if parts.scheme != "http" or not parts.hostname:
                writer.write(b"HTTP/1.1 400 Bad Request\r\nConnection: close\r\nContent-Length: 0\r\n\r\n")
                return
            host, port = parts.hostname, parts.port or 80
            path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        addresses, why = await self.decide(host, port, lease)
        if not addresses:
            writer.write(_refusal(why, host, lease is not None))
            await writer.drain()
            return
        try:
            far, upstream = await self.reach(host, addresses, port, connect)
        except (OSError, ValueError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
            writer.write(b"HTTP/1.1 502 Bad Gateway\r\nConnection: close\r\nContent-Length: 0\r\n\r\n")
            return
        if connect:
            writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
        else:
            # The app's own proxy takes the absolute address and its sign-in; a site, the path alone.
            line = f"{method} {path if upstream is None else target} {version}"
            far[1].write(("\r\n".join([line, *kept, *(upstream or ()), "Connection: close"]) + "\r\n\r\n").encode("latin-1"))
        await self._pipe(reader, writer, *far)

    async def _socks(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        methods = await reader.readexactly((await reader.readexactly(1))[0])
        if 2 not in methods:
            # Only a sign-in (RFC 1929) names a lease.
            writer.write(b"\x05\xff")
            return
        writer.write(b"\x05\x02")
        await reader.readexactly(1)
        await reader.readexactly((await reader.readexactly(1))[0])
        lease = self._lease_of((await reader.readexactly((await reader.readexactly(1))[0])).decode("utf-8", "replace"))
        writer.write(b"\x01\x00" if lease else b"\x01\x01")
        if lease is None:
            return
        _, command, _, kind = await reader.readexactly(4)
        if kind == 1:
            host = socket.inet_ntop(socket.AF_INET, await reader.readexactly(4))
        elif kind == 4:
            host = socket.inet_ntop(socket.AF_INET6, await reader.readexactly(16))
        elif kind == 3:
            host = (await reader.readexactly((await reader.readexactly(1))[0])).decode("ascii")
        else:
            writer.write(_socks_reply(SOCKS_ADDRESS))
            return
        port = struct.unpack("!H", await reader.readexactly(2))[0]
        if command != 1:
            writer.write(_socks_reply(SOCKS_COMMAND))
            return
        addresses, _ = await self.decide(host, port, lease)
        if not addresses:
            writer.write(_socks_reply(SOCKS_RULES))
            return
        try:
            far, _ = await self.reach(host, addresses, port, True)
        except (OSError, ValueError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
            writer.write(_socks_reply(SOCKS_REFUSED))
            return
        writer.write(_socks_reply(SOCKS_DONE))
        await self._pipe(reader, writer, *far)

    @staticmethod
    async def _pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter, far_reader: asyncio.StreamReader,
                    far_writer: asyncio.StreamWriter) -> None:
        async def copy(source: asyncio.StreamReader, sink: asyncio.StreamWriter) -> None:
            with contextlib.suppress(OSError):
                while data := await source.read(COPY_BYTES):
                    sink.write(data)
                    await sink.drain()
                # One side done sending: the other may still answer.
                if sink.can_write_eof():
                    sink.write_eof()
        try:
            await asyncio.gather(copy(reader, far_writer), copy(far_reader, writer))
        finally:
            far_writer.close()


_APP: list[Proxy] = []
_STARTING = threading.Lock()


def app() -> Proxy:
    """The app's own, started at the first call: on Windows on the account's port, which its filter names; elsewhere on one
    the system picks, which the wall names for each command."""
    with _STARTING:
        if not _APP:
            if sys.platform == "win32":
                from mibo.shell import netguard  # noqa: PLC0415 platform
                port = port_for(netguard.own_sid())
            else:
                port = 0
            _APP.append(Proxy(port).start())
        return _APP[0]


def site_rows(desktop) -> Callable[[], list[dict]]:
    """The person's site rows, read anew at each connection (safety/rules.py keeps them while the file is unchanged)."""
    table = Rules(Path(desktop))
    return lambda: table.rows("site")
