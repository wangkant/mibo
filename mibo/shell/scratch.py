"""Each chat's scratch folder: the app's own place where the model checks, drafts and makes files with no question,
as Claude Code's scratchpad and Codex's workspace-write sandbox are. It is <temp>/mibo-scratch/<home>/<chat>, not in
the home, since PowerShell lists each folder above a path and the home's guard refuses such listings; off Windows, where
accounts may share the temporary folder, each account has its own, closed to the others. A folder is removed at start
after KEPT_S unchanged, oldest first past MOST_BYTES, and with its chat; links are never followed."""
from __future__ import annotations

import contextlib
import hashlib
import os
import stat
import sys
import tempfile
import time
from pathlib import Path

from mibo.text.channels import PRIVATE_FILES, file_name

# Where the chats' scratch folders of every home on this computer are, by its real name (a short 8.3 name or a link
# in the temporary folder's path would make each folder look as if it stood for another place).
BASE = Path(os.path.realpath(tempfile.gettempdir())) / (
    "mibo-scratch" if sys.platform == "win32" else f"mibo-scratch-{os.getuid()}")
# How long a chat's scratch folder is kept with nothing changed in it [own choice: spill.KEPT_S, the app's other files
# kept for the model], and how much all of them may hold before the oldest go [own choice: the temporary folder is
# often on a system drive with little room].
KEPT_S = 7 * 86400
MOST_BYTES = 1 << 30
# The most items a survey walks; a folder holding more is not taken as inside [own choice].
SURVEY_MOST = 5000
# What a run keeps for itself, not a file anyone made: Python's compiled modules, and the workshop's settings (workshop.py).
WORKSHOP = ".workshop"
OWN = {"__pycache__", WORKSHOP}
# Codex's offline environment for its sandbox on Windows (codex-rs/windows-sandbox-rs/src/env.rs,
# apply_no_network_to_env): every proxy at the discard port, where nothing listens, and package managers offline.
# NO_PROXY is empty, where Codex leaves loopback out, so this computer's own services are not reached either, as the
# hardening blocks loopback (netguard.py). Windows' variables are one whatever their case.
CLOSED = "http://127.0.0.1:9"
OFFLINE = {"HTTP_PROXY": CLOSED, "HTTPS_PROXY": CLOSED, "ALL_PROXY": CLOSED, "NO_PROXY": "", "PIP_NO_INDEX": "1",
           "PIP_DISABLE_PIP_VERSION_CHECK": "1", "NPM_CONFIG_OFFLINE": "true", "CARGO_NET_OFFLINE": "true",
           "GIT_ALLOW_PROTOCOL": "file"}


def root(home) -> Path:
    """The scratch folders of one home's chats, named from the home's own path."""
    return BASE / hashlib.sha256(os.path.normcase(os.path.abspath(home)).encode("utf-8")).hexdigest()[:16]


def folder(home, conversation: str) -> Path:
    """The chat's scratch folder, named from the chat (channels.file_name)."""
    return root(home) / file_name(conversation)


def private(home) -> list[str]:
    """The scratch folders of the home's temporary chats."""
    return [entry.path for entry in _listed(root(home)) if entry.name.startswith(PRIVATE_FILES)]


def _reparse(info: os.stat_result) -> bool:
    """A link, a junction or another reparse point: it may stand for a place elsewhere."""
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0)
                                                 & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _own() -> bool:
    """BASE there and this account's alone; False when another account put something in its place."""
    if sys.platform == "win32":
        return True
    with contextlib.suppress(FileExistsError):
        BASE.mkdir(mode=0o700)
    info = os.lstat(BASE)
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid():
        return False
    if stat.S_IMODE(info.st_mode) != 0o700:
        os.chmod(BASE, 0o700)
    return True


def made(home, conversation: str) -> str:
    """The chat's scratch folder, made where it is missing with the low label that lets a command of the scratch tier
    write there and nowhere else. Its path; "" when something other than a plain folder is there."""
    place = folder(home, conversation)
    if not _own():
        return ""
    try:
        info = os.lstat(place)
    except FileNotFoundError:
        place.mkdir(parents=True)
        if sys.platform == "win32":
            from mibo.shell import confine  # noqa: PLC0415 start
            confine.label(str(place), confine.LOW_LABEL)
        info = os.lstat(place)
    if _reparse(info) or not stat.S_ISDIR(info.st_mode):
        return ""
    return str(place)


