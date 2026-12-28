"""`mibo start` up to the point where the app is needed: whether it already runs for this home, decided before the
app loads. A second start brings the first one's window to the front and ends; a first start hands the home's lock
it took to welcome.main, as a second lock on the same file in one process fails on Windows."""
from __future__ import annotations

import argparse
import contextlib
import logging
import os
import sys
import time
import traceback
import webbrowser
from collections.abc import Callable
from pathlib import Path
from typing import TextIO
from urllib.parse import urlsplit

import httpx

from mibo import home as homes
from mibo.store.appfiles import CODE_ROUTE, TOKEN_HEADER, page_info, read_json
from mibo.store.homeperms import secure_home
from mibo.store.storage import FileLock, LockUnavailable, disk_full
from mibo.text import i18n, langs

# Seconds a start after a restore or a reset waits for the app before it to close.
RESTART_WAIT_S = 60
# Seconds a second start waits for the first, still opening, to have its page's address, and how often it looks.
STARTING_S = 30.0
STARTING_STEP_S = 0.2
# Seconds the first start may take to have its window up (window/app.SHOWN_WITHIN) and answer.
SHOW_WAIT_S = 35
# Seconds the running app may take to give a second start a code for its page.
CODE_WAIT_S = 5
# Seconds `mibo quit` gives the app to end what it is doing and let its home go.
QUIT_WAIT_S = 30.0
# What a macOS terminal's PATH is made from (path_helper(8)).
PATHS, PATHS_D = Path("/etc/paths"), Path("/etc/paths.d")


def parser(prog: str, lang: str) -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog=prog, description=i18n.t("start.about", lang))
    p.add_argument("--browser", action="store_true", help=i18n.t("start.browser", lang))
    p.add_argument("--no-browser", action="store_true", help=i18n.t("start.noBrowser", lang))
    hidden = {"darwin": "start.backgroundMac", "linux": "start.backgroundLinux"}.get(sys.platform, "start.background")
    p.add_argument("--background", action="store_true", help=i18n.t(hidden, lang))
    p.add_argument("--port", type=int, default=0, help=i18n.t("start.port", lang))
    # Started by the app itself after a restore or a reset: it waits for the one before to close.
    p.add_argument("--restart", action="store_true", help=argparse.SUPPRESS)
    return p


def take(home: Path, restart: bool) -> FileLock | None:
    """The home's lock, held from here on; None when another start holds it. An address left by a run that was ended
    goes, so that one on disk is always that of the start holding the lock."""
    lock = FileLock(page_info(home).with_suffix(".lock"), timeout=RESTART_WAIT_S if restart else 0)
    try:
        lock.acquire()
    except LockUnavailable:
        return None
    page_info(home).unlink(missing_ok=True)
    return lock


def take_or_wait(home: Path, restart: bool) -> FileLock | None:
    """`take`, where another start holds the home but has no address yet: waited for until it has one, or until it
    gives the home up and this start takes it."""
    lock = take(home, restart)
    end = time.monotonic() + STARTING_S
    while lock is None and not read_json(page_info(home)).get("url") and time.monotonic() < end:
        time.sleep(STARTING_STEP_S)
        lock = take(home, restart=False)
    return lock


def output(desktop: Path) -> tuple[TextIO | None, Callable[[str], int]]:
    """This start's log and its refusal. Started by pythonw, as the shortcut does, or as the macOS app, there is no
    terminal: sentences go to app.log and a refusal to a dialog too."""
    log = None
    if langs.unheard():
        desktop.mkdir(parents=True, exist_ok=True)
        # Appended: a second start must not empty the log of the one running.
        log = sys.stdout = sys.stderr = (desktop / "app.log").open("a", encoding="utf-8", buffering=1)
        # What the app did, in its own lines (calls by name and outcome, never their content), beside the
        # warnings: with no terminal this file is the only record of a turn (Python's logging to a stream).
        logging.basicConfig(stream=log, format="%(asctime)s %(levelname)s %(message)s")
        logging.getLogger("agent").setLevel(logging.INFO)

    def refuse(text: str) -> int:
        print(text, flush=True)
        if log:
            from mibo.window import app  # noqa: PLC0415 start
            app.alert(text)
        return 1

    return log, refuse


def link(url: str, log: TextIO | None) -> str:
    """The page's address as a start says it: whole in the terminal, without its token in a log, which outlives the run
    and may be handed on."""
    return url.partition("#")[0] if log else url


def broken(desktop: Path, lang: str) -> int:
    """An error in a start with no terminal: its traceback in app.log, and a dialog that names the log, or says that the
    disk is full, when the log took nothing either."""
    from mibo.window import app  # noqa: PLC0415 start

    error = sys.exc_info()[1]
    with contextlib.suppress(OSError):
        traceback.print_exc()
    app.alert(i18n.t("start.diskFull", lang, path=desktop.parents[1]) if disk_full(error)
              else i18n.t("cli.broken", lang, log=desktop / "app.log"))
    return 1


def _opened(home: Path, lang: str) -> bool:
    """Whether the home is there and its person's alone; when it cannot be (its drive is not connected, access was
    lost, the disk is full), nothing can be logged in it, and a dialog says why."""
    try:
        secure_home(home)
    except OSError as error:
        text = i18n.t("start.diskFull" if disk_full(error) else "start.noHome", lang, path=home, reason=error.strerror)
        print(text, flush=True)
        if langs.unheard():
            from mibo.window import app  # noqa: PLC0415 start
            app.alert(text)
        return False
    return True


