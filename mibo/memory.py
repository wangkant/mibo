"""What the persona remembers: memory commands, auto memory and core memory."""
from __future__ import annotations

import json
import logging
import random
import re
import sqlite3
import time
from collections.abc import Callable, Iterable

from . import (
    channels,
    chatlangs,
    chatlog,
    db,
    memgate,
    memstate,
    memtool,
    pastchats,
    person,
    personsaid,
    personview,
    secretwords,
    timewords,
)
from .addressing import _HAS_CJK, names_regex
from .channels import PAGE_PLATFORM
from .context import CHECKPOINT
from .storage import num as _num
from .textproc import _FULL_STOP_RE, _focus_tokens

logger = logging.getLogger("agent")

# Plain text: the reply crosses the character policy like any other. One
# table per chat language, kept with the rest of it in `chatlangs`.
_COMMAND_REPLIES = {code: spec.replies for code, spec in chatlangs.SPECS.items()}

# Trimmed off a forget query, in every language.
_QUERY_TRIM = " \t.!?,;:。！？，、~～…¡¿«»„“”"


def _is_question(content: str, spec: chatlangs.Spec) -> bool:
    return bool(re.search(spec.question_end, content.strip(), re.IGNORECASE))


def _asks(content: str, spec: chatlangs.Spec) -> bool:
    """A question, whole or in its first clause: "记住了吗，别叫我鱼片"."""
    return _is_question(content, spec) or _is_question(re.split(r"[，,。;；]", content.strip(), maxsplit=1)[0], spec)


def _forget_query(content: str, spec: chatlangs.Spec) -> str:
    query = content.strip()
    if spec.query_lead:
        query = re.sub(spec.query_lead, "", query, flags=re.IGNORECASE)
    # "忘掉挂科的事": the thing is 挂科.
    query = re.sub(r"(?<=[一-鿿])(?:的|那|这|這)?件?(?:事情|事儿|事兒|事)$", "", query.strip(_QUERY_TRIM))
    return query.strip(_QUERY_TRIM)


def _points(content: str, spec: chatlangs.Spec) -> bool:
    """Whether what a remember is asked to keep only points at the chat ("这个", "刚才这个格式", "this format"): its
    words alone say nothing in a later chat, so it is no command of the code's and the reply model, which reads the
    chat, keeps what is pointed at (memtool.py). The language's own pointing words, as a forget reads them
    (`deictic`), and beside them at most the thing's name: [own choice] two words, or four CJK characters; more is a
    sentence of theirs and is kept as they said it."""
    note = (re.sub(spec.note_lead, "", content.strip(), flags=re.IGNORECASE) if spec.note_lead else content)
    note = f" {note.strip(_QUERY_TRIM).lower()} "
    rest = note
    for d in sorted(filter(None, spec.deictic), key=len, reverse=True):
        rest = rest.replace(d if person._CJK.match(d[-1]) else f" {d} ", " ")
    cjk = person._CJK.findall(rest)
    # A language whose note lead already takes the pointing word leaves nothing ("これ").
    points = rest != note or (bool(content.strip(_QUERY_TRIM)) and not note.strip())
    return points and len(cjk) / 2 + len(person._CJK.sub(" ", rest).split()) <= 2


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
                                        else i18n.t("ask.memoryEnd", code, old=old)} for code in chatlangs.CODES}}


