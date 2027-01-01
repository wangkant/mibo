"""Each turn's changes to files, kept so the person can take the whole turn back with one press.

Before a change, the file as it was is copied to runtime/checkpoints/<turn>/ and what was made or moved is listed in
turn.json. A command whose places are computed as it runs has its folders copied first (`survey`). What a change did is told
by looking again, by the files themselves, which cannot tell it from what the person saved there meanwhile: undo keeps such a
file's newer version in the Recycle Bin. Undo skips a file changed again since, a link or hard link, and a folder whose
contents changed since; a command's other effects (a program it ran, the network) are not kept."""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import posixpath
import re
import secrets
import shutil
import stat
import struct
import sys
import time
from collections import Counter
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import NamedTuple

from mibo.shell import answers, files, office, trash
from mibo.shell.acts import fills
from mibo.shell.grants import under
from mibo.shell.library import NAME_SURROGATE
from mibo.shell.paths import _matches, _wild, archive_names
from mibo.shell.scratch import SURVEY_MOST
from mibo.store.storage import atomic_write_text, read_text_waiting, remove, unlock
from mibo.system.changed import changed_at
from mibo.system.spelling import one_path, online_only

# A file larger than this is listed but not copied, so it cannot be put back [own choice: no mature source found].
KEEP_MAX = 20 * 1024 * 1024
# The most a copy of a command's folders takes, beside SURVEY_MOST items [own choice].
FOLDER_MOST = 200 * 1024 * 1024
# What is copied in a turn before a delete the Recycle Bin cannot take: up to this much, and this share of the disk's free
# space [own choice].
DELETED_MOST = 1 << 30
FREE_SHARE = 0.05
# How long after a command ended a file must have changed to be the person's own change, past a FAT disk's 2 s times.
LATE_S = 2.0
# Each chat's newest turns whose copies are kept, and how long after a turn's last change: Claude Code keeps "the 100
# most recent checkpoints in a session" and sweeps them "about 30 days after" (code.claude.com/docs, checkpointing).
# Older turns keep their list only.
TURNS_KEPT = 100
KEPT_S = 30 * 24 * 3600
# How often undo notes what is back: at each row, the record of a turn with thousands of them would take longer than the rest.
NOTED_EVERY_S = 0.2
# A text up to this long is shown whole with what changed in it, a longer one by its changed places [own choice].
WHOLE_LINES = 400
# Places a wildcard is expanded to.
EXPAND_MOST = 2000
# The order a change's rows are shown in, by what was done and whether to a folder.
SHOWN_FIRST = [("created", True), ("moved", False), ("deleted", False), ("removed", False), ("removed", True),
               ("changed", False), ("created", False), ("changed", True)]
# The turns' folders with a change under way in this process.
_UNDER_WAY: set[str] = set()
# Files copied at a time, and those found readable in this run of the app, as they stood [own choice of both numbers].
AT_ONCE, READ_MOST = 8, 50_000
_READ: dict[str, tuple] = {}


