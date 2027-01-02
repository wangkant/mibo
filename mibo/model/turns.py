"""A turn of the chat: what the person chose for their message, what the
character says in it, and the time its model work may take."""
from __future__ import annotations

import asyncio
import contextvars
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING

from mibo.text import i18n

if TYPE_CHECKING:
    from mibo.engine.lookups import ChatLookups

# Seconds a scheduled task's run may take, its waits on the person aside (panels/schedule.py ends it there): a digest
# of several pages on a slower model.
RUN_S = 1800

# A turn's model time for its answer, in LLM_TIMEOUT_S: one full-length call
# and half of another, however many calls, retries and models it goes through.
# A turn with tools has, before that, the time its tool loop may take (lookups.WITHIN_S).
_TURN_BUDGET_CALLS = 1.5

# Seconds an abandoned turn's work has to end, its calls answered on the way [own choice].
_ENDS_S = 5.0

#: What the person may choose for one message in the chat: no web search this time, do it on this computer.
TURN_CHOICES = ("search_off", "computer")
# Set by the page around a reply to a message that begins a conversation of the main chat with no name yet: the turn asks
# the model for one (feed/suggest.py TITLE_ASK).
untitled: contextvars.ContextVar[bool] = contextvars.ContextVar("turn_untitled", default=False)


# The seconds left of the running turn's budget, as `within_turn_budget` counts them; unset outside a turn.
_time_left: contextvars.ContextVar = contextvars.ContextVar("turn_time_left", default=None)


def time_left() -> float | None:
    """The seconds left of the budget of the turn being answered; None outside one."""
    left = _time_left.get()
    return left() if left is not None else None


class OutOfTime(TimeoutError):
    """A turn's model work outran its budget (`within_turn_budget`)."""


class Turn:
    """The turn being answered. `said`: what the character says in it, in
    order, as the page's chat takes it: {"type": "text", "text": ...}, the
    last one carrying what the reply looked up, brought or forgot."""

    def __init__(self, choices=(), run: dict | None = None) -> None:
        self.said: list[dict] = []
        self.choices = frozenset(c for c in choices if c in TURN_CHOICES)
        # A scheduled task's run ({"id", "kind", "acts", "words"}, engine/schedule_tool.py); None for a turn of the person's.
        self.run = run
        self.title = run is None and untitled.get()
        # The reply's reasoning where the model returned it (abilities.note_reasoning).
        self.thinking: dict | None = None
        # The reasoning of the reply's call under way as it is written (ModelClient.post), "" once the call is over,
        # and when that call was sent and the model moved on from reasoning (monotonic; 0 while it has not).
        self._coming = ""
        self._sent = self._moved = 0.0
        # The reply's words as the model has written them so far (dm._said_so_far says what of them is shown). A call
        # made again keeps those of the call before it until it has words of its own. `_kept`: those of an answer cut off
        # at its length limit, which the call under way goes on from (`go_on`).
        self.words = self._kept = ""
        # The reply was still cut off at its length limit in the end.
        self.short = False
        # Whether the app read ahead a link in their message (engine/messages.py): its page is outside material for the
        # addresses the model writes (safety/given.py).
        self.linked = False

    def hear_start(self) -> None:
        """A call of the reply's is sent: the reasoning a call before it had written is not part of the reply."""
        self._coming, self._sent, self._moved = "", time.monotonic(), 0.0

    def hear(self, reasoning: str, words: str, answering: bool) -> None:
        """The reasoning and the words of the call under way so far; `answering` once the model has moved on to its
        words or calls."""
        self._coming = reasoning
        if answering:
            self.words = self._kept + words
            self._moved = self._moved or time.monotonic()

    def _coming_s(self) -> float:
        return (self._moved or time.monotonic()) - self._sent

    def heard(self, seconds: float) -> float:
        """The call is over: the seconds the model spent on reasoning read as it came, else `seconds`, the call's."""
        if not self._coming:
            return seconds
        spent = self._coming_s()
        self._coming = ""
        return spent

    def live_thinking(self) -> dict:
        """The reply's reasoning so far for the page: {"text", "s" the seconds spent on it, "going" while the model
        is reasoning}."""
        held = self.thinking or {"s": 0, "text": ""}
        if not self._coming:
            return {"text": held["text"], "s": held["s"], "going": False}
        return {"text": "\n\n".join(t for t in (held["text"], self._coming) if t),
                "s": round(held["s"] + self._coming_s()), "going": not self._moved}


# Set for the length of one `Agent.answer` call; None outside a turn.
current_turn: contextvars.ContextVar[Turn | None] = contextvars.ContextVar("current_turn", default=None)
# The owner's turn on the page looks things up itself (engine/loop.py); a
# context, so no fake `_chat_dm` needs a new argument or return value. None: no tools.
chat_lookups: contextvars.ContextVar[ChatLookups | None] = contextvars.ContextVar(
    "chat_lookups", default=None)
# Whether the reasoning of the model calls made now is the reply's own, shown to the person: not in a helper's run
# (engine/subagent.py), whose steps the chat shows under its name, and several of which may run at once.
reasoning_shown: contextvars.ContextVar[bool] = contextvars.ContextVar("reasoning_shown", default=True)
# What a saved agent's run keeps to (engine/kepthelpers.scope): {"connectors", "skills"}, each a frozenset of names or
# None for all the turn has; None outside such a run.
in_scope: contextvars.ContextVar[dict | None] = contextvars.ContextVar("in_scope", default=None)


