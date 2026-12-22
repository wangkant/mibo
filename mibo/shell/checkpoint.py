"""Each turn's changes to files, kept so the person can take the whole turn back with one press.

Before a change, the file as it was is copied to runtime/checkpoints/<turn>/ and what was made or moved is listed in
turn.json. Undo skips a file changed again since, a link or hard link, and a folder whose contents changed since; a
command's other effects (a program it ran, the network) are not kept."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import struct
import sys
import time
import zipfile
from collections.abc import Callable
from pathlib import Path

from mibo.shell import files, office, trash
from mibo.shell.grants import under
from mibo.shell.library import NAME_SURROGATE
from mibo.shell.paths import _matches
from mibo.store.storage import atomic_write_text, read_text_waiting, remove, unlock
from mibo.system.spelling import one_path

# A file larger than this is listed but not copied, so it cannot be put back [own choice: no mature source found].
KEEP_MAX = 20 * 1024 * 1024
# Each chat's newest turns whose copies are kept, and how long after a turn's last change: Claude Code keeps "the 100
# most recent checkpoints in a session" and sweeps them "about 30 days after" (code.claude.com/docs, checkpointing).
# Older turns keep their list only.
TURNS_KEPT = 100
KEPT_S = 30 * 24 * 3600
# Places a wildcard is expanded to.
EXPAND_MOST = 2000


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


def _as_left(item: dict) -> bool:
    """Whether a folder the turn made holds now what it held when the turn last saw it (`Turn.after`)."""
    return bool(item.get("listing")) and _listing(item["path"]) == item["listing"]


# ---------------------------------------------------------------- the Recycle Bin

def _filetime(ft: int) -> float:
    return (ft - 116444736000000000) / 1e7


def _bin_entries(path: str) -> list[tuple[Path, float]]:
    """The Recycle Bin's records ($I files) of items deleted from `path`, with the time each was deleted. Only the
    person's own folder of the drive's bin can be read, so only theirs are found."""
    found = []
    root = Path(os.path.splitdrive(os.path.abspath(path))[0] + "\\$Recycle.Bin")
    try:
        folders = list(root.iterdir())
    except OSError:
        return found
    for folder in folders:
        try:
            infos = list(folder.glob("$I*"))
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
            if os.path.normcase(original) == os.path.normcase(path):
                found.append((info, _filetime(when)))
    return found


def in_bin(path: str, since: float = 0.0) -> Path | None:
    """The bin's record of `path` deleted at or after `since` (the latest), or None. Off Windows, where trash.move has
    just put it."""
    if sys.platform != "win32":
        return Path(trash.PLACED[path]["place"]) if path in trash.PLACED else None
    entries = [e for e in _bin_entries(path) if e[1] >= since - 2]
    return max(entries, key=lambda e: e[1])[0] if entries else None


def unrecycle(path: str, since: float = 0.0, place: str = "", mark: str = "") -> bool:
    """Puts `path` back from the Recycle Bin as Explorer's Restore does: its $R item moved back to where it was,
    its $I record removed. Off Windows from `place`, where it lies in the Trash, told by its `mark` (trash.mark).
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
    info = in_bin(path, since)
    if info is None or os.path.lexists(path):
        return False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    os.replace(info.with_name("$R" + info.name[2:]), path)
    info.unlink()
    return True


# ---------------------------------------------------------------- what a command will change

def _expand(act) -> list[str]:
    """The places an act names now: its wildcards expanded, else its paths."""
    if not act.wild:
        return list(act.paths)
    out = []
    for glob in act.globs:
        out += _matches(glob, EXPAND_MOST) if any(c in glob for c in "*?[") else [glob]
    return out[:EXPAND_MOST]


def targets(read_) -> tuple[list[str], list[tuple[str, str]]]:
    """From a command's reading: (files and folders it may make or change, kept before it runs; (from, to) of what
    it may move). Deletes need none: they go to the Recycle Bin and are listed as it runs."""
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
            for src in sources:
                try:
                    with zipfile.ZipFile(src) as z:
                        top = {name.replace("\\", "/").split("/")[0] for name in z.namelist()}
                except (OSError, zipfile.BadZipFile):
                    top = set()
                paths += [os.path.join(act.dest, name) for name in top if name] or [act.dest]
        else:
            paths += sources
    return list(dict.fromkeys(paths)), moves


# ---------------------------------------------------------------- one turn

