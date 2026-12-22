"""Something on this computer shown to the person in the system's own programs: a file or a folder opened, as a double
click does, and a file selected in its folder (open(1) on macOS; xdg-open(1) and the file manager's
org.freedesktop.FileManager1 on Linux)."""
from __future__ import annotations

import errno
import os
import subprocess
import sys
from pathlib import Path

# Seconds an opener has to say that it failed. One still at work then has opened it: macOS may be asking about a
# downloaded file, and xdg-open may stay until the program closes.
ANSWER_S = 10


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
        subprocess.Popen(["explorer.exe", "/select,", os.path.normpath(path)])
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
