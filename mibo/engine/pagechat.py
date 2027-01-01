"""One chat of the app page as the runtime database keeps it: its conversation with the character and every
message the page shows."""
from __future__ import annotations

import copy
import hashlib
import json
import re
import secrets
from datetime import datetime

from mibo.feed import life
from mibo.safety import crossing
from mibo.store import chatindex, db
from mibo.store.chatindex import TOKEN_STEPS
from mibo.text import channels, ranking, secretwords
from mibo.text.textproc import clip, one_line, unmarked, without_end

# The chat that is the character's own: what it finds arrives there. The others are plain chats.
MAIN_CHAT = "main"
# A step's texts that are masked in the page's copy: its words, and what the code view draws of it (workspace._trace).
MASKED_STEP = ("what", "out", "task", "cmd", "log", "err", "text", "diff")


def _masked_keys(step: dict) -> tuple:
    # A turn's token (chatindex.TOKEN_STEPS) stays: one of all digits read as a card number once masked, and the fold and
    # the cards lost their turn.
    return tuple(k for k in MASKED_STEP if k != "what") if step.get("tool") in TOKEN_STEPS else MASKED_STEP
# A plain chat is named by the first message sent in it, cut to TITLE_FIRST; a name given may be longer.
TITLE_FIRST, TITLE_MAX = 40, 60
# The number of the row that keeps what is typed and not sent, for each box a chat has: the app window's and the small
# chat's (static/welcome/compact.js), whose words are their own.
DRAFTS = {"window": -2, "small": -3}
# The number of the row that keeps what the turn under way did so far (`PageChat.keep_work`).
WORK = -4
# The number of the row that keeps the conversations deleted and not yet gone, while their undo lasts (`PageChat.hold`).
DELETING = -5


def _each(value, masked):
    """`value` with every text in it as `masked` gives it."""
    if isinstance(value, dict):
        return {key: _each(one, masked) for key, one in value.items()}
    if isinstance(value, list):
        return [_each(one, masked) for one in value]
    return masked(value) if isinstance(value, str) else value


def stored_names(message: dict) -> set:
    """The stored pictures and files a message shows: the character's picture, a question's picture under its
    fold, the person's attachments, a video's by each picture taken from it."""
    attached = message.get("attachments") or ()
    return {message.get("picture"), ((message.get("ask") or {}).get("detail") or {}).get("picture"),
            *(a.get("name") for a in attached), *(name for a in attached for name in a.get("frames") or ())} - {None}


def memories(rows) -> list[dict]:
    """Kept items as a message carries them: {id, text}, at most six."""
    return [{"id": str(r.get("id") or "")[:64], "text": str(r.get("text") or "")[:200]}
            for r in rows or [] if isinstance(r, dict) and r.get("id")][:6]


def updated(rows) -> list[dict]:
    """A “Memory updated” line's rows as its message carries them: {n, op, id, text, was}, every one (a fold makes 40 at
    most)."""
    return [{"n": int(r.get("n") or 0), "op": str(r.get("op") or ""), "id": str(r.get("id") or "")[:64],
             "text": str(r.get("text") or ""), **({"was": [str(w) for w in r["was"]]} if r.get("was") else {})}
            for r in rows or [] if isinstance(r, dict) and r.get("id")]


# What a search of the chats lists at most, the characters of a message it shows, and what a reply's Markdown marks its
# words with, which the list does not draw.
FOUND_MOST, FOUND_CHARS = 50, 160
_MARKS = re.compile(r"\*\*|`+|^#{1,6} ", re.MULTILINE)


