"""Each chat's scratch folder: the app's own place where the model checks, drafts and makes files with no question,
as Claude Code keeps a session-specific scratchpad directory for temporary files without permission prompts, and as
Codex's workspace-write sandbox "can read files, make edits, and run commands in the working directory
automatically" and "asks for approval to edit files outside the workspace or to run commands that require network
access" (developers.openai.com/codex, Agent approvals and security).

The folder is <temp>/mibo-scratch/<home>/<chat>, in this computer's temporary folder as Claude Code's scratchpad is,
made on the chat's first step there (`made`), and a step that names no folder starts in it (shell/panel.py
`Shell.cwd_for`). It is not in the home: the home's guard refuses the app's commands even a listing of it
(guards.py), and PowerShell lists each folder above a path to resolve it (Set-Location, Move-Item, Rename-Item), so
a folder inside the home cannot be worked in without opening the home's listing to every command.

Inside it a step needs no question, even after the chat read outside material, while all of this holds
(`Shell._scratch_only`): every place the step names is inside the folder; the folder holds no link, junction or file
with a second name (`survey`); its code is Python or PowerShell whose text names no place outside (code.places); it
starts no program and reaches no network, whoever wrote its code; and Windows' own limits are on, the guards of the
person's secrets among them (guards.py). It then runs in the "scratch" tier (confine.py): low integrity, with only this
folder (labelled low here) and its own temporary folder writable, offline, its proxies pointed at a closed port
(`offline`). Anything that reaches outside is judged as it always is.

What a step makes here is the model's working files: what it gives the person it presents (present_files), a card
under the reply and a copy in their library (shell/library.py) that outlives this folder. A copy or a move out to their
folders is a write outside, judged as one, and an item moved out loses the low label it carried here (`unlabel`).

A folder is removed at the app's start once nothing in it changed for KEPT_S, the oldest first while all of them
hold more than MOST_BYTES, and with its chat when the chat is deleted; a link inside is removed as itself, never
followed (files.destroy).
"""
from __future__ import annotations

import contextlib
import hashlib
import os
import stat
import sys
import tempfile
import time
from pathlib import Path

# Where the chats' scratch folders of every home on this computer are, by its real name (a short 8.3 name or a link
# in the temporary folder's path would make each folder look as if it stood for another place).
BASE = Path(os.path.realpath(tempfile.gettempdir())) / "mibo-scratch"
# How long a chat's scratch folder is kept with nothing changed in it [own choice: spill.KEPT_S, the app's other files
# kept for the model], and how much all of them may hold before the oldest go [own choice: the temporary folder is
# often on a system drive with little room].
KEPT_S = 7 * 86400
MOST_BYTES = 1 << 30
# The most items a survey walks; a folder holding more is not taken as inside [own choice].
SURVEY_MOST = 5000
# What a run makes for itself, not a file anyone made: Python's compiled modules.
OWN_CACHE = "__pycache__"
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
    return BASE / _named(os.path.normcase(os.path.abspath(home)))


def _named(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def folder(home, conversation: str) -> Path:
    """The chat's scratch folder, named from the chat's own name whatever characters it holds."""
    return root(home) / _named(conversation)


def _reparse(info: os.stat_result) -> bool:
    """A link, a junction or another reparse point: it may stand for a place elsewhere."""
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0)
                                                 & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def made(home, conversation: str) -> str:
    """The chat's scratch folder, made where it is missing with the low label that lets a command of the scratch tier
    write there and nowhere else. Its path; "" when something other than a plain folder is there."""
    place = folder(home, conversation)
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


def _walk(place: str):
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
    for n, (path, info) in enumerate(_walk(place)):
        if path is None or n >= SURVEY_MOST or _reparse(info) or (not stat.S_ISDIR(info.st_mode) and info.st_nlink > 1):
            return None
        if not stat.S_ISDIR(info.st_mode):
            found[path] = (info.st_size, info.st_mtime_ns)
    return found


def changes(before: dict, after: dict) -> tuple[list[str], list[str]]:
    """(files made, files changed) between two surveys of a folder, less what a run keeps for itself (OWN_CACHE)."""
    def own(path: str) -> bool:
        return OWN_CACHE in Path(path).parts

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
    for home in _listed(BASE):
        if home.is_dir(follow_symlinks=False):
            entries += _listed(home.path)
    for entry in entries:
        try:
            info = os.lstat(entry.path)
        except OSError:
            continue
        newest, size = info.st_mtime, 0
        if stat.S_ISDIR(info.st_mode) and not _reparse(info):
            for path, inner in _walk(entry.path):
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
