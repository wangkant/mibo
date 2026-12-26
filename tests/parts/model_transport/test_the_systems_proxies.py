"""The system's proxies (mibo/store/proxies.py): a SOCKS one set in the environment, by GNOME, in Windows' settings or in
macOS' carries the test of a model, the messages, the exchange of a sign-in's code and the readers of public sources
alike; none has a say in a model on this computer, and one turned on or off while the app runs is followed."""
from __future__ import annotations

import asyncio
import json
import socket
import socketserver
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from mibo.config import openrouter_signin as osr
from mibo.config import setup_wizard as sw
from mibo.model import chatgpt, transport
from mibo.store import proxies, situation

URL = "http://api.example.test/v1/chat/completions"
ANSWER = {"id": "x", "object": "chat.completion", "created": 1, "model": "m", "key": "sk-or-standin", "access_token": "standin", "choices": [
    {"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": "ok"}}]}


class _Service(BaseHTTPRequestHandler):
    def log_message(self, *args) -> None:
        pass

    def _send(self) -> None:
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        raw = json.dumps(ANSWER).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    do_GET = do_POST = _send


class _Socks5(socketserver.StreamRequestHandler):
    """RFC 1928 with no authentication: every address asked for is noted and leads to the service."""

    def handle(self) -> None:
        version, methods = self.rfile.read(2)
        self.rfile.read(methods)
        assert version == 5
        self.wfile.write(b"\x05\x00")
        kind = self.rfile.read(4)[3]
        # A name (3), or the four bytes of an address.
        host = self.rfile.read(self.rfile.read(1)[0]).decode() if kind == 3 else socket.inet_ntoa(self.rfile.read(4))
        self.rfile.read(2)
        self.server.asked.append(host)
        self.wfile.write(b"\x05\x00\x00\x01" + bytes(6))
        with socket.create_connection(self.server.leads_to) as there:
            back = threading.Thread(target=self._carry, args=(there, self.connection), daemon=True)
            back.start()
            self._carry(self.connection, there)
            back.join(5)

    @staticmethod
    def _carry(one: socket.socket, other: socket.socket) -> None:
        try:
            while data := one.recv(65536):
                other.sendall(data)
            other.shutdown(socket.SHUT_WR)
        except OSError:
            pass


@pytest.fixture
def service():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Service)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def socks(service, monkeypatch):
    """A SOCKS 5 proxy on this computer that leads to `service`; no proxy is set yet."""
    monkeypatch.delenv("NO_PROXY")

    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), _Socks5)
    server.daemon_threads, server.asked, server.leads_to = True, [], service.server_address
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def _set(monkeypatch, how: str, port: int) -> None:
    at = f"127.0.0.1:{port}"
    if how == "Windows' settings":
        # urllib.request.getproxies_registry for "socks=127.0.0.1:1080".
        found = {"socks": f"socks://{at}", "http": f"socks4://{at}", "https": f"socks4://{at}"}
    elif how == "macOS' settings":
        found = {"socks": f"socks://{at}"}
    else:
        monkeypatch.setenv("ALL_PROXY", ("socks://" if how == "GNOME" else "socks5://") + at)
        return
    monkeypatch.setattr(urllib.request, "getproxies", lambda: dict(found))


async def _message(url: str = URL) -> str:
    done = await transport.client(url, "k").chat.completions.create(model="m", messages=[{"role": "user", "content": "hi"}])
    return done.choices[0].message.content


@pytest.mark.parametrize("how", ["a terminal", "GNOME", "Windows' settings", "macOS' settings"])
def test_a_socks_proxy_carries_the_test_the_messages_and_the_sign_ins(socks, monkeypatch, tmp_path, how):
    _set(monkeypatch, how, socks.server_address[1])
    assert sw.probe_key("http://api.example.test/v1", "k", "m", timeout=10).ok
    assert asyncio.run(_message()) == "ok"
    monkeypatch.setattr(osr, "KEYS_URL", "http://keys.example.test/api/v1/auth/keys")
    assert osr.exchange("code", osr.new_verifier()) == "sk-or-standin"
    monkeypatch.setattr(chatgpt, "TOKEN_URL", "http://auth.example.test/oauth/token")
    assert chatgpt._renewed("client", "refresh")["access_token"] == "standin"

    async def read() -> int:
        async with httpx.AsyncClient(**situation.client_options(tmp_path)) as http:
            return (await http.get("http://news.example.test/")).status_code
    assert asyncio.run(read()) == 200
    assert socks.asked == ["api.example.test", "api.example.test", "keys.example.test", "auth.example.test",
                           "news.example.test"]


def test_a_model_on_this_computer_is_asked_past_every_proxy(service, socks, monkeypatch):
    for name in ("HTTP_PROXY", "ALL_PROXY"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")
    url = f"http://127.0.0.1:{service.server_address[1]}/v1/chat/completions"
    assert asyncio.run(_message(url)) == "ok" and sw.probe_key(url, "k", "m", timeout=10).ok


def test_a_proxy_turned_on_or_off_while_the_app_runs_is_followed(socks, monkeypatch):
    async def switched() -> list:
        off = transport.client(URL, "k")
        _set(monkeypatch, "a terminal", socks.server_address[1])
        on = transport.client(URL, "k")
        assert await _message() == "ok" and transport.client(URL, "k") is on
        monkeypatch.delenv("ALL_PROXY")
        return [on is off, transport.client(URL, "k") is off]
    assert asyncio.run(switched()) == [False, True]


def test_a_proxy_is_named_as_the_clients_read_it(monkeypatch):
    monkeypatch.setattr(urllib.request, "getproxies", lambda: {"https": "http://p:1", "all": "socks5h://q:2", "no": "localhost"})
    assert proxies.found() == {"https": "http://p:1", "all": "socks5h://q:2", "no": "localhost"}
    # A SOCKS one beside others, as macOS gives it, stands for what has none of its own; one with no scheme is not known.
    monkeypatch.setattr(urllib.request, "getproxies", lambda: {"https": "http://p:1", "socks": "socks://q:2"})
    assert proxies.found()["all"] == "socks5://q:2"
    monkeypatch.setattr(urllib.request, "getproxies", lambda: {"socks": "q:2"})
    assert "all" not in proxies.found()
