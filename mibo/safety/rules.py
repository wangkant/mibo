"""The person's permission rules: one table of folder, program, site and connector rows, and their own sentences.

Decisions are Windows' three for an agent's folders, "Allow Always / Ask every time / Never allow"
(support.microsoft.com/en-us/windows/ai/ai-features/experimental-agentic-features). Of the rows that hold one act,
deny beats ask beats allow whatever their scope, as Claude Code evaluates its rules
(code.claude.com/docs/en/permissions). The floor is the gates', checked before any row and never a row's to loosen.

One file, <home>/runtime/desktop/rules.json. Earlier versions' files are read into it once and renamed .migrated; a
damaged table is copied to .corrupted.<time> and read as no rows, and a damaged row is skipped, as Claude Code does
with a broken settings file (code.claude.com/docs/en/settings). A table that cannot be opened is never read as no
rows: the rows last read hold, and with none read yet the gate that asked fails [own choice].
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import threading
import time
from collections.abc import Callable, Iterable
from pathlib import Path

from mibo.store.storage import atomic_write_text

logger = logging.getLogger("mibo.rules")

FILE = "rules.json"
FORM = 1
KINDS = ("folder", "program", "site", "connector", "said")
# In the order they win.
DECISIONS = ("deny", "ask", "allow")
ACCESS = ("read", "change")
# A program by its normed exe path, its package key (desk/grants.key_of), or a word of its name.
MATCHES = ("path", "package", "name")
# A Settings click, a press or yes on a question in the chat, their own typed sentence, an earlier version's file.
BY = ("settings", "question", "said", "earlier")
SHELL, DESK, SITES, CONNECTORS, STANDING = ("shell.json", "desk.json", "browser-allow.json", "mcp-grants.json",
                                            "standing-rules.json")
MIGRATED = ".migrated"
TIERS = ("full", "click", "view")

_LOCKS: dict[str, threading.RLock] = {}
_GUARD = threading.Lock()
# Rows as last read, by file and its (file id, mtime, size): every gate asks the table many times a step. A write
# replaces the file (storage.replace), so the file id changes even within the clock's 15.6 ms tick.
_READ: dict[Path, tuple[tuple[int, int, int], list[dict]]] = {}


def _lock(path: Path) -> threading.RLock:
    with _GUARD:
        return _LOCKS.setdefault(os.path.normcase(str(path)), threading.RLock())


def _stamp(info: os.stat_result) -> tuple[int, int, int]:
    return info.st_ino, info.st_mtime_ns, info.st_size


def strongest(decisions: Iterable[str]) -> str:
    """The decision that holds of several rows' (deny, else ask, else allow); "" (no row) counts for nothing."""
    return min((d for d in decisions if d), key=DECISIONS.index, default="")


def wider(new: str, old: str) -> bool:
    """Whether `new` lets the character do more than `old`; "" (no row: the gate's default) sits below allow."""
    rank = {"deny": 0, "ask": 1, "": 2, "allow": 3}
    return rank[new] > rank[old]


def fold(path: str) -> str:
    return os.path.normcase(os.path.normpath(path))


def _key(row: dict) -> tuple:
    """What a row names: a second row for the same thing replaces it."""
    kind, key = row["kind"], row["key"]
    if kind == "folder" or (kind == "program" and row.get("match") == "path"):
        key = fold(key)
    elif kind in ("site", "program"):
        key = key.lower()
    within = row.get("within") or ""
    return kind, row.get("match", ""), key, fold(within) if within else "", row.get("tool", ""), row.get("group", "")


def valid(row) -> dict | None:
    """The row if it is whole, else None (skipped, the rest kept)."""
    if not isinstance(row, dict) or type(row.get("id")) is not int:
        return None
    kind, key, decision = row.get("kind"), row.get("key"), row.get("decision")
    if kind not in KINDS or decision not in DECISIONS or not isinstance(key, str) or not key.strip():
        return None
    if kind == "said" and decision not in ("allow", "ask"):
        return None
    if kind == "folder" and row.get("access", "change") not in ACCESS:
        return None
    if kind == "program" and (row.get("match") not in MATCHES or not isinstance(row.get("within", ""), str)):
        return None
    if kind == "connector" and not ((isinstance(row.get("tool"), str) and row["tool"]) or row.get("group") == "write"):
        return None
    return row


def program_holds(row: dict, exe: str, names: Iterable[str] = (), package: str = "") -> bool:
    """Whether a program row names this program: its exe, its package key, or a word of the row in its name or
    file name."""
    if row["match"] == "path":
        return bool(exe) and fold(row["key"]) == fold(exe)
    if row["match"] == "package":
        return bool(package) and row["key"].lower() == package.lower()
    said = " ".join([*names, os.path.basename(exe)]).lower()
    return row["key"].lower() in said


