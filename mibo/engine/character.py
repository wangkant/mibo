"""The character as the app's page reaches it: one `Character` per home, in the page's process, started and stopped
with it. The one thing the character says unasked, a plan's follow-up, comes back through `said`."""
from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from pathlib import Path

from mibo.feed import life, profile
from mibo.model import abilities, spend
from mibo.recall import person, personview
from mibo.recall.memstore import MemoryFileDamaged
from mibo.safety import acting, answered, crossing
from mibo.shell import instructions
from mibo.store import paths, settingsfile
from mibo.store.library import KEPT, Library
from mibo.system import quiet
from mibo.system.waits import at_once
from mibo.text.channels import chat_key
from mibo.web.visitor import VisitorKeeper

logger = logging.getLogger("agent")

# Seconds between looks for a plan to ask after.
FOLLOW_UP_EVERY_S = 600.0
# What the memory view may do: to one thing the character knows of the person (forget_chats also takes it out of
# the chats), to all of it, add one, set the switches, and read another assistant's list pasted and keep from it;
# and “Undo” on a row of a “Memory updated” line in a chat.
PERSON_ACTIONS = ("forget", "forget_chats", "forget_all", "add", "settings", "import", "undo")


class NotReady(RuntimeError):
    """The character could not be built for this home; `str()` says why."""


