"""The tools the reply model is offered: a fixed list of modules in order of need, each going up front while all up front
stay within a tenth of the window (after Claude Code's tool search); the rest wait behind find_tools. The list a turn
starts with is the same for one window and tool set, and a module kept up front is counted first."""
from __future__ import annotations

import html
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from mibo.desk import tool as desk_tool
from mibo.engine import (
    appmap,
    findtool,
    kepthelpers,
    keptskills,
    mcp_offer,
    packtool,
    schedule_tool,
    search,
    showtool,
    subagent,
    surface,
)
from mibo.model import context, turns
from mibo.model.turns import chat_lookups
from mibo.recall import memtool, pastchats
from mibo.safety import crossing
from mibo.shell import tool as shell_tool
from mibo.skills import tool as skill_tool

# The share of the window the up-front definitions may take, Claude Code's tool search threshold, which measures the
# deferrable tools alone ("Tools that would otherwise be deferred load upfront while their definitions total under
# 10% of the context window", ENABLE_TOOL_SEARCH=auto); the loader is not counted in it.
SHARE = 0.10


@dataclass(frozen=True)
class Module:
    # Where its calls act, as the activity entry marks it.
    mark: str
    definitions: Callable[[], list]
    # run(agent, called, args, lookups) -> the result the model reads; `called` is {"name", "arguments"}.
    run: Callable[..., Awaitable[str]]
    # The area whose switch must be on first (turnon.py), and the names it does not cover.
    switch: str = ""
    unswitched: frozenset = frozenset()
    # Reached through find_tools at every window: a tool asked for now and then, whose definition never goes up front.
    deferred: bool = False
    # Up front at every window while this holds, its size counted before the others'.
    kept: Callable[[], bool] | None = None

    def owns(self, name: str) -> bool:
        if self.definitions is _loader:
            return mcp_offer.owns(name) or bool(mcp_offer.direct(name)[0])
        if self.definitions is _schedule_tools:
            return schedule_tool.owns(name)
        if self.definitions is _job_tools:
            return name in shell_tool.JOB_NAMES
        return any(t["function"]["name"] == name for t in self.definitions())


def _schedule_tools() -> list:
    return schedule_tool.TOOLS


def _job_tools() -> list:
    # read_job and stop_job join a turn once a job has moved (shell/tool.py), never up front or through find_tools.
    return []


def _loader() -> list:
    # find_tools and use_tool are made per turn by `offered`.
    return []


async def _web(agent, called: dict, args: dict, lookups) -> str:
    return await search.web_tool(agent, called["name"], args, lookups)


async def _finds(agent, called: dict, args: dict, lookups) -> str:
    return await findtool.use(agent, called, args, lookups)


async def _place(agent, called: dict, args: dict, lookups) -> str:
    return await surface.run(agent, called, args, lookups)


async def _shell(agent, called: dict, args: dict, lookups) -> str:
    return await shell_tool.call(agent, called["name"], args, lookups)


async def _desk(agent, called: dict, args: dict, lookups) -> str:
    return await desk_tool.use(agent, args, lookups)


async def _show(agent, called: dict, args: dict, lookups) -> str:
    return await showtool.use(agent, args, lookups)


async def _skill(agent, called: dict, args: dict, lookups) -> str:
    return await skill_tool.use(agent, args, lookups)


async def _chats(agent, called: dict, args: dict, lookups) -> str:
    return await pastchats.use(agent, args, lookups)


async def _schedule(agent, called: dict, args: dict, lookups) -> str:
    return await schedule_tool.use(agent, called, lookups)


async def _mcp(agent, called: dict, args: dict, lookups) -> str:
    return await mcp_offer.use(agent, called, lookups)


async def _settings(agent, called: dict, args: dict, lookups) -> str:
    return await appmap.use(agent, args, lookups)


async def _memory(agent, called: dict, args: dict, lookups) -> str:
    return await memtool.use(agent, args, lookups)


async def _helper(agent, called: dict, args: dict, lookups) -> str:
    return await subagent.use(agent, args, lookups)


async def _keep_skill(agent, called: dict, args: dict, lookups) -> str:
    return await keptskills.use(agent, args, lookups)


async def _character(agent, called: dict, args: dict, lookups) -> str:
    return await packtool.use(agent, args, lookups)


async def _keep_helper(agent, called: dict, args: dict, lookups) -> str:
    return await kepthelpers.use(agent, args, lookups)


