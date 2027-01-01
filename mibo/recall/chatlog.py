"""The chat log: per chat, the lines the character took in and sent, with sequence numbers, as database rows; the
ground truth notes cite. Kept while the page lists its chat, with no age or length limit (as ChatGPT and Letta keep
history); MEMORY_LOG=false keeps none. Never copied, shared across chats or backed up; no model call here."""
from __future__ import annotations

import json
import logging
import sqlite3
from collections.abc import Callable, Iterable
from datetime import datetime
from pathlib import Path

from mibo.store import chatindex, db
from mibo.store.db import BACKFILLED
from mibo.text import channels, ranking
from mibo.text.textproc import brief_web_desc

__all__ = ["ChatLog", "clean_row", "merge_refs", "quote", "refs_of", "row_args"]

logger = logging.getLogger("agent")

# How far apart the page's time of a message and its turn's time in the record may be (compaction._HEARD_AFTER_S).
_SKEW_S = 60.0
#: The most lines one search returns.
SEARCH_MAX = 20
#: A line is kept whole up to this ([own choice]: past every message typed and all but the longest answers), so what
#: was said anywhere in it is found again; and what came with a message (a file, a page, a quote) up to MATERIAL_MAX of
#: its words, enough to find the message by.
TEXT_MAX = 20_000
MATERIAL_MAX = 300
# Where versions up to 0.5.0 cut a line, and the meta row that says those have the rest of their words (`lengthen`).
_CUT_AT, _WHOLE = 2000, "chatlog_whole"
#: The log lines a note cites, at most.
REFS_MAX = 6
COLUMNS = "seq, t, t1, user_id, name, text, self, gone, mid"


def _num(value, kind=float):
    try:
        return kind(value)
    except (TypeError, ValueError, OverflowError):
        return kind(0)


def refs_of(item) -> list[int]:
    """The log lines a note or event cites (its `refs`); [] when none."""
    refs = item.get("refs") if isinstance(item, dict) else None
    if not isinstance(refs, list):
        return []
    out = [r for r in refs if isinstance(r, int) and not isinstance(r, bool) and r > 0]
    return list(dict.fromkeys(out))[:REFS_MAX]


def merge_refs(*groups: Iterable[int]) -> list[int]:
    """Several notes' or lines' refs as one: the newest REFS_MAX, in order."""
    seqs = {s for group in groups for s in group
            if isinstance(s, int) and not isinstance(s, bool) and s > 0}
    return sorted(seqs)[-REFS_MAX:]


def recorded(text: str) -> str:
    """The words of a line as the record keeps them (TEXT_MAX, MATERIAL_MAX)."""
    return brief_web_desc(text, MATERIAL_MAX)[:TEXT_MAX]


def clean_row(row) -> dict | None:
    """A log row from a recent-window row (room line or DM turn), or None."""
    if not isinstance(row, dict):
        return None
    seq = _num(row.get("seq"), int)
    if seq <= 0:
        return None
    out = {"seq": seq, "t": _num(row.get("t")),
           "user_id": str(row.get("user_id") or ""),
           "name": str(row.get("name") or ""),
           "text": recorded(str(row.get("text") or ""))}
    if _num(row.get("t1")) > out["t"]:
        out["t1"] = _num(row.get("t1"))
    for flag in ("self", "gone"):
        if row.get(flag):
            out[flag] = True
    if row.get("mid"):
        out["mid"] = str(row["mid"])[:80]
    return out


def row_args(conv: str, row: dict) -> tuple:
    """A clean row as the chatlog table's columns."""
    return (conv, row["seq"], row["t"], row.get("t1"), row["user_id"], row["name"], row["text"],
            int(bool(row.get("self"))), int(bool(row.get("gone"))), row.get("mid"))


def _row(values: tuple) -> dict:
    """A table row as the row shape clean_row gives."""
    seq, t, t1, user_id, name, text, mine, gone, mid = values
    out = {"seq": seq, "t": t, "user_id": user_id, "name": name, "text": text}
    if t1:
        out["t1"] = t1
    if mine:
        out["self"] = True
    if gone:
        out["gone"] = True
    if mid:
        out["mid"] = mid
    return out


def _end(row: dict) -> float:
    return row.get("t1") or row["t"]


