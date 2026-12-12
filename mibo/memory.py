"""What the persona remembers: the person's store and what changes it from the chat and the page. What they ask to
have remembered, forgotten or not kept is the reply model's to read, through the memory tool (memtool.py), as
ChatGPT's bio tool and Claude's memory tool are: no words of theirs are matched in code."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import sqlite3
import time
from collections.abc import Callable, Iterable
from datetime import date, datetime, timedelta

from . import (
    channels,
    chatlog,
    db,
    memgate,
    memstate,
    memtool,
    pastchats,
    person,
    personview,
    secretwords,
    tooltrace,
)
from .channels import PAGE_PLATFORM
from .context import CHECKPOINT
from .storage import num as _num

logger = logging.getLogger("agent")

def _without_sentences(text: str, hit: Callable[[str], bool]) -> str:
    """`text` without the sentences `hit` names, line by line, as person.forget leaves the talk summary; "" when
    what is left still holds it (spread over sentences that each hold a part), as it cannot be taken out alone."""
    lines = []
    for line in text.split("\n"):
        kept = "".join(p for p in re.split(r"(?<=[。！？；.!?;])", line) if not hit(p))
        if kept.strip() or not line.strip():
            lines.append(kept)
    left = "\n".join(lines).strip()
    return "" if hit(left) else left


def today_runtime(agent):
    """The runtime folder the profile lives in."""
    from . import today
    return today.runtime_of(agent)


# Where a summary may be cut by a forget; "3.5 hours" is one sentence.
_SENTENCE_END = re.compile(r"(?<=[.!?;])\s+|(?<=[。！？；\n])\s*")

# Beside memory.json, so a home moved by MEMORY_FILE keeps them together.
STATE_FILE = "memory_state.json"

# The kept items a forget's question names ([own choice]).
FORGET_NAMED = 3


def _kept_card(old: str, new: str) -> dict:
    """The question before a kept fact is changed to `new`, or with no `new` ended, on no words of theirs (asked.py,
    kind "memory") in every interface language: the app's words, with the old words and the new quoted."""
    from . import i18n
    return {"type": "memory", **{code: {"title": i18n.t("ask.memoryChange", code, old=old, new=new) if new
                                        else i18n.t("ask.memoryEnd", code, old=old)} for code in i18n.CODES}}


def _forget_all_card(count: int) -> dict:
    """The question before everything kept is forgotten (asked.py, kind "forget") in every interface language: how
    many items go, and that the chats stay."""
    from . import i18n
    return {"type": "forget", **{code: {"title": i18n.t("ask.forgetAll", code),
                                        "lines": [i18n.t("ask.forgetAllKept", code, count=count),
                                                  i18n.t("ask.forgetAllChats", code)]} for code in i18n.CODES}}


def _forget_card(query: str, rows: list[dict], said: int, chats: int) -> dict:
    """The question before a forget (asked.py, kind "forget") in every interface language: the thing, the kept items
    it takes with the first FORGET_NAMED named, and how many sentences of how many chats."""
    from . import i18n
    rows = sorted(rows, key=lambda r: r.get("status", "active") not in ("active", person.BACKGROUND, "open", "asked"))
    card: dict = {"type": "forget"}
    for code in i18n.CODES:
        sep = "；" if code in ("zh", "zh-TW", "ja") else "; "
        named = sep.join(personview.shown(r) for r in rows[:FORGET_NAMED]) + ("…" if len(rows) > FORGET_NAMED else "")
        lines = [i18n.t("ask.forgetKept", code, count=len(rows), items=named)] if rows else []
        if said:
            lines.append(i18n.t("ask.forgetSaid", code, count=said, chats=i18n.t("ask.forgetChats", code, count=chats)))
        card[code] = {"title": i18n.t("ask.forget", code, what=query), "lines": lines}
    return card


