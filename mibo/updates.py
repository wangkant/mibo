"""Whether a newer mibo is out (checked at most once a day, sending only the version), and the update to it.

The update runs only on a press on the app's own page, only to the version the app's own check found. The installer
copy downloads setup.exe and runs it over itself; macOS opens the disk image; other ways are told how. A download runs
only after its size, its SHA256SUMS.txt line and that file's Ed25519 signature (SIGNING_KEY) check out. It takes the
system's proxy as the app's other requests do, and goes on from where a broken connection left it.

GitHub is asked first. Where it does not answer or is slow, the project's own site hands on the same files (SITE). The
site is trusted with nothing: what it says is taken only with the signature of the release it names."""
from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import httpx

from mibo import __version__, ed25519
from mibo import home as homes
from mibo.store import db, proxies, settingsfile
from mibo.store.appfiles import json_to_change, read_json
from mibo.store.config_env import env_bool
from mibo.store.storage import atomic_write_text, disk_full, remove, replace
from mibo.text import i18n
from mibo.web import ingestion

# The newest release on the release page, through GitHub's API.
API = "https://api.github.com/repos/wangkant/mibo"
LATEST_URL = API + "/releases/latest"
RELEASE_URL = "https://github.com/wangkant/mibo/releases/tag/v{version}"
DOWNLOAD = "https://github.com/wangkant/mibo/releases/download"
# Where GitHub sends a release file's download on to: release-assets now (curl -I on a v0.1.0 file), objects before.
ASSET_HOSTS = frozenset({"release-assets.githubusercontent.com", "objects.githubusercontent.com"})
# The project's site, which hands on GitHub's newest release, for a network where GitHub is out of reach or slow: its
# listing at /latest, cut down but of the API's shape, and its files at /download, as GitHub has them.
SITE = "https://charune.com/mibo/releases"
CHECK_EVERY_S = 24 * 3600
RETRY_AFTER_S = 3600
# Generous: through some proxies the TLS handshake alone takes seconds.
TIMEOUT_S = 15.0

SUMS = "SHA256SUMS.txt"
SIGNATURE = SUMS + ".sig"
# The Ed25519 public key (base64 of its 32 bytes) whose private half signs SHA256SUMS.txt in the release
# workflow; every build carries it.
SIGNING_KEY = "xTkW93YMokIm6FR3kqHgF2sPspkT/CdeK+2RiKV0uMw="
LISTING_MAX = 1_000_000
SUMS_MAX = 65_536
FILE_MAX = 1_000_000_000
# Left free beside what an update writes, as the installer leaves it (packaging/windows/build.ps1).
SPARE = 64 * 1024 * 1024
READ_WITHIN_S = 30.0
# The waits before each new try at a download whose connection broke, begun anew whenever more of it came.
AGAIN_S = (1.0, 2.0, 4.0, 8.0)
HOPS = 5
# A download slower than this over so many seconds goes on by the other way: GitHub was measured from mainland China at
# 60 kB/s on 2026-12-24, the site at 230.
SLOW = 250_000
PACE_OVER_S = 10.0
# How often a finished download looks whether the reply it waits for has ended [own choice].
IDLE_EVERY_S = 1.0
# A minute of storage.remove's tries: the installer that opened this start may still be finishing, holding its own file
# and its log.
TIDY_TRIES = 1200
# How long the page keeps saying what became of an update that nobody has closed the line of.
SAID_FOR_S = 7 * 24 * 3600
# How long the main screen says nothing of a new version after "Later".
LATER_S = 7 * 24 * 3600
# What the installer logs as it stops an update (mibo.iss Stopped), and what Inno Setup logs only as it ends whole.
STOPPED = re.compile(r"^.*Mibo update stopped: (\w+)\s*$", re.M)
ENDED = "Deinitializing Setup."
# Windows refusing to start a program for a protection: antivirus (225, 226, or the file taken away: 2), policy
# (1260), Smart App Control or WDAC (4551), and access denied (5).
BLOCKED = frozenset({2, 5, 225, 226, 1260, 4551})
BUSY = frozenset({"downloading", "verifying", "waiting", "installing"})

