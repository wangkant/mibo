"""A chat's older turns condensed into one checkpoint (context design, stage S4), and the page's summary row that
keeps it and the mark of a clear."""
from __future__ import annotations

import functools
import json
import logging
import time
from datetime import datetime, tzinfo
from pathlib import Path

from mibo.engine.prompt import history_messages
from mibo.feed import suggest
from mibo.model import context, dialects
from mibo.model.answer import answer_text
from mibo.model.llm import ModelClient, ProviderError, problem_of, purpose
from mibo.recall.pastchats import NAME as PAST_CHATS
from mibo.safety import crossing, earlier
from mibo.store import db
from mibo.text import secretwords
from mibo.text.textproc import scrub_third_party_text

logger = logging.getLogger("agent")

# A page message said this many seconds before the checkpoint's first verbatim turn comes back with it when the
# chat is read from the page: the turn is stamped when the character hears it, after the page stamped it.
_HEARD_AFTER_S = 60.0
# The summary's own room: twice the checkpoint's size, so one a little long still finishes and is kept.
_SUMMARY_ROOM = 2
# After two failed summaries in a row the older turns are cut without one (context design: compaction failure).
_FAILS_BEFORE_CUT = 2
# The line a cut without a summary adds to the checkpoint, which the model reads: English.
# The key of the unfinished plan a checkpoint carries on (dm._compacted, prompt.open_plan).
PLAN = "plan"
_CUT_LINE = "(The conversation of {span} is not in this checkpoint; {tool} finds it.)"
# A summary refused for its size is asked again smaller: its long tool results cut once (dsh compaction-basic
# summaryToolResultLimits, 2,048 characters), then its oldest turns left out, up to three times (maxSummaryOmissions).
_RESULT_TOKENS = round(2048 * context.OTHER_TOKENS)
_OMISSIONS = 3

_OF_CHAT = "SELECT id FROM page_chats WHERE conversation = ?"


def _at(stamp) -> float:
    """A page message's time (pagechat.PageChat stamps ISO with its offset) as seconds; 0 without one."""
    return datetime.fromisoformat(stamp).timestamp() if isinstance(stamp, str) and stamp else 0.0


def page_mark(runtime, conversation: str) -> dict:
    """The page's summary row of the chat `conversation`: its checkpoint or the mark of a clear; {} without one."""
    marks = db.at(runtime).read(f"SELECT body FROM page_messages WHERE chat IN ({_OF_CHAT}) AND seq = 0 "
                                "AND kind = 'summary'", (conversation,))
    return json.loads(marks[0][0]) if marks else {}


def write_page_mark(runtime, conversation: str, mark: dict) -> None:
    """The page's summary row of the chat `conversation` (page_messages kind 'summary', seq 0, which the page's
    own messages never take) replaced by `mark`; a chat the page does not keep gets none."""
    with db.at(runtime).write() as conn:
        conn.execute("INSERT OR REPLACE INTO page_messages(chat, seq, kind, body) "
                     "SELECT id, 0, 'summary', ? FROM page_chats WHERE conversation = ?",
                     (json.dumps(mark, ensure_ascii=False), conversation))


def foldable(rows: list[dict], start: int) -> bool:
    """Whether the turns before `start` can become the checkpoint: some beside the checkpoint, and a turn after."""
    first = 1 if rows and rows[0].get("role") == context.CHECKPOINT else 0
    return first < start < len(rows)


def _message_turn(message: dict, after: float) -> tuple[str, str, float] | None:
    """One message of the page's copy as (role, text, time), what it attached named in the text; None for one the
    character never had as a turn: never answered, held by the checkpoint, or without words."""
    # A message that was never answered is shown to the person, not a turn the character had.
    if message.get("failed"):
        return None
    at = _at(message.get("at"))
    # What the checkpoint holds; a turn may come back with it, never go missing.
    if at < after:
        return None
    role, text = message.get("role"), message.get("text")
    if not isinstance(text, str):
        return None
    # What the person attached, as their turn named it.
    attached = [f"[file: {a.get('file')}]" if a.get("kind") == "file" else "[image]"
                for a in message.get("attachments") or []]
    text = "\n".join(t for t in (text, *attached) if t.strip())
    if role not in ("user", "assistant") or not text.strip():
        return None
    return role, text, at