MODULES = (
    Module("web", lambda: search.TOOLS, _web),
    # search_past_chats next: the prompt's rules never name it, so even a small window sends it.
    Module("chats", lambda: [pastchats.TOOL], _chats),
    # open and look: windows, files, folders and pages by one name (surface.py). Opening what the person named
    # is free; reading another program's window asks for the programs switch inside the call.
    Module("place", lambda: surface.TOOLS, _place),
    # settings: the app's own settings and abilities, looked up, opened for the person, changed (appmap.py). Up front
    # wherever it fits, since a standing rule they state is kept only by a call in that same reply.
    Module("settings", lambda: [appmap.TOOL], _settings),
    # memory: the kept facts the block does not show, read when the turn needs them (recall/memtool.py). Up front with
    # settings at the window assumed when none is stated (context.ASSUMED), use_skill counted first.
    Module("memory", lambda: [memtool.TOOL], _memory),
    # bring_find and react: the person's finds in the chat (findtool.py). After memory and settings: at the assumed
    # window the three do not fit together, and getting the person's own things right comes before bringing them
    # something (the order safety > getting things done > initiative), so up to a window of about 34,000 tokens a find is reached through
    # find_tools.
    Module("web", lambda: findtool.TOOLS, _finds),
    Module("computer", lambda: shell_tool.TOOLS, _shell, "computer", frozenset({shell_tool.PLAN_TOOL["function"]["name"]})),
    Module("program", lambda: desk_tool.OFFERED, _desk, "programs"),
    # use_skill: the turn's list of skills tells the model to call it, so it is sent whenever that list is.
    Module("skill", lambda: [skill_tool.TOOL], _skill, kept=skill_tool.any_on),
    Module("schedule", _schedule_tools, _schedule),
    # run_python: a script of the model's own (shell/workshop.py). A module of its own, after what every turn may need: where
    # it does not fit up front, a document's skill brings it along (loop._document_tools).
    Module("computer", lambda: [shell_tool.MAKE_TOOL], _shell, "computer"),
    # read_job and stop_job: a command in the background (shell/jobs.py), offered once one has moved there.
    Module("computer", _job_tools, _shell, "computer"),
    # subagent: a helper that does one task in a context of its own and reports back (subagent.py).
    Module("helper", lambda: [subagent.TOOL], _helper),
    # show: marks and drawings on the person's screen (showtool.py). After what works for them: where it does not fit up front
    # it is named in find_tools.
    Module("program", lambda: showtool.OFFERED, _show, "programs"),
    # keep_subagent: a helper they ask to keep for a kind of task, kept on their own words or their yes (kepthelpers.py);
    # found through find_tools.
    Module("helper", lambda: [kepthelpers.TOOL], _keep_helper, deferred=True),
    # keep_skill: how a kind of task is done, kept as a skill when they ask (keptskills.py).
    Module("skill", lambda: [keptskills.TOOL], _keep_skill, deferred=True),
    # add_character: another character added when they ask for one (packtool.py).
    Module("character", lambda: [packtool.TOOL], _character, deferred=True),
    # find_pictures: pictures under open licences for their work (web/pictures.py); a document's skill brings it along.
    Module("web", lambda: [search.PICTURES_TOOL], _web, deferred=True),
    # find_tools and use_tool: the deferred app tools and the MCP servers' tools.
    Module("mcp", _loader, _mcp),
)

# The calls that only read: run side by side within a round. Every other call waits its turn, in the model's order.
READS = frozenset({"web_search", "read_page", "look", "read_file", "list_files", "search_files", pastchats.NAME})
# The call that only brings a skill's text into the turn: like a read, it still runs after an earlier call of its
# batch failed (loop.ToolLoop._round), though it runs alone. find_tools is not one: it may start a server.
LOADS = frozenset({skill_tool.NAME})

# The fields an action of a tool needs beyond the tool's required ones, checked before the call runs
# (loop.needs): {tool: (the field naming the action, {action: groups})}, each group a tuple of fields one of which
# is given. JSON Schema says this with if/then or dependentRequired, which OpenAI's structured outputs list among the
# keywords they do not take, so the app checks it, as Pydantic AI validates each variant of a discriminated union.
NEEDS = {memtool.NAME: ("action", memtool.NEEDS), "schedule_edit": ("action", schedule_tool.EDIT_NEEDS)}

# The tools a choice under "+" turns off for its message (turns.TURN_CHOICES): the list sent stays the same, the
# cached head of every request, and a call of one is answered as off (loop.ToolLoop._call), the prompt's note alone
# not holding a model to it. [own choice] web search off is the searches: reading a page they gave is no search.
OFF = {"search_off": frozenset({"web_search", search.FIND_ON_SITE, search.FIND_PICTURES})}


def off(choices) -> frozenset:
    """The tools the message's choices turn off."""
    return frozenset().union(*(OFF.get(choice, ()) for choice in choices))


@dataclass(frozen=True)
class Offer:
    # Sent with the turn's first request; the tools find_tools finds follow them (mcp_offer.load).
    tools: list
    # The parameters of every tool the turn may call by name: those sent and the deferred app tools.
    schemas: dict
    # The app tools reached through find_tools.
    deferred: list
    # The MCP servers whose tools are among `tools` under their own names.
    servers: frozenset = frozenset()