class Turn:
    """The changes of one turn: turn.json holds the list, n.before (and n.after for text) the copies."""

    def __init__(self, root: Path, turn: str, chat: str = ""):
        self.dir = root / turn
        self.file = self.dir / "turn.json"
        self.state = json.loads(read_text_waiting(self.file)) if self.file.exists() else {
            "started": time.time(), "items": [], "undone": False}
        # The chat it was taken in, by which it is kept (`Checkpoints.prune`) and deleted with the chat (`forget`).
        if chat and not self.state.get("chat"):
            self.state["chat"] = chat
        # Before a change: path -> (kind, hash, copy) as it was; when the change began.
        self.pending: dict[str, tuple] = {}
        self.began = time.time()

    def save(self) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        # ASCII escapes, as a path may hold a lone surrogate that UTF-8 cannot encode.
        atomic_write_text(self.file, json.dumps(self.state))

    def _copy(self, path: str, tag: str) -> str:
        """A copy of the file at `path` in the turn's folder, or "" when it is too large to keep. The copy itself is
        never read-only, as it goes once it is old; undo makes the file so again (`_put_back`)."""
        if os.path.getsize(path) > KEEP_MAX:
            return ""
        name = f"{time.time_ns()}.{tag}"
        if not os.stat(path).st_mode & stat.S_IWUSR:
            self.state.setdefault("read_only", []).append(name)
        if not self.file.exists():
            # The copies are found by it, also when the step changes nothing or the app ends in the middle of it.
            self.save()
        shutil.copy2(path, self.dir / name)
        unlock(self.dir / name)
        return name

    def _put_back(self, name: str, path: str) -> None:
        if os.path.exists(path):
            unlock(path)
        shutil.copy2(self.dir / name, path)
        if name in self.state.get("read_only", ()):
            os.chmod(path, stat.S_IMODE(os.stat(path).st_mode) & ~stat.S_IWUSR)

    def before(self, paths: list[str]) -> None:
        """Called before a change to `paths`: each as it is now (a file is copied)."""
        self.began = time.time()
        self.keep(paths)

    def keep(self, paths: list[str]) -> None:
        """Each of `paths` as it is now (a file is copied), within the change under way; when it began stays, which
        undo finds what went to the bin by (`unrecycle`)."""
        for path in paths:
            if path in self.pending:
                continue
            if os.path.isfile(path) and not os.path.islink(path):
                self.pending[path] = ("file", _hash(path), self._copy(path, "before"))
            else:
                self.pending[path] = ("dir" if os.path.isdir(path) else "none", "", "")

    def noticed(self, made: list[str], changed: list[str]) -> None:
        """Files a step in a scratch folder made or changed that its reading could not name (its code wrote them,
        scratch.changes), listed by `after` as a command's are; with no copy from before, what was changed there is
        not put back."""
        for path in made:
            self.pending.setdefault(path, ("none", "", ""))
        for path in changed:
            self.pending.setdefault(path, ("file", "", ""))

    def after(self, moves: list[tuple[str, str]] = (), recycled: list[str] = (), destroyed: list[str] = ()) -> int:
        """Called after the change: what was made, changed, moved, moved to the bin or deleted for good (`destroyed`,
        with the copy `before` kept of a plain file) is listed, in the order undo reverses (folders made first, files
        made or changed last), and each folder the turn made with what it now holds (`_listing`); how many."""
        items = self.state["items"]
        added, merged = len(items), 0
        moved = []
        for src, to in moves:
            # Into a folder the same command made, the item lands inside it by its own name.
            inside = os.path.join(to, os.path.basename(src.rstrip("\\/")))
            to = inside if os.path.isdir(to) and os.path.lexists(inside) else to
            if not os.path.lexists(src) and os.path.lexists(to):
                moved.append({"op": "moved", "path": src, "dest": to})
        moved_to = {one_path(item["dest"]) for item in moved}
        # A folder moved or renamed to a new name was not made: its move is what undo takes back.
        made = [p for p, (kind, _, _) in self.pending.items()
                if kind == "none" and os.path.isdir(p) and one_path(p) not in moved_to]
        items += [{"op": "created", "path": p, "dir": True} for p in made] + moved
        for path in recycled:
            items.append({"op": "deleted", "path": path, "at": self.began, **trash.PLACED.pop(path, {})})
        for path in destroyed:
            kind, _, copy = self.pending.get(path, ("none", "", ""))
            items.append({"op": "removed", "path": path, "before": copy if kind == "file" else ""})
        for path, (kind, digest, copy) in self.pending.items():
            if one_path(path) in moved_to or path in made or path in destroyed:
                continue
            if kind == "none" and os.path.lexists(path):
                item = {"op": "created", "path": path, "dir": False}
            elif kind == "file" and os.path.isfile(path) and _hash(path) != digest:
                item = {"op": "changed", "path": path, "before": copy}
            else:
                continue
            if os.path.isfile(path):
                item["hash"] = _hash(path)
                with open(path, "rb") as f:
                    head = f.read(4096)
                if files.decode(head) is not None or files.document_lines(path) is not None:
                    item["after"] = self._copy(path, "after")
            # A file made or changed earlier in the turn stays one row: its first state, its latest.
            prior = next((i for i in items[:added] if i["path"] == path and i["op"] in ("created", "changed")), None)
            if prior:
                prior.update({k: item[k] for k in ("hash", "after") if k in item})
                merged += 1
            else:
                items.append(item)
        self.pending = {}
        # What a folder the turn made holds after each step, the turn's own work in it included, is what undo takes;
        # one a later step sent to the bin or renamed keeps what it held last, for when undo puts it back.
        listed = False
        for item in items:
            if item["op"] != "created" or not item.get("dir"):
                continue
            if os.path.lexists(item["path"]):
                now = _listing(item["path"])
                listed = listed or item.get("listing") != now or "gone" in item
                item["listing"] = now
                item.pop("gone", None)
            elif "gone" not in item:
                item["gone"] = True
                listed = True
        if len(items) > added or merged or listed:
            self.save()
        return len(items) - added + merged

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
        shown = []
        for item in self.state["items"]:
            row = {k: item[k] for k in ("op", "path", "dest", "dir") if k in item}
            if item["op"] in ("changed", "created") and not item.get("dir"):
                old = [] if item["op"] == "created" else self._text(item.get("before", ""), item["path"])
                new = self._text(item.get("after", ""), item["path"])
                if old is not None and new is not None:
                    row["diff"] = files.diff(old, new, os.path.basename(item["path"]))
                    row["added"] = sum(line.startswith("+") for line in row["diff"].split("\n"))
                    row["removed"] = sum(line.startswith("-") for line in row["diff"].split("\n"))
            shown.append(row)
        return {"items": shown, "undone": self.state["undone"], "kept": not self.state.get("expired")}

    # ------------------------------------------------------------ taken back

    def undo(self) -> dict:
        """Puts the turn's changes back, newest first: {"done": n, "left": [paths not put back]}. Left as it is now: a
        file changed again since this turn, a path that is or became a link or a hard link (`_kind`), and a folder
        the turn made whose contents changed since or that holds something left. Something made is moved to the
        Recycle Bin, not deleted."""
        done, left, stays = 0, [], []
        items = self.state["items"]
        made = [i for i, item in enumerate(items) if item["op"] == "created" and item.get("dir")]
        # A folder made is judged before anything is put back, since putting back changes what is in it; one the turn
        # itself sent to the bin or renamed, as undo puts it back.
        whole = {i: _as_left(items[i]) for i in made if "gone" not in items[i]}
        for index in reversed(range(len(items))):
            item = items[index]
            path, op = item["path"], item["op"]
            ok, back = False, ""
            if op == "created":
                # A folder made goes to the bin whole, as undoing a copy in Explorer does, when it holds what the turn
                # left in it and nothing undo leaves; a file only as the turn left it.
                if item.get("dir"):
                    same = whole.get(index, False) and not any(
                        _within(stay, path) for stay in stays if os.path.lexists(stay))
                else:
                    same = _kind(path) == "file" and _hash(path) == item.get("hash")
                ok = same and files.recycle([path])
            elif op == "changed":
                copy = self.dir / item["before"] if item.get("before") else None
                if copy and copy.exists() and _kind(path) == "file" and _hash(path) == item.get("hash"):
                    self._put_back(copy.name, path)
                    ok = True
            elif op == "moved":
                if _kind(item["dest"]) and not os.path.lexists(path):
                    os.makedirs(os.path.dirname(path), exist_ok=True)
                    try:
                        ok, back = files.relocate(item["dest"], path), path
                    except OSError:
                        ok = False
            elif op == "deleted":
                ok = unrecycle(path, item["at"], *((item["place"], item["mark"]) if "place" in item else ()))
                back = path if ok else ""
            elif op == "removed":
                # Deleted for good: a plain file comes back from its copy; a folder or a file too large to keep
                # does not.
                copy = self.dir / item["before"] if item.get("before") else None
                if copy and copy.exists() and not os.path.lexists(path):
                    os.makedirs(os.path.dirname(path), exist_ok=True)
                    self._put_back(copy.name, path)
                    ok = True
            if back:
                whole |= {i: _as_left(items[i]) for i in made if i not in whole and _within(items[i]["path"], back)}
            done += ok
            if not ok:
                left.append(path)
                stays.append(item["dest"] if op == "moved" else path)
        self.state["undone"] = True
        self.save()
        return {"done": done, "left": left}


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
            if state.get("expired") or (now - changed <= KEPT_S and (not chat or newer[chat] <= TURNS_KEPT)):
                continue
            if not remove(copy for copy in folder.iterdir() if copy.name != "turn.json"):
                state["expired"] = True
                atomic_write_text(folder / "turn.json", json.dumps(state))


def forget(home, gone: Callable[[str], bool]) -> None:
    """The checkpoints of each chat that is `gone`, a deleted one or a closed temporary chat, go with it: its turns'
    lists and copies."""
    files.destroy([str(folder) for folder, state, _ in Checkpoints(home)._states()
                   if state is not None and gone(state.get("chat") or "")])
