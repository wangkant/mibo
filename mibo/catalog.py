"""The tools the reply model is offered: a fixed list of tool modules, each with its definitions and the one runner
its calls go to. Which go up front is decided by share, after Claude Code's tool search (ENABLE_TOOL_SEARCH=auto):
the catalog order is the order of need, and each module in it goes up front when its definitions and those already up
front stay within a tenth of the window; a module that does not fit is left behind find_tools and the next one is
tried. Every tool left behind, of the modules that are always deferred and of the person's MCP servers, is named in
find_tools (mcp_offer.py), and a tool it finds is in the list from the turn's next request on. find_tools and
use_tool come on top of the tenth, as Claude Code's search tool does; with no MCP server connected they take from
about 370 estimated tokens (only the always deferred behind them) to about 960 (every module behind them). The list a
turn starts with is the same for one window and tool set. A module kept up front (use_skill while a skill is on) is
counted first and sent at every window."""
from __future__ import annotations

import html
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from mibo import appmap, findtool, kepthelpers, mcp_offer, schedule_tool, search, subagent, surface
from mibo.desk import tool as desk_tool
from mibo.model import context, turns
from mibo.recall import memtool, pastchats
from mibo.shell import tool as shell_tool
from mibo.skills import tool as skill_tool
from mibo.web import connect, inbox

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
        return any(t["function"]["name"] == name for t in self.definitions())


def _schedule_tools() -> list:
    return schedule_tool.TOOLS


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


async def _skill(agent, called: dict, args: dict, lookups) -> str:
    return await skill_tool.use(agent, args, lookups)


async def _chats(agent, called: dict, args: dict, lookups) -> str:
    return await pastchats.use(agent, args, lookups)


async def _schedule(agent, called: dict, args: dict, lookups) -> str:
    return await schedule_tool.use(agent, called, lookups)


async def _mcp(agent, called: dict, args: dict, lookups) -> str:
    return await mcp_offer.use(agent, called, lookups)


async def _inbox(agent, called: dict, args: dict, lookups) -> str:
    return await inbox.use(agent, args, lookups)


async def _settings(agent, called: dict, args: dict, lookups) -> str:
    return await appmap.use(agent, args, lookups)


async def _memory(agent, called: dict, args: dict, lookups) -> str:
    return await memtool.use(agent, args, lookups)


async def _helper(agent, called: dict, args: dict, lookups) -> str:
    return await subagent.use(agent, args, lookups)


async def _keep_helper(agent, called: dict, args: dict, lookups) -> str:
    return await kepthelpers.use(agent, args, lookups)


MODULES = (
    Module("web", lambda: [*search.TOOLS, connect.TOOL], _web),
    # search_past_chats next: the prompt's rules never name it, so even a small window sends it.
    Module("chats", lambda: [pastchats.TOOL], _chats),
    # open and look: pages, windows, files and folders by one name (surface.py). Opening what the person named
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
    # subagent: a helper that does one task in a context of its own and reports back (subagent.py).
    Module("helper", lambda: [subagent.TOOL], _helper),
    # keep_subagent: a helper they ask to keep for a kind of task, kept on their yes (kepthelpers.py); found through
    # find_tools.
    Module("helper", lambda: [kepthelpers.TOOL], _keep_helper, deferred=True),
    # read_messages: what is new on the sites signed in (web/inbox.py); the turn's context names them when asked.
    Module("web", lambda: [inbox.TOOL], _inbox, deferred=True),
    # find_tools and use_tool: the deferred app tools and the MCP servers' tools.
    Module("mcp", _loader, _mcp),
)

# The calls that only read: run side by side within a round. Every other call waits its turn, in the model's order.
READS = frozenset({"web_search", "read_page", "look", "read_file", "list_files", "search_files", "pages_they_read",
                   pastchats.NAME})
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
OFF = {"search_off": frozenset({"web_search", search.FIND_ON_SITE})}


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
    any window, with no loader and no server's: what it may run beside other reads."""
    tools = [t for t in definitions(without) if t["function"]["name"] in READS]
    return Offer(tools, {t["function"]["name"]: t["function"].get("parameters") or {} for t in tools}, [])


def _size(tools: list) -> float:
    return context.text_tokens(json.dumps(tools, ensure_ascii=False)) if tools else 0.0


def _read_up_front(servers: set, tools: list) -> None:
    """Servers' tools up front are their makers' words the model reads (crossing.OUTSIDE), as find_tools records
    those it loads: the turn under way reads them, once however often its offer is sized."""
    from mibo.model.turns import chat_lookups
    from mibo.safety import crossing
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
    """The turn's tools for a window of budget.window tokens, none named in `without`: each app module in catalog
    order up front when its definitions and those up front so far stay within SHARE of the window, a module that
    does not fit and the always deferred behind find_tools and use_tool, which come on top; a kept module goes up
    front, counted first. [own choice] A module too large to fit does not hold back a later one that fits. A
    connected MCP server's tools follow under their own names, a server at a time while the servers' definitions
    together stay within SHARE of the window too (Claude Code defers MCP tools past a tenth of the window;
    mcp_offer.definitions); the tools of any other server are reached through find_tools. A scheduled run keeps its
    few tools up front and offers no server's. `lean`, for a window that cannot hold the chat's set-up otherwise
    (dm._setup): every tool behind find_tools, which names them without their descriptions, and nothing else up
    front; each is still called by its own name and found as at any window."""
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
    loader = [] if run else mcp_offer.functions(deferred, mcp_offer.servers(), brief=lean)
    theirs, listed, spent = [], set(), 0.0
    for row in [] if run or lean else mcp_offer.current().get("servers") or []:
        mine = mcp_offer.definitions(row)
        size = _size(mine)
        if mine and spent + size <= room and len(up) + len(loader) + len(theirs) + len(mine) <= MAX_TOOLS:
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
