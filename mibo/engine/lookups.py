"""What one turn of the person's chat looks up and carries (ChatLookups): the conversation and the turn, the trace and
the activity of its calls, the tools offered, what was read and given, what was asked, and the seconds it may take.
The tool loop (loop.py) fills it round by round; dm.py starts one a turn."""
from __future__ import annotations

import asyncio
import json
import logging
import secrets
import time
from collections.abc import Callable
from pathlib import Path
from urllib.parse import unquote

from mibo import guards
from mibo.engine import findtool, schedule, subagent
from mibo.feed import suggest
from mibo.model import turns
from mibo.safety import crossing, given
from mibo.store.storage import atomic_write_text
from mibo.web.pagefacts import site_name

logger = logging.getLogger("agent")

# The seconds of model and tool time a turn's tool loop may take under the full set (guards/mind.py LIMITS), not
# counting the time spent waiting on the person (their press on a card).
WITHIN_S = guards.table("mind").LIMITS[guards.FULL].within_s
# With no limit on a turn's seconds its timers still need a number: a week. [own choice]
UNBOUNDED_S = 7 * 86400.0
# The commands and file steps of the turn under way that the waiting row shows [own choice].
LIVE_STEPS = 4
_TRACED = ("search", "read", "pick")


def within_s(sets) -> float:
    """The seconds a turn's tool loop may take when its rounds ran under `sets`: unbounded once one was lean."""
    return UNBOUNDED_S if guards.LEAN in sets else WITHIN_S