_lock = threading.Lock()
_running: set[Path] = set()
# When each home last started a check, so an unwritable cache cannot turn
# the page's polling into a request every few seconds.
_attempted: dict[Path, float] = {}
_enabled: dict[tuple, bool] = {}
# The update under way for each home: its state, version, bytes done and total, and the error it ended
# on; and the installer checked for it, (its path, SHA-256, whether signed), until it is started.
_jobs: dict[Path, dict] = {}
_ready: dict[Path, tuple[Path, str, bool]] = {}
# While its installer unpacks the new version: how the app closes and whether a reply holds it open (`finishing`); and the
# homes whose app closes once that reply ends.
_installing: dict[Path, tuple[Callable[[], None], Callable[[], bool]]] = {}
_closing: set[Path] = set()


@dataclass(frozen=True)
class Way:
    """Where a release is had from: the newest one's listing, a version's own, and the folder of its files."""
    newest: str
    listing: str
    files: str
    hosts: frozenset[str]


GITHUB = Way(LATEST_URL, API + "/releases/tags/v{version}", DOWNLOAD + "/v{version}/",
             frozenset({"api.github.com", "github.com"}) | ASSET_HOSTS)
MIRROR = Way(SITE + "/latest", SITE + "/latest", SITE + "/download/v{version}/", frozenset({"charune.com"}))


def _ways() -> list[Way]:
    """GitHub, then the site: only for a build that carries the key, as nothing but the signature vouches for the site."""
    return [GITHUB, MIRROR] if SIGNING_KEY else [GITHUB]


def _release(version: str) -> tuple[int, ...] | None:
    match = re.match(r"(\d+)\.(\d+)\.(\d+)", version or "")
    return tuple(int(n) for n in match.groups()) if match else None


def newer(latest: str, current: str = __version__) -> bool:
    """Only a plain X.Y.Z release counts, so a pre-release is never offered."""
    mine = _release(current)
    if mine is None or not re.fullmatch(r"\d+\.\d+\.\d+", latest or ""):
        return False
    return _release(latest) > mine


def enabled(home: Path) -> bool:
    try:
        stamp = settingsfile.path(home).stat().st_mtime_ns
    except OSError:
        stamp = None
    # Remembered per version of the settings, so a bad value warns once, not every poll.
    key = (str(home), stamp, os.environ.get("UPDATE_CHECK_ENABLED"))
    if key not in _enabled:
        if stamp is not None and settingsfile.unread(home):
            return False
        values = settingsfile.values(home, keys=False) if stamp is not None else {}
        values.update(os.environ)  # the environment wins over the settings, as everywhere else
        _enabled[key] = env_bool("UPDATE_CHECK_ENABLED", True, env=values)
    return _enabled[key]


def _cache(home: Path) -> Path:
    return home / "runtime" / "desktop" / "update.json"


