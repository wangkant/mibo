"""One full-text index over the chats, as dsh's session-search-sqlite keeps one: FTS5 trigrams of each text folded (NFKC
and case folded a character at a time, one space for each run of whitespace), and the bigrams of CJK runs, which reach
the terms of one or two such characters trigrams cannot. A row per text: a page chat's name, a message's words, a step of
a reply (what it did and the files it made or gave) and a line of the character's record (recall/chatlog.py). Their
writers keep it in their own transaction; a candidate it gives is checked against the text it came from."""
from __future__ import annotations

import json
import re
import sqlite3
import unicodedata
from collections.abc import Iterable, Sequence
from datetime import datetime
from functools import lru_cache

# A chat's name (at seq 0), a message's words, one step of a reply (`part`: its place in the trace), a record line.
TITLE, MESSAGE, STEP, LINE = 0, 1, 2, 3
PAGE = (TITLE, MESSAGE, STEP)
# The meta row of the build: another value builds the index again from the tables (`build`).
BUILT, VERSION = "search_index", "1"
# The meta row that says rows left since the last `compact`.
DROPPED = "search_dropped"
# The trigrams one term asks for at most, spread over it, as dsh's MAX_TRIGRAMS: the check covers the rest.
TRIGRAMS = 24
# Steps whose "what" is the turn's random token (shell/tool.py), which names its checkpoints and cards, not what it did.
TOKEN_STEPS = frozenset({"changes", "presented"})
# The step whose "told" names the files it gave (shell/tool.py present_files).
GAVE_FILES = "presented"

TABLES = ("search_docs", "search_text", "search_grams")
SCHEMA = (
    "CREATE TABLE IF NOT EXISTS search_docs (doc INTEGER PRIMARY KEY, kind INTEGER NOT NULL, owner TEXT NOT NULL, "
    "seq INTEGER NOT NULL, part INTEGER NOT NULL, at REAL NOT NULL, till REAL NOT NULL, size INTEGER NOT NULL)",
    "CREATE UNIQUE INDEX IF NOT EXISTS search_docs_of ON search_docs (owner, seq, kind, part)",
    "CREATE INDEX IF NOT EXISTS search_docs_at ON search_docs (kind, at)",
    "CREATE VIRTUAL TABLE IF NOT EXISTS search_text USING fts5(text, detail='none', tokenize='trigram case_sensitive 1')",
    "CREATE VIRTUAL TABLE IF NOT EXISTS search_grams USING fts5(grams, detail='none', "
    "tokenize='unicode61 remove_diacritics 0')")

_SPACES = re.compile(r"\s+")
# The scripts written without spaces between words that dsh indexes as bigrams: Hangul Jamo, Hiragana and Katakana, Hangul
# compatibility Jamo, Han (its iteration marks 々 〻 and 〇, extension A, unified, compatibility) and Hangul syllables.
_RUN = re.compile("[\u1100-\u11ff\u3005\u3007\u303b\u3040-\u30ff\u3130-\u318f\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff"
                  "\uac00-\ud7af]+")


@lru_cache(maxsize=8192)
def _folded(char: str) -> str:
    return unicodedata.normalize("NFKC", char).casefold()


def fold(text: str) -> str:
    """`text` as the index matches it: composed (NFC, as dsh's cleanText stores it), then folded a character at a time, so a
    substring of a text folds to a substring of its fold."""
    low = text.lower() if text.isascii() else "".join(map(_folded, unicodedata.normalize("NFC", text)))
    return _SPACES.sub(" ", low).strip()


def grams(folded: str) -> str:
    """The CJK bigrams of a folded text and each run's last character alone, so every one- and two-character CJK
    substring is a token or a token's start (dsh cjkGrams)."""
    return " ".join(gram for run in _RUN.findall(folded) for gram in [*(run[i:i + 2] for i in range(len(run) - 1)), run[-1]])


def step_keys(step: dict) -> tuple[str, ...]:
    """The keys of a step of a reply whose words find it: what it did, in the page's words, and the files it made or gave.
    Not its tool, whose names ("look", "plan") are words of their own."""
    tool = step.get("tool")
    return (*(() if tool in TOKEN_STEPS else ("what",)), "file", *(("told",) if tool == GAVE_FILES else ()))