def messages_with(store: db.Db, rooms: dict[str, tuple[str, str, list[dict]]], words: str) -> dict:
    """The person's own search of the chats `rooms` ({id: (title, when last written in, messages)}), from the chats'
    index (store/chatindex.py): {"found": the names of chats, the messages and the steps of replies that hold every one of
    `words`, whatever their case, the newest first, as {"chat", "title", "at"} and for a message its "seq", "text" and, for
    theirs, "mine", for a step the "seq" of its reply, its "text" and its "step" (tool); "more": whether there were more}.
    A message held out of its chat is in none."""
    terms = list(dict.fromkeys(filter(None, map(chatindex.fold, words.split()))))
    by_seq = {ident: {m["seq"]: m for m in history} for ident, (_title, _at, history) in rooms.items()}
    found: dict[tuple[str, int], tuple[dict, str]] = {}

    def holds(text) -> bool:
        low = chatindex.fold(text) if isinstance(text, str) else ""
        return all(term in low for term in terms)
    for kind, ident, seq, part in chatindex.find(store, chatindex.PAGE, list(rooms), terms, every=True) if terms else ():
        title, at, _history = rooms[ident]
        message = by_seq[ident].get(seq) or {}
        row = {"chat": ident, "title": title, "at": at if kind == chatindex.TITLE else message.get("at") or "", "seq": seq}
        if kind == chatindex.TITLE and holds(title):
            found[ident, 0] = ({**row, "text": ""}, "")
        elif message.get("role") == "user" and kind == chatindex.MESSAGE and holds(message.get("text")):
            found[ident, seq] = ({**row, "mine": True}, message["text"])
        elif message.get("role") == "assistant" and kind == chatindex.MESSAGE and holds(message.get("text")):
            found[ident, seq] = (row, message["text"])
        elif message.get("role") == "assistant" and kind == chatindex.STEP and (ident, seq) not in found:
            step = (message.get("trace") or [])[part:part + 1]
            said = chatindex.step_words(step[0]) if step and isinstance(step[0], dict) else ""
            if said and holds(said):
                found[ident, seq] = ({**row, "step": str(step[0].get("tool") or "")}, said)
    rows = sorted(found.values(), key=lambda row: (chatindex.stamp(row[0]["at"]), row[0]["seq"]), reverse=True)
    return {"found": [{**row, "text": ranking.excerpt(one_line(_MARKS.sub("", text)), terms, FOUND_CHARS)} if text else row
                      for row, text in rows[:FOUND_MOST]], "more": len(rows) > FOUND_MOST}


# [own choice] A pause this long ends a conversation in a chat that goes on for months; this many of them are listed.
TALK_GAP_S, TALKS_MOST = 3 * 3600, 30
# [own choice] A first message of fewer bytes ("hello", "你好") does not say what its conversation is about.
TALK_NAME_LEAST = 9
# The role of the mark “New topic” leaves in the main chat, and the field of a conversation's first message that keeps its
# name: {"title", "own": a name they gave, which no model's replaces}.
TALK = "talk"


def _talk_name(message: dict) -> str:
    """What a message of theirs is named by: their own words, else what they quoted of a page (browsemenu.js), else a file."""
    text = str(message.get("text") or "")
    own = " ".join(line for line in text.splitlines() if not line.startswith(">"))
    return one_line(own) or one_line(unmarked(text)) or next(
        (name for a in message.get("attachments") or [] if (name := a.get("file") or a.get("title"))), "")


def _at_s(stamp: str) -> float:
    return datetime.fromisoformat(stamp).timestamp()


def spans(history: list[dict]) -> list[list[dict]]:
    """The conversations a chat holds, the oldest first, each as its messages: one begins after a long pause or at the mark
    “New topic” leaves. What a scheduled task brings begins and ends none."""
    found, later = [], None
    for message in history:
        if message.get("role") not in ("user", "assistant", TALK) or message.get("task") or not message.get("at"):
            continue
        at = _at_s(message["at"])
        if not found or message["role"] == TALK or at - later > TALK_GAP_S:
            found.append([])
        found[-1].append(message)
        later = at
    return found


def talks(history: list[dict]) -> list[dict]:
    """The conversations a chat holds, the newest first, as {"id": the number of its first message, which no later message
    changes, "seq", "title", "at"} of the message of the person's that each is found by: their first one that says what it
    is about, an answer to a question not among them. Named as they named it, else as the model did with its first reply,
    else by those words; one begun by “New topic” and not yet written in has no name."""
    found = []
    for span in reversed(spans(history)):
        head, given = span[0], span[0].get(TALK) or {}
        named = [(m, name) for m in span if m["role"] == "user" and not m.get("answers") and (name := _talk_name(m))]
        if not named and not given and head["role"] != TALK:
            continue
        first, name = next((one for one in named if len(one[1].encode()) >= TALK_NAME_LEAST), named[0]) if named else (head, "")
        found.append({"id": head["seq"], "seq": first["seq"], "title": clip(given.get("title") or name, TITLE_MAX),
                      "at": first["at"]})
        if len(found) == TALKS_MOST:
            break
    return found


def talk_of(history: list[dict], seq: int) -> list[dict]:
    """The messages of the conversation the message `seq` is in; [] for one in none."""
    return next((span for span in spans(history) if any(m["seq"] == seq for m in span)), [])