class Character:
    def __init__(self, home: Path, runtime: Callable[[], Path],
                 said: Callable[[str, list], None] | None = None,
                 chats: Callable[[], list] | None = None):
        self.home = Path(home).resolve()
        #: runtime(): where the home keeps its state (the page reads it from the home's settings).
        self._runtime = runtime
        #: said(conversation, items): the character spoke in a chat on its own; the page shows it.
        self.said = said
        #: chats(): the chats the page lists now, by conversation.
        self.chats = chats
        self.agent = None
        #: The page's card for a question the character asks while it answers (cardwait.Card, set by chatroutes).
        self.cards = None
        self.problem = ""
        self._stale = False
        # The follow-up loop of each event loop the page is served on (one, but for a page opened twice).
        self._tasks: dict = {}
        self.launch_agent = None
        self.agent_pending = None
        #: changed: what a reply changes of their agents, told under it (panels/appsettings.py Changed).
        self.changed = None
        #: keep_work(conversation, work): what a turn under way did so far (dm._work_so_far).
        self.keep_work = None
        #: steered(conversation, last): the messages typed into the turn under way since it last looked (workspace.take_steers).
        self.steered = None
        #: built(): the character is there, to be told of the turns the app closed on (`cut_off`).
        self.built: Callable[[], None] = lambda: None
        #: page_first(): awaited before what slows the app's start and is no part of it (app/welcome.py).
        self.page_first: Callable[[], Awaitable[None]] = at_once
        #: page_look(): a page that is open should look again.
        self.page_look: Callable[[], None] = lambda: None
        #: before_turn(): awaited before any turn reads the chats: a conversation deleted on the page goes first
        #: (workspace.flush_talks), so no reply, scheduled run or search of past chats reads it while its undo lasts.
        self.before_turn: Callable[[], Awaitable[None]] = at_once
        #: holding(): a deleted conversation waits for its undo to end, which no fold or follow-up reads meanwhile.
        self.holding: Callable[[], bool] = lambda: False
        # The agents' assignments and the messages being answered, which no request may be waiting on (`end_jobs`).
        self.agent_jobs: set[asyncio.Task] = set()

    # ---- its life with the page -------------------------------------------

    async def start(self) -> None:
        """Build the character and start what it does in the background.
        A home it cannot be built for leaves `problem` set, and a reply says so."""
        self._tasks[asyncio.get_running_loop()] = asyncio.create_task(self._follow_up_loop())
        if self.agent is None:
            self._build()

    def closing(self) -> None:
        """The app begins to close: a turn under way makes no further call, and an answer being written may still end."""
        if self.agent is not None:
            self.agent.closing = True

    async def end_jobs(self) -> None:
        """What this loop still answers is cut off, before what those turns work with stops."""
        jobs = [job for job in self.agent_jobs if job.get_loop() is asyncio.get_running_loop()]
        for job in jobs:
            job.cancel()
        await asyncio.gather(*jobs, return_exceptions=True)

    async def close(self) -> None:
        await self.end_jobs()
        task = self._tasks.pop(asyncio.get_running_loop())
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        if not self._tasks and self.agent is not None:
            await self.agent.aclose()
            self.agent = None

    def reload(self) -> None:
        """The settings or the persona were saved: the character is built again
        from them before its next turn. Safe from any thread."""
        self._stale = True

    def _build(self) -> None:
        from mibo.config.settings import AgentSettings  # noqa: PLC0415 start
        from mibo.engine.agent import Agent  # noqa: PLC0415 start

        self._stale = False
        self.problem = ""
        # The home's settings, as saved by the page, under what the environment the app started with says.
        try:
            settingsfile.load(self.home)
        except PermissionError as error:
            # Another program holds them: built from them at the next turn, never from the defaults.
            logger.warning("[Agent] the character waits for its settings: %s", error)
            self._stale = True
            return
        paths.use_home(self.home)
        try:
            agent = Agent(AgentSettings.from_env())
        except PermissionError as error:
            # So with its memory, never begun anew over what is held.
            logger.warning("[Agent] the character waits for its memory: %s", error)
            self._stale = True
            return
        except MemoryFileDamaged as error:
            # What names the file.
            self.problem = str(error)
            logger.error("%s", self.problem)
            return
        agent._spawn(self._ask_models(agent))
        agent.visitor_keeper = VisitorKeeper(agent, self.home)
        agent._spawn(agent.visitor_keeper.keep())
        agent._spawn(agent.loop_memory())   # folds self-guard on MEMORY_CALLS_PER_DAY
        # What a fold changes is shown in the chat it came from, as one quiet “Memory updated” line (activity.js).
        agent.saved_told = lambda conversation, update: self.said and self.said(
            conversation, [{"type": "memory", **update}])
        agent.ask_in_chat = self._ask_in_chat
        agent.asked_for = self.asked_for
        agent.typed = self.typed
        agent.agent_changed = self.changed and self.changed.agent
        agent.launch_agent = self.launch_agent
        agent.agent_pending = self.agent_pending
        agent.keep_work = self.keep_work
        agent.steered = self.steered
        agent.review_ask = lambda: acting.reviewer(self.cards.workspace) if self.cards is not None else None
        agent.holding = self.holding
        # Where the day's tidy tells what it merged or ended: the main chat (recall/consolidate.py).
        agent.main_conv = (lambda: chat_key(self.chats()[0])[1]) if self.chats else None
        self.agent = agent
        # What the change of person.json's format brought back is told once, in the main chat.
        if self.chats:
            agent._tell_migrated(chat_key(self.chats()[0])[1])
        self.built()

    async def _ask_models(self, agent) -> None:
        await self.page_first()
        await abilities.start_up(agent)
        if agent.models.unreachable:
            self.page_look()

    async def _ask_in_chat(self, conversation: str, card: dict, risk: str):
        """A question the character's own code asks in the chat (a forget, recall/memory.py), on the page's card: what
        cardwait.Card.ask answers; None with no page."""
        if self.cards is None:
            return None
        return await self.cards.ask(card, conversation, {code: card[code]["title"] for code in ("zh", "en")},
                                    risk=risk)

    def typed(self) -> str:
        """The message the turn answers, in what they typed of it themselves."""
        return crossing.by_hand(next((m for m in reversed(acting.asked(self.cards.workspace)) if not m.get("answers")),
                                     {"text": ""}))

    async def asked_for(self, step: str) -> bool:
        """Whether the message the turn answers asks for `step`, in what they typed of it themselves (answered.asks)."""
        return await answered.asks(step, self.typed(), ask=acting.reviewer(self.cards.workspace))

    async def _ready(self):
        """The character, built again first when its settings changed and no turn is under way."""
        if self._stale and not (self.agent is not None and any(
                lock.locked() for lock in self.agent.turn_locks.values())):
            if self.agent is not None:
                await self.agent.aclose()
                self.agent = None
            self._build()
        if self.agent is None:
            raise NotReady(self.problem or "the character is not started")
        return self.agent

    async def _follow_up_loop(self) -> None:
        while True:
            await asyncio.sleep(FOLLOW_UP_EVERY_S)
            await quiet.wait()
            try:
                agent = await self._ready()
                # A proactive message as the others are, though it is asked for as a reply: it waits with them.
                if spend.paused_for(agent.models, "proactive", agent.llm_dm_model):
                    continue
                asked = await agent.follow_up(time.time(), list(self.chats()) if self.chats else [])
                if asked and self.said:
                    self.said(asked[0], [{"type": "text", "text": asked[1]}])
            except NotReady:
                continue
            except Exception as error:
                logger.warning("[Agent] follow-up loop: %s: %s", type(error).__name__, error)

    # ---- the chat -----------------------------------------------------------

    async def reply(self, conversation: str, parts: list[dict], *, choices=(),
                    run: dict | None = None) -> list[dict]:
        """One message of the person's in a chat, answered (dm.DirectMessages.answer)."""
        agent = await self._ready()
        await self.before_turn()
        return await agent.answer(conversation, parts, choices=choices, run=run)

    def next_message(self, conversation: str) -> str:
        """What the person would likely send next in a chat, written with the reply just given there, once; "" for none."""
        return self.agent.next_message(conversation) if self.agent is not None else ""

    def stop(self, conversation: str) -> bool:
        """The stop button: the reply under way in a chat is cancelled, and nothing of it is said or kept."""
        return self.agent is not None and self.agent.stop_turn(conversation)

    def cut_off(self, conversation: str, told: dict, *, timed_out: bool = False, unanswered: bool = False) -> None:
        """A turn of a chat that came to no reply though it had done something (dm.DirectMessages.cut_off)."""
        if self.agent is not None:
            self.agent.cut_off(conversation, told, timed_out=timed_out, unanswered=unanswered)

    def ran_out(self, conversation: str) -> None:
        """The page gave up waiting on the reply under way in a chat: stopped, it says so (dm.turn_ran_out)."""
        if self.agent is not None:
            self.agent.turn_ran_out(conversation)

    def away(self, conversation: str) -> float:
        """The seconds the reply under way in a chat has spent waiting on the person (dm.turn_away)."""
        return self.agent.turn_away(conversation) if self.agent is not None else 0.0

    def writing(self, conversation: str) -> dict | None:
        """The reply under way in a chat as it is written (dm.live_reply)."""
        return self.agent.live_reply(conversation) if self.agent is not None else None

    def context(self, conversation: str) -> dict:
        """The chat's context gauge and what can be done with it (dm.DirectMessages.chat_context)."""
        if self.agent is None:
            return {"known": False, "compactable": False, "held": False}
        return self.agent.chat_context(conversation)

    async def compact(self, conversation: str) -> dict:
        """“Summarize now” in a chat (dm.DirectMessages.compact_now)."""
        agent = await self._ready()
        return await agent.compact_now(conversation)

    async def clear_context(self, conversation: str) -> dict:
        """“Clear context” in a chat (dm.DirectMessages.clear_context): the mark it leaves."""
        agent = await self._ready()
        instructions.clear(conversation)
        return await agent.clear_context(conversation)

    def busy(self) -> bool:
        """Whether a turn of any chat is under way; asked from other threads too."""
        return self.agent is not None and any(lock.locked() for lock in list(self.agent.turn_locks.values()))

    def model_unreachable(self) -> bool:
        """Whether the character found its model unreachable (the start-up
        probe, the last answer or failure); never a call of its own."""
        return bool(self.agent is not None and self.agent.models.unreachable)

    def model_answered(self) -> None:
        """A probe outside its turns was answered by its model (Settings' test)."""
        if self.agent is not None:
            self.agent.models.unreachable = False

    # ---- what it remembers ----------------------------------------------------

    async def forget_chat(self, conversation: str, keep: list[str]) -> int:
        """Forget everything the chat `conversation` remembers, the chats it
        replaced included, but not the chats in `keep`: the ones the page still
        lists. How many things went."""
        agent = await self._ready()
        return await agent.forget_chats(conversation, keep)

    async def forget_span(self, conversation: str, since: float, until: float, newest: bool) -> None:
        """What the chat `conversation` remembers of a conversation deleted on the page (memory.Memory.forget_span)."""
        agent = await self._ready()
        await agent.forget_span(conversation, since, until, newest)

    def held_back(self, conversation: str) -> None:
        """A conversation of the chat `conversation` deleted on the page, its undo begun: a fold under way keeps nothing."""
        if self.agent is not None:
            self.agent.held_back(conversation)

    def person_view(self) -> dict:
        """What it knows of the one person (GET /api/person)."""
        if self.agent is not None:
            return self.agent._person_page()
        return personview.page_view(person.Person(self._runtime() / person.FILE),
                                     profile.load(self._runtime(), False)["owner"])

    async def person_write(self, action: str, conversation: str, item: str, text: str,
                           payload: dict | None = None) -> dict:
        """forget one thing it knows, forget all, add one, set the switches, keep the items of a pasted list, or
        “Undo” a row of a “Memory updated” line; the view after it, and for a forget from the chats too what the page marks in
        its own copies (`scrub`). ValueError("activity_changed") when the thing is gone; ValueError("memory_<why>")
        when an added item is not kept."""
        agent = await self._ready()
        _, key = chat_key(conversation)
        extra = {}
        payload = payload or {}
        async with agent.locks[key]:
            if action == "add":
                refused, _kept = await agent._person_keep(key, [text], "page")
                if refused:
                    raise ValueError(f"memory_{refused}")
            elif action == "settings":
                agent._person_settings(payload.get("on"), payload.get("health"), payload.get("chats"))
            elif action == "import":
                extra["imported"] = (await agent._person_keep(key, list(payload["lines"]), "import"))[1]
            elif action in ("forget", "forget_chats"):
                scrub = agent._person_forget(key, item, chats=action == "forget_chats")
                if scrub is None:
                    raise ValueError("activity_changed")
                if scrub:
                    extra["scrub"] = scrub
            elif action == "undo":
                if not agent._person_undo(item, payload["row"]):
                    raise ValueError("activity_changed")
            else:
                agent._person_forget_all()
                # Every “Memory updated”, “Remembered” and “Referred to” row of the page's copies goes too.
                extra["scrub"] = {"all": True}
        return {**agent._person_page(), **extra}

    # ---- its day --------------------------------------------------------------

    def now(self) -> dict:
        """What it is doing now: answering, or nothing."""
        return life.now_state(answering=self.busy())

    def mark(self, ident: str, action: str, kept: bool = True) -> bool | None:
        """Keep, dismiss or mark told one thing it saw; whether it is kept now, None when it is gone."""
        item = life.mark(Library(self._runtime()), ident, action, kept)
        return None if item is None else item.state == KEPT
