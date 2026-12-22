"""What one turn of the person's chat looks up and carries (ChatLookups): the conversation and the turn, the trace and
the activity of its calls, the tools offered, what was read and given, what was asked, and the seconds it may take.
The tool loop (loop.py) fills it round by round; dm.py starts one a turn."""
from __future__ import annotations

import asyncio
import json
import logging
import secrets
import time
from pathlib import Path
from urllib.parse import unquote

from mibo import guards
from mibo.engine import findtool, subagent
from mibo.model import turns
from mibo.safety import crossing, given
from mibo.store.storage import atomic_write_text
from mibo.web.pagefacts import site_name

logger = logging.getLogger("agent")

# The seconds of model and tool time a turn's tool loop may take under the full set (guards/mind.py LIMITS), not
# counting the time spent waiting on the person (the app's browser, their press on a card).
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
        # One entry a call: {"place", "mark", "line", "status": ok | error | stopped, "thumb"}.
        self.activity: list[dict] = []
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
        # The calls this turn whose tool reported them as not finished, counted by the tool itself (loop._Calls.turned_down).
        self.unfinished = 0
        # The model's rounds of calls so far, by which the page tells calls written together (shell/panel.py judged).
        self.batch = 0
        # The round being run came cut off at its length limit (ModelClient.tool_round), until one call has been told so.
        self.cut = False
        # Seconds spent working in the app's browser, waiting on the person's press among them: the
        # turn's time does not count them; `away_since` while one runs.
        self.away_s = 0.0
        self.away_since: float | None = None
        # How the person ended an act this turn (stopped, took the page, declined): no new one until they ask.
        self.errand_held = ""
        # The person's message, which the pages read this turn are fitted to (engine/search.py); the files this turn's
        # listings and searches showed, by full path (surface.file_floor).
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
        self._read: list[dict] = []
        self._found: list[dict] = []
        # Each tool's calls this turn (toolcounts.py), added to the day's tally when the turn ends.
        self.counts: dict[str, dict] = {}
        # Each tool's faults in the app this turn (ToolLoop._run_once): at FAULTS it is not run again in the turn. A
        # server's tool is one tool under its two spellings (mcp_offer.counted).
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
        # What the turn made or changed in this chat's own folder, by name and by path there, and the Desktop
        # destinations it was not asked for with where each went instead (shell/tool.py); a helper's are the turn's.
        # `presenting`: present_files drew a card, so the app adds none of its own. `desktop_read`: the turn took
        # material from the Desktop, so one mention of it in their words is the source's, until the model was told so
        # (`desktop_told`) and reads it as the result's place too.
        self.outputs: dict[str, str] = {}
        self.redirects: dict[str, str] = {}
        self.presenting = False
        self.desktop_read = self.desktop_told = False
        # The skills whose instructions this turn's conversation holds whole (skills/tool.py MADE_WITH). A turn's
        # history keeps its words alone (prompt.history_messages), so a turn starts with none.
        self.loaded_skills: set[str] = set()
        # The site of the page in the app's browser the turn opened or acted in last (surface.py), said in the status
        # file while the turn runs, for the chat's box that brings that page to the front (browsechip.js); and the
        # step written last, which a change of it writes again.
        self.browser = ""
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
        """The seconds spent in the app's browser so far, the act under way included."""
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
        """The step under way: "recall", "search", "read", "pick", "write" or "reconnect".
        Searches, reads and picks stay in the trace under the reply. A step that says how long it has run
        (`seconds`, and the last line it printed) has that time counted on by the page."""
        if tool in _TRACED:
            self.trace.append({"tool": tool, "what": what})
        # `since`: when the step began, by which the page counts a long one's time (workspace.history).
        self._write({"tool": tool, "what": what, **({} if seconds is None else {"seconds": seconds, "last": last}),
                     "since": time.time(), **self._after(tool)})

    def note(self, entry: dict) -> None:
        """A call's activity entry, kept for the reply and shown while the turn runs."""
        self.activity.append(entry)
        self._write({"tool": "write", "what": "", "since": time.time(), **self._after("write")})

    def _after(self, tool: str) -> dict:
        # A round written after a step of this turn is thinking, though the page never saw a step that ended between
        # two of its looks.
        return {"after": True} if tool == "write" and (self.activity or self.trace) else {}

    def browsed(self, host: str, title: str) -> None:
        """The turn opened or acted in a page of the app's browser on `host`, titled `title`: one browser record in
        the trace for the whole turn, naming the page worked in last and the turn ({"tool": "browser", "what",
        "title", "turn"}), which the chat's box is drawn from again (browsechip.js). The site said in the status file
        at once."""
        self.browser = host
        record = next((step for step in self.trace if step.get("tool") == "browser"), None)
        if record is None:
            self.trace.insert(0, {"tool": "browser", "what": host, "title": title, "turn": self.turn})
        else:
            record.update(what=host, title=title)
        self._write(self._step)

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
                                                     **({"run": {"scope": run.get("scope") or "", "words": run.get("words") or ""}}
                                                        if run else {}),
                                                     "browser": self.browser,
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
        child.recalled, child.errand_held, child.kept_asked = self.recalled, self.errand_held, self.kept_asked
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
        read and found, its time in the app's browser, how the person ended an act of its, and whether it asked about
        a kept fact."""
        self.trace.append({"tool": "helper", "what": helper.name, "status": status})
        self.trace += [step for step in helper.trace if step.get("tool") != "browser"]
        for step in helper.trace:
            if step.get("tool") == "browser":
                self.browsed(step["what"], step["title"])
        self._read += helper._read
        self._found += helper._found
        self.helping.remove(helper)
        self.away_s += helper.waited()
        self.errand_held = self.errand_held or helper.errand_held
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
