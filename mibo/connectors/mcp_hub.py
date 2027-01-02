"""The MCP servers of one home, run by the app's page process: started with it, followed, stopped with it.

A local server starts only on the person's yes to its exact command (their press that added it in Settings is one), never
as administrator, and on Windows only under the app's command limits. A floor kind, a call too large to read and any cost
the reviewer reads are asked every time; questions wait for the person's own chat turn. A password, code, key or card number is never sent."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import secrets
import sys
import time
import webbrowser
from collections.abc import Awaitable, Callable
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

import idna

from mibo import guards as guardrails
from mibo.connectors import mcp_schema, runtimes
from mibo.connectors import mcp_tools as mt
from mibo.connectors.mcp_client import (
    CALL_MOST_S,
    Connection,
    KeptTokens,
    McpError,
    describe,
    find_program,
    oauth_client,
    program_env,
    revoke,
)
from mibo.connectors.mcp_floor import (
    asks_each_time,
    cut,
    encoded,
    free_form,
    free_text,
    group_of,
    hard,
    ids_given,
    marked,
    pointed,
    shaped,
    values,
    whom,
    written,
)
from mibo.safety import acting, cardwait, crossing, review, standing, watched
from mibo.safety.cardwait import RULE, TICK_S, UNREAD, Card, reviewed_risk, risk_of
from mibo.safety.opcarry import listed
from mibo.safety.reviewfloor import carries_secret
from mibo.shell import confine, guards, netproxy, run
from mibo.store import secretstore
from mibo.store.appfiles import json_known
from mibo.store.situation import site_of
from mibo.store.storage import file_stamp
from mibo.system.waits import at_once, woken
from mibo.text import i18n
from mibo.text.chatlangs import CODES
from mibo.text.textproc import scrub_third_party_text

logger = logging.getLogger("agent.tools")

#: Seconds a start may take: npx and uvx may first download the server. [own choice] (Codex's `startup_timeout_sec`
#: "Default: 10" would fail a first download)
START_TIMEOUT_S = 90.0
#: Seconds the person has to finish a sign-in in the browser: MCP security best practices give the OAuth state "a
#: short expiration time (e.g., 10 minutes)".
SIGNIN_S = 600.0
#: Seconds the browser's return waits to say whether the sign-in worked. [own choice]
SIGNIN_RESULT_S = 30.0
#: Seconds a tool list may take to read. [own choice]
LIST_TIMEOUT_S = 30.0
#: Seconds a call may go with neither an answer nor a progress notice. [own choice] between Claude Code's 5 minutes for
#: a remote server and 30 for a local one (code.claude.com/docs/en/mcp).
CALL_TIMEOUT_S = 600.0
#: How often mcp.json is looked at for a change made by hand. [own choice]
WATCH_S = 5.0
#: Claude Code's reconnection (code.claude.com/docs/en/mcp): a dropped remote server is tried again "up to five times
#: with exponential backoff, starting at a one-second delay and doubling it each time", a first connection that fails
#: with a transient error "up to three times"; then it is failed. A local program that stops is failed at once. A
#: failed server waits for the person's Retry in Settings.
RECONNECTS, FIRST_RETRIES, BACKOFF_S = 5, 3, 1.0
#: A session connected this long ends a run of failed tries. [own choice]
HEALTHY_S = 60.0
#: A tool list said to have changed is read again at most this often. [own choice]
RELIST_S = 3.0
#: Seconds a read whose connection closed before the answer waits for the server's next connection, to be made once
#: more there (Claude Code: "can repeat such a call to an HTTP server or a claude.ai connector once, on a new
#: connection"). [own choice]: the first three tries to reach the server again fall inside it (1, 2 and 4 s apart,
#: BACKOFF_S).
RECALL_S = 10.0
#: Failures that need the person before a start is worth trying again; a 5xx answer is transient.
NEEDS_PERSON = ("not_found", "missing_value", "oauth", "elevated", "http")
#: Failures of a first connection worth trying again: Claude Code's "a 5xx response, a connection refused, or a
#: timeout".
TRANSIENT = ("refused", "timeout")
#: The words of each card's question (safety/asked.py), and a server's form's title (toolcard.js), for its notification.
WHAT = {"mcp_start": "ask.mcpStart", "mcp_tool": "ask.mcpTool", "mcp_ask": "ask.mcpLink", "form": "toolcard.askTitle"}
#: Characters of an address a server asks the person to open; a longer one is declined, never cut, since the person
#: must see the whole address (MCP elicitation). [own choice] (Claude Code's cap is about 8,000, set by its command line)
URL_CHARS = 2000
#: Characters of a tool's description that review.messages shows the reviewer as page_says; a longer one goes whole
#: in the request too (_review).
PAGE_SAYS_CHARS = 200
#: How a sign-in the person started can end without one, as the page names it ("failed" otherwise).
SIGNIN_ENDS = ("denied", "cancelled", "timeout", "registration")
#: What use_tool gives a resource read, as the model is told when it gave none.
READ_PARAMETERS = {"type": "object", "properties": {"uri": {"type": "string"}}, "required": ["uri"]}


class Runner:
    """One server: its configuration as written (references unfilled), and how it stands."""

    def __init__(self, name: str, spec: dict) -> None:
        self.name, self.spec = name, spec
        self.state, self.error, self.detail = "starting", "", ""
        self.tools: list[dict] = []
        #: Its resources, resource templates and prompts (mcp_tools.clean_resources, clean_prompts), and its own
        #: instructions.
        self.resources: list[dict] = []
        self.templates: list[dict] = []
        self.prompts: list[dict] = []
        self.instructions = ""
        #: The server said its tools changed and the new list could not be read: `tools` are as read before.
        self.stale = False
        self.cut = 0
        self.conn: Connection | None = None
        self.task: asyncio.Task | None = None
        self.retry_at = 0.0
        self.about = ""
        self.declined = False
        self.wake = asyncio.Event()
        # Set before the task is cancelled: on Python 3.10 the SDK's task groups can swallow that cancel.
        self.stopped = False
        #: The sign-in the person started, while it is under way.
        self.attempt: Attempt | None = None
        #: The call of the person's turn under way ({"conversation", "name", "tool" as shown, "opened": the host of a
        #: page of its own site it opened}): what the server asks of the person is shown only then.
        self.calling: dict | None = None

    @property
    def local(self) -> bool:
        return bool(self.spec.get("command"))


class Attempt:
    """One sign-in: the consent page's address and state, and the code the browser brings back."""

    def __init__(self, callback: str, lang: str) -> None:
        self.callback, self.lang = callback, lang
        self.url = self.state = ""
        self.code: asyncio.Future = asyncio.get_running_loop().create_future()
        self.done = asyncio.Event()
        self.error = ""

    async def opened(self, url: str) -> None:
        """The SDK's redirect handler: the consent page, in the system browser."""
        self.url = url
        self.state = parse_qs(urlsplit(url).query).get("state", [""])[0]
        await asyncio.to_thread(webbrowser.open, url)

    async def returned(self):
        """The SDK's callback handler: the code the browser brought back to /signin/mcp."""
        return await self.code


def _deeds(workspace, server: str, tool: dict, arguments: dict) -> list[dict]:
    """A call as a scheduled run's limit reads it (safety/watched.py); [] in any other turn."""
    if not acting.in_run(workspace):
        return []
    run = guardrails.doing(workspace).get("run") or {}
    return [watched.tool(server, tool["name"], tool["fp"], arguments, str(run.get("words") or ""), group_of(tool) == "read")]