def page_turns(runtime, conversation: str) -> list[dict]:
    """The page's own saved copy of the chat `conversation` (pagechat.PageChat, in the runtime database) as turns,
    for a page chat that has no recent window yet: its checkpoint first (the page's summary row), then the turns
    from where the checkpoint's verbatim turns began; [] if the page keeps no such chat."""
    mark = page_mark(runtime, conversation)
    since = float(mark.get("from") or 0.0)
    # Nothing said before the last “Clear context” comes back, whatever the grace.
    after = max(since - _HEARD_AFTER_S, float(mark.get("floor") or 0.0))
    turns: list[dict] = []
    for (body,) in db.at(runtime).read(f"SELECT body FROM page_messages WHERE kind = 'message' AND chat IN "
                                       f"({_OF_CHAT}) ORDER BY seq", (conversation,)):
        message = json.loads(body)
        if message.get("pending"):
            # The message being answered: what follows is of its turn.
            break
        one = _message_turn(message, after)
        if one is None:
            continue
        role, text, at = one
        # One turn per side in a row, as the history keeps them.
        if turns and turns[-1]["role"] == role:
            turns[-1]["content"] += "\n" + text
        else:
            turns.append({"role": role, "content": text, "t": at})
    # The words still waiting for this answer are the turn being answered.
    while turns and turns[-1]["role"] == "user":
        turns.pop()
    head = [{"role": context.CHECKPOINT, "content": mark["text"], "t": since, **_limits(mark)}] if mark.get("text") else []
    return head + turns


def page_pasted(runtime, conversation: str) -> list[str]:
    """The stretches the person pasted into their messages on the page's copy of the chat `conversation`
    (crossing.PASTED), which the summary of their limits sets apart (earlier.spoken); the chat's turns do not mark them."""
    out = []
    for (body,) in db.at(runtime).read(f"SELECT body FROM page_messages WHERE kind = 'message' AND chat IN ({_OF_CHAT}) "
                                       "AND body LIKE '%\"pasted\"%'", (conversation,)):
        message = json.loads(body)
        if message.get("role") == "user":
            out += [words for words, pasted in crossing.stretches(message) if pasted]
    return out


def _limits(row: dict) -> dict:
    """What a checkpoint keeps beside its summary: the person's limits for the reviewer (earlier.carried), and the plan the
    turns it took left unfinished (`PLAN`)."""
    return {key: row[key] for key in (earlier.LIMITS, earlier.AT, earlier.UNSUMMARIZED, PLAN) if row.get(key)}


def checked(text: str) -> str:
    """The summary as it may be kept: nothing invisible, and an ID or card number, password or code masked. What it
    says is read back only inside the checkpoint's block, as a record and never instructions (prompt.py,
    _CHECKPOINT_OPEN), as a compaction's summary is context and not a command (the dual-LLM pattern,
    simonwillison.net/2023/Apr/25/dual-llm-pattern); no line is judged by its words."""
    lines = [secretwords.mask(line, {})[0] for line in scrub_third_party_text(text).splitlines()]
    return "\n".join(lines).strip()


def _cut_line(rows: list[dict], tz: tzinfo) -> str:
    """The line naming the days of turns cut without a summary."""
    days = [datetime.fromtimestamp(float(r["t"]), tz).strftime("%Y-%m-%d")
            for r in rows if r.get("role") != context.CHECKPOINT and r.get("t")]
    span_words = "before" if not days else days[0] if days[0] == days[-1] else f"{days[0]} to {days[-1]}"
    return _CUT_LINE.format(span=span_words, tool=PAST_CHATS)


def cut_without_summary(span: list[dict], tz: tzinfo) -> str:
    """The checkpoint after a cut without a summary: the old one, and a line naming the days of the turns cut."""
    old = span[0]["content"] if span[0].get("role") == context.CHECKPOINT else ""
    return f"{old}\n{_cut_line(span, tz)}".strip()


