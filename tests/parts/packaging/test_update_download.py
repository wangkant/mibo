"""The update's download (mibo/updates.py): it goes on from where a broken connection left it, takes the system's proxy
as the app's other requests do, says what this computer refused rather than blaming the network, and waits for a reply
under way before the installer starts, and stays open while it unpacks the new version until it asks the app to close."""
from __future__ import annotations

import asyncio
import errno
import re
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest
from harness.releases import API_HOST, FILE_HOST, INSTALLER, Releases
from harness.wait import until

from mibo import updates
from mibo.web import ingestion

NEW = "99.0.0"


class Breaking:
    """A release's host whose file breaks off after each count of `cuts`, and that sends the rest of it on a request for
    a range, unless `whole`. `asked`: the Range of every request for the file."""

    def __init__(self) -> None:
        self.written: dict[str, tuple] = {}
        self.cuts: list[int] = []
        self.asked: list[str] = []
        self.whole = False
        site = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format, *args) -> None:
                pass

            def do_GET(self) -> None:
                data, status, headers = site.written[self.path]
                start, cut = 0, None
                if self.path.startswith("/github-production-release-asset/"):
                    asked = self.headers.get("Range") or ""
                    site.asked.append(asked)
                    cut = site.cuts.pop(0) if site.cuts else None
                    if asked and not site.whole:
                        start, status = int(re.fullmatch(r"bytes=(\d+)-", asked)[1]), 206
                        headers = {**headers, "Content-Range": f"bytes {start}-{len(data) - 1}/{len(data)}"}
                self.send_response(status)
                self.send_header("Content-Length", str(len(data) - start))
                for name, value in headers.items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(data[start:] if cut is None else data[start:start + cut])
                self.close_connection = True

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def put(self, path: str, body: str | bytes, kind: str, *, status: int = 200, headers: dict | None = None) -> None:
        self.written[path] = (body.encode() if isinstance(body, str) else body, status, dict(headers or {}))


@pytest.fixture
def host():
    made = Breaking()
    yield made
    made.server.shutdown()
    made.server.server_close()


@pytest.fixture
def releases(monkeypatch, host, web, tmp_path):
    monkeypatch.setattr(updates, "way", lambda: "installer")
    monkeypatch.setattr(updates, "_room", lambda home, size, how: 500)
    made = Releases(monkeypatch, host, web)
    made.name = made.publish(NEW)
    made.found(tmp_path, NEW)
    yield made
    updates._jobs.clear()


def _update(home, waits=dict) -> dict:
    updates.start(home, leave=lambda: None, waits=waits)
    until(lambda: updates.job(home)["state"] not in ("downloading", "verifying"))
    return updates.job(home)


def _files(home) -> list[str]:
    folder = home / "runtime" / "updates"
    return sorted(path.name for path in folder.iterdir() if path.name != "state.json") if folder.is_dir() else []


@pytest.mark.parametrize("whole, asked", [(False, ["", "bytes=5000-", "bytes=8000-"]),
                                          (True, ["", "bytes=5000-", "bytes=3000-"])])
def test_a_download_goes_on_from_where_its_connection_broke(releases, host, tmp_path, whole, asked):
    host.cuts, host.whole = [5000, 3000], whole
    assert _update(tmp_path)["state"] == "installing"
    assert host.asked == asked
    assert (tmp_path / "runtime" / "updates" / releases.name).read_bytes() == INSTALLER


def test_a_connection_that_brings_nothing_more_is_given_up_and_nothing_is_left(releases, host, tmp_path):
    host.cuts = [5000] + [0] * 20
    assert _update(tmp_path)["error"] == "update_unreachable"
    assert len(host.asked) == 1 + len(updates.AGAIN_S)
    assert releases.launched == [] and _files(tmp_path) == []


@pytest.mark.parametrize("away, state, error", [(2, "installing", ""), (99, "failed", "update_unreachable")])
def test_a_network_that_is_away_is_waited_for_and_not_called_a_wrong_address(releases, host, tmp_path, monkeypatch,
                                                                            away, state, error):
    """Behind a network that went away no name is found, which is not a name with an address inside this network."""
    real, failed = socket.getaddrinfo, []

    def lookup(name, *rest, **named):
        if host.asked and len(failed) < away:
            failed.append(name)
            raise socket.gaierror(socket.EAI_NONAME, "no such name")
        return real(name, *rest, **named)

    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    host.cuts = [5000]
    job = _update(tmp_path)
    assert (job["state"], job["error"]) == (state, error)
    assert len(failed) == min(away, len(updates.AGAIN_S)), "each try asks for the name again"


def test_a_disk_that_fills_up_and_a_file_taken_away_are_not_called_the_network(releases, tmp_path, monkeypatch):
    async def full(ways, version, name, size, out, seen):
        out.write(b"part")
        raise OSError(errno.ENOSPC, "No space left on device")

    with monkeypatch.context() as patch:
        patch.setattr(updates, "_fetch_on", full)
        job = _update(tmp_path)
    assert (job["error"], job["need"]) == ("update_no_room", 500) and _files(tmp_path) == []

    def taken(path):
        raise FileNotFoundError(errno.ENOENT, "gone", str(path))

    monkeypatch.setattr(updates, "_sha256_of", taken)
    assert _update(tmp_path)["error"] == "update_blocked"
    assert releases.launched == [] and _files(tmp_path) == []