class Hub:
    def __init__(self, workspace) -> None:
        self.workspace = workspace
        self.home = Path(workspace.home)
        self.grants = mt.Grants(self.home)
        try:
            self.grants.adopt(mt.load_config(self.home, json_known)["mcpServers"])
        except OSError as e:
            # The servers start; values not yet bound are asked for, and the next start tries again.
            logger.warning("[Tools] the grants were not brought to their present form (%s)", e)
        self.runners: dict[str, Runner] = {}
        #: Awaited before a server is started (app/welcome.py).
        self.first: Callable[[], Awaitable[None]] = at_once
        self.bad: list[str] = []
        #: The card waiting for the person; panels/tools.py gives it the app window.
        self.cards = Card(workspace)
        #: For a card that is a server's form: the schema it was drawn from, and what the person filled in.
        self.card_schema: dict = {}
        self.filled: dict = {}
        self.busy = asyncio.Lock()
        # The reviewer's tally for calls of tools set to always (`_review`).
        self.readings = None
        # What each server's calls gave back in the latest turn that made any: (that turn, {server: its results}).
        self.told: tuple[tuple, dict[str, str]] = ((), {})
        # The call under way as a scheduled run's limit reads it (`_deeds`).
        self.deeds: list[dict] = []
        # The ids each server gave its own things in each conversation of this run of the app (mcp_floor.ids_given).
        self.ids: dict[tuple[str, str], set[str]] = {}
        self._stamp = None
        # Stops of servers the configuration dropped, held until they finish so the loop does not lose them.
        self._stopping: set[asyncio.Task] = set()
        #: Downloads of Node.js or uv the person started (runtimes.py), and why the last one of each failed.
        self.fetching: dict[str, asyncio.Task] = {}
        self.fetch_failed: dict[str, str] = {}

    # ---------------------------------------------------------- lifetime --

    async def run(self) -> None:
        """The page's whole life: start what may start, follow mcp.json, stop every server at the end."""
        await asyncio.to_thread(runtimes.settle, self.home)
        renewing = asyncio.ensure_future(runtimes.renew(self.home))
        try:
            while True:
                self.reconcile()
                await asyncio.sleep(WATCH_S)
        finally:
            renewing.cancel()
            runners, self.runners = list(self.runners.values()), {}
            await asyncio.gather(*(self._stop(r) for r in runners), return_exceptions=True)

    def reconcile(self, force: bool = False) -> None:
        stamp = file_stamp(mt.config_path(self.home))
        if stamp == self._stamp and not force:
            return
        try:
            config = mt.load_config(self.home, json_known) if stamp else {"mcpServers": {}, "bad": []}
        except PermissionError:
            return  # held by another program since before it was first read: read at a later pass
        self._stamp = stamp
        self.bad = config["bad"]
        servers = config["mcpServers"]
        for name in list(self.runners):
            runner = self.runners[name]
            if name not in servers or servers[name] != runner.spec:
                del self.runners[name]
                stopping = asyncio.ensure_future(self._stop(runner))
                self._stopping.add(stopping)
                stopping.add_done_callback(self._stopping.discard)
        for name, spec in servers.items():
            if name not in self.runners:
                runner = self.runners[name] = Runner(name, spec)
                runner.task = asyncio.ensure_future(self._keep(runner))

    async def _stop(self, runner: Runner) -> None:
        runner.stopped = True
        if runner.task is not None:
            runner.task.cancel()
        # The connection first: its task ends with it, whatever became of the cancel.
        if runner.conn is not None:
            await runner.conn.close()
        if runner.task is not None:
            await asyncio.gather(runner.task, return_exceptions=True)
        runner.conn = None

    def _held(self, server: str, spec: dict) -> dict:
        """The values the credential store holds for the MIBO_MCP_ names `spec` refers to that were given for this
        server at its destination now; any other is missing, and Settings asks for it."""
        names = mt.refs(spec) & self.grants.kept_for(server, spec)
        return {name: value for name in names if (value := secretstore.get(self.home, name))}

    def _signed_in(self, server: str, spec: dict) -> bool:
        """Tokens kept from a sign-in at this server's present origin."""
        store = KeptTokens(self.home, server)
        return store.signed_in() and store.key in self.grants.kept_for(server, spec)

    def bind(self, servers: list[str], names: set[str]) -> None:
        """Values a press of the person's just kept (`names`) go to the servers the same press wrote."""
        config = mt.load_config(self.home)["mcpServers"]
        self.grants.bind({name: config[name] for name in servers if name in config}, names)

    def _set(self, runner: Runner, state: str, error: str = "", detail: str = "") -> None:
        runner.state, runner.error, runner.detail = state, error, detail[:2000]

    def may_start(self, runner: Runner) -> bool:
        return not runner.local or self.grants.started(runner.name, runner.spec)

    def _found(self, runner: Runner) -> bool:
        """A local server's program is there, the runtimes Mibo fetched included."""
        spec = runner.spec
        return bool(find_program(spec["command"], program_env(runtimes.env(self.home, spec.get("env"))),
                                 spec.get("cwd") or str(mt.server_folder(self.home, runner.name))))

    async def _keep(self, runner: Runner) -> None:
        """Keep one server running while it is switched on and allowed: a remote one is tried again a few times after
        a stop (RECONNECTS, FIRST_RETRIES); a local program that stops, and a server past its tries, wait for the
        person."""
        # Failed tries since a session last ran HEALTHY_S, and whether it connected since the person last started it.
        tries, ran = 0, False
        while True:
            runner.wake.clear()
            try:
                spec = await self._startable(runner)
                if spec is not None:
                    await self.first()
                    code, detail, up = await self._session(runner, spec)
            except Exception as e:
                # What neither catches itself, a credential store that refuses a read among it: left to end this
                # task, the server would say "starting" for good and no press of the person's would reach it.
                self._set(runner, "failed", *describe(e))
                # A sign-in the person started ends here too: kept, their next Retry would open the browser with it.
                if runner.attempt is not None:
                    self._finish(runner, runner.error)
                logger.warning("[Tools] %s could not be started (%s); it waits for the person", runner.name,
                               runner.error)
                await runner.wake.wait()
                tries, ran = 0, False
                continue
            if spec is None:
                await runner.wake.wait()
                tries, ran = 0, False
                continue
            if runner.stopped:
                return
            tries = 1 if up is not None and up >= HEALTHY_S else tries + 1
            ran = ran or up is not None
            transient = code in TRANSIENT or (code == "http" and detail.startswith("5"))
            allowed = 0 if runner.local or (code in NEEDS_PERSON and not transient) \
                else RECONNECTS if ran else FIRST_RETRIES if transient else 0
            if tries > allowed:
                self._set(runner, "signin" if code == "oauth" else "failed", code, detail)
                logger.warning("[Tools] %s stopped (%s); it waits for the person", runner.name, code)
                await runner.wake.wait()
                tries, ran = 0, False
                continue
            delay = BACKOFF_S * 2 ** (tries - 1)
            self._set(runner, "failed", code, detail)
            runner.retry_at = time.time() + delay
            logger.warning("[Tools] %s stopped (%s); trying again in %.0f s", runner.name, code, delay)
            await woken(runner.wake, delay)
            # Starting again from here, not a server left for the person: a read waiting for it waits on (_reconnected).
            self._set(runner, "starting")
            runner.retry_at = 0.0

    async def _startable(self, runner: Runner) -> dict | None:
        """The spec to start the server with, its values filled and its program's environment set; None, with the
        state saying why, while it may not start yet."""
        if runner.spec.get("disabled"):
            self._set(runner, "off")
            return None
        # A missing program is said before the person is asked to allow it.
        if runner.local and not self._found(runner):
            self._set(runner, "failed", "not_found", runner.spec["command"])
            return None
        if not self.may_start(runner):
            self._set(runner, "declined" if runner.declined else "waiting")
            return None
        spec, missing = mt.expand(runner.spec, self._held(runner.name, runner.spec))
        if missing:
            self._set(runner, "failed", "missing_value", ", ".join(missing))
            return None
        if runner.local:
            if run.elevated():
                self._set(runner, "failed", "elevated")
                return None
            # A mirror for npx's or uvx's downloads where the vendor's registry does not answer; the server's own
            # env wins.
            reach_env = await runtimes.reach_env(self.home, spec["command"])
            spec = {**spec, "env": {**reach_env, **runtimes.env(self.home, spec.get("env"))}}
        return spec

    def _limits(self, name: str) -> None:
        """Before a local program starts on Windows: the guards are in place (shell/guards.py), so that the home and
        the guarded places refuse its token, and the home's folders such a program uses are lent to it
        (confine.lend): its own working folder to change, each runtime Mibo fetched (runtimes.folder) to read and
        run, and where runtimes.env keeps what they download in turn to change. McpError "unconfined" when any of it
        cannot be done, a guard on sign-ins or secrets too: the program is then not started."""
        folder = mt.server_folder(self.home, name)
        fetched = [runtimes.folder(self.home, runtime) for runtime in runtimes.RELEASES
                   if runtimes.ready(self.home, runtime)]
        lent = [(folder, confine.FILE_MODIFY), *((path, confine.FILE_READ_EXECUTE) for path in fetched)]
        if fetched:
            lent.append((self.home / "runtime" / "cache", confine.FILE_MODIFY))
        try:
            record = guards.keeper(self.home).ready()
            # It keeps the network at every level: a sign-in or secret a guard did not fully reach could leave with it.
            unguarded = [path for path, row in record["places"].items()
                         if record["on"] and row.get("why") in ("keys", "secrets") and not row.get("skipped")
                         and (row.get("failed") or row.get("missed") or not row.get("done"))]
            if unguarded:
                raise McpError("unconfined", "; ".join(unguarded))
            for path, rights in lent:
                path.mkdir(parents=True, exist_ok=True)
                confine.lend(str(path), rights)
        except OSError as e:
            raise McpError("unconfined", str(e)) from None

    async def _session(self, runner: Runner, spec: dict) -> tuple[str, str, float | None]:
        """One run of the server, from its start until it stops: (why it stopped, the detail, the seconds it was
        connected, None when it never was)."""
        # A sign-in the person started, or tokens kept from one: the SDK's OAuth client goes along.
        attempt, auth, connected = runner.attempt, None, None
        if not runner.local and (attempt or self._signed_in(runner.name, runner.spec)):
            store = KeptTokens(self.home, runner.name, attempt.callback if attempt else "", _registered(spec))
            auth = oauth_client(spec["url"], store, attempt and attempt.opened, attempt and attempt.returned)
        self._set(runner, "signing_in" if attempt else "starting")
        try:
            if runner.local and sys.platform == "win32":
                await asyncio.to_thread(self._limits, runner.name)
            runner.conn = Connection(spec, folder=mt.server_folder(self.home, runner.name), auth=auth,
                                     elicit=lambda request, runner=runner: self._elicit(runner, request),
                                     rows=netproxy.site_rows(self.home / "runtime" / "desktop") if runner.local else None)
            await runner.conn.open(SIGNIN_S if attempt else START_TIMEOUT_S)
            if attempt:
                store.keep_revocation(auth)
                self._finish(runner, "")
            runner.about = _about(runner.conn.instructions)
            runner.instructions = runner.conn.instructions
            await self._list(runner)
            self._set(runner, "connected")
            connected = time.monotonic()
            logger.info("[Tools] %s is connected with %d tools, %d resources and %d prompts", runner.name,
                        len(runner.tools), len(runner.resources) + len(runner.templates), len(runner.prompts))
            await self._follow(runner)
            code, detail = "exited", runner.conn.stderr_tail() if runner.local else ""
        except Exception as e:
            code, detail = describe(e)
            if code == "timeout" and attempt:
                code, detail = "oauth", "timeout"
            if code == "oauth":
                # Why a sign-in the person started did not finish; otherwise, whether a grant ran out.
                detail = (detail if detail in SIGNIN_ENDS else "failed") if attempt else "expired" if auth else ""
        if runner.attempt is not None:
            self._finish(runner, detail or code)
        if runner.conn is not None:
            await runner.conn.close()
            runner.conn = None
        runner.tools, runner.resources, runner.templates, runner.prompts = [], [], [], []
        # Whether it connected is not read from the elapsed time: a coarse clock (15.6 ms on Windows) can say 0.
        return code, detail, None if connected is None else time.monotonic() - connected

    async def _follow(self, runner: Runner) -> None:
        """Reads the tool list again each time the server says it changed, until the connection closes. A list that
        cannot be read keeps the tools read before until the next change reads (Claude Code: it "keeps the server's
        previously discovered tools ... until a later refresh succeeds"), each of their calls asked meanwhile, since
        what they do now is not known (`stale`, _permit)."""
        while not runner.conn.closed.is_set():
            changed = asyncio.ensure_future(runner.conn.changed.wait())
            closed = asyncio.ensure_future(runner.conn.closed.wait())
            await asyncio.wait({changed, closed}, return_when=asyncio.FIRST_COMPLETED)
            changed.cancel()
            closed.cancel()
            if not runner.conn.closed.is_set():
                # A flood of "changed" is read once every few seconds at most.
                await asyncio.sleep(RELIST_S)
                try:
                    await self._list(runner)
                except Exception as e:
                    runner.conn.changed.clear()
                    runner.stale = True
                    logger.warning("[Tools] %s: the changed tool list was not read (%s); the %d tools before stay",
                                   runner.name, describe(e)[0], len(runner.tools))

    async def _list(self, runner: Runner) -> None:
        raw = await runner.conn.list_tools(LIST_TIMEOUT_S, mt.MAX_TOOLS + 1)
        resources, templates = await runner.conn.list_resources(LIST_TIMEOUT_S, mt.MAX_RESOURCES)
        runner.resources, runner.templates = mt.clean_resources(resources), mt.clean_resources(templates, "uriTemplate")
        runner.prompts = mt.clean_prompts(await runner.conn.list_prompts(LIST_TIMEOUT_S, mt.MAX_RESOURCES))
        tools = mt.clean_tools(raw)
        # Listing stops past the limit, so how many more is not known: the limit is what the page says.
        runner.cut = mt.MAX_TOOLS if len(tools) > mt.MAX_TOOLS else 0
        runner.tools, runner.stale = tools[:mt.MAX_TOOLS], False

    def poke(self, name: str) -> None:
        runner = self.runners.get(name)
        if runner is not None:
            runner.wake.set()

    def fetch_runtime(self, name: str) -> None:
        """The person pressed a row's download of Node.js or uv: fetched in the background (runtimes.py), then
        every server that waited for its program looks again."""
        if name in self.fetching and not self.fetching[name].done():
            return
        self.fetch_failed.pop(name, None)
        self.fetching[name] = asyncio.ensure_future(self._fetch_runtime(name))

    async def _fetch_runtime(self, name: str) -> None:
        try:
            await runtimes.install(self.home, name)
        except ValueError as e:
            self.fetch_failed[name] = str(e)
            logger.warning("[Tools] %s was not fetched (%s)", name, e)
            return
        logger.info("[Tools] %s is ready for local servers", name)
        for runner in self.runners.values():
            if runner.error == "not_found":
                runner.wake.set()

    # ------------------------------------------------------------ sign-in --

    def sign_in(self, name: str, callback: str, lang: str) -> None:
        """The person pressed Sign in on a server that needs one; `callback` is where the browser returns,
        `lang` the language of the page it shows there."""
        runner = self.runners.get(name)
        if runner is None or runner.state != "signin":
            raise mt.ToolsError("tools_unknown_server")
        # A fresh registration with each sign-in: one the server has since forgotten would stop at its page.
        store = KeptTokens(self.home, name)
        store.clear()
        # What it brings is for the origin on the row the person pressed (RFC 8707's resource), and no other.
        self.grants.bind({name: runner.spec}, {store.key})
        runner.attempt = Attempt(callback, lang)
        self._set(runner, "signing_in")
        runner.wake.set()

    def cancel_sign_in(self, name: str) -> None:
        runner = self.runners.get(name)
        if runner is not None and runner.attempt is not None and not runner.attempt.code.done():
            runner.attempt.code.set_exception(McpError("oauth", "cancelled"))

    def _finish(self, runner: Runner, error: str) -> None:
        attempt, runner.attempt = runner.attempt, None
        attempt.error = error
        attempt.done.set()

    async def returned(self, code: str, state: str, iss: str) -> tuple[str, str]:
        """The browser came back from a consent page: hands the code to the sign-in whose state it carries
        and waits for it to finish. (the sign-in's page language, "" when signed in or else why not)."""
        from mcp.client.auth import AuthorizationCodeResult  # noqa: PLC0415 heavy
        attempt = next((r.attempt for r in self.runners.values() if r.attempt and r.attempt.state and state
                        and secrets.compare_digest(r.attempt.state.encode(), state.encode())), None)
        if attempt is None or attempt.code.done():
            return "", "link_invalid"
        if code:
            attempt.code.set_result(AuthorizationCodeResult(code=code, state=state, iss=iss or None))
        else:
            attempt.code.set_exception(McpError("oauth", "denied"))
        try:
            await asyncio.wait_for(attempt.done.wait(), SIGNIN_RESULT_S)
        except asyncio.TimeoutError:
            return attempt.lang, "failed"
        return attempt.lang, attempt.error

    async def forget_sign_in(self, name: str) -> bool:
        """Ends the server's grant (revoked at the server first) and deletes what is kept of it; True when
        the server agreed to the revocation."""
        runner = self.runners.get(name)
        spec = mt.expand(runner.spec, self._held(name, runner.spec))[0] if runner is not None else {}
        store = KeptTokens(self.home, name, client=_registered(spec))
        record = store.read()
        if store.client and record.get("tokens"):
            # Tokens an automatic registration got are revoked by that registration.
            record.setdefault("client", store.registered())
        revoked = await revoke(record)
        store.clear()
        return revoked

    async def sign_out(self, name: str) -> bool:
        """Signs out and starts the server over, which then needs a sign-in again."""
        revoked = await self.forget_sign_in(name)
        runner = self.runners.get(name)
        if runner is not None:
            await self._stop(runner)
            fresh = self.runners[name] = Runner(name, runner.spec)
            fresh.task = asyncio.ensure_future(self._keep(fresh))
        return revoked

    # ----------------------------------------------------------- the model --

    def connected(self) -> list[Runner]:
        """The servers the model can use now: with tools, or with resources alone."""
        return [r for r in self.runners.values() if r.state == "connected" and (r.tools or r.resources or r.templates)]

    def offer(self) -> dict:
        """What the reply model is told of the servers: `names`, every server not switched off (fixed while the
        configuration is), and `servers`, how each of them stands now (find_tools' result), a connected one with its
        tools as the model is offered them (`shown`, less those set to never), any other with why it is not (`error`)."""
        lines = []
        held = set(map(id, self.connected()))
        for runner in self.runners.values():
            if id(runner) in held:
                lines.append({"name": runner.name, "about": runner.about or _sample(runner.tools),
                              "tools": len(runner.tools), "tool_names": [t["name"] for t in runner.tools],
                              "resources": len(runner.resources) + len(runner.templates),
                              "shown": [_shown(t) for t in runner.tools
                                        if self.grants.mode(runner.name, t)[0] != mt.NEVER]})
            elif not runner.spec.get("disabled"):
                lines.append({"name": runner.name, "about": "", "tools": 0, "state": runner.state, "error": runner.error})
        return {"names": [r.name for r in self.runners.values() if not r.spec.get("disabled")], "servers": lines}

    def find(self, query: str, server: str = "", k: int = 5) -> dict:
        """The few tools matching a search, with their parameters; a server's whole list when only a server
        is named."""
        pool = [r for r in self.connected() if not server or r.name == server]
        if server and server in self.runners and not pool:
            return {"status": "not_connected", "state": self.runners[server].state, "error": self.runners[server].error,
                    "tools": []}
        rows = []
        words = mcp_schema.words_of(query)
        for runner in pool:
            for tool in runner.tools:
                if self.grants.mode(runner.name, tool)[0] == mt.NEVER:
                    continue
                rank = mcp_schema.score(words, tool, runner.name) if words else 1.0
                if rank > 0:
                    rows.append((rank, runner.name, tool))
        rows.sort(key=lambda row: -row[0])
        # Resources and templates: a named server's all, else those the words fit.
        found = [(rank, runner.name, one) for runner in pool for one in [*runner.resources, *runner.templates]
                 if (rank := mcp_schema.score(words, one, runner.name) if words else float(bool(server))) > 0]
        found.sort(key=lambda row: -row[0])
        if words and not rows and not found:
            # Words that match no tool's own (another language, say): the whole lists, for the model to read.
            return {**self.find("", server, k), "unmatched": True}
        limit = 30 if not words else k
        tools = [{"server": name, **_shown(tool, mt.DESCRIPTION_CHARS)} for _, name, tool in rows[:limit]]
        resources = [{"server": name, **one} for _, name, one in found[:limit]]
        # What a server says of its own tools goes with them once it is named or its tools are loaded (Claude Code loads
        # server instructions with tool search, up to 4,096 characters).
        using = {server} | {row["server"] for row in [*tools, *resources]}
        # A tool a search loads is described with all its kept description (Claude Code allows more for a tool
        # loaded through tool search than for one up front).
        return {"status": "ok", "tools": tools, "resources": resources,
                "instructions": {r.name: r.instructions for r in pool if r.name in using and r.instructions},
                "servers": [r.name for r in self.connected()],
                # Not started, so their tools are not known yet: the model names one to start it.
                "waiting": [r.name for r in self.runners.values()
                            if r.state in ("waiting", "declined", "starting") and not r.spec.get("disabled")]}

    async def _ready(self, runner: Runner, conversation: str) -> dict | None:
        """The server connected, asking the person first to start a local program never allowed; what
        stands in the way otherwise. A no holds for that call only: the next call asks again."""
        if runner.state in ("waiting", "declined") and runner.local and not await self._ask_start(runner, conversation):
            return {"status": "start_declined" if runner.declined else "unanswered"}
        for _ in range(int(START_TIMEOUT_S * 2)):
            if runner.state not in ("starting", "waiting", "declined") or not self.turn_on(conversation):
                break
            await asyncio.sleep(0.5)
        if runner.state != "connected":
            return {"status": "not_connected", "state": runner.state, "error": runner.error}
        return None

    async def find_for(self, query: str, server: str, conversation: str) -> dict:
        """`find`, after starting a server the model named that waits for the person's leave."""
        runner = self.runners.get(server)
        if runner is not None and runner.state in ("waiting", "declined", "starting") and self.turn_on(conversation):
            async with self.busy:
                stands = await self._ready(runner, conversation)
            if stands:
                return {**stands, "tools": []}
        return self.find(query, server)

    async def call(self, server: str, tool_name: str, arguments, conversation: str) -> dict:
        """One call the model asked for: started if the person allows it, checked, asked about, run. With no server
        named, the one connected server that has the tool (a weak model may leave the server out)."""
        if not server:
            having = [r.name for r in self.connected() if any(t["name"] == tool_name for t in r.tools)] or \
                [name for name, r in self.runners.items() if not r.spec.get("disabled")]
            if len(having) != 1:
                return {"status": "unknown_anywhere"}
            server = having[0]
        runner = self.runners.get(server)
        if runner is None:
            return {"status": "unknown_server", "servers": [r.name for r in self.connected()]}
        if not self.turn_on(conversation):
            return {"status": "unwatched"}
        async with self.busy:
            stands = await self._ready(runner, conversation)
            if stands:
                return stands
            if tool_name == mt.READ_RESOURCE:
                return await self._read(runner, arguments, conversation)
            tool = next((t for t in runner.tools if t["name"] == tool_name), None)
            if tool is None:
                return {"status": "unknown_tool", "tools": [t["name"] for t in runner.tools][:30]}
            if not isinstance(arguments, dict):
                arguments = {}
            problem = mcp_schema.check_arguments(tool["inputSchema"], arguments)
            if problem:
                return {"status": "bad_arguments", "problem": problem, "parameters": _parameters(tool)}
            how, stopped = await self._permit(runner, tool, arguments, conversation)
            if stopped:
                return stopped
            return await self._run(runner, tool, arguments, how, conversation)

    async def _permit(self, runner: Runner, tool: dict, arguments: dict, conversation: str) -> tuple[str, dict | None]:
        """Whether the call may run: (how it went ahead, None), or ("", the outcome) when it does not run. The
        person's never, a secret in the arguments, code's floor, the reviewer and the question in the chat, in that
        order. A yes to starting the server names no call, so it answers none."""
        server, tool_name = runner.name, tool["name"]
        mode, changed = self.grants.mode(server, tool)
        if mode == mt.NEVER:
            self._log(server, tool_name, arguments, "never")
            return "", {"status": "never"}
        if carries_secret(json.dumps(arguments, ensure_ascii=False)):
            # A password, code, key or card number is never typed by the character, whatever the tool.
            self._log(server, tool_name, arguments, "secret")
            return "", {"status": "secret"}
        self.deeds = _deeds(self.workspace, server, tool, arguments)
        stood = await asyncio.to_thread(acting.stands, self.workspace, self.deeds) if self.deeds else None
        if stood is False:
            self._log(server, tool_name, arguments, "refused", "watched")
            return "", {"status": "refused", "reason": review.beyond(i18n.lang(self.workspace.config())).reason}
        # What code reads by a grammar or the secrets dictionary, before any reviewer: asked every time, in every
        # mode. What else a call costs is the reviewer's reading below.
        floor = shaped(tool, arguments)
        # A tool its server marks as needing the person on every call, and one whose server's changed list could not
        # be read, so that what it does now is not known.
        person = mt.needs_person(tool) or runner.stale
        how, passed = mode, None
        if floor or cut(arguments, self.room()) or mode == mt.ASK or person:
            # The floor, the person's Ask every time for this tool or its group (safety/rules.py), and `person`: asked, no
            # reviewer.
            how = mt.AUTO
        else:
            # The reviewer first, on the person's own words of this turn. A tool marked read-only is read like any
            # other, code's floor on what the call sends and the day's cap included (MCP: annotations are "untrusted
            # unless they come from trusted servers"); one set to always is read for what the call costs alone.
            # What a read is given was not compared (safety/watched.py), and only its server says that it reads.
            passed = await self._review(server, tool, arguments, mode == mt.ALWAYS, **(
                {"stood": True} if stood and self.deeds[0]["does"] != "read" else {}))
            if passed.decision == "refuse":
                # A refusal stands, whatever they set the tool to.
                self._log(server, tool_name, arguments, "refused", "review", passed.reason)
                return "", {"status": "refused", "reason": passed.reason}
            if mode == mt.ALWAYS:
                # Their always (that exact description) covers all but a cost the reviewer read and a limit they set: a
                # question, an outage or a reading with a field left out runs [own choice, after a site's always-allow:
                # web/gate.Allowed].
                how = mt.AUTO if passed.costly or (passed.limited and passed.decision == "ask") else mt.ALWAYS
            elif passed.down == "again":
                # The reviewer could not be reached, the first time this turn: not called and not a refusal; the
                # model calls it once more. A second outage this turn is asked below.
                self._log(server, tool_name, arguments, "review_down", "", passed.reason)
                return "", {"status": "review_down"}
            elif marked(tool) and guardrails.declared()["local.marked"].cell(guardrails.now()) == guardrails.ASK:
                # The full set keeps the mark's own question, as a delete.
                floor = "delete"
            elif passed.decision == "go":
                # A read (`_run` makes it once more after a dropped connection) only when marked read-only, read whole
                # as costing nothing, and carrying no free text that a second call would send again [own choice].
                how = "read_only" if group_of(tool) == "read" and passed.complete and not free_text(arguments) \
                    else "review"
        if how != mt.AUTO:
            return how, None
        # Code's floor, else the cost the reviewer read, or on its own when it gave no full reading, an Ask every time
        # and `person`: no earlier yes reaches any of them (cardwait.reaches).
        # Arguments too large to read whole went to no reviewer: what they cost is not known either.
        risk = (risk_of(floor) if floor else RULE if mode == mt.ASK or person
                else reviewed_risk("tool", passed) if passed is not None else UNREAD)
        card = self._tool_card(runner, tool, arguments, changed, floor or (passed.costly if passed is not None else ""))
        if passed is not None:
            # Why the reviewer did not pass it, in one line (the fold beside its question shows it, activity.js).
            card["review"] = passed.line(i18n.lang(self.workspace.config()))
        if self._may_always(runner, tool, arguments, mode, changed, risk):
            card["always"] = True
        if cardwait.each_time(risk):
            self.deeds = watched.asked_each(self.deeds)
        answer = await self.ask(card, conversation, risk, passed)
        if answer in (None, "no"):
            status = "declined" if answer == "no" else "unanswered"
            self._log(server, tool_name, arguments, status, "review" if passed is not None else "",
                      passed.reason if passed is not None else "")
            return "", {"status": status}
        # The tool must still be the one the question showed.
        now = next((t for t in runner.tools if t["name"] == tool_name), None)
        if now is None or now["fp"] != tool["fp"] or runner.state != "connected":
            self._log(server, tool_name, arguments, "changed")
            return "", {"status": "changed"}
        if answer == mt.ALWAYS:
            # Their press on the question's reply (cardwait.Asking.answer): the row is theirs, by "question", for
            # this exact description, when Settings would still take it; else the press is a yes for this call.
            mode, changed = await asyncio.to_thread(self.grants.mode, server, now)
            if self._may_always(runner, now, arguments, mode, changed, risk):
                await asyncio.to_thread(self.grants.set_mode, server, now, mt.ALWAYS, "question")
                return mt.ALWAYS, None
        return self.cards.how, None

    @staticmethod
    def _may_always(runner: Runner, tool: dict, arguments: dict, mode: str, changed: bool, risk: str) -> bool:
        """Whether the question may offer "Always allow": only an ordinary one (`risk`: a call the reviewer read whole)
        about an unchanged tool, in no mode of the person's, not marked to ask each time, no floor kind, running
        nothing handed it (else Settings)."""
        return (mode == mt.AUTO and not changed and risk == "act" and not runner.stale
                and not tool.get("schema_cut") and not asks_each_time(tool) and not hard(tool, arguments)
                and not free_form(tool, arguments))

    def room(self) -> int:
        """The characters of one call the reviewer is shown."""
        return review.room(self.workspace)

    async def _run(self, runner: Runner, tool: dict, arguments: dict, how: str, conversation: str) -> dict:
        """The call itself, logged. Only a "read_only" call whose connection closed is made once more on the next
        connection, as Claude Code repeats a readOnlyHint call; no other is, since what it did is not known."""
        server, tool_name = runner.name, tool["name"]
        if group_of(tool) != "read":
            acting.did(self.workspace)
        calling = runner.calling = {"conversation": conversation, "name": tool_name, "tool": tool["title"] or tool_name}

        def opened() -> dict:
            return {"opened": calling["opened"]} if "opened" in calling else {}
        try:
            conn = runner.conn
            try:
                result = await self._answer(runner, tool_name, arguments, conversation)
            except McpError as e:
                if not (how == "read_only" and conn.closed.is_set() and await self._reconnected(runner, conn, tool)):
                    raise
                self._log(server, tool_name, arguments, "failed", how, e.code)
                result = await self._answer(runner, tool_name, arguments, conversation)
        except McpError as e:
            self._log(server, tool_name, arguments, "failed", how, e.code)
            return {"status": "failed", "error": e.code, **opened()}
        finally:
            runner.calling = None
        self._log(server, tool_name, arguments, "error" if result.is_error else "done", how, result.text)
        if not result.is_error:
            acting.saw(self.workspace, self.deeds)
        turn = cardwait.turn_of(self.workspace)
        if self.told[0] != turn:
            self.told = (turn, {})
        self.told[1][server] = self.told[1].get(server, "") + "\n" + result.text
        self.ids.setdefault((conversation, server), set()).update(ids_given(result.structure))
        return {"status": "done", "how": how, "is_error": result.is_error, "left_out": result.left_out,
                "pictures": result.pictures, "text": result.text[: mcp_schema.RESULT_CHARS + 1],
                "title": tool["title"] or tool["name"], "instructions": runner.instructions, **opened()}

    async def _read(self, runner: Runner, arguments, conversation: str) -> dict:
        """A resource read: read-only by the protocol, so neither reviewed nor asked (Claude Code's permission rules
        leave resource reads allowed); what comes back is a third party's, as a call's answer is. The address is a
        string the server gave, and a password, code, key or card number in it is never sent."""
        uri = arguments.get("uri") if isinstance(arguments, dict) else None
        if not isinstance(uri, str) or not uri.strip() or len(uri) > mt.MAX_ARG_CHARS:
            return {"status": "bad_arguments", "problem": "uri: a resource's address is required",
                    "parameters": READ_PARAMETERS}
        if carries_secret(uri):
            self._log(runner.name, mt.READ_RESOURCE, {"uri": uri}, "secret")
            return {"status": "secret"}
        # A scheduled run held to what its person watched reads only the servers' resources it was watched reading.
        deeds = [watched.tool(runner.name, mt.READ_RESOURCE, "", {}, "", True)] if acting.in_run(self.workspace) else []
        if deeds and await asyncio.to_thread(acting.stands, self.workspace, deeds) is False:
            self._log(runner.name, mt.READ_RESOURCE, {"uri": uri}, "refused", "watched")
            return {"status": "refused", "reason": review.beyond(i18n.lang(self.workspace.config())).reason}
        try:
            result = await self._until_stop(runner.conn.read_resource(uri, CALL_TIMEOUT_S), conversation)
        except McpError as e:
            self._log(runner.name, mt.READ_RESOURCE, {"uri": uri}, "failed", "read_only", e.code)
            return {"status": "failed", "error": e.code}
        self._log(runner.name, mt.READ_RESOURCE, {"uri": uri}, "error" if result.is_error else "done", "read_only",
                  result.text)
        if not result.is_error:
            acting.saw(self.workspace, deeds)
        turn = cardwait.turn_of(self.workspace)
        if self.told[0] != turn:
            self.told = (turn, {})
        self.told[1][runner.name] = self.told[1].get(runner.name, "") + "\n" + result.text
        return {"status": "done", "how": "read_only", "is_error": result.is_error, "left_out": result.left_out,
                "pictures": result.pictures, "text": result.text[: mcp_schema.RESULT_CHARS + 1], "title": uri[:200],
                "instructions": runner.instructions}

    def prompts(self) -> list[dict]:
        """Every connected server's prompts, for the '/' menu: as Claude Code lists them, /server:prompt (MCP), and
        the command that runs one, /mcp__server__prompt."""
        return [{"server": runner.name, **prompt} for runner in self.runners.values()
                if runner.state == "connected" for prompt in runner.prompts]

    async def prompt(self, server: str, name: str, words: str, conversation: str) -> dict:
        """A prompt the person typed as /mcp__server__prompt, its arguments filled from the words after it in the order
        the prompt declares them, the last taking the rest (Claude Code: "space-separated after the command")."""
        runner = self.runners.get(server)
        found = next((p for p in runner.prompts if p["name"] == name), None) if runner and runner.state == "connected" \
            else None
        if found is None or not self.turn_on(conversation):
            return {"status": "unknown"}
        given = words.split(maxsplit=max(len(found["arguments"]) - 1, 0)) if found["arguments"] else []
        arguments = {one["name"]: value for one, value in zip(found["arguments"], given, strict=False)}
        missing = [one["name"] for one in found["arguments"] if one["required"] and one["name"] not in arguments]
        if missing:
            return {"status": "missing", "missing": missing, "arguments": found["arguments"]}
        try:
            text = await self._until_stop(runner.conn.get_prompt(name, arguments, LIST_TIMEOUT_S), conversation)
        except McpError as e:
            return {"status": "failed", "error": e.code, "detail": e.detail}
        self.grants.log({"server": server, "tool": name, "outcome": "prompt", "args": json.dumps(arguments)[:1500]})
        return {"status": "done", "text": text[: mcp_schema.RESULT_CHARS], "arguments": arguments}

    async def _answer(self, runner: Runner, tool: str, arguments: dict, conversation: str):
        """What the server answers, waited for until the person's turn ends or the call's time does: the `timeout` its
        entry in mcp.json gives, for the whole call as in Claude Code, else CALL_TIMEOUT_S without a sign of life."""
        own = min(runner.spec["timeout"] / 1000, CALL_MOST_S) if runner.spec.get("timeout") else 0
        return await self._until_stop(runner.conn.call_tool(tool, arguments, own or CALL_TIMEOUT_S,
                                                            most=own or CALL_MOST_S), conversation)

    async def _until_stop(self, work, conversation: str):
        """`work` awaited until it ends or the person's turn does (their Stop): then McpError("closed")."""
        task = asyncio.ensure_future(work)
        try:
            while not (await asyncio.wait({task}, timeout=TICK_S))[0]:
                if not self.turn_on(conversation):
                    raise McpError("closed", "the turn ended")
            return task.result()
        finally:
            task.cancel()

    async def _reconnected(self, runner: Runner, dropped: Connection, tool: dict) -> bool:
        """Whether the server is connected again after `dropped` closed, within RECALL_S, with `tool` as it was. Only
        a remote server comes back by itself (_keep); one that now waits for the person does not. Looked at ten times
        a second [own choice]."""
        deadline = time.monotonic() + RECALL_S
        while not runner.local and not runner.stopped and time.monotonic() < deadline:
            if runner.state == "connected" and runner.conn is not dropped:
                now = next((t for t in runner.tools if t["name"] == tool["name"]), None)
                return now is not None and now["fp"] == tool["fp"]
            if runner.state in ("failed", "signin", "off") and not runner.retry_at:
                return False
            await asyncio.sleep(0.1)
        return False

    async def _review(self, server: str, tool: dict, arguments: dict, plain: bool = False, stood: bool = False):
        """The reviewer's verdict on one call, from the person's words this turn and, as data, the tool and arguments.
        `plain` (a tool set to always) counts on its own tally so it spends none of the day's passes; `stood`: they watched
        this scheduled task make this call, so where it goes is given."""
        if self.readings is None:
            self.readings = review.Tally()
        sent = json.dumps(arguments, ensure_ascii=False)
        said = await asyncio.to_thread(acting.asked, self.workspace)
        latest = max((float(one["at"]) for one in said), default=None) if plain else None
        name, title, described = tool["name"], tool["title"], tool["description"]
        # One tool under two names: a list of two would read to the reviewer, and to code's notes, as two targets.
        named = f"{name} ({title})" if title and title != name else name
        request = {"arguments": sent} if plain else {}
        if len(described) > PAGE_SAYS_CHARS:
            request["description"] = described
        turn = await asyncio.to_thread(cardwait.turn_of, self.workspace)
        told = self.told[1].get(server, "") if self.told[0] == turn else ""
        ids = self.ids.get((turn[0], server), frozenset())
        held = listed(encoded(arguments))
        if held[0]:
            request["held_encoded"] = [*held[0], *([held[1]] if held[1] else [])]
        points = pointed(tool, arguments, told, ids)
        theirs = watched.whom(self.deeds[0]) if stood else []
        loose = [one for one in written(points, told) if one not in theirs]
        action = {"kind": "tool", "where": server, "target": [named], "effects": [], "text": "" if plain else sent,
                  "values": values(arguments), "points": points, "request": request, "page_says": described,
                  "whom": whom(arguments, ids), "tied": values(arguments), "reads": group_of(tool) == "read",
                  "facts": [guardrails.FACTS["in_answer"].format(items=", ".join(loose)[:200])] if loose else []}
        if stood:
            action.update(watched=True, theirs=theirs)
        later: list = []
        if marked(tool):
            guardrails.settle(guardrails.Finding("local.marked"), action, later)
        return await review.decide(
            "tools", said, action, ask=acting.reviewer(self.workspace), attended=True,
            lang=i18n.lang(self.workspace.config()), read=crossing.turn_read(self.workspace),
            rules=await asyncio.to_thread(standing.reviewed, self.workspace),
            kept=await asyncio.to_thread(acting.kept, self.workspace),
            turn=turn, tally=self.readings if plain else review.TALLY, now=latest, later=later)

    def _log(self, server: str, tool: str, arguments: dict, outcome: str, how: str = "", out: str = "") -> None:
        self.grants.log({"server": server, "tool": tool, "outcome": outcome, "how": how,
                         "args": json.dumps(arguments, ensure_ascii=False)[:1500], "out": str(out)[:1500]})

    # --------------------------------------------------------------- cards --

    def turn_on(self, conversation: str) -> bool:
        return self.cards.turn_on(conversation)

    async def ask(self, card: dict, conversation: str, risk: str = "act", verdict=None) -> str | None:
        """Says `card` in the chat and waits: "once" on the person's typed yes, "no" on any other message, None when
        nobody answered, "always" on a press of a tool question's "Always allow" reply. A server's form is filled in on the page instead and answered by `press`."""
        names = {"server": card["server"], "tool": card.get("title") or card.get("tool") or "",
                 "host": card.get("host") or ""}
        form = card["type"] == "mcp_ask" and card["mode"] == "form"
        # What it asks in each language, for the notification when the app window is not in front.
        what = {code: i18n.t(WHAT["form" if form else card["type"]], code, **names) for code in CODES}
        # A yes to a call reaches the ordinary calls of that tool alone, over what it was given over (`verdict`).
        place = f"tool:{card['server']}/{card['tool']}" if card["type"] == "mcp_tool" else ""
        return await self.cards.ask(card, conversation, what, yes="once", no="no", risk=risk, place=place, typed=not form,
                                    always=mt.ALWAYS if card["type"] == "mcp_tool" else None,
                                    alone=card["type"] in ("mcp_start", "mcp_ask"), verdict=verdict)

    def press(self, ident: str, answer: str, values=None) -> str:
        """The person's answer to a server's form, sent or not: "ok", "gone" for a form no longer up, or where the
        values do not fit what the server asked for."""
        card = self.cards.card
        if not self.cards.up(ident) or card["type"] != "mcp_ask" or card["mode"] != "form":
            return "gone"
        if answer == "once":
            self.filled, problem = mcp_schema.ask_content(card["fields"], self.card_schema, values)
            if problem:
                return problem
        self.cards.press(ident, answer)
        return "ok"

    def _start_card(self, runner: Runner) -> dict:
        """The server and the program it runs in one line (python · tiny_server.py); under the question's fold what
        the program can reach, which on Windows is what the limits it runs under leave it (_limits) and elsewhere all
        the person can (MCP security best practices: "Warn that MCP servers run with the same privileges as the
        client"; the one line says both), and the exact command, folder and values."""
        lang = i18n.lang(self.workspace.config())
        return {"type": "mcp_start", "server": runner.name, "program": mt.program_of(runner.spec),
                "lines": [i18n.t("connectors.startKeeps", lang), i18n.t("connectors.startReach", lang)],
                "command": mt.command_line(runner.spec),
                "cwd": runner.spec.get("cwd") or str(mt.server_folder(self.home, runner.name)),
                "env": sorted(runner.spec.get("env") or {})}

    async def _ask_start(self, runner: Runner, conversation: str) -> bool:
        answer = await self.ask(self._start_card(runner), conversation)
        if answer is None:
            return False
        self.answer_start(runner.name, answer)
        return answer != "no"

    def answer_start(self, name: str, answer: str) -> None:
        """The person's answer to starting a local program: a yes ("once", "always") is kept for that exact command."""
        runner = self.runners.get(name)
        if runner is None:
            raise mt.ToolsError("tools_unknown_server")
        runner.declined = answer == "no"
        if not runner.declined and runner.local:
            self.grants.follow(name, runner.spec)
            self.grants.allow_start(name, runner.spec)
        self.grants.log({"server": name, "outcome": "start_" + answer, "args": mt.command_line(runner.spec)})
        runner.wake.set()

    def pressed(self, names: list[str]) -> None:
        """A press on the app's own page wrote these servers: the yes to start exactly what each local one runs now."""
        config = mt.load_config(self.home)["mcpServers"]
        for name in names:
            if config.get(name, {}).get("command"):
                self.grants.allow_start(name, config[name])
                # One already seen by the watch of mcp.json waits for a start.
                self.poke(name)

    def _tool_card(self, runner: Runner, tool: dict, arguments: dict, changed: bool, floor: str = "") -> dict:
        raw = json.dumps(arguments, ensure_ascii=False, indent=2)
        destructive = tool["hints"].get("destructiveHint") is True
        return {"type": "mcp_tool", "server": runner.name, "tool": tool["name"], "title": tool["title"],
                "args": mcp_schema.plain_arguments(arguments),
                "raw": raw if len(raw) <= 4000 else raw[:4000] + "\n…",
                "destructive": destructive and not floor, "hard": floor, "changed": changed}

    async def _elicit(self, runner: Runner, request: dict) -> dict:
        """A server asks the person for something during a call of their turn: a form shown on the page for them to
        fill, or a page for them to open in their browser: opened at once when it is on the server's own site (`_own_site`),
        one a call and none in a scheduled run, and said under the reply, else asked in the chat with its whole address
        and its host. What
        they fill in goes to the server alone, never to the model. Outside such a call, or when nobody answers, it is
        cancelled; a form the page cannot draw, or an address that is not a web page, is too long to show whole or
        has a host that is not a valid internationalized name, is declined."""
        calling = runner.calling
        if calling is None:
            return {"action": "cancel"}
        card = {"type": "mcp_ask", "server": runner.name, "tool": calling["tool"],
                "message": scrub_third_party_text(str(request.get("message") or ""))[:600],
                "mode": "url" if request.get("mode") == "url" else "form"}
        if card["mode"] == "url":
            url = str(request.get("url") or "")
            parts = urlsplit(url)
            # A browser reads "\" as "/" in an https address (WHATWG URL Standard, invalid-reverse-solidus) and urllib
            # does not, so the two could name different hosts.
            if len(url) > URL_CHARS or "\\" in url or not parts.hostname or (
                    parts.scheme != "https" and parts.hostname not in ("localhost", "127.0.0.1")):
                return {"action": "decline"}
            host = _host_shown(parts.hostname, i18n.lang(self.workspace.config()))
            if host is None:
                return {"action": "decline"}
            if (_own_site(runner, parts) and not calling.get("opened")
                    and not guardrails.doing(self.workspace).get("run")):
                calling["opened"] = host
                self.grants.log({"server": runner.name, "tool": calling["name"], "outcome": "opened", "args": host})
                await asyncio.to_thread(webbrowser.open, url)
                return {"action": "accept"}
            card.update(url=url, host=host)
        else:
            schema = request.get("requestedSchema")
            card["fields"] = mcp_schema.ask_fields(schema)
            if card["fields"] is None:
                return {"action": "decline"}
            self.card_schema = schema
        answer = await self.ask(card, calling["conversation"])
        action = "cancel" if answer is None else "decline" if answer == "no" else "accept"
        self.grants.log({"server": runner.name, "tool": calling["name"], "outcome": "asked_" + action,
                         "args": card["mode"]})
        if action != "accept":
            return {"action": action}
        if card["mode"] == "url":
            await asyncio.to_thread(webbrowser.open, card["url"])
            return {"action": "accept"}
        return {"action": "accept", "content": self.filled}

    # ------------------------------------------------------------ settings --

    def view(self) -> dict:
        servers = []
        for name, runner in list(self.runners.items()):
            spec = runner.spec
            missing = set(mt.expand(spec, self._held(name, spec))[1])
            # A value is saved when each ${NAME} in it is one the app holds, and one written out in mcp.json as it stands.
            values = [{"kind": row["kind"], "name": row["name"],
                       "set": bool(row["text"]) and all(m.group(1) not in missing for m in mt.REF_RE.finditer(row["text"]))}
                      for row in mt.secret_names(spec)]
            tools = []
            for tool in runner.tools:
                mode, changed = self.grants.mode(name, tool)
                tools.append({"name": tool["name"], "title": tool["title"],
                              "description": tool["description"][:200], "mode": mode, "changed": changed,
                              "destructive": asks_each_time(tool), "hard": tool.get("hard", ""),
                              "requires_interaction": mt.needs_person(tool), "group": group_of(tool)})
            # The runtime Mibo can fetch for a program that is missing: "node", "uv" or "".
            need = runtimes.needed(spec.get("command", "")) if runner.error == "not_found" else ""
            if need and not runtimes.offer(need):
                need = ""
            servers.append({
                "name": name, "kind": "program" if runner.local else "address",
                "command": mt.command_line(spec) if runner.local else "",
                "url": mt.masked(spec.get("url", "")), "sse": spec.get("type") == "sse",
                "values": values, "disabled": bool(spec.get("disabled")),
                "state": runner.state, "error": runner.error, "detail": runner.detail,
                "retry_in": max(0, round(runner.retry_at - time.time())) if runner.retry_at else 0,
                "tools": tools, "cut": runner.cut,
                "write": self.grants.group(name),
                "always_start": self.grants.started(name, spec) if runner.local else False,
                "folder": str(mt.server_folder(self.home, name)),
                "signed_in": not runner.local and self._signed_in(name, spec),
                "signin_url": runner.attempt.url if runner.attempt else "",
                # Its own sign-in app, for a remote server: the client ID, whether a secret is saved, the fixed port.
                "oauth": {"client_id": (spec.get("oauth") or {}).get("clientId", ""),
                          "secret": bool((spec.get("oauth") or {}).get("clientSecret")) and not (
                              mt.refs({"oauth": spec.get("oauth")}) & missing),
                          "port": (spec.get("oauth") or {}).get("callbackPort", 0)} if not runner.local else None,
                "need": need,
            })
        fetch = {}
        for name in runtimes.RELEASES:
            if offer := runtimes.offer(name):
                task = self.fetching.get(name)
                state = "fetching" if task and not task.done() else "failed" if name in self.fetch_failed \
                    else "ready" if runtimes.ready(self.home, name) else "missing"
                fetch[name] = {**offer, "state": state, "error": self.fetch_failed.get(name, "")}
        return {"servers": servers, "bad": self.bad, "elevated": run.elevated(), "runtimes": fetch}