def _forget_card(query: str, rows: list[dict], said: int, chats: int) -> dict:
    """The question before a forget (asked.py, kind "forget") in every interface language: the thing, the kept items
    it takes with the first FORGET_NAMED named, and how many sentences of how many chats."""
    from . import i18n
    rows = sorted(rows, key=lambda r: r.get("status", "active") not in ("active", person.BACKGROUND, "open", "asked"))
    card: dict = {"type": "forget"}
    for code in chatlangs.CODES:
        sep = personview.marks(code)[1]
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
        # A 无痕对话 is never logged: no fold and no search of past chats reads it.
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

    async def _asked(self, conv: str, card: dict, risk: str) -> bool:
        """Whether the person said yes to `card`, asked in the chat as every step is (dm.py)."""
        return False

    def _tell_saved(self, uid: str, convs: list[str]) -> None:
        """What one fold changed (the store's update `uid`, its rows from the chats `convs` in turn), told to the page
        as one 记忆已更新 line under each chat they came from, a row for each add, change (from what to what) and end
        with its number for 撤销, as ChatGPT says "Memory updated" (openai.com/index/memory-and-new-controls-for-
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
        """What the memory tool changed in one turn (loop.ChatLookups.kept), kept as one update for 撤销 as a fold's
        is: the turn's one 记忆已更新 item, which goes under its reply, or nothing. Never waits."""
        rows = [{k: v for k, v in row.items() if k != "conv"} for write in writes for row in write]
        if not rows:
            return []
        store = self.person_store
        uid = store.told(rows, time.time())
        self._save_person()
        saved = personview.told_rows(store, uid)
        return [{"type": "memory", "update": uid, "saved": saved}] if saved else []

    def _tell_full(self, store, conv: str, room: bool) -> None:
        """A fold had no room for something they said in the chat `conv` (person.KEPT_MAX): one quiet 记忆已满 line there,
        as ChatGPT says "Memory full" under a reply with a way to manage it (help.openai.com, Memory FAQ), and not
        again until a fold has found room once more (`room`: there was some when it began) [own choice: once, so a
        full memory does not write a line after every fold]. With `conv` empty the fold kept all it was given."""
        fold = store.data["fold"]
        if room:
            fold.pop("full_told", None)
        told = getattr(self, "saved_told", None)
        if not conv or told is None or fold.get("full_told"):
            return
        fold["full_told"] = True
        told(channels.dm_user(conv).split(":", 1)[-1], {"full": True})

    def _parse_memory_command(self, text: str) -> tuple[str, str, str] | None:
        """(kind, what follows the keyword, chat language) when `text` is a
        memory command: remember, forget or recall; a forget naming nothing
        ("把刚才那件事忘了") is "forget_that". None for conversation. The
        character's name may lead it or be left out. Every language is tried;
        when two read it, the one the message looks written in wins."""
        code = chatlangs.detect(text, self.chat_lang)
        if person.forget_that(text):
            return "forget_that", "", code
        for lang, spec, pats in self._memory_cmd_patterns():
            for pat in pats["forget"]:
                m = pat.search(text)
                if m and _forget_query(m.group(1), spec).lower() in spec.deictic:
                    return "forget_that", "", lang
        hit = None
        for lang, spec, pats in self._memory_cmd_patterns():
            for kind in ("remember", "forget"):
                for pat in pats[kind]:
                    m = pat.search(text)
                    if m and not _asks(m.group(1), spec) and (
                            not (_points(m.group(1), spec) or _points(m.group(1), chatlangs.spec(code)))
                            if kind == "remember"
                            else not (spec.asking and re.search(spec.asking, m.group(1)))):
                        hit = hit or (kind, m.group(1), lang)
                        if lang == code:
                            return kind, m.group(1), lang
            if pats["recall"].search(text):
                hit = hit or ("recall", "", lang)
        return hit

    async def _handle_memory_command(self, conv: str, text: str) -> str | None:
        """Carry out the memory command `text` in the chat `conv`; its answer,
        or None when it is not one."""
        parsed = self._parse_memory_command(text)
        if parsed is None:
            return None
        if parsed[0] == "forget":
            return await self._person_forget_asked(conv, parsed[1], parsed[2])
        return self._person_command(conv, *parsed)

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
        for key in [conv, *sorted(self._page_convs() - kept - {conv})]:
            async with self.locks[key]:
                count += self._forget_chat(key)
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
        """The app tools not offered now (catalog.offered): past-chat search while 参考以前的聊天 is off, and the
        read of what is kept while 使用已保存的记忆 is."""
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
        """What the person said they like, do not want, or how they want to be
        treated also goes to the profile the finds are ranked by."""
        from . import profile
        runtime = today_runtime(self)
        for row in rows:
            kind, text = row.get("kind"), row["text"]
            try:
                if kind == "like":
                    profile.like(runtime, person.topic_of(text), now, words=text)
                elif kind == "dislike" and person.refuses(text):
                    about = person.about_of(row.get("slot", ""), text)
                    profile.dislike(runtime, person.topic_of(text), about, now, words=text)
                elif kind == "form":
                    short, form_kind = person.form_of(text)
                    if short is not None or form_kind is not None:
                        profile.form(runtime, short, form_kind, now, words=text)
                elif kind == "manner":
                    profile.manner(runtime, text, now)
            except (OSError, ValueError) as e:
                logger.warning("[Agent] profile not told (%s): %s", kind, e)

    def _untell_profile(self, rows: list[dict]) -> None:
        """Preferences that are past leave the profile too: a replaced manner line no longer reaches a reply."""
        from . import profile
        try:
            profile.unsay(today_runtime(self), [row["text"] for row in rows])
        except (OSError, ValueError) as e:
            logger.warning("[Agent] profile not told: %s", e)

    def _person_turn(self, conv: str, said: str, reply: str) -> None:
        """After a sent reply: the plans it asked about (person.apply_turn); a turn they asked not to keep
        leaves its words only as hashes. What they said of themselves is the fold's. A number or a code said in
        it is masked in the chat's record: this turn saw it, no later one does."""
        values = {**secretwords.secret_values(said), **secretwords.secret_values(reply)}
        if values:
            self._mask_lines(conv, values)
        store = self.person_store
        now = time.time()
        if person.unsaid(said):
            store.tomb(said, now)
            self._save_person()
            logger.info("[Agent] person: a turn not kept (%s)", conv)
            return
        if store.on and person.apply_turn(store, reply, now, self._prompt_tz()):
            self._save_person()

    def _drop_unsaid(self, conv: str, said: str, reply: str) -> dict:
        """After the reply to a turn they asked not to keep: the turn, its
        reply too (which often repeats it), leaves the turns, the recent file
        and the log. What the page drops from its own copy."""
        lines = [said, reply]
        line_set = {" ".join(x.split()) for x in lines}
        self._purge_lines(conv, lambda text: " ".join(text.split()) in line_set
                          or any(" ".join(t.split()) in line_set for t in text.split("\n")))
        return {"lines": lines}

    def _person_command(self, conv: str, kind: str, arg: str, code: str) -> str:
        """A memory command in a page chat, on the one person's store."""
        spec = chatlangs.spec(code)
        store = self.person_store
        now = time.time()

        def say(key: str) -> str:
            return self._memory_reply(key, code)

        # A 无痕对话 neither reads nor keeps memory; a forget still works there.
        if kind in ("remember", "recall") and channels.private_chat(conv):
            return say("private")
        if kind == "remember":
            content = re.sub(spec.note_lead, "", arg.strip(), flags=re.IGNORECASE) if spec.note_lead else arg.strip()
            if not content.strip(_QUERY_TRIM):
                return say("remember_what")
            refused, kept = self._person_keep(conv, content, code, "command")
            if refused:
                return say(refused)
            colon, sep = personview.marks(code)
            return say("noted") + colon + sep.join(personsaid.second_person(words, code) for words in kept)
        if kind == "recall":
            lines = personview.listing(store, code)
            if not lines:
                return say("empty")
            lines = [_FULL_STOP_RE.sub(" ", line).strip() for line in lines]
            return say("recall_head") + "\n" + "\n".join(lines)
        # forget_that: what they said just before.
        lines = self._last_said(conv)
        if not lines:
            return say("forget_what")
        rows = [r for r in store.held() + store.plans("open", "asked")
                if set(r.get("refs") or ()) & {seq for seq, _t in lines}
                or any(len(_focus_tokens(r["text"], "zh") & _focus_tokens(t, "zh")) >= 2
                       for _seq, t in lines)]
        texts = [t for _seq, t in lines] + [r["text"] for r in rows]
        words = self._telling_words([r["text"] for r in rows], conv, [t for _s, t in lines])
        replies = self._replies_after(conv, {seq for seq, _t in lines})
        gone, _lines = self._forget_everywhere(conv, words, texts, now, replies, code=code)
        colon, sep = personview.marks(code)
        named = [personsaid.second_person(r["text"], code) for r in gone][:3]
        return say("forgotten") + (colon + sep.join(named) if named else "")

    async def _person_forget_asked(self, conv: str, arg: str, code: str) -> str:
        """"忘掉X" in a chat: what it would take from the kept items and every chat is counted first and asked on the
        chat's card, and nothing changes without their yes ("For dangerous operations, like deleting all memories,
        always require user confirmation": embracethered.com, ChatGPT memory hacking, 2024)."""
        spec = chatlangs.spec(code)
        query = _forget_query(arg, spec)
        if not query or query.lower() in spec.everything or len(query) < (2 if _HAS_CJK.search(query) else 3):
            return self._memory_reply("forget_what", code)
        hit = person.forget_hit([query])
        store = self.person_store
        rows = [r for r in store.facts(active=False) + store.plans() if hit(r["text"]) or hit(str(r.get("said") or ""))]
        said, chats = self._said_where(conv, hit)
        if not (rows or said):
            return self._memory_reply("nothing_to_forget", code)
        if not await self._asked(conv, _forget_card(query, rows, said, chats), "delete"):
            return self._memory_reply("forget_kept", code)
        gone, _lines = self._forget_everywhere(conv, [query], [], time.time(), code=code)
        # What went, named: the kept things it took, else the words it took from the chats.
        colon, sep = personview.marks(code)
        named = [personsaid.second_person(r["text"], code) for r in gone][:3] or [query]
        return self._memory_reply("forgotten", code) + colon + sep.join(named)

    def _said_where(self, conv: str, hit: Callable[[str], bool]) -> tuple[int, int]:
        """(how many sentences a forget would take out of the chats, from how many chats), read and never written:
        each chat's record with what its turns hold that the record does not have yet."""
        said, chats = 0, 0
        for room in self._page_convs() | {conv}:
            rows = {r["seq"]: r for r in self.chat_log.read(room)}
            for row in self._log_rows(room):
                rows.setdefault(row["seq"], row)
            n = sum(person.hit_sentences(str(r.get("text") or ""), hit) for r in rows.values())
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

    def _last_said(self, conv: str) -> list[tuple[int, str]]:
        """(seq, text) of what the person said last before this command,
        going back over short lines ("嗯", "哎不想他了") up to three of theirs."""
        rows = [r for r in self._log_rows(conv) if not r.get("self") and isinstance(r.get("text"), str)]
        if not rows:
            rows = [r for r in self.chat_log.read(conv) if not self._own_line(r)]
        out = []
        for row in reversed(rows):
            text = row["text"].strip()
            if not text or self._parse_memory_command(text) is not None:
                continue
            out.append((_num(row.get("seq"), int), text))
            if len(_focus_tokens(text, "zh")) >= (8 if _HAS_CJK.search(text) else 5) or len(out) == 3:
                break
        return out

    def _telling_words(self, texts: list[str], conv: str, said: list[str]) -> list[str]:
        """The words that pick out a forgotten thing in other lines: the
        two-character pieces (or whole words) of its facts that no other line
        of this chat uses, outside what was said and the reply after it."""
        own = set()
        for text in texts:
            own |= {t for t in _focus_tokens(text, "zh") if len(t) >= 2}
        if not own:
            return []
        others = set()
        rows = self._log_rows(conv) or self.chat_log.read(conv)
        said_set = {" ".join(s.split()) for s in said}
        skip_next = False
        for row in rows:
            text = str(row.get("text") or "")
            if " ".join(text.split()) in said_set:
                skip_next = True
                continue
            if skip_next and self._own_line(row):
                skip_next = False
                continue
            skip_next = False
            others |= _focus_tokens(text, "zh")
        for fact in self.person_store.facts():
            if fact["text"] not in texts:
                others |= _focus_tokens(fact["text"], "zh")
        return sorted(own - others)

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
        tokens = list(words) + [person.topic_of(r["text"]) for r in gone] + [r["text"] for r in gone]
        try:
            profile.forget(today_runtime(self), tokens)
        except (OSError, ValueError) as e:
            logger.warning("[Agent] profile forget failed: %s", e)
        lines = 0
        code = code or self.chat_lang
        for room in self._page_convs() | {conv}:
            if chats:
                lines += self._purge_lines(room, hit, lambda text: person.scrub(text, hit, code))
            self._forgot(room)
        self._final_copies()
        # The page drops what went from its 记忆已更新, 已记住 and 参考了 rows, with or without the chats.
        page = {"ids": [r["id"] for r in gone], "items": sorted({t for r in gone for t in (r["text"], personview.shown(r))})}
        if chats:
            page.update(words=list(words), texts=list(texts), lines=replies, mark=code)
        self.__dict__.setdefault("_page_scrub", {})[conv] = page
        logger.info("[Agent] forgotten: %d rows, %d chat lines", len(gone), lines)
        return gone, lines

    @staticmethod
    def _their_words(text: str) -> tuple[str, str]:
        """Words the person typed themselves for what is kept (a 记住, an add, a rewrite or an import on the page),
        as the gate reads them: (why they are not kept, "secret", "too_long" or "not_instructions", else ""; the
        words on one line). Kept whole up to person.TEXT_MAX and refused past it, never cut; their wishes about how
        replies are written pass (memgate.validate's wish), which no text from elsewhere reaches."""
        words = " ".join(str(text or "").split())
        if secretwords.secret(words):
            logger.info("[Agent] person: a secret not kept")
            return "secret", ""
        if len(words) > person.TEXT_MAX:
            return "too_long", ""
        words = memgate.validate(words, wish=True)
        return ("", words) if words else ("not_instructions", "")

    def _person_keep(self, conv: str, content: str, code: str, src: str) -> tuple[str, list[str]]:
        """A 记住 or an item added on the page: each thing it says, typed and slotted in code (a name names them, a
        new home replaces the old, a like or a dislike reaches the finds), a dated one as a plan. (the reply key
        when nothing is kept, the words of what was kept as said)."""
        store = self.person_store
        if not store.on:
            return "paused", []
        refused, content = self._their_words(content)
        if refused:
            return refused, []
        now = time.time()
        facts, kept, full = [], [], False
        for fact_kind, slot, text in personsaid.command_facts(content):
            if not store.keeps(fact_kind, text):
                continue
            due = fact_kind == "other" and timewords.resolve_future(text, now, self._prompt_tz(), (code,))
            if due:
                row = store.put_plan(text, due, now, conv=conv)
            else:
                try:
                    row, _old = store.put_fact(fact_kind, slot, text, now, src=src, conv=conv, imp=4)
                except person.Full:
                    full = True
                    continue
                facts.append(row)
            # A 记住 is no line of the chat's record: its words are kept with what it kept, for 查看原话.
            if src == "command":
                row["words"] = text
            kept.append(text)
        if not kept:
            return "full" if full else "health_off", []
        self._forgot("")
        self._save_person()
        self._tell_profile(facts, now)
        return "", kept

    def _person_settings(self, on: bool | None, health: bool | None, chats: bool | None = None) -> None:
        """Settings › 记忆's switches; turning one off deletes nothing ("Turning off Reference chat history does not
        delete your saved memories": help.openai.com, Memory FAQ). Memory turned on again does not fold what was said
        while it was off."""
        store = self.person_store
        use = store.data["use"]
        if on is True and not use["on"]:
            upto = store.data["fold"].setdefault("upto", {})
            for key in self._person_cursors(store):
                upto[key] = max(int(upto.get(key) or 0), self.chat_log.last_seq(key))
        for name, value in (("on", on), ("chats", chats), ("health", health)):
            if value is not None:
                use[name] = value
        self._save_person()
        logger.info("[Agent] person: memory %s, past chats %s, health details %s", "on" if use["on"] else "off",
                    "read" if use["chats"] else "not read", "kept" if use["health"] else "not kept")

    def _person_said(self, item_id: str) -> list[dict] | None:
        """The chat lines a fact or a plan was kept from, as the log still has them; None when the item is gone."""
        row = self.person_store.get(item_id)
        if row is None:
            return None
        if row.get("words"):
            return [{"text": row["words"], "at": _num(row.get("born"))}]
        if not (row.get("conv") and row.get("refs")):
            return []
        return [{"text": str(r.get("text") or ""), "at": _num(r.get("t"))}
                for r in self.chat_log.lines(row["conv"], chatlog.refs_of(row))]

    def _person_import_preview(self, text: str) -> list[dict]:
        """Another assistant's memory list, pasted: each item as it would be kept, or why it would not be (a
        secret, too long, words that read as instructions, kept already, a health detail they do not keep). Data
        only."""
        store = self.person_store
        texts = {f["text"] for f in store.held()}
        out = []
        for line in personsaid.pasted_lines(text):
            words = person.neutral(line)
            why = (self._their_words(line)[0] or ("kept" if words in texts else "")
                   or ("health_off" if not store.data["use"]["health"] and person.health("", words) else ""))
            out.append({"text": words, "ok": not why, "why": why})
            texts.add(words)
        return out

    def _person_import(self, lines: list[str], conv: str) -> int:
        """The items they ticked, each kept as one fact through the same checks as the preview; how many were."""
        store = self.person_store
        if not store.on:
            return 0
        now = time.time()
        rows = []
        for line in lines:
            refused, words = self._their_words(person.neutral(line))
            if refused or not words:
                continue
            kind, slot = personsaid.kind_of(words)
            if store.keeps(kind, words):
                try:
                    row, _old = store.put_fact(kind, slot, words, now, src="import", conv=conv, imp=3)
                except person.Full:
                    break
                rows.append(row)
        if rows:
            self._forgot("")
            self._save_person()
            self._tell_profile(rows, now)
        logger.info("[Agent] person: %d imported item(s)", len(rows))
        return len(rows)

    def _person_undo(self, uid: str, n: int) -> bool:
        """撤销 on row `n` of the 记忆已更新 line `uid` (person.Person.undo): what that fold did and nothing else, and
        the profile told the same. Whether it was undone; person.Full when memory is full, ValueError
        ("memory_undo_expired") when the line is past the TRASH_DAYS its changes are kept for."""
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
            rows += [{"op": "unsay", **line} for line in profile.keep_in_step(today_runtime(self), store.facts())]
        except OSError as e:
            logger.warning("[Agent] profile not put in step: %s", e)
        if rows:
            store.data["fold"]["tell"] = store.told(rows, time.time())
        self._save_person()
        logger.info("[Agent] person.json changed to format %d: %d change(s)", person.FORMAT, len(rows))

    def _tell_migrated(self, conv: str) -> None:
        """The 记忆已更新 line of the change of format, once, in the chat `conv` (the main chat)."""
        store = self.person_store
        uid = store.data["fold"].pop("tell", "")
        if uid:
            # Gone with a forget of everything before the page was there: nothing to tell.
            rows = next((u["rows"] for u in store.data["updates"] if u["id"] == uid), [])
            self._tell_saved(uid, [conv] * len(rows))
            self._save_person()

    def _person_restore(self, tid: str) -> dict | None:
        """Put a replaced or edited fact or plan back from the person's trash; a fact replaces, in the profile too,
        the words it takes the place of, as ChatGPT restores a prior version (help.openai.com, Memory FAQ)."""
        now = time.time()
        done = self.person_store.restore(tid, now)
        if done is None:
            return None
        row, gone = done
        self._forgot("")
        self._save_person()
        if gone:
            self._untell_profile(gone)
        if row.get("kind"):
            self._tell_profile([row], now)
        return row

    def _person_front(self, item_id: str) -> bool | None:
        """移回 on a background fact in Settings › 记忆: in reach of every reply again, as if said now, the fact
        least worth keeping moving out for it when the front is full; a preference is told to the profile again.
        Whether it is front; None when it is no background fact."""
        store, now = self.person_store, time.time()
        row = store.get(item_id)
        if row is None or row.get("status") != person.BACKGROUND:
            return None
        if not store.to_front(row, now):
            return False
        self._forgot("")
        self._save_person()
        out = [f for f in store.background() if f.get("moved") == now and f.get("kind") in person.PREFERENCE_KINDS]
        if out:
            self._untell_profile(out)
        if row.get("kind") in person.PREFERENCE_KINDS:
            self._tell_profile([row], now)
        return True

    # ---- the page's own view of the store (dashboard.py) ----------------------

    def _person_forget(self, conv: str, item_id: str, chats: bool = False) -> dict | None:
        """Forget one fact or plan from the page's view, with no undo; with
        `chats`, also from the chats as a forget in the chat does. What the
        page marks in its copies ({} for none), or None when the item is
        already gone."""
        row = self.person_store.get(item_id)
        if row is None:
            return None
        texts = [row["text"]] + ([row["said"]] if row.get("said") else [])
        # In the chats, also the lines that name its thing ("芒果" of "我对芒果过敏").
        words = texts + ([personsaid.thing_of(row)] if chats and personsaid.thing_of(row) else [])
        self._forget_everywhere(conv, words, texts, time.time(), chats=chats)
        return self.__dict__.get("_page_scrub", {}).pop(conv, {})

    def _person_edit(self, item_id: str, text: str) -> dict | None:
        """The person's own words for one fact or plan; the old ones go to the trash, to be put back. A fact's kind
        is read again from the new words ("喜欢吃辣" rewritten as "不吃辣了" is a dislike), and it replaces the old
        words everywhere they are copied (the profile the finds and the replies read), as ChatGPT's edit does (Memory
        FAQ). None when the item is gone; ValueError("memory_<why>") when the words are not kept."""
        refused, text = self._their_words(text)
        if refused:
            raise ValueError(f"memory_{refused}")
        now = time.time()
        kind = personsaid.kind_of(text)[0]
        # Its day from the new words, as the fold dates a fact ("今天拔了智齿" is "12-03拔了智齿"); none when they name
        # none, so an allergy written over a dated fact does not pass with that day.
        row = self.person_store.get(item_id)
        day = ""
        if row is not None and "due" not in row:
            text, day = person.dated(text, now, self._prompt_tz(), (self.chat_lang,))
        done = self.person_store.edit(item_id, text, now, "" if kind == "other" else kind, day)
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
            profile.forget(today_runtime(self), texts + [person.topic_of(x) for x in texts])
            # And the character's notes about them, which are drawn from all of it.
            profile.forget_notes(today_runtime(self))
        except (OSError, ValueError) as e:
            logger.warning("[Agent] profile forget failed: %s", e)
        logger.info("[Agent] person: forgot everything (%d rows)", n)
        return n

    # ---- the rest of what is kept about them: the talk, the hints, the character's notes (design fix 15) ----------

    def _person_page(self) -> dict:
        """The memory page's view (personview.page_view) with the character's notes about them (profile.owner)."""
        from . import profile
        return personview.page_view(self.person_store, profile.load(today_runtime(self), False)["owner"])

    def _person_export(self, fmt: str) -> str:
        """Everything kept about them, the character's notes too, as JSON or Markdown."""
        from . import profile
        return personview.export(self.person_store, fmt, self.chat_lang, time.time(), self._prompt_tz(),
                                 profile.load(today_runtime(self), False)["owner"])

    def _person_talk(self, text: str) -> None:
        """Their own words for the talk's summary every reply reads ("" clears it), through the gate as any item of
        theirs; ValueError("memory_<why>") when not kept."""
        words = " ".join(str(text or "").split())
        if len(words) > person.SUMMARY_MAX:
            raise ValueError("memory_too_long")
        if words and secretwords.secret(words):
            raise ValueError("memory_secret")
        if words and not memgate.validate(words, max_chars=person.SUMMARY_MAX):
            raise ValueError("memory_not_instructions")
        store = self.person_store
        store.data["talk"].update(summary=words, at=time.time())
        self._forgot("")
        self._save_person()
        # What they cleared or wrote over is forgotten for the copies too: the copy from before a change of format
        # takes their words as well, so no copy keeps the summary's earlier sentences.
        try:
            person.refresh_copies(store.path, lambda copy: copy.data["talk"].update(summary=words))
        except OSError as e:
            logger.warning("[Agent] person.json copies not refreshed: %s", e)

    def _person_forget_topic(self, words: str) -> bool:
        """One topic of the talk forgotten, from the copies of person.json too; whether it was there."""
        store = self.person_store
        if not store.forget_topic(words):
            return False
        self._forgot("")
        self._save_person()
        try:
            person.refresh_copies(store.path, lambda copy: copy.forget_topic(words))
        except OSError as e:
            logger.warning("[Agent] person.json copies not refreshed: %s", e)
        return True

    def _person_notes(self, text: str) -> None:
        """Their own words for the character's notes about them ("" clears them): kept as they wrote them, and pinned
        so the next rewrite keeps them (profile.edit), and profile.json keeps no copy of the words before;
        ValueError("memory_too_long") past what one edit may hold, which the page names."""
        from . import profile
        text = str(text or "")
        if len(text) > profile.TEXT_EDIT_MAX:
            raise ValueError("memory_too_long")
        profile.edit(today_runtime(self), {"owner": text})

    def _memory_reply(self, key: str, code: str) -> str:
        return random.choice(_COMMAND_REPLIES[code][key])

    def _memory_cmd_patterns(self) -> list:
        """[(code, spec, {kind: regex or [regexes]})] for every chat language,
        cached per persona_name and aliases. The name may be left out, and
        the fillers a chat language allows may come first ("算了，忘掉阿杰")."""
        names = (self.persona_name, tuple(getattr(self, "persona_aliases", ())))
        cached = getattr(self, "_mem_cmd_pats", None)
        if cached and cached[0] == names:
            return cached[1]
        # Anchored at the start, so "I don't remember..." stays conversation.
        lead = r"^\s*(?:\[reply\]\s*)?"
        name = names_regex(*names)
        sep = r"\s*[：:，,]?\s*"
        table = []
        for code, spec in chatlangs.SPECS.items():
            vocative = f"(?:{spec.vocative})?" if spec.vocative else ""
            filler = (rf"(?:(?:{spec.lead_in})[\s，,、:：!！.。~～]*)*" if spec.lead_in else "")
            called = (r"(?:(?:@\S+\s*)*?@?" + name + vocative + r"\s*[，,:：、]?\s*)?") if name else ""
            head = lead + called + filler
            remember = [re.compile(head + f"(?:{spec.remember})" + spec.not_a_note
                                   + sep + r"(.+)", re.IGNORECASE)]
            forget = [re.compile(head + f"(?:{spec.forget})" + spec.not_a_delete
                                 + sep + r"(.+)", re.IGNORECASE)]
            # The verb-last forms: everything between the name and the keyword.
            end = r"[\s!！.。~～]*$"
            if spec.remember_last:
                remember.append(re.compile(
                    head + r"(.+?)\s*" + f"(?:{spec.remember_last})" + end, re.IGNORECASE))
            if spec.forget_last:
                forget.append(re.compile(
                    head + r"(.+?)\s*" + f"(?:{spec.forget_last})" + end, re.IGNORECASE))
            # Recall must be the whole message: "小夏 记忆力真好" is a compliment.
            tail = r"\s*" + (f"(?:{spec.recall_tail})?" if spec.recall_tail else "")
            table.append((code, spec, {
                "remember": remember,
                "forget": forget,
                "recall": re.compile(head + f"(?:{spec.recall})" + tail
                                     + r"[\s?？!！.。~～]*$", re.IGNORECASE),
            }))
        self._mem_cmd_pats = (names, table)
        return table