def definitions(without: frozenset = frozenset()) -> list:
    """Every app module's definitions in order but the tools named in `without`, a scheduled run keeping to what it
    may use (schedule_tool.py). A switch that is off, a skill installed or switched (their list is in the turn's
    context, skills/tool.py), a choice under "+" or the words of a message change none of it; the person's
    “Reference chat history” does (`without`)."""
    tools = [t for module in MODULES[:-1] for t in module.definitions() if t["function"]["name"] not in without]
    return schedule_tool.offered(tools)


def reads(without: frozenset = frozenset()) -> Offer:
    """The tools of a helper that only reads (subagent.py): every app tool in READS but those in `without`, up front at
    any window, with no loader and no server's: what it may run beside other reads; and what ends a check (schedule_tool.CHECK),
    where the turn of an agent that only reads is one."""
    tools = [t for t in definitions(without) if t["function"]["name"] in READS | {schedule_tool.CHECK}]
    return Offer(tools, {t["function"]["name"]: t["function"].get("parameters") or {} for t in tools}, [])


def _size(tools: list) -> float:
    return context.text_tokens(json.dumps(tools, ensure_ascii=False)) if tools else 0.0


def _read_up_front(servers: set, tools: list) -> None:
    """Servers' tools up front are their makers' words the model reads (crossing.OUTSIDE), as find_tools records
    those it loads: the turn under way reads them, once however often its offer is sized."""
    lookups = chat_lookups.get()
    where = "up-front tools of " + ", ".join(sorted(servers))
    if lookups is None or where in lookups.crossing.outside:
        return
    lookups.crossing.saw(crossing.OUTSIDE, where, "\n".join(
        f"{t['function']['name']}: " + "\n".join(_words(t["function"])) for t in tools))


def _words(schema) -> list[str]:
    """Every description and enum value in a definition, as the model reads them: the fence html-escapes them, and
    the model takes "&gt;" for ">"."""
    if isinstance(schema, list):
        return [w for item in schema for w in _words(item)]
    if not isinstance(schema, dict):
        return []
    # Enums are scrubbed, not escaped (mcp_schema.offer_schema).
    own = [html.unescape(schema["description"])] if isinstance(schema.get("description"), str) else []
    own += [e for e in schema.get("enum") or [] if isinstance(e, str)]
    return own + [w for k, v in schema.items() if k not in ("description", "enum") for w in _words(v)]


def offered(budget: context.Budget, without: frozenset = frozenset(), lean: bool = False) -> Offer:
    """The turn's tools for budget.window, none in `without`: modules up front within SHARE, then MCP servers within their
    own SHARE, the rest behind find_tools. A scheduled run has the app's all up front, and the servers' only when its task
    acts through them (schedule_tool.connects), or those alone that the run they watched called; `lean` defers every tool."""
    tools = definitions(without)
    run = turns.run_of() is not None
    room, up, deferred = (0.0 if lean else SHARE * budget.window), [], []
    kept = [] if lean else [module for module in MODULES[:-1] if module.kept is not None and module.kept()]
    used = sum(_size([t for t in tools if module.owns(t["function"]["name"])]) for module in kept)
    for module in MODULES[:-1]:
        mine = [t for t in tools if module.owns(t["function"]["name"])]
        size = _size(mine)
        if run or module in kept:
            up += mine
        elif not module.deferred and used + size <= room:
            up, used = up + mine, used + size
        else:
            deferred += mine
    connects, called = schedule_tool.connects(), schedule_tool.called()
    loader = mcp_offer.functions(deferred, mcp_offer.servers(), brief=lean) if connects else []
    theirs, listed, spent = [], set(), 0.0
    for row in mcp_offer.current().get("servers") or [] if (connects and not lean) or called else []:
        if called:
            row = {**row, "shown": [t for t in row.get("shown") or [] if mcp_offer.qualified(row["name"], t["tool"]) in called]}
        mine = mcp_offer.definitions(row)
        size = _size(mine)
        if mine and (called or spent + size <= room) and len(up) + len(loader) + len(theirs) + len(mine) <= MAX_TOOLS:
            theirs, spent = theirs + mine, spent + size
            listed.add(row["name"])
    if theirs:
        _read_up_front(listed, theirs)
    sent = tools + loader + theirs
    return Offer(up + loader + theirs, {t["function"]["name"]: t["function"].get("parameters") or {} for t in sent},
                 deferred, frozenset(listed))


# The most function definitions one request carries: OpenAI's chat reference ("A max of 128 functions are
# supported"), and the same figure on Z.ai's and SiliconFlow's chat pages. A server's tools past it stay reachable
# through the loader.
MAX_TOOLS = 128


def module_of(name: str) -> Module | None:
    """The module a call of `name` goes to; None for a name no module has."""
    return next((module for module in MODULES if module.owns(name)), None)