def test_the_installer_waits_for_a_reply_closing_would_cut_off(releases, tmp_path, monkeypatch):
    monkeypatch.setattr(updates, "IDLE_EVERY_S", 0.01)
    waiting = [True]
    assert _update(tmp_path, waits=lambda: waiting[0])["state"] == "waiting"
    assert releases.launched == [] and not updates._state(tmp_path).get("pending")
    waiting[0] = False
    until(lambda: updates.job(tmp_path)["state"] == "installing")
    assert len(releases.launched) == 1 and "/STAYCLOSED" not in releases.launched[0]


def test_an_installer_that_waited_runs_as_the_person_quits_and_leaves_the_app_closed(releases, tmp_path, monkeypatch):
    monkeypatch.setattr(updates, "IDLE_EVERY_S", 0.01)
    monkeypatch.setattr(updates, "_shutting_down", lambda: closing[0])
    waiting, closing = [True], [True]
    assert _update(tmp_path, waits=lambda: waiting[0])["state"] == "waiting"
    # The computer shutting down would cut it off.
    updates.at_quit(tmp_path)
    assert releases.launched == []
    closing[0] = False
    updates.at_quit(tmp_path)
    (command,) = releases.launched
    assert "/STAYCLOSED=1" in command and "/WAITPID=" in command and updates._state(tmp_path)["pending"]["version"] == NEW
    # The run that waited starts nothing more, and a quit with nothing waiting runs nothing.
    waiting[0] = False
    time.sleep(0.1)
    updates.at_quit(tmp_path)
    assert len(releases.launched) == 1


def test_the_app_stays_open_while_its_installer_unpacks_and_a_reply_begun_meanwhile_holds_its_close(releases, tmp_path,
                                                                                                    monkeypatch):
    """Closed for the whole install, the app left nothing up while the new version was unpacked (2026-12-28: "是更新完以后当前
    关闭了然后重启的这段时间很慢"): it closes when the installer asks, once the files are there (mibo.iss SwapIn)."""
    monkeypatch.setattr(updates, "IDLE_EVERY_S", 0.01)
    left, replying = [], [False]
    updates.start(tmp_path, leave=lambda: left.append(True), waits=lambda: replying[0])
    until(lambda: updates.job(tmp_path)["state"] == "installing")
    assert "/WAITPID=" not in releases.launched[0] and left == []
    assert not updates.finishing(tmp_path), "asked with no reply under way, it closes at once"
    replying[0] = True
    assert updates.finishing(tmp_path) and updates.finishing(tmp_path)
    time.sleep(0.1)
    assert left == [], "a reply begun while the files were unpacked is not cut off"
    replying[0] = False
    until(lambda: left == [True])
    assert updates.finishing(tmp_path)
    time.sleep(0.1)
    assert left == [True], "closed once"


def test_an_installer_that_ends_with_the_app_open_installed_nothing_and_it_is_said_why(releases, tmp_path, monkeypatch):
    monkeypatch.setattr(updates, "IDLE_EVERY_S", 0.01)
    left, replying = [], [False]
    updates.start(tmp_path, leave=lambda: left.append(True), waits=lambda: replying[0])
    until(lambda: updates.job(tmp_path)["state"] == "installing")
    replying[0] = True
    assert updates.finishing(tmp_path)
    (tmp_path / "runtime" / "updates" / "setup.log").write_text(
        "2026-12-28 10:00:01.000   Mibo update stopped: no_room\n", encoding="utf-8-sig")
    releases.installers[0].end()
    until(lambda: updates.job(tmp_path) is None)
    found = updates.outcome(tmp_path)
    assert (found["version"], found["ok"], found["why"]) == (NEW, False, "no_room")
    assert not updates._state(tmp_path).get("pending")
    replying[0] = False
    time.sleep(0.1)
    assert left == [] and not updates.finishing(tmp_path), "the app stays, and the update can be pressed again"
    until(lambda: _files(tmp_path) == ["setup.log"])
    assert _update(tmp_path)["state"] == "installing" and len(releases.launched) == 2


def test_the_systems_proxy_carries_it_and_the_hosts_rules_stay(monkeypatch):
    """What the proxy is asked: a tunnel to GitHub by name, without a lookup here, which may not even work behind it."""
    async def lookup(url):
        raise AssertionError(f"looked up here: {url}")

    monkeypatch.setattr(ingestion, "_resolve_public_target", lookup)
    proxy, heard = socket.create_server(("127.0.0.1", 0)), []

    def answer() -> None:
        with proxy, proxy.accept()[0] as asker:
            heard.append(asker.recv(4096).decode().splitlines()[0])

    listening = threading.Thread(target=answer, daemon=True)
    port = proxy.getsockname()[1]
    listening.start()
    monkeypatch.setattr(updates.urllib.request, "getproxies", lambda: {"https": f"127.0.0.1:{port}"})
    monkeypatch.setattr(updates.urllib.request, "proxy_bypass", lambda host: host == FILE_HOST)
    with pytest.raises(httpx.TransportError):
        asyncio.run(updates._fetch(f"{updates.API}/releases/tags/v{NEW}", frozenset({API_HOST}), 100))
    listening.join(5)
    assert heard == [f"CONNECT {API_HOST}:443 HTTP/1.1"]
    assert updates._proxy(updates.DOWNLOAD + "/v1/x") == "", "an address the system sends past its proxy"
    for url in ("https://evil.example/x", f"http://{API_HOST}/x", f"https://{API_HOST}:8443/x"):
        with pytest.raises(updates.Refused, match="update_source"):
            asyncio.run(updates._fetch(url, frozenset({API_HOST}), 100))