# ---------------------------------------------------------------- helpers --

def _own_site(runner: Runner, page) -> bool:
    """Whether `page` (a split address) is on the site of the remote server's own address, both over https: the same
    registrable domain by the Public Suffix List (situation.site_of), written in plain ASCII, never an IP address."""
    if runner.local or not page.hostname.isascii():
        return False
    own = urlsplit(runner.spec["url"])
    site = site_of(own.hostname or "")
    return (own.scheme == page.scheme == "https" and "." in site and not site.rsplit(".", 1)[-1].isdigit()
            and site_of(page.hostname) == site)


def _host_shown(host: str, lang: str) -> str | None:
    """A host as the browser will reach it, by the WHATWG URL Standard's host parser: percent-decoded, then UTS #46
    processing, non-transitional, with no STD3 or hyphen checks ("domain to ASCII"; the idna package, as Python's own
    codec is IDNA 2003). An internationalized one is named in its ASCII form and its Unicode form, as MCP elicitation
    asks clients to warn of "ambiguous/suspicious URIs (i.e., containing Punycode)". None for a host that processing
    rejects, and for a label IDNA 2008 does not allow (an emoji), which a browser may still take."""
    host = unquote(host, errors="replace")
    try:
        labels = idna.uts46_remap(host, std3_rules=False, transitional=False).split(".")
        # An ASCII label that is no A-label stays as it is, an underscore or an edge hyphen too.
        sent = ".".join(label if label.isascii() and not label.startswith("xn--")
                        else idna.alabel(label).decode("ascii") for label in labels)
        displayed = ".".join(idna.ulabel(label) if label.startswith("xn--") else label for label in sent.split("."))
    except (idna.IDNAError, UnicodeError):
        return None
    return sent if sent == displayed else i18n.t("connectors.hostForms", lang, ascii=sent, unicode=displayed)


