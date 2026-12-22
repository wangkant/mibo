"""What the model gave the person (present_files): a card under the reply for each file, kept in their library.

A file from the chat's scratch folder is copied to library/files/<turn>, so it outlives that folder; one in the person's
folders is shown in place. library/turns/<turn>.json lists [{"name", "path", "source", "kept", "stored"}], `stored` the
name of a copy in its folder. No command reaches the library; a chat's files go with it (`forget`)."""
from __future__ import annotations

import json
import os
import re
import shutil
import stat
from collections.abc import Callable
from pathlib import Path, PureWindowsPath

from mibo.shell.grants import norm, under
from mibo.store.storage import atomic_write_text, read_text_waiting, remove, unlock
from mibo.text import channels

# The bit of a reparse tag that marks it as another name for a file or folder (winnt.h IsReparseTagNameSurrogate).
NAME_SURROGATE = 0x20000000
# What Windows takes in no name (learn.microsoft.com, Naming Files, Paths, and Namespaces); macOS and Linux do.
NOT_IN_NAMES = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def root(home) -> Path:
    return Path(home) / "library"


def fits(name: str) -> bool:
    """Whether every system takes `name` for a file as it is written, so that a backup holding it restores on any."""
    return not NOT_IN_NAMES.search(name) and name == name.rstrip(". ") and not PureWindowsPath(name).is_reserved()


def _fitting(name: str) -> str:
    """`name` as a copy is kept under it: itself where it `fits`."""
    name = NOT_IN_NAMES.sub("_", name.encode("utf-8", "replace").decode()).rstrip(". ") or "_"
    return name if fits(name) else f"_{name}"


def _record(home, turn: str) -> Path:
    return root(home) / "turns" / f"{turn}.json"


def _to_change(home, turn: str) -> dict:
    """The turn's list for a change to it, or for a backup: one another program holds raises, as an empty one would be
    saved over it."""
    try:
        return json.loads(read_text_waiting(_record(home, turn)))
    except (FileNotFoundError, ValueError):
        return {"chat": "", "files": []}


def _read(home, turn: str) -> dict:
    try:
        return _to_change(home, turn)
    except OSError:
        return {"chat": "", "files": []}


def plain(path: str) -> bool:
    """A plain file, not a link or another name for one (IsReparseTagNameSurrogate: a symbolic link, a junction); a
    cloud file's placeholder is the file itself."""
    try:
        info = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISREG(info.st_mode) and not getattr(info, "st_reparse_tag", 0) & NAME_SURROGATE


def _free_name(taken: set[str], name: str) -> str:
    """`name`, or "name (2).ext" when another file of the turn has it already (`taken`, in small letters)."""
    stem, ext = os.path.splitext(name)
    n, out = 2, name
    while out.lower() in taken:
        out, n = f"{stem} ({n}){ext}", n + 1
    return out


def _stored(row: dict) -> str:
    return row.get("stored") or row["name"]


def _copy_of(home, turn: str, row: dict) -> str:
    """Where the row's copy is in this home, wherever the home was when it was kept."""
    return str(root(home) / "files" / turn / _stored(row))


def keep(home, chat: str, turn: str, real: str, copy: bool) -> dict:
    """The file at `real` given to the person in `turn`: with `copy`, copied into the library, the copy shown; else
    shown where it is. The same file given again in the turn replaces its row (a newer copy). Its row."""
    data = _to_change(home, turn)
    data["chat"] = chat
    rows = [row for row in data["files"] if row["source"] != real]
    name = _free_name({row["name"].lower() for row in rows}, os.path.basename(real))
    row = {"name": name, "path": real, "source": real, "kept": False}
    if copy:
        row.update(kept=True, stored=_free_name({_stored(row).lower() for row in rows}, _fitting(name)))
        # Read by version 0.5.0; this one works the place out (`_copy_of`).
        row["path"] = _copy_of(home, turn, row)
    old = next((n for n, r in enumerate(data["files"]) if r["source"] == real), None)
    if old is None:
        data["files"].append(row)
    else:
        data["files"][old] = row
    _record(home, turn).parent.mkdir(parents=True, exist_ok=True)
    # The list first: by it the copy goes with its chat, whenever the app ends.
    atomic_write_text(_record(home, turn), json.dumps(data, ensure_ascii=False))
    if copy:
        os.makedirs(os.path.dirname(row["path"]), exist_ok=True)
        shutil.copy2(real, row["path"])
        # A copy of a read-only file is the app's own, to replace and delete.
        unlock(row["path"])
    return row


