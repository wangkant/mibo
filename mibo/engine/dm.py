"""The chat with the one person: their message read, a turn of the model, and
what the character says. The checkpoint of its older turns is compaction.py's."""
from __future__ import annotations

import asyncio
import contextvars
import logging
import re
import time
from dataclasses import dataclass

from mibo import guards
from mibo.engine import agentchats, catalog, kepthelpers, mcp_offer, places, schedule_tool
from mibo.engine.compaction import PLAN, foldable, page_pasted, page_turns
from mibo.engine.decision import PASS, SEND, final_reply
from mibo.engine.loop import ChatLookups, stopped_reply, words_so_far, worked
from mibo.engine.messages import UNTYPED_PARTS, turn_pictures
from mibo.engine.prompt import SHRINK, DMPrompt, history_messages, open_plan
from mibo.feed import life, suggest, today
from mibo.feed.today import READS_OPEN
from mibo.model import abilities, context, turnctx
from mibo.model.llm import FROM_BUDGET, NoReply, classify_error, purpose
from mibo.model.turns import (
    RUN_S,
    OutOfTime,
    Turn,
    chat_lookups,
    current_turn,
    failure_excuse,
    in_scope,
    run_of,
    within_turn_budget,
)
from mibo.recall import tooltrace, worknotes
from mibo.safety import cardwait, crossing, earlier, given
from mibo.shell import instructions
from mibo.shell import tool as shell_tool
from mibo.store.library import Library
from mibo.store.storage import disk_full
from mibo.text import channels, i18n, secretwords
from mibo.text.channels import chat_key
from mibo.text.textproc import TextProcessing, detect_image_mime, strip_web_desc, web_desc, without_unseen

logger = logging.getLogger("agent")

# A turn that failed by a fault of the app's own, not the model's or the network's: the classes Python raises for
# an error in the program itself (docs.python.org/3/library/exceptions.html: LookupError, TypeError,
# AttributeError, NameError, AssertionError). The page then says so (workspace.chat_failure), where it used to
# send the person to their key, their balance and their network.
OWN_FAULTS = (LookupError, TypeError, AttributeError, NameError, AssertionError)

# The name the person's turns are kept under; the prompt calls them by the name they gave (ADMIN_NAME).
_THEM = "you"
# The person's newest message past its share, cut at ingestion (context design: the person's newest message).
_MESSAGE_CUT = "\n\n[... {n} characters of this message left out: it is longer than the model can read ...]\n\n"
# The set-up (the system prompt, the tool definitions and the lines modules add to the turn context, none of which
# is held to a share of its own) may take this share of the input limit at most: past it the set-up is made smaller
# (prompt.SHRINK).
_SETUP_SHARE = 0.6
# Past this share at its smallest, the model's window cannot hold the chat's basic setup and the turn is refused
# (context design: the window-too-small sentence). [own choice] A fifth of the input limit is left to the chat itself
# (their message, the turn context, the newest turns), and a model whose learned tokens per estimated one rise up to
# about 1.5 still gets a greeting through at an 8K window.
_REFUSE_SHARE = 0.8
# [own choice] The tokens of a page a run reads, for what a task is likely to use (`run_tokens`).
_PAGE_READ = 3000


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


# The steps whose line names what a page, a tab or a server called itself, not only what the model asked for.
_TITLED = ("read ", "pick ", "look ", "operate ", "browser ", "mcp")
# What a tool is doing in the page's chat, which the page process reads (app/welcome.py).
CHAT_DOING_FILE = "chat-doing.json"


# What the one last call of a turn with work under way is told ended it.
_CUT_OFF = "an error cut off your work on this message"
_RAN_OUT = "the time for this message ran out while you were working"
_CLOSED = "the app closed in the middle of your work on this message"
# What the model is told of a reply they stopped, or the page gave up on, while it was being written.
_STOPPED_THERE = "\n\n[Note from the app, not from them] This reply was stopped here, before it was finished."
# And of one still cut off at its length limit once it was gone on from (loop._Rounds.taken).
_CUT_THERE = "\n\n[Note from the app, not from them] This reply was cut off here at the length limit, before it was finished."
# A turn whose answer failed after its calls is kept with what was done, so its words do not come back with the next
# message and its calls are not asked for again: the reply row the next turns read, the app's words, not the model's.
_UNFINISHED = ("[Note from the app, not from them] Your reply to this message could not be finished; they were told "
               "so and shown what was done. ")


def _steps_and_calls(trace: list[dict], activity: list[dict]) -> tuple[list[str], list[str]]:
    """What a turn did, as the model reads it: the steps in its trace and each call it made, a call that may have acted
    told as of unknown outcome."""
    return ([f"{step['tool']} {step.get('told') or step['what']}".strip() for step in trace],
            [f"{entry.get('sent') or entry['line']} ({'outcome unknown' if entry.get('unknown') else entry['status']})"
             for entry in activity])


def _done(steps: list[str], calls: list[str], why: str, kept: bool = False) -> str:
    """What a turn had done when `why` ended it before its answer (`_steps_and_calls`); `kept`: its calls' results are
    kept with it whole (`_kept_rounds`)."""
    # Results not kept with the turn are said to be gone, so the next answer does not speak as if it held them.
    return (f"({why}; steps taken: {'; '.join(steps) or 'none finished'}"
            + (f"; calls made: {'; '.join(calls)}" + ("" if kept else "; their results are not with you now")
               if calls else "") + ")")


def _done_so_far(lookups: ChatLookups) -> str:
    steps, calls = _steps_and_calls(lookups.trace, lookups.activity)
    rounds, cut = _kept_rounds(lookups.requests)
    return _done(steps, [*calls, *([f"{lookups.begun} (outcome unknown)"] if lookups.begun else [])], _CUT_OFF,
                 kept=bool(rounds) and not cut)