class Rules:
    """The table in `desktop`/rules.json."""

    def __init__(self, desktop: Path):
        self.desktop = Path(desktop)
        self.path = self.desktop / FILE
        self.lock = _lock(self.path)

    def rows(self, kind: str = "") -> list[dict]:
        """The rows, oldest first; with `kind`, those of that kind."""
        return [row for row in self._load() if not kind or row["kind"] == kind]

    def _read(self) -> bytes:
        """The file's bytes, waiting out a program that holds it for an instant as storage.replace does."""
        for _ in range(19):
            try:
                return self.path.read_bytes()
            except PermissionError:
                time.sleep(0.05)
        return self.path.read_bytes()

    def _load(self) -> list[dict]:
        seen = _READ.get(self.path)
        try:
            info = os.stat(self.path)
            if seen is not None and seen[0] == _stamp(info):
                return [dict(row) for row in seen[1]]
            data = self._read()
        except FileNotFoundError:
            return self._migrate()
        except OSError:
            if seen is None:
                raise
            return [dict(row) for row in seen[1]]
        try:
            # Notepad saves UTF-8 with a byte order mark; any other encoding is no table.
            rows = json.loads(data.decode("utf-8-sig"))["rows"]
            if not isinstance(rows, list):
                raise TypeError
        except (ValueError, KeyError, TypeError):
            return self._set_aside(data)
        rows = [row for row in map(valid, rows) if row]
        _READ[self.path] = (_stamp(info), rows)
        return [dict(row) for row in rows]

    def _set_aside(self, data: bytes) -> list[dict]:
        """A file that is not the table: copied aside, and an empty table in its place for later choices."""
        with self.lock:
            aside = self.path.with_name(f"{FILE}.corrupted.{time.strftime('%Y%m%d-%H%M%S')}")
            try:
                if self.path.read_bytes() != data:
                    return self._load()
                shutil.copyfile(self.path, aside)
                self._save([])
            except OSError:
                return []
            logger.warning("rules.json could not be read; kept as %s, and the defaults hold", aside.name)
            return []

    def _migrate(self) -> list[dict]:
        """No table yet: the earlier versions' choices gathered once, written here, and their files retired."""
        with self.lock:
            if self.path.exists():
                return self._load()
            rows, olds = _gather(self.desktop)
            if not olds:
                return []
            try:
                self._save(rows)
            except OSError:
                # Read again from the old files next time; nothing is retired before the table holds it.
                logger.warning("rules.json could not be written; the earlier files stay as they are")
                return rows
            for old in olds:
                _retire(old)
            return rows

    def _save(self, rows: list[dict]) -> None:
        atomic_write_text(self.path, json.dumps({"form": FORM, "rows": rows}, ensure_ascii=False, indent=1))
        _READ[self.path] = (_stamp(os.stat(self.path)), [dict(row) for row in rows])

    def change(self, fn: Callable[[list[dict]], object]) -> list[dict]:
        """`fn` given the rows to change in place, under the table's lock; the rows after."""
        with self.lock:
            rows = self._load()
            fn(rows)
            self._save(rows)
            return rows

    def put(self, row: dict) -> dict:
        """`row` kept in place of a row that names the same thing (`_key`); ValueError for one that is not whole."""
        if valid({**row, "id": 0}) is None or row.get("by") not in BY:
            raise ValueError("rules_invalid")
        kept: list[dict] = []

        def put_in(rows: list[dict]) -> None:
            old = next((r for r in rows if _key(r) == _key(row)), None)
            new = {**row, "id": old["id"] if old else max((r["id"] for r in rows), default=0) + 1,
                   "at": row.get("at") or time.time()}
            if old is None:
                rows.append(new)
            else:
                rows[rows.index(old)] = new
            kept.append(new)
        self.change(put_in)
        return kept[0]

    def replace(self, test: Callable[[dict], bool], row: dict | None = None) -> None:
        """The rows `test` holds taken out and `row` kept in their place in one write, so no reader sees neither."""
        if row is not None and (valid({**row, "id": 0}) is None or row.get("by") not in BY):
            raise ValueError("rules_invalid")

        def swap(rows: list[dict]) -> None:
            kept = [r for r in rows if not test(r)]
            if row is not None:
                kept.append({**row, "id": max((r["id"] for r in rows), default=0) + 1, "at": time.time()})
            rows[:] = kept
        self.change(swap)

    def drop(self, test: Callable[[dict], bool]) -> list[dict]:
        """The rows `test` holds, taken out; the ones taken."""
        gone: list[dict] = []

        def drop_in(rows: list[dict]) -> None:
            gone.extend(row for row in rows if test(row))
            rows[:] = [row for row in rows if not test(row)]
        if any(test(row) for row in self.rows()):
            self.change(drop_in)
        return gone


