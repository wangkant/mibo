"""Something on this computer shown to the person in the system's own programs: a file or a folder opened, as a double
click does, and a file selected in its folder (open(1) on macOS; xdg-open(1) and the file manager's
org.freedesktop.FileManager1 on Linux); and the name of the program a file opens in."""
from __future__ import annotations

import configparser
import errno
import os
import re
import subprocess
import sys
from pathlib import Path

from mibo.consoles import EXPLORER

# Seconds an opener has to say that it failed. One still at work then has opened it: macOS may be asking about a
# downloaded file, and xdg-open may stay until the program closes.
ANSWER_S = 10
# AssocQueryStringW (shlwapi.h): the program's name as Explorer shows it, and nothing for a kind no program opens.
ASSOCSTR_FRIENDLYAPPNAME = 4
ASSOCF_INIT_IGNOREUNKNOWN = 0x400


def _run(*command: str) -> bool:
    """The opener run apart from the app, so that what it opened outlives it; whether it did not fail."""
    opener = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        return opener.wait(ANSWER_S) == 0
    except subprocess.TimeoutExpired:
        return True


def _handed(path: str, *command: str) -> None:
    if not _run(*command, path):
        raise OSError(errno.ENOEXEC, "no program on this computer opens it", path)


def open_path(path: str | Path) -> None:
    """`path` in the system's file manager or its own program; OSError when nothing opens it."""
    if sys.platform == "win32":
        os.startfile(str(path))  # type: ignore[attr-defined]
    else:
        _handed(str(path), "open" if sys.platform == "darwin" else "xdg-open")


def reveal(path: str | Path) -> None:
    """The folder of `path` in the file manager, with `path` selected there where the file manager can."""
    if sys.platform == "win32":
        # Written out, the path in quotes: Explorer splits at a comma, and a list quotes only what holds a space.
        subprocess.Popen(f'"{EXPLORER}" /select,"{os.path.normpath(path)}"')
    elif sys.platform == "darwin":
        _handed(str(path), "open", "-R")
    else:
        # A file URI has no bare comma, at which dbus-send would split the array.
        try:
            shown = _run("dbus-send", "--session", "--print-reply", "--dest=org.freedesktop.FileManager1",
                         "/org/freedesktop/FileManager1", "org.freedesktop.FileManager1.ShowItems",
                         f"array:string:{Path(path).as_uri()}", "string:")
        except FileNotFoundError:
            shown = False
        if not shown:
            open_path(Path(path).parent)


def _windows_program(path: str) -> str:
    import ctypes  # noqa: PLC0415 platform
    out, size = ctypes.create_unicode_buffer(260), ctypes.c_ulong(260)
    failed = ctypes.windll.shlwapi.AssocQueryStringW(ASSOCF_INIT_IGNOREUNKNOWN, ASSOCSTR_FRIENDLYAPPNAME,
                                                    os.path.splitext(path)[1], None, out, ctypes.byref(size))
    # A Store app without a name of its own comes as its class (Windows.System.Launcher).
    return "" if failed or re.fullmatch(r"\w+(\.\w+){2,}", out.value) else out.value


def _mac_program(path: str) -> str:
    from AppKit import NSURL, NSFileManager, NSWorkspace  # noqa: PLC0415 platform
    found = NSWorkspace.sharedWorkspace().URLForApplicationToOpenURL_(NSURL.fileURLWithPath_(path))
    return NSFileManager.defaultManager().displayNameAtPath_(found.path()).removesuffix(".app") if found else ""


def _linux_program(path: str) -> str:
    def asked(*query: str) -> str:
        return subprocess.run(["xdg-mime", "query", *query], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              timeout=ANSWER_S, check=False).stdout.strip()
    entry = asked("default", asked("filetype", path))
    home = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    shared = os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    for folder in (home, *shared.split(":")):
        place = Path(folder, "applications", entry)
        if entry and place.is_file():
            named = configparser.ConfigParser(interpolation=None, strict=False)
            named.read(place, encoding="utf-8")
            return named.get("Desktop Entry", "Name", fallback="")
    return ""


def program_for(path: str) -> str:
    """The name of the program `path` opens in, as the system shows it (PowerPoint); "" where it gives none."""
    named = {"win32": _windows_program, "darwin": _mac_program}.get(sys.platform, _linux_program)
    try:
        return named(path)
    except (ImportError, OSError, subprocess.TimeoutExpired, configparser.Error):
        return ""