def _trimmed(rows: list[dict]) -> list[dict]:
    """`rows` with each kept tool result past _RESULT_TOKENS cut to its head and tail."""
    return [{**r, "rounds": [{**m, "content": context.cut(str(m["content"]), _RESULT_TOKENS, context.KEPT_MARK)}
                             if m.get("role") == "tool" else m for m in r["rounds"]]} if r.get("rounds") else r
            for r in rows]


def _kept_from(rows: list[dict], lead: int, fixed: float, limit: float) -> int | None:
    """Where the newest turns of `rows` that fit `limit` estimated tokens beside `fixed` start, at a turn of the
    person's; the checkpoint before `lead` always stays (dsh region.ts oldestToOmit). None when no turn goes."""
    kept, start = fixed + context.rows_tokens(rows[:lead]), None
    for n in range(len(rows) - 1, lead - 1, -1):
        kept += context.row_tokens(rows[n])
        if kept > limit:
            break
        if rows[n].get("role") == "user":
            start = n
    return start if start is not None and start > lead else None


class Compaction:
    """The checkpoints of the chats in one runtime folder: the summary written by the reply model, a cut without
    one after failures in a row (counted per reader), and the page's summary row that keeps each."""

    def __init__(self, models: ModelClient, runtime: Path):
        self.models = models
        self.runtime = runtime
        # Failed summaries in a row, per reader.
        self.fails: dict[str, int] = {}

    async def summary(self, span: list[dict], sent: tuple, plan: context.Budget, model: str,
                      lang: str, tz: tzinfo) -> str | None:
        """The checkpoint of `span`, written by `model` on the same prefix as the chat's last request (its system
        prompt and tools as sent, then the turns), thinking off, with the request appended (dsh summarizer.ts) in
        `lang`; None when the call fails, the answer is cut off, calls a tool or does not shrink the span. One too
        large for the window is asked again smaller (dsh region.ts summarizeCompaction), the turns it leaves out named
        by the days they were said."""
        rows, lead = span, int(span[0].get("role") == context.CHECKPOINT)
        trimmed, omissions, start = False, _OMISSIONS, lead
        url = self.models.endpoint_for(model)[0]
        while True:
            payload = self._request(rows, sent, plan, lang)
            prompt = context.count(self.models, url, model, payload)
            room = context.fitted_room(plan.capped(_SUMMARY_ROOM * plan.checkpoint), plan.window, prompt)
            # Too large to leave the checkpoint its room: smaller before it is sent (dsh summarizer.ts SummaryTooLargeError).
            limit = context.input_budget(plan.checkpoint, plan.window)
            if room >= plan.checkpoint:
                sent_now = {**payload, "max_tokens": room}
                try:
                    with purpose("reply"):
                        body, _ = await self.models.recovered(functools.partial(self._ask, payload=sent_now), model)
                    break
                except Exception as e:
                    import openai  # noqa: PLC0415 heavy
                    if not isinstance(e, (openai.APIStatusError, ProviderError)) or problem_of(e) != "context":
                        logger.warning("[Agent] the chat's checkpoint was not written: %s", type(e).__name__)
                        return None
                    told = str(e) if isinstance(e, ProviderError) else e.response.text
                    counted = context.stated_input(told)
                    # What the service counted, in ours; half the request where it states nothing (dsh region.ts inputLimit).
                    limit = (round(context.input_budget(plan.checkpoint, context.stated_window(told) or plan.window)
                                   * prompt / counted) if counted else prompt // 2)
            # What the rows estimate to against what the endpoint counts (dsh region.ts inputScale).
            asked = context.estimate(payload)
            fixed, scale = asked - context.rows_tokens(rows), prompt / asked
            smaller = None
            if not trimmed:
                trimmed, cut = True, _trimmed(rows)
                smaller = cut if context.rows_tokens(cut) < context.rows_tokens(rows) else None
            if smaller is None and omissions:
                omissions -= 1
                kept = _kept_from(rows, lead, fixed, limit / scale)
                if kept is not None:
                    start += kept - lead
                    smaller = rows[:lead] + rows[kept:]
            if smaller is None:
                logger.warning("[Agent] the chat's checkpoint does not fit the model's window")
                return None
            logger.info("[Agent] the chat's checkpoint is asked again smaller")
            rows = smaller
        choice = body["choices"][0]
        message = choice.get("message") or {}
        # The chat's system prompt asks for a next message after an answer, which this is not (feed/suggest.py).
        text = checked(suggest.parted(answer_text(message)).words)
        if choice.get("finish_reason") == "length" or message.get("tool_calls") or not text \
                or context.text_tokens(text) >= context.rows_tokens(span):
            logger.warning("[Agent] the chat's checkpoint was not kept (%s)", choice.get("finish_reason"))
            return None
        return f"{text}\n{_cut_line(span[lead:start], tz)}" if start > lead else text

    @staticmethod
    def _request(rows: list[dict], sent: tuple, plan: context.Budget, lang: str) -> dict:
        """The checkpoint request of `rows` on the last reply request's system prompt and tools."""
        system, tools = sent
        steps = [r["steps"] for r in rows if r.get("steps")]
        messages = ([{"role": "system", "content": system}] if system else []) + history_messages(
            rows, calls=bool(tools)) + [
            {"role": "user", "content": context.instruction(plan.checkpoint, lang, steps)}]
        return {"messages": messages, **({"tools": tools} if tools else {})}

    async def _ask(self, one: str, payload: dict) -> dict:
        url, key = self.models.endpoint_for(one)
        payload = {"model": one, **payload}
        self.models.thinking_off(payload, url)
        body = await self.models.post(url, key, payload, timeout=self.models.timeout_s)
        if body.get("error") or not body.get("choices"):
            raise ProviderError(body)
        failed = dialects.failed_choice(body)
        if failed:
            raise ProviderError(failed)
        return body

    def checkpoint(self, reader: str, span: list[dict], first: dict, summary: str | None, *, now: bool,
                   tz: tzinfo, limits: dict | None = None) -> dict | None:
        """The checkpoint row that takes the place of `span` before the turn `first`, with the person's earlier limits
        (`limits`, earlier.carried), kept as the page's summary row; None when the summary failed and the turns can
        wait. A failed summary, the second in a row or with `now`, leaves a cut without one: the turns go, and the old
        checkpoint says which days went and that past-chat search finds them (the chat's record keeps them)."""
        if summary is None:
            self.fails[reader] = self.fails.get(reader, 0) + 1
            if self.fails[reader] < _FAILS_BEFORE_CUT and not now:
                return None
            summary = cut_without_summary(span, tz)
        self.fails.pop(reader, None)
        head = {"role": context.CHECKPOINT, "content": summary, "t": float(first.get("t") or time.time()), "seq": 0,
                **(limits or {})}
        self.keep(reader, head)
        logger.info("[Agent] %d older turns of the chat condensed into its checkpoint",
                    sum(r.get("role") != context.CHECKPOINT for r in span))
        return head

    def keep(self, reader: str, head: dict) -> None:
        """The checkpoint as the page's summary row of the chat (page_messages kind 'summary', seq 0, which the
        page's own messages never take), replaced on each compaction with the floor of the last clear carried on;
        a “Temporary chat” has no row on the page."""
        conversation = reader.split(":", 1)[-1]
        floor = page_mark(self.runtime, conversation).get("floor")
        write_page_mark(self.runtime, conversation, {"text": head["content"], "from": head["t"], "at": time.time(),
                                                     **({"floor": floor} if floor else {}), **_limits(head)})

    def clear(self, reader: str, conversation: str, now: float) -> dict:
        """“Clear context”: the page's summary row of the chat `conversation` becomes the clear's mark, so the turns
        before it never come back on a restart, nor after a later compaction, which carries its floor on; the
        reader's failures in a row are forgotten. The mark ({"text", "from", "at", "cleared", "floor"})."""
        self.fails.pop(reader, None)
        mark = {"text": "", "from": now, "at": now, "cleared": True, "floor": now}
        write_page_mark(self.runtime, conversation, mark)
        return mark