# ---------------------------------------------------------------- earlier versions --

def _old(path: Path) -> dict:
    """An earlier version's file, {} when it is missing or damaged."""
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _strings(data: dict, key: str) -> list[str]:
    values = data.get(key)
    return [v for v in values if isinstance(v, str) and v.strip()] if isinstance(values, list) else []


def _dicts(data: dict, key: str) -> list[dict]:
    values = data.get(key)
    return [v for v in values if isinstance(v, dict)] if isinstance(values, list) else []


def _gather(desktop: Path) -> tuple[list[dict], list[Path]]:
    """The rows earlier versions' files hold, and those files. Each is read on its own: one missing or damaged gives
    no rows and the others still count."""
    rows: list[dict] = []
    olds = [desktop / name for name in (SHELL, DESK, SITES, CONNECTORS, STANDING) if (desktop / name).exists()]
    now = time.time()

    def put(**row) -> None:
        at = row.pop("at", None)
        rows.append({"id": len(rows) + 1, "by": "earlier",
                     "at": at if isinstance(at, (int, float)) and not isinstance(at, bool) else now, **row})

    shell = _old(desktop / SHELL)
    folders = _strings(shell, "folders")
    read_only = {fold(p) for p in _strings(shell, "read_only")}
    for place in folders:
        put(kind="folder", key=place, decision="allow", access="read" if fold(place) in read_only else "change")
    # One of the person's own folders set to read only is in read_only alone.
    granted = {fold(p) for p in folders}
    for place in _strings(shell, "read_only"):
        if fold(place) not in granted:
            put(kind="folder", key=place, decision="allow", access="read")
    # Taken back: asked for from then on.
    for place in _strings(shell, "removed"):
        put(kind="folder", key=place, decision="ask")
    for rule in _dicts(shell, "rules"):
        if isinstance(rule.get("program"), str) and isinstance(rule.get("folder"), str):
            put(kind="program", match="path", key=rule["program"], within=rule["folder"], decision="allow",
                shown=str(rule.get("shown") or os.path.basename(rule["program"])), at=rule.get("at"))
    desk = _old(desktop / DESK)
    # A program kept with a tier: allowed at that tier, each act still judged as before.
    for grant in _dicts(desk, "grants"):
        if isinstance(grant.get("key"), str) and grant["key"]:
            put(kind="program", match="path" if os.path.isabs(grant["key"]) else "package", key=grant["key"],
                decision="allow", shown=str(grant.get("name") or ""), exe=str(grant.get("exe") or ""),
                **{k: str(grant[k]) for k in ("signer", "hash", "since") if grant.get(k)},
                **({"tier": grant["tier"]} if grant.get("tier") in TIERS else {}))
    for word in _strings(desk, "block"):
        put(kind="program", match="name", key=word, decision="deny")
    # Only a site kept with "act" let anything through (web/gate.Allowed of before).
    for site, kinds in _old(desktop / SITES).items():
        if isinstance(site, str) and site and isinstance(kinds, list) and "act" in kinds:
            put(kind="site", key=site, decision="allow")
    connectors = _old(desktop / CONNECTORS)
    tools = connectors.get("tools") if isinstance(connectors.get("tools"), dict) else {}
    for name, row in tools.items():
        server, _, tool = str(name).partition("/")
        if server and tool and isinstance(row, dict) and row.get("mode") in ("always", "never"):
            put(kind="connector", key=server, tool=tool, fp=str(row.get("fp") or ""), at=row.get("at"),
                decision="allow" if row["mode"] == "always" else "deny")
    groups = connectors.get("groups") if isinstance(connectors.get("groups"), dict) else {}
    for server, row in groups.items():
        if isinstance(server, str) and server and isinstance(row, dict) and row.get("write") == "never":
            put(kind="connector", key=server, group="write", decision="deny")
    for rule in _dicts(_old(desktop / STANDING), "rules"):
        if isinstance(rule.get("text"), str) and rule["text"].strip():
            about = [q for q in rule.get("about") or [] if isinstance(q, str)]
            put(kind="said", key=rule["text"], decision="allow", conversation=str(rule.get("conversation") or ""),
                at=rule.get("at"), **({"about": about} if about else {}))
    return rows, olds


def _retire(path: Path) -> None:
    """An earlier file whose rows are in the table, renamed .migrated; the connectors' file keeps what is no rule
    (the programs allowed to start, where each kept value goes)."""
    try:
        if path.name == CONNECTORS:
            data = _old(path)
            if data:
                data.pop("tools", None)
                data.pop("groups", None)
                atomic_write_text(path, json.dumps(data, ensure_ascii=False, indent=1))
            return
        os.replace(path, path.with_name(path.name + MIGRATED))
    except OSError:
        logger.warning("%s could not be retired after its rules moved to rules.json", path.name)