def _read(home: Path) -> dict:
    try:
        return json.loads(_cache(home).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def stale(home: Path) -> bool:
    """The last answer is a day old, or an hour old after a failed attempt."""
    last = _read(home)
    checked, wait = last.get("checked"), RETRY_AFTER_S if last.get("failed") else CHECK_EVERY_S
    return checked is None or not 0 <= time.time() - checked < wait


def check(home: Path, timeout: float = TIMEOUT_S) -> str:
    """Ask for the newest release now and remember the answer with what is new in it; a failure keeps the last one."""
    last = _read(home)
    kept, news, latest = str(last.get("latest") or ""), last.get("news") or {}, ""
    for by in _ways():
        try:
            response = httpx.get(by.newest, timeout=timeout, follow_redirects=True,
                                 headers={"User-Agent": f"mibo/{__version__}"})
            response.raise_for_status()
            listing = response.json()
            found = str(listing["tag_name"]).removeprefix("v")
        except Exception:  # offline, blocked, or an answer of another shape
            continue
        if by is MIRROR and newer(kept, found):
            latest = kept  # an older answer of the site's takes nothing back
            break
        if found != kept or not news:
            try:
                news = _news(home, by, listing, found) if newer(found) else {}
            except Exception:
                if by is MIRROR:
                    continue
                news = {}
        latest = found
        break
    failed = not latest
    latest = latest or kept
    if home.is_dir():
        with contextlib.suppress(OSError):
            atomic_write_text(_cache(home), json.dumps(
                {"checked": time.time(), "latest": latest, "failed": failed, "news": news}), fsync=False)
    return latest


def _news(home: Path, by: Way, listing: dict, version: str) -> dict[str, str]:
    """What is new in `version`, by language: the lines "# news <language>: ..." of its signed SHA256SUMS.txt
    (tools/release_notes.py), asked for first where its listing came from. Raises where that file is not signed or names
    no file of this version."""
    sums, signed = asyncio.run(_papers(home, sorted(_ways(), key=lambda one: one is not by), version, _files(listing)))
    if not signed:
        raise Refused("update_unsigned")
    text = sums.decode("utf-8", "replace")
    _sums_line(text, asset(version, "macos" if way() == "macos" else "installer"))
    return dict(re.findall(r"^# news ([\w-]+): (.+)$", text, re.M))


def refresh_soon(home: Path) -> None:
    """Ask in the background when the last answer is stale."""
    if not enabled(home) or not stale(home):
        return
    key = home.resolve()
    with _lock:
        now = time.time()
        if key in _running or 0 <= now - _attempted.get(key, 0) < RETRY_AFTER_S:
            return
        _running.add(key)
        _attempted[key] = now

    def run() -> None:
        try:
            check(home)
        finally:
            with _lock:
                _running.discard(key)

    threading.Thread(target=run, name="mibo-update-check", daemon=True).start()


def sign(home: Path, lang: str) -> dict | None:
    """The newer version as the main screen says it: with what is new in it, and `show`: whether it is said there, which it
    is not for some days after "Later"."""
    found = notice(home)
    if found is None:
        return None
    news = _read(home).get("news") or {}
    later = _state(home).get("later")
    show = not (later and 0 <= time.time() - later["at"] < LATER_S)
    return {**found, "news": news.get(lang) or news.get("en") or "", "how": way(), "show": show, "job": job(home)}


def later(home: Path) -> None:
    """Not now: nothing more of a new version for a while."""
    _save(home, later={"at": time.time()})


def notice(home: Path, latest: str | None = None, *, always: bool = False) -> dict | None:
    """The newer release the last check found, and its release page.
    `always`: also with the daily check turned off, for someone who asked."""
    if not (always or enabled(home)):
        return None
    latest = str(_read(home).get("latest") or "") if latest is None else latest
    if not newer(latest):
        return None
    return {"version": latest, "url": RELEASE_URL.format(version=latest)}


# ------------------------------------------------------------------------------------------- how this copy runs

def way() -> str:
    """How this copy runs, read from the copy itself: "installer", "zip", "macos", "pip", "checkout" or "other"."""
    program = Path(sys.executable)
    if not getattr(sys, "frozen", False):
        return "checkout" if homes.is_checkout() else "pip"
    if sys.platform == "win32":
        # Inno Setup leaves its uninstaller and its record beside the program it installed; the zip has neither.
        return "installer" if all((program.parent / name).is_file() for name in ("unins000.exe", "unins000.dat")) \
            else "zip"
    if sys.platform == "darwin" and program.parent.name == "MacOS" and program.parents[2].suffix == ".app":
        return "macos"
    return "other"


def command(how: str) -> str:
    """What updates a copy the app does not update itself: pip in this Python, git in the checkout."""
    if how == "pip":
        python = f'"{sys.executable}"' if " " in sys.executable else sys.executable
        return f"{python} -m pip install -U mibo"
    if how == "checkout":
        return f'git -C "{homes.CHECKOUT}" pull'
    return ""


def asset(version: str, how: str) -> str:
    """The release file this way of running installs from."""
    return {"installer": f"mibo-{version}-setup.exe", "macos": f"mibo-{version}-macos-arm64.dmg"}[how]


# ------------------------------------------------------------------------------------------------- the record

def _folder(home: Path) -> Path:
    """Inside the home, so it has the home's protections (store/homeperms.py, secure_home)."""
    return home / "runtime" / "updates"


def _state_file(home: Path) -> Path:
    return _folder(home) / "state.json"


def _state(home: Path) -> dict:
    return read_json(_state_file(home))


def _save(home: Path, **changes) -> None:
    state = {**json_to_change(_state_file(home)), **changes}
    atomic_write_text(_state_file(home), json.dumps({k: v for k, v in state.items() if v is not None}))


def settle(home: Path) -> None:
    """At start: what became of the update the last run began, or that a newer version was installed since by any other
    way (by hand, from the disk image, with pip); and nothing left of a download."""
    try:
        state = json_to_change(_state_file(home))
    except PermissionError:
        return  # held by another program: settled at the next start
    pending, told, before = state.get("pending"), state.get("outcome"), str(state.get("ran") or "")
    # A version from before `ran` was kept left its database.
    used = before or (home / "runtime" / db.FILE).is_file()
    if pending and newer(pending["version"], __version__):
        told = {"version": pending["version"], "from": pending["from"], "ok": False, "at": time.time(),
                "why": _why(_folder(home) / "setup.log")}
    elif pending or (used and newer(__version__, before or "0.0.0")):
        told = {"version": __version__, "from": pending["from"] if pending else before, "ok": True, "at": time.time()}
    elif told and time.time() - told.get("at", 0) > SAID_FOR_S:
        told = None
    now = {**state, "pending": None, "outcome": told, "ran": __version__}
    if pending and pending.get("signed") and told["ok"]:
        # A signed release installed: from here on an unsigned one is refused in this home (`_signed`).
        now["signed"] = True
    if {name: value for name, value in now.items() if value is not None} != state:
        _save(home, **now)
    # The installer's log stays while the page says the update failed.
    keep = {"state.json"} if not told or told["ok"] else {"state.json", "setup.log"}
    folder = _folder(home)
    left = [path for path in folder.iterdir() if path.name not in keep] if folder.is_dir() else []
    threading.Thread(target=remove, args=(left, TIDY_TRIES), name="mibo-update-tidy", daemon=True).start()


def _why(log: Path) -> str:
    """Why the installer of an update that did not install stopped, by its log: what it said (mibo.iss Stopped), that it
    never ran or was ended halfway, or "" where it says nothing of it."""
    try:
        text = log.read_text(encoding="utf-8-sig", errors="replace")
    except FileNotFoundError:
        return "not_run"
    said = STOPPED.findall(text)
    if said:
        return said[-1]
    # GoBack opens this version while Setup still ends, so its last line may not be written yet.
    return "" if ENDED in text else "cut_off"


def outcome(home: Path) -> dict | None:
    """The last update, as a start settled it: {version, from, ok, at, url}; until its line is closed (`dismiss`) or
    SAID_FOR_S have passed."""
    found = _state(home).get("outcome")
    if not isinstance(found, dict) or not found.get("version"):
        return None
    return {**found, "url": RELEASE_URL.format(version=found["version"])}


def dismiss(home: Path) -> None:
    if outcome(home) is not None:
        _save(home, outcome=None)


# ----------------------------------------------------------------------------------------------- the update

class Refused(Exception):
    """An update stopped before anything ran; its code is the page's sentence (setup_about.errors), and `need` the bytes
    that sentence names."""

    def __init__(self, code: str, need: int = 0) -> None:
        super().__init__(code)
        self.need = need


def job(home: Path) -> dict | None:
    with _lock:
        found = _jobs.get(home.resolve())
        return dict(found) if found else None


def _set(key: Path, **changes) -> None:
    with _lock:
        _jobs[key].update(changes)


def start(home: Path, leave: Callable[[], None], waits: Callable[[], bool] = lambda: False) -> dict:
    """Update to the version the app's own last check found, as this copy runs. The installer starts once no reply runs
    (`waits`) and asks the app to close once the new version is unpacked; `leave` closes it then, or once a reply begun
    meanwhile ends (`finishing`). Refused when this copy is not updated from inside, when no newer version was found, or
    while an update runs."""
    how = way()
    if how not in ("installer", "macos"):
        raise Refused("update_unsupported")
    found = notice(home, always=True)
    if found is None:
        raise Refused("update_gone")
    key = home.resolve()
    with _lock:
        if (_jobs.get(key) or {}).get("state") in BUSY:
            raise Refused("update_running")
        _jobs[key] = {"state": "downloading", "version": found["version"], "done": 0, "total": 0, "error": ""}
    if _state(home).get("later"):
        with contextlib.suppress(OSError):
            _save(home, later=None)  # how it ends is to be seen, whatever was put off before
    threading.Thread(target=_run, args=(home, key, found["version"], how, leave, waits), name="mibo-update",
                     daemon=True).start()
    return job(home)


def _stopped_by(error: OSError) -> str:
    """The page's code for what this computer refused."""
    return ("update_blocked" if getattr(error, "winerror", None) in BLOCKED or isinstance(error, FileNotFoundError)
            else "update_failed")


def _run(home: Path, key: Path, version: str, how: str, leave: Callable[[], None], waits: Callable[[], bool]) -> None:
    try:
        path, digest, signed = asyncio.run(_download(home, key, version, how))
    except Refused as refused:
        _set(key, state="failed", error=str(refused), need=refused.need)
        return
    except OSError as error:
        _set(key, state="failed", error=_stopped_by(error))
        return
    except Exception:  # offline, cut off, or an answer of another shape
        _set(key, state="failed", error="update_unreachable")
        return
    if how == "installer":
        with _lock:
            _ready[key] = (path, digest, signed)
        while waits():
            _set(key, state="waiting")
            time.sleep(IDLE_EVERY_S)
        with _lock:
            _installing[key] = (leave, waits)
        installer = _install(home, key)
        if installer:
            _set(key, state="installing")
            installer.wait()
        with _lock:
            _installing.pop(key, None)
            _closing.discard(key)
        if installer:
            # The installer closes the app before it changes anything (mibo.iss SwapIn): one that ended with the app still
            # open installed nothing, said now as the next start would say it.
            settle(home)
            with _lock:
                _jobs.pop(key, None)
    elif _launched(home, key, path, digest, ["/usr/bin/open", str(path)]):
        # The person installs it by dragging: from here on, as installed.
        if signed:
            _save(home, signed=True)
        _set(key, state="opened")


def finishing(home: Path) -> bool:
    """Asked to close (`mibo quit`) while its installer runs: whether a reply under way holds the app open, which then closes
    by itself once that ends, as the installer starts only once none runs."""
    key = home.resolve()
    with _lock:
        held = _installing.get(key)
        if held is None or key in _closing:
            return key in _closing
    leave, waits = held
    if not waits():
        return False
    with _lock:
        if key in _closing:
            return True
        _closing.add(key)
    threading.Thread(target=_leave_after, args=(key, leave, waits), name="mibo-update-leave", daemon=True).start()
    return True


def _leave_after(key: Path, leave: Callable[[], None], waits: Callable[[], bool]) -> None:
    while waits() and key in _installing:
        time.sleep(IDLE_EVERY_S)
    # An installer that ended meanwhile installed nothing: the app stays.
    if key in _installing:
        leave()


def at_quit(home: Path) -> None:
    """The person quits while a checked installer waits (`_run`): it runs now and the app stays closed, as electron-updater's
    autoInstallOnAppQuit has it. Not as the computer shuts down, which would cut it off."""
    key = home.resolve()
    if key in _ready and not _shutting_down():
        _install(home, key, opens=False)


def _shutting_down() -> bool:
    from mibo.system.win32 import user32  # noqa: PLC0415 platform
    # SM_SHUTTINGDOWN
    return bool(user32.GetSystemMetrics(0x2000))


def _install(home: Path, key: Path, opens: bool = True) -> subprocess.Popen | None:
    """The checked installer started, once; None where it was not."""
    with _lock:
        ready = _ready.pop(key, None)
    if ready is None:
        return None
    path, digest, signed = ready
    return _launched(home, key, path, digest, installer_command(path, home, opens), {
        "version": _jobs[key]["version"], "from": __version__, "signed": signed, "at": time.time()})


def _launched(home: Path, key: Path, path: Path, digest: str, command: str | list[str],
              pending: dict | None = None) -> subprocess.Popen | None:
    """The verified file started, the update `pending` until the next start. Where nothing ran, neither that nor the file is
    left, and the job says why."""
    try:
        _save(home, pending=pending)
        return launch(path, digest, command)
    except Refused as refused:
        error = str(refused)
    except OSError as failed:
        error = _stopped_by(failed)
    # One still kept as pending is told as not finished at the next start (settle).
    with contextlib.suppress(OSError):
        _save(home, pending=None)
    with contextlib.suppress(OSError):
        path.unlink()
    _set(key, state="failed", error=error)
    return None


def _proxy(url: str) -> str:
    """The system's proxy for `url`, as httpx takes it for the app's other requests; "" to connect directly."""
    found = proxies.found()
    proxy = found.get("https") or found.get("all") or ""
    if not proxy or urllib.request.proxy_bypass(urlsplit(url).hostname or ""):
        return ""
    return proxy if "://" in proxy else f"http://{proxy}"


async def _reach(url: str, hosts: frozenset[str]) -> httpx.AsyncBaseTransport | None:
    """What carries one hop, or None where it may not go: https on its usual port to a host of `hosts`, on github.com
    the project's own release downloads, on the project's site its releases. Directly, every address of the name must
    be public (ingestion's guard, which pins one); through the system's proxy the proxy finds the address."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if (parts.scheme != "https" or host not in hosts or parts.port not in (None, 443) or parts.username
            or parts.password):
        return None
    if not url.startswith({"github.com": DOWNLOAD + "/", "charune.com": SITE + "/"}.get(host, "")):
        return None
    if proxy := _proxy(url):
        return httpx.AsyncHTTPTransport(verify=ingestion._default_ssl_context(), proxy=proxy, trust_env=False)
    try:
        await asyncio.to_thread(socket.getaddrinfo, host, 443)
    except OSError as error:
        # No network, not a wrong address: tried again as any broken connection.
        raise httpx.ConnectError(str(error)) from error
    target = await ingestion._resolve_public_target(url)
    return ingestion._PinnedAsyncHTTPTransport(target[0], target[1]) if target else None


async def _fetch(url: str, hosts: frozenset[str], cap: int, out=None, seen: Callable[[int], None] | None = None):
    """GET `url` hop by hop, each hop through `_reach` and redirected only within `hosts`; refused past `cap`
    bytes. The body, or with `out` written on from where it ends, and its length."""
    headers = {"User-Agent": f"mibo/{__version__}", "Accept-Encoding": "identity",
               "Accept": "application/octet-stream" if "/download/" in url else "application/vnd.github+json"}
    begun = out.tell() if out else 0
    if begun:
        headers["Range"] = f"bytes={begun}-"
    for _ in range(HOPS + 1):
        transport = await _reach(url, hosts)
        if transport is None:
            raise Refused("update_source")
        async with httpx.AsyncClient(transport=transport, timeout=httpx.Timeout(READ_WITHIN_S, connect=TIMEOUT_S), follow_redirects=False,
                                     trust_env=False) as client, client.stream("GET", url, headers=headers) as answer:
            if answer.status_code in (301, 302, 303, 307, 308):
                url = urljoin(url, answer.headers.get("location", ""))
                continue
            rest = answer.status_code == 206 and answer.headers.get("content-range", "").startswith(f"bytes {begun}-")
            whole = answer.status_code == 200
            if not (rest or whole) or answer.headers.get("content-encoding", "identity") != "identity":
                raise Refused("update_unreachable")
            if begun and whole:
                out.seek(0)
                out.truncate()
            count = begun if rest else 0
            stated = answer.headers.get("content-length", "")
            if stated.isdigit() and count + int(stated) > cap:
                raise Refused("update_size")
            body = bytearray()
            async for chunk in answer.aiter_raw():
                count += len(chunk)
                if count > cap:
                    raise Refused("update_size")
                if out is None:
                    body += chunk
                else:
                    out.write(chunk)
                    if seen:
                        seen(count)
            return bytes(body) if out is None else count
    raise Refused("update_source")


async def _first(ways: list[Way], ask: Callable[[Way], Awaitable]):
    """What `ask` gets of the first way that answers, which goes first from here on; where none does, the first's error."""
    failed: Exception | None = None
    for by in list(ways):
        try:
            got = await ask(by)
        except (Refused, httpx.TransportError, ValueError) as error:
            failed = failed or error
            continue
        ways.insert(0, ways.pop(ways.index(by)))
        return got
    raise failed


class _Slow(Exception):
    """A download that goes on by the other way."""


async def _fetch_on(ways: list[Way], version: str, name: str, size: int, out, seen: Callable[[int], None]) -> int:
    """The whole file into `out`, going on from the bytes there whenever its connection breaks, and by the other way where
    one is slow (SLOW, its breaks counted in), refuses or breaks with nothing brought; where both are slow the faster one
    carries the rest. Given up once every wait of AGAIN_S brought nothing more. Its length."""
    tries, had, since, by = 0, 0, 0.0, None
    paces: dict[Way, float] = {}

    def came(count: int) -> None:
        nonlocal had, since
        seen(count)
        spent = time.monotonic() - since
        if len(ways) == 1 or len(paces) == len(ways) or count == size or spent < PACE_OVER_S:
            return
        pace, had, since = (count - had) / spent, count, time.monotonic()
        if pace >= SLOW:
            return
        paces[ways[0]] = pace
        best = next((by for by in ways if by not in paces), max(paces, key=paces.get))
        if best is not ways[0]:
            ways.insert(0, ways.pop(ways.index(best)))
            raise _Slow

    while True:
        start = out.tell()
        if by is not ways[0]:
            by, had, since = ways[0], start, time.monotonic()
        try:
            return await _fetch(by.files.format(version=version) + name, by.hosts, size, out, came)
        except _Slow:
            continue
        except Refused:
            if len(ways) == 1:
                raise
            ways.remove(by)
            continue
        except httpx.TransportError:
            tries = 0 if out.tell() > start else tries
            if tries == len(AGAIN_S):
                raise
            if out.tell() == start:
                ways.append(ways.pop(0))
        await asyncio.sleep(AGAIN_S[tries])
        tries += 1


def _files(listing: dict) -> dict[str, dict]:
    return {one.get("name"): one for one in listing.get("assets") or [] if isinstance(one, dict)}


async def _papers(home: Path, ways: list[Way], version: str, files: dict[str, dict]) -> tuple[bytes, bool]:
    """The release's SHA256SUMS.txt, and whether its signature verified (`_signed`)."""
    size = files[SUMS].get("size")
    if not (isinstance(size, int) and size <= SUMS_MAX):
        raise Refused("update_size")

    def paper(name: str, cap: int):
        return _first(ways, lambda by: _fetch(by.files.format(version=version) + name, by.hosts, cap))

    sums = await paper(SUMS, size)
    signature = await paper(SIGNATURE, 64) if SIGNATURE in files else None
    if len(sums) != size:
        raise Refused("update_size")
    return sums, _signed(home, sums, signature)


def _sums_line(text: str, name: str) -> str:
    """The SHA-256 on the one line of SHA256SUMS.txt that names exactly `name`."""
    found = set()
    for line in text.splitlines():
        digest, _, named = line.strip().partition(" ")
        if named.strip().lstrip("*") == name:
            found.add(digest.lower())
    if len(found) != 1 or not re.fullmatch(r"[0-9a-f]{64}", next(iter(found))):
        raise Refused("update_mismatch")
    return found.pop()


def _signed(home: Path, sums: bytes, signature: bytes | None) -> bool:
    """Whether the release's signature verified. A build that carries the key takes only a release that key
    signed; one from before the project had a key holds a release to its checksum, unless a signed release was
    installed in this home before."""
    if SIGNING_KEY:
        if signature is None:
            raise Refused("update_unsigned")
        if not ed25519.verify(base64.b64decode(SIGNING_KEY), sums, signature):
            raise Refused("update_badsig")
        return True
    if json_to_change(_state_file(home)).get("signed"):
        raise Refused("update_unsigned")
    return False


def _room(home: Path, size: int, how: str) -> int:
    """The space the home's drive needs. Refused where a drive has no room for what the update puts on it: the file,
    and for the installer a program of this one's size, which stands beside this one until it is whole (mibo.iss
    SetAside)."""
    writes = [(home, size)]
    if how == "installer":
        program = Path(sys.executable)
        files = (program, *program.with_name("_internal").rglob("*"))
        writes.append((program.parent, sum(path.stat().st_size for path in files if path.is_file())))
    needs: dict[int, int] = {}
    for folder, count in writes:
        drive = folder.stat().st_dev
        needs[drive] = needs.get(drive, SPARE) + count
    for folder, _count in writes:
        need = needs[folder.stat().st_dev]
        if shutil.disk_usage(folder).free < need:
            raise Refused("update_no_room", need)
    return needs[home.stat().st_dev]


async def _listing(by: Way, version: str) -> dict:
    listing = json.loads(await _fetch(by.listing.format(version=version), by.hosts, LISTING_MAX))
    if (not isinstance(listing, dict) or listing.get("tag_name") != f"v{version}" or listing.get("draft")
            or listing.get("prerelease") or not newer(version)):
        raise Refused("update_gone")
    return listing


async def _download(home: Path, key: Path, version: str, how: str) -> tuple[Path, str, bool]:
    """The release's file for this copy in the home's update folder, checked: (path, its SHA-256, signed)."""
    ways = _ways()
    files = _files(await _first(ways, lambda by: _listing(by, version)))
    name = asset(version, how)
    if name not in files or SUMS not in files:
        raise Refused("update_gone")
    size = files[name].get("size")
    if not (isinstance(size, int) and 0 < size <= FILE_MAX):
        raise Refused("update_size")
    need = _room(home, size, how)
    sums, signed = await _papers(home, ways, version, files)
    digest = _sums_line(sums.decode("utf-8", "replace"), name)
    stated = str(files[name].get("digest") or "")
    if stated.startswith("sha256:") and stated.removeprefix("sha256:").lower() != digest:
        raise Refused("update_mismatch")
    folder = _folder(home)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    part, final = folder / f"{name}.{secrets.token_hex(4)}.part", folder / name
    _set(key, total=size)
    try:
        with part.open("xb") as out:
            count = await _fetch_on(ways, version, name, size, out, lambda done: _set(key, done=done))
        _set(key, state="verifying")
        if count != size:
            raise Refused("update_size")
        if _sha256_of(part) != digest:
            raise Refused("update_mismatch")
        replace(part, final)
    except BaseException as error:
        for left in (part, final):
            with contextlib.suppress(OSError):
                left.unlink()
        if disk_full(error):
            raise Refused("update_no_room", need) from None
        raise
    return final, digest, signed


def _sha256_of(path: Path) -> str:
    with path.open("rb") as stream:
        return _sha256(stream)


def _sha256(stream) -> str:
    found = hashlib.sha256()
    for chunk in iter(lambda: stream.read(1 << 20), b""):
        found.update(chunk)
    return found.hexdigest()


@contextlib.contextmanager
def _held(path: Path):
    """The file open so that nothing can write, rename or delete it while it is held: on Windows shared for
    reading alone (and running, which reads); elsewhere the update folder is the person's alone."""
    if os.name != "nt":
        with path.open("rb") as stream:
            yield stream
        return
    import ctypes  # noqa: PLC0415 platform
    import msvcrt  # noqa: PLC0415 platform
    from ctypes import wintypes  # noqa: PLC0415 platform
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                     wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    # GENERIC_READ, FILE_SHARE_READ, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL.
    handle = kernel32.CreateFileW(str(path), 0x80000000, 1, None, 3, 0x80, None)
    if handle in (None, wintypes.HANDLE(-1).value):
        error = ctypes.get_last_error()
        raise OSError(None, ctypes.FormatError(error), str(path), error)
    with os.fdopen(msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY), "rb") as stream:
        yield stream