def show(args: argparse.Namespace, info: Path, refuse: Callable[[str], int], lang: str,
         log: TextIO | None = None) -> int:
    """Another start holds the home: its window comes to the front, or its page opens in the browser."""
    url = read_json(info).get("url", "")
    if not url:
        return refuse(i18n.t("start.starting", lang))
    print(link(url, log), flush=True)
    if not args.no_browser and (args.browser or not _raise_window(url)):
        open_page(url, str(_post(url, CODE_ROUTE, CODE_WAIT_S).get("code") or ""))
    return 0


def open_page(url: str, code: str) -> None:
    """The page in the default browser, with a one-time code in place of the token: on Linux every user of the computer
    can read the address a browser was started with. A running app of an earlier version gives no code."""
    webbrowser.open(f"{url.partition('#')[0]}#code={code}" if code else url)


def terminal_path() -> None:
    """The macOS app opened from Finder, the Dock or at sign-in gets the system's own four folders as its PATH: what a
    terminal adds (path_helper(8)) and where Homebrew, Docker and uv put their programs go after them, so ffmpeg and a
    connector's program are found."""
    lists = [PATHS, *sorted(PATHS_D.glob("*"))]
    named = [line.strip() for one in lists if one.is_file() for line in one.read_text(encoding="utf-8").splitlines()]
    now = os.environ.get("PATH", "").split(os.pathsep)
    for folder in (*named, "/opt/homebrew/bin", "/opt/homebrew/sbin", "/usr/local/bin",
                   str(Path.home() / ".local" / "bin")):
        if folder and folder not in now and os.path.isdir(folder):
            now.append(folder)
    os.environ["PATH"] = os.pathsep.join(now)


def _post(url: str, path: str, timeout: float) -> dict:
    """What the mibo running at `url` answers to a press on `path`; {} when it does not answer."""
    address = urlsplit(url)
    try:
        answer = httpx.post(f"{address.scheme}://{address.netloc}{path}", json={}, timeout=timeout, trust_env=False,
                            headers={TOKEN_HEADER: address.fragment.partition("token=")[2]}).json()
    except (httpx.HTTPError, ValueError):
        return {}
    return answer if isinstance(answer, dict) else {}


def _raise_window(url: str) -> bool:
    """Ask the mibo already running to bring its window to the front."""
    if os.name == "nt":
        import ctypes  # noqa: PLC0415 platform
        # Windows lets a window take the foreground only when the process the
        # person just started says it may.
        ctypes.windll.user32.AllowSetForegroundWindow(-1)
    return bool(_post(url, "/api/show", SHOW_WAIT_S).get("window"))


def quit_running(argv: list[str] | None = None, prog: str = "mibo quit") -> int:
    """`mibo quit`: the app running for this home closes, as its own Quit closes it. 0 once the home is free, or when none
    ran. The installer and the uninstaller ask this before they touch the program (packaging/windows/mibo.iss)."""
    lang = i18n.lang()
    argparse.ArgumentParser(prog=prog, description=i18n.t("start.quit", lang)).parse_args(argv)
    info = page_info(homes.find_home())
    lock = FileLock(info.with_suffix(".lock"), timeout=0)
    if not lock.path.is_file():
        return 0
    asked, end = False, time.monotonic() + QUIT_WAIT_S
    while time.monotonic() < end:
        try:
            lock.acquire().release()
            return 0
        except LockUnavailable:
            # Still opening, it has no address yet, or answers once it is up.
            url = read_json(info).get("url")
            if url and not asked:
                answer = _post(url, "/api/exit", end - time.monotonic())
                # A reply under way holds it until that ends (updates.finishing): asked again, and waited for, until then.
                asked = bool(answer.get("ok")) and not answer.get("finishing")
                if answer.get("finishing"):
                    end = time.monotonic() + QUIT_WAIT_S
        time.sleep(STARTING_STEP_S)
    print(i18n.t("start.stillRunning", lang), flush=True)
    return 1


def main(argv: list[str] | None = None, prog: str = "mibo start") -> int:
    if sys.platform == "darwin" and getattr(sys, "frozen", False):
        terminal_path()
    lang = i18n.lang()
    args = parser(prog, lang).parse_args(argv)
    home = homes.find_home()
    # Before anything is written in it: welcome.json holds the page's token link.
    if not _opened(home, lang):
        return 1
    desktop = home / "runtime" / "desktop"
    # The words as given, as cli checked them before: an abbreviation of the flag does not count.
    login = "--no-browser" not in (argv or [])
    lock = None
    try:
        lock = take_or_wait(home, args.restart)
        if lock is not None:
            from mibo.app import welcome  # noqa: PLC0415 start
    except Exception:
        if lock is not None:
            lock.release()
        # A lock that cannot be made or an install that does not import, which pythonw has nowhere to print.
        if not langs.unheard():
            raise
        output(desktop)
        return broken(desktop, lang)
    if login:
        # The app opening: start at sign-in is on by default, the first time. Only once the start is known to work.
        from mibo.window import autostart  # noqa: PLC0415 start
        autostart.first_run_soon(home)
    if lock is None:
        log, refuse = output(desktop)
        return show(args, page_info(home), refuse, lang, log)
    return welcome.main(argv, prog, lock=lock)
