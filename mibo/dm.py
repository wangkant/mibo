"""The chat with the one person: their message read, a turn of the model, and
what the character says."""
from __future__ import annotations

import asyncio
import contextvars
import json
import logging
import re
import time
from dataclasses import dataclass
from datetime import datetime

from . import (
    abilities,
    agentchats,
    catalog,
    channels,
    context,
    crossing,
    db,
    dialects,
    i18n,
    secretwords,
    today,
    tooltrace,
    turnctx,
)
from .decision import PASS, SEND
from .llm import FROM_BUDGET, ProviderError, answer_text, purpose
from .loop import ANSWER_NOW, ChatLookups, stopped_reply
from .messages import UNTYPED_PARTS, turn_pictures
from .pastchats import NAME as PAST_CHATS
from .prompt import SHRINK, history_messages
from .schedule_tool import run_of
from .textproc import (
    TextProcessing,
    _detect_image_mime,
    _strip_web_desc,
    scrub_third_party_text,
)
from .turns import OutOfTime, Turn, current_turn

logger = logging.getLogger("agent")

# A turn that failed by a fault of the app's own, not the model's or the network's: the classes Python raises for
# an error in the program itself (docs.python.org/3/library/exceptions.html: LookupError, TypeError,
# AttributeError, NameError, AssertionError). The page then says so (workspace.chat_failure), where it used to
# send the person to their key, their balance and their network.
OWN_FAULTS = (LookupError, TypeError, AttributeError, NameError, AssertionError)

# The name the person's turns are kept under; the prompt calls them by the name they gave (ADMIN_NAME).
_THEM = "you"
# A page message said this many seconds before the checkpoint's first verbatim turn comes back with it when the
# chat is read from the page: the turn is stamped when the character hears it, after the page stamped it.
_HEARD_AFTER_S = 60.0
# The summary's own room: twice the checkpoint's size, so one a little long still finishes and is kept.
_SUMMARY_ROOM = 2
# The person's newest message past its share, cut at ingestion (context design: the person's newest message).
_MESSAGE_CUT = "\n\n[... {n} characters of this message left out: it is longer than the model can read ...]\n\n"
# After two failed summaries in a row the older turns are cut without one (context design: compaction failure).
_FAILS_BEFORE_CUT = 2
# The line a cut without a summary adds to the checkpoint, which the model reads: English.
_CUT_LINE = "(The conversation of {span} is not in this checkpoint; {tool} finds it.)"
# The set-up (the system prompt, the tool definitions and the lines modules add to the turn context, none of which
# is held to a share of its own) may take this share of the input limit at most: past it the set-up is made smaller
# (prompt.SHRINK).
_SETUP_SHARE = 0.6
# Past this share at its smallest, the model's window cannot hold the chat's basic setup and the turn is refused
# (context design: the window-too-small sentence). [own choice] A fifth of the input limit is left to the chat itself
# (their message, the turn context, the newest turns), and a model whose learned tokens per estimated one rise up to
# about 1.5 still gets a greeting through at an 8K window.
_REFUSE_SHARE = 0.8


@dataclass(frozen=True)
class Setup:
    """The chat's set-up at the model's window: what it gives up (prompt.SHRINK), the system prompt, the tools sent
    up front (None for a turn without tools), the lines modules add to the turn context, the budget with the system
    prompt and tools as its fixed part, the model's tokens per estimated one, and its share of the input limit."""
    cut: frozenset
    system: str
    tools: list | None
    lines: str
    plan: context.Budget
    ratio: float
    share: float

    @property
    def fits(self) -> bool:
        """Whether it is within _SETUP_SHARE, so nothing more is given up."""
        return self.share <= _SETUP_SHARE

    def parts(self) -> dict[str, float]:
        """Its size in estimated tokens (context.text_tokens) by part: each block of the system prompt by its tag,
        the tool definitions and the lines modules add to the turn context."""
        blocks = {re.match(r"<(\w+)>", block).group(1): context.text_tokens(block)
                  for block in re.split(r"\n\n(?=<\w+>\n)", self.system)}
        return {**blocks, "tool definitions": context.estimate({"tools": self.tools}),
                "module lines": context.text_tokens(self.lines)}


# The owner's turn on the page looks things up itself (loop.py); a
# context, so no fake `_chat_dm` needs a new argument or return value. None: no tools.
chat_lookups: contextvars.ContextVar[ChatLookups | None] = contextvars.ContextVar(
    "chat_lookups", default=None)
# What a tool is doing in the page's chat, which the page process reads (welcome.py).
CHAT_DOING_FILE = "chat-doing.json"


def _with_found(messages: list[dict], found: str) -> list[dict]:
    """`messages` with what this turn's lookups found ahead of the last turn,
    for the answer asked for without tools."""
    last = messages[-1]
    head = f"[What you looked up this turn]\n{found}\n\n"
    content = last["content"]
    if isinstance(content, list):
        content = [{**content[0], "text": head + content[0]["text"]}, *content[1:]]
    else:
        content = head + content
    return [*messages[:-1], {**last, "content": content}]


def _done_so_far(lookups: ChatLookups, why: str = "the time for this message ran out while you were working") -> str:
    """What a turn had done when it ended before its answer (`why`): the steps in its trace and each call it made,
    a call that may have acted told as of unknown outcome."""
    steps = "; ".join(f"{step['tool']} {step.get('told') or step['what']}".strip() for step in lookups.trace)
    calls = "; ".join(f"{entry['line']} ({'outcome unknown' if entry.get('unknown') else entry['status']})"
                      for entry in lookups.activity)
    # The calls' results went with the work that ended: said, so the answer does not speak as if it held them.
    return (f"({why}; steps taken: {steps or 'none finished'}"
            + (f"; calls made: {calls}; their results are not with you now" if calls else "") + ")")


# The model's answer failed with work under way: what the one last call is told ended it (`_done_so_far`).
_CUT_OFF = "an error cut off your work on this message"
# A turn whose answer failed after its calls is kept with what was done, so its words do not come back with the next
# message and its calls are not asked for again: the reply row the next turns read, the app's words, not the model's.
_UNFINISHED = ("[Note from the app, not from them] Your reply to this message could not be finished; they were told "
               "so and shown what was done. ")