def installer_command(setup: Path, home: Path, opens: bool = True) -> str:
    """The installer's command line: no question, over this copy's own folder, opening the app again on `home` afterwards
    (/RESTARTHOME; mibo.iss), in the app's language. The app stays open while the new version is unpacked and is asked to
    close then (mibo.iss SwapIn); one the person quit is waited for (/WAITPID) and stays closed (/STAYCLOSED), unless they
    opened it again meanwhile. Where it opens the app again the installer shows its progress itself (mibo.iss
    PrepareToInstall). The tasks chosen at the first install are kept (Inno Setup's UsePreviousTasks)."""
    folder = Path(sys.executable).parent
    # mibo.iss names its languages as mibo/locales does, without the hyphen.
    lang = i18n.lang({**settingsfile.values(home, keys=False), **os.environ}).replace("-", "")
    return (f'"{setup}" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /NOCANCEL /CLOSEAPPLICATIONS /LANG={lang} '
            f'/DIR="{folder}" /LOG="{setup.with_name("setup.log")}" '
            f'/RESTARTHOME="{home}"{"" if opens else f" /WAITPID={os.getpid()} /STAYCLOSED=1"}')


def launch(path: Path, digest: str, command: str | list[str]) -> subprocess.Popen:
    """Start the verified file, held shut from its last check until it has started, as the person: a plain
    CreateProcess (or exec) never raises its rights."""
    with _held(path) as held:
        if _sha256(held) != digest:
            raise Refused("update_changed")
        # A frozen app passes PyInstaller's own variables on; the installer and the app it opens start afresh.
        env = {k: v for k, v in os.environ.items() if not k.startswith("_PYI_") and k != "_MEIPASS2"}
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
        flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS if os.name == "nt" else 0
        return subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, close_fds=True, creationflags=flags)