class ChatLookups:
    """What the reply model looked up and did in one turn of the person's chat: the pages shown under the reply,
    the trace of its calls, an activity entry for each call, and while a call runs, what it is doing, written to
    `path` for the page's waiting row."""

    def __init__(self, path: Path | None = None, conversation: str = "") -> None:
        self.path, self.conversation = path, conversation
        # The turn's own token, with which a yes typed in the chat reaches the rest of this turn only (safety/cardwait.py).
        self.turn = secrets.token_hex(8)
        self.trace: list[dict] = []
        # One entry a call: {"place", "mark", "line", "status": ok | error | stopped, "thumb"}, a connector's with what it
        # was given ("sent", loop._sent).
        self.activity: list[dict] = []
        # The call under way that may act, "" for none, and what keeps the turn's work so far as it goes on
        # (dm._work_so_far): the app may end in the middle of it.
        self.begun = ""
        self.keep: Callable[[], None] | None = None
        # Whether the turns after it are told of this one, which came to no reply (dm.DirectMessages.cut_off).
        self.told = False
        self.specialists: dict[str, dict] = {}
        # The developers' record of the turn's rounds (recall/tooltrace.py), helpers' included; the events of the round under
        # way by call id; how much of the shown reasoning an earlier round took; whether the turn was answered at a
        # ceiling or after its time or answer failed, so not on its own.
        self.rounds: list[dict] = []
        self.events: dict[str, dict] = {}
        # Two runs of the same specialist have separate contexts, including when they overlap.
        self.trace_run = object()
        self.thought_end = 0
        self.cut_short = False
        # What the person said of finds this turn ({"id", "liked", "about", "words"}), the finds bring_find listed
        # ({id: Why chip}) and the find picked for the card.
        self.feedback: list[dict] = []
        self.offered: dict[str, str] = {}
        self.bring = ""
        # The turn's model work, cancelled when the person stops the reply; the words it had said by then.
        self.work: asyncio.Future | None = None
        self.stopped = False
        # Stopped as the page gave up waiting, not by them (dm.turn_ran_out).
        self.timed_out = False
        self.text: list[str] = []
        # The reviewer's verdicts this turn (review.decide), for the ceiling on refusals.
        self.verdicts: list = []
        # The reply with the next message the model wrote after it apart (feed/suggest.py), whether it was asked for one,
        # whether a text of others stood in the request, and their short words there (dm._others_words); the model that
        # answered the last round.
        self.next: suggest.Answer | None = None
        self.next_asked = self.brought = False
        self.outside = self.answered = ""
        # The unfinished plan the turn goes by (update_plan), an earlier turn's carried on (dm._dm_turn), and the round
        # (`batch`) it last changed or was said again in (shell/tool.plan_note).
        self.plan: list[dict] | None = None
        self.plan_at = 0
        # A window or a page was worked in this turn: they may type to it on the pill (surface.heard).
        self.at_work = False
        # The calls this turn whose tool reported them as not finished, counted by the tool itself (loop._Calls.turned_down).
        self.unfinished = 0
        # The model's rounds of calls so far, by which the page tells calls written together (shell/panel.py judged).
        self.batch = 0
        # The round being run came cut off at its length limit (ModelClient.tool_round), until one call has been told so.
        self.cut = False
        # Seconds spent waiting on the app's page, the person's press among them: the turn's time does not count them;
        # `away_since` while one runs.
        self.away_s = 0.0
        self.away_since: float | None = None
        # The person's message, which the pages read this turn are fitted to (engine/search.py); the files this turn's
        # listings and searches showed, by full path: what may be given to a page beside what they named.
        self.said = ""
        self.found: set[str] = set()
        # Pictures a tool returned this round (data URLs, mcp_offer.py), shown to the model after its results.
        self.pictures: list[str] = []
        # The app tools this turn reaches through find_tools (catalog.offered); the turn's tools as its next request
        # sends them, those find_tools found joining the offer's (mcp_offer.load), the parameters of every tool it
        # may call by name, and the room left for found definitions in estimated tokens.
        self.deferred: list[dict] = []
        self.tools: list[dict] = []
        self.schemas: dict[str, dict] = {}
        self.room = 0.0
        # Every tool behind find_tools, where the model's window cannot hold the chat's set-up otherwise (dm._setup).
        self.lean = False
        # The tools their choices under "+" turned off for this message (catalog.off): never run, nor found.
        self.off: frozenset = frozenset()
        # The material this turn read, outside and local (safety/crossing.py); its summary goes with the turn's record to the
        # gates in the app's page.
        self.crossing = crossing.Read()
        # The guardrail set of the round under way (guards.resolve), said in the turn record for the gates in the app's
        # page, and every set the turn's rounds were under, for the tool record.
        self.guard_set = guards.FULL
        self.sets: set[str] = set()
        # The addresses given in this conversation (safety/given.py), and the arguments of the model's calls this turn, whose
        # addresses a result that repeats them does not give.
        self.given = given.kept(path.parent) if path is not None else None
        self.wrote: list[str] = []
        # By site, the addresses this turn opened that nothing but that site's own pages gave (given.opens).
        self.followed: dict[str, list[str]] = {}
        # The (system prompt, tools) the turn's last request sent, which the chat's compaction replays (dm.py); the
        # chat's turns with this message last, and whether the turn's fit has compacted them already.
        self.sent: tuple | None = None
        self.history: list[dict] | None = None
        self.squeezed = False
        # What a check of a scheduled task looked at, as code can look again by itself before the next one
        # (panels/checks.py), and how many calls that took; the words a call ended the turn with.
        self.seen: dict[str, dict] = {}
        self.looks = 0
        self.ended: str | None = None
        self._read: list[dict] = []
        self._found: list[dict] = []
        # Each tool's calls this turn (toolcounts.py), added to the day's tally when the turn ends.
        self.counts: dict[str, dict] = {}
        # Each tool's faults in the app this turn (ToolLoop._run_once): past the limit it is not run again in the turn.
        # A server's tool is one tool under its two spellings (mcp_offer.counted).
        self.faults: dict[str, int] = {}
        # The ids of the kept items this turn's past-chat searches handed the model, listed under the reply.
        self.recalled: list[str] = []
        # What each write of the memory tool changed this turn (recall/memtool.py), told under the reply when the turn ends.
        self.kept: list[list[dict]] = []
        # Whether this turn has asked them about a kept fact: one such question a turn.
        self.kept_asked = False
        # Whether they asked for their message now not to be kept (recall/memtool.py's forget with no words).
        self.unsaid = False
        # The files this turn's own write_file calls wrote, by the full path the app wrote them at: what a kept fact
        # may point to (recall/memtool.py). The app's record of the call, never what a call returned.
        self.files: list[str] = []
        # The instruction files given to the model this turn, by path, with a digest of each (shell/instructions.py).
        self.instructions: dict[str, str] = {}
        # What the turn made or changed in this chat's own folder, by name and by path there, and the Desktop
        # destinations it was not asked for with where each went instead (shell/tool.py); a helper's are the turn's.
        # `presenting`: present_files drew a card, so the app adds none of its own. `desktop_read`: the turn took
        # material from the Desktop, so one mention of it in their words is the source's, until the model was told so
        # (`desktop_told`) and reads it as the result's place too.
        self.outputs: dict[str, str] = {}
        self.redirects: dict[str, str] = {}
        self.presenting = False
        self.desktop_read = self.desktop_told = False
        # The kinds of document whose making this turn's conversation holds whole (shell/office/guide.py). A turn's
        # history keeps earlier results cut short (prompt.history_messages), so a turn starts with none.
        self.guides: set = set()
        # Why nothing more is started in a program or a page this turn (desk/tool.py, surface.py), "" while it may be.
        self.desk_held = ""
        # The step written last.
        self._step: dict = {"tool": "write", "what": ""}
        # The turn's system prompt, which a helper it starts works under (subagent.py); the helper's own run: the turn
        # that started it, its name, and what its tools leave out or keep to. The seconds the run may take, and when
        # it began.
        self.system = ""
        self.parent: ChatLookups | None = None
        self.name = ""
        # The helpers of this turn at work now.
        self.helping: list[ChatLookups] = []
        self.without: frozenset = frozenset()
        self.reads_only = False
        # What the model gave an agent's own chat for its name and instructions (agentchats.heard).
        self.agent_told: dict | None = None
        self.within = WITHIN_S
        self.began = time.monotonic()
        # The seconds a scheduled run's loop may take under either set (dm._turn_lookups).
        self.most = UNBOUNDED_S
        # The turn's rounds (loop._Rounds), whose conversation holds every result: what its last call answers from
        # when the turn is cut short.
        self.requests = None
        # The turn's requests carry a picture that stays with its model service (llm.home_only).
        self.stays_home = False

    def away(self) -> float:
        """The seconds spent waiting on the app's page so far, the wait under way included."""
        return self.away_s + (time.monotonic() - self.away_since if self.away_since is not None else 0.0)

    def waited(self) -> float:
        """What the turn's limit leaves out: `away`, and the same of the helpers at work now."""
        return self.away() + sum(helper.waited() for helper in self.helping)

    @property
    def sources(self) -> list[dict]:
        """Pages read first, then the top search results, each once."""
        shown: list[dict] = []
        for source in self._read + self._found:
            if all(s["url"] != source["url"] for s in shown):
                shown.append(source)
        return shown[:4]

    def doing(self, tool: str, what: str = "", *, seconds: int | None = None, last: str = "") -> None:
        """The step under way: "recall", "search", "read", "pick", "write", "reconnect" or "limited".
        Searches, reads and picks stay in the trace under the reply. A step that says how long it has run
        (`seconds`, and the last line it printed) has that time counted on by the page."""
        if tool in _TRACED:
            self.trace.append({"tool": tool, "what": what})
        # `since`: when the step began, by which the page counts a long one's time (workspace.history).
        self._write({"tool": tool, "what": what, **({} if seconds is None else {"seconds": seconds, "last": last}),
                     "since": time.time(), **self._after(tool)})
        if self.begun and seconds is None:
            self._keep()

    def note(self, entry: dict) -> None:
        """A call's activity entry, kept for the reply and shown while the turn runs."""
        self.begun = ""
        self.activity.append(entry)
        self._write({"tool": "write", "what": "", "since": time.time(), **self._after("write")})
        self._keep()

    def begin(self, line: str) -> None:
        """The call `line`, which may act, is about to run: kept before it does."""
        self.begun = line
        self._keep()

    def _keep(self) -> None:
        turn = self.parent or self
        if turn.keep is not None:
            turn.keep()

    def live(self) -> dict:
        """The step under way, as the waiting row says it."""
        return {key: self._step[key] for key in ("tool", "what")}

    def _after(self, tool: str) -> dict:
        # A round written after a step of this turn is thinking, though the page never saw a step that ended between
        # two of its looks.
        return {"after": True} if tool == "write" and (self.activity or self.trace) else {}

    def _write(self, step: dict) -> None:
        self._step = step
        if self.path is None:
            return
        run = turns.run_of()
        try:
            atomic_write_text(self.path, json.dumps({"conversation": self.conversation, "turn": self.turn, **step,
                                                     "at": time.time(), "entries": self.activity[-12:],
                                                     # The turn's last commands and file steps, which the waiting
                                                     # row keeps folded under the step under way (codeview.js).
                                                     "steps": [s for s in self.trace if s.get("tool") == "shell"][-LIVE_STEPS:],
                                                     "read": self.crossing.summary(), "set": self.guard_set,
                                                     # A scheduled run and the scope its task keeps, for the gates in
                                                     # the app's page (review.decide).
                                                     **({"run": {"scope": run.get("scope") or "", "words": run.get("words") or "",
                                                                 **{k: True for k in ("trial", "watched") if run.get(k)}}}
                                                        if run else {}),
                                                     **({"helper": self.name} if self.name else {})},
                                                    ensure_ascii=False),
                              # Live status, written at each step on the event loop and worth nothing after a crash:
                              # whole by the rename, not flushed to the disk.
                              fsync=False)
        except OSError as e:
            logger.debug("[Agent] chat status not written: %s", e)

    def source(self, title: str, url: str, *, read: bool) -> None:
        if url.startswith(("http://", "https://")):
            (self._read if read else self._found).append(
                {"title": title[:200], "url": url, "site": site_name(url)})

    def looked(self, tool: str, args: dict, text: str, etag: str = "") -> None:
        """A look of the turn that code can make again, and the text it gave, kept by its mark."""
        self.looks += 1
        self.seen[json.dumps([tool, args], sort_keys=True)] = {
            "tool": tool, "args": args, "mark": schedule.mark(text), **({"etag": etag} if etag else {})}

    def took(self, text: str, pages=None) -> None:
        """The addresses `text`, material the app handed the model, gives in this conversation (safety/given.py); never one
        that stands in a call the model made this turn, which a page or a server only repeated. `pages`: those `text` is
        from, [] for another service's list; an address inside the person's own network is given by a page of its own
        host alone."""
        if self.given is None:
            return
        wrote = [unquote(w).casefold() for w in self.wrote]
        self.given.took(self.conversation, [a for a in given.found(text)
                                            if not any(unquote(a).casefold() in w for w in wrote)
                                            and (pages is None or not given.internal(a) or given.listed_inside(a, pages))],
                        pages or ())

    def done(self) -> None:
        if self.path is not None:
            self.path.unlink(missing_ok=True)

    def refused(self) -> bool:
        """Whether the reviewer has ended this turn's acting: three refusals in a row, or REFUSALS in all; never in a
        set with no such limit."""
        limit = guards.limits("mind").refusals_turn
        return limit is not None and (any(v.stop for v in self.verdicts)
                                      or sum(v.decision == "refuse" for v in self.verdicts) >= limit)

    def helper(self, name: str, *, reads_only: bool) -> ChatLookups:
        """The lookups of a helper this turn starts: its own trace, tools and skills, sharing this turn's chat, verdicts and
        material read, so its questions and refusals are the turn's. It stops with the turn and has the turn's time left."""
        child = _Helper(self)
        child.name, child.reads_only, child.system, child.lean = name, reads_only, self.system, self.lean
        child.rounds, child.sets = self.rounds, self.sets
        child.turn, child.activity, child.verdicts = self.turn, self.activity, self.verdicts
        child.crossing, child.given, child.files, child.kept = self.crossing, self.given, self.files, self.kept
        child.followed = self.followed
        child.recalled, child.kept_asked = self.recalled, self.kept_asked
        child.unsaid = self.unsaid
        child.outputs, child.redirects = self.outputs, self.redirects
        # No helper of its own, as Claude Code's ("subagents cannot spawn other subagents"), and no find card: the
        # chat's cards are the turn's.
        child.without = self.without | {subagent.NAME, *(t["function"]["name"] for t in findtool.TOOLS)}
        spent = time.monotonic() - self.began - self.waited()
        child.within, child.most = max(0.0, self.within - spent), max(0.0, self.most - spent)
        self.helping.append(child)
        return child

    def merge(self, helper: ChatLookups, status: str) -> None:
        """What a helper this turn started did, kept with the turn: its record and steps under the reply, the pages it
        read and found, the time it waited, and whether it asked about a kept fact."""
        self.trace.append({"tool": "helper", "what": helper.name, "status": status})
        self.trace += helper.trace
        self._read += helper._read
        self._found += helper._found
        self.helping.remove(helper)
        self.away_s += helper.waited()
        self.kept_asked = self.kept_asked or helper.kept_asked
        self.unsaid = self.unsaid or helper.unsaid


class _Helper(ChatLookups):
    """A helper's lookups (ChatLookups.helper): stopped when the turn that started it is, by the person or the page."""

    def __init__(self, parent: ChatLookups) -> None:
        self._parent = parent
        super().__init__(parent.path, parent.conversation)
        self.parent = parent

    @property
    def stopped(self) -> bool:
        return self._parent.stopped

    @stopped.setter
    def stopped(self, value: bool) -> None:
        pass

    @property
    def timed_out(self) -> bool:
        return self._parent.timed_out

    @timed_out.setter
    def timed_out(self, value: bool) -> None:
        pass