def kept(home, turn: str) -> dict[str, str]:
    """{name: path} of the copies `turn` kept here, which a later chat reads back (grants.Places.library)."""
    return {row["name"]: _copy_of(home, turn, row) for row in _read(home, turn)["files"] if row["kept"]}


def place(home, turn: str, n: int, places) -> tuple[str, str, bool] | None:
    """(real path, name, kept here) of file `n` of `turn` while it may be shown: a plain file still there, a copy in
    the library or a file in no place that is never touched (Places.blocked); None for anything else."""
    rows = _read(home, turn)["files"]
    if not 0 <= n < len(rows):
        return None
    row = rows[n]
    path = _copy_of(home, turn, row) if row["kept"] else row["path"]
    if not plain(path):
        return None
    real = os.path.realpath(path)
    if row["kept"]:
        if not under(norm(real), norm(root(home) / "files" / turn)):
            return None
    elif places.blocked(norm(real), False, kept=True):
        return None
    return real, row["name"], bool(row["kept"])


def listed(home, turn: str, places) -> list[dict]:
    """The files given in `turn` still to be shown: [{"n", "name", "path", "size"}], the size said on the card."""
    out = []
    for n, row in enumerate(_read(home, turn)["files"]):
        found = place(home, turn, n, places)
        if found:
            out.append({"n": n, "name": found[1], "path": row["source"], "size": os.path.getsize(found[0])})
    return out


def _turns(home, read: Callable = _read) -> list[tuple[str, dict]]:
    """(turn, its list) of every turn that gave a file."""
    turns = [record.stem for record in (root(home) / "turns").glob("*.json")]
    return [(turn, read(home, turn)) for turn in turns]


def unkept(home) -> set[str]:
    """The turns whose files are in no backup (panels/desk.py): a temporary chat's, and a deleted chat's still held."""
    return {turn for turn, data in _turns(home, _to_change) if data.get("deleted") or channels.private_chat(data["chat"])}


def fit_names(home) -> None:
    """Before a backup: a copy an earlier version kept under a name not every system takes gets one that does."""
    for turn, data in _turns(home, _to_change):
        folder = root(home) / "files" / turn
        wrong = [name for name in os.listdir(folder) if not fits(name)] if folder.is_dir() else []
        for name in wrong:
            stored = _free_name({other.lower() for other in os.listdir(folder)}, _fitting(name))
            os.rename(folder / name, folder / stored)
            for row in data["files"]:
                if row["kept"] and _stored(row) == name:
                    row.update(stored=stored, path=str(folder / stored))
        if wrong:
            atomic_write_text(_record(home, turn), json.dumps(data, ensure_ascii=False))


def forget(home, gone: Callable[[str], bool]) -> None:
    """The files of each chat that is `gone`, a deleted one or a closed temporary chat, go with it: each turn's list
    and its copies. While a program holds a copy, as Word a letter still open, the list stays and says so, for the next
    time (panels/shell.tidy)."""
    from mibo.shell.files import destroy  # noqa: PLC0415 start
    for turn, data in _turns(home):
        copies = root(home) / "files" / turn
        if data.get("deleted") or gone(data["chat"]):
            destroy([str(copies)])
            if not copies.exists():
                remove([_record(home, turn)])
            elif not data.get("deleted"):
                atomic_write_text(_record(home, turn), json.dumps({**data, "deleted": True}, ensure_ascii=False))