def _hash(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _linked(info: os.stat_result) -> bool:
    """Whether an lstat names another name for a file or folder: a symbolic link, or a junction (a name-surrogate
    reparse point, library.NAME_SURROGATE; a cloud file's placeholder is the file itself)."""
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_reparse_tag", 0) & NAME_SURROGATE)


def _kind(path: str) -> str:
    """What undo may write or move at `path`, so that it reaches no other path: "file" for a regular file with no
    other hard link, "folder" for a folder, "" for anything else (missing, a link, a hard link, a device), as Claude
    Code's rewind skips a path that "is, or became, a symlink, hard link, or other non-regular file"."""
    try:
        info = os.lstat(path)
    except OSError:
        return ""
    if _linked(info):
        return ""
    if stat.S_ISREG(info.st_mode):
        return "file" if info.st_nlink == 1 else ""
    return "folder" if stat.S_ISDIR(info.st_mode) else ""


class Was(NamedTuple):
    """What stands at a path: its kind ("file", "folder", "link", "other"; "none" for nothing there, "tree" a folder copied
    whole), which one it is whatever its name (device and number, () where the file system has none), its size, time and
    rights, for a file kept its content's hash and the name of its copy, and when it last changed in any way (0 unknown)."""
    kind: str
    which: tuple = ()
    size: int = 0
    mtime: int = 0
    mode: int = 0
    digest: str = ""
    copy: str = ""
    changed: int = 0

    def kept(self) -> dict:
        """What a row holds of a file besides its copy, for undo (`_stamp`)."""
        return {"mode": self.mode, "mtime": self.mtime}

    def untouched(self, now: Was) -> bool:
        """Whether nothing was written to it since, by the file system's own word."""
        return bool(self.changed) and (self.which, self.size, self.mtime, self.changed) == (now.which, now.size, now.mtime, now.changed)


def _was(info: os.stat_result, changed: int = 0) -> Was:
    kind = ("link" if _linked(info) else "folder" if stat.S_ISDIR(info.st_mode) else
            "file" if stat.S_ISREG(info.st_mode) else "other")
    return Was(kind, (info.st_dev, info.st_ino) if info.st_ino else (), info.st_size, info.st_mtime_ns,
               stat.S_IMODE(info.st_mode), changed=changed)


def _mode(was: Was) -> int:
    """A file's rights as two are compared: Windows' other bits follow the name."""
    return was.mode & stat.S_IWUSR if sys.platform == "win32" else was.mode


def _stamp(path: str, was: dict) -> None:
    """The rights and the date of `path` as its row holds them (Was.kept)."""
    if "mtime" in was:
        unlock(path)
        os.utime(path, ns=(os.stat(path).st_atime_ns, was["mtime"]))
    if "mode" in was:
        os.chmod(path, was["mode"])


def _as_changed(row: dict) -> bool:
    """Whether the file at a row's path is as the turn left it (`Turn._as_it_is`)."""
    path = row["path"]
    if _kind(path) != "file":
        return False
    if "hash" in row:
        return _hash(path) == row["hash"]
    info = os.lstat(path)
    return row.get("as") == [info.st_size, info.st_mtime_ns]


def _listing(folder: str) -> str:
    """A digest of what a folder holds: every name inside it at any depth, a link as itself, and the size and time of
    each that is not a folder; "" when it is not a folder, is a link, or cannot be read whole."""
    if _kind(folder) != "folder":
        return ""
    rows, todo = [], [folder]
    try:
        while todo:
            with os.scandir(todo.pop()) as entries:
                for entry in entries:
                    info = entry.stat(follow_symlinks=False)
                    inside = stat.S_ISDIR(info.st_mode) and not _linked(info)
                    # A folder's own time changes as undo takes out what the turn made in it; its names say the same.
                    rows.append((os.path.relpath(entry.path, folder),
                                 None if inside else (info.st_size, info.st_mtime_ns)))
                    if inside:
                        todo.append(entry.path)
    except OSError:
        return ""
    rows.sort(key=lambda row: row[0])
    # ASCII escapes, as a name may hold a lone surrogate that UTF-8 cannot encode.
    return hashlib.sha256(json.dumps(rows).encode()).hexdigest()


def _within(path: str, folder: str) -> bool:
    """Whether `path` is `folder` or inside it, by name (a link is not followed)."""
    return under(one_path(os.path.abspath(path)), one_path(os.path.abspath(folder)))


def _normal(path: str) -> str:
    return one_path(os.path.abspath(path))


def _depth(path: str) -> int:
    return path.count(os.sep)


class _Places:
    """One look at the disk. Two names that differ in case alone are what a rename changes, so a name is told as the disk
    has it (`at`), and a place by one spelling of the way to it, its links followed, with the name as given (`key`)."""

    def __init__(self) -> None:
        self.folders: dict[str, str] = {}
        self.names: dict[str, list[str]] = {}

    def at(self, path: str) -> str:
        """`path` as the disk has it, "" when nothing is there."""
        path = os.path.abspath(path)
        if not os.path.lexists(path):
            return ""
        folder, name = os.path.split(path)
        if one_path("A") == "A" or not name:
            return path
        if folder not in self.names:
            try:
                self.names[folder] = os.listdir(folder)
            except OSError:
                return path
        names = self.names[folder]
        return path if name in names else os.path.join(folder, next(
            (one for one in names if one_path(one) == one_path(name)), name))

    def key(self, path: str) -> str:
        folder, name = os.path.split(os.path.abspath(path))
        if folder not in self.folders:
            self.folders[folder] = one_path(os.path.realpath(folder))
        return os.path.join(self.folders[folder], name)

    def spelled(self, path: str) -> str:
        """A place as two are told apart, whatever the case of its name."""
        return _fold(self.key(path))


def _fold(key: str) -> str:
    """A `_Places.key` with its name's case folded too, as `_spelled` and as the way to what it holds."""
    folder, name = os.path.split(key)
    return os.path.join(folder, one_path(name))


def _up(path: str) -> Iterator[str]:
    """`path` and each folder above it."""
    while True:
        yield path
        above = os.path.dirname(path)
        if above == path:
            return
        path = above


def _spelled(path: str) -> str:
    """A path as two are told apart: links on the way to it followed, itself not."""
    return _Places().spelled(path)


def _carried(path: str, src: str, to: str) -> str:
    """Where a move of `src` to `to` takes `path`, which is `src` or inside it."""
    inside = _depth(_normal(path)) - _depth(_normal(src))
    return os.path.join(to, *os.path.abspath(path).split(os.sep)[-inside:]) if inside else to


class _Moves:
    """What a command may move, in order: (from, to) of each."""

    def __init__(self, pairs: list) -> None:
        self.pairs = pairs
        self.leaves: dict[str, list[int]] = {}
        self.lands: dict[str, list[int]] = {}
        for n, (src, to) in enumerate(pairs):
            self.leaves.setdefault(_normal(src), []).append(n)
            self.lands.setdefault(_normal(to), []).append(n)

    def origin(self, path: str, before: int) -> str:
        """Where what stands at `path` after the first `before` moves stood ahead of them all."""
        while True:
            last = max((n for place in _up(_normal(path)) for n in self.lands.get(place, ()) if n < before), default=None)
            if last is None:
                return path
            path, before = _carried(path, *reversed(self.pairs[last])), last

    def stops(self, path: str, since: int = 0) -> Iterator[str]:
        """Where what stands at `path` is, then after each of the moves from the one numbered `since` on that takes it."""
        while True:
            yield path
            first = min((n for place in _up(_normal(path)) for n in self.leaves.get(place, ()) if n >= since), default=None)
            if first is None:
                return
            path, since = _carried(path, *self.pairs[first]), first + 1

    def ends(self) -> dict[str, list[str]]:
        """Where they may leave each thing they take: {from: [to, the likeliest first]}. Into a folder the same command
        made, an item lands inside it by its own name."""
        ends = {self.origin(src, n): list(self.stops(to, n + 1))[-1] for n, (src, to) in enumerate(self.pairs)}
        landed = {src: os.path.join(to, os.path.basename(src.rstrip("\\/"))) for src, to in ends.items()}
        return {src: [landed[src], to] if os.path.isdir(to) and os.path.lexists(landed[src]) else [to]
                for src, to in ends.items()}


def _late(path: str, ended: float) -> bool:
    try:
        return bool(ended) and os.path.getmtime(path) > ended + LATE_S
    except FileNotFoundError:
        # The person's own programs go on working there.
        return False


def _free(path: str) -> str:
    """`path`, or where something is there a free name beside it: "name (2).ext"."""
    (stem, ext), n, name = os.path.splitext(path), 1, path
    while os.path.lexists(name):
        n += 1
        name = f"{stem} ({n}){ext}"
    return name


def _place(row: dict) -> str:
    """Where what a row made or moved stands: undo sets one aside, or finds it with the folder it moved back ("now")."""
    now = row.get("now", "")
    return now if now and os.path.lexists(now) else row.get("dest", row["path"])


def _as_left(item: dict) -> bool:
    """Whether a folder the turn made holds now what it held when the turn last saw it (`Turn.after`)."""
    return bool(item.get("listing")) and _listing(_place(item)) == item["listing"]


# ---------------------------------------------------------------- a folder as it is now

@dataclass
class Survey:
    """What is below `roots` now: its plain files, its folders, the links (never followed), and in `left_out` what a copy
    does not hold: the links, a file with a second name, with `whole` false what tools make again (`_remade`), and first
    those `shut`: a file another program holds for itself, one or a folder they have no right to read, and one kept online
    only, which a copy would download. With `names`, for a command that only gives files other names, no file is copied:
    which file is which tells its name back."""
    roots: list[str]
    whole: bool = True
    names: bool = False
    files: list[str] = field(default_factory=list)
    folders: list[str] = field(default_factory=list)
    links: list[str] = field(default_factory=list)
    left_out: list[str] = field(default_factory=list)
    shut: list[str] = field(default_factory=list)
    # What stands at each of these paths and at the roots.
    stood: dict[str, Was] = field(default_factory=dict)


def _remade(folder: str) -> bool:
    """A folder tools fill again from the rest: npm's packages, a Python environment, Python's cache, Git's objects."""
    name, holder = os.path.basename(folder), os.path.basename(os.path.dirname(folder))
    return name in ("node_modules", "__pycache__") or (holder, name) == (".git", "objects") or os.path.isfile(
        os.path.join(folder, "pyvenv.cfg"))


def _readable(path: str, was: Was) -> bool:
    if _READ.get(path) == was:
        return True
    try:
        with open(path, "rb"):
            pass
    except OSError:
        return False
    if len(_READ) >= READ_MOST:
        _READ.clear()
    _READ[path] = was
    return True


def _below(seen: Survey) -> Iterator[os.stat_result]:
    """Fills `seen` item by item, with each one's own stat; OSError for one of its roots that cannot be listed."""
    stack = list(seen.roots)
    seen.stood.update((root, _was(os.lstat(root))) for root in seen.roots)
    while stack:
        folder = stack.pop()
        answers.at(folder)
        try:
            with os.scandir(folder) as entries:
                listed = [(entry.path, os.lstat(entry.path)) for entry in entries]
        except OSError:
            if folder in seen.roots:
                raise
            seen.shut.append(folder)
            continue
        for path, info in listed:
            seen.stood[path] = _was(info, changed_at(path, info) if stat.S_ISREG(info.st_mode) else 0)
            if _linked(info):
                seen.links.append(path)
                seen.left_out.append(path)
            elif stat.S_ISDIR(info.st_mode):
                if not seen.whole and _remade(path):
                    seen.left_out.append(path)
                else:
                    seen.folders.append(path)
                    stack.append(path)
            elif stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                seen.files.append(path)
            else:
                seen.left_out.append(path)
            yield info


def survey(folders: list[str], names: bool = False) -> Survey | None:
    """What a copy of `folders` takes: all below them, or all but what tools make again; with `names` allowed, else their
    files' names alone, whatever their size. None when none fits FOLDER_MOST and SURVEY_MOST, and when one of the folders
    itself cannot be read. A file nobody can read, or one kept online only, is left out alone (Survey.shut)."""
    real = list(dict.fromkeys(os.path.realpath(folder) for folder in folders))
    roots = [folder for folder in real if not any(_within(folder, other) for other in real if other != folder)]
    for seen in (Survey(roots), Survey(roots, False), *([Survey(roots, names=True)] if names else [])):
        size = 0
        try:
            for n, info in enumerate(_below(seen), 1):
                size += info.st_size if stat.S_ISREG(info.st_mode) and not online_only(info) else 0
                if n > SURVEY_MOST or (not seen.names and size > FOLDER_MOST):
                    break
            else:
                return seen if seen.names else _shut_out(seen)
        except OSError:
            return None
    return None


def _shut_out(seen: Survey) -> Survey:
    """`seen` with the files a copy cannot read set apart, and all those shut first among what is left out."""
    with ThreadPoolExecutor(AT_ONCE) as pool:
        open_ = list(pool.map(lambda path: not online_only(os.lstat(path)) and _readable(path, seen.stood[path]), seen.files))
    seen.shut += [path for path, reads in zip(seen.files, open_) if not reads]
    seen.files = [path for path, reads in zip(seen.files, open_) if reads]
    seen.left_out = [*seen.shut, *seen.left_out]
    return seen


def glance(folder: str) -> dict[str, tuple] | None:
    """The size and time of all that is below a folder, to tell whether anything there changed; None past SURVEY_MOST items."""
    found, stack = {}, [folder]
    while stack and len(found) <= SURVEY_MOST:
        with contextlib.suppress(OSError), os.scandir(stack.pop()) as entries:
            for entry in entries:
                info = os.lstat(entry.path)
                found[entry.path] = (info.st_size, info.st_mtime_ns)
                if entry.is_dir(follow_symlinks=False) and not _linked(info):
                    stack.append(entry.path)
    return found if len(found) <= SURVEY_MOST else None


def _plain_size(path: str) -> int | None:
    """The bytes of a plain file, or of a folder of plain files; None when a copy of it would not be all of it."""
    if _kind(path) != "folder":
        return os.path.getsize(path) if _kind(path) == "file" and not online_only(os.lstat(path)) else None
    seen, size = Survey([path]), 0
    try:
        for info in _below(seen):
            size += info.st_size if stat.S_ISREG(info.st_mode) else 0
            if seen.left_out or online_only(info) or size > DELETED_MOST:
                return None
    except OSError:
        return None
    # A folder in it that cannot be listed would be in no copy.
    return None if seen.shut else size


# ---------------------------------------------------------------- the Recycle Bin

def _filetime(ft: int) -> float:
    return (ft - 116444736000000000) / 1e7


def _bin_records(drive: str, since: float = 0.0) -> Iterator[tuple[str, Path, float]]:
    """The records ($I files) in the Recycle Bin of `drive` written at or after `since`: the path each item was deleted
    from, the record, and when it was deleted. Only the person's own folder of the bin can be read, so only theirs are
    found."""
    try:
        folders = list(Path(drive + "\\$Recycle.Bin").iterdir())
    except OSError:
        return
    for folder in folders:
        try:
            infos = [Path(entry.path) for entry in os.scandir(folder)
                     if entry.name.startswith("$I") and entry.stat().st_mtime >= since]
        except OSError:
            continue
        for info in infos:
            try:
                data = info.read_bytes()
            except OSError:
                continue
            version, _, when = struct.unpack("<qqq", data[:24])
            if version == 2:
                count = struct.unpack("<i", data[24:28])[0]
                original = data[28:28 + 2 * count].decode("utf-16-le", errors="replace").rstrip("\0")
            else:
                original = data[24:24 + 520].decode("utf-16-le", errors="replace").split("\0")[0]
            yield original, info, _filetime(when)


def _bin_entries(path: str) -> list[tuple[Path, float]]:
    """The Recycle Bin's records of items deleted from `path`, with the time each was deleted."""
    return [(info, when) for original, info, when in _bin_records(os.path.splitdrive(os.path.abspath(path))[0])
            if os.path.normcase(original) == os.path.normcase(path)]


def in_bin(path: str, since: float = 0.0) -> Path | None:
    """The bin's record of `path` deleted at or after `since` (the first: a later one is of what was made there anew),
    or None. Off Windows, where trash.move has just put it."""
    if sys.platform != "win32":
        return Path(trash.PLACED[path]["place"]) if path in trash.PLACED else None
    entries = [e for e in _bin_entries(path) if e[1] >= since - 2]
    return min(entries, key=lambda e: e[1])[0] if entries else None


def unrecycle(path: str, since: float = 0.0, place: str = "", mark: str = "") -> bool:
    """Puts `path` back from the Recycle Bin as Explorer's Restore does: its $R item moved back to where it was,
    its $I record, `place`, removed. Off Windows `place` is where it lies in the Trash, told by its `mark` (trash.mark).
    False when it is not in the bin, something is at `path` now, or macOS keeps its Trash closed to the app."""
    if sys.platform != "win32":
        if not place or trash.mark(place) != mark or os.path.lexists(path):
            return False
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            files.relocate(place, path)
        except OSError:
            return False
        trash.restored(place)
        return True
    # A turn an earlier version listed has no place.
    info = Path(place) if place else in_bin(path, since)
    if info is None or not info.exists() or os.path.lexists(path):
        return False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    os.rename(info.with_name("$R" + info.name[2:]), path)
    info.unlink()
    return True


class _Gone:
    """What a change sent to the bin, and what it deleted for good (`ended`, by the place of each, what stood there then with
    its copy in `room`; `inside`, which of the things known before stood where in those): `rows`, by the place each item went
    from (`_Places.spelled`)."""

    def __init__(self, places: _Places, room: Path, binned: dict[str, dict], ended: dict[str, Was], inside: dict[str, tuple],
                 at: float) -> None:
        self.places, self.room, self.inside = places, room, inside
        # The copy of a folder holds what was deleted in it.
        ended = {path: was for path, was in ended.items() if not any(
            other.copy and one != path and _within(path, one) for one, other in ended.items())}
        self.paths = {self.places.spelled(path): path for path in (*binned, *ended)}
        self.ended = {self.places.spelled(path): was for path, was in ended.items()}
        self.rows = {self.places.spelled(path): {"op": "deleted", "path": path, "at": at, **place}
                     for path, place in binned.items()}
        self.rows.update({self.places.spelled(path): {
            "op": "removed", "path": path, "before": was.copy, **({"dir": True} if was.kind == "tree" else was.kept())}
            for path, was in ended.items()})

    def held(self, path: str) -> str:
        """The item that `path` went as or in, "" when it did not."""
        return next((place for place in _up(self.places.spelled(path)) if place in self.rows), "")

    def lies(self, path: str) -> Was | None:
        """What went from `path`; None when nothing did, or nothing tells what it was."""
        held = self.held(path)
        if held in self.ended and held == self.places.spelled(path):
            return self.ended[held] if self.ended[held].copy else None
        if held in self.ended:
            item = self.ended[held].copy and str(self.room / self.ended[held].copy)
        else:
            place = held and self.rows[held].get("place", "")
            item = os.path.join(os.path.dirname(place), "$R" + os.path.basename(place)[2:]) if (
                place and sys.platform == "win32") else place
        inside = item and _carried(path, self.paths[held], item)
        if not inside or not os.path.lexists(inside):
            return None
        lies = _was(os.lstat(inside))
        # A copy is another file than the one it is of.
        return lies._replace(which=tuple(self.inside.get(self.places.spelled(path), ()))) if held in self.ended else lies

    def took(self, path: str, was: Was) -> bool:
        """Whether the thing that `was` there before went from `path`, as far as can be told."""
        held = self.held(path)
        if not held or not (self.ended[held].copy if held in self.ended else self.rows[held].get("place")):
            return bool(held)
        stands = self.lies(path)
        if stands is None:
            return False
        if was.which and (held in self.ended or stands.which[:1] == was.which[:1]):
            return stands.which == was.which
        # On another volume it is a copy; a folder's time changes with what is in it.
        return stands.kind == was.kind and (was.kind == "folder" or (stands.size, stands.mtime) == (was.size, was.mtime))

    def keep(self, path: str, was: Was) -> None:
        """What `was` before the change went from `path`: written in between, it did not go as it was."""
        held = self.held(path)
        if was.copy and held in self.ended and held == self.places.spelled(path):
            self.rows[held].update(before=was.copy, **was.kept())
        elif was.digest:
            self.rows[held].setdefault("kept", {})[_carried(path, self.paths[held], "")] = [was.digest, was.copy, was.kept()]


# ---------------------------------------------------------------- what a command will change

def _expand(act) -> list[str]:
    """The places an act names now: its wildcards expanded, else its paths."""
    if not act.wild:
        return list(act.paths)
    out = []
    for glob in act.globs:
        out += _matches(glob, EXPAND_MOST) if _wild(glob) else [glob]
    return out[:EXPAND_MOST]


def _names(archive: str, strip: int | None) -> list[str]:
    """The names an archive is unpacked under (`archive_names`); none where they cannot be told first."""
    return [posixpath.normpath(name.replace("\\", "/")) for name in archive_names(archive, strip) or []]


def _tops(archive: str, strip: int | None) -> set[str]:
    """What unpacking an archive puts in its folder: the first part of each name."""
    return {name.split("/")[0] for name in _names(archive, strip)} - {"", ".", ".."}


def unpacked(read_) -> list[str]:
    """Every place a command that unpacks archives puts something at."""
    return [os.path.join(act.dest, *name.split("/")) for act in read_.acts if act.what == "unzip" and act.dest
            for src in _expand(act) for name in _names(src, act.strip)]


def targets(read_) -> tuple[list[str], list[tuple[str, str]]]:
    """From a command's reading: (files and folders it may make or change, kept before it runs, one named again for each act
    that does; (from, to) of what it may move). Deletes need none: they go to the Recycle Bin and are listed as it runs."""
    paths, moves = [], []
    for act in read_.acts:
        if act.kind not in ("change", "overwrite", "unknown") or act.unresolved:
            continue
        if act.kind == "unknown" and not act.write:
            continue
        sources = _expand(act)
        if act.dest and act.what in ("copy", "move", "rename", "zip"):
            for src in sources:
                to = act.dest if act.what in ("rename", "zip") or not os.path.isdir(act.dest) else (
                    os.path.join(act.dest, os.path.basename(src.rstrip("\\/"))))
                paths.append(to)
                if act.what in ("move", "rename"):
                    moves.append((src, to))
        elif act.dest and act.what == "unzip":
            # A folder it makes for them is the turn's own, as one made by name is.
            paths += [] if os.path.lexists(act.dest) else [act.dest]
            for src in sources:
                paths += [os.path.join(act.dest, name) for name in _tops(src, act.strip)] or [act.dest]
        else:
            paths += sources
    return paths, moves


def computed(read_) -> list[str]:
    """The folders a command may change at places known only as it runs: the one it works in and those its acts name; []
    when every place it changes is known."""
    if not any(a.unresolved and (a.kind in ("change", "overwrite") or (a.kind == "unknown" and a.write)) for a in read_.acts):
        return []
    named = [p for a in read_.acts for p in (*a.paths, *a.listed, a.dest)]
    return list(dict.fromkeys(p for p in (read_.cwd, *named) if os.path.isdir(p)))


def handed(read_) -> list[str]:
    """What the programs of a command, whose steps nobody reads, are given: where each works and what its words name there now
    (Act.given); and of a call nobody can sort, a .NET object's own among them, all the command names."""
    given = [p for a in read_.acts if fills(a) or (a.kind in ("program", "unknown") and a.what in (
        "program", "script", "inline", "written", "unknown", "started")) for p in a.given]
    if any(a.kind == "unknown" and a.what == "unknown" and not a.given for a in read_.acts):
        given += [read_.cwd, *(p for a in read_.acts for p in (*a.paths, *a.listed, a.dest))]
    return [p for p in dict.fromkeys(given) if p and os.path.lexists(p)]


def folders_of(places: list[str]) -> list[str]:
    """`places` as folders, a file by the one it is in."""
    return list(dict.fromkeys(p if os.path.isdir(p) else os.path.dirname(p) for p in places))


def most(folders: list[str]) -> Survey | None:
    """`survey` of those of `folders` a copy can take, when it cannot take them all."""
    fit = [folder for folder in folders if survey([folder]) is not None] if len(folders) > 1 else []
    return survey(fit) if fit else None


def deleted(read_) -> list[str]:
    """What stands now of what a command's code deletes by name, past the Recycle Bin (code.py)."""
    return [p for a in read_.acts if a.what == "code_delete" for p in a.paths if os.path.lexists(p)]


def only_names(read_) -> bool:
    """Whether all a command changes is the names and folders of files, and it cannot write over one: PowerShell's Move-Item
    and Rename-Item without -Force, mv with -n."""
    changes = [a for a in read_.acts if a.kind != "command" and (a.kind != "read" or a.write)]
    over = re.search(r"\s-f", read_.command, re.I) if sys.platform == "win32" else re.search(
        r"\bmv\s+(?!(?:-\w*n\w*|--no-clobber)\s)", read_.command)
    return not over and all(a.kind == "change" and a.what in ("rename", "move", "mkdir") for a in changes)


def merged(read_) -> list[str]:
    """The folders there already that a command copies, moves or unpacks into by name, whose files it may replace."""
    acts = [a for a in read_.acts if a.what in ("copy", "move", "unzip")]
    return [p for p in targets(replace(read_, acts=acts))[0] if os.path.isdir(p)]


# ---------------------------------------------------------------- one turn

class Turn:
    """The changes of one turn: turn.json holds the list, n.before (and n.after for text) the copies, and while a change is
    under way what stood there before it ("open"), so that one the app never saw the end of can still be taken back."""

    def __init__(self, root: Path, turn: str, chat: str = ""):
        self.dir = root / turn
        self.file = self.dir / "turn.json"
        self.state = json.loads(read_text_waiting(self.file)) if self.file.exists() else {
            "started": time.time(), "items": [], "undone": False}
        # The chat it was taken in, by which it is kept (`Checkpoints.prune`) and deleted with the chat (`forget`).
        if chat and not self.state.get("chat"):
            self.state["chat"] = chat
        # What the last change, or undo, moved: (from, to, whether something stands at the first still).
        self.moved: list[tuple[str, str, bool]] = []
        self.began = time.time()
        self._start()

    def _start(self) -> None:
        self.places = _Places()
        # Before a change, by `_Places.key`: what stands there, as (path, Was); the paths where nothing does; and the places
        # the change's own reading names, told apart from what only a look finds.
        self.known: dict[str, tuple[str, Was]] = {}
        self.absent: dict[str, str] = {}
        self.told: set[str] = set()
        # What the change deletes for good, as it stood then, with its copy, and which of what was known stood where in it
        # (`keep_whole`).
        self.ended: dict[str, Was] = {}
        self.inside: dict[str, tuple] = {}
        # (from, to) of what the change may move; what a scratch step changed.
        self.moves: list[tuple[str, str]] = []
        self.touched: list[str] = []
        # What was below the folders copied for the change under way (`keep_folders`).
        self.held: Survey | None = None

    def save(self, fsync: bool = True) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        # ASCII escapes, as a path may hold a lone surrogate that UTF-8 cannot encode.
        atomic_write_text(self.file, json.dumps(self.state), fsync=fsync)

    # ------------------------------------------------------------ a change under way

    def _open(self) -> None:
        """What stands there before the change, written down first of all."""
        _UNDER_WAY.add(str(self.dir))
        held = self.held and [self.held.roots, self.held.whole, self.held.names, self.held.left_out]
        self.state["open"] = {"began": self.began, "known": self.known, "absent": self.absent, "told": sorted(self.told),
                              "moves": self.moves, "held": held, "ended": self.ended, "inside": self.inside}
        self.save()

    def recover(self) -> None:
        """Changes the app never saw the end of (it stopped, or the disk was full), the one under way and those set `aside`
        for a command in the background, listed by what stands there now."""
        if self.state.get("open") is not None and str(self.dir) not in _UNDER_WAY:
            self._restore(self.state["open"])
            self.after(destroyed=[path for path in self.ended if not os.path.lexists(path)])
        for key in list(self.state.get("aside", {})):
            if "open" not in self.state and f"{self.dir}#{key}" not in _UNDER_WAY:
                self.rejoin(key)
                self.after(destroyed=[path for path in self.ended if not os.path.lexists(path)])

    def _restore(self, left: dict) -> None:
        """The change under way as `_open` wrote it down."""
        def read(was: list) -> Was:
            return Was(was[0], tuple(was[1]), *was[2:])
        self.began, self.absent, self.told, self.moves = left["began"], left["absent"], set(left["told"]), left["moves"]
        self.known = {key: (path, read(was)) for key, (path, was) in left["known"].items()}
        self.ended, self.inside = {path: read(was) for path, was in left["ended"].items()}, left["inside"]
        if left["held"]:
            roots, whole, names, out = left["held"]
            self.held = Survey(roots, whole, names, left_out=out)

    def aside(self, key: str) -> None:
        """The change under way goes on in the background (jobs.py): its record waits under `key` for `rejoin`, and the
        turn's next change opens its own meanwhile."""
        self.state.setdefault("aside", {})[key] = self.state.pop("open")
        self.save()
        _UNDER_WAY.discard(str(self.dir))
        _UNDER_WAY.add(f"{self.dir}#{key}")

    def rejoin(self, key: str) -> None:
        """The change set `aside` under `key`, whose command has ended, under way again here: put_back and after come next."""
        left = self.state["aside"].pop(key)
        if not self.state["aside"]:
            del self.state["aside"]
        _UNDER_WAY.discard(f"{self.dir}#{key}")
        self._restore(left)
        self._open()

    def _copy(self, path: str, tag: str, most: int | None = None) -> str:
        """A copy of the file at `path` in the turn's folder, or "" when it is too large to keep (`most`, else KEEP_MAX).
        The copy itself is never read-only, as it goes once it is old; undo makes the file so again (`_stamp`)."""
        if os.path.getsize(path) > (KEEP_MAX if most is None else most):
            return ""
        # Not the time alone: Windows' clock gives two small files copied in a row the same.
        name = f"{time.time_ns()}{secrets.token_hex(4)}.{tag}"
        if not self.file.exists():
            # The copies are found by it, also when the app ends in the middle of the step.
            self.save()
        shutil.copy2(path, self.dir / name)
        unlock(self.dir / name)
        return name

    def before(self, paths: list[str], moves: list[tuple[str, str]] = ()) -> None:
        """Called before a change to `paths`, one named again for each act that writes it: each as it is now (a file is
        copied), and where each thing stands that the change may move. OSError when a file cannot be copied; nothing may then
        be changed."""
        if self.held is None:
            self.recover()
        self.began, disk = time.time(), _Places()
        self.moves = [[disk.at(src) or src, to] for src, to in moves]
        way = _Moves(self.moves)
        # What a move or another act writes over may be what an earlier move brought there: it is copied where it stands.
        written = Counter(paths) - Counter(to for _, to in moves)
        self.keep([*paths, *(way.origin(to, n) for n, (_, to) in enumerate(self.moves)),
                   *(way.origin(path, len(moves)) for path in written)])
        for n, (src, _) in enumerate(self.moves):
            place = disk.at(way.origin(src, n))
            if place:
                key = self.places.key(place)
                self.known.setdefault(key, (place, _was(os.lstat(place))))
                self.told.add(key)
        self._open()

    def keep(self, paths: list[str]) -> None:
        """Each of `paths` as it is now (a file is copied), within the change under way; when it began stays, which
        undo finds what went to the bin by."""
        disk = _Places()
        for path in dict.fromkeys(paths):
            place = disk.at(path)
            key = self.places.key(place or path)
            self.told.add(key)
            if not place:
                self.absent[key] = path
            elif key not in self.known:
                was = _was(os.lstat(place))
                if os.path.isfile(place):
                    # Through a link the file it leads to is changed, which undo leaves (`_kind`).
                    was = was._replace(digest=_hash(place), copy=self._copy(place, "before") if was.kind == "file" else "")
                self.known[key] = (place, was)

    def keep_folders(self, seen: Survey) -> None:
        """Every file of `seen` copied, before all else of the change under way, so that `after` finds what a command
        did below its folders; one nothing was written to since the turn copied it last keeps that copy. OSError when one cannot
        be copied, but for one shut since it was looked at, which is left out too."""
        self.recover()
        self.held = seen
        spare = {key: Was(was[0], tuple(was[1]), *was[2:]) for key, was in self.state.pop("spare", {}).items()}
        self.save()

        def copied(path: str) -> Was | None:
            was = seen.stood[path]
            last = spare.get(self.places.key(path))
            if last is not None and last.untouched(was):
                return last
            try:
                return was._replace(digest=_hash(path), copy=self._copy(path, "before", FOLDER_MOST))
            except PermissionError:
                return None
        whole = [] if seen.names else seen.files
        with ThreadPoolExecutor(AT_ONCE) as pool:
            kept = dict(zip(whole, pool.map(copied, whole)))
        gone = [path for path, was in kept.items() if was is None]
        seen.files, seen.shut = [path for path in seen.files if path not in gone], [*seen.shut, *gone]
        seen.left_out = [*gone, *seen.left_out]
        self.known.update({self.places.key(path): (path, kept.get(path) or was) for path, was in seen.stood.items()})
        used = {was.copy for was in kept.values() if was is not None}
        remove(self.dir / was.copy for was in spare.values() if was.copy not in used)

    def let_go(self) -> None:
        """The copies kept for the turn's next command alone (`after`) go, as the turn is over."""
        spare = self.state.pop("spare", None)
        if spare:
            self.save()
            remove(self.dir / was[6] for was in spare.values())

    def skip(self, path: str) -> None:
        """What was made at `path` is not the change's to take back."""
        self.absent.pop(self.places.key(path), None)

    def put_back(self, runs: Callable[[str], bool], stay: list[str] = ()) -> tuple[list[str], list[str]]:
        """What a command left below its copied folders at a place that `runs` says runs by itself: (what was there before,
        as it was again; what is new there, moved to the Recycle Bin or, where none takes it, given another name). What came
        with its whole project, copied, moved or named anew, stays, and so do the files to `stay`, which a review passed.
        Before `after`."""
        if self.held is None:
            return [], []
        now, places, back, out = self._now(), _Places(), [], []
        by_itself = {path: was for path, was in self.known.values() if was.kind == "file" and runs(_normal(path))}
        alike = {(one_path(os.path.basename(path)), was.digest) for path, was in by_itself.items() if was.digest}
        source_of = {(was.which, was.size, was.mtime): path for path, was in self.known.values() if was.which}
        stays = set(map(places.key, stay))
        for path in [*now.files, *now.links]:
            key, stands = places.key(path), now.stood[path]
            if not runs(_normal(path)) or key in stays:
                continue
            if key in self.known:
                was = self.known[key][1]
                if was.digest and _hash(path) != was.digest:
                    self._put_back(was.copy, path, was.kept())
                    back.append(path)
                continue
            source = source_of.get((stands.which, stands.size, stands.mtime))
            known = source in by_itself or (stands.kind == "file" and (one_path(os.path.basename(path)), _hash(path)) in alike)
            if known and self._new_project(path):
                continue
            if source and not os.path.lexists(source):
                os.rename(path, source)
                back.append(source)
            elif stands.kind == "link":
                files.destroy([path])
                out.append(path)
            else:
                if not files.recycle([path]):
                    os.rename(path, _free(path))
                out.append(path)
        return back, out

    def _new_project(self, path: str) -> bool:
        """Whether `path` lies in a new folder of a plain name, not in one such as .git that was made in a folder there
        already."""
        there = set(map(_spelled, (*self.held.roots, *self.held.folders)))
        while _spelled(os.path.dirname(path)) not in there and os.path.dirname(path) != path:
            path = os.path.dirname(path)
        return os.path.isdir(path) and not os.path.basename(path).startswith(".")

    def _now(self) -> Survey:
        """What is below the copied folders now, as far as it can be listed."""
        now = Survey([root for root in self.held.roots if os.path.isdir(root)], self.held.whole)
        with contextlib.suppress(OSError):
            for _ in _below(now):
                pass
        return now

    def room_for(self, paths: list[str]) -> bool:
        """Whether `paths`, each a plain file or a folder of plain files, may be copied before they are deleted for
        good: with what the turn copied so, within DELETED_MOST and FREE_SHARE of the disk's free space."""
        sizes = [_plain_size(path) for path in paths]
        if None in sizes:
            return False
        self.dir.parent.mkdir(parents=True, exist_ok=True)
        return self.state.get("copied", 0) + sum(sizes) <= DELETED_MOST and sum(sizes) <= FREE_SHARE * shutil.disk_usage(
            self.dir.parent).free

    def keep_whole(self, path: str) -> bool:
        """`path`, which is about to be deleted for good, copied first when there is `room_for` it; whether it was."""
        try:
            if not self.room_for([path]):
                return False
            size, was = _plain_size(path), _was(os.lstat(path))
            if os.path.isdir(path):
                was = was._replace(kind="tree", copy=f"{time.time_ns()}{secrets.token_hex(4)}.before")
                self.save()
                shutil.copytree(path, self.dir / was.copy)
                things = {known.which for _, known in self.known.values() if known.which}
                for folder, folders, names in os.walk(path) if things else ():
                    for place in (os.path.join(folder, name) for name in folders + names):
                        which = _was(os.lstat(place)).which
                        self.inside.update({self.places.spelled(place): which} if which in things else {})
            else:
                was = was._replace(copy=self._copy(path, "before", DELETED_MOST))
            self.state["copied"] = self.state.get("copied", 0) + size
            self.ended[path] = was
            self._open()
            return True
        except OSError:
            self.ended.pop(path, None)
            return False

    def noticed(self, made: list[str], changed: list[str]) -> None:
        """Files a step in a scratch folder made or changed that its reading could not name (its code wrote them,
        scratch.changes), listed by `after` as a command's are; with no copy from before, what was changed there is
        not put back."""
        self.absent.update({self.places.key(path): path for path in made if self.places.key(path) not in self.known})
        self.touched += [path for path in changed if self.places.key(path) not in self.known]

    # ------------------------------------------------------------ what it did

    def after(self, *, recycled: list[str] = (), destroyed: list[str] = (), ended: float = 0.0) -> int:
        """Called after the change: what was made, changed, moved, moved to the bin or deleted for good is listed, told by
        what stood at each place before and stands there now, never by the command's word alone (`_told`); how many. A file
        only the look found, changed after the command `ended`, is the person's: listed with nothing to know it by, so undo
        leaves it. On a full disk the list waits for `recover`."""
        # What went to the bin to make way for a new one of its name, as an unzip over it does, is changed: its copy gives it back.
        recycled = [path for path in recycled if not (
            os.path.lexists(path) and self.known.get(self.places.key(path), ("", Was("none")))[1].copy)]
        items = self.state["items"]
        step = max((item.get("step", n) for n, item in enumerate(items)), default=-1) + 1
        now = self._now() if self.held is not None else None
        late = [path for path in now.files if _late(path, ended)] if now is not None else []
        rows = self._told(now, recycled, destroyed)
        self.moved = [(row["path"], row["dest"], os.path.lexists(row["path"])) for row in rows if row["op"] == "moved"]
        added, merged = len(items), 0
        for row in sorted(rows, key=lambda row: SHOWN_FIRST.index((row["op"], bool(row.get("dir"))))):
            if row["op"] in ("created", "changed") and not row.get("dir") and not row.get("covered"):
                if not (row.get("looked") and _late(row["path"], ended)):
                    self._as_it_is(row)
                if self._merged(row, items, step):
                    merged += 1
                    continue
            items.append({**row, "step": step})
        # What a folder the turn made holds after each step, the turn's own work in it included, is what undo takes;
        # one a later step sent to the bin or renamed keeps what it held last, for when undo puts it back.
        for item in items:
            if item["op"] != "created" or not item.get("dir"):
                continue
            if os.path.lexists(item["path"]):
                item["listing"] = "" if any(_within(path, item["path"]) for path in late) else _listing(item["path"])
                item.pop("gone", None)
            else:
                item["gone"] = True
        # Of what was copied before a command, only what changed stays, and until the turn ends its folders' files for the next.
        used = {name for item in items for name in (item.get("before"), item.get("after"),
                                                    *(copy for _, copy, _ in item.get("kept", {}).values()))}
        spare = {key: was for key, (_, was) in self.known.items() if self.held is not None and was.kind == "file" and was.changed
                 and was.copy and was.copy not in used}
        if spare:
            self.state["spare"] = spare
        used |= {was.copy for was in spare.values()}
        unused = [was for was in (*(was for _, was in self.known.values()), *self.ended.values())
                  if was.copy and was.copy not in used]
        self._start()
        _UNDER_WAY.discard(str(self.dir))
        opened = self.state.pop("open", None)
        if items or spare or opened is not None:
            try:
                self.save()
            except OSError:
                return len(items) - added + merged
        remove(self.dir / was.copy for was in unused if was.kind == "file")
        files.destroy([str(self.dir / was.copy) for was in unused if was.kind == "tree"])
        return len(items) - added + merged

    @staticmethod
    def _merged(row: dict, items: list[dict], step: int) -> bool:
        """A file made or changed earlier in the turn, and moved or deleted by nothing since, stays one row: its first state,
        its latest."""
        def touches(item: dict) -> bool:
            whole = item["op"] in ("moved", "deleted", "removed")
            return any(row["path"] == place or (whole and row["path"].startswith(place + os.sep))
                       for place in (item["path"], item.get("dest", item["path"])))
        prior = next(filter(touches, reversed(items)), None)
        if prior is None or prior["op"] not in ("created", "changed") or prior.get("step", -1) == step or any(
                prior.get(key) for key in ("dir", "covered", "back")):
            return False
        content = row["op"] == "created" or "before" in row
        if content and prior["op"] == "changed":
            prior.setdefault("before", row.get("before", ""))
        latest = ("hash", "as", "looked", *(["after"] if content else []))
        for key in latest:
            prior.pop(key, None)
        prior.update({key: row[key] for key in latest if key in row})
        return True

    def _binned(self, paths: list[str]) -> dict[str, dict]:
        """Where each of `paths`, deleted in this change, lies in the bin, told from any other of its name: what undo
        gives back is what was deleted, also when another was made there and deleted since."""
        if sys.platform != "win32":
            return {path: trash.PLACED.pop(path, {}) for path in paths}
        spent = {item.get("place") for item in self.state["items"]}
        found: dict[str, list] = {}
        for drive in {os.path.splitdrive(os.path.abspath(path))[0] for path in paths}:
            # A FAT disk's times are 2 s apart; the time in a record is the system's, whose clock moves in steps.
            for original, info, when in _bin_records(drive, self.began - 2):
                if when >= self.began - 0.1 and str(info) not in spent:
                    found.setdefault(os.path.normcase(original), []).append((when, str(info)))
        return {path: {"place": min(found[os.path.normcase(path)])[1]} if os.path.normcase(path) in found else {}
                for path in paths}

    def _as_it_is(self, row: dict) -> None:
        """What tells the file at a row's path from a later version of it: its content, or its size and time where another
        program holds it shut; and, for a text, a copy of it for the difference shown."""
        path = row["path"]
        with contextlib.suppress(OSError):
            info = os.lstat(path)
            row["as"] = [info.st_size, info.st_mtime_ns]
            row["hash"] = _hash(path)
            with open(path, "rb") as f:
                head = f.read(4096)
            if (row["op"] == "created" or "before" in row) and (
                    files.decode(head) is not None or files.document_lines(path) is not None):
                row["after"] = self._copy(path, "after")

    def _told(self, now: Survey | None, recycled: list[str], destroyed: list[str]) -> list[dict]:
        """The rows of what changed. Each thing known before is looked for where it was, moved with its folder; else by
        the file itself under another name; else where the command said it went; else, a file, by its content (`_Looked`); and
        what is none of these, in the bin and among what was deleted for good (`_Gone`). What stands at a place now and is
        none of them is new."""
        places, way, before = _Places(), _Moves(self.moves), self.known
        goals = {places.key(src): dests for src, dests in way.ends().items()}
        # Where each thing may have been on its way, the last first: a move that failed leaves it at one before.
        been = {key: [*goals.get(key, ()), *reversed(list(way.stops(path)))] for key, (path, _) in before.items()}
        absent = {places.key(path): path for one in self.absent.values() for path in reversed(list(way.stops(one)))}
        stood = dict(now.stood) if now is not None else {}
        for path in dict.fromkeys([*(path for paths in been.values() for path in paths), *absent.values()]):
            # What the look found is spelled as the disk has it.
            place = "" if path in stood else places.at(path)
            if place and place not in stood:
                stood[place] = _was(os.lstat(place))
        there = {places.key(path): (path, was) for path, was in stood.items()}
        recycled = list(dict.fromkeys(recycled))
        gone = _Gone(places, self.dir, self._binned(recycled), {
            path: self.ended.get(path, Was("none")) for path in dict.fromkeys(destroyed)}, self.inside, self.began)
        look = _Looked(before, there, {
            key: [places.key(places.at(dest) or dest) for dest in dests] for key, dests in goals.items()}, set(gone.rows))
        rows, went, covered = [], set(), set()
        for key in goals:
            # What was moved, and from there to the bin or deleted for good.
            if key not in before or key in look.to:
                continue
            path, was = before[key]
            got = next((one for one in been[key][:-1] if gone.took(one, was)), "")
            if not got:
                continue
            gone.keep(got, was)
            covered.add(places.spelled(got))
            went.add(key)
            if gone.held(got) == places.spelled(got):
                # It comes from there back to where it stood.
                gone.rows[gone.held(got)]["path"] = path
            else:
                rows.append({"op": "moved", "path": path, "dest": got})
        for row in rows:
            held = gone.held(row["dest"])
            row["dest"] = _carried(row["dest"], gone.paths[held], gone.rows[held]["path"])
        things = {was.which for _, was in before.values()}
        for key in look.order:
            (path, was), place = before[key], look.at(key)
            if key in went:
                continue
            if key not in look.to:
                # Written anew, a file is known there by none of the others being it.
                away = [one for one in (place, *been[key]) if places.spelled(one) not in covered]
                got = next((one for one in away if gone.took(one, was)), "") or next((
                    one for one in away if was.digest and (lies := gone.lies(one)) and lies.which not in things), "")
                if got:
                    gone.keep(got, was)
                    continue
                if there.get(place, ("", Was("none")))[1].kind == was.kind == "file":
                    # Another file was moved over it.
                    rows.append({"op": "changed", "path": path, "before": was.copy, "covered": True, **was.kept()})
                elif was.kind != "folder":
                    rows.append({"op": "removed", "path": path, "before": was.copy, **was.kept()})
                elif not look.inside_of.get(_fold(key)):
                    rows.append({"op": "removed", "path": path, "before": "", "dir": True, "empty": True})
                continue
            here, stands = there[look.to[key]]
            if look.to[key] != place:
                rows.append({"op": "moved", "path": path, "dest": here})
            looked = {} if key in self.told else {"looked": True}
            if was.digest and not was.untouched(stands) and look.hash(here) != was.digest:
                rows.append({"op": "changed", "path": here, "before": was.copy, **was.kept(), **looked})
            elif was.kind == "folder" and _mode(was) != _mode(stands):
                rows.append({"op": "changed", "path": here, "dir": True, "mode": was.mode})
            elif was.kind == "file" and was.digest and (_mode(was) != _mode(stands) or was.mtime != stands.mtime):
                rows.append({"op": "changed", "path": here, **was.kept(), **looked})
        rows += [{"op": "changed", "path": path, "before": ""} for path in self.touched if os.path.lexists(path)]
        if any(row["op"] == "removed" and not row["before"] and not row.get("dir") for row in rows):
            # What one of these files holds may be all that is left of a file now gone: undo keeps it.
            for row in rows:
                if row["op"] == "changed" and row.get("before") and not row.get("covered"):
                    row["looked"] = True
        # What the copy leaves out and is no longer found may lie in a folder that looks new.
        lost = self.held is not None and any(
            key in before and key not in look.to for key in map(self.places.key, self.held.left_out))
        roots, made = set(map(_spelled, now.roots)) if now is not None else set(), set()
        landed = set(look.follows.values())

        def with_folder(place: str) -> bool:
            """Whether a folder it made stands for what is at `place`: the nearest one above that is new, or was theirs."""
            return next((folder in made for folder in _up(os.path.dirname(place)) if folder in made or folder in landed), False)

        for place in sorted(there, key=_depth):
            path, stands = there[place]
            new = place in absent or place in before or not roots.isdisjoint(_up(_fold(place)))
            if place in look.taken or not new or not (stands.kind in ("file", "folder") or place in absent) or (
                    with_folder(place) and place not in self.told):
                continue
            row = {"op": "created", "path": path, "dir": stands.kind == "folder"}
            if row["dir"]:
                made.add(_fold(place))
                row.update({"keeps": True} if lost else {})
            elif place not in self.told:
                row["looked"] = True
            rows.append(row)
        return [*rows, *gone.rows.values()]

    # ------------------------------------------------------------ shown under the reply

    def _text(self, name: str, path: str) -> list[str] | None:
        """The lines of a kept copy, read as files.read reads (a document's text too); None for a binary file."""
        if not name or not (self.dir / name).exists():
            return None
        copy = str(self.dir / name)
        lines = files.document_lines(copy, results=False) if os.path.splitext(path)[1].lower() in office.KINDS else None
        if lines is not None:
            return lines
        decoded = files.decode((self.dir / name).read_bytes())
        return decoded[0].splitlines() if decoded else None

    def view(self) -> dict:
        """{"items": [{"op", "path", "dest", "diff"}], "undone", "kept"} for the fold."""
        self.recover()
        shown = []
        for item in self.state["items"]:
            row = {k: item[k] for k in ("op", "path", "dest", "dir") if k in item}
            if item["op"] in ("changed", "created") and not item.get("dir"):
                old = [] if item["op"] == "created" else self._text(item.get("before", ""), item["path"])
                new = self._text(item.get("after", ""), item["path"])
                if old is not None and new is not None:
                    row["diff"] = files.diff(old, new, os.path.basename(item["path"]),
                                             around=len(new) if len(new) <= WHOLE_LINES else 3)
            shown.append(row)
        return {"items": shown, "undone": self.state["undone"], "kept": not self.state.get("expired")}

    # ------------------------------------------------------------ taken back

    def undo(self) -> dict:
        """Puts the turn's changes back, step by step from the newest: {"done": n, "left": [paths not put back]}, and when
        any "held": the paths among them that a program or a full disk kept from it, which another press may put back,
        "newer": n and "made": [paths]. Left as it is now: a file changed again since this turn, a path that is or became a
        link or a hard link (`_kind`), and a folder the turn made whose contents changed since or that holds something left.
        Something made is moved to the Recycle Bin, not deleted; so is the `newer` version of a file whose change only the
        look told of ("looked"), or it is kept beside the file where no bin takes it. `made` are the new files only the look
        found."""
        self.recover()
        self.moved = []
        items = self.state["items"]
        back = _Undo(self, items)
        for step in sorted({item.get("step", n) for n, item in enumerate(items)}, reverse=True):
            back.step([item for n, item in enumerate(items) if item.get("step", n) == step and not item.get("back")])
        held = list(dict.fromkeys(row["path"] for row in back.held if not row.get("back")))
        self.state["undone"] = not held
        for item in back.whole if held else ():
            # What undo itself took out of a folder the turn made is no change of the person's.
            if os.path.isdir(_place(item)):
                item["listing"] = _listing(_place(item))
        with contextlib.suppress(OSError):
            self.save()
        return {"done": back.done, "left": back.left, **{key: value for key, value in (
            ("held", held), ("newer", back.newer), ("made", back.made)) if value}}

    def _put_back(self, name: str, path: str, was: dict) -> None:
        """The file `path` as its copy `name` is and as it `was` (Was.kept), written only once there is room for it."""
        copy = self.dir / name
        if os.path.lexists(path):
            unlock(path)
            with open(copy, "rb") as kept:
                files.write_whole(path, kept)
        else:
            ready = files.beside(path)
            try:
                shutil.copy2(copy, ready)
                os.rename(ready, path)
            finally:
                remove([ready])
        _stamp(path, was)


class _Looked:
    """Where each thing known before a change stands after it: `to`, by `_Places.key`. One whose place is `away` (what
    stood there went to the bin or was deleted for good) is never taken for what stands at that place now."""

    def __init__(self, before: dict, there: dict, goals: dict[str, list[str]], away: set[str]) -> None:
        self.before, self.there = before, there
        self.to: dict[str, str] = {}
        self.taken: set[str] = set()
        # Parents first: what a folder held is looked for where the folder is now (`follows`).
        self.order = sorted(before, key=_depth)
        self.follows: dict[str, str] = {}
        self.inside_of: dict[str, list[str]] = {}
        self.hashes: dict[str, str] = {}
        by_which: dict[tuple, list[str]] = {}
        by_size: dict[int, list[str]] = {}
        for key in self.order:
            self.inside_of.setdefault(os.path.dirname(key), []).append(key)
        for key, (_, was) in there.items():
            by_which.setdefault(was.which, []).append(key)
            by_size.setdefault(was.size, []).append(key)
        # By the thing itself: a rename changes nothing else of it.
        for key in self.order:
            was, place = before[key][1], self.at(key)
            if was.which and self._stands(place, was) and there[place][1].which == was.which:
                self._found(key, place)
            elif was.which:
                self._first(key, [other for other in by_which.get(was.which, ()) if self._stands(other, was) and (
                    other in goals.get(key, ()) or self._same(key, other))])
        # Onto another volume a move makes a new one, and some file systems number a file anew with its name.
        for key, (place, *_) in goals.items():
            if key in before and key not in self.to and self.at(key) not in there and self._stands(place, before[key][1]):
                then = before.get(place, ("", Was("none")))[1]
                now = there[place][1]
                if (then.which, then.size, then.mtime) != (now.which, now.size, now.mtime) and (
                        now.kind == "folder" or now.size == before[key][1].size):
                    self._found(key, place)
        for key in self.order:
            if key not in self.to and self._stands(self.at(key), before[key][1]) and away.isdisjoint(
                    [*_up(_fold(key)), *_up(_fold(self.at(key)))]):
                self._found(key, self.at(key))
        for key in self.order:
            was = before[key][1]
            if key not in self.to and was.kind == "file" and was.digest:
                self._first(key, [other for other in by_size.get(was.size, ()) if self._stands(other, was)
                                  and self.hash(there[other][0]) == was.digest])

    def at(self, key: str) -> str:
        """Where the thing known at `key` is looked for: its place, moved with the folder that holds it."""
        folder = next((one for one in _up(os.path.dirname(key)) if one in self.follows), "")
        return self.follows[folder] + key[len(folder):] if folder else key

    def hash(self, path: str) -> str:
        """The content of the file at `path`, "" where another program holds it shut."""
        if path not in self.hashes:
            try:
                self.hashes[path] = _hash(path)
            except OSError:
                self.hashes[path] = ""
        return self.hashes[path]

    def _stands(self, place: str, was: Was) -> bool:
        return place in self.there and place not in self.taken and self.there[place][1].kind == was.kind

    def _found(self, key: str, place: str) -> None:
        self.to[key] = place
        self.taken.add(place)
        if self.before[key][1].kind == "folder":
            self.follows[_fold(key)] = _fold(place)

    def _first(self, key: str, found: list[str]) -> None:
        named = [place for place in found if os.path.basename(place) == os.path.basename(key)]
        if found:
            self._found(key, (named or found)[0])

    def _same(self, key: str, place: str) -> bool:
        """The thing known at `key` is the one at `place`: a file system gives a number again to a new file."""
        was, (path, stands) = self.before[key][1], self.there[place]
        if was.kind == "folder":
            return _fold(key) == _fold(place) or was.mtime == stands.mtime or any(
                self.there[inside][1].which == self.before[child][1].which for child in self.inside_of.get(_fold(key), ())
                if (inside := os.path.join(_fold(place), os.path.basename(child))) in self.there)
        return (was.size, was.mtime) == (stands.size, stands.mtime) or (
            bool(was.digest) and was.size == stands.size and self.hash(path) == was.digest)


class _Undo:
    """One undo of a turn. A step's rows are put back as soon as nothing of the same step stands in their way, so what lay
    under a moved file, files that took each other's names and a folder made where another was all come back."""

    def __init__(self, turn: Turn, items: list[dict]) -> None:
        self.turn = turn
        self.done, self.newer, self.noted = 0, 0, 0.0
        self.left: list[str] = []
        self.made: list[str] = []
        self.stays: list[str] = []
        # The rows a program or a full disk kept from it.
        self.held: list[dict] = []
        # A folder made is judged before anything is put back, since putting back changes what is in it; one the turn
        # itself sent to the bin or renamed, as undo puts it back.
        folders = [item for item in items if item["op"] == "created" and item.get("dir") and not item.get("back")]
        self.whole = [item for item in folders if "gone" not in item and _as_left(item)]
        self.unjudged = [item for item in folders if "gone" in item]

    def step(self, rows: list[dict]) -> None:
        in_place = [row for row in rows if (row["op"] == "changed" and not row.get("covered")) or (
            row["op"] == "created" and not row.get("dir"))]
        for row in reversed(in_place):
            self._try(row)
        # The folders it made from the deepest up, then the rest, a folder before what was in it.
        rest = sorted((row for row in rows if not any(row is one for one in in_place)), key=lambda row: (
            row["op"] != "created", _depth(row["path"]) * (-1 if row["op"] == "created" else 1)))
        places = _Places()
        self.todo = dict(enumerate(rest))
        self.lies = {n: _place(row) for n, row in self.todo.items()}
        # Where each row goes, which row goes to a place, and where what a row made or moved stands.
        self.goes = {n: places.spelled(row["path"]) for n, row in self.todo.items()}
        self.wants = {place: n for n, place in self.goes.items()}
        self.stands = {n: places.spelled(self.lies[n]) for n, row in self.todo.items() if row["op"] in ("moved", "created")}
        # The places nothing went back to yet.
        self.awaited = Counter(self.goes.values())
        # What was set aside, by where it stood.
        self.aside: dict[int, str] = {}
        while self.todo:
            waiting = len(self.todo)
            for n in list(self.todo):
                self._put(n)
            if len(self.todo) == waiting and not self._cleared():
                break
        for row in self.todo.values():
            self._not(row)
        for n, src in self.aside.items():
            self._named(rest[n], src)
        back = [item for item in self.unjudged if os.path.lexists(item["path"])]
        self.whole += filter(_as_left, back)
        self.unjudged = [item for item in self.unjudged if not any(item is one for one in back)]

    def _ready(self, n: int) -> bool:
        row = self.todo[n]
        if row["op"] == "created":
            return not any(under(place, self.stands[n]) for m, place in self.stands.items() if m != n)
        # The folder it goes back into comes first, and a file held in it before the folder it is in now.
        if any(self.awaited[folder] for folder in _up(os.path.dirname(self.goes[n]))):
            return False
        if row["op"] == "moved":
            if any(_within(_place(one), _place(row)) for one in self.held):
                return False
            # What went to the bin from inside it goes back there first, and so does the folder it went to the bin in.
            there = os.path.lexists(_place(row))
            if any(under(self.goes[m], self.stands[n]) and self.goes[m] != self.stands[n] if there else under(
                    self.stands[n], self.goes[m]) for m, other in self.todo.items() if other["op"] in ("deleted", "removed")):
                return False
        # A name changed in case alone stands where it goes.
        return not os.path.lexists(row["path"]) or (self.stands.get(n) == self.goes[n] and os.path.exists(_place(row)))

    def _put(self, n: int | None) -> None:
        """The row `n` put back when it is ready, then the one that goes where it stood, and so on along the names."""
        while n in self.todo and self._ready(n):
            row = self.todo.pop(n)
            stood, src = self.stands.pop(n, ""), _place(row)
            folder = row["op"] == "moved" and _kind(src) == "folder"
            if self._try(row) and folder:
                self._follow(stood, src, row["path"])
            # What was in a folder that something holds waits for it.
            self.awaited[self.goes[n]] -= not any(row is one for one in self.held)
            n = self.wants.get(stood)

    def _follow(self, stood: str, src: str, to: str) -> None:
        """What else lies in the folder moved from `src` (`stood`) is in it now."""
        for m, place in self.stands.items():
            if under(place, stood):
                self.todo[m]["now"] = self.lies[m] = _carried(self.lies[m], src, to)
                self.stands[m] = _spelled(self.lies[m])

    def _can_go(self, n: int) -> bool:
        """Whether only what the step itself moved or made is where the row goes, and where each of those goes."""
        seen, there = {n}, {place: m for m, place in self.stands.items()}
        while os.path.lexists(self.todo[n]["path"]):
            n = there.get(self.goes[n], -1)
            if n < 0 or (self.todo[n]["op"] == "created" and not any(item is self.todo[n] for item in self.whole)):
                return False
            if n in seen or self.todo[n]["op"] == "created":
                return True
            seen.add(n)
        return True

    def _cleared(self) -> bool:
        """Each moved file or folder that stands where another row of the step goes, set aside until that one is back;
        whether any was."""
        cleared = False
        for n in list(self.todo):
            made = [self.stands[m] for m, row in self.todo.items() if row["op"] == "created"]
            if n not in self.todo or n in self.aside or self.todo[n]["op"] != "moved":
                continue
            row, stood, src = self.todo[n], self.stands[n], _place(self.todo[n])
            if not _kind(src) or stood == self.goes[n] or not self._can_go(n) or not (
                    self.wants.get(stood) in self.todo or any(under(stood, folder) for folder in made)):
                continue
            folder = os.path.dirname(src)
            while any(under(_spelled(folder), one) for one in made):
                folder = os.path.dirname(folder)
            # Written down first, so that an app that stops here finds it again.
            cleared, self.aside[n], row["now"] = True, src, files.beside(os.path.join(folder, os.path.basename(src)))
            with contextlib.suppress(OSError):
                self.turn.save()
            if not self._renamed(src, row["now"]):
                row["now"] = src
                self.held.append(row)
                continue
            self._follow(stood, src, row["now"])
            self._put(self.wants.get(stood))
        return cleared

    def _named(self, row: dict, src: str) -> None:
        """What was set aside from `src` and did not go back, as a program holds it or what goes before it: under a name of
        theirs until the next press."""
        if row.get("back") or row["now"] == src:
            return
        place = src if not os.path.lexists(src) else _free(os.path.join(os.path.dirname(row["now"]), os.path.basename(row["path"])))
        if self._renamed(row["now"], place):
            row["now"] = place

    def _renamed(self, src: str, to: str) -> bool:
        try:
            os.rename(src, to)
        except OSError:
            return False
        self.turn.moved.append((src, to, False))
        return True

    def _not(self, row: dict) -> None:
        self.left.append(row["path"])
        self.stays.append(_place(row))

    def _try(self, row: dict) -> bool:
        try:
            ok = getattr(self, f"_{row['op']}")(row)
        except OSError:
            ok = False
            self.held.append(row)
        if not ok:
            self._not(row)
            return False
        self.done += 1
        row["back"] = True
        if time.monotonic() - self.noted > NOTED_EVERY_S:
            with contextlib.suppress(OSError):
                self.turn.save(fsync=False)
            self.noted = time.monotonic()
        return True

    def _created(self, row: dict) -> bool:
        path = _place(row)
        if row.get("dir"):
            # Goes to the bin whole, as undoing a copy in Explorer does, when it holds what the turn left in it, nothing undo
            # leaves and nothing the copy left out.
            return any(item is row for item in self.whole) and not row.get("keeps") and not any(
                _within(stay, path) for stay in self.stays if os.path.lexists(stay)) and files.recycle([path])
        if not _as_changed(row) or not files.recycle([path]):
            return False
        self.made += [path] if row.get("looked") else []
        return True

    def _changed(self, row: dict) -> bool:
        path, name = row["path"], row.get("before")
        if row.get("covered"):
            return self._removed(row)
        if "before" not in row:
            # Its rights and its date alone.
            if _kind(path) != "folder" if row.get("dir") else not _as_changed(row):
                return False
            _stamp(path, row)
            return True
        if not name or not (self.turn.dir / name).exists() or _kind(path) != "file":
            return False
        if not row.get("begun") and not _as_changed(row):
            # Put back before, though the disk had no room to note it.
            return _hash(path) == _hash(str(self.turn.dir / name))
        if row.get("looked"):
            # The version from before stands ready before the newer one goes.
            ready = files.beside(path)
            try:
                self.turn._put_back(name, ready, row)
                if not files.recycle([path]):
                    os.rename(path, _free(path))
                os.rename(ready, path)
            finally:
                remove([ready])
            self.newer += 1
            return True
        row["begun"] = True
        try:
            self.turn.save()
            self.turn._put_back(name, path, row)
        except OSError:
            if _as_changed(row):
                row.pop("begun")
            raise
        return True

    def _moved(self, row: dict) -> bool:
        src = _place(row)
        if not _kind(src):
            return False
        os.makedirs(os.path.dirname(row["path"]), exist_ok=True)
        self.turn.moved.append((src, row["path"], not files.relocate(src, row["path"])))
        return True

    def _deleted(self, row: dict) -> bool:
        if not row.get("out") and not unrecycle(
                row["path"], row["at"], *((row["place"], row.get("mark", "")) if "place" in row else ())):
            return False
        row["out"] = True
        return self._as_before(row)

    def _removed(self, row: dict) -> bool:
        """Deleted for good, or written over by what was moved there: what was copied comes back from its copy, an empty
        folder is made again."""
        path, copy = row["path"], self.turn.dir / row["before"] if row.get("before") else None
        if not row.get("out"):
            if not (copy.exists() if copy else row.get("empty")) or os.path.lexists(path):
                return False
            os.makedirs(os.path.dirname(path), exist_ok=True)
            if copy is None:
                os.mkdir(path)
            elif copy.is_dir():
                shutil.copytree(copy, path)
            else:
                self.turn._put_back(copy.name, path, row)
            row["out"] = True
        return self._as_before(row)

    def _as_before(self, row: dict) -> bool:
        """What a change wrote to before it deleted it, or the folder it was in, as it was before both; False where that was
        too large to copy."""
        whole = True
        for inside, (digest, copy, was) in row.get("kept", {}).items():
            path = os.path.join(row["path"], inside) if inside else row["path"]
            if os.path.lexists(path) and (_kind(path) != "file" or _hash(path) == digest):
                continue
            if copy:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                self.turn._put_back(copy, path, was)
            whole = whole and bool(copy)
        return whole


class Checkpoints:
    """runtime/checkpoints: one folder a turn."""

    def __init__(self, home: Path):
        self.root = Path(home) / "runtime" / "checkpoints"

    def turn(self, turn: str, chat: str = "") -> Turn:
        return Turn(self.root, os.path.basename(turn), chat)

    def has(self, turn: str) -> bool:
        return (self.root / os.path.basename(turn) / "turn.json").exists()

    def _states(self) -> list[tuple[Path, dict | None, float]]:
        """(folder, turn.json, when it last changed) of every turn, oldest first; None for a record that was cut short
        or, by its folder's time, one an earlier version left copies without. One held for a moment is passed over."""
        rows = []
        for folder in self.root.iterdir() if self.root.is_dir() else ():
            record = folder / "turn.json"
            try:
                changed = (record if record.exists() else folder).stat().st_mtime
                state = json.loads(record.read_text(encoding="utf-8")) if record.exists() else None
            except ValueError:
                state, changed = None, 0.0
            except OSError:
                continue
            rows.append((folder, state, changed))
        return sorted(rows, key=lambda row: row[2])

    def finish(self, cut: set[str] = frozenset()) -> list[Turn]:
        """The changes the app stopped in the middle of, listed so that they can be taken back: each turn that has any, of
        those with a change under way and of `cut`, the turns that were cut off."""
        found = []
        for folder, state, _ in self._states():
            stopped = state is not None and ("open" in state or "aside" in state or folder.name in cut)
            if stopped or (state is not None and "spare" in state):
                turn = self.turn(folder.name)
                turn.recover()
                turn.let_go()
                found += [turn] if turn.state["items"] and stopped else []
        return found

    def prune(self, now: float | None = None) -> None:
        """Copies are kept for each chat's newest TURNS_KEPT turns and for KEPT_S after a turn's last change; older
        turns keep their list, marked so. A turn saved before turns named their chat is kept by its age alone. A copy
        that cannot be deleted now is left for the next time."""
        now = time.time() if now is None else now
        rows = self._states()
        newer: dict[str, int] = {}
        for folder, state, changed in reversed(rows):
            if state is None:
                if now - changed > KEPT_S:
                    files.destroy([str(folder)])
                continue
            chat = state.get("chat") or ""
            newer[chat] = newer.get(chat, 0) + 1
            # The one copy left of what was deleted for good is kept its whole time.
            only = any(item["op"] == "removed" and item.get("before") for item in state["items"])
            if state.get("expired") or (now - changed <= KEPT_S and (not chat or newer[chat] <= TURNS_KEPT or only)):
                continue
            copies = [copy for copy in folder.iterdir() if copy.name != "turn.json"]
            files.destroy([str(copy) for copy in copies if copy.is_dir()])
            if not remove(copy for copy in copies if copy.exists()):
                state["expired"] = True
                atomic_write_text(folder / "turn.json", json.dumps(state))


def forget(home, gone: Callable[[str], bool], turns: frozenset = frozenset()) -> None:
    """The checkpoints of each chat that is `gone`, a deleted one or a closed temporary chat, and of the `turns` of a
    deleted conversation go with it: their lists and copies."""
    files.destroy([str(folder) for folder, state, _ in Checkpoints(home)._states()
                   if state is not None and (gone(state.get("chat") or "") or folder.name in turns)])