def inside(path: str, place: str, write: bool) -> bool:
    """A `norm`ed path in the `norm`ed scratch folder `place`; for a change, strictly inside it."""
    return (path == place and not write) or path.startswith(place.rstrip("\\/") + os.sep)


def walk(place: str):
    """Everything inside `place` as (path, its own stat), parents first; a reparse point is given, never entered.
    None as the path when a folder cannot be listed."""
    stack = [place]
    while stack:
        try:
            with os.scandir(stack.pop()) as entries:
                listed = list(entries)
        except OSError:
            yield None, None
            continue
        for entry in listed:
            try:
                info = os.lstat(entry.path)
            except OSError:
                yield None, None
                continue
            yield entry.path, info
            if stat.S_ISDIR(info.st_mode) and not _reparse(info):
                stack.append(entry.path)


def survey(place: str) -> dict[str, tuple[int, int]] | None:
    """Every file in the folder, at any depth, by its path: (size, time of its last change). None when the folder may
    stand for a place outside it or cannot be read whole: it holds a link, a junction or another reparse point, a
    file with a second name (a hard link, which Windows lets a program reach the other name's file through), an item
    that cannot be read, or more than SURVEY_MOST items."""
    found: dict[str, tuple[int, int]] = {}
    for n, (path, info) in enumerate(walk(place)):
        if path is None or n >= SURVEY_MOST or _reparse(info) or (not stat.S_ISDIR(info.st_mode) and info.st_nlink > 1):
            return None
        if not stat.S_ISDIR(info.st_mode):
            found[path] = (info.st_size, info.st_mtime_ns)
    return found


def changes(before: dict, after: dict) -> tuple[list[str], list[str]]:
    """(files made, files changed) between two surveys of a folder, less what a run keeps for itself (OWN)."""
    def own(path: str) -> bool:
        return not OWN.isdisjoint(Path(path).parts)

    made_ = [p for p in after if p not in before and not own(p)]
    changed = [p for p in after if p in before and after[p] != before[p] and not own(p)]
    return made_, changed


def unlabel(path: str) -> None:
    """An item moved out of a scratch folder takes the label of its new place (none), so that no command at low
    integrity changes it there; a folder's items with it. A link is left as it is."""
    if sys.platform != "win32":
        return
    from mibo.shell import confine  # noqa: PLC0415 start
    with contextlib.suppress(OSError):
        if not _reparse(os.lstat(path)):
            confine.label(path, "S:", confine.UNPROTECTED_SACL_SECURITY_INFORMATION)


def offline(env: dict) -> dict:
    """The environment of a command of the scratch tier: `env` with OFFLINE over it."""
    upper = {k.upper() for k in OFFLINE}
    return {**{k: v for k, v in env.items() if k.upper() not in upper}, **OFFLINE}


def remove(place) -> None:
    """A scratch folder removed for good, a link inside as itself, never what it points to (files.destroy)."""
    from mibo.shell.files import destroy  # noqa: PLC0415 cycle
    destroy([str(place)])


def forget(home, conversation: str) -> None:
    """The scratch folder of a chat that is deleted goes with it."""
    remove(folder(home, conversation))


def _listed(path) -> list:
    try:
        with os.scandir(path) as entries:
            return list(entries)
    except OSError:
        return []


def prune(now: float | None = None) -> list[str]:
    """At the app's start: the chats' scratch folders, of every home on this computer, that nothing changed in for
    KEPT_S are removed, then the oldest while all of them hold more than MOST_BYTES. The folders removed."""
    now = time.time() if now is None else now
    rows = []
    entries = []
    for home in _listed(BASE) if _own() else ():
        if home.is_dir(follow_symlinks=False):
            entries += _listed(home.path)
    for entry in entries:
        try:
            info = os.lstat(entry.path)
        except OSError:
            continue
        newest, size = info.st_mtime, 0
        if stat.S_ISDIR(info.st_mode) and not _reparse(info):
            for path, inner in walk(entry.path):
                if path is not None:
                    newest, size = max(newest, inner.st_mtime), size + (0 if stat.S_ISDIR(inner.st_mode) else inner.st_size)
        rows.append((newest, size, entry.path))
    rows.sort()
    total, gone = sum(r[1] for r in rows), []
    for newest, size, path in rows:
        if now - newest > KEPT_S or total > MOST_BYTES:
            remove(path)
            if not os.path.lexists(path):
                total -= size
                gone.append(path)
    return gone
