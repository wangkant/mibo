"""Start at sign-in, on by default: the first time the app opens it turns
itself on, and remembers that it did, so turning it off later stays off.
Windows: the Startup shortcut (shortcut.py). macOS: a LaunchAgent that opens
the app in the Dock. Linux: an autostart entry (desktopentry.py), and at the
first start one in the applications menu, as an installer would leave."""
from __future__ import annotations

import hashlib
import plistlib
import sys
import threading
from pathlib import Path

from mibo import home as homes
from mibo.store import appfiles
from mibo.window import desktopentry, shortcut

MACOS = sys.platform == "darwin"
# The LaunchAgent that opens the app.
LABEL = "com.github.wangkant.mibo.app"
# Saved in runtime/desktop/app.json once the default was applied or the person chose; and once the applications menu has
# its entry, which stays away once deleted.
CHOSEN, LISTED = "login_set", "menu_set"


def frozen() -> bool:
    """The installer's build (PyInstaller), not a Python environment."""
    return bool(getattr(sys, "frozen", False))


def _windowed() -> bool:
    """Whether the app opens a window of its own here, which a start behind its icon needs."""
    from mibo.window import app  # noqa: PLC0415 start
    return app.available()


def supported() -> bool:
    return shortcut.WINDOWS or MACOS or (desktopentry.LINUX and _windowed())


def command(home: Path) -> list[str]:
    """What opens the app for `home` behind its icon, on macOS in the Dock."""
    return [*opening(home), "--background"]


def opening(home: Path) -> list[str]:
    return [sys.executable, *(() if frozen() else ("-m", "mibo")), "start", "--home", str(home)]


def _own_suffix(home: Path) -> str:
    """'' for the usual home, a short tag of its path for any other."""
    home = Path(home).resolve()
    usual = homes.CHECKOUT if homes.is_checkout() else homes.default_home()
    if home == Path(usual).resolve():
        return ""
    return "-" + hashlib.sha256(str(home).encode("utf-8")).hexdigest()[:8]


def plist_path(home: Path) -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{LABEL}{_own_suffix(home)}.plist"


def _place(home: Path) -> Path:
    """The file that starts the app at sign-in, off Windows."""
    return plist_path(home) if MACOS else desktopentry.login(_own_suffix(home))


def status(home: Path) -> str:
    """"on", "other" (another copy or home) or "off". RuntimeError when Windows cannot be asked."""
    if shortcut.WINDOWS:
        return shortcut.status(home)["startup"]
    path = _place(home)
    if not path.is_file():
        return "off"
    try:
        same = (plistlib.loads(path.read_bytes()).get("ProgramArguments") == command(home) if MACOS
                else desktopentry.same(path, command(home)))
    except (OSError, ValueError):
        return "other"
    return "on" if same else "other"


def set_login(home: Path, on: bool) -> str:
    """Turn start at sign-in on or off for `home`; what went wrong, or ''."""
    if shortcut.WINDOWS:
        try:
            return shortcut.run(shortcut.script(home, remove=not on, kinds=shortcut.LOGIN))
        except ValueError:
            return "redirected folders"
    path = _place(home)
    try:
        if not on:
            path.unlink(missing_ok=True)
            return ""
        if not MACOS:
            desktopentry.write(path, command(home))
            return ""
        path.parent.mkdir(parents=True, exist_ok=True)
        # Loaded by launchd at the next sign-in; loading it now would open a second app.
        path.write_bytes(plistlib.dumps({
            "Label": path.stem, "ProgramArguments": command(home), "WorkingDirectory": str(home),
            "RunAtLoad": True, "ProcessType": "Interactive"}, sort_keys=False))
    except OSError as error:
        return str(error)
    return ""


def remember(home: Path, what: str = CHOSEN) -> None:
    desktop = home / "runtime" / "desktop"
    desktop.mkdir(parents=True, exist_ok=True)
    appfiles.save_app_settings(desktop, **{what: True})


def _list(home: Path, listed: bool) -> None:
    """The applications menu's entry: written the first time, and afterwards kept on the copy that runs while it is
    there."""
    path = desktopentry.menu()
    there = path.is_file()
    if listed and not there:
        return  # they deleted it
    try:
        if not (there and desktopentry.same(path, opening(home))):
            desktopentry.write(path, opening(home))
    except (OSError, UnicodeDecodeError):
        return  # tried again at the next start
    if not listed:
        remember(home, LISTED)


def first_run(home: Path) -> None:
    """Turn start at sign-in on the first time the app opens for the usual home.
    A --home of its own is left alone: Windows keeps one Startup link for all homes."""
    if not supported() or _own_suffix(home):
        return
    try:
        chosen = appfiles.settings_to_change(home / "runtime" / "desktop")
    except PermissionError:
        return  # held by another program, it may say they turned it off: asked again at the next start
    if desktopentry.LINUX:
        _list(home, bool(chosen.get(LISTED)))
    if chosen.get(CHOSEN):
        return
    if not (shortcut.WINDOWS or _windowed()):
        return  # with no window of its own it would start with nothing to show
    if MACOS and frozen() and (sys.executable.startswith("/Volumes/") or "/AppTranslocation/" in sys.executable):
        return  # opened from the disk image: the first start from Applications does it
    # The Windows installer asked already, with a checkbox of its own. A link or
    # agent of another copy is kept.
    if not (shortcut.WINDOWS and frozen()) and status(home) == "off" and set_login(home, True):
        return  # tried again at the next start
    remember(home)


def first_run_soon(home: Path) -> None:
    # Beside the start: PowerShell takes a second the window need not wait for.
    threading.Thread(target=first_run, args=(home,), name="mibo-login", daemon=True).start()
