"""The runtime database (runtime/mibo.db): one SQLite file for the chats, the embedding cache, the finds, the feed,
the sources and the situation. One connection per file, shared by threads under one lock; WAL, one transaction a write.
secure_delete and `scrubbed` leave no copy of forgotten words in mibo.db or its WAL. The chats' full-text index is
chatindex.py's."""
from __future__ import annotations

import contextlib
import dataclasses
import hashlib
import json
import logging
import os
import sqlite3
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from mibo.store import chatindex
from mibo.store.appfiles import was_damaged
from mibo.store.storage import remove, replace

logger = logging.getLogger("agent.db")

FILE = "mibo.db"
BUSY_S = 10.0
JOURNAL_MAX = 4 * 1024 * 1024
# Between the name of a database set aside as damaged and the time it was (`_opened`).
DAMAGED = ".damaged."

# A page message row's kind: "message" is what the page shows; another kind (a summary marker, say) is kept in
# the same table at its own seq and left alone by PageChat, which reads and writes only its own kind.
# A row that holds a whole thing as JSON (a find, an event's extra, a showing) keeps beside it, as
# columns, only what a query picks rows by.
SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS chatlog (
    conv TEXT NOT NULL, seq INTEGER NOT NULL, t REAL NOT NULL, t1 REAL,
    user_id TEXT NOT NULL, name TEXT NOT NULL, text TEXT NOT NULL,
    self INTEGER NOT NULL DEFAULT 0, gone INTEGER NOT NULL DEFAULT 0, mid TEXT,
    PRIMARY KEY (conv, seq)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS page_chats (
    id TEXT PRIMARY KEY, conversation TEXT NOT NULL, title TEXT NOT NULL, at TEXT NOT NULL,
    seq INTEGER NOT NULL) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS page_messages (
    chat TEXT NOT NULL, seq INTEGER NOT NULL, kind TEXT NOT NULL DEFAULT 'message', body TEXT NOT NULL,
    PRIMARY KEY (chat, seq)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS embeddings (
    model TEXT NOT NULL, key TEXT NOT NULL, vec BLOB NOT NULL, PRIMARY KEY (model, key)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS library (
    id TEXT PRIMARY KEY, seen_at INTEGER NOT NULL, state TEXT NOT NULL, via TEXT NOT NULL, source TEXT NOT NULL,
    item TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS library_seen_at ON library (seen_at);
CREATE TABLE IF NOT EXISTS feed_events (
    n INTEGER PRIMARY KEY, at REAL NOT NULL, id TEXT NOT NULL, action TEXT NOT NULL, site TEXT NOT NULL,
    kind TEXT NOT NULL, extra TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS feed_events_id ON feed_events (id);
CREATE TABLE IF NOT EXISTS feed_topics (n INTEGER PRIMARY KEY, topic TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS feed_platforms (n INTEGER PRIMARY KEY, key TEXT NOT NULL, fed INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS shown (
    n INTEGER PRIMARY KEY, at REAL NOT NULL, id TEXT NOT NULL, gated INTEGER NOT NULL, row TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS shown_id ON shown (id);
CREATE TABLE IF NOT EXISTS source_state (
    key TEXT PRIMARY KEY, reads INTEGER NOT NULL, fails INTEGER NOT NULL, items INTEGER NOT NULL,
    points REAL NOT NULL, hides INTEGER NOT NULL, blocked INTEGER NOT NULL, tried INTEGER NOT NULL) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS own_feeds (key TEXT PRIMARY KEY, n INTEGER NOT NULL, entry TEXT NOT NULL) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS source_reads (
    key TEXT PRIMARY KEY, at INTEGER NOT NULL, count INTEGER NOT NULL, error TEXT NOT NULL) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS situation (name TEXT PRIMARY KEY, value TEXT NOT NULL) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS hosts (
    site TEXT PRIMARY KEY, fails INTEGER NOT NULL, fail_at REAL NOT NULL, ok_at REAL NOT NULL, wall_at REAL NOT NULL,
    mode TEXT NOT NULL) WITHOUT ROWID;
"""
# Columns added since a table was first made, which a database from before gets when it opens.
ADDED = {"feed_platforms": ("fed INTEGER NOT NULL DEFAULT 0",)}
# The meta row that says the chat record took in the page's copy of what it lacked (recall/chatlog.ChatLog.backfill).
BACKFILLED = "chatlog_backfilled"
# What a backup carries: everything but the chat record, which a forget must reach in full.
BACKED_UP = ("page_chats", "page_messages", "embeddings", "library", "feed_events", "feed_topics", "feed_platforms",
             "shown", "source_state", "own_feeds", "source_reads", "situation", "hosts")


class Db:
    """One database file: `read` for queries, `write` for a transaction (nested ones join the outer)."""

    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(path, timeout=BUSY_S, isolation_level=None, check_same_thread=False)
        self._lock = threading.RLock()
        self._depth = 0
        self._commits = 0
        try:
            self._prepare()
        except BaseException:
            self._conn.close()
            raise

    def _prepare(self) -> None:
        # trusted_schema off: a database a restore attaches runs no function of its own schema. The write-ahead log
        # is cut back to JOURNAL_MAX after each checkpoint, so one large write does not leave a large file behind.
        for pragma in ("journal_mode=WAL", "synchronous=NORMAL", "secure_delete=ON", "trusted_schema=OFF",
                       f"journal_size_limit={JOURNAL_MAX}"):
            self._conn.execute(f"PRAGMA {pragma}")
        self._conn.executescript(SCHEMA)
        for statement in chatindex.SCHEMA:
            self._conn.execute(statement)
        for table, columns in ADDED.items():
            have = {row[1] for row in self._conn.execute(f"PRAGMA table_info({table})")}
            for column in columns:
                if column.split()[0] not in have:
                    self._conn.execute(f"ALTER TABLE {table} ADD COLUMN {column}")
        # Windows ACLs do not map to POSIX mode bits.
        with contextlib.suppress(OSError):
            os.chmod(self.path, 0o600)

    def read(self, sql: str, args=()) -> list[tuple]:
        with self._lock:
            return self._conn.execute(sql, args).fetchall()

    @contextmanager
    def write(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            if self._depth:
                self._depth += 1
                try:
                    yield self._conn
                finally:
                    self._depth -= 1
                return
            self._conn.execute("BEGIN IMMEDIATE")
            self._depth = 1
            try:
                yield self._conn
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise
            else:
                self._conn.execute("COMMIT")
                self._commits += 1
            finally:
                self._depth = 0

    def version(self) -> tuple[int, int]:
        """Changes when anything is committed, by this process or another: for a reader that keeps what it read."""
        with self._lock:
            return self._commits, self._conn.execute("PRAGMA data_version").fetchone()[0]

    def settle(self) -> None:
        """What was committed is on the disk for good; else the computer's own sudden end may lose the last of it
        (synchronous NORMAL)."""
        with self._lock:
            self._conn.execute("PRAGMA wal_checkpoint(PASSIVE)")

    def cut_back(self) -> None:
        """The WAL's pages go into the file and the WAL is cut to nothing."""
        with self._lock:
            self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    def scrubbed(self) -> None:
        """After a forget or a delete: no copy of the words is left in the chats' index or the WAL. A database set aside as
        damaged, whose words cannot be told apart, goes with any."""
        with self.write() as conn:
            chatindex.compact(conn)
        self.cut_back()
        remove(self.path.parent.glob(self.path.name + DAMAGED + "*"), 1)

    def close(self) -> None:
        with self._lock:
            self._conn.close()


def _opened(path: Path) -> Db:
    """The database at `path`. One that is none any more, cut short or written over, is set aside with its log and a new
    one begins, which the chat says: the restore of a backup is in Settings, which opens only with the app."""
    try:
        return Db(path)
    except sqlite3.OperationalError:
        # In use, no room left or not to be opened: the file itself may be whole.
        raise
    except sqlite3.DatabaseError as error:
        aside = path.with_name(f"{path.name}{DAMAGED}{datetime.now():%Y%m%d-%H%M%S}")
        for end in ("-wal", "-shm", ""):
            with contextlib.suppress(FileNotFoundError):
                replace(f"{path}{end}", f"{aside}{end}")
        logger.error("%s does not open (%s): kept aside as %s, and a new one begins", path, error, aside.name)
        was_damaged(path.parent, "chats", aside.name)
        return Db(path)


_open: dict[str, Db] = {}
_guard = threading.Lock()


def at(runtime: Path) -> Db:
    """The database of the runtime folder `runtime`, opened once per process; a home's old files move in on the
    first open."""
    key = os.path.abspath(Path(runtime) / FILE)
    with _guard:
        db = _open.get(key)
        if db is None:
            db = _open[key] = _opened(Path(key))
            move_in(db, Path(runtime))
            with db.write() as conn:
                chatindex.build(conn)
        return db


def close(runtime: Path) -> None:
    """Close the runtime's database, if this process opened it: before a restore or a reset replaces the file."""
    with _guard:
        db = _open.pop(os.path.abspath(Path(runtime) / FILE), None)
    if db is not None:
        db.close()


def snapshot(runtime: Path, target: Path) -> bool:
    """A consistent copy of the runtime's database at `target` through SQLite's backup API, without the chat
    record; False when the runtime has no database."""
    if not (Path(runtime) / FILE).is_file():
        return False
    source = at(runtime)
    copy = sqlite3.connect(target, isolation_level=None)
    try:
        with source._lock:
            source._conn.backup(copy)
        # One file in the archive, no -wal beside it.
        copy.execute("PRAGMA journal_mode=DELETE")
        copy.execute("DELETE FROM chatlog")
        # The index holds the record's words too; a restore builds it again.
        for table in chatindex.TABLES:
            copy.execute(f"DROP TABLE {table}")
        copy.execute("VACUUM")
    finally:
        copy.close()
    return True


def take_back(runtime: Path, archived: Path | None) -> None:
    """A restore: what a backup carries, from the database `archived` (None: an archive with none), in place of
    the runtime's own; the chat record stays as it is, the chats' index is built again, and the next start takes in what it lacks of the chats brought
    (BACKFILLED). A table an older backup does not have is left empty, and a column it does not have takes its default."""
    db = at(runtime)
    with db._lock:
        held: set[str] = set()
        if archived is not None:
            db._conn.execute("ATTACH DATABASE ? AS archived", (str(archived),))
            held = {name for name, in db._conn.execute("SELECT name FROM archived.sqlite_master WHERE type = 'table'")}
        try:
            with db.write() as conn:
                for table in BACKED_UP:
                    conn.execute(f"DELETE FROM {table}")
                    if table in held:
                        # By the names this table has: the archive's own are never written into the statement.
                        own = [row[1] for row in conn.execute(f"PRAGMA main.table_info({table})")]
                        kept = {row[1] for row in conn.execute(f"PRAGMA archived.table_info({table})")}
                        columns = ", ".join(name for name in own if name in kept)
                        conn.execute(f"INSERT INTO {table} ({columns}) SELECT {columns} FROM archived.{table}")
                conn.execute("DELETE FROM meta WHERE key = ?", (BACKFILLED,))
                chatindex.clear(conn)
                chatindex.build(conn)
        finally:
            if archived is not None:
                db._conn.execute("DETACH DATABASE archived")
    db.cut_back()


def empty(runtime: Path) -> None:
    """Every row goes, the chat record's too: for a reset, where another program keeps the file from being deleted."""
    db = at(runtime)
    with db.write() as conn:
        for table in ("meta", "chatlog", *BACKED_UP):
            conn.execute(f"DELETE FROM {table}")
        chatindex.build(conn)
    db.scrubbed()


# ---- the one-time move of a home's files from before the database ----------------------------------------

def _log_rows(path: Path) -> list[dict]:
    from mibo.recall.chatlog import clean_row  # noqa: PLC0415 up

    by_seq = {row["seq"]: row for row in map(clean_row, _lines(path)) if row is not None}
    return [by_seq[s] for s in sorted(by_seq)]


def _old_files(runtime: Path) -> list[Path]:
    desktop = runtime / "desktop"
    return [*sorted((runtime / "log").glob("*.jsonl")), desktop / "browser-chat.json",
            *sorted((desktop / "chats").glob("*.json")), runtime / "embeddings.jsonl"]


def _read_old(runtime: Path, moving: dict[Path, Path]) -> tuple[tuple[dict, list, dict], set]:
    """What the old files hold: ({chat key: record rows}, the page's chats, {(model, key): vector}), and the files
    that could not be placed (a chat file that does not parse, a record of no known chat): those are kept."""
    from mibo.model.embeddings import blob_of  # noqa: PLC0415 up

    records, chats, stored, unplaced = {}, [], {}, set()
    for path, now in moving.items():
        if path.suffix == ".json":
            try:
                saved = json.loads(now.read_text(encoding="utf-8"))
            except ValueError:
                saved = None
            if not isinstance(saved, dict):
                logger.warning("[Agent] a chat file that does not read was not moved: %s", path.name)
                unplaced.add(path)
                continue
            messages = [m for m in saved.get("messages") or [] if isinstance(m, dict) and isinstance(m.get("seq"), int)]
            chats.append(("main" if path.name == "browser-chat.json" else path.stem, str(saved.get("conversation") or ""),
                          str(saved.get("title") or ""), str(saved.get("at") or ""), int(saved.get("seq") or 0), messages))
        elif path.name == "embeddings.jsonl":
            for line in now.read_text(encoding="utf-8").splitlines():
                try:
                    rec = json.loads(line)
                    stored[(rec["model"], rec["key"])] = blob_of(rec["vec"])
                except (ValueError, KeyError, TypeError):
                    continue
    # A record's file is named by a hash of its chat key: the key is one of the page's chats, a chat the recent
    # turns or the memory bookkeeping name (rooms among them), or the speaker of one of its own lines.
    keys = {f"private:browser:{chat[1]}" for chat in chats}
    for name, fields in (("recent.json", ("convs",)), ("memory_state.json", ("per_conv", "lost_lines"))):
        try:
            saved = json.loads((runtime / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        keys |= {str(k) for f in fields if isinstance(saved, dict) and isinstance(saved.get(f), dict) for k in saved[f]}
    for path, now in moving.items():
        if path.suffix == ".jsonl" and path.name != "embeddings.jsonl":
            rows = _log_rows(now)
            names = keys | {"private:" + r["user_id"] for r in rows if r["user_id"]}
            conv = next((k for k in names if hashlib.sha256(k.encode("utf-8")).hexdigest()[:32] == path.stem), None)
            if conv is None:
                logger.warning("[Agent] a chat record of no known chat was not moved: %s", path.name)
                unplaced.add(path)
            else:
                records[conv] = rows
    return (records, chats, stored), unplaced


def _move(db: Db, key: str, old: list[Path], read: Callable, write: Callable) -> None:
    """Files `old` from before the database moved in once (meta row `key`), in one transaction, then deleted. A move
    that does not read back is undone; an unplaced file stays as *.unmoved; one turning up after the move is deleted."""
    old = [path for path in old if path.is_file()]
    if old and not db.read("SELECT 1 FROM meta WHERE key = ?", (key,)):
        moving = {path: path.rename(path.with_name(path.name + ".moving")) for path in old}
        held, unplaced = read(moving)
        try:
            with db.write() as conn:
                write(conn, held)
                conn.execute("INSERT INTO meta VALUES (?, '1')", (key,))
        except sqlite3.Error as error:
            logger.error("[Agent] the old files did not move into %s (%s); they stay as they were", db.path, error)
            for path, now in moving.items():
                now.replace(path)
            return
        # The whole move went through the write-ahead log: cut it back now.
        db.cut_back()
        for path in unplaced:
            moving.pop(path).replace(path.with_name(path.name + ".unmoved"))
        old = list(moving.values())
    for path in old:
        path.unlink()


def _write_chats(conn: sqlite3.Connection, held: tuple) -> None:
    from mibo.recall.chatlog import row_args  # noqa: PLC0415 up

    records, chats, stored = held
    for conv, rows in records.items():
        conn.executemany("INSERT OR REPLACE INTO chatlog VALUES (?,?,?,?,?,?,?,?,?,?)", [row_args(conv, r) for r in rows])
    for ident, conversation, title, when, seq, messages in chats:
        conn.execute("INSERT OR REPLACE INTO page_chats VALUES (?,?,?,?,?)", (ident, conversation, title, when, seq))
        conn.executemany("INSERT OR REPLACE INTO page_messages(chat, seq, body) VALUES (?,?,?)",
                         [(ident, m["seq"], json.dumps(m, ensure_ascii=False)) for m in messages])
    conn.executemany("INSERT OR REPLACE INTO embeddings VALUES (?,?,?)",
                     [(model, key, vec) for (model, key), vec in stored.items()])
    # Read back: every row moved is in the database.
    def count(sql: str, arg: tuple) -> int:
        return conn.execute(sql, arg).fetchone()[0]

    if not (all(count("SELECT count(*) FROM chatlog WHERE conv = ?", (conv,)) == len(rows)
                for conv, rows in records.items())
            and all(count("SELECT count(*) FROM page_messages WHERE chat = ?", (chat[0],)) == len(chat[5])
                    for chat in chats)
            and count("SELECT count(*) FROM embeddings", ()) >= len(stored)):
        raise sqlite3.DatabaseError("the moved rows do not read back")
    logger.info("[Agent] moved %d chat records, %d page chats and %d vectors into %s",
                len(records), len(chats), len(stored), FILE)


# The finds' files: the library, the feed's events and topics, the showings, the sources' state and the person's own
# feeds, and the situation.
FINDS = ("library/items.jsonl", "feed.json", "shown.jsonl", "sources_taste.json", "sources.json", "situation.json")


def _lines(path: Path) -> list[dict]:
    """The lines of a JSON-lines file that read as objects; a torn or damaged line is passed over, as the
    file's readers passed it over."""
    found = []
    for raw in path.read_bytes().split(b"\n"):
        try:
            row = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            continue
        if isinstance(row, dict):
            found.append(row)
    return found


def _read_finds(runtime: Path, moving: dict[Path, Path]) -> tuple[dict[str, list[tuple]], set[Path]]:
    """{table: rows} from the finds' files, and the files that could not be placed: a whole-object file that does
    not read as one."""
    from mibo.feed.sources import weights  # noqa: PLC0415 up
    from mibo.store import library  # noqa: PLC0415 cycle

    rows: dict[str, list[tuple]] = {}
    unplaced = set()
    by_name = {path.relative_to(runtime).as_posix(): (path, now) for path, now in moving.items()}
    known = {f.name for f in dataclasses.fields(library.Item)}

    def whole(name: str) -> dict | None:
        path, now = by_name[name]
        try:
            saved = json.loads(now.read_text(encoding="utf-8"))
        except (UnicodeDecodeError, ValueError):
            saved = None
        if not isinstance(saved, dict):
            logger.warning("[Agent] a file that does not read was not moved: %s", path.name)
            unplaced.add(path)
            return None
        return saved

    if "library/items.jsonl" in by_name:
        items = {}
        for row in _lines(by_name["library/items.jsonl"][1]):
            if row.get("id") and row.get("url"):
                item = library.Item(**{k: v for k, v in row.items() if k in known})
                items[item.id] = library.row(item)
        rows["library"] = list(items.values())
    if "feed.json" in by_name and (saved := whole("feed.json")) is not None:
        rows.update(_feed_rows(saved))
    if "shown.jsonl" in by_name:
        rows["shown"] = [(None, r.pop("at"), r.pop("id"), bool(r.pop("gated", False)), json.dumps(r, ensure_ascii=False))
                         for r in _lines(by_name["shown.jsonl"][1]) if "at" in r and "id" in r]
    if "sources_taste.json" in by_name and (saved := whole("sources_taste.json")) is not None:
        state = saved.get("sources") if isinstance(saved.get("sources"), dict) else {}
        rows["source_state"] = [(str(key), *({**weights._blank(), **{f: v for f, v in row.items() if f in weights.FIELDS}}[f]
                                             for f in weights.FIELDS))
                                for key, row in state.items() if isinstance(row, dict)]
    if "sources.json" in by_name and (saved := whole("sources.json")) is not None:
        rows.update(_sources_rows(saved))
    if "situation.json" in by_name and (saved := whole("situation.json")) is not None:
        rows.update(_situation_rows(saved))
    return rows, unplaced


def _feed_rows(saved: dict) -> dict[str, list[tuple]]:
    events = saved.get("events") if isinstance(saved.get("events"), list) else []
    topics = saved.get("topics") if isinstance(saved.get("topics"), list) else []
    # An event of five, from before events kept the model's snapshot, gets an empty one.
    return {"feed_events": [(None, *e[:5], json.dumps(e[5] if len(e) == 6 else {}, ensure_ascii=False))
                            for e in events if isinstance(e, list)
                            and (len(e) == 5 or (len(e) == 6 and isinstance(e[5], dict)))],
            "feed_topics": [(None, t) for t in topics if isinstance(t, str)]}


def _sources_rows(saved: dict) -> dict[str, list[tuple]]:
    own = {e["key"]: e for e in saved.get("own") or [] if isinstance(e, dict) and e.get("key") and e.get("url")}
    last = saved.get("last") if isinstance(saved.get("last"), dict) else {}
    return {"own_feeds": [(key, n, json.dumps(e, ensure_ascii=False)) for n, (key, e) in enumerate(own.items())],
            "source_reads": [(key, int(r.get("at") or 0), int(r.get("count") or 0), str(r.get("error") or ""))
                             for key, r in last.items() if isinstance(r, dict)]}


def _situation_rows(saved: dict) -> dict[str, list[tuple]]:
    from mibo.store import situation  # noqa: PLC0415 cycle

    factors = saved.get("factors") if isinstance(saved.get("factors"), dict) else {}
    rows = [(name, json.dumps(row, ensure_ascii=False, sort_keys=True)) for name, row in factors.items()
            if name in situation.NAMES and isinstance(row, dict) and isinstance(row.get("by"), dict)]
    if saved.get("probed"):
        rows.append(("probed", json.dumps(float(saved["probed"]))))
    hosts = saved.get("hosts") if isinstance(saved.get("hosts"), dict) else {}
    return {"situation": rows,
            "hosts": [(site, *({**situation._blank_host(), **row}[f] for f in situation.HOST_FIELDS))
                      for site, row in hosts.items() if isinstance(row, dict)]}


def _write_finds(conn: sqlite3.Connection, rows: dict[str, list[tuple]]) -> None:
    for table, found in rows.items():
        before = conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
        if found:
            conn.executemany(f"INSERT INTO {table} VALUES ({','.join('?' * len(found[0]))})", found)
        # Read back: every row moved is in the table.
        if conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] != before + len(found):
            raise sqlite3.DatabaseError(f"the moved rows of {table} do not read back")
    logger.info("[Agent] moved the finds into %s: %s", FILE, ", ".join(f"{len(v)} {k}" for k, v in rows.items()))


def move_in(db: Db, runtime: Path) -> None:
    """A home's files from before the database, each kind once (`_move`): the chat record (log/*.jsonl), the page's
    chats (desktop/browser-chat.json, desktop/chats/*.json) and the embedding cache (embeddings.jsonl); then the
    finds (FINDS)."""
    desktop = runtime / "desktop"
    # A move cut short: its files are taken as they were.
    for folder in (runtime, runtime / "log", desktop, desktop / "chats", runtime / "library"):
        for moving in folder.glob("*.moving"):
            moving.replace(moving.with_name(moving.name[:-len(".moving")]))
    _move(db, "moved", _old_files(runtime), lambda moving: _read_old(runtime, moving), _write_chats)
    for path in (runtime / "log").glob(".*.jsonl.append.lock"):
        path.unlink()
    for folder in (runtime / "log", desktop / "chats"):
        with contextlib.suppress(OSError):
            folder.rmdir()
    _move(db, "moved_finds", [runtime / name for name in FINDS], lambda moving: _read_finds(runtime, moving),
          _write_finds)
