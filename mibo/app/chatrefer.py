"""What a message can point at with @ (chatrefer.js): a file or folder by its path, a conversation of the main chat, or
another chat such as an agent's. A path goes as its name, for the reply's own file tools under the grants it has, with no
copy and no limit of size or count; a conversation goes as a snapshot taken once (pastchats.snapshot). The rows the picker
offers come from the granted folders alone, as dsh's @ menu offers files, folders and sessions (packages/client/
ui-reference, MIT) and Claude Code's @ mentions files (code.claude.com/docs/en/desktop)."""
from __future__ import annotations

import os
from pathlib import Path

from mibo.recall import pastchats
from mibo.text import channels

# Conversations one message carries at most: dsh session-reference's maxReferences.
SNAPSHOTS_MOST = 3
# [own choice] Paths one message names at most, and the longest taken: Windows' extended path length (32,767 characters).
PATHS_MOST = 20
PATH_LONGEST = 32767
# [own choice] Rows the picker shows at once, and the entries read of one folder to find them.
ROWS_MOST = 20
READ_MOST = 2000


def _entries(folder: Path) -> list[os.DirEntry]:
    """A folder's first READ_MOST entries that are not hidden; none for one that cannot be read."""
    try:
        with os.scandir(folder) as found:
            out = []
            for entry in found:
                if not entry.name.startswith("."):
                    out.append(entry)
                if len(out) >= READ_MOST:
                    break
            return out
    except OSError:
        return []


def _row(entry: os.DirEntry, label: str) -> dict:
    folder = entry.is_dir()
    return {"kind": "folder" if folder else "file", "path": entry.path, "label": label}


def _newest(entry: os.DirEntry) -> float:
    try:
        return entry.stat().st_mtime
    except OSError:
        return 0.0


def paths(words: str, roots: list[str]) -> list[dict]:
    """The rows for `words` under the granted folders `roots`: with a folder named before a slash ("Downloads/film"), the
    entries of that folder holding the rest, folders first; otherwise the roots holding the words and the entries of each
    root that do, the newest first, and with no words the roots and their newest files."""
    asked = words.replace("\\", "/").strip()
    head, _, tail = asked.rpartition("/")
    named = {Path(root).name.casefold(): Path(root) for root in roots}
    want = tail.casefold()
    if head:
        first, *rest = [part for part in head.split("/") if part]
        # Plain names alone, so the folder stays under its root: no "..", no drive or root of its own.
        if first.casefold() not in named or any(part == ".." or Path(part).name != part for part in rest):
            return []
        folder = named[first.casefold()].joinpath(*rest)
        found = [entry for entry in _entries(folder) if want in entry.name.casefold()]
        found.sort(key=lambda entry: (not entry.is_dir(), entry.name.casefold()))
        return [_row(entry, "/".join([named[first.casefold()].name, *rest, entry.name])) for entry in found[:ROWS_MOST]]
    rows = [{"kind": "folder", "path": str(path), "label": path.name} for path in named.values()
            if want in path.name.casefold()]
    inside = [(entry, path.name) for path in named.values() for entry in _entries(path)
              if (want in entry.name.casefold() if want else entry.is_file())]
    inside.sort(key=lambda pair: _newest(pair[0]), reverse=True)
    rows += [_row(entry, f"{root}/{entry.name}") for entry, root in inside]
    return rows[:ROWS_MOST]


def chats(words: str, talks: list[dict], rooms: list[dict]) -> list[dict]:
    """The conversations of the main chat (`talks`, pagechat.talks) and the other chats (`rooms`: {"id", "title", "agent"})
    whose names hold `words`."""
    want = words.casefold().strip()
    rows = [{"kind": "talk", "id": talk["id"], "label": talk["title"]} for talk in talks if talk["title"]]
    rows += [{"kind": "chat", "id": room["id"], "label": room["title"], **({"agent": True} if room.get("agent") else {})}
             for room in rooms if room["title"]]
    return [row for row in rows if want in row["label"].casefold()][:ROWS_MOST]


def taken(refs) -> list[dict]:
    """What a message points at as the page sent it, in a form the chat keeps: ValueError "generic" for anything else."""
    if refs is None:
        return []
    if not isinstance(refs, list):
        raise ValueError("generic")
    out = []
    for ref in refs:
        kind = ref.get("kind") if isinstance(ref, dict) else None
        if kind == "path" and isinstance(ref.get("path"), str) and 0 < len(ref["path"]) <= PATH_LONGEST \
                and os.path.isabs(ref["path"]):
            out.append({"kind": "path", "path": ref["path"]})
        elif kind == "talk" and type(ref.get("id")) is int:
            out.append({"kind": "talk", "id": ref["id"]})
        elif kind == "chat" and isinstance(ref.get("id"), str) and ref["id"]:
            out.append({"kind": "chat", "id": ref["id"]})
        else:
            raise ValueError("generic")
    if sum(ref["kind"] == "path" for ref in out) > PATHS_MOST or sum(ref["kind"] != "path" for ref in out) > SNAPSHOTS_MOST:
        raise ValueError("generic")
    return out


def pointed(ref: dict) -> tuple[dict, dict]:
    """A path as the message shows it (whether it is a folder, as it is now) and as the model reads it."""
    folder = os.path.isdir(ref["path"])
    return {**ref, **({"dir": True} if folder else {})}, {"type": "path", "path": ref["path"], "dir": folder}


def snapshot(ref: dict, title: str, messages: list[dict], conversation: str) -> tuple[dict, dict]:
    """A conversation as the message shows it (its name) and as the model reads it, taken now."""
    reply = "the agent" if channels.agent_of(conversation) else "you"
    return {**ref, "title": title}, {"type": "snapshot", "title": title, "text": pastchats.snapshot(messages, reply)}