def _kept_rounds(requests) -> tuple[list[dict], bool]:
    """The turn's calls and their results as later turns read them (prompt.history_messages), recorded as Codex's
    record_items does (context_manager/history.rs): each round's call message as it was sent, its reasoning with it
    (Kimi and DeepSeek refuse a call message of a thinking turn without it; dialects.prepare sends each host's own), and
    each result as the turn last sent it, cut to the budget's kept size; pictures and the app's notes between rounds
    left out. Newest first within the verbatim tail a compaction keeps, so one turn never outgrows it. Whether older
    rounds went. None of a scheduled run's: what it read, nobody watched, and a check's material stays out of the chat's
    requests."""
    if requests is None or run_of():
        return [], False
    convo, fit = requests.convo, requests.fit
    start = next((n + 1 for n, m in enumerate(convo) if m is requests.anchor), len(convo))
    rounds: list[list[dict]] = []
    for m in convo[start:]:
        if m.get("tool_calls"):
            rounds.append([{**m, "tool_calls": [{**c, "function": dict(c["function"])} for c in m["tool_calls"]]}])
        elif m.get("role") == "tool" and rounds:
            mark = fit._mark(m) if id(m) in fit.kept else context.KEPT_MARK
            rounds[-1].append({"role": "tool", "tool_call_id": m["tool_call_id"],
                               "content": context.cut(str(m["content"]), fit.plan.kept / fit.ratio, mark)})
    room, kept = fit.plan.tail / fit.ratio, []
    for one in reversed(rounds):
        room -= sum(map(context.message_tokens, one))
        if room < 0:
            break
        kept = one + kept
    return kept, len(kept) < sum(map(len, rounds))


def _answered_from_work(lookups: ChatLookups) -> bool:
    """Whether a failed answer is made up from what the turn did (one more call, else the turn kept with it): a turn
    of the person's that made calls. A scheduled run's failure stays the excuse, which its Board runs again later
    unless the run acted (panels/schedule.py)."""
    return worked(lookups) and not run_of()


def _step_line(step: dict) -> str:
    """One step of a turn as later turns read it: the tool and what it did, then how it ended where that was not
    done (its status: refused, not passed, declined, stopped, an error) or a command's exit code where it was not 0."""
    status, code = step.get("status"), str(step.get("code") or "0")
    end = (f" [not done: {status}]" if status and status not in ("done", "ok", "seen", "shown")
           else f" [exit code {code}]" if code != "0" else "")
    return f"{step['tool']} {step.get('told') or step.get('what') or ''}".strip()[:160 - len(end)] + end


def _step_lines(trace: list[dict]) -> list[str]:
    """What a turn did on the way, short: the next turns read it (prompt._recent_steps), in the model's words where the
    page's differ (`told`, shell/tool.py), with how each ended where it was not done: a step refused or not run is never
    read back later as done."""
    earlier, latest = trace[:-12], trace[-12:]
    # What takes the turn's changes back is kept however many steps came after the first change.
    return [_step_line(step) for step in [*(s for s in earlier if s["tool"] == "changes"), *latest]]


def _carry_read(lookups: ChatLookups, rows: list[dict]) -> None:
    """What the rounds kept with earlier replies read, carried into this turn, whose request holds them: a command
    taken from them is verbatim material, the outside material among them an earlier turn's, which steers code, an
    address and a memory write, and the private material among them this turn's for a send (safety/crossing.py), after
    a restart too."""
    for row in rows:
        if row.get("rounds") and row.get("read"):
            lookups.crossing.carry(row["read"], [str(m["content"]) for m in row["rounds"] if m.get("role") == "tool"],
                                   row.get("private"))


def _after_reply(what: str, step, none=None):
    """One step of what follows a committed reply (the person's store, the memory, the gauge): its failure is
    logged with its traceback and the reply still stands, as it was said and kept."""
    try:
        return step()
    except Exception:
        logger.warning("[Agent] after the reply, %s failed", what, exc_info=True)
        return none