def _answered_from_work(lookups: ChatLookups) -> bool:
    """Whether a failed answer is made up from what the turn did (one more call, else the turn kept with it): a turn
    of the person's that made calls. A scheduled run's failure stays the excuse, which its Board runs again later
    unless the run acted (panels/schedule.py)."""
    return bool(lookups.trace or lookups.activity) and not run_of()


def _step_line(step: dict) -> str:
    """One step of a turn as later turns read it: the tool and what it did, then how it ended where that was not
    done (its status: refused, not passed, declined, stopped, an error) or a command's exit code where it was not 0."""
    status, code = step.get("status"), str(step.get("code") or "0")
    end = (f" [not done: {status}]" if status and status not in ("done", "ok")
           else f" [exit code {code}]" if code != "0" else "")
    return f"{step['tool']} {step.get('told') or step.get('what') or ''}".strip()[:160 - len(end)] + end


def _after_reply(what: str, step, none=None):
    """One step of what follows a committed reply (the person's store, the memory, the gauge): its failure is
    logged with its traceback and the reply still stands, as it was said and kept."""
    try:
        return step()
    except Exception:
        logger.warning("[Agent] after the reply, %s failed", what, exc_info=True)
        return none


def _at(stamp) -> float:
    """A page message's time (pagechat.PageChat stamps ISO with its offset) as seconds; 0 without one."""
    return datetime.fromisoformat(stamp).timestamp() if isinstance(stamp, str) and stamp else 0.0


_OF_CHAT = "SELECT id FROM page_chats WHERE conversation = ?"


def _page_mark(runtime, conversation: str) -> dict:
    """The page's summary row of the chat `conversation`: its checkpoint or the mark of a clear; {} without one."""
    marks = db.at(runtime).read(f"SELECT body FROM page_messages WHERE kind = 'summary' AND chat IN ({_OF_CHAT})",
                                (conversation,))
    return json.loads(marks[0][0]) if marks else {}


def _write_page_mark(runtime, conversation: str, mark: dict) -> None:
    """The page's summary row of the chat `conversation` (page_messages kind 'summary', seq 0, which the page's
    own messages never take) replaced by `mark`; a chat the page does not keep gets none."""
    with db.at(runtime).write() as conn:
        conn.execute("INSERT OR REPLACE INTO page_messages(chat, seq, kind, body) "
                     "SELECT id, 0, 'summary', ? FROM page_chats WHERE conversation = ?",
                     (json.dumps(mark, ensure_ascii=False), conversation))


def _foldable(rows: list[dict], start: int) -> bool:
    """Whether the turns before `start` can become the checkpoint: some beside the checkpoint, and a turn after."""
    first = 1 if rows and rows[0].get("role") == context.CHECKPOINT else 0
    return first < start < len(rows)


def _page_turns(runtime, conversation: str) -> list[dict]:
    """The page's own saved copy of the chat `conversation` (pagechat.PageChat, in the runtime database) as turns,
    for a page chat that has no recent window yet: its checkpoint first (the page's summary row), then the turns
    from where the checkpoint's verbatim turns began; [] if the page keeps no such chat."""
    mark = _page_mark(runtime, conversation)
    since = float(mark.get("from") or 0.0)
    # Nothing said before the last “Clear context” comes back, whatever the grace.
    after = max(since - _HEARD_AFTER_S, float(mark.get("floor") or 0.0))
    turns: list[dict] = []
    store = db.at(runtime)
    for (body,) in store.read(f"SELECT body FROM page_messages WHERE kind = 'message' AND chat IN ({_OF_CHAT}) "
                              "ORDER BY seq", (conversation,)):
        message = json.loads(body)
        # A message that was never answered is shown to the person, not a turn the character had.
        if message.get("failed"):
            continue
        at = _at(message.get("at"))
        # What the checkpoint holds; a turn may come back with it, never go missing.
        if at < after:
            continue
        role, text = message.get("role"), message.get("text")
        if not isinstance(text, str):
            continue
        # What the person attached, as their turn named it.
        attached = [f"[file: {a.get('file')}]" if a.get("kind") == "file" else "[image]"
                    for a in message.get("attachments") or []]
        text = "\n".join(t for t in (text, *attached) if t.strip())
        if role not in ("user", "assistant") or not text.strip():
            continue
        # One turn per side in a row, as the history keeps them.
        if turns and turns[-1]["role"] == role:
            turns[-1]["content"] += "\n" + text
        else:
            turns.append({"role": role, "content": text, "t": at})
    # The words still waiting for this answer are the turn being answered.
    while turns and turns[-1]["role"] == "user":
        turns.pop()
    head = [{"role": context.CHECKPOINT, "content": mark["text"], "t": since}] if mark.get("text") else []
    return head + turns


def chat_key(conversation: str) -> tuple[str, str]:
    """The names a chat of the page goes by inside: its reader and its key (channels.py)."""
    user_id = f"{channels.PAGE_PLATFORM}:{conversation}"
    return user_id, channels.dm_routing_key(user_id)