def step_words(step: dict) -> str:
    """What a step of a reply is found by (`step_keys`)."""
    return " · ".join(word for key in step_keys(step) if isinstance(word := step.get(key), str) and word.strip())


def _quoted(token: str) -> str:
    return '"' + token.replace('"', '""') + '"'


def _asked(term: str) -> tuple[str, str] | None:
    """(table, MATCH expression) of the texts that may hold the folded `term`; None for one neither table reaches, which a
    scan checks (dsh compileQuery)."""
    if len(term) >= 3:
        trigrams = list(dict.fromkeys(term[i:i + 3] for i in range(len(term) - 2)))
        stride = -(-len(trigrams) // TRIGRAMS)
        return "search_text", " AND ".join(map(_quoted, dict.fromkeys([*trigrams[::stride], trigrams[-1]])))
    if _RUN.fullmatch(term) and term.isalpha():
        return "search_grams", _quoted(term) + "*" * (len(term) == 1)
    return None


def _scope(kinds: Sequence[int], owners: Iterable[str], since: float, until: float) -> tuple[list[str], list]:
    where = ["d.kind IN (SELECT value FROM json_each(?))", "d.owner IN (SELECT value FROM json_each(?))"]
    args: list = [json.dumps(list(kinds)), json.dumps(list(owners))]
    if since:
        where.append("d.till >= ?")
        args.append(since)
    if until:
        where.append("d.at <= ?")
        args.append(until)
    return where, args


def find(store, kinds: Sequence[int], owners: Iterable[str], terms: Iterable[str], every: bool,
         since: float = 0.0, until: float = 0.0) -> list[tuple[int, str, int, int]]:
    """(kind, owner, seq, part) of the rows of `owners` that may hold every one of the folded `terms` (else any one),
    the newest first; with `since` and `until`, of that time. A term no table reaches leaves the rest to the check."""
    where, args = _scope(kinds, owners, since, until)
    asked = [_asked(term) for term in dict.fromkeys(terms) if term]
    if not asked:
        return []
    clauses = [f"d.doc IN (SELECT rowid FROM {table} WHERE {table} MATCH ?)" for table, _ in filter(None, asked)]
    matched = [expression for _, expression in filter(None, asked)]
    if every:
        where += clauses
        args += matched
    elif None not in asked:
        where.append("(" + " OR ".join(clauses) + ")")
        args += matched
    return store.read(f"SELECT d.kind, d.owner, d.seq, d.part FROM search_docs AS d WHERE {' AND '.join(where)} "
                      "ORDER BY d.at DESC, d.doc DESC", args)


def newest(store, kinds: Sequence[int], owners: Iterable[str], since: float, until: float,
           most: int) -> list[tuple[int, str, int, int]]:
    """(kind, owner, seq, part) of the newest `most` rows of `owners` said from `since` to `until`."""
    where, args = _scope(kinds, owners, since, until)
    return store.read(f"SELECT d.kind, d.owner, d.seq, d.part FROM search_docs AS d WHERE {' AND '.join(where)} "
                      "ORDER BY d.at DESC, d.doc DESC LIMIT ?", [*args, most])


def pool(store, kinds: Sequence[int], owners: Iterable[str], since: float = 0.0, until: float = 0.0) -> tuple[int, int]:
    """How many rows of `owners` there are, and their length in all: what BM25 weighs a term and a length by."""
    where, args = _scope(kinds, owners, since, until)
    (count, size), = store.read(f"SELECT count(*), coalesce(sum(d.size), 0) FROM search_docs AS d WHERE {' AND '.join(where)}",
                                args)
    return count, size


def _gone(conn: sqlite3.Connection, docs: list[int]) -> None:
    if not docs:
        return
    for table, key in (("search_docs", "doc"), ("search_text", "rowid"), ("search_grams", "rowid")):
        conn.executemany(f"DELETE FROM {table} WHERE {key} = ?", [(doc,) for doc in docs])
    conn.execute("INSERT OR REPLACE INTO meta VALUES (?, '1')", (DROPPED,))


def drop(conn: sqlite3.Connection, owner: str, kinds: Sequence[int], seqs: Iterable[int] | None = None) -> None:
    """The rows of `owner` of `kinds` leave: those of `seqs`, else all."""
    sql = "SELECT doc FROM search_docs WHERE owner = ? AND kind IN (SELECT value FROM json_each(?))"
    args: list = [owner, json.dumps(list(kinds))]
    if seqs is not None:
        sql += " AND seq IN (SELECT value FROM json_each(?))"
        args.append(json.dumps(list(seqs)))
    _gone(conn, [doc for doc, in conn.execute(sql, args)])


def put(conn: sqlite3.Connection, kind: int, owner: str, seq: int, at: float, till: float, texts: Iterable[str]) -> None:
    """`texts`, one for each part, as the rows of `owner`'s `seq` of `kind`, in place of those it had."""
    drop(conn, owner, (kind,), (seq,))
    for part, text in enumerate(texts):
        folded = fold(text)
        if not folded:
            continue
        doc = conn.execute("INSERT INTO search_docs(kind, owner, seq, part, at, till, size) VALUES (?,?,?,?,?,?,?)",
                           (kind, owner, seq, part, at, till, len(folded))).lastrowid
        conn.execute("INSERT INTO search_text(rowid, text) VALUES (?, ?)", (doc, folded))
        if cjk := grams(folded):
            conn.execute("INSERT INTO search_grams(rowid, grams) VALUES (?, ?)", (doc, cjk))


def put_line(conn: sqlite3.Connection, conv: str, row: dict) -> None:
    """A record line (chatlog's row shape) in place of its row."""
    put(conn, LINE, conv, row["seq"], row["t"], row.get("t1") or row["t"], [row["text"]])


def put_message(conn: sqlite3.Connection, chat: str, message: dict, at: float) -> None:
    """A page message's words and the steps of its reply in place of their rows."""
    text = message.get("text") if message.get("role") in ("user", "assistant") else None
    put(conn, MESSAGE, chat, message["seq"], at, at, [text] if isinstance(text, str) else [])
    put(conn, STEP, chat, message["seq"], at, at, [step_words(step) if isinstance(step, dict) else ""
                                                   for step in message.get("trace") or ()])


def clear(conn: sqlite3.Connection) -> None:
    """Every row goes, with the pages that held them."""
    for table in TABLES:
        conn.execute(f"DROP TABLE IF EXISTS {table}")
    for statement in SCHEMA:
        conn.execute(statement)
    conn.execute("DELETE FROM meta WHERE key IN (?, ?)", (BUILT, DROPPED))


def stamp(at) -> float:
    """A page chat's or message's time (ISO) as a number; 0.0 for none."""
    return datetime.fromisoformat(at).timestamp() if isinstance(at, str) and at else 0.0


def build(conn: sqlite3.Connection) -> None:
    """Once for each VERSION, and after a restore: the index from the page's chats and the record."""
    if conn.execute("SELECT 1 FROM meta WHERE key = ? AND value = ?", (BUILT, VERSION)).fetchone():
        return
    clear(conn)
    for ident, title, at in conn.execute("SELECT id, title, at FROM page_chats").fetchall():
        put(conn, TITLE, ident, 0, stamp(at), stamp(at), [title])
    for chat, body in conn.execute("SELECT chat, body FROM page_messages WHERE kind = 'message'").fetchall():
        message = json.loads(body)
        put_message(conn, chat, message, stamp(message.get("at")))
    for conv, seq, t, t1, text in conn.execute("SELECT conv, seq, t, t1, text FROM chatlog WHERE gone = 0").fetchall():
        put_line(conn, conv, {"seq": seq, "t": t, "t1": t1, "text": text})
    conn.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (BUILT, VERSION))


def compact(conn: sqlite3.Connection) -> None:
    """After rows left: each table merged into one segment, so no posting of their words stays in a page (secure_delete
    blanks the pages let go)."""
    if conn.execute("SELECT 1 FROM meta WHERE key = ?", (DROPPED,)).fetchone():
        for table in TABLES[1:]:
            conn.execute(f"INSERT INTO {table}({table}) VALUES ('optimize')")
        conn.execute("DELETE FROM meta WHERE key = ?", (DROPPED,))
