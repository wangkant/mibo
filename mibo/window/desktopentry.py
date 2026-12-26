"""Mibo on a Linux desktop, in the applications menu and among what starts at sign-in: a .desktop file each
(freedesktop.org, Desktop Entry and Desktop Application Autostart specifications). The desktop also takes the window's
name and icon from the first."""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

from mibo.store.storage import atomic_write_text

LINUX = sys.platform.startswith("linux")
# The entry's file name and the window's class, by which the desktop knows the window for this entry's.
ID, NAME = "com.github.wangkant.mibo", "Mibo"
ICON = Path(__file__).parents[1] / "static" / "app.png"


def _folder(variable: str, usual: str) -> Path:
    named = os.environ.get(variable, "")
    # The specification: a relative path here is ignored.
    return Path(named) if os.path.isabs(named) else Path.home() / usual


def menu() -> Path:
    return _folder("XDG_DATA_HOME", ".local/share") / "applications" / f"{ID}.desktop"


def login(suffix: str = "") -> Path:
    return _folder("XDG_CONFIG_HOME", ".config") / "autostart" / f"{ID}{suffix}.desktop"


def _quoted(argument: str) -> str:
    """One argument of Exec: quoted with what a shell reads inside quotes escaped, a percent sign doubled, and then every
    backslash doubled as in any value of the file."""
    return ('"' + re.sub(r'(["`$\\])', r"\\\1", argument) + '"').replace("%", "%%").replace("\\", "\\\\")


def entry(command: list[str]) -> str:
    # TryExec: an environment that was deleted takes its entry out of the menu.
    return "\n".join(("[Desktop Entry]", "Type=Application", f"Name={NAME}", f"Exec={' '.join(map(_quoted, command))}",
                      f"TryExec={command[0]}", f"Icon={ICON}", "Terminal=false", "Categories=Utility;",
                      f"StartupWMClass={NAME}", ""))


def write(path: Path, command: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(path, entry(command))


def same(path: Path, command: list[str]) -> bool:
    return path.read_text(encoding="utf-8") == entry(command)