def _from(messages: list[dict], most: int, reach: int | None) -> int:
    """Where the newest `most` of `messages` begin, no later than the one numbered `reach`: at a message of theirs or the
    first of a day, as the page draws the character's messages between two of theirs as one."""
    at = max(0, len(messages) - most)
    if reach is not None:
        at = min(at, next((n for n, m in enumerate(messages) if m["seq"] >= reach), at))
    while at and messages[at].get("role") != "user" and str(messages[at].get("at"))[:10] == str(messages[at - 1].get("at"))[:10]:
        at -= 1
    return at


def now_iso() -> str:
    return datetime.fromtimestamp(life.clock()).astimezone().isoformat(timespec="seconds")


class PageChat:
    """One chat of the page: its own conversation with the character and every
    message the page shows, kept in the runtime database (store/db.py): a row for the
    chat in page_chats, one per message in page_messages. Rows of another kind
    in page_messages are not this class's and are left as they are."""

    def __init__(self, store: db.Db, ident: str = MAIN_CHAT, row: tuple | None = None, messages=()):
        self.store, self.id = store, ident
        self.conversation, self.title, self.at, self.seq = row or (secrets.token_hex(12), "", "", 0)
        # {seq: the message as stored, its row's text until it is first compared}: what a save compares with to write
        # only what changed.
        self._stored: dict[int, dict | str] = dict(messages)
        self._wipe = False
        # A “Temporary chat”'s mark of a cleared context, held here as it has no rows (`summary`).
        self.mark: dict | None = None
        self._drafts: dict[str, list[dict]] = {}
        # What the turn under way did so far (`keep_work`), None for nothing, and its texts already masked.
        self.work: dict | None = None
        self._masked_once: dict[tuple, str] = {}
        # Whether the app closed while a question here waited for their answer.
        self.asking = False
        # The secrets said in this chat since the page started, masked wherever a reply repeats them.
        self._secrets: dict = {}
        # The conversations deleted while their undo lasts, by its token: {"first", "end", "since", "until", "newest",
        # "messages"}, out of the chat and still stored (`hold`); and how often the chat lost or got back some, which the
        # page redraws.
        self.held: dict[str, dict] = {}
        self._cuts = 0
        self.history = [json.loads(body) for body in self._stored.values()]
        # The name the chats' index holds (`save`).
        self._indexed_title: str | None = self.title
        # The tool records a build of 10 December 2026 kept on replies are the developers' alone (recall/tooltrace.py).
        if [m.pop("diagnostics") for m in self.history if "diagnostics" in m]:
            self.save()
        for message in self.history:
            # Sent while the page process ended: shown as not answered, to send again.
            if message.pop("pending", None):
                message["failed"] = "interrupted"
            # A question its process left waiting waits no more.
            if (message.get("ask") or {}).get("state") in ("waiting", "left"):
                self.asking = self.asking or message["ask"]["state"] == "waiting"
                message["ask"]["state"] = "unanswered"

    def launch(self, assignment: str) -> None:
        """An approved assignment still waiting for its turn, "" once it has it: kept apart from the chat, which holds
        nothing of it yet, for the next start should the app close first (`tell_launch`)."""
        said = {"role": "user", "text": assignment, "assigned": True, "at": now_iso()}
        self._mask([said])
        with self.store.write() as conn:
            conn.execute("DELETE FROM page_messages WHERE chat = ? AND kind = 'launch'", (self.id,))
            if assignment:
                conn.execute("INSERT INTO page_messages(chat, seq, kind, body) VALUES (?, -1, 'launch', ?)",
                             (self.id, json.dumps(said, ensure_ascii=False)))

    def tell_launch(self) -> None:
        """An assignment the app closed on before its turn: shown as not answered, to send again."""
        rows = self.store.read("SELECT body FROM page_messages WHERE chat = ? AND kind = 'launch'", (self.id,))
        if rows:
            self.append([{**json.loads(rows[0][0]), "failed": "interrupted"}])
            with self.store.write():
                self.save()
                self.launch("")

    def keep_work(self, work: dict | None) -> None:
        """What the turn under way did so far (workspace.keep_work), None once its reply is in the chat: kept apart from the
        chat's messages for a turn that comes to no reply, the app's own end among them."""
        if work is None:
            if self.work is not None:
                self.work = None
                self._masked_once.clear()
                with self.store.write() as conn:
                    conn.execute("DELETE FROM page_messages WHERE chat = ? AND seq = ?", (self.id, WORK))
            return

        def masked(text: str) -> str:
            # Looked through once: the whole of it is written again at every step.
            key = (len(self._secrets), text)
            if key not in self._masked_once:
                self._masked_once[key] = self.masked(text)
            return self._masked_once[key]
        self._mask([work["entry"]], masked)
        self.work = {**work, "step": _each(work["step"], masked), "told": _each(work["told"], masked)}
        if self.private:
            return
        with self.store.write() as conn:
            conn.execute("INSERT OR REPLACE INTO page_messages(chat, seq, kind, body) VALUES (?, ?, 'work', ?)",
                         (self.id, WORK, json.dumps(self.work, ensure_ascii=False)))
        if work["step"]:
            # An act is about to run: known of after a power cut too.
            self.store.settle()

    def keep_waiting(self, row: int | None, said: dict | None) -> int | None:
        """A message of theirs `said` still waiting for its turn, None once it has it or goes: kept apart from the chat, which
        holds nothing of it yet, for the next start should the app end first (`tell_waiting`). The number of its row."""
        if self.private:
            return None
        with self.store.write() as conn:
            if said is None:
                conn.execute("DELETE FROM page_messages WHERE chat = ? AND seq = ?", (self.id, row))
                return None
            if row is None:
                ((least,),) = conn.execute("SELECT min(seq) FROM page_messages WHERE chat = ?", (self.id,)).fetchall()
                row = min(least or 0, DELETING) - 1
            kept = copy.deepcopy({"role": "user", "at": now_iso(), **said})
            self._mask([kept])
            conn.execute("INSERT OR REPLACE INTO page_messages(chat, seq, kind, body) VALUES (?, ?, 'waiting', ?)",
                         (self.id, row, json.dumps(kept, ensure_ascii=False)))
        return row

    def tell_waiting(self, said: list[dict]) -> None:
        """The messages the app closed on before their turn: shown as not answered, to send again."""
        self.titled(said[0]["text"], said[0].get("attachments") or [])
        self.append([{**message, "failed": "interrupted"} for message in said])
        with self.store.write() as conn:
            self.save()
            conn.execute("DELETE FROM page_messages WHERE chat = ? AND kind = 'waiting'", (self.id,))

    def titled(self, text: str, records: list[dict]) -> None:
        """A plain chat is named after the first message sent in it."""
        if self.id != MAIN_CHAT and not self.title:
            self.title = (" ".join(text.split())
                          or next((r["file"] for r in records if r["kind"] == "file"), ""))[:TITLE_FIRST]

    def keep_draft(self, box: str, said: list[dict]) -> None:
        """What is typed and not sent in the chat's `box` (DRAFTS) and what waits there behind a reply, each as a message: kept
        as the chat's messages are; a “Temporary chat”'s for as long as the app runs."""
        if self.private:
            self._drafts[box] = said
            return
        kept = []
        for m in said:
            # Not the chat's own secrets (_mask): half a password, as it is typed, would hide the start of the whole one alone.
            values = {**self._secrets, **secretwords.secret_values(m["text"])}
            kept.append({**m, **crossing.rewritten(m, lambda text, values=values: secretwords.mask(text, values)[0])})
        with self.store.write() as conn:
            conn.execute("DELETE FROM page_messages WHERE chat = ? AND seq = ?", (self.id, DRAFTS[box]))
            if kept:
                conn.execute("INSERT INTO page_messages(chat, seq, kind, body) VALUES (?, ?, 'draft', ?)",
                             (self.id, DRAFTS[box], json.dumps(kept, ensure_ascii=False)))

    def draft(self, box: str) -> list[dict]:
        if self.private:
            return self._drafts.get(box, [])
        rows = self.store.read("SELECT body FROM page_messages WHERE chat = ? AND seq = ? AND kind = 'draft'",
                               (self.id, DRAFTS[box]))
        return json.loads(rows[0][0]) if rows else []

    def cut_off(self) -> bool:
        """Whether the app closed on the newest message of theirs."""
        return next((m.get("failed") for m in reversed(self.history) if m.get("role") == "user"), "") == "interrupted"

    def tag(self) -> str:
        return hashlib.sha256((self.conversation + (f":{self._cuts}" if self._cuts else "")).encode()).hexdigest()[:12]

    def hold(self, first: int, end: int, since: float, until: float, token: str = "") -> str:
        """The messages numbered from `first` to before `end`, said from `since` to before `until`, out of the chat and
        kept stored until `release` or `unhold`; what a scheduled task brought stays. Kept apart from the chat's messages
        for the next start should the app end first. The token."""
        token = token or secrets.token_hex(8)
        inside = [m for m in self.history if first <= m["seq"] < end and not m.get("task")]
        self.history = [m for m in self.history if not any(m is one for one in inside)]
        self.held[token] = {"first": first, "end": end, "since": since, "until": until, "newest": end > self.seq,
                            "messages": inside}
        self._cuts += 1
        self._keep_held()
        return token

    def unhold(self, token: str) -> bool:
        """The messages `hold` took back in the chat where they were; whether they still could be."""
        held = self.held.pop(token, None)
        if held is None:
            return False
        self.history = sorted(self.history + held["messages"], key=lambda m: m["seq"])
        self._cuts += 1
        self._keep_held()
        return True

    def release(self, token: str) -> dict | None:
        """What `hold` took, given up: its messages leave with the next save. None for one undone or gone already."""
        held = self.held.pop(token, None)
        if held is not None:
            self._keep_held()
        return held

    def _keep_held(self) -> None:
        with self.store.write() as conn:
            conn.execute("DELETE FROM page_messages WHERE chat = ? AND seq = ?", (self.id, DELETING))
            if self.held:
                rows = [{k: v for k, v in one.items() if k != "messages"} for one in self.held.values()]
                conn.execute("INSERT INTO page_messages(chat, seq, kind, body) VALUES (?, ?, 'deleting', ?)",
                             (self.id, DELETING, json.dumps(rows)))

    def deleting(self) -> list[dict]:
        """The conversations deleted as the app last ended, their undo with it: {"first", "end", "since", "until"}."""
        rows = self.store.read("SELECT body FROM page_messages WHERE chat = ? AND seq = ? AND kind = 'deleting'",
                               (self.id, DELETING))
        return json.loads(rows[0][0]) if rows else []

    def append(self, entries: list[dict]) -> list[dict]:
        self.at = now_iso()
        for entry in entries:
            self.seq += 1
            entry["seq"] = self.seq
            # When it was said: the page draws its days and times from this.
            entry.setdefault("at", self.at)
        self.history = self.history + entries
        return entries

    def view(self, after: int | None = None, before: int | None = None, most: int | None = None,
             reach: int | None = None) -> dict:
        """The chat as the page shows it; with `after`, only what came since that number, with `before`, only what came
        before it. `most`: the newest of them, about that many (`_from`), "more" when older ones are left.
        `chat` changes when a new chat starts, so the page knows to start over."""
        shown = [m for m in self.history if (after is None or m["seq"] > after) and (before is None or m["seq"] < before)]
        start = 0 if most is None else _from(shown, most, reach)
        summary = self.summary()
        marks = [m for m in self.history if m.get("role") == TALK]
        if summary and summary.get("cleared") and marks and marks[-1]["t"] >= summary["floor"]:
            # “New topic” cleared it, and its own line says so.
            summary = None
        return {"messages": [dict(m) for m in shown[start:]], "chat": self.tag(), "last": self.seq,
                **({"more": True} if start else {}),
                **({"private": True} if self.private else {}), **({"summary": summary} if summary else {})}

    def summary(self) -> dict | None:
        """The chat's checkpoint, which the character keeps as this chat's summary row (dm.py): {"text", "from":
        the time of the first turn still read whole, "at": when it was written}, or the mark of a cleared context
        (no text, "cleared": true); None before either."""
        if self.private:
            return self.mark
        rows = self.store.read("SELECT body FROM page_messages WHERE chat = ? AND seq = 0 AND kind = 'summary'",
                               (self.id,))
        return json.loads(rows[0][0]) if rows else None

    def reset(self) -> None:
        self.conversation = secrets.token_hex(12)
        self.history = []
        self.held = {}
        self.mark = None
        self._wipe = True

    @property
    def private(self) -> bool:
        """A “Temporary chat”: kept in this process only, and never in the character's record or memory."""
        return channels.private_chat(self.conversation)

    def masked_steps(self, steps: list[dict]) -> list[dict]:
        """Steps of the turn under way as the page may show them now: masked as a kept reply's are (`_mask`)."""
        return [{k: secretwords.mask(v, self._secrets)[0] if k in _masked_keys(step) and isinstance(v, str) else v
                 for k, v in step.items()} for step in steps]

    def masked(self, text: str) -> str:
        """`text` as the page may show it now, before it is kept (a running command's lines)."""
        return secretwords.mask(text, self._secrets)[0]

    def masked_so_far(self, text: str) -> str:
        """`text` still being written as the page may show it now: without an end that may become a secret of theirs."""
        return self.masked(without_end(text, self._secrets).rstrip())

    def _mask(self, messages: list[dict], masked=None) -> None:
        """No ID or card number, password or code is kept in the page's copy (secretwords.mask): not in a line, its
        steps, its reasoning or the chat's title, nor where a reply repeats a password of theirs without its word."""
        masked = masked or self.masked
        for m in messages:
            if m.get("role") == "user" and isinstance(m.get("text"), str):
                self._secrets.update(secretwords.secret_values(m["text"]))
        self.title = masked(self.title)
        for m in messages:
            if isinstance(m.get("text"), str):
                m.update(crossing.rewritten(m, masked))
            for step in m.get("trace") or []:
                step.update((key, masked(step[key])) for key in _masked_keys(step) if isinstance(step.get(key), str))
                if isinstance(step.get("program"), list):
                    step["program"] = [masked(str(p)) for p in step["program"]]
            thought = m.get("thinking") or {}
            if thought.get("text"):
                thought["text"] = masked(thought["text"])
            for entry in m.get("activity") or []:
                entry["line"] = masked(entry["line"])

    def _kept(self, seq: int) -> dict | None:
        """The message numbered `seq` as stored; None for one never written."""
        kept = self._stored.get(seq)
        if isinstance(kept, str):
            kept = self._stored[seq] = json.loads(kept)
        return kept

    def save(self) -> set:
        """Write the messages that changed, masked, and remove those that left, in one transaction; the stored
        pictures and files of the messages that left. A “Temporary chat” is never written."""
        if self.private:
            return set()
        # Compared as they are, not as text: twice a turn, over every message of a chat that may hold years.
        changed = [m for m in self.history if self._kept(m["seq"]) != m]
        self._mask(changed)
        stored = {m["seq"]: self._stored.get(m["seq"]) for m in self.history}
        # A deleted conversation's rows stay while its undo lasts.
        stored.update((m["seq"], self._stored[m["seq"]]) for one in self.held.values() for m in one["messages"]
                      if m["seq"] in self._stored)
        stored.update((m["seq"], copy.deepcopy(m)) for m in changed)
        left = [seq for seq in self._stored if seq not in stored]
        with self.store.write() as conn:
            if self._wipe:
                conn.execute("DELETE FROM page_messages WHERE chat = ?", (self.id,))
                chatindex.drop(conn, self.id, chatindex.PAGE)
                self._indexed_title = None
            conn.execute("INSERT OR REPLACE INTO page_chats VALUES (?,?,?,?,?)",
                         (self.id, self.conversation, self.title, self.at, self.seq))
            conn.executemany("DELETE FROM page_messages WHERE chat = ? AND seq = ?", [(self.id, s) for s in left])
            conn.executemany("INSERT OR REPLACE INTO page_messages(chat, seq, body) VALUES (?,?,?)",
                             [(self.id, m["seq"], json.dumps(m, ensure_ascii=False)) for m in changed])
            # The chats' index holds what the rows hold.
            if self.title != self._indexed_title:
                at = chatindex.stamp(self.at)
                chatindex.put(conn, chatindex.TITLE, self.id, 0, at, at, [self.title])
                self._indexed_title = self.title
            chatindex.drop(conn, self.id, (chatindex.MESSAGE, chatindex.STEP), left)
            for m in changed:
                chatindex.put_message(conn, self.id, m, chatindex.stamp(m.get("at")))
        gone = set().union(*(stored_names(self._kept(s)) for s in left))
        self._stored, self._wipe = stored, False
        return gone

    def delete(self) -> set:
        """The chat and its messages leave the database; the stored pictures and files they showed."""
        with self.store.write() as conn:
            conn.execute("DELETE FROM page_messages WHERE chat = ?", (self.id,))
            conn.execute("DELETE FROM page_chats WHERE id = ?", (self.id,))
            chatindex.drop(conn, self.id, chatindex.PAGE)
        self.store.scrubbed()
        return set().union(*map(stored_names, self.history))

    def listed(self) -> dict:
        return {"id": self.id, "title": self.title, "at": self.at, **({"private": True} if self.private else {}),
                **({"agent": True} if channels.agent_of(self.conversation) else {})}

    def shared(self) -> list[dict]:
        """The messages that brought something the character found, oldest first."""
        return [m for m in self.history if (m.get("card") or {}).get("id")]