class DirectMessages:
    async def answer(self, conversation: str, parts: list[dict], *, choices=(),
                     run: dict | None = None) -> list[dict]:
        """One message of the person's in `conversation` (or a scheduled `run`) answered by a turn; returns what the
        character says, a line said because the model did not answer carrying "reason": "excuse"."""
        user_id, pkey = chat_key(conversation)
        turn = Turn(choices, run)
        token = current_turn.set(turn)
        try:
            # One turn of a chat at a time; the follow-up of a plan waits its turn too.
            async with self.turn_locks[pkey]:
                # The turn being answered in each chat, for the reasoning the page shows as it comes.
                answering = self._answering
                answering[conversation] = turn
                try:
                    await self._answer(user_id, pkey, parts)
                finally:
                    del answering[conversation]
        finally:
            current_turn.reset(token)
        texts = [item for item in turn.said if item.get("type") == "text"]
        if turn.thinking and texts:
            texts[-1]["thinking"] = {**turn.thinking, "text": suggest.parted(turn.thinking["text"]).words}
        if run and run.get("spent"):
            # A run's model use, for its record on the page (panels/schedule.py).
            turn.said.append({"type": "spent", "spent": run["spent"]})
        if run and run.get("check"):
            # What a check found (schedule_tool.CHECK), for the next one.
            turn.said.append({"type": "check", **run["check"]})
        return turn.said

    async def _answer(self, user_id: str, pkey: str, parts: list[dict]) -> None:
        # A reply model that is shown pictures gets theirs itself; a vision model reads them
        # out whole for one that is not.
        pictures = [] if self.shows_pictures() else None
        shown = turn_pictures.set(pictures)
        try:
            text = await self._read_message(parts)
        finally:
            turn_pictures.reset(shown)
        if not text:
            return
        # Without what was fetched or attached: what they typed.
        typed = strip_web_desc(text)
        self.last_dm_activity_at[user_id] = time.time()
        self._wake(pkey)
        self._dm_heard_at[user_id] = time.time()
        self._recent_dirty.add(pkey)
        # Kept until a reply to them is committed: a turn that failed leaves its words for the next. Never a scheduled
        # run's frame: a PASS or a failed run would leave it there for their next message to take as theirs.
        if not run_of():
            waiting = self._dm_unanswered.setdefault(user_id, [])
            if any(part.get("again") for part in parts):
                # “Send again” (workspace.chat `retry`): these words take the place of their copy still waiting, so the
                # model reads them once. Told apart by what they typed: what was read of a link or a picture may
                # come out differently the second time.
                waiting[:] = [words for words in waiting if strip_web_desc(words) != typed]
            waiting.append(text)
            if any(part.get("assigned") for part in parts):
                self._dm_assigned.setdefault(user_id, []).append(text)
        if any(part.get("type") in ("picture", "video") for part in parts) and not self.reading.vision_configured():
            abilities.needed(self.models, self.models.endpoint_for(self.llm_dm_model)[0], self.llm_dm_model, "pictures")
        if pictures:
            self._dm_pictures.setdefault(user_id, []).extend(pictures)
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
        self._dm_heard_at.pop(user_id, None)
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
        done = self._page_rehydrated
        if pkey in done:
            return
        done.add(pkey)
        turns = page_turns(self.memory_file.parent, user_id.split(":", 1)[-1])
        head = turns[:1] if turns and turns[0]["role"] == context.CHECKPOINT else []
        rest = turns[len(head):]
        model = self.llm_dm_model
        url = self.models.endpoint_for(model)[0]
        rest = rest[context.tail_from(rest, self.models.budget(url, model).history / context.ratio(self.models, url, model)):]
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
        url = self.models.endpoint_for(model)[0]
        ratio = context.ratio(self.models, url, model)
        system, tools = sent
        fixed = round(ratio * context.estimate({"messages": [{"role": "system", "content": system}],
                                                "tools": tools}))
        with purpose("reply"):
            return self.models.budget(url, model, self.models.reply_effort(url, model), fixed), ratio

    async def _compact_after(self, user_id: str, pkey: str, sent: tuple) -> None:
        """After a committed reply: once the checkpoint and the verbatim turns pass the history's share, the older
        turns become one checkpoint, the newest whole turns up to half the share kept as they are. The chat's lock is
        held to read the turns and not while the summary is written, so a message sent meanwhile is answered and its
        turn stays after the checkpoint. One summary of a chat at a time."""
        if pkey in self._compacting:
            return
        under_way = self._compacting[pkey] = asyncio.get_running_loop().create_future()
        done = {}
        try:
            done = await self._compact(user_id, pkey, sent)
        finally:
            del self._compacting[pkey]
            under_way.set_result(done)

    async def _compact(self, user_id: str, pkey: str, sent: tuple) -> dict:
        """What `compact_now` answers of it, {} when nothing was condensed."""
        async with self.locks[pkey]:
            rows = self.dm_history.get(user_id)
            if not rows:
                return {}
            plan, ratio = self._history_plan(sent)
            held = ratio * context.rows_tokens(rows)
            if held <= plan.history:
                return {}
            # The next request with this history and a full turn context would pass the ceiling T.
            over = plan.limit - plan.available + held + plan.turn > plan.ceiling
            start = context.tail_from(rows, plan.tail / ratio)
        done = await self._compacted(user_id, rows, start, sent, plan, now=over, grown=True)
        # Nothing was awaited since `_compacted` read the chat.
        return {} if done is None else self._condensed(user_id, pkey, done)

    def _condensed(self, user_id: str, pkey: str, done: tuple[list[dict], bool]) -> dict:
        self.dm_history[user_id] = done[0]
        self._recent_dirty.add(pkey)
        self._maybe_flush_recent()
        return {"compacted": True, **({"cut": True} if done[1] else {})}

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
                         now: bool, grown: bool = False) -> tuple[list[dict], bool] | None:
        """(`rows` with those before `start` made one checkpoint, the one before merged into it, and kept as the
        page's summary row; whether it was a cut without a summary, `Compaction.checkpoint`). None when there is
        nothing to fold, when a forget, a clear or another compaction changed the chat while the summary was written
        (what was read then is not written back), or when the summary failed and the turns can wait. `grown`: `rows`
        are the chat's own, and the turns added to them meanwhile follow the checkpoint too."""
        if not foldable(rows, start):
            return None
        span = rows[:start]
        pkey = channels.dm_routing_key(user_id)
        held, forgets = self.dm_history.get(user_id), self._memory_gen(pkey)
        size = len(held or ())
        # The person's limits of the span are summed up beside it by the review model, with a page (earlier.py).
        ask = self.review_ask() if self.review_ask is not None else None
        pasted = page_pasted(self.memory_file.parent, user_id.split(":", 1)[-1]) if ask is not None else []
        summary, limits = await asyncio.gather(
            self.compaction.summary(span, sent, plan, self.llm_dm_model, self.chat_lang, self._prompt_tz()),
            earlier.carried(ask, span, pasted) if ask is not None else asyncio.sleep(0, {}))
        after = self.dm_history.get(user_id)
        # Each reply commits a new list of the same rows, so what the summary read is still there when they are.
        same = (len(after or ()) >= len(rows) and all(a is b for a, b in zip(after, rows[:start + 1])) if grown
                else after is held and len(held or ()) == size)
        if not same or self._memory_gen(pkey) != forgets:
            logger.info("[Agent] the chat changed while its checkpoint was written; it was not kept")
            return None
        # An unfinished plan of the span goes on in the checkpoint, as Claude Code's task list lasts through compactions.
        plan = open_plan(span)
        head = self.compaction.checkpoint(user_id, span, rows[start], summary, now=now, tz=self._prompt_tz(),
                                          limits={**limits, **({PLAN: plan} if plan else {})})
        if head is None:
            return None
        return [head, *(after if grown else rows)[start:]], summary is None

    # ---- one turn of the model ------------------------------------------------------------------------

    async def _dm_turn(self, user_id: str, pkey: str, text: str, untyped: list[str]) -> None:
        """One turn of the model: the call under the turn's time budget, the
        reply said, the history committed. `untyped`: the parts of the message
        they did not type (crossing.UNTYPED)."""
        # The person's words this turn; kept for their next turn unless committed.
        said: list[str] = []
        committed = False
        # Whether the model gave this turn's answer itself, for the developers' record (recall/tooltrace.py).
        answered = False
        conversation = user_id.split(":", 1)[-1]
        lookups = self._turn_lookups(conversation, untyped)
        token = chat_lookups.set(lookups)
        # A saved agent's own chat keeps to its connectors and skills.
        scoped = in_scope.set(kepthelpers.scope(agentchats.of(self.memory_file.parent, pkey)))
        self._next.pop(conversation, None)
        # Where the stop button finds this turn (`stop_turn`).
        self._page_turns[conversation] = lookups
        try:
            async with self.locks[pkey]:
                held, history, said, pictures = self._turn_rows(user_id, pkey, text)
            # An earlier reply's unfinished plan goes on with this turn until it changes it.
            lookups.plan = open_plan(history)
            if self.keep_work is not None:
                asked = history[-1]
                lookups.keep = lambda: self.keep_work(conversation, self._work_so_far(lookups, asked))
            # What a turn's fit compacts now is kept with the turn (_fit_history). A check of a scheduled task is told all it
            # needs: the chat before it is not sent, so it costs the same in a long one, and stands beside no page.
            shown = lookups.history = history[-1:] if schedule_tool.checks() else history
            _carry_read(lookups, shown)

            cue = {"pictures": pictures} if pictures else {}
            # Only this await is stopped: the commit below runs whole or not at all.
            lookups.work = asyncio.current_task()
            lookups.doing("recall")
            # What ended the answer after the turn's calls: kept with what was done, the person told it did not finish,
            # and why.
            failed = None
            # Stopped part way through its answer: the words the page showed are the reply.
            halfway = ""
            try:
                try:
                    reply = await self._turn_reply(shown, pkey, cue, lookups)
                finally:
                    stoppable = lookups.work
                    lookups.work = None
            except asyncio.CancelledError:
                if not lookups.stopped:
                    raise
                # Python 3.11+ counts cancels; this one is handled here.
                getattr(stoppable, "uncancel", lambda: None)()
                halfway = self._said_so_far(current_turn.get(), lookups)
                reply = self._stopped(lookups, conversation, halfway)
                if not reply:
                    said = []
                    if not run_of():
                        self._dm_unanswered.pop(user_id, None)
                        self._dm_assigned.pop(user_id, None)
                        self._recent_dirty.add(pkey)
                    return
            except Exception as e:
                failed = self._excused(e, lookups)
                if failed is None:
                    return
                reply = _UNFINISHED + _done_so_far(lookups)

            unfinished = failed is not None
            answered = not (unfinished or lookups.stopped)
            spoken = await self._speak(reply, lookups, conversation, unfinished=unfinished, answered=answered)
            if spoken is None:
                return
            reply, texts = spoken
            if halfway:
                # The page marks the words, and the model's copy tells it.
                texts[-1]["stopped"] = True
                reply += _STOPPED_THERE
            elif unfinished:
                texts[-1]["failure"] = failed
            elif answered and current_turn.get().short:
                texts[-1]["short"] = True
                reply += _CUT_THERE

            asked = "\n".join(said)
            # They asked for this message not to be kept: the memory tool's forget with no words (recall/memtool.py).
            unsaid = lookups.unsaid
            async with self.locks[pkey]:
                history = self._turn_history(user_id, pkey, held, history, reply, lookups)
                # Their words are answered before the chat is written: the commit may flush recent.json at once, and
                # words still waiting there would come back with their next message after a restart.
                if not run_of():
                    self._dm_unanswered.pop(user_id, None)
                    self._dm_assigned.pop(user_id, None)
                self._commit_dm_history(user_id, pkey, history)
                committed = True
                self._after_commit(pkey, asked, reply, unsaid, texts, lookups, unfinished=unfinished)
                if answered and lookups.next_asked and lookups.next and not unsaid:
                    _after_reply("the next message", lambda: self._keep_next(conversation, history, lookups))
                # The conversation's name it wrote, as the next message is: none from a request that held a page of others.
                if (answered and texts and current_turn.get().title and lookups.next and lookups.next.title and not unsaid
                        and not lookups.crossing.outside):
                    texts[-1]["title"] = lookups.next.title
            if lookups.sent is not None:
                _after_reply("the context gauge", lambda: self.gauge.note(
                    pkey, self.llm_dm_model, self.dm_history.get(user_id) or [], lookups.sent))
                self._spawn(self._compact_after(user_id, pkey, lookups.sent))
            # Never the words: what they say may be forgotten later.
            logger.info("[Agent] reply (chat=%s, %d chars)", conversation, len(reply))
        finally:
            in_scope.reset(scoped)
            self._close_turn(user_id, pkey, lookups, token, said, committed=committed, answered=answered)

    def _turn_lookups(self, conversation: str, untyped: list[str]) -> ChatLookups:
        """The lookups of a turn in the chat `conversation`, with what earlier turns read and what came with the
        message (`untyped`)."""
        lookups = ChatLookups(self.memory_file.parent / "desktop" / CHAT_DOING_FILE, conversation)
        if run_of():
            # The run answers from what it did before its Board ends it: the time of one call is left for that.
            lookups.most = RUN_S - self.llm_timeout_s
            if last := run_of().get("last"):
                # What the check before saw is a page's words, whatever its frame says.
                lookups.crossing.saw(crossing.OUTSIDE, "the check before", last)
        # Outside material an earlier turn of the chat read still counts for code (crossing.code_outside).
        lookups.crossing.earlier = conversation in self._read_outside
        lookups.crossing.untyped += untyped
        if current_turn.get().linked:
            # A page of a link in their message, read ahead, steers the addresses the model writes (safety/given.py).
            lookups.given.mark(conversation)
        return lookups

    def _turn_rows(self, user_id: str, pkey: str, text: str) -> tuple[list[dict] | None, list[dict], list[str], list]:
        """Under the chat's lock: (the turns held, a copy of them with this turn's row of the person's, their words
        it holds, the pictures shown with it)."""
        self._rehydrate_page(user_id, pkey)
        held = self.dm_history.get(user_id)
        history = list(held or [])
        # Everything taken in since the last committed reply is one
        # user turn, so two user turns never sit in a row; a run's turn is its frame alone, and the
        # person's words waiting stay theirs.
        said = [text] if run_of() else list(self._dm_unanswered.get(user_id) or [text])
        # An agent's assignments among them are the model's words: what is left is what they typed.
        typed = [words for words in said if words not in self._dm_assigned.get(user_id, ())]
        # Shown with this turn only: later turns read their place as [image].
        pictures = self._dm_pictures.pop(user_id, [])
        heard = self._dm_heard_at.get(user_id)
        # A scheduled run's request is the app's frame, not words they typed: it is marked so the chat's
        # record never takes it as a line of theirs (memory._log_rows).
        history.append({"role": "user",
                        "content": "\n".join(said),
                        "name": _THEM, "t": heard or time.time(),
                        "seq": self._next_seq(pkey), **({"run": True} if run_of() else {}),
                        **({"typed": "\n".join(typed)} if len(typed) < len(said) else {})})
        return held, history, said, pictures

    async def _turn_reply(self, history: list[dict], pkey: str, cue: dict, lookups: ChatLookups) -> str:
        """The model's reply to the turn under its time budget. Once work was under way, a turn out of time, or an
        answer that failed by anything but the key or the account, asks once more, with what the calls returned
        (loop._answer_cut)."""
        try:
            reply = await within_turn_budget(self._chat_dm(history, pkey=pkey, **cue), self.llm_timeout_s)
        except OutOfTime:
            if not worked(lookups):
                raise
            # Work was under way: one more call says what was done, in place of a failure line.
            reply = await asyncio.wait_for(self._answer_cut(lookups, _RAN_OUT), self.llm_timeout_s)
        except Exception as e:
            # The same one call after a failure once work was under way, unless the key or the account
            # is what failed: no call can help that, and one could cost them.
            if not _answered_from_work(lookups) or classify_error(e) == "fatal_auth":
                raise
            logger.warning("[Agent] the answer failed after the turn's calls; asked once more for what "
                           "was done: %r", e, exc_info=True)
            reply = await asyncio.wait_for(self._answer_cut(lookups, _CUT_OFF), self.llm_timeout_s)
        if channels.agent_of(pkey):
            # A last answer asked without tools never went through a round (loop._Rounds.taken).
            reply = agentchats.heard(reply, lookups)
        if not reply:
            # No words even when asked without tools: a failure, as below.
            raise NoReply("empty", "the answer had no words")
        return suggest.parted(reply).words

    def _stopped(self, lookups: ChatLookups, conversation: str, halfway: str) -> str:
        """The reply of a turn stopped by the person or as the page gave up waiting: no excuse; its answer as far as
        the page showed it (`halfway`), else what was said and done so far."""
        logger.info("[Agent] turn stopped %s (chat=%s)",
                    "as the page gave up waiting" if lookups.timed_out else "by the person", conversation)
        return halfway or stopped_reply(lookups, self.chat_lang)

    def _excused(self, e: Exception, lookups: ChatLookups) -> dict | None:
        """None once the turn's failure `e` was told to the person in place of an answer; else what it was
        (llm.Failure), for the turn kept with what was done."""
        # With where it failed, and whose failure it is: the app's own is not written as the model's.
        own = isinstance(e, OWN_FAULTS)
        full = disk_full(e)
        failure = {**self.models.failure(e)._asdict(), **({"kind": "disk_full"} if full else {"fault": True} if own else {})}
        logger.warning("[Agent] %s: %r", "the drive is full" if full else "the turn failed in the app" if own
                       else "model call failed", e, exc_info=True)
        if _answered_from_work(lookups):
            return failure
        # Told to the waiting person in place of an answer, marked so the page shows its own
        # error; not committed to the history, and their words wait for the next message.
        for item in self._say(failure_excuse(self.chat_lang)):
            item["reason"] = "excuse"
            item["failure"] = failure
            if own:
                item["fault"] = True
        return None

    async def _speak(self, reply: str, lookups: ChatLookups, conversation: str, *, unfinished: bool,
                     answered: bool) -> tuple[str, list[dict]] | None:
        """The reply said, with the turn's work under it: (the reply as kept, the messages said); None when it is not
        sent (PASS)."""
        if unfinished:
            # Said as the app's own line over what was done, as a stop is (loop.stopped_reply).
            texts = self._say(i18n.t("chat.unfinishedDone", self.chat_lang))
        else:
            final = final_reply(reply, self.output_filter.apply, log_ctx=f"chat={conversation}")
            if final.verdict == PASS:
                logger.info("[Agent] PASS (chat=%s)", conversation)
            if final.verdict != SEND:
                return None
            reply = final.text
            texts = self._say(reply)
        if texts:
            if (answered and not run_of() and not lookups.unsaid and not lookups.cut_short
                    and lookups.outputs and not lookups.presenting):
                await shell_tool.show_output(self, lookups, reply)
            self._show_work(texts[-1], lookups)
        return reply, texts

    def _turn_history(self, user_id: str, pkey: str, held: list[dict] | None, history: list[dict], reply: str,
                      lookups: ChatLookups) -> list[dict]:
        """Under the chat's lock: the turns to commit, this turn's questions, the person's yes to them and the
        reply after the turns held."""
        if self.dm_history.get(user_id) is not held:
            # A forget, a clear or a compaction changed the chat while the model answered: the turns as
            # that left them, then this turn's own. The copy taken before the call is not written back.
            history = [*self.dm_history.get(user_id, []), history[-1]]
        # The questions the turn asked in the chat and the person's yes to them, then the reply: the
        # conversation as the page shows it (cardwait.exchange). A no or no answer is followed by the
        # reply, and the words of a no are the next turn's own. A row of the character's after another
        # joins it, so two never sit in a row.
        rows = []
        for one in cardwait.exchange(lookups.conversation, lookups.turn):
            rows += [("assistant", one["question"])] + ([("user", one["answer"])] if one["answer"] else [])
        for role, content in [*rows, ("assistant", reply)]:
            if role == history[-1]["role"] == "assistant":
                history[-1]["content"] += "\n\n" + content
            else:
                history.append({"role": role, "content": content, **({"name": _THEM} if role == "user" else {}),
                                "t": time.time(), "seq": self._next_seq(pkey)})
        if lookups.trace:
            history[-1]["steps"] = _step_lines(lookups.trace)
        if lookups.plan:
            history[-1]["plan"] = lookups.plan
        rounds, cut = _kept_rounds(lookups.requests)
        if rounds:
            # With what the turn read, which the turns that hold these rounds carry (`_carry_read`).
            summary = lookups.crossing.summary()
            read = [kind for kind, places in summary.items() if places and kind != crossing.KEPT]
            private = crossing.private_of(summary)
            history[-1].update(rounds=rounds, read=read, **({"private": private} if private else {}),
                               **({"rounds_cut": True} if cut else {}))
        return history

    def _work_so_far(self, lookups: ChatLookups, asked: dict) -> dict:
        """What the turn did so far, for its chat to keep until the reply is there (workspace.keep_work): "item", what the page
        shows of it; "step", the act under way; and "told", what the model is told of it should no reply come (`cut_off`),
        with `asked`, the turn's row of the person's. A scheduled run's has none: its Board says what became of it."""
        working = [lookups, *lookups.helping]
        trace = [*lookups.trace, *(step for one in lookups.helping for step in one.trace)]
        steps, calls = _steps_and_calls(trace, lookups.activity)
        begun = [one.begun for one in working if one.begun]
        return {"turn": lookups.turn, "step": lookups.live() if begun else None,
                "item": {"type": "text", "text": i18n.t("chat.unfinishedDone", self.chat_lang), "sources": lookups.sources,
                         "trace": trace, "activity": lookups.activity},
                "told": None if run_of() else {
                    "asked": asked, "steps": steps, "calls": calls, "begun": begun, "lines": _step_lines(trace),
                    "plan": lookups.plan,
                    "read": lookups.crossing.summary()}}

    def cut_off(self, conversation: str, told: dict, *, timed_out: bool, unanswered: bool) -> None:
        """A turn that did something and came to no reply, as the app closed on it or its time ran out: kept as one whose answer
        failed (`_dm_turn`), so what it did is not done again. `told`: `_work_so_far`; `unanswered`: the act under way
        waited for their answer to its question."""
        user_id, pkey = chat_key(conversation)
        self._rehydrate_page(user_id, pkey)
        history = list(self.dm_history.get(user_id) or [])
        asked = told["asked"]
        # The reply may have been kept here and the app closed before the page had it.
        if not any(row["role"] == "user" and row.get("seq") == asked["seq"] for row in history):
            state = "not done: they had not answered your question about it" if unanswered else "outcome unknown"
            calls = [*told["calls"], *(f"{line} ({state})" for line in told["begun"])]
            self.window_seq[pkey] = max(self.window_seq[pkey], asked["seq"])
            history += [asked, {"role": "assistant", "content": _UNFINISHED + _done(
                told["steps"], calls, _RAN_OUT if timed_out else _CLOSED), "t": time.time(), "seq": self._next_seq(pkey),
                **({"steps": told["lines"]} if told["lines"] else {}), **({"plan": told["plan"]} if told.get("plan") else {})}]
        if (turn := self._page_turns.get(conversation)) is not None:
            # Its own end is still to come (`_close_turn`).
            turn.told = True
        self._dm_unanswered.pop(user_id, None)
        self._dm_assigned.pop(user_id, None)
        self._mark_read(conversation, told["read"], given.kept(self.memory_file.parent / "desktop"))
        self._commit_dm_history(user_id, pkey, history)

    def _after_commit(self, pkey: str, asked: str, reply: str, unsaid, texts: list[dict], lookups: ChatLookups, *,
                      unfinished: bool) -> None:
        """What follows a committed reply, under the chat's lock: the person's store, a forget's scrub, the memory
        used and its tidy. From here the reply stands: a step that fails is logged, and the reply is still said."""
        private = channels.private_chat(pkey)
        if not run_of() and not private and not unfinished:
            # The one person's store, which every chat reads (recall/person.py); a scheduled run's
            # request is not something they said now, and a “Temporary chat” keeps nothing.
            _after_reply("the person's store", lambda: self._person_turn(pkey, asked, reply, unsaid, lookups.said))
        # What a forget took out of every chat (recall/memtool.py): the page drops it from its own copies.
        scrub = self._page_scrub.pop(pkey, None)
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
        # What its calls show of this computer, for the work notes' next pass (recall/worknotes.py); none while memory
        # is paused.
        if self.person_store.on:
            _after_reply("the work notes", lambda: worknotes.capture(self.memory_file.parent, lookups, reply,
                                                                     ended=not unfinished))

    def _keep_next(self, conversation: str, history: list[dict], lookups: ChatLookups) -> None:
        """The next message the model wrote after its reply, held until the page asks for it once (`next_message`): none
        from a request that held a text of others, as a tool returned it this turn or it came with a message."""
        # The one that answered: the backup's slips are not the model's own.
        model = lookups.answered or self.llm_dm_model
        suggest.note(self.models, self.models.endpoint_for(model)[0], model, lookups.next, self._next_slips)
        if worked(lookups) or lookups.brought or lookups.crossing.outside:
            return
        token = guards.ROUND.set(lookups.guard_set)
        try:
            self._next[conversation] = suggest.taken(lookups.next, history, lookups.outside)
        finally:
            guards.ROUND.reset(token)

    def next_message(self, conversation: str) -> str:
        return self._next.pop(conversation, "")

    def _close_turn(self, user_id: str, pkey: str, lookups: ChatLookups, token: contextvars.Token, said: list[str],
                    *, committed: bool, answered: bool) -> None:
        """What ends every turn, a cancelled one too, so nothing here awaits: the person's words kept for their next
        turn unless committed (a scheduled run that said nothing leaves nothing), what was kept told, the tool
        record, what the chat read from outside, and the stop button's handle dropped."""
        conversation = lookups.conversation
        if said and not (committed or lookups.told) and not run_of():
            self._dm_unanswered[user_id] = said
            self._recent_dirty.add(pkey)
        current_turn.get().said.extend(_after_reply("telling what was kept", lambda: self._tell_kept(lookups.kept),
                                                    []))
        chat_lookups.reset(token)
        _after_reply("the tool record", lambda: tooltrace.write(
            self.memory_file.parent, conversation, lookups, self.llm_dm_model, answered, turn=lookups.turn,
            sets=lookups.sets, reviewer=self.model, stopped=lookups.stopped))
        self._mark_read(conversation, lookups.crossing.summary(), lookups.given)
        lookups.done()
        if self._page_turns.get(conversation) is lookups:
            del self._page_turns[conversation]

    def _mark_read(self, conversation: str, read: dict, given_there) -> None:
        """What a turn of `conversation` read (crossing.Read.summary) counts for the turns after it."""
        if read[crossing.OUTSIDE] or read.get(crossing.CAME_IN):
            self._read_outside.add(conversation)
        if any(read.values()):
            # Kept with the chat's given addresses, so its link cards and a restart still know (safety/given.py).
            given_there.mark(conversation, outside=crossing.steered(read))

    def _show_work(self, said: dict, lookups: ChatLookups) -> None:
        """What the turn looked up and did, put on the reply's last message for the page (app/welcome.py)."""
        if lookups.trace:
            # Shown under the reply and kept with it; the trace is what it looked up.
            said["sources"], said["trace"] = lookups.sources, lookups.trace
        if lookups.agent_told:
            said["agent"] = lookups.agent_told
        if lookups.activity:
            # One entry for each call the turn made (loop.py), as the waiting row showed them.
            said["activity"] = lookups.activity
        if lookups.feedback:
            # What the person said of finds; the page keeps it in the feed.
            said["feedback"] = lookups.feedback
        if lookups.bring:
            # The find it brought, as a card under the reply, the way the main chat posts one.
            item = Library(today.runtime_of(self)).get(lookups.bring)
            card = life.said(item).get("card") if item is not None else None
            if card:
                said["card"] = card

    def live_reply(self, conversation: str) -> dict | None:
        """The reply under way in `conversation` as it is written: its reasoning (turns.Turn.live_thinking) and
        "words"; None with none under way."""
        turn, lookups = self._answering.get(conversation), self._page_turns.get(conversation)
        if turn is None or lookups is None:
            return None
        thought = turn.live_thinking()
        thought["text"] = suggest.parted(thought["text"]).words
        if thought["going"]:
            thought["text"] = secretwords.without_growing(thought["text"])
        return {**thought, "words": self._said_so_far(turn, lookups)}

    def _said_so_far(self, turn: Turn, lookups: ChatLookups) -> str:
        """The words of the reply under way that the finished one will hold too, as they are said: nothing that may
        yet be a call, a secret or a PASS. None at all under filter rules of the person's own, which may match only once
        the reply is whole."""
        if not turn.words or not self.output_filter.idle():
            return ""
        # A mark no reader sees does not end a number that is still being written.
        written = agentchats.shown(turn.words) if channels.agent_of(lookups.conversation) else turn.words
        words = secretwords.without_growing(without_unseen(words_so_far(written, set(lookups.schemas))))
        return final_reply(suggest.so_far(words), self.output_filter.apply, log_ctx=f"chat={lookups.conversation}").text

    def turn_ran_out(self, conversation: str) -> None:
        """The page gave up waiting on the reply under way in `conversation`: once stopped, its reply says so, not
        that they stopped it (loop.stopped_reply)."""
        lookups = self._page_turns.get(conversation)
        if lookups is not None:
            lookups.timed_out = True

    def turn_away(self, conversation: str) -> float:
        """The seconds the reply under way in `conversation` has spent waiting on the person; 0 with none."""
        lookups = self._page_turns.get(conversation)
        return lookups.waited() if lookups is not None else 0.0

    def stop_turn(self, conversation: str) -> bool:
        """Cancel the reply under way in the chat `conversation`: its model
        and tool calls stop, and what it said and did so far is the reply."""
        lookups = self._page_turns.get(conversation)
        if lookups is None or lookups.work is None:
            return False
        lookups.stopped = True
        lookups.work.cancel()
        return True

    # ---- the request of a turn ---------------------------------------------------------------------------

    async def _chat_dm(self, history: list[dict], pkey: str = "", follow_up: str = "",
                       pictures: list[bytes] = ()) -> str:
        """One model turn of the chat `pkey` (LLM_DM_MODEL): the reply, plain text. `follow_up`: nobody
        wrote; the note says which plan of theirs to ask after (followup.py), and the turn uses no tools.
        `pictures` go with the last turn for the model to see itself."""
        await self._prepare_retrieval(self._last_user_text(history), pkey)
        if not follow_up:
            # A server's prompt typed as /mcp__server__prompt, which the turn's context then carries.
            await mcp_offer.prepare(self._last_user_text(history))
        setup = await self._turn_setup(tools=not follow_up)
        system, plan, ratio = setup.system, setup.plan, setup.ratio
        # In the chat of an agent of theirs, its standing instructions after the system prompt (agentchats.py).
        agent = agentchats.of(self.memory_file.parent, pkey)
        system += agentchats.instructions(agent)
        asks = not (follow_up or agent or run_of()) and self._asks_next(plan)
        system += suggest.ASK if asks else ""
        if not follow_up:
            self._cut_message(history, plan, ratio)
        past = "" if follow_up or schedule_tool.checks() else await self._past(history, pkey)
        prompt = self._build_dm_prompt(history, room=plan.turn / ratio, window=plan.window, pkey=pkey,
                                       follow_up=follow_up, pictures=len(pictures), cut=setup.cut, past=past)
        # The turn context's size, for the gauge's parts (`chat_context`).
        self.gauge.turn_context(pkey, context.text_tokens(prompt.turn_context))
        # A turn of the person's: the reply model looks things up itself (loop.py).
        lookups = None if follow_up else chat_lookups.get()
        if lookups is not None:
            lookups.lean = "tools" in setup.cut
            # An agent that only reads takes a reading helper's tools (subagent.py) for the whole turn.
            lookups.reads_only = bool(agent and agent.get("reads_only"))
            lookups.next_asked = asks
            self._others_words(lookups, history, prompt, bool(pictures))
        messages = prompt.messages_with_context(prompt.messages)
        if pictures:
            messages = await self._with_pictures(messages, pictures, plan, ratio)
        if lookups is None:
            with purpose("reply"):
                return await self.models.ask(system, messages, self.llm_dm_model, max_tokens=FROM_BUDGET)
        # A saved agent's chat runs on its own model, where it has one.
        return await self._reply(system, messages, (agent or {}).get("model") or self.llm_dm_model, lookups,
                                 said=self._last_user_text(history))

    def _asks_next(self, plan: context.Budget) -> bool:
        """Whether the reply model is asked for the person's next message after its reply (feed/suggest.py)."""
        model = self.llm_dm_model
        return (suggest.fits(plan.limit)
                and suggest.able(self.models, self.models.endpoint_for(model)[0], model))

    @staticmethod
    def _others_words(lookups: ChatLookups, history: list[dict], prompt: DMPrompt, pictures: bool) -> None:
        """Notes on `lookups` what of the request others wrote: whether any of it is a text of theirs, come with this message
        or an earlier one of the chat, and the rest, which is short: titles, and a checkpoint that may repeat such a text."""
        lookups.brought = pictures or READS_OPEN in prompt.listed or any(web_desc(m["content"]) for m in prompt.messages)
        lookups.outside = "\n".join(filter(None, [
            web_desc(prompt.listed), *(m["content"] for m in history if m["role"] == context.CHECKPOINT),
            *places.listing(lookups.conversation), *instructions.blocks(prompt.turn_context),
            *(step for m in history for step in m.get("steps") or [] if step.startswith(_TITLED))]))

    async def _turn_setup(self, tools: bool) -> Setup:
        """The set-up of a turn (`_setup`); a NoReply when not even the smallest leaves the chat its room, at the
        window a server on this computer has now: no request is sent, and the page names why."""
        url = self.models.endpoint_for(self.llm_dm_model)[0]
        lookups = chat_lookups.get()
        if lookups is not None:
            # What was recalled is read: a model that is not loaded takes its time from here on.
            lookups.doing("write")
        await abilities.reread_window(self.models, url, self.llm_dm_model)
        setup = self._setup(tools=tools)
        if setup.share > _REFUSE_SHARE:
            abilities.note_problem(self.models, "window_small", url, self.llm_dm_model)
            raise NoReply("window_small", "the model's window cannot hold the chat's system prompt and tools")
        return setup

    async def _with_pictures(self, messages: list[dict], pictures: list[bytes], plan: context.Budget,
                             ratio: float) -> list[dict]:
        """`messages` with as many of the turn's pictures as the request still holds beside its words, taken evenly
        (a video's are many, and a small window holds few), as image parts after the last turn's words; an endpoint
        that refuses them gets the words alone (model/endpoints.py)."""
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
        urls = [await self.reading.vision_data_url(data, detect_image_mime(data)) for data in pictures]
        last = messages[-1]
        return [*messages[:-1], {**last, "content": [
            {"type": "text", "text": last["content"] + left_out},
            *({"type": "image_url", "image_url": {"url": url}} for url in urls if url)]}]

    def _offered_tools(self) -> list:
        """The tool definitions the reply model's window is offered up front (catalog.offered, at the set-up's)."""
        return self._setup().tools

    def run_tokens(self, conversation: str, run: dict) -> int:
        """About what a run of a task takes before any has run: its set-up, and for a task the chat's turns, sent twice, to
        look and to answer, with one page read (_PAGE_READ)."""
        token = current_turn.set(Turn(run=run))
        try:
            setup, before = self._setup(), [] if schedule_tool.checks() else self.dm_history.get(chat_key(conversation)[0]) or []
        finally:
            current_turn.reset(token)
        return round(setup.ratio * (2 * (sum(setup.parts().values()) + context.rows_tokens(before)) + _PAGE_READ))

    def _setup(self, tools: bool = True) -> Setup:
        """The chat's set-up at this model's window: whole within _SETUP_SHARE, else shrunk by SHRINK's steps until it
        fits, else the smallest; counted for no message and no chat, so the system prompt stays the cached head."""
        for n in range(len(SHRINK) + 1):
            setup = self._setup_at(frozenset(SHRINK[:n]), tools)
            if setup.fits:
                break
        return setup

    def _setup_at(self, cut: frozenset, tools: bool = True) -> Setup:
        """The chat's set-up at this model's window with the steps `cut` of SHRINK taken (see `_setup`)."""
        model = self.llm_dm_model
        budget = self.models.budget(self.models.endpoint_for(model)[0], model)
        system = self._dm_system(cut)
        offered = catalog.offered(budget, self._tools_off(), lean="tools" in cut).tools if tools else None
        lines = "".join(f"\n\n{line}" for line in turnctx.lines("", "", budget.window, cut))
        plan, ratio = self._history_plan((system, offered))
        share = (plan.limit - plan.available + ratio * context.text_tokens(lines)) / plan.limit
        return Setup(cut, system, offered, lines, plan, ratio, share)

    def _cut_message(self, history: list[dict], plan: context.Budget, ratio: float) -> None:
        """The person's newest message, when it alone passes its share of the request (half of what the system
        prompt and tools leave), cut at ingestion to its head and tail, and the page told (it marks their message,
        app/welcome.py)."""
        last = history[-1] if history else {}
        words = str(last.get("content") or "")
        if last.get("role") != "user" or context.text_tokens(words) <= plan.message / ratio:
            return
        last["content"] = context.cut(words, plan.message / ratio, _MESSAGE_CUT)
        current_turn.get().said.append({"type": "cut"})

    # ---- what the person sees of the context and can do with it (context design, stage S5) ----------

    def chat_context(self, conversation: str) -> dict:
        """The chat's gauge (contextgauge.ContextGauge.view) and what can be done with its context: whether there
        are older turns to condense, and any turns held at all. {"known": False, ...} before the chat's first reply
        request in this run."""
        user_id, pkey = chat_key(conversation)
        self._rehydrate_page(user_id, pkey)
        rows = self.dm_history.get(user_id) or []
        out = {"known": False, "compactable": foldable(rows, context.tail_from(rows, 0)), "held": bool(rows)}
        shown = self.gauge.view(pkey, rows)
        return {**out, **shown} if shown else out

    async def compact_now(self, conversation: str) -> dict:
        """“Summarize now”: the chat's turns before its newest exchange made one checkpoint now, on the prefix of its last
        request (dsh's manual compaction, its retained tail none but the newest turn). {"compacted": bool};
        {"failed": True} when nothing was written, and {"cut": True} when the turns went without a summary (after
        a failed one, `_compacted`). One already being written after a reply is waited for, and is the answer unless
        it came to nothing."""
        user_id, pkey = chat_key(conversation)
        if (under_way := self._compacting.get(pkey)) is not None and (done := await asyncio.shield(under_way)):
            return done
        async with self.turn_locks[pkey], self.locks[pkey]:
            self._rehydrate_page(user_id, pkey)
            rows = self.dm_history.get(user_id) or []
            start = context.tail_from(rows, 0)
            if not foldable(rows, start):
                return {"compacted": False}
            seen = self.gauge.last(pkey)
            sent = seen["sent"] if seen else (self._dm_system(), self._offered_tools())
            done = await self._compacted(user_id, rows, start, sent, self._history_plan(sent)[0], now=False)
            if done is None:
                return {"compacted": False, "failed": True}
            return self._condensed(user_id, pkey, done)

    async def clear_context(self, conversation: str) -> dict:
        """“Clear context”: the model no longer reads the chat's turns or checkpoint; the page's copy, the chat's record
        and the memory keep everything (`Compaction.clear`). The mark ({"text", "from", "at", "cleared", "floor"})."""
        user_id, pkey = chat_key(conversation)
        async with self.turn_locks[pkey], self.locks[pkey]:
            self.dm_history[user_id] = []
            mark = self.compaction.clear(user_id, conversation, time.time())
            self._recent_dirty.add(pkey)
            self._maybe_flush_recent()
            logger.info("[Agent] the chat's context was cleared by the person")
            return mark
