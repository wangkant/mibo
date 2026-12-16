"""The character, as the app's page reaches it: the few calls between the two.

The character (agent.Agent) lives in the page's own process. The page builds
one `Character` for its home, starts it with the page and stops it with it;
everything it asks of the character goes through the methods here, and the one
thing the character says unasked (the follow-up of a plan) comes back through
`said`. A chat is named by the page's own id for it (PageChat.conversation).
"""
from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from pathlib import Path

from mibo.feed import life, profile, suggest
from mibo.feed.roam import Roam
from mibo.model import abilities
from mibo.recall import person, personview
from mibo.recall.memstore import MemoryFileDamaged
from mibo.store import paths, settingsfile
from mibo.store.library import KEPT, Library
from mibo.system import quiet
from mibo.text.channels import chat_key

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
        self.agent_jobs: set[asyncio.Task] = set()

    # ---- its life with the page -------------------------------------------

    async def start(self) -> None:
        """Build the character and start what it does in the background.
        A home it cannot be built for leaves `problem` set, and a reply says so."""
        self._tasks[asyncio.get_running_loop()] = asyncio.create_task(self._follow_up_loop())
        if self.agent is None:
            self._build()

    async def close(self) -> None:
        jobs = [job for job in self.agent_jobs if job.get_loop() is asyncio.get_running_loop()]
        for job in jobs:
            job.cancel()
        await asyncio.gather(*jobs, return_exceptions=True)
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
        settingsfile.load(self.home)
        paths.use_home(self.home)
        try:
            agent = Agent(AgentSettings.from_env())
        except MemoryFileDamaged as error:
            # One sentence naming the file and its daily copy.
            self.problem = str(error)
            logger.error("%s", self.problem)
            return
        agent._spawn(abilities.start_up(agent))
        agent.roam = Roam(agent, home=self.home, runtime=paths.runtime_dir())
        agent._spawn(agent.roam.loop())     # stays home without ROAM_ENABLED, a browser or a model
        agent._spawn(agent.loop_memory())   # folds self-guard on MEMORY_CALLS_PER_DAY
        # What a fold changes is shown in the chat it came from, as one quiet “Memory updated” line (activity.js).
        agent.saved_told = lambda conversation, update: self.said and self.said(
            conversation, [{"type": "memory", **update}])
        agent.ask_in_chat = self._ask_in_chat
        agent.launch_agent = self.launch_agent
        agent.agent_pending = self.agent_pending
        # Where the day's tidy tells what it merged or ended: the main chat (recall/consolidate.py).
        agent.main_conv = (lambda: chat_key(self.chats()[0])[1]) if self.chats else None
        self.agent = agent
        # What the change of person.json's format brought back is told once, in the main chat.
        if self.chats:
            agent._tell_migrated(chat_key(self.chats()[0])[1])

    async def _ask_in_chat(self, conversation: str, card: dict, risk: str):
        """A question the character's own code asks in the chat (a forget, recall/memory.py), on the page's card: what
        cardwait.Card.ask answers; None with no page."""
        if self.cards is None:
            return None
        return await self.cards.ask(card, conversation, {code: card[code]["title"] for code in ("zh", "en")},
                                    risk=risk)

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
        return await agent.answer(conversation, parts, choices=choices, run=run)

    async def suggest(self, said: list[dict]) -> str:
        """The person's likely next message in a chat from what was said there (suggest.guess); "" with no character."""
        try:
            agent = await self._ready()
        except NotReady:
            return ""
        return await suggest.guess(agent, said)

    def stop(self, conversation: str) -> bool:
        """The stop button: the reply under way in a chat is cancelled, and nothing of it is said or kept."""
        return self.agent is not None and self.agent.stop_turn(conversation)

    def ran_out(self, conversation: str) -> None:
        """The page gave up waiting on the reply under way in a chat: stopped, it says so (dm.turn_ran_out)."""
        if self.agent is not None:
            self.agent.turn_ran_out(conversation)

    def away(self, conversation: str) -> float:
        """The seconds the reply under way in a chat has spent waiting on the person (dm.turn_away)."""
        return self.agent.turn_away(conversation) if self.agent is not None else 0.0

    def thinking(self, conversation: str) -> dict | None:
        """The reasoning so far of the reply under way in a chat (dm.live_thinking)."""
        return self.agent.live_thinking(conversation) if self.agent is not None else None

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
        return await agent.clear_context(conversation)

    def busy(self) -> bool:
        """Whether a turn of any chat is under way."""
        return self.agent is not None and any(lock.locked() for lock in self.agent.turn_locks.values())

    def model_unreachable(self) -> bool:
        """Whether the character found its model unreachable (the start-up
        probe, the last answer or failure); never a call of its own."""
        return bool(self.agent is not None and self.agent.models.unreachable)

    # ---- what it remembers ----------------------------------------------------

    async def forget_chat(self, conversation: str, keep: list[str]) -> int:
        """Forget everything the chat `conversation` remembers, the chats it
        replaced included, but not the chats in `keep`: the ones the page still
        lists. How many things went."""
        agent = await self._ready()
        return await agent.forget_chats(conversation, keep)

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
        """What it is doing now: out, back, answering or at home."""
        at = life.clock()
        src = (life.Sources.of_agent(self.agent, self._runtime()) if self.agent is not None
               else life.Sources.from_files(self._runtime()))
        return life.home(src, answering=self.busy(), now=at)

    def mark(self, ident: str, action: str, kept: bool = True) -> bool | None:
        """Keep, dismiss or mark told one thing it saw; whether it is kept now, None when it is gone."""
        item = life.mark(Library(self._runtime()), ident, action, kept)
        return None if item is None else item.state == KEPT