class Memory:
    # ---- the stores ---------------------------------------------------------

    @property
    def memory_state(self) -> memstate.MemoryState:
        return self._sidecar("_memory_state", memstate.MemoryState,
                             self.memory_file.with_name(STATE_FILE))

    @property
    def chat_log(self) -> chatlog.ChatLog:
        """The chats' logs; off with MEMORY_LOG=false or MEMORY_KEEP_RECENT=false."""
        s = getattr(self, "settings", None)
        on = bool(getattr(s, "memory_log", True) and getattr(s, "memory_keep_recent", True))
        runtime = self.memory_file.parent
        log = self.__dict__.get("_chat_log")
        if log is None or log.runtime != runtime:
            log = self.__dict__["_chat_log"] = chatlog.ChatLog(runtime, on)
        log.on = on
        return log

    def _log_rows(self, conv: str) -> list[dict]:
        """The chat's held turns in the log's row shape; its checkpoint is no line of the chat, and a turn read back
        from the page's copy (dm._rehydrate_page) is in the record already under its own number, so it is left out:
        taken again it would be folded and found twice."""
        reader = channels.dm_user(conv)
        out = []
        for row in (getattr(self, "dm_history", {}).get(reader) or [] if reader else []):
            # Nor a scheduled run's request (dm.py marks it `run`): the app's frame, not words they typed, so no
            # fold takes it as theirs.
            if row.get("role") == CHECKPOINT or row.get("paged") or row.get("run"):
                continue
            bot = row.get("role") != "user"
            out.append({"seq": row.get("seq"), "t": row.get("t"), "t1": row.get("t1"),
                        "user_id": "" if bot else reader,
                        "name": self.persona_name if bot else str(row.get("name") or ""),
                        "text": row.get("content"), "self": bot, "mid": row.get("mid")})
        return out

    def _log_chat(self, conv: str) -> int:
        """Append what the chat's log lacks; never raises, never waits long."""
        log = self.chat_log
        # A “Temporary chat” is never logged: no fold and no search of past chats reads it.
        if not log.on or channels.private_chat(conv):
            return 0
        return log.take(conv, self._log_rows(conv))

    def _save_memory_state(self, force: bool = True) -> None:
        try:
            self.memory_state.save(force=force)
        except OSError as e:
            logger.warning("[Agent] memory state save failed: %s", e)

    def _memory_gen(self, conv: str) -> int:
        """How many forgets this chat has had since the start; for "", how many changes the person made to what is
        kept."""
        return self.__dict__.get("_forget_gens", {}).get(conv, 0)

    def _forgot(self, conv: str) -> None:
        """A fold already under way now keeps nothing ([own choice]): something was forgotten in the chat `conv`, or
        for "" the person added, rewrote, restored or forgot an item themselves, which its answer must not undo."""
        gens = self.__dict__.setdefault("_forget_gens", {})
        gens[conv] = gens.get(conv, 0) + 1

    def _final_copies(self) -> None:
        """After a final forget the recent file is written now."""
        flush = getattr(self, "_maybe_flush_recent", None)
        if callable(flush) and getattr(self, "_recent", None) is not None:
            flush(force=True)

    # ---- hooks the turn and recall code fills in ---------------------------

    def _tell_saved(self, uid: str, convs: list[str]) -> None:
        """What one fold changed (the store's update `uid`, its rows from the chats `convs` in turn), told to the page
        as one “Memory updated” line under each chat they came from, a row for each add, change (from what to what) and end
        with its number for “Undo”, as ChatGPT says "Memory updated" (openai.com/index/memory-and-new-controls-for-
        chatgpt/) and keeps prior versions to restore (help.openai.com, Memory FAQ). character.py sets
        `saved_told(conversation, update)`."""
        told = getattr(self, "saved_told", None)
        if told is None:
            return
        rows = personview.told_rows(self.person_store, uid)
        by_conv: dict[str, list[dict]] = {}
        # By each row's own number: a row whose item is gone is left out, and the rest keep their chats.
        for row in rows:
            by_conv.setdefault(convs[row["n"]], []).append(row)
        for conv, items in by_conv.items():
            if conv:
                told(channels.dm_user(conv).split(":", 1)[-1], {"update": uid, "saved": items})

    def _tell_kept(self, writes: list[list[dict]]) -> list[dict]:
        """What the memory tool changed in one turn (loop.ChatLookups.kept), kept as one update for “Undo” as a fold's
        is: the turn's one “Memory updated” item, which goes under its reply, or nothing. Never waits."""
        rows = [{k: v for k, v in row.items() if k != "conv"} for write in writes for row in write]
        if not rows:
            return []
        store = self.person_store
        uid = store.told(rows, time.time())
        self._save_person()
        saved = personview.told_rows(store, uid)
        return [{"type": "memory", "update": uid, "saved": saved}] if saved else []

    def _own_line(self, row: dict) -> bool:
        """A line the character wrote, in the window's, the DM turns' or the log's shape."""
        if "role" in row:
            return row["role"] != "user"
        return bool(row.get("self")) or (
            not row.get("user_id") and row.get("name") == self.persona_name)

    def _purge_lines(self, conv: str, hit: Callable[[str], bool],
                     cut: Callable[[str], str] | None = None) -> int:
        """Delete matching recent lines of this chat (the DM turns, their copy
        on disk, the log), so no later consolidation reads them again; with
        `cut`, a matching line keeps cut(its words) instead. The chat's
        checkpoint loses the sentences that match, here and in the summary
        row of every chat the page keeps. How many lines changed."""
        uid = channels.dm_user(conv)

        def keep(row) -> bool:
            text = row.get("text", row.get("content", "")) if isinstance(row, dict) else None
            return not (isinstance(text, str) and hit(text))

        removed = 0

        def filtered(rows):
            nonlocal removed
            out = []
            for row in rows:
                if keep(row):
                    out.append(row)
                    continue
                removed += 1
                if row.get("role") == CHECKPOINT:
                    left = _without_sentences(row["content"], hit)
                    out += [{**row, "content": left}] if left else []
                elif cut is not None:
                    key = "text" if "text" in row else "content"
                    out.append({**row, key: cut(row[key])})
            return out

        history = getattr(self, "dm_history", {})
        if uid and uid in history:
            history[uid] = filtered(history[uid])
        unanswered = getattr(self, "_dm_unanswered", {})
        if uid and uid in unanswered:
            unanswered[uid] = [t for t in filtered(
                [{"role": "user", "user_id": uid, "content": t} for t in unanswered[uid]])
                for t in [t["content"]]]
        recent = getattr(self, "_recent", None)
        snap = recent.snapshot(conv) if recent is not None else None
        if snap:
            before = removed
            snap["dm"] = filtered(snap.get("dm", []))
            if removed != before:
                recent.put(conv, snap)
        removed += self._page_checkpoints(lambda text: _without_sentences(text, hit) if hit(text) else text)
        removed += self._log_forget(conv, lambda row: not keep(row) and (cut(row["text"]) if cut else True))
        if removed:
            dirty = getattr(self, "_recent_dirty", None)
            if isinstance(dirty, set):
                dirty.add(conv)
        return removed

    def _mask_lines(self, conv: str, values: dict[str, str]) -> int:
        """Hide ID and card numbers, passwords and codes (secretwords.mask, with the turn's `values`) in this chat's recent
        lines, wherever _purge_lines walks, and in the steps its replies keep; how many lines changed."""
        changed = self._purge_lines(conv, lambda text: secretwords.mask(text, values)[1],
                                    lambda text: secretwords.mask(text, values)[0])
        # A step of the reply (dm.py keeps its words with it) may carry the number too.
        for row in getattr(self, "dm_history", {}).get(channels.dm_user(conv), []):
            if row.get("steps"):
                row["steps"] = [secretwords.mask(step, values)[0] for step in row["steps"]]
        return changed

    def _log_forget(self, conv: str, gone: Callable[[dict], object]) -> int:
        """Remove the lines `gone` is true for from the chat's log, and give
        those it returns words for those words; how many changed."""
        try:
            return self.chat_log.forget(conv, gone)
        except sqlite3.Error as e:
            logger.warning("[Agent] chat log not rewritten: %s", e)
            return 0

    def _forget_chat(self, conv: str) -> bool:
        """Forget this chat's lines: the turns, the recent file and the log.
        Nothing is restorable. Whether anything went."""
        changed = False
        self._forgot(conv)
        self.memory_state.drop_conv(conv)
        self._save_memory_state()
        uid = channels.dm_user(conv)
        by_reader = {uid, conv} - {""} if uid else set()
        for name, keys in (("window_seq", {conv}), ("dm_history", by_reader),
                           ("_dm_unanswered", by_reader)):
            held = getattr(self, name, None)
            if isinstance(held, dict):
                for key in keys:
                    if key in held:
                        held.pop(key)
                        changed = True
        recent = getattr(self, "_recent", None)
        if recent is not None and recent.drop(conv):
            changed = True
            dirty = getattr(self, "_recent_dirty", None)
            if isinstance(dirty, set):
                dirty.add(conv)
        try:
            changed = self.chat_log.drop(conv) or changed
        except sqlite3.Error as e:
            logger.warning("[Agent] chat log not removed: %s", e)
        changed = bool(self._page_checkpoints(lambda text: "", channels.dm_user(conv).split(":", 1)[-1])) or changed
        self._final_copies()
        return changed

    def _page_checkpoints(self, change: Callable[[str], str], conversation: str = "") -> int:
        """The page's summary row of every chat (dm.py keeps a chat's checkpoint there), or of the chat
        `conversation` alone, given change(its text) and written anew, so the page draws it again; one left empty
        becomes the mark of the clear before it, or goes; no older copy is left in the database. How many changed."""
        store = db.at(self.memory_file.parent)
        rows = store.read("SELECT chat, body FROM page_messages WHERE kind = 'summary'"
                          + (" AND chat IN (SELECT id FROM page_chats WHERE conversation = ?)" if conversation else ""),
                          (conversation,) if conversation else ())
        changed = []
        for ident, body in rows:
            mark = json.loads(body)
            text = change(mark["text"])
            if text == mark["text"]:
                continue
            if text:
                mark = {**mark, "text": text, "at": time.time()}
            elif mark.get("floor"):
                # The clear before it stays, so no turn from before the clear comes back (dm._page_turns).
                mark = {**mark, "text": "", "from": mark["floor"], "at": time.time(), "cleared": True}
            else:
                mark = None
            changed.append((ident, mark))
        if not changed:
            return 0
        with store.write() as conn:
            for ident, mark in changed:
                if mark:
                    conn.execute("UPDATE page_messages SET body = ? WHERE chat = ? AND seq = 0",
                                 (json.dumps(mark, ensure_ascii=False), ident))
                else:
                    conn.execute("DELETE FROM page_messages WHERE chat = ? AND seq = 0", (ident,))
        store.scrubbed()
        return len(changed)

    async def forget_chats(self, conversation: str, keep: list[str]) -> int:
        """Forget the lines of the chat `conversation`, with nothing kept to
        restore, and with it every chat the page no longer lists; the chats in
        `keep` stay. How many chats held lines."""
        from .dm import chat_key
        conv = chat_key(conversation)[1]
        kept = {chat_key(c)[1] for c in keep}
        count = 0
        gone = [conv, *sorted(self._page_convs() - kept - {conv})]
        for key in gone:
            async with self.locks[key]:
                count += self._forget_chat(key)
        # The developers' record of their tool calls goes with them.
        await asyncio.to_thread(tooltrace.forget, self.memory_file.parent,
                                [channels.dm_user(key).split(":", 1)[-1] for key in gone])
        return count

    # ---- the one person of the app's own chats (person.py) ------------------

    def _person_chat(self, conv: str) -> bool:
        """The app's own chat with its one person: what it learns of them is
        kept once, in person.json, for every chat of theirs."""
        return channels.platform_of(conv) == PAGE_PLATFORM and bool(channels.dm_user(conv))

    @property
    def person_store(self) -> person.Person:
        """Loaded on first use. A damaged file raises MemoryFileDamaged."""
        store = self._sidecar("_person_store", person.Person,
                              self.memory_file.with_name(person.FILE))
        if store._data is None:
            store.load()
        return store

    def _save_person(self) -> None:
        try:
            self.person_store.save()
        except OSError as e:
            logger.warning("[Agent] person.json save failed: %s", e)

    def _tools_off(self) -> frozenset:
        """The app tools not offered now (catalog.offered): past-chat search while “Reference chat history” is off, and the
        read of what is kept while “Reference saved memories” is."""
        return frozenset({name for name, on in ((pastchats.NAME, self.person_store.chats),
                                                (memtool.NAME, self.person_store.on)) if not on})

    def _page_convs(self) -> set[str]:
        """Every page chat the agent holds lines of: in the turns, the recent
        file or a log."""
        keys = {channels.dm_routing_key(u) for u in getattr(self, "dm_history", {})}
        recent = getattr(self, "_recent", None)
        if recent is not None:
            keys |= set(recent.convs)
        keys |= self.chat_log.private_chats(PAGE_PLATFORM)
        return {k for k in keys if self._person_chat(k)}

    def _tell_profile(self, rows: list[dict], now: float) -> None:
        """What the person said they like, do not want (a kind of source among it), or how they want to be
        treated also goes to the profile the finds are ranked by."""
        from . import profile
        runtime = today_runtime(self)
        for row in rows:
            kind, text = row.get("kind"), row["text"]
            try:
                # What each is about is the model's, in the fact's typed fields (person.typed_fields): no words
                # are read.
                short, media = person.form_of(row)
                if kind == "like":
                    until = self._day_end(row.get("last_day"))
                    # A like said for now whose last day is over tells the profile nothing.
                    if until is None or until > now:
                        profile.like(runtime, person.topic_of(text), now, words=text, until=until)
                elif kind == "dislike" and person.about_of(row) == "source":
                    profile.dislike_sources(runtime, row["source_class"], now, words=text)
                elif kind == "dislike":
                    profile.dislike(runtime, person.topic_of(text), person.about_of(row), now, words=text,
                                    short=short, media=media)
                elif kind == "form":
                    if short is not None or media is not None:
                        profile.form(runtime, short, media, now, words=text)
                elif kind == "manner":
                    profile.manner(runtime, text, now, fewer=row.get("fewer") is True)
            except (OSError, ValueError) as e:
                logger.warning("[Agent] profile not told (%s): %s", kind, e)

    def _day_end(self, day: str | None) -> float | None:
        """The moment the local day `day` (YYYY-MM-DD) ends; None for no day."""
        if not day:
            return None
        return datetime.combine(date.fromisoformat(day) + timedelta(days=1), datetime.min.time(),
                                self._prompt_tz()).timestamp()

    def _untell_profile(self, rows: list[dict]) -> None:
        """Preferences that are past leave the profile too: a replaced manner line no longer reaches a reply."""
        from . import profile
        try:
            profile.unsay(today_runtime(self), [row["text"] for row in rows])
        except (OSError, ValueError) as e:
            logger.warning("[Agent] profile not told: %s", e)

    def _person_turn(self, conv: str, said: str, reply: str, unsaid: bool = False) -> None:
        """After a sent reply: the plans it asked about (person.apply_turn); a turn they asked not to keep (`unsaid`,
        the memory tool's forget with no words) leaves its words only as hashes. What they said of themselves is the
        fold's. A number or a code said in it is masked in the chat's record: this turn saw it, no later one does."""
        values = {**secretwords.secret_values(said), **secretwords.secret_values(reply)}
        if values:
            self._mask_lines(conv, values)
        store = self.person_store
        now = time.time()
        if unsaid:
            store.tomb(said, now)
            self._save_person()
            logger.info("[Agent] person: a turn not kept (%s)", conv)
            return
        if store.on and person.apply_turn(store, reply, now, self._prompt_tz()):
            self._save_person()

    def _forget_in_turn(self, conv: str, page: dict) -> None:
        """After the reply to a turn that forgot something in the chats: its own sentences that name it (their message,
        the card's question, the reply) take the forgotten mark too, as `_forget_everywhere` leaves the page to mark
        its copy (`page`: the words, texts and mark it was given)."""
        hit = person.forget_hit(page["words"], page["texts"])
        self._purge_lines(conv, hit, lambda text: person.scrub(text, hit, page["mark"]))

    def _drop_unsaid(self, conv: str, said: str, reply: str) -> dict:
        """After the reply to a turn they asked not to keep: the turn, its
        reply too (which often repeats it), leaves the turns, the recent file
        and the log. What the page drops from its own copy."""
        lines = [said, reply]
        line_set = {" ".join(x.split()) for x in lines}
        self._purge_lines(conv, lambda text: " ".join(text.split()) in line_set
                          or any(" ".join(t.split()) in line_set for t in text.split("\n")))
        return {"lines": lines, "unsaid": True}

    def _forget_kept(self, conv: str, query: str) -> str:
        """A forget the memory tool read in their own words in the chat `conv`: the kept facts and plans `query`
        names, at once, their chats left as they are, as ChatGPT's memory deletes a memory on request (Memory FAQ).
        What the model reads of it."""
        store = self.person_store
        hit = person.forget_hit([query], [query])
        if not any(hit(r["text"]) or hit(str(r.get("said") or "")) for r in store.facts(active=False) + store.plans()):
            said, _chats = self._said_where(conv, hit)
            if said:
                return (f"(nothing kept matches those words; their chats hold them in {said} sentence(s). If they "
                        "want those gone, forget again with chats, which asks them first)")
            return ("(nothing kept or said matches those words. If they meant something said in other words, forget "
                    "it by the words it was said in; else say plainly that nothing was found)")
        gone, _lines = self._forget_everywhere(conv, [query], [query], time.time(), chats=False)
        named = json.dumps([personview.shown(r) for r in gone][:FORGET_NAMED], ensure_ascii=False)
        return (f"(forgotten: {len(gone)} kept item(s) {named}; their chats keep their own words. Tell them it is done "
                "without saying the forgotten words again)")

    async def _forget_asked(self, conv: str, query: str, conversation: str) -> str:
        """A forget the memory tool was asked for in the chat `conv` (its page id `conversation`): of the thing
        `query` names in their words, or of everything kept for "*". What it would take from the kept items and every
        chat is counted first and asked on the chat's card, and nothing changes without their yes ("For dangerous
        operations, like deleting all memories, always require user confirmation": embracethered.com, ChatGPT memory
        hacking, 2024). What the model reads of it."""
        store = self.person_store
        if query == "*":
            count = len(store.facts(active=False) + store.plans())
            if not count and not store.kept_beside():
                return "(nothing is kept about them: say so plainly)"
            if await self.ask_in_chat(conversation, _forget_all_card(count), "delete") is not True:
                return "(they did not say yes: nothing was forgotten. Do not ask again)"
            self._person_forget_all()
            self.__dict__.setdefault("_page_scrub", {})[conv] = {"all": True}
            return "(everything kept about them is forgotten; their chats stay. Tell them it is done)"
        # Its words as written, and a line or a sentence that carries most of them (person.forget_hit).
        hit = person.forget_hit([query], [query])
        rows = [r for r in store.facts(active=False) + store.plans() if hit(r["text"]) or hit(str(r.get("said") or ""))]
        said, chats = self._said_where(conv, hit)
        if not (rows or said):
            return ("(nothing kept or said matches those words. If they meant something said in other words, forget "
                    "it by the words it was said in; else say plainly that nothing was found)")
        if await self.ask_in_chat(conversation, _forget_card(query, rows, said, chats), "delete") is not True:
            return "(they did not say yes: nothing was forgotten. Do not ask again)"
        gone, lines = self._forget_everywhere(conv, [query], [query], time.time())
        named = json.dumps([personview.shown(r) for r in gone][:FORGET_NAMED], ensure_ascii=False)
        return (f"(forgotten: {len(gone)} kept item(s) {named}, and {lines} line(s) of the chats now marked forgotten. "
                "Tell them it is done without saying the forgotten words again)")

    def _said_where(self, conv: str, hit: Callable[[str], bool]) -> tuple[int, int]:
        """(how many sentences a forget would take out of the chats, from how many chats), read and never written:
        each chat's record with what its turns hold that the record does not have yet, and its checkpoint, held in
        its turns and in the page's summary row (dm.py), which `_purge_lines` cuts too."""
        said, chats = 0, 0
        history, held = getattr(self, "dm_history", {}), set()
        for room in self._page_convs() | {conv}:
            rows = {r["seq"]: r for r in self.chat_log.read(room)}
            for row in self._log_rows(room):
                rows.setdefault(row["seq"], row)
            marks = {r["content"] for r in history.get(channels.dm_user(room), []) if r.get("role") == CHECKPOINT}
            held |= marks
            n = sum(person.hit_sentences(str(r.get("text") or ""), hit) for r in rows.values()) \
                + sum(person.hit_sentences(text, hit) for text in marks)
            said, chats = said + n, chats + bool(n)
        # The summary row of a chat whose turns are not held (after a restart): its text handed back unchanged, so
        # nothing is written.
        pages: list[str] = []
        self._page_checkpoints(lambda text: pages.append(text) or text)
        for text in set(pages) - held:
            n = person.hit_sentences(text, hit)
            said, chats = said + n, chats + bool(n)
        return said, chats

    def _replies_after(self, conv: str, seqs: set[int]) -> list[str]:
        """The character's lines that answered the lines `seqs` names."""
        out, after = [], False
        for row in self._log_rows(conv) or self.chat_log.read(conv):
            if self._own_line(row):
                if after:
                    out.append(str(row.get("text") or ""))
            else:
                after = _num(row.get("seq"), int) in seqs
        return out

    def _forget_everywhere(self, conv: str, words: list[str], texts: list[str], now: float,
                           replies: Iterable[str] = (), *, chats: bool = True,
                           code: str = "") -> tuple[list[dict], int]:
        """Forget at once: the store's rows and summary, the profile, the
        trash and the daily copies; the words stay only as hashes. With
        `chats`, in every page chat each sentence holding them (turns, recent
        file, logs) becomes the forgotten mark of the language `code`, and
        what the page marks in its copies is left for the answer to carry;
        `replies` are this chat's answers to it, marked whole.
        Returns (the store rows that went, how many chat lines changed)."""
        store = self.person_store
        said = person.forget_hit(words, texts)
        replies = [r for r in replies if r.strip()]
        whole = {" ".join(r.split()) for r in replies}

        def hit(text: str) -> bool:
            return said(text) or " ".join(text.split()) in whole
        gone = store.forget(hit, now)
        for text in words + texts:
            store.tomb(text, now)
        self._save_person()
        ids = [r["id"] for r in gone if r.get("id")]
        try:
            person.refresh_copies(store.path, lambda copy: copy.forget(hit, now, ids))
        except OSError as e:
            logger.warning("[Agent] person.json copies not refreshed: %s", e)
        from . import profile
        # The thing each named too, written first (its first clause), so the same thing said elsewhere with another
        # verb goes.
        tokens = list(words) + [t for r in gone for t in (person.topic_of(r["text"]), r["text"])]
        try:
            # What the chat lines go by: their words, or most of a forgotten fact said again (a thing the profile
            # holds by other words than the fact's).
            profile.forget(today_runtime(self), tokens, [*texts, *(r["text"] for r in gone)])
        except (OSError, ValueError) as e:
            logger.warning("[Agent] profile forget failed: %s", e)
        lines = 0
        code = code or self.chat_lang
        for room in self._page_convs() | {conv}:
            if chats:
                lines += self._purge_lines(room, hit, lambda text: person.scrub(text, hit, code))
            self._forgot(room)
        self._final_copies()
        # The page drops what went from its “Memory updated”, “Remembered” and “Referred to” rows, with or without the chats.
        page = {"ids": [r["id"] for r in gone], "items": sorted({t for r in gone for t in (r["text"], personview.shown(r))})}
        if chats:
            page.update(words=list(words), texts=list(texts), lines=replies, mark=code)
        self.__dict__.setdefault("_page_scrub", {})[conv] = page
        logger.info("[Agent] forgotten: %d rows, %d chat lines", len(gone), lines)
        return gone, lines

    @staticmethod
    def _their_words(text: str) -> tuple[str, str]:
        """Words the person typed themselves for what is kept (an add, a rewrite or an import on the page), as the
        gate reads them: (why they are not kept, "secret", "too_long" or "not_instructions" for markup, else ""; the
        words on one line). Kept whole up to person.TEXT_MAX and refused past it, never cut."""
        words = " ".join(str(text or "").split())
        if secretwords.secret(words):
            logger.info("[Agent] person: a secret not kept")
            return "secret", ""
        if len(words) > person.TEXT_MAX:
            return "too_long", ""
        words = memgate.validate(words)
        return ("", words) if words else ("not_instructions", "")

    async def _person_keep(self, conv: str, items: list[str], src: str) -> tuple[str, int]:
        """Items they wrote on the memory page (one added, the ticked lines of a pasted list): filed by the judge as a
        fold files their lines (consolidate._file_items: a name names them, a new home replaces the old, a dated one
        is a plan), and each it did not file kept as they wrote it, kind other, so nothing they wrote is lost (usable
        first). (the reply key when one is refused and none kept, how many were kept now)."""
        store = self.person_store
        if not store.on:
            return "paused", 0
        words = []
        for item in items:
            refused, text = self._their_words(item)
            if refused and len(items) == 1:
                return refused, 0
            if text:
                words.append(text)
        if not words:
            return "not_instructions", 0
        now = time.time()
        # Theirs from now: a fold already under way keeps nothing of its answer, which must not undo it.
        self._forgot("")
        filed = await self._file_items(words, conv, src, now)
        changes, withheld = (filed[1], filed[2]) if filed is not None else ([], set())
        rows = [row for c in changes if c["op"] != "end" and (row := store.get(c["id"])) is not None]
        kept = "\n".join(r["text"] for r in store.held() + store.plans("open", "asked"))
        refused = ""
        for text in words:
            if text in withheld:
                # Filed as what they keep none of (a health detail while those are off): not kept as typed either.
                refused = "health_off"
                continue
            # Filed now (a row just written holds its words) or kept before: nothing is kept twice.
            if any(person.grounded(r["text"], text) for r in rows) or person.grounded(text, kept):
                continue
            row, _old = store.put_fact("other", "", text, now, src=src, conv=conv, imp=3)
            rows.append(row)
        if not rows:
            return refused, 0
        self._forgot("")
        self._save_person()
        self._tell_profile([r for r in rows if "due" not in r], now)
        logger.info("[Agent] person: %d item(s) kept from the page", len(rows))
        return "", len(rows)

    def _person_settings(self, on: bool | None, health: bool | None, chats: bool | None = None) -> None:
        """Memory's switches (the settings tool's memory/memory-on, memory-chats, memory-health); turning one off deletes nothing ("Turning off Reference chat history does not
        delete your saved memories": help.openai.com, Memory FAQ). Memory turned on again does not fold what was said
        while it was off. The lines passed over unread then, and those a fold read while health details were not kept,
        are marked by number once the switch is on again: no model said what of them is their health, so none is told
        back to them (person.Person.tellable)."""
        store = self.person_store
        use = store.data["use"]
        upto = store.data["fold"].setdefault("upto", {})
        if on is True and not use["on"]:
            for key in self._person_cursors(store):
                upto[key] = max(int(upto.get(key) or 0), self.chat_log.last_seq(key))
        if (on is True and not use["on"]) or (health is True and not use["health"]):
            passed = store.data["fold"].setdefault("passed", {})
            for key, seq in upto.items():
                passed[key] = max(int(passed.get(key) or 0), int(seq or 0))
        for name, value in (("on", on), ("chats", chats), ("health", health)):
            if value is not None:
                use[name] = value
        self._save_person()
        logger.info("[Agent] person: memory %s, past chats %s, health details %s", "on" if use["on"] else "off",
                    "read" if use["chats"] else "not read", "kept" if use["health"] else "not kept")

    def _person_undo(self, uid: str, n: int) -> bool:
        """“Undo” on row `n` of the “Memory updated” line `uid` (person.Person.undo): what that fold did and nothing else, and
        the profile told the same. Whether it was undone; ValueError ("memory_undo_expired") when the line is past
        the TRASH_DAYS its changes are kept for."""
        if not any(u.get("id") == uid for u in self.person_store.data["updates"]):
            raise ValueError("memory_undo_expired")
        done = self.person_store.undo(uid, n, time.time())
        if done is None:
            return False
        gone, back = done
        self._forgot("")
        self._save_person()
        gone = [f for f in gone if f.get("kind") in person.PREFERENCE_KINDS]
        if gone:
            self._untell_profile(gone)
        if back:
            self._tell_profile(back, time.time())
        return True

    def _migrate_person(self) -> None:
        """person.json of an earlier format, changed once (person.Person.migrate, its copies taken first), and in the
        same pass each preference line of profile.json that no fact holds taken out once (design 5.3: the copies edits
        left before they untold the words they replaced); what it brought back or took out is kept as one update, told
        in the main chat when the page is there (`_tell_migrated`)."""
        from . import profile
        store = self.person_store
        if store.data["format"] >= person.FORMAT:
            return
        rows = store.migrate(time.time())
        try:
            for line in profile.keep_in_step(today_runtime(self), store.facts()):
                until = line.pop("until", None)
                # A like for now, by the local day it runs out with (`_day_end`).
                last = {"last_day": datetime.fromtimestamp(until - 1, self._prompt_tz()).date().isoformat()} \
                    if until else {}
                rows.append({"op": "unsay", **line, **last})
        except OSError as e:
            logger.warning("[Agent] profile not put in step: %s", e)
        if rows:
            store.data["fold"]["tell"] = store.told(rows, time.time())
        self._save_person()
        logger.info("[Agent] person.json changed to format %d: %d change(s)", person.FORMAT, len(rows))

    def _tell_migrated(self, conv: str) -> None:
        """The “Memory updated” line of the change of format, once, in the chat `conv` (the main chat)."""
        store = self.person_store
        uid = store.data["fold"].pop("tell", "")
        if uid:
            # Gone with a forget of everything before the page was there: nothing to tell.
            rows = next((u["rows"] for u in store.data["updates"] if u["id"] == uid), [])
            self._tell_saved(uid, [conv] * len(rows))
            self._save_person()

    # ---- the store through GET/POST /api/person (chatroutes.py) --------------

    def _person_forget(self, conv: str, item_id: str, chats: bool = False) -> dict | None:
        """Forget one fact or plan from the page's view, with no undo; with
        `chats`, also from the chats as a forget in the chat does. What the
        page marks in its copies ({} for none), or None when the item is
        already gone."""
        row = self.person_store.get(item_id)
        if row is None:
            return None
        texts = [row["text"]] + ([row["said"]] if row.get("said") else [])
        # In the chats, also the lines it was kept from (its `refs`), by the record's own numbers, not by its words.
        if chats and row.get("conv") and row.get("refs"):
            refs = set(row["refs"])
            texts += [str(r.get("text") or "") for r in self.chat_log.read(row["conv"]) if r.get("seq") in refs]
        self._forget_everywhere(conv, texts, texts, time.time(), chats=chats)
        return self.__dict__.get("_page_scrub", {}).pop(conv, {})

    def _person_edit(self, item_id: str, text: str) -> dict | None:
        """The person's own words for one fact or plan; the old ones go to the trash, to be put back. Its kind stays,
        and the new words replace the old everywhere they are copied (the profile the finds and the replies read), as
        ChatGPT's edit does (Memory FAQ). None when the item is gone; ValueError("memory_<why>") when the words are not
        kept."""
        refused, text = self._their_words(text)
        if refused:
            raise ValueError(f"memory_{refused}")
        now = time.time()
        # A fact keeps its day while the new words still carry its date ("12-03 had a wisdom tooth out"); written over without it,
        # it no longer passes with that day.
        row = self.person_store.get(item_id)
        day = str((row or {}).get("day") or "")
        day = day if day and person.undated(text, day) != " ".join(text.split()) else ""
        done = self.person_store.edit(item_id, text, now, "", day)
        if done is None:
            return None
        row, before = done
        self._forgot("")
        self._save_person()
        if "due" not in row:
            self._untell_profile([before])
            self._tell_profile([row], now)
        return row

    def _person_forget_all(self) -> int:
        """Everything the store knows of the person goes, and from the profile
        too; what they said in the chats stays until those are forgotten."""
        from . import profile
        store = self.person_store
        texts = [r["text"] for r in store.facts(active=False) + store.plans()]
        now = time.time()
        n = store.forget_all(now)
        self._forgot("")
        self._save_person()
        try:
            person.refresh_copies(store.path, None)
        except OSError as e:
            logger.warning("[Agent] person.json copies not refreshed: %s", e)
        try:
            profile.forget(today_runtime(self), texts + [person.topic_of(x) for x in texts], texts)
            # And the character's notes about them, which are drawn from all of it.
            profile.forget_notes(today_runtime(self))
        except (OSError, ValueError) as e:
            logger.warning("[Agent] profile forget failed: %s", e)
        logger.info("[Agent] person: forgot everything (%d rows)", n)
        return n

    def _person_page(self) -> dict:
        """What GET /api/person answers (personview.page_view), with the character's notes about them
        (profile.owner)."""
        from . import profile
        return personview.page_view(self.person_store, profile.load(today_runtime(self), False)["owner"])