class DirectMessages:
    async def answer(self, conversation: str, parts: list[dict], *, choices=(),
                     run: dict | None = None) -> list[dict]:
        """One message of the person's in the chat `conversation`, answered by a
        turn of the model. `parts` as
        `_read_message` takes them; `choices` what they chose for this message
        (turns.TURN_CHOICES); `run` a scheduled task's run in place of words of
        theirs. What the character says (turns.Turn.said): a line said because
        the model did not answer carries "reason": "excuse"."""
        user_id, pkey = chat_key(conversation)
        turn = Turn(choices, run)
        token = current_turn.set(turn)
        try:
            # One turn of a chat at a time; the follow-up of a plan waits its turn too.
            async with self.turn_locks[pkey]:
                # The turn being answered in each chat, for the reasoning the page shows as it comes.
                answering = vars(self).setdefault("_answering", {})
                answering[conversation] = turn
                try:
                    await self._answer(user_id, pkey, parts)
                finally:
                    del answering[conversation]
        finally:
            current_turn.reset(token)
        texts = [item for item in turn.said if item.get("type") == "text"]
        if turn.thinking and texts:
            texts[-1]["thinking"] = turn.thinking
        if run and run.get("spent"):
            # A run's model use, for its record on the page (panels/schedule.py).
            turn.said.append({"type": "spent", "spent": run["spent"]})
        return turn.said

    async def _answer(self, user_id: str, pkey: str, parts: list[dict]) -> None:
        # A reply model that is shown pictures gets theirs itself; a vision model reads them
        # out whole for one that is not.
        pictures = [] if self._shows_pictures() else None
        shown = turn_pictures.set(pictures)
        try:
            text = await self._read_message(parts)
        finally:
            turn_pictures.reset(shown)
        if not text:
            return
        # Without what was fetched or attached: what they typed.
        typed = _strip_web_desc(text)
        self.last_dm_activity_at[user_id] = time.time()
        self._wake(pkey)
        self.__dict__.setdefault("_dm_heard_at", {})[user_id] = time.time()
        self._recent_dirty.add(pkey)
        # Kept until a reply to them is committed: a turn that failed leaves its words for the next. Never a scheduled
        # run's frame: a PASS or a failed run would leave it there for their next message to take as theirs.
        if not run_of():
            waiting = self._dm_unanswered.setdefault(user_id, [])
            if any(part.get("again") for part in parts):
                # “Send again” (workspace.chat `retry`): these words take the place of their copy still waiting, so the
                # model reads them once. Told apart by what they typed: what was read of a link or a picture may
                # come out differently the second time.
                waiting[:] = [words for words in waiting if _strip_web_desc(words) != typed]
            waiting.append(text)
        if pictures:
            self.__dict__.setdefault("_dm_pictures", {}).setdefault(user_id, []).extend(pictures)
        # What came with their words that they did not type: a card quoted, an aside, a picture or a file.
        untyped = [str(part["type"]) for part in parts if part.get("type") in UNTYPED_PARTS and not part.get("task")]
        await self._dm_turn(user_id, pkey, text, untyped)

    @staticmethod
    def _say(text: str) -> list[dict]:
        """The character's words into the turn being answered, as one message. The messages said."""
        text = TextProcessing._sanitize_reply(text)
        said = [{"type": "text", "text": text}] if text else []
        current_turn.get().said.extend(said)
        return said

    def _commit_dm_history(self, user_id: str, pkey: str, history: list[dict]) -> None:
        """Keep `history` as the reader's turns, and give the chat's record what it lacks of them now: a compaction
        then never drops a turn the record does not have (the record is what the fold and past-chat search read)."""
        self.dm_history[user_id] = history
        vars(self).get("_dm_heard_at", {}).pop(user_id, None)
        self._log_chat(pkey)
        self._recent_dirty.add(pkey)
        self._maybe_flush_recent()

    def _rehydrate_page(self, user_id: str, pkey: str) -> None:
        """A page chat with no turns held reads the page's saved copy once: its checkpoint and the newest whole
        turns after it within the history's share. The chat is woken first, so new turns are numbered after the
        chat's record and the recent window wins over the page. The turns read back are marked `paged`: the record
        holds them already (logged when they were said, or taken from the page by ChatLog.backfill), so it never
        takes them again."""
        self._wake(pkey)
        if user_id in self.dm_history:
            return
        done = self.__dict__.setdefault("_page_rehydrated", set())
        if pkey in done:
            return
        done.add(pkey)
        turns = _page_turns(self.memory_file.parent, user_id.split(":", 1)[-1])
        head = turns[:1] if turns and turns[0]["role"] == context.CHECKPOINT else []
        rest = turns[len(head):]
        model = self.llm_dm_model
        url = self._endpoint_for(model)[0]
        rest = rest[context.tail_from(rest, self._budget(url, model).history / context.ratio(self, url, model)):]
        for turn in head:
            turn["seq"] = 0
        for turn in rest:
            turn["seq"], turn["paged"] = self._next_seq(pkey), True
        if head or rest:
            self.dm_history[user_id] = head + rest
            self._recent_dirty.add(pkey)

    # ---- the history kept within its share (context design, stage S4) ------------------------------

    def _history_plan(self, sent: tuple) -> tuple[context.Budget, float]:
        """(the reply model's budget, its tokens per estimated one) with `sent`, the (system prompt, tools) of the
        chat's last request, as the fixed part."""
        model = self.llm_dm_model
        url = self._endpoint_for(model)[0]
        ratio = context.ratio(self, url, model)
        system, tools = sent
        fixed = round(ratio * context.estimate({"messages": [{"role": "system", "content": system}],
                                                "tools": tools}))
        with purpose("reply"):
            return self._budget(url, model, self._reply_effort(url, model), fixed), ratio

    async def _compact_after(self, user_id: str, pkey: str, sent: tuple) -> None:
        """After a committed reply: once the checkpoint and the verbatim turns pass the history's share, the older
        turns become one checkpoint, the newest whole turns up to half the share kept as they are. The chat's lock is
        held to read the turns and not while the summary is written, so a message sent meanwhile is answered; the
        summary of a chat that changed in that time is not kept (`_compacted`), and the next reply starts another."""
        async with self.locks[pkey]:
            rows = self.dm_history.get(user_id)
            if not rows:
                return
            plan, ratio = self._history_plan(sent)
            held = ratio * context.rows_tokens(rows)
            if held <= plan.history:
                return
            # The next request with this history and a full turn context would pass the ceiling T.
            over = plan.limit - plan.available + held + plan.turn > plan.ceiling
            start = context.tail_from(rows, plan.tail / ratio)
        done = await self._compacted(user_id, rows, start, sent, plan, now=over)
        if done is not None:
            # Nothing was awaited since `_compacted` saw the chat unchanged.
            self.dm_history[user_id] = done[0]
            self._recent_dirty.add(pkey)
            self._maybe_flush_recent()

    async def _fit_history(self, system: str, tools: list | None, convo: list[dict], fit: context.Fit,
                           lookups: ChatLookups) -> bool:
        """The fit ladder's third step, once a turn: a request still past the input limit with its older results
        cut has the history before this message compacted now, its newest whole turn kept, and is fitted again.
        Whether it fits now."""
        rows = lookups.history
        if not rows or lookups.squeezed:
            return False
        lookups.squeezed = True
        before = rows[:-1]
        done = await self._compacted(chat_key(lookups.conversation)[0], before,
                                     context.tail_from(before, fit.plan.tail / fit.ratio), (system, tools), fit.plan,
                                     now=True)
        if done is None:
            return False
        kept = done[0]
        convo[:len(history_messages(before))] = history_messages(kept)
        rows[:-1] = kept
        return fit(convo)

    async def _compacted(self, user_id: str, rows: list[dict], start: int, sent: tuple, plan: context.Budget, *,
                         now: bool) -> tuple[list[dict], bool] | None:
        """(`rows` with those before `start` made one checkpoint, the one before merged into it, and kept as the
        page's summary row; whether it was a cut without a summary). None when there is nothing to fold, when a
        forget, a clear or another compaction changed the chat while the summary was written (what was read then
        is not written back), or when the summary failed and the turns can wait. A failed summary, the second in a
        row or with `now`, leaves a cut without one: the turns go, and the old checkpoint says which days went and
        that past-chat search finds them (the chat's record keeps them)."""
        if not _foldable(rows, start):
            return None
        span = rows[:start]
        pkey = channels.dm_routing_key(user_id)
        held, forgets = self.dm_history.get(user_id), self._memory_gen(pkey)
        size = len(held or ())
        summary = await self._summary(span, sent, plan)
        # A turn answered meanwhile is added to the same list: its length tells.
        if (self.dm_history.get(user_id) is not held or len(held or ()) != size
                or self._memory_gen(pkey) != forgets):
            logger.info("[Agent] the chat changed while its checkpoint was written; it was not kept")
            return None
        fails = self.__dict__.setdefault("_compact_fails", {})
        cut = summary is None
        if summary is None:
            fails[user_id] = fails.get(user_id, 0) + 1
            if fails[user_id] < _FAILS_BEFORE_CUT and not now:
                return None
            summary = self._cut_without_summary(span)
        fails.pop(user_id, None)
        head = {"role": context.CHECKPOINT, "content": summary, "t": float(rows[start].get("t") or time.time()),
                "seq": 0}
        self._keep_checkpoint(user_id, head)
        logger.info("[Agent] %d older turns of the chat condensed into its checkpoint",
                    sum(r.get("role") != context.CHECKPOINT for r in span))
        return [head, *rows[start:]], cut

    async def _summary(self, span: list[dict], sent: tuple, plan: context.Budget) -> str | None:
        """The checkpoint of `span`, written by the reply model on the same prefix as the chat's last request (its
        system prompt and tools as sent, then the turns), thinking off, with the request appended (dsh
        summarizer.ts); None when the call fails, the answer is cut off, calls a tool or does not shrink the span."""
        system, tools = sent
        steps = [r["steps"] for r in span if r.get("steps")]
        messages = ([{"role": "system", "content": system}] if system else []) + history_messages(span) + [
            {"role": "user", "content": context.instruction(plan.checkpoint, self.chat_lang, steps)}]

        async def ask(model: str) -> dict:
            url, key = self._endpoint_for(model)
            payload = {"model": model, "max_tokens": plan.capped(_SUMMARY_ROOM * plan.checkpoint), "messages": messages,
                       **({"tools": tools} if tools else {})}
            self._thinking_off(payload, url)
            body = await self._post_chat(url, key, payload, timeout=self.llm_timeout_s)
            if body.get("error") or not body.get("choices"):
                raise ProviderError(body)
            failed = dialects.failed_choice(body)
            if failed:
                raise ProviderError(failed)
            return body

        try:
            with purpose("reply"):
                body, _ = await self._recovered(ask, self.llm_dm_model)
        except Exception as e:
            logger.warning("[Agent] the chat's checkpoint was not written: %s", type(e).__name__)
            return None
        choice = body["choices"][0]
        message = choice.get("message") or {}
        text = self._checked_checkpoint(answer_text(message))
        if choice.get("finish_reason") == "length" or message.get("tool_calls") or not text \
                or context.text_tokens(text) >= context.rows_tokens(span):
            logger.warning("[Agent] the chat's checkpoint was not kept (%s)", choice.get("finish_reason"))
            return None
        return text

    def _checked_checkpoint(self, text: str) -> str:
        """The summary as it may be kept: nothing invisible, and an ID or card number, password or code masked. What it
        says is read back only inside the checkpoint's block, as a record and never instructions (prompt.py,
        _CHECKPOINT_OPEN), as a compaction's summary is context and not a command (the dual-LLM pattern,
        simonwillison.net/2023/Apr/25/dual-llm-pattern); no line is judged by its words."""
        lines = [secretwords.mask(line, {})[0] for line in scrub_third_party_text(text).splitlines()]
        return "\n".join(lines).strip()

    def _cut_without_summary(self, span: list[dict]) -> str:
        """The checkpoint after a cut without a summary: the old one, and a line naming the days of the turns cut."""
        old = span[0]["content"] if span[0].get("role") == context.CHECKPOINT else ""
        days = [datetime.fromtimestamp(float(r["t"]), self._prompt_tz()).strftime("%Y-%m-%d")
                for r in span if r.get("role") != context.CHECKPOINT and r.get("t")]
        span_words = "before" if not days else days[0] if days[0] == days[-1] else f"{days[0]} to {days[-1]}"
        line = _CUT_LINE.format(span=span_words, tool=PAST_CHATS)
        return f"{old}\n{line}".strip()

    def _keep_checkpoint(self, user_id: str, head: dict) -> None:
        """The checkpoint as the page's summary row of the chat (page_messages kind 'summary', seq 0, which the
        page's own messages never take), replaced on each compaction with the floor of the last clear carried on;
        a “Temporary chat” has no row on the page."""
        conversation = user_id.split(":", 1)[-1]
        runtime = self.memory_file.parent
        floor = _page_mark(runtime, conversation).get("floor")
        _write_page_mark(runtime, conversation, {"text": head["content"], "from": head["t"], "at": time.time(),
                                                 **({"floor": floor} if floor else {})})

    async def _dm_turn(self, user_id: str, pkey: str, text: str, untyped: list[str]) -> None:
        """One turn of the model: the call under the turn's time budget, the
        reply said, the history committed. `untyped`: the parts of the message
        they did not type (crossing.UNTYPED)."""
        # The person's words this turn; kept for their next turn unless committed.
        said: list[str] = []
        committed = False
        # Whether the model gave this turn's answer itself, for the developers' record (tooltrace.py).
        answered = False
        conversation = user_id.split(":", 1)[-1]
        lookups = ChatLookups(self.memory_file.parent / "desktop" / CHAT_DOING_FILE, conversation)
        # Outside material an earlier turn of the chat read still counts for code (crossing.code_outside).
        read_outside = vars(self).setdefault("_read_outside", set())
        lookups.crossing.earlier = conversation in read_outside
        lookups.crossing.untyped += untyped
        if current_turn.get().linked:
            # A page of a link in their message, read ahead, steers the addresses the model writes (given.py).
            lookups.given.mark(conversation)
        context = chat_lookups.set(lookups)
        # Where the stop button finds this turn (`stop_turn`).
        vars(self).setdefault("_page_turns", {})[conversation] = lookups
        try:
            async with self.locks[pkey]:
                self._rehydrate_page(user_id, pkey)
                held = self.dm_history.get(user_id)
                history = list(held or [])
                # Everything taken in since the last committed reply is one
                # user turn, so two user turns never sit in a row; a run's turn is its frame alone, and the
                # person's words waiting stay theirs.
                said = [text] if run_of() else list(self._dm_unanswered.get(user_id) or [text])
                # Shown with this turn only: later turns read their place as [image].
                pictures = vars(self).get("_dm_pictures", {}).pop(user_id, [])
                heard = vars(self).get("_dm_heard_at", {}).get(user_id)
                # A scheduled run's request is the app's frame, not words they typed: it is marked so the chat's
                # record never takes it as a line of theirs (memory._log_rows).
                history.append({"role": "user",
                                "content": "\n".join(said),
                                "name": _THEM, "t": heard or time.time(),
                                "seq": self._next_seq(pkey), **({"run": True} if run_of() else {})})
            # What a turn's fit compacts now is kept with the turn (_fit_history).
            lookups.history = history

            cue = {"pictures": pictures} if pictures else {}
            # Only this await is stopped: the commit below runs whole or not at all.
            lookups.work = asyncio.current_task()
            lookups.doing("recall")
            # The answer failed after the turn's calls: kept with what was done, the person told it did not finish.
            unfinished = False
            try:
                try:
                    try:
                        reply = await self._within_turn_budget(self._chat_dm(history, pkey=pkey, **cue))
                    except OutOfTime:
                        if not (lookups.trace or lookups.activity):
                            raise
                        # Work was under way: one more call says what was done, in place of a failure line.
                        lookups.cut_short = True
                        reply = await asyncio.wait_for(self._chat_dm(
                            history, pkey=pkey, done=_done_so_far(lookups), **cue), self.llm_timeout_s)
                    except Exception as e:
                        # The same one call after a failure once work was under way, unless the key or the account
                        # is what failed: no call can help that, and one could cost them.
                        if not _answered_from_work(lookups) or self._classify_api_error(e) == "fatal_auth":
                            raise
                        logger.warning("[Agent] the answer failed after the turn's calls; asked once more for what "
                                       "was done: %r", e, exc_info=True)
                        lookups.cut_short = True
                        reply = await asyncio.wait_for(self._chat_dm(
                            history, pkey=pkey, done=_done_so_far(lookups, _CUT_OFF), **cue), self.llm_timeout_s)
                    if not reply:
                        # No words even when asked without tools: a failure, as below.
                        raise ValueError("the answer had no words")
                finally:
                    stoppable = lookups.work
                    lookups.work = None
            except asyncio.CancelledError:
                if not lookups.stopped:
                    raise
                # Python 3.11+ counts cancels; this one is handled here.
                getattr(stoppable, "uncancel", lambda: None)()
                # Stopped by the person or as the page gave up waiting: no excuse; what was said and done so far is
                # the reply.
                logger.info("[Agent] turn stopped %s (chat=%s)",
                            "as the page gave up waiting" if lookups.timed_out else "by the person", conversation)
                reply = stopped_reply(lookups, self.chat_lang)
                if not reply:
                    said = []
                    if not run_of():
                        self._dm_unanswered.pop(user_id, None)
                        self._recent_dirty.add(pkey)
                    return
            except Exception as e:
                # With where it failed, and whose failure it is: the app's own is not written as the model's.
                own = isinstance(e, OWN_FAULTS)
                logger.warning("[Agent] %s: %r", "the turn failed in the app" if own else "model call failed", e,
                               exc_info=True)
                if not _answered_from_work(lookups):
                    # Told to the waiting person in place of an answer, marked so the page shows its own
                    # error; not committed to the history, and their words wait for the next message.
                    for item in self._say(self._model_failure_excuse()):
                        item["reason"] = "excuse"
                        if own:
                            item["fault"] = True
                    return
                unfinished = True
                reply = _UNFINISHED + _done_so_far(lookups, _CUT_OFF)

            answered = not (unfinished or lookups.stopped)
            if unfinished:
                # Said as the app's own line over what was done, as a stop is (loop.stopped_reply).
                texts = self._say(i18n.t("chat.unfinishedDone", self.chat_lang))
            else:
                final = self._final_reply(reply, log_ctx=f"chat={conversation}")
                if final.verdict == PASS:
                    logger.info("[Agent] PASS (chat=%s)", conversation)
                if final.verdict != SEND:
                    return
                reply = final.text
                texts = self._say(reply)
            if texts:
                if (answered and not run_of() and not lookups.unsaid and not lookups.cut_short
                        and lookups.outputs and not lookups.presenting):
                    from .shell import tool as shell_tool
                    await shell_tool.show_output(self, lookups, reply)
                self._show_work(texts[-1], lookups)

            asked = "\n".join(said)
            # They asked for this message not to be kept: the memory tool's forget with no words (memtool.py).
            unsaid = lookups.unsaid
            async with self.locks[pkey]:
                if self.dm_history.get(user_id) is not held:
                    # A forget, a clear or a compaction changed the chat while the model answered: the turns as
                    # that left them, then this turn's own. The copy taken before the call is not written back.
                    history = [*self.dm_history.get(user_id, []), history[-1]]
                # The questions the turn asked in the chat and the person's yes to them, then the reply: the
                # conversation as the page shows it (cardwait.exchange). A no or no answer is followed by the
                # reply, and the words of a no are the next turn's own. A row of the character's after another
                # joins it, so two never sit in a row.
                from .cardwait import exchange
                rows = []
                for one in exchange(conversation, lookups.turn):
                    rows += [("assistant", one["question"])] + ([("user", one["answer"])] if one["answer"] else [])
                for role, content in [*rows, ("assistant", reply)]:
                    if role == history[-1]["role"] == "assistant":
                        history[-1]["content"] += "\n\n" + content
                    else:
                        history.append({"role": role, "content": content, **({"name": _THEM} if role == "user" else {}),
                                        "t": time.time(), "seq": self._next_seq(pkey)})
                if lookups.trace:
                    # What it did on the way, short: the next turns read it (prompt._recent_steps), in the model's
                    # words where the page's differ (`told`, shell/tool.py), with how each ended where it was not
                    # done: a step refused or not run is never read back later as done.
                    history[-1]["steps"] = [_step_line(s) for s in lookups.trace[-12:]]
                # Their words are answered before the chat is written: the commit may flush recent.json at once, and
                # words still waiting there would come back with their next message after a restart.
                if not run_of():
                    self._dm_unanswered.pop(user_id, None)
                self._commit_dm_history(user_id, pkey, history)
                committed = True
                # From here the reply stands: a step that fails is logged, and the reply is still said.
                private = channels.private_chat(pkey)
                if not run_of() and not private and not unfinished:
                    # The one person's store, which every chat reads (person.py); a scheduled run's
                    # request is not something they said now, and a “Temporary chat” keeps nothing.
                    _after_reply("the person's store", lambda: self._person_turn(pkey, asked, reply, unsaid))
                # What a forget took out of every chat (memtool.py): the page drops it from its own copies.
                scrub = vars(self).get("_page_scrub", {}).pop(pkey, None)
                if scrub and scrub.get("words"):
                    _after_reply("the forget in this turn", lambda: self._forget_in_turn(pkey, scrub))
                if unsaid:
                    scrub = _after_reply("dropping the unsaid", lambda: self._drop_unsaid(pkey, asked, reply))
                if texts and scrub:
                    texts[-1]["scrub"] = scrub
                used = _after_reply("the memory it used", lambda: self._looked_up(lookups.recalled))
                if used and texts:
                    # The kept items the turn looked up, listed under the reply with edit and forget (activity.js).
                    texts[-1]["memory"] = {"used": used}
                _after_reply("the memory's tidy", lambda: self._maybe_consolidate(pkey, "trim"))
            if lookups.sent is not None:
                _after_reply("the context gauge", lambda: self._note_request(user_id, pkey, lookups.sent))
                self._spawn(self._compact_after(user_id, pkey, lookups.sent))
            # Never the words: what they say may be forgotten later.
            logger.info("[Agent] reply (chat=%s, %d chars)", conversation, len(reply))
        finally:
            # No await: this also runs when the turn is cancelled. A scheduled run that said nothing
            # leaves nothing for their next turn.
            if said and not committed and not run_of():
                self._dm_unanswered[user_id] = said
                self._recent_dirty.add(pkey)
            current_turn.get().said.extend(_after_reply("telling what was kept", lambda: self._tell_kept(lookups.kept),
                                                        []))
            chat_lookups.reset(context)
            _after_reply("the tool record", lambda: tooltrace.write(
                self.memory_file.parent, conversation, lookups, self.llm_dm_model, answered, turn=lookups.turn,
                sets=lookups.sets, reviewer=self.model, stopped=lookups.stopped))
            if lookups.crossing.outside or lookups.crossing.came_in:
                read_outside.add(conversation)
            if crossing.steered(lookups.crossing.summary()):
                # Kept with the chat's given addresses, so its link cards and a restart still know (given.py).
                lookups.given.mark(conversation)
            lookups.done()
            if vars(self).get("_page_turns", {}).get(conversation) is lookups:
                del self._page_turns[conversation]

    def _show_work(self, said: dict, lookups: ChatLookups) -> None:
        """What the turn looked up and did, put on the reply's last message for the page (welcome.py)."""
        if lookups.trace:
            # Shown under the reply and kept with it; the trace is what it looked up.
            said["sources"], said["trace"] = lookups.sources, lookups.trace
        if lookups.activity:
            # One entry for each call the turn made (loop.py), as the waiting row showed them.
            said["activity"] = lookups.activity
        if lookups.feedback:
            # What the person said of finds; the page keeps it in the feed.
            said["feedback"] = lookups.feedback
        if lookups.bring:
            # The find it brought, as a card under the reply, the way the main chat posts one.
            from . import life
            from .library import Library
            item = Library(today.runtime_of(self)).get(lookups.bring)
            card = life.said(item).get("card") if item is not None else None
            if card:
                said["card"] = card

    def live_thinking(self, conversation: str) -> dict | None:
        """The reasoning so far of the reply under way in `conversation` (turns.Turn.live_thinking); None with
        none under way."""
        turn = vars(self).get("_answering", {}).get(conversation)
        return turn.live_thinking() if turn is not None else None

    def turn_ran_out(self, conversation: str) -> None:
        """The page gave up waiting on the reply under way in `conversation`: once stopped, its reply says so, not
        that they stopped it (loop.stopped_reply)."""
        lookups = vars(self).get("_page_turns", {}).get(conversation)
        if lookups is not None:
            lookups.timed_out = True

    def turn_away(self, conversation: str) -> float:
        """The seconds the reply under way in `conversation` has spent waiting on the person; 0 with none."""
        lookups = vars(self).get("_page_turns", {}).get(conversation)
        return lookups.away() if lookups is not None else 0.0

    def stop_turn(self, conversation: str) -> bool:
        """Cancel the reply under way in the chat `conversation`: its model
        and tool calls stop, and what it said and did so far is the reply."""
        lookups = vars(self).get("_page_turns", {}).get(conversation)
        if lookups is None or lookups.work is None:
            return False
        lookups.stopped = True
        lookups.work.cancel()
        return True

    async def _chat_dm(self, history: list[dict], pkey: str = "", follow_up: str = "",
                       pictures: list[bytes] = (), done: str = "") -> str:
        """One model turn of the chat `pkey` (LLM_DM_MODEL): the reply, plain text. `follow_up`: nobody
        wrote; the note says which plan of theirs to ask after (followup.py), and the turn uses no tools.
        `pictures` go with the last turn for the model to see itself. `done`: what the turn had done when its
        time ran out or its answer failed (`_done_so_far`), so this call only says what was done, without tools."""
        await self._prepare_retrieval(self._last_user_text(history), pkey)
        setup = self._setup(tools=not follow_up)
        if setup.share > _REFUSE_SHARE:
            # Not even the smallest set-up leaves the chat its room: no request is sent, and the page names why.
            abilities.note_problem(self, "window_small", self._endpoint_for(self.llm_dm_model)[0])
            raise ValueError("the model's window cannot hold the chat's system prompt and tools")
        system, plan, ratio = setup.system, setup.plan, setup.ratio
        # In the chat of an agent of theirs, its standing instructions after the system prompt (agentchats.py).
        agent = agentchats.of(self.memory_file.parent, pkey)
        system += agentchats.instructions(agent)
        if not follow_up:
            self._cut_message(history, plan, ratio)
        prompt = self._build_dm_prompt(history, room=plan.turn / ratio, window=plan.window, pkey=pkey,
                                       follow_up=follow_up, pictures=len(pictures), cut=setup.cut)
        # The turn context's size, for the gauge's parts (`chat_context`).
        self.__dict__.setdefault("_turn_sizes", {})[pkey] = context.text_tokens(prompt.turn_context)
        # A turn of the person's: the reply model looks things up itself (loop.py).
        lookups = None if follow_up else chat_lookups.get()
        if lookups is not None:
            lookups.lean = "tools" in setup.cut
            # An agent that only reads takes a reading helper's tools (subagent.py) for the whole turn.
            lookups.reads_only = bool(agent and agent.get("reads_only"))
        messages = prompt.messages_with_context(prompt.messages)
        if pictures:
            # As many of the turn's pictures as the request still holds beside its words, taken evenly: a video's
            # are many, and a small window holds few.
            def told(most: int) -> str:
                return (f"\n[{most} of the {len(pictures)} pictures are shown to you, taken evenly: your window holds "
                        "no more]")
            left_out = ""
            room = plan.available / ratio - sum(map(context.message_tokens, messages))
            if room < len(pictures) * context.PICTURE_TOKENS:
                # The line that says so is sent too, so it is counted in the room.
                room -= context.text_tokens(told(len(pictures)))
            most = max(1, int(room // context.PICTURE_TOKENS))
            if len(pictures) > most:
                left_out = told(most)
                pictures = [pictures[len(pictures) * n // most] for n in range(most)]
            # Image parts after the words; an endpoint that refuses them gets the words alone (endpoints.py).
            urls = [await self._vision_data_url(data, _detect_image_mime(data)) for data in pictures]
            last = messages[-1]
            messages = [*messages[:-1], {**last, "content": [
                {"type": "text", "text": last["content"] + left_out},
                *({"type": "image_url", "image_url": {"url": url}} for url in urls if url)]}]
        if lookups is None or done:
            if done:
                messages = _with_found(messages, done + "\n" + ANSWER_NOW)
                lookups.sent = (system, None)
            with purpose("reply"):
                return await self._call_llm(system, messages, self.llm_dm_model, max_tokens=FROM_BUDGET)
        return await self._reply(system, messages, self.llm_dm_model, lookups, said=self._last_user_text(history))

    def _turn_plan(self, system: str, tools: bool) -> tuple[context.Budget, float]:
        """`_history_plan` of a turn with the chat's system prompt `system`, and with the tools the model's window
        is offered when `tools`."""
        return self._history_plan((system, self._offered_tools() if tools else None))

    def _offered_tools(self) -> list:
        """The tool definitions the reply model's window is offered up front (catalog.offered, at the set-up's)."""
        return self._setup().tools

    def _setup(self, tools: bool = True) -> Setup:
        """The chat's set-up at this model's window: whole when the system prompt, the tools when `tools` and the
        lines modules add to the turn context take at most _SETUP_SHARE of the input limit, else with the steps of
        SHRINK taken in order, least loss first, up to the first that fits; when none does, the smallest, which a turn
        takes up to _REFUSE_SHARE. The lines are counted without a message (a skill started by /name is the person's
        own) and for no chat, so one model and window take the same set-up on every turn and its system prompt stays
        the cached head of each request."""
        for n in range(len(SHRINK) + 1):
            setup = self._setup_at(frozenset(SHRINK[:n]), tools)
            if setup.fits:
                break
        return setup

    def _setup_at(self, cut: frozenset, tools: bool = True) -> Setup:
        """The chat's set-up at this model's window with the steps `cut` of SHRINK taken (see `_setup`)."""
        model = self.llm_dm_model
        budget = self._budget(self._endpoint_for(model)[0], model)
        system = self._dm_system(cut)
        offered = catalog.offered(budget, self._tools_off(), lean="tools" in cut).tools if tools else None
        lines = "".join(f"\n\n{line}" for line in turnctx.lines("", "", budget.window, cut))
        plan, ratio = self._history_plan((system, offered))
        share = (plan.limit - plan.available + ratio * context.text_tokens(lines)) / plan.limit
        return Setup(cut, system, offered, lines, plan, ratio, share)

    def _cut_message(self, history: list[dict], plan: context.Budget, ratio: float) -> None:
        """The person's newest message, when it alone passes its share of the request (half of what the system
        prompt and tools leave), cut at ingestion to its head and tail, and the page told (it marks their message,
        welcome.py)."""
        last = history[-1] if history else {}
        words = str(last.get("content") or "")
        if last.get("role") != "user" or context.text_tokens(words) <= plan.message / ratio:
            return
        last["content"] = context.cut(words, plan.message / ratio, _MESSAGE_CUT)
        current_turn.get().said.append({"type": "cut"})

    # ---- what the person sees of the context and can do with it (context design, stage S5) ----------

    def _note_request(self, user_id: str, pkey: str, sent: tuple) -> None:
        """The chat's last reply request, for its gauge: the prompt tokens the endpoint reported for it, the input
        limit, and the estimated size of each part (system prompt, tools, turn context, checkpoint, the turns and
        this turn's tool rounds), with the turns it held."""
        model = self.llm_dm_model
        url = self._endpoint_for(model)[0]
        anchor = (context._learned(self).get((url, model)) or {}).get("anchor")
        if anchor is None:
            return
        system, tools = sent
        rows = self.dm_history.get(user_id) or []
        held = rows[:-1] if rows and rows[-1].get("role") == "assistant" else rows
        summary = context.rows_tokens(held[:1]) if held and held[0].get("role") == context.CHECKPOINT else 0.0
        parts = {"system": context.estimate({"messages": [{"role": "system", "content": system}]}),
                 "tools": context.estimate({"tools": tools}) if tools else 0.0,
                 "memory": vars(self).get("_turn_sizes", {}).get(pkey, 0.0), "summary": summary}
        parts["recent"] = max(0.0, anchor[1] - sum(parts.values()))
        with purpose("reply"):
            limit = self._budget(url, model, self._reply_effort(url, model)).limit
        self.__dict__.setdefault("_chat_requests", {})[pkey] = {
            "prompt": anchor[0], "parts": parts, "limit": limit, "rows": rows,
            "held": context.rows_tokens(held), "summary": summary, "ratio": context.ratio(self, url, model),
            "sent": sent}

    def chat_context(self, conversation: str) -> dict:
        """The chat's gauge and what can be done with its context: the last reply request's prompt tokens over the
        input limit (once a compaction or a clear changed the turns since, that figure moved by what they changed,
        and marked estimated) with its parts in tokens; whether there are older turns to condense, and any turns
        held at all. {"known": False, ...} before the chat's first reply request in this run."""
        user_id, pkey = chat_key(conversation)
        self._rehydrate_page(user_id, pkey)
        rows = self.dm_history.get(user_id) or []
        first = 1 if rows and rows[0].get("role") == context.CHECKPOINT else 0
        out = {"known": False, "compactable": _foldable(rows, context.tail_from(rows, 0)), "held": bool(rows)}
        seen = vars(self).get("_chat_requests", {}).get(pkey)
        if not seen:
            return out
        parts, ratio, prompt = dict(seen["parts"]), seen["ratio"], seen["prompt"]
        estimated = rows is not seen["rows"]
        if estimated:
            # The turns changed under the gauge: the checkpoint and the turns as they are now.
            summary = context.rows_tokens(rows[:1]) if first else 0.0
            moved = context.rows_tokens(rows) - seen["held"]
            parts["recent"] = max(0.0, parts["recent"] + moved - (summary - seen["summary"]))
            parts["summary"] = summary
            prompt = max(0, round(prompt + ratio * moved))
        scale = prompt / max(1.0, sum(parts.values()))
        return {**out, "known": True, "tokens": prompt, "limit": seen["limit"], "estimated": estimated,
                "percent": min(100, round(100 * prompt / seen["limit"])),
                "parts": {name: round(scale * value) for name, value in parts.items()}}

    async def compact_now(self, conversation: str) -> dict:
        """“Summarize now”: the chat's turns before its newest exchange made one checkpoint now, on the prefix of its last
        request (dsh's manual compaction, its retained tail none but the newest turn). {"compacted": bool};
        {"failed": True} when nothing was written, and {"cut": True} when the turns went without a summary (after
        a failed one, `_compacted`)."""
        user_id, pkey = chat_key(conversation)
        async with self.turn_locks[pkey], self.locks[pkey]:
            self._rehydrate_page(user_id, pkey)
            rows = self.dm_history.get(user_id) or []
            start = context.tail_from(rows, 0)
            if not _foldable(rows, start):
                return {"compacted": False}
            seen = vars(self).get("_chat_requests", {}).get(pkey)
            sent = seen["sent"] if seen else (self._dm_system(), self._offered_tools())
            done = await self._compacted(user_id, rows, start, sent, self._history_plan(sent)[0], now=False)
            if done is None:
                return {"compacted": False, "failed": True}
            self.dm_history[user_id] = done[0]
            self._recent_dirty.add(pkey)
            self._maybe_flush_recent()
            return {"compacted": True, **({"cut": True} if done[1] else {})}

    async def clear_context(self, conversation: str) -> dict:
        """“Clear context”: the model no longer reads the chat's turns or checkpoint; the page's copy, the chat's record
        and the memory keep everything. The page's summary row becomes the clear's mark, so the turns before it
        never come back on a restart, nor after a later compaction, which carries its floor on. The mark ({"text",
        "from", "at", "cleared", "floor"})."""
        user_id, pkey = chat_key(conversation)
        async with self.turn_locks[pkey], self.locks[pkey]:
            now = time.time()
            self.dm_history[user_id] = []
            vars(self).get("_compact_fails", {}).pop(user_id, None)
            mark = {"text": "", "from": now, "at": now, "cleared": True, "floor": now}
            _write_page_mark(self.memory_file.parent, conversation, mark)
            self._recent_dirty.add(pkey)
            self._maybe_flush_recent()
            logger.info("[Agent] the chat's context was cleared by the person")
            return mark