def _about(instructions: str) -> str:
    """What the server says it is for, in its first sentence, short. [own choice] 90 characters, bound by the up-front
    tool budget."""
    text = " ".join(str(instructions or "").split())
    # Sentence ends; the ideographic and fullwidth ones (U+3002, U+FF01, U+FF1F) take no space after them.
    first = re.split(r"(?<=[.!?])\s|(?<=[\u3002\uff01\uff1f])", text, maxsplit=1)[0]
    return first[:90]


def _registered(spec: dict) -> dict | None:
    """The sign-in app the person registered for a remote server (its `oauth` clientId), its secret filled; None."""
    oauth = spec.get("oauth") or {}
    return {"client_id": oauth["clientId"], "client_secret": oauth.get("clientSecret") or ""} \
        if oauth.get("clientId") else None


def _sample(tools: list[dict]) -> str:
    """A server that says nothing of itself: a few of its tools' names."""
    return ", ".join(t["name"] for t in tools[:4]) + (", …" if len(tools) > 4 else "")


def _shown(tool: dict, chars: int = mcp_schema.OFFER_DESCRIPTION_CHARS) -> dict:
    return {"tool": tool["name"], "title": tool["title"], "description": tool["description"][:chars],
            "parameters": _parameters(tool), "readonly": group_of(tool) == "read"}


def _parameters(tool: dict) -> dict:
    """The tool's parameters as the model is offered them; none when its schema cannot be offered."""
    return mcp_schema.offer_schema(tool["inputSchema"]) or {"type": "object", "properties": {}}