class ChatLog:
    """The chatlog table of the runtime's database: one row per (chat, seq). A row taken again with its seq is a
    line that grew (a merge) and replaces the one before. A `gone` row only holds the place of a forgotten newest
    line, so it is not logged again."""

    def __init__(self, runtime: Path, on: bool = True):
        self.runtime = Path(runtime)
        self.db = db.at(self.runtime)
        self.on = on

    # ---- reading --------------------------------------------------------------

    def read(self, conv: str) -> list[dict]:
        """The chat's lines in seq order."""
        return [_row(r) for r in self.db.read(
            f"SELECT {COLUMNS} FROM chatlog WHERE conv = ? AND gone = 0 ORDER BY seq", (conv,))]

    def lines(self, conv: str, seqs: Iterable[int]) -> list[dict]:
        return [_row(r) for r in self.db.read(
            f"SELECT {COLUMNS} FROM chatlog WHERE conv = ? AND gone = 0 AND seq IN (SELECT value FROM json_each(?)) "
            "ORDER BY seq", (conv, json.dumps(sorted({_num(s, int) for s in seqs}))))]

    def beside(self, conv: str, seq: int, after: bool) -> dict | None:
        """The chat's line just after number `seq` (else just before it); None at an end."""
        rows = self.db.read(f"SELECT {COLUMNS} FROM chatlog WHERE conv = ? AND gone = 0 AND seq {'>' if after else '<'} ? "
                            f"ORDER BY seq {'' if after else 'DESC'} LIMIT 1", (conv, seq))
        return _row(rows[0]) if rows else None

    def said_at(self, conv: str, t: float) -> dict | None:
        """The character's line of the chat that was being said at `t` (a page reply's time, to _SKEW_S); None for one
        forgotten or never logged."""
        rows = self.db.read(f"SELECT {COLUMNS} FROM chatlog WHERE conv = ? AND gone = 0 AND self = 1 AND t <= ? "
                            "AND coalesce(t1, t) >= ? ORDER BY t DESC LIMIT 1", (conv, t + _SKEW_S, t - _SKEW_S))
        return _row(rows[0]) if rows else None

    def last_seq(self, conv: str) -> int:
        return self.db.read("SELECT max(seq) FROM chatlog WHERE conv = ?", (conv,))[0][0] or 0

    def paged(self, conv: str) -> bool:
        """Whether the record took in the page's copy of the chat's earlier messages (`backfill`)."""
        return bool(self.db.read("SELECT 1 FROM chatlog WHERE conv = ? AND seq < 0 LIMIT 1", (conv,)))

    def since(self, conv: str, seq: int, limit: int) -> list[dict]:
        """The chat's first `limit` lines after number `seq`, in seq order."""
        return [_row(r) for r in self.db.read(
            f"SELECT {COLUMNS} FROM chatlog WHERE conv = ? AND seq > ? AND gone = 0 ORDER BY seq LIMIT ?",
            (conv, seq, limit))]

    def unread(self, cursors: dict[str, int]) -> dict:
        """Over every chat's lines after its number in `cursors`: how many there are, how many are theirs, and the
        times of the oldest and the newest; one count per chat, no line read."""
        out = {"lines": 0, "theirs": 0, "first": 0.0, "last": 0.0}
        for conv, seq in cursors.items():
            lines, theirs, first, last = self.db.read(
                "SELECT count(*), coalesce(sum(self = 0), 0), min(t), max(coalesce(t1, t)) FROM chatlog "
                "WHERE conv = ? AND seq > ? AND gone = 0", (conv, seq))[0]
            if lines:
                out.update(lines=out["lines"] + lines, theirs=out["theirs"] + theirs,
                           first=min(out["first"] or first, first), last=max(out["last"], last))
        return out

    def search(self, conv: str, words: str = "", *,
               since: float = 0.0, until: float = 0.0, limit: int = SEARCH_MAX,
               lang: str = "en", skip: Iterable[int] = (),
               rows: list[dict] | None = None, asked: bool = True) -> list[dict]:
        """Lines by words (BM25 over ranking.search_terms, which has `asked`) and by time
        range: best first when `words` is given, else newest first. Words that make no
        term find nothing."""
        skipped = {_num(s, int) for s in skip}
        rows = [row for row in (self.read(conv) if rows is None else rows)
                if row["seq"] not in skipped and row["text"].strip()
                and (not since or _end(row) >= since)
                and (not until or row["t"] <= until)]
        limit = max(0, min(int(limit), SEARCH_MAX))
        if not words:
            return rows[::-1][:limit]
        terms, docs = ranking.search_terms(words, lang, [row["text"] for row in rows], asked)
        if not terms:
            return []
        lex = ranking.Lexicon(terms, docs)
        hits = [(lex.score(docs[at], (1.0,)), rows[at]["seq"], rows[at]) for at in lex.held]
        hits = sorted((h for h in hits if h[0] > 0), key=lambda h: (-h[0], -h[1]))
        return [row for _s, _q, row in hits[:limit]]

    # ---- writing --------------------------------------------------------------

    def take(self, conv: str, rows: Iterable[dict]) -> int:
        """Add the rows not logged yet, and a grown copy of the newest one
        logged; returns how many were taken. Never raises."""
        if not self.on:
            return 0
        try:
            with self.db.write() as conn:
                last = conn.execute("SELECT seq, length(text), gone FROM chatlog WHERE conv = ? "
                                    "ORDER BY seq DESC LIMIT 1", (conv,)).fetchone()
                # A forgotten line's place takes no grown copy of it either.
                seq, size = (0, 0) if last is None else (last[0], TEXT_MAX + 1 if last[2] else last[1])
                fresh = []
                for row in sorted(filter(None, map(clean_row, rows)), key=lambda r: r["seq"]):
                    if row["seq"] > seq or (row["seq"] == seq and len(row["text"]) > size):
                        fresh.append(row)
                        seq, size = row["seq"], len(row["text"])
                # A line without a time (a page chat read back) cannot be dated.
                dated = [r for r in fresh if r["t"] > 0]
                conn.executemany("INSERT OR REPLACE INTO chatlog VALUES (?,?,?,?,?,?,?,?,?,?)",
                                 [row_args(conv, r) for r in dated])
                for row in dated:
                    chatindex.put_line(conn, conv, row)
            return len(fresh)
        except sqlite3.Error as e:
            logger.warning("[Agent] chat log append failed: %s", e)
            return 0

    def forget(self, conv: str, gone: Callable[[dict], object]) -> int:
        """Remove the lines `gone` is true for; a line it returns words for
        keeps its place with those words. How many changed."""
        with self.db.write() as conn:
            rows = [_row(r) for r in conn.execute(
                f"SELECT {COLUMNS} FROM chatlog WHERE conv = ? ORDER BY seq", (conv,)).fetchall()]
            changed = 0
            for row in rows:
                verdict = not row.get("gone") and gone(row)
                if not verdict:
                    continue
                changed += 1
                if isinstance(verdict, str):
                    conn.execute("UPDATE chatlog SET text = ? WHERE conv = ? AND seq = ?",
                                 (verdict, conv, row["seq"]))
                    chatindex.put_line(conn, conv, {**row, "text": verdict})
                    continue
                chatindex.drop(conn, conv, (chatindex.LINE,), (row["seq"],))
                if row is rows[-1]:
                    # A gone newest line leaves its place.
                    conn.execute("UPDATE chatlog SET t1 = NULL, user_id = '', name = '', text = '', self = 0, "
                                 "gone = 1, mid = NULL WHERE conv = ? AND seq = ?", (conv, row["seq"]))
                else:
                    conn.execute("DELETE FROM chatlog WHERE conv = ? AND seq = ?", (conv, row["seq"]))
        if changed:
            self.db.scrubbed()
        return changed

    def drop(self, conv: str) -> bool:
        """Forget this chat: its lines go."""
        with self.db.write() as conn:
            gone = conn.execute("DELETE FROM chatlog WHERE conv = ?", (conv,)).rowcount
            chatindex.drop(conn, conv, (chatindex.LINE,))
        self.db.scrubbed()
        return gone > 0

    def private_chats(self, platform: str) -> set[str]:
        """The one-to-one chats of `platform` that have a log."""
        prefix = f"private:{platform}:"
        # One index step per chat rather than a scan of every line, which grows with the record.
        return {conv for (conv,) in self.db.read(
            "WITH RECURSIVE c(conv) AS (SELECT min(conv) FROM chatlog WHERE conv >= ?1 AND conv < ?2 UNION ALL "
            "SELECT (SELECT min(conv) FROM chatlog WHERE conv > c.conv AND conv < ?2) FROM c WHERE c.conv IS NOT NULL) "
            "SELECT conv FROM c WHERE conv IS NOT NULL", (prefix, prefix[:-1] + chr(ord(prefix[-1]) + 1)))}

    def clear(self) -> int:
        """Every chat's log goes (the log turned off, a reset); how many chats had one."""
        with self.db.write() as conn:
            chats = conn.execute("SELECT DISTINCT conv FROM chatlog").fetchall()
            conn.execute("DELETE FROM chatlog")
            for conv, in chats:
                chatindex.drop(conn, conv, (chatindex.LINE,))
        self.db.scrubbed()
        return len(chats)

    def backfill(self, name: str, them: str) -> int:
        """Once, and once more after a restore (db.take_back), in one transaction: each listed chat gets the page's copy of
        its messages from before the record's own first line, after those an earlier copy brought, numbered -n to -1,
        which no fold reads and no item cites; `name` and `them` label the two sides. Returns how many lines."""
        written = 0
        with self.db.write() as conn:
            if conn.execute("SELECT 1 FROM meta WHERE key = ?", (BACKFILLED,)).fetchone():
                return 0
            for ident, conversation in conn.execute("SELECT id, conversation FROM page_chats").fetchall():
                reader = f"{channels.PAGE_PLATFORM}:{conversation}"
                conv = channels.dm_routing_key(reader)
                first = [_row(r) for r in conn.execute(
                    f"SELECT {COLUMNS} FROM chatlog WHERE conv = ? AND seq > 0 ORDER BY seq LIMIT 3", (conv,))]
                before = [_row(r) for r in conn.execute(
                    f"SELECT {COLUMNS} FROM chatlog WHERE conv = ? AND seq < 0 ORDER BY seq", (conv,))]
                rows = []
                for (body,) in conn.execute("SELECT body FROM page_messages WHERE chat = ? AND kind = 'message' "
                                            "ORDER BY seq", (ident,)):
                    message = json.loads(body)
                    role, text, at = message.get("role"), message.get("text"), message.get("at")
                    at = datetime.fromisoformat(at).timestamp() if isinstance(at, str) and at else 0.0
                    if role not in ("user", "assistant") or not isinstance(text, str) or not text.strip() or not at \
                            or (before and at <= before[-1]["t"]):
                        continue
                    # The record starts here: at its first line's time, or a little before it with that line's words
                    # (the page stamps a message to the second, the record its turn when it was taken in).
                    if first and (at >= first[0]["t"] or (at > first[0]["t"] - _SKEW_S and any(
                            " ".join(text.split()) in " ".join(r["text"].split()) for r in first))):
                        break
                    # An agent's assignment is the model's words too.
                    mine = role == "assistant" or bool(message.get("assigned"))
                    rows.append({"t": at, "user_id": "" if mine else reader, "name": name if mine else them,
                                 "text": recorded(text), "self": mine})
                if not rows:
                    continue
                written += len(rows)
                rows = before + sorted(rows, key=lambda r: r["t"])
                conn.execute("DELETE FROM chatlog WHERE conv = ? AND seq < 0", (conv,))
                chatindex.drop(conn, conv, (chatindex.LINE,), [r["seq"] for r in before])
                numbered = [{**r, "seq": n - len(rows)} for n, r in enumerate(rows)]
                conn.executemany("INSERT INTO chatlog VALUES (?,?,?,?,?,?,?,?,?,?)", [row_args(conv, r) for r in numbered])
                for row in numbered:
                    chatindex.put_line(conn, conv, row)
            conn.execute("INSERT INTO meta VALUES (?, '1')", (BACKFILLED,))
        if written:
            logger.info("[Agent] chat record: %d earlier line(s) taken from the page's copy", written)
        return written

    def lengthen(self) -> int:
        """Once: the lines an earlier version cut get the rest of their words from the page's copy of their chat, so
        a search finds what stands further on in a long answer. How many did."""
        with self.db.write() as conn:
            if conn.execute("SELECT 1 FROM meta WHERE key = ?", (_WHOLE,)).fetchone():
                return 0
            cut = conn.execute("SELECT conv, seq, text, t, t1 FROM chatlog WHERE length(text) = ?", (_CUT_AT,)).fetchall()
            whole = {}
            for conv in {conv for conv, *_ in cut}:
                for (body,) in conn.execute("SELECT body FROM page_messages WHERE kind = 'message' AND chat IN (SELECT id "
                                            "FROM page_chats WHERE conversation = ?)", (conv.rsplit(":", 1)[-1],)):
                    text = json.loads(body).get("text")
                    if isinstance(text, str) and len(text) > _CUT_AT:
                        whole[conv, text[:_CUT_AT]] = recorded(text)
            rows = [(whole[conv, text], conv, seq) for conv, seq, text, *_ in cut if (conv, text) in whole]
            conn.executemany("UPDATE chatlog SET text = ? WHERE conv = ? AND seq = ?", rows)
            for conv, seq, text, t, t1 in cut:
                if (conv, text) in whole:
                    chatindex.put_line(conn, conv, {"seq": seq, "t": t, "t1": t1, "text": whole[conv, text]})
            conn.execute("INSERT INTO meta VALUES (?, '1')", (_WHOLE,))
        if rows:
            logger.info("[Agent] chat record: %d cut line(s) made whole from the page's copy", len(rows))
        return len(rows)


def quote(row: dict, tz=None) -> str:
    """One logged line as "YYYY-MM-DD HH:MM name: text"."""
    t = row.get("t") or 0.0
    when = datetime.fromtimestamp(t, tz).strftime("%Y-%m-%d %H:%M") if t else ""
    return f"{when} {row.get('name') or '?'}: {row.get('text', '')}".strip()