def allowed(kind: str, name: str) -> bool:
    """Whether the run under way may use the connector or skill (`kind` "connectors" or "skills") `name`."""
    scope = in_scope.get()
    return scope is None or scope[kind] is None or name in scope[kind]


def not_the_reply() -> None:
    """What the model wrote in the call just answered stands beside a call of a tool: it is no part of the reply."""
    go_on("")


def go_on(words: str) -> None:
    """The next call goes on from `words`, the reply's so far."""
    turn = current_turn.get()
    if turn is not None and reasoning_shown.get():
        turn.words = turn._kept = words


def cut_off() -> None:
    """The reply under way ends cut off at its length limit; not a helper's report, which the model reads."""
    turn = current_turn.get()
    if turn is not None and reasoning_shown.get():
        turn.short = True


@contextmanager
def held_up(step: str) -> Iterator[None]:
    """Meanwhile the chat shows that the reply under way waits for the model's service (`step`, lookups.doing; "" for a
    call that is not the reply's). Under a helper the chat goes on naming the helper."""
    lookups = chat_lookups.get()
    if not step or not reasoning_shown.get() or lookups is None or lookups.work is None:
        yield
        return
    lookups.doing(step)
    try:
        yield
    finally:
        lookups.doing("write")


def run_of() -> dict | None:
    """The task this turn runs ({"id", "kind", "acts", "words"}: its request and condition; "trial" for a run the person
    watches, "watched" for one held to what they watched: panels/schedule.py; "used", the tools it called so far), or None for a
    turn of the person's."""
    turn = current_turn.get()
    return turn.run if turn is not None else None


def alone() -> bool:
    """Whether this turn is a scheduled run nobody watches."""
    run = run_of()
    return run is not None and not run.get("trial")


def turn_choices() -> frozenset[str]:
    """What the person chose for the turn being answered; empty outside one."""
    turn = current_turn.get()
    return turn.choices if turn is not None else frozenset()


def spend(model: str, usage) -> None:
    """A scheduled run's model use, kept on its run for the page's run record (llm.UsageTally, engine/dm.py)."""
    turn = current_turn.get()
    if turn is None or turn.run is None or not isinstance(usage, dict):
        return
    row = turn.run.setdefault("spent", {}).setdefault(model or "?", {})
    row["calls"] = row.get("calls", 0) + 1
    for name in ("prompt_tokens", "completion_tokens"):
        row[name] = row.get(name, 0) + int(usage.get(name) or 0)
    cost = usage.get("cost")
    if isinstance(cost, (int, float)) and not isinstance(cost, bool) and cost >= 0:
        row["cost"] = row.get("cost", 0) + cost
        row["costed"] = row.get("costed", 0) + 1


def failure_excuse(lang: str) -> str:
    """The app's line for when the model call failed, in the chat's language `lang`: no model wrote it, so it is the
    interface's own words (locales, chat.modelFailed), not the character's."""
    return i18n.t("chat.modelFailed", lang)


async def within_turn_budget(model_work, timeout_s: float):
    """Await a turn's model work (`_chat_dm`) under its one time budget, in calls of `timeout_s` (LLM_TIMEOUT_S);
    past it the work is abandoned and OutOfTime raised."""
    answer = timeout_s * _TURN_BUDGET_CALLS
    from mibo.engine.lookups import within_s  # noqa: PLC0415 up
    lookups = chat_lookups.get()
    loop = asyncio.get_running_loop()
    began = loop.time()

    def budget() -> float:
        # A turn with tools: what its tool loop allows itself, not counting the time spent
        # waiting on the person, ahead of the answer's own time; a scheduled run's own limit and one call after it.
        if lookups is None:
            return answer
        return min(answer + within_s(lookups.sets), lookups.most + timeout_s) + lookups.waited()

    # The work's task copies the context here, so its model calls see what is left (ModelClient._retry_wait).
    token = _time_left.set(lambda: began + budget() - loop.time())
    try:
        work = asyncio.ensure_future(model_work)
    finally:
        _time_left.reset(token)
    return await within(work, budget)


def budget_s(llm_timeout_s: float, which: str = "full") -> float:
    """The most a turn of the chat takes under the guardrail set `which`, the time it waits on the person aside: its
    tool loop's (lookups.within_s) and its answer's (`within_turn_budget`), then the one last call that says what was
    done once those ran out (loop._answer_cut)."""
    from mibo.engine.lookups import within_s  # noqa: PLC0415 up
    return llm_timeout_s * (_TURN_BUDGET_CALLS + 1) + within_s({which})


async def within(work, limit):
    """Await `work` for `limit()` seconds from now, read again as it runs (the time spent waiting on the person
    lengthens it); past it the work is abandoned and OutOfTime raised."""
    loop = asyncio.get_running_loop()
    began = loop.time()
    work = asyncio.ensure_future(work)
    try:
        while True:
            left = began + limit() - loop.time()
            if left <= 0:
                work.cancel()
                await asyncio.wait({work}, timeout=_ENDS_S)
                raise OutOfTime(f"no answer within {limit():g} s")
            done, _ = await asyncio.wait({work}, timeout=left)
            if done:
                return work.result()
    finally:
        if not work.done():
            work.cancel()
