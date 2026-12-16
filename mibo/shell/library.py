"""What the model gave the person (present_files): a card under the reply for each file, kept in their library.

As Claude.ai's present_files shows the person the files the model made, and only those, while the code it ran to
make them stays in its container (support.claude.com, Create and edit files with Claude), and as ChatGPT Work keeps
the files it made in its Library (latent.space, Unpacking ChatGPT Work): a file presented from the chat's scratch
folder is copied into the home's library, so it outlives that folder (scratch.KEPT_S) and later changes there; one in
the person's own folders is shown where it is. The app writes the library and the file tools read its copies; no
command reaches it (grants.Places.blocked, and the home's guard as it runs).

library/turns/<turn>.json lists a turn's files, [{"name", "path", "source", "kept"}], `kept` for a copy here; the
copies are library/files/<turn>/<name>. A chat's go with it when it is deleted (`forget`).
"""
from __future__ import annotations

import json
import os
import shutil
import stat
from pathlib import Path

from mibo.shell.grants import norm, under
from mibo.store.storage import atomic_write_text

# The bit of a reparse tag that marks it as another name for a file or folder (winnt.h IsReparseTagNameSurrogate).
NAME_SURROGATE = 0x20000000


def root(home) -> Path:
    return Path(home) / "library"


def _record(home, turn: str) -> Path:
    return root(home) / "turns" / f"{turn}.json"


def _read(home, turn: str) -> dict:
    try:
        return json.loads(_record(home, turn).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"chat": "", "files": []}


def plain(path: str) -> bool:
    """A plain file, not a link or another name for one (IsReparseTagNameSurrogate: a symbolic link, a junction); a
    cloud file's placeholder is the file itself."""
    try:
        info = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISREG(info.st_mode) and not getattr(info, "st_reparse_tag", 0) & NAME_SURROGATE


def _free_name(rows: list[dict], name: str, source: str) -> str:
    """`name`, or "name (2).ext" when another file of the turn has it already."""
    stem, ext = os.path.splitext(name)
    taken = {row["name"].lower() for row in rows if row["source"] != source}
    n, out = 2, name
    while out.lower() in taken:
        out, n = f"{stem} ({n}){ext}", n + 1
    return out


def keep(home, chat: str, turn: str, real: str, copy: bool) -> dict:
    """The file at `real` given to the person in `turn`: with `copy`, copied into the library, the copy shown; else
    shown where it is. The same file given again in the turn replaces its row (a newer copy). Its row."""
    data = _read(home, turn)
    data["chat"] = chat
    rows = [row for row in data["files"] if row["source"] != real]
    name = _free_name(rows, os.path.basename(real), real)
    row = {"name": name, "path": real, "source": real, "kept": False}
    if copy:
        place = root(home) / "files" / turn / name
        place.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(real, place)
        row.update(path=str(place), kept=True)
    old = next((n for n, r in enumerate(data["files"]) if r["source"] == real), None)
    if old is None:
        data["files"].append(row)
    else:
        data["files"][old] = row
    _record(home, turn).parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(_record(home, turn), json.dumps(data, ensure_ascii=False))
    return row


def kept(home, turn: str) -> dict[str, str]:
    """{name: path} of the copies `turn` kept here, which a later chat reads back (grants.Places.library)."""
    return {row["name"]: row["path"] for row in _read(home, turn)["files"] if row["kept"]}


def place(home, turn: str, n: int, places) -> tuple[str, str, bool] | None:
    """(real path, name, kept here) of file `n` of `turn` while it may be shown: a plain file still there, a copy in
    the library or a file in no place that is never touched (Places.blocked); None for anything else."""
    rows = _read(home, turn)["files"]
    if not 0 <= n < len(rows):
        return None
    row = rows[n]
    path = row["path"]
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


def forget(home, chat: str) -> None:
    """A deleted chat's files go with it: each turn's list of it, and the copies."""
    from mibo.shell.files import destroy  # noqa: PLC0415 start
    for record in (root(home) / "turns").glob("*.json"):
        try:
            data = json.loads(record.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if data.get("chat") == chat:
            destroy([str(root(home) / "files" / record.stem)])
            record.unlink(missing_ok=True)
