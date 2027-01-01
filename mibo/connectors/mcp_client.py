"""One connection to an MCP server, on the official Python SDK (`mcp`); failures carry a short code the page words.

Elicitation goes to the caller's `elicit`; sampling and roots are not declared. On Windows a local program runs under
the app's own command limits (shell/confine.py), as MCP security practice asks; elsewhere the SDK starts it. What a
server sends is third-party material. OAuth is the SDK's client, its tokens in the credential store (KeptTokens)."""
from __future__ import annotations

import asyncio
import base64
import concurrent.futures
import contextlib
import functools
import importlib
import io
import json
import logging
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote

import anyio
import httpx
from PIL import Image

from mibo import __version__
from mibo.shell import confine, netproxy
from mibo.store import secretstore, settingsfile
from mibo.store.media import OUTSIDE_FORMATS
from mibo.system.waits import within

logger = logging.getLogger("agent.tools")

#: The longest one call may take, whatever progress its server reports. [own choice]
CALL_MOST_S = 1800.0
#: Pages of tools/list read from one server. [own choice]
MAX_LIST_PAGES = 20
#: Characters of a server's stderr kept to explain why it stopped. [own choice]
STDERR_TAIL = 1500
#: Bytes read from the end of that log to find them. [own choice]
STDERR_READ = 16384
#: Characters of a server's `instructions` kept: Claude Code's limit on server instructions (code.claude.com/docs/en/mcp,
#: "Scale with MCP tool search").
INSTRUCTIONS_CHARS = 4096
#: Seconds a local program has to exit once its stdin is closed, and again once its job is ended: the SDK's own
#: PROCESS_TERMINATION_TIMEOUT (mcp 2.3.0 client/stdio.py), after MCP lifecycle's shutdown of a stdio server (close
#: its input stream, wait for it to exit, then end it).
STOP_S = 2.0
#: Pictures of one result passed on, the long side they are shrunk to, and the largest one read.
PICTURES = 3
PICTURE_SIDE = 1280
PICTURE_BYTES = 20_000_000
#: How a structured result that fails the tool's outputSchema is named to the model ("not shown: ... content").
OFF_SCHEMA = "outputSchema-failing structured"
#: Mibo's OAuth Client ID Metadata Document, packaging/oauth/mibo-client.json published here [own choice of host].
#: MCP 2026-07-28 client registration: use it where the authorization server says client_id_metadata_document_supported,
#: else Dynamic Client Registration (deprecated, kept until a revision on or after 2027-07-28). The SDK does exactly
#: that (mcp 2.3.0: client/auth/utils.py:372-395, client/auth/oauth2.py:744-782).
CLIENT_METADATA_URL = "https://charune.com/mibo/oauth-client.json"

# What a server program may inherit besides the SDK's own short list: proxies and
# certificates, and the settings of the runtimes servers are started with.
_ENV_KEEP = frozenset({
    "PATH", "PATHEXT", "HOME", "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "USERNAME", "USER", "LOGNAME",
    "SHELL", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMW6432",
    "COMMONPROGRAMFILES", "COMMONPROGRAMFILES(X86)", "SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "COMSPEC",
    "TEMP", "TMP", "TMPDIR", "LANG", "LANGUAGE", "TZ", "TERM", "OS", "PROCESSOR_ARCHITECTURE",
    "NUMBER_OF_PROCESSORS", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "SSL_CERT_FILE",
    "SSL_CERT_DIR", "REQUESTS_CA_BUNDLE", "NODE_EXTRA_CA_CERTS", "NODE_PATH", "NVM_DIR", "NVM_HOME",
    "NVM_SYMLINK", "VOLTA_HOME", "PNPM_HOME", "CARGO_HOME", "LD_LIBRARY_PATH"})
_ENV_KEEP_PREFIXES = ("LC_", "XDG_", "UV_", "NPM_CONFIG_")
_SECRET_NAME = re.compile(r"(_KEY|_TOKEN|_SECRET)$|PASSWORD|PASSWD|SECRET|_AUTH|APIKEY")


#: The notifications that a server's lists changed, each read again (Hub._follow).
CHANGED = ("notifications/tools/list_changed", "notifications/resources/list_changed",
           "notifications/prompts/list_changed")


class McpError(Exception):
    """A failure the page names: `code` is one of not_found, exited, refused,
    timeout, oauth, http, protocol, closed, unconfined (Windows' limits for a
    local program could not be set up, so it was not started)."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code, self.detail = code, detail


@dataclass
class ToolResult:
    text: str
    is_error: bool = False
    #: Content that was neither text nor a picture kept, by its type ("audio", "image", ...).
    left_out: list = field(default_factory=list)
    #: Pictures as data URLs, shrunk (picture()).
    pictures: list = field(default_factory=list)
    #: The answer's own structure as JSON: its structured content, else its text where all of it is JSON; "" for plain text.
    structure: str = ""


def uv_dirs() -> list[Path]:
    """Where uv's own installer puts it when it is not on PATH."""
    dirs = [Path.home() / ".local" / "bin"]
    if os.name == "nt":
        dirs.append(Path.home() / ".cargo" / "bin")
    return dirs


def program_env(own: dict | None = None) -> dict:
    """What a server program starts with: what a program needs to run and find
    its tools here, never this app's own settings or anything named like a
    secret, plus the server's own `env`."""
    out = {}
    for name, value in os.environ.items():
        upper = name.upper()
        if name in settingsfile.FROM_SETTINGS or upper in settingsfile.FROM_SETTINGS or _SECRET_NAME.search(upper):
            continue
        if upper in _ENV_KEEP or upper.startswith(_ENV_KEEP_PREFIXES):
            out[name] = value
    out.update(own or {})
    return out


def find_program(command: str, env: dict | None = None, cwd: str | None = None) -> str:
    """The full path of `command`, or "" when it cannot be found. uv and uvx
    are also looked for where the installers put them; a relative path is
    taken from `cwd`."""
    if not command:
        return ""
    if cwd and not Path(command).is_absolute() and ("/" in command or "\\" in command):
        command = str(Path(cwd) / command)
    found = shutil.which(command, path=(env or {}).get("PATH") if env else None)
    if found:
        return found
    if Path(command).name in ("uv", "uvx") and not Path(command).parent.name:
        for folder in uv_dirs():
            found = shutil.which(command, path=str(folder))
            if found:
                return found
    return ""


_CMD_META = re.compile(r'([()\][%!^"`<>&|;, *?])')
# The child's own variable holding its command line, read by cmd.exe (see batch_launch).
BATCH_LINE = "MIBO_BATCH_LINE"


def _batch_arg(arg: str) -> str:
    """One argument as cmd.exe hands it to a batch file's %*: quoted for the program that reads it, then
    every cmd metacharacter escaped twice, once for the line and once for the batch file's own reading."""
    if any(c in arg for c in "\r\n\0"):
        raise McpError("not_found", "a batch program cannot take an argument that spans lines")
    quoted = re.sub(r'(\\*)"', r'\1\1\\"', arg)
    quoted = '"' + re.sub(r"(\\*)$", r"\1\1", quoted) + '"'
    return _CMD_META.sub(r"^\1", _CMD_META.sub(r"^\1", quoted))


def batch_launch(program: str, args: list, env: dict) -> tuple[str, list, dict]:
    """A .cmd or .bat shim (npx, most npm servers) run through cmd.exe with its arguments intact, `&`, `|`, `%`
    and quotes included. The SDK hands a list to CreateProcess, which cmd.exe would read with its own rules,
    so the escaped line goes in a variable of the child's and cmd.exe is given only its name."""
    comspec = env.get("COMSPEC") or os.path.join(env.get("SYSTEMROOT") or "C:\\Windows", "System32", "cmd.exe")
    line = " ".join([_CMD_META.sub(r"^\1", program), *(_batch_arg(str(a)) for a in args)])
    return comspec, ["/d", "/s", "/c", f"%{BATCH_LINE}%"], {**env, BATCH_LINE: line}


def picture(data: str) -> str:
    """A server's base64 picture as a JPEG or PNG data URL at most PICTURE_SIDE pixels on its long side, the size
    the app sends pictures to a model at; "" when it is not a picture."""
    try:
        raw = base64.b64decode(data, validate=True)
        if len(raw) > PICTURE_BYTES:
            return ""
        with Image.open(io.BytesIO(raw), formats=OUTSIDE_FORMATS) as image:
            image.seek(0)
            image.thumbnail((PICTURE_SIDE, PICTURE_SIDE))
            clear = image.mode in ("RGBA", "LA", "P")
            image = image.convert("RGBA" if clear else "RGB")
            out = io.BytesIO()
            image.save(out, "PNG" if clear else "JPEG", quality=80)
    except (ValueError, OSError, Image.DecompressionBombError):
        return ""
    return f"data:image/{'png' if clear else 'jpeg'};base64,{base64.b64encode(out.getvalue()).decode()}"


def result_of(raw: dict, off_schema: bool = False) -> ToolResult:
    """A tools/call result: its text, and up to PICTURES of its pictures shrunk for a model that takes them;
    anything else is named, not passed on, as is structured content that failed the tool's outputSchema."""
    texts, pictures, left_out = [], [], []
    for item in raw.get("content") or ():
        kind = item.get("type") if isinstance(item, dict) else None
        # A picture comes as image content, or as a resource holding an image's bytes.
        held = (item.get("resource") or {}) if kind == "resource" else item
        data = held.get("data" if kind == "image" else "blob") if kind in ("image", "resource") else None
        shown = picture(data) if isinstance(data, str) and str(held.get("mimeType") or "").startswith("image/") \
            and len(pictures) < PICTURES else ""
        if kind == "text" and isinstance(item.get("text"), str):
            texts.append(item["text"])
        elif kind == "resource" and isinstance(held.get("text"), str):
            texts.append(held["text"])
        elif shown:
            pictures.append(shown)
        else:
            left_out.append(str(kind or "unknown")[:32])
    structured = raw.get("structuredContent")
    if structured is not None and off_schema:
        # MCP 2026-07-28 tools: "Validate tool results before passing to LLM". First, so the line's cap keeps it.
        left_out.insert(0, OFF_SCHEMA)
    elif not texts and structured is not None:
        # The spec asks servers to send it as text as well; some do not.
        texts.append(json.dumps(structured, ensure_ascii=False))
    try:
        held = [structured] if structured is not None and not off_schema else [
            json.loads(one) for text in texts for one in (text.splitlines() if re.match(r"\{.*\}\s*\n\s*\{", text) else [text]) if one.strip()]
    except ValueError:
        held = []
    return ToolResult("\n".join(texts), bool(raw.get("isError")), left_out, pictures, json.dumps(held) if held else "")


class _ReadWatch:
    """The session's read stream, which sets `closed` when the server's side ends."""

    def __init__(self, stream, closed: asyncio.Event) -> None:
        self._stream, self._closed = stream, closed

    async def receive(self):
        try:
            return await self._stream.receive()
        except (anyio.EndOfStream, anyio.ClosedResourceError, anyio.BrokenResourceError):
            self._closed.set()
            raise

    def __aiter__(self):
        return self

    async def __anext__(self):
        try:
            return await self.receive()
        except (anyio.EndOfStream, anyio.ClosedResourceError):
            raise StopAsyncIteration from None

    async def __aenter__(self):
        await self._stream.__aenter__()
        return self

    async def __aexit__(self, *exc):
        self._closed.set()
        return await self._stream.__aexit__(*exc)

    def __getattr__(self, name):
        return getattr(self._stream, name)


@contextlib.asynccontextmanager
async def _watched(transport, closed: asyncio.Event):
    async with transport as (read, write):
        yield _ReadWatch(read, closed), write


async def _exits(process, seconds: float) -> bool:
    """Whether a started program ended within `seconds`, looked at as often as the SDK looks (its
    _EXIT_POLL_INTERVAL)."""
    deadline = time.monotonic() + seconds
    while process.poll() is None:
        if time.monotonic() >= deadline:
            return False
        await asyncio.sleep(0.01)
    return True


def _unclaimed(started: asyncio.Future) -> None:
    """A program whose start finished after its caller was cancelled: ended at once."""
    if not started.cancelled() and started.exception() is None:
        _, job = started.result()
        job.end()
        job.close()


@contextlib.asynccontextmanager
async def held_client(line: str, cwd: str, env: dict, errlog):
    """A local program under Windows' limits (shell/confine.py), stderr to `errlog`, yielding the two streams the SDK's
    stdio_client would; McpError "unconfined" when the limits cannot be set up. The pipes get threads of their own, as a
    pipe read cannot be cancelled. On exit its stdin is closed, it gets STOP_S seconds to exit, then its job ends."""
    import mcp_types as types  # noqa: PLC0415 heavy
    from mcp.shared.message import SessionMessage  # noqa: PLC0415 heavy

    loop = asyncio.get_running_loop()
    starting = loop.run_in_executor(None, functools.partial(confine.start, line, cwd, env, "change", server=True,
                                                            errors=errlog.fileno()))
    try:
        process, job = await asyncio.shield(starting)
    except asyncio.CancelledError:
        starting.add_done_callback(_unclaimed)
        raise
    except confine.Unconfined as e:
        raise McpError("unconfined", str(e)) from None
    to_session, read_stream = anyio.create_memory_object_stream(0)
    write_stream, from_session = anyio.create_memory_object_stream(0)
    outbox: queue.SimpleQueue = queue.SimpleQueue()

    async def deliver(text: str) -> None:
        try:
            message = SessionMessage(types.jsonrpc_message_adapter.validate_json(text, by_name=False))
        except ValueError as e:
            message = e
        await to_session.send(message)

    def hang_up() -> None:
        # The session sees the connection end; nothing to tell once the loop itself has closed.
        with contextlib.suppress(RuntimeError):
            loop.call_soon_threadsafe(to_session.close)

    def read() -> None:
        listening = True
        with contextlib.suppress(OSError, ValueError):
            for raw in process.stdout:
                # Past the session's end the rest is read and dropped, so the program never waits on a full pipe.
                if listening:
                    handing = deliver(raw.decode("utf-8", "replace"))
                    try:
                        asyncio.run_coroutine_threadsafe(handing, loop).result()
                    except (anyio.ClosedResourceError, anyio.BrokenResourceError, concurrent.futures.CancelledError,
                            RuntimeError):
                        handing.close()
                        listening = False
        hang_up()
        process.stdout.close()

    def write() -> None:
        with contextlib.suppress(OSError, ValueError):
            while (data := outbox.get()) is not None:
                process.stdin.write(data)
                process.stdin.flush()
        # A program that takes no more input is hung up on, where a call to it would wait for good.
        hang_up()
        with contextlib.suppress(OSError, ValueError):
            process.stdin.close()

    async def forward() -> None:
        try:
            async with from_session:
                async for message in from_session:
                    outbox.put((message.message.model_dump_json(by_alias=True, exclude_unset=True) + "\n").encode())
        finally:
            # After the last message: the writer closes the program's stdin.
            outbox.put(None)

    for work in (read, write):
        threading.Thread(target=work, name=f"mcp-{work.__name__}-{process.pid}", daemon=True).start()
    async with anyio.create_task_group() as tasks:
        tasks.start_soon(forward)
        try:
            yield read_stream, write_stream
        finally:
            # Finished even when the caller is cancelled, or the program would be left running.
            with anyio.CancelScope(shield=True):
                read_stream.close()
                write_stream.close()
                if not await _exits(process, STOP_S):
                    job.end()
                    await _exits(process, STOP_S)
                # Closing the job ends what the program started and left behind.
                job.close()
            tasks.cancel_scope.cancel()


def _flat(error: BaseException) -> BaseException:
    """The first real failure inside an exception group (anyio's task groups raise them)."""
    while getattr(error, "exceptions", None):
        error = error.exceptions[0]
    return error


class Connection:
    """One server, held open by a task of its own: a program (`command`, `args`, `env`, `cwd`) or an address
    (`url`, `headers`). `closed` is set when it ends for any reason; `changed` when it says its tools changed."""

    def __init__(self, spec: dict, *, folder: Path, auth=None, elicit=None, rows=None) -> None:
        self.spec = spec
        self.folder = Path(folder)
        #: The person's site rows, for a program's lease of the network filter (shell/netproxy.py), or None.
        self.rows = rows
        #: The OAuth client of a remote server that signs in (oauth_client), or None.
        self.auth = auth
        #: Answers what the server asks the person during a call: async (the request as a dict) -> the
        #: ElicitResult as a dict. Without it elicitation is not declared.
        self.elicit = elicit
        #: Seconds of the call under way spent waiting for the person, which its time limit does not count.
        self.waited = 0.0
        self.asking = False
        #: Whether the result of the call under way failed the check against the tool's outputSchema.
        self.off_schema = False
        self.closed = asyncio.Event()
        self.changed = asyncio.Event()
        self.client = None
        self.instructions = ""
        self.server_name = ""
        #: What the server offers of tools, resources and prompts, by its declared capabilities.
        self.offers: frozenset = frozenset()
        self.last_status = 0
        self._stop = asyncio.Event()
        self._task: asyncio.Task | None = None

    @property
    def stderr_path(self) -> Path:
        return self.folder / "stderr.log"

    def stderr_tail(self) -> str:
        # Only its end is read: the program writes the log for as long as it runs, and this is called on the loop.
        try:
            with open(self.stderr_path, "rb") as log:
                log.seek(max(0, log.seek(0, os.SEEK_END) - STDERR_READ))
                text = log.read().decode("utf-8", errors="replace")
        except OSError:
            return ""
        lines = [line.rstrip() for line in text.splitlines() if line.strip()]
        return "\n".join(lines)[-STDERR_TAIL:]

    @contextlib.asynccontextmanager
    async def _stdio(self, params):
        """The program's pipes, its stderr kept in the server's folder until it has exited."""
        from mcp.client.stdio import stdio_client  # noqa: PLC0415 heavy
        with open(self.stderr_path, "w", encoding="utf-8", errors="replace") as errlog:
            async with stdio_client(params, errlog=errlog) as streams:
                yield streams

    @contextlib.asynccontextmanager
    async def _held(self, line: str, cwd: str, env: dict):
        """The same for a program under Windows' limits (held_client)."""
        with open(self.stderr_path, "wb") as errlog:
            async with held_client(line, cwd, env, errlog) as streams:
                yield streams

    def _transport(self, stack: contextlib.AsyncExitStack):
        import httpx2  # noqa: PLC0415 heavy
        from mcp.client.stdio import StdioServerParameters  # noqa: PLC0415 heavy
        from mcp.client.streamable_http import streamable_http_client  # noqa: PLC0415 heavy
        from mcp.shared._httpx_utils import create_mcp_http_client  # noqa: PLC0415 heavy

        if self.spec.get("command"):
            env = program_env(self.spec.get("env"))
            if self.rows:
                # A proxy their own settings or the server's name is kept: theirs may be the only way out.
                lease = stack.enter_context(netproxy.app().lease(self.spec["command"], self.rows, only_denials=True))
                env = {**lease.env(), **env}
            cwd = self.spec.get("cwd") or str(self.folder)
            program = find_program(self.spec["command"], env, cwd)
            if not program:
                raise McpError("not_found", self.spec["command"])
            self.folder.mkdir(parents=True, exist_ok=True)
            args = list(self.spec.get("args") or [])
            if os.name == "nt" and Path(program).suffix.lower() in (".cmd", ".bat"):
                program, args, env = batch_launch(program, args, env)
            if sys.platform == "win32":
                return self._held(subprocess.list2cmdline([program, *map(str, args)]), cwd, env)
            params = StdioServerParameters(command=program, args=args, env=env, cwd=cwd,
                                           encoding_error_handler="replace")
            return self._stdio(params)

        headers = dict(self.spec.get("headers") or {})
        if self.spec.get("type") == "sse":
            from mcp.client.sse import sse_client  # noqa: PLC0415 heavy
            return sse_client(self.spec["url"], headers=headers, auth=self.auth, sse_read_timeout=CALL_MOST_S)

        async def note(response) -> None:
            self.last_status = response.status_code
        client = create_mcp_http_client(headers=headers, auth=self.auth)
        # The SDK's own 300 s would end a call whose server works in silence before the call's limit does.
        client.timeout = httpx2.Timeout(client.timeout.connect, read=CALL_MOST_S)
        client.event_hooks["response"].append(note)
        stack.push_async_callback(client.aclose)
        return streamable_http_client(self.spec["url"], http_client=client)

    async def _on_message(self, message) -> None:
        import mcp_types as types  # noqa: PLC0415 heavy
        if isinstance(message, types.ServerNotification) and getattr(message, "method", "") in CHANGED:
            self.changed.set()

    async def _on_elicit(self, context, params):
        """The server asks the person for something (a form, or a page to open): `elicit` answers."""
        import mcp_types as types  # noqa: PLC0415 heavy
        began, self.asking = time.monotonic(), True
        try:
            answer = await self.elicit(params.model_dump(by_alias=True, mode="json", exclude_none=True))
        finally:
            self.asking = False
            self.waited += time.monotonic() - began
        return types.ElicitResult(**answer)

    async def _check(self, check, name: str, result) -> None:
        """The SDK's check of a result against the tool's outputSchema (MCP 2026-07-28 tools: "Clients SHOULD
        validate structured results against this schema"). It raises RuntimeError on a failure, which would lose
        the result of a tool that did run (mcp 2.3.0 client/session.py:1118-1154): noted for result_of instead."""
        try:
            await check(name, result)
        except RuntimeError as e:
            self.off_schema = True
            logger.debug("[Tools] the result of %s fails its outputSchema: %s", name, str(e)[:300])

    async def _hold(self, ready: asyncio.Future) -> None:
        # Loaded on a thread of its own: on the loop, the page's server would stand still for as long.
        await asyncio.to_thread(importlib.import_module, "mcp")
        from mcp import Client  # noqa: PLC0415 heavy
        from mcp_types import Implementation  # noqa: PLC0415 heavy
        try:
            async with contextlib.AsyncExitStack() as stack:
                transport = _watched(self._transport(stack), self.closed)
                client = Client(transport, mode="auto", cache=None, message_handler=self._on_message,
                                elicitation_callback=self._on_elicit if self.elicit else None,
                                client_info=Implementation(name="Mibo", version=__version__))
                await stack.enter_async_context(client)
                client.session.validate_tool_result = functools.partial(self._check,
                                                                        client.session.validate_tool_result)
                self.client = client
                self.instructions = str(client.instructions or "")[:INSTRUCTIONS_CHARS]
                self.server_name = str(getattr(client.server_info, "name", "") or "")[:80]
                offered = client.server_capabilities
                self.offers = frozenset(kind for kind in ("tools", "resources", "prompts")
                                        if getattr(offered, kind, None) is not None)
                ready.set_result(None)
                stop = asyncio.ensure_future(self._stop.wait())
                gone = asyncio.ensure_future(self.closed.wait())
                try:
                    await asyncio.wait({stop, gone}, return_when=asyncio.FIRST_COMPLETED)
                finally:
                    stop.cancel()
                    gone.cancel()
        except BaseException as e:
            if not ready.done():
                ready.cancel() if isinstance(e, asyncio.CancelledError) else ready.set_exception(e)
            elif not isinstance(e, asyncio.CancelledError):
                logger.debug("[Tools] a session ended: %r", _flat(e))
        finally:
            self.client = None
            self.closed.set()

    async def open(self, timeout: float) -> None:
        """Start the program or reach the address, and finish the handshake; raises McpError."""
        ready = asyncio.get_running_loop().create_future()
        # Read once here, so a failure that lands after a stop is not reported as never read.
        ready.add_done_callback(lambda f: f.cancelled() or f.exception())
        self._task = asyncio.ensure_future(self._hold(ready))
        try:
            await within(asyncio.shield(ready), timeout)
        except asyncio.TimeoutError:
            await self.close()
            raise McpError("timeout", f"{timeout:g} s") from None
        except BaseException as e:
            await self.close()
            raise self.failure(e) from None

    def failure(self, error: BaseException) -> McpError:
        """Any failure as an McpError, with the server's own words where there are some."""
        error = _flat(error)
        if isinstance(error, McpError):
            return error
        from mcp.client.auth import OAuthFlowError, OAuthRegistrationError  # noqa: PLC0415 heavy
        from mcp.shared.exceptions import MCPError  # noqa: PLC0415 heavy
        if isinstance(error, OAuthRegistrationError):
            return McpError("oauth", "registration")
        if isinstance(error, OAuthFlowError):
            return McpError("oauth", str(error)[:300])
        # The SSE transport's client is the SDK's own, so its answer is read from the error.
        status = self.last_status or getattr(getattr(error, "response", None), "status_code", 0)
        has_key = any(k.lower() == "authorization" or _SECRET_NAME.search(k.upper().replace("-", "_"))
                      for k in self.spec.get("headers") or {})
        if (status == 401 or status == 403) and not has_key:
            return McpError("oauth", str(status))
        if status >= 400:
            return McpError("http", str(status))
        name = type(error).__name__
        if self.spec.get("command"):
            tail = self.stderr_tail()
            if isinstance(error, FileNotFoundError):
                return McpError("not_found", self.spec["command"])
            if tail or isinstance(error, (MCPError, OSError)) or "Closed" in name:
                return McpError("exited", tail or str(error)[:300])
        if "Connect" in name or isinstance(error, ConnectionError):
            return McpError("refused", str(error)[:300])
        if isinstance(error, (asyncio.TimeoutError, TimeoutError)):
            return McpError("timeout", "")
        if isinstance(error, MCPError):
            return McpError("protocol", str(error)[:300])
        logger.debug("[Tools] unexpected failure: %r", error, exc_info=error)
        return McpError("protocol", name)

    async def _pages(self, method: str, field: str, timeout: float, limit: int) -> list[dict]:
        """Every item a list method gives, page by page, up to `limit`; plain dicts as the wire has them."""
        items: list[dict] = []
        cursor = None
        for _ in range(MAX_LIST_PAGES):
            page = await within(getattr(self._client(), method)(cursor=cursor), timeout)
            items += [one.model_dump(by_alias=True, mode="json", exclude_none=True) for one in getattr(page, field)]
            cursor = page.next_cursor
            if not cursor or len(items) >= limit:
                break
        return items[:limit]

    async def list_tools(self, timeout: float, limit: int) -> list[dict]:
        """Every tool the server lists, up to `limit`; none from a server that declares no tools."""
        tools = await self._pages("list_tools", "tools", timeout, limit) if "tools" in self.offers else []
        self.changed.clear()
        return tools

    async def list_resources(self, timeout: float, limit: int) -> tuple[list[dict], list[dict]]:
        """(its resources, its resource templates), up to `limit` each; none from a server that declares no resources."""
        if "resources" not in self.offers:
            return [], []
        return (await self._pages("list_resources", "resources", timeout, limit),
                await self._pages("list_resource_templates", "resource_templates", timeout, limit))

    async def list_prompts(self, timeout: float, limit: int) -> list[dict]:
        if "prompts" not in self.offers:
            return []
        return await self._pages("list_prompts", "prompts", timeout, limit)

    async def read_resource(self, uri: str, timeout: float) -> ToolResult:
        """One resource's contents as a tool's answer is read: its text, and its pictures shrunk."""
        try:
            raw = await within(self._client().read_resource(uri), timeout)
        except asyncio.TimeoutError:
            raise McpError("timeout", f"{timeout:g} s") from None
        except Exception as e:
            from mcp.shared.exceptions import MCPError  # noqa: PLC0415 heavy
            if isinstance(_flat(e), MCPError) and not self.closed.is_set():
                return ToolResult(str(_flat(e))[:1000], True)
            raise self.failure(e) from None
        contents = [{"type": "resource", "resource": one.model_dump(by_alias=True, mode="json", exclude_none=True)}
                    for one in raw.contents]
        return await asyncio.to_thread(result_of, {"content": contents})

    async def get_prompt(self, name: str, arguments: dict, timeout: float) -> str:
        """A prompt's messages as one text, each after its role; McpError where the server refuses it."""
        try:
            raw = await within(self._client().get_prompt(name, arguments), timeout)
        except asyncio.TimeoutError:
            raise McpError("timeout", f"{timeout:g} s") from None
        except Exception as e:
            from mcp.shared.exceptions import MCPError  # noqa: PLC0415 heavy
            failure = _flat(e)
            raise (McpError("protocol", str(failure)[:300]) if isinstance(failure, MCPError) and not self.closed.is_set()
                   else self.failure(e)) from None
        said = [(one.role, result_of({"content": [one.content.model_dump(by_alias=True, mode="json", exclude_none=True)]}).text)
                for one in raw.messages]
        return "\n\n".join(f"{role}: {text}" for role, text in said if text)

    async def call_tool(self, name: str, arguments: dict, timeout: float, most: float = CALL_MOST_S) -> ToolResult:
        """One call, given `timeout` seconds from its start or the server's last progress notice, and `most` in all,
        besides the time the person spends on what the server asks them.
        McpError "closed" when the connection ended before the answer, whatever ended it: the tool may have run."""
        self.waited, self.off_schema = 0.0, False
        began = heard = time.monotonic()

        async def progress(done: float, total: float | None, message: str | None) -> None:
            nonlocal heard
            heard = time.monotonic()
        call = asyncio.ensure_future(self._client().call_tool(name, arguments, progress_callback=progress))
        try:
            while not call.done():
                left = min(heard + timeout, began + most) + self.waited - time.monotonic()
                if left <= 0 and not self.asking:
                    raise McpError("timeout", f"{time.monotonic() - began - self.waited:.0f} s")
                await asyncio.wait({call}, timeout=max(left, 0.5))
            raw = call.result()
        except McpError:
            raise
        except Exception as e:
            from mcp.shared.exceptions import MCPError  # noqa: PLC0415 heavy
            if isinstance(_flat(e), MCPError) and not self.closed.is_set():
                # The server answered the call with an error of its own: the call failed, not the server.
                return ToolResult(str(_flat(e))[:1000], True)
            failure = self.failure(e)
            raise (McpError("closed", failure.detail) if self.closed.is_set() else failure) from None
        finally:
            call.cancel()
        # Pictures are shrunk off the loop.
        return await asyncio.to_thread(result_of, raw.model_dump(by_alias=True, mode="json", exclude_none=True),
                                       self.off_schema)

    def _client(self):
        if self.client is None:
            raise McpError("closed")
        return self.client

    async def close(self) -> None:
        self._stop.set()
        task, self._task = self._task, None
        if task is not None and not task.done():
            try:
                await asyncio.wait_for(asyncio.shield(task), 8)
            except Exception:
                task.cancel()
        self.closed.set()


# ------------------------------------------------------------------ sign-in --

class KeptTokens:
    """The SDK's TokenStorage for one server, as one entry of the credential store:
    {"tokens", "expires_at", "client", "revoke", "redirect"}. `client` is a sign-in app the person registered with the
    service ({"client_id", "client_secret"}), used in place of a registration."""

    def __init__(self, home: Path, server: str, redirect: str = "", client: dict | None = None) -> None:
        self.home, self.key, self.redirect, self.client = home, f"MIBO_OAUTH_{server}", redirect, client

    def read(self) -> dict:
        # A record cut short (the app closed between the parts of a write) reads as signed out: signing in again
        # writes it whole.
        try:
            kept = json.loads(secretstore.get(self.home, self.key) or "{}")
        except ValueError:
            return {}
        return kept if isinstance(kept, dict) else {}

    def _write(self, **changes) -> None:
        secretstore.put(self.home, self.key, json.dumps({**self.read(), **changes}))

    def clear(self) -> None:
        secretstore.delete(self.home, self.key)

    def signed_in(self) -> bool:
        return bool(self.read().get("tokens"))

    async def get_tokens(self):
        from mcp.shared.auth import OAuthToken  # noqa: PLC0415 heavy
        tokens = self.read().get("tokens")
        return OAuthToken.model_validate(tokens) if tokens else None

    async def set_tokens(self, tokens) -> None:
        self._write(tokens=tokens.model_dump(mode="json", exclude_none=True),
                    expires_at=time.time() + tokens.expires_in if tokens.expires_in else None,
                    **({"redirect": self.redirect} if self.redirect else {}))

    def registered(self) -> dict:
        """The person's own sign-in app as a client record: a secret is sent with HTTP Basic, which RFC 6749 2.3.1 says
        every authorization server must take; none makes it a public client."""
        secret = self.client.get("client_secret") or ""
        # Tokens kept from an automatic registration, made before the app was entered, carry its callback alone.
        kept = self.read()
        redirect = self.redirect or kept.get("redirect") or kept["client"]["redirect_uris"][0]
        return {"client_id": self.client["client_id"], "redirect_uris": [redirect],
                "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"],
                "token_endpoint_auth_method": "client_secret_basic" if secret else "none",
                **({"client_secret": secret} if secret else {})}

    async def get_client_info(self):
        from mcp.shared.auth import OAuthClientInformationFull  # noqa: PLC0415 heavy
        if self.client:
            return OAuthClientInformationFull.model_validate(self.registered())
        client = self.read().get("client")
        # A registration made for another callback address is made again.
        if not client or (self.redirect and self.redirect not in (client.get("redirect_uris") or [])):
            return None
        return OAuthClientInformationFull.model_validate(client)

    async def set_client_info(self, client_info) -> None:
        self._write(client=client_info.model_dump(mode="json", exclude_none=True))

    def keep_revocation(self, provider) -> None:
        """Where the grant is ended on signing out, from the metadata the sign-in found."""
        metadata = provider.context.oauth_metadata
        if metadata is not None and metadata.revocation_endpoint:
            self._write(revoke=str(metadata.revocation_endpoint))


def oauth_client(url: str, storage: KeptTokens, redirect_handler=None, callback_handler=None):
    """The SDK's OAuth client for `url`. Without handlers, a server that wants a new sign-in fails (the SDK
    refuses an authorization with no handler) instead of opening anything: only a sign-in the person
    started opens a browser."""
    from mcp.client.auth import OAuthClientProvider  # noqa: PLC0415 heavy
    from mcp.shared.auth import OAuthClientMetadata  # noqa: PLC0415 heavy

    class Provider(OAuthClientProvider):
        async def _initialize(self) -> None:
            await super()._initialize()
            # The SDK does not keep when a stored token expires: without it, a token from before a restart
            # is sent stale and ends in a new sign-in where a refresh would do.
            self.context.token_expiry_time = storage.read().get("expires_at")

    # Kept tokens always come with the registration, or the callback, they were made for.
    kept = storage.read()
    redirect = storage.redirect or kept.get("redirect") or kept["client"]["redirect_uris"][0]
    # What dynamic registration sends; packaging/oauth/mibo-client.json says the same.
    metadata = OAuthClientMetadata(client_name="Mibo", redirect_uris=[redirect],
                                   grant_types=["authorization_code", "refresh_token"], response_types=["code"])
    return Provider(url, metadata, storage, redirect_handler=redirect_handler, callback_handler=callback_handler,
                    client_metadata_url=CLIENT_METADATA_URL)


async def revoke(record: dict) -> bool:
    """Asks the server to end the grant (RFC 7009), the refresh token first; True when it agreed."""
    url, client, tokens = record.get("revoke"), record.get("client") or {}, record.get("tokens") or {}
    if not url or not tokens:
        return False
    agreed = True
    async with httpx.AsyncClient(timeout=10) as http:
        for hint in ("refresh_token", "access_token"):
            if not tokens.get(hint):
                continue
            data, headers = {"token": tokens[hint], "token_type_hint": hint,
                             "client_id": client.get("client_id", "")}, {}
            secret = client.get("client_secret")
            if secret and client.get("token_endpoint_auth_method") == "client_secret_basic":
                pair = f"{quote(data['client_id'], safe='')}:{quote(secret, safe='')}"
                headers["Authorization"] = "Basic " + base64.b64encode(pair.encode()).decode()
            elif secret:
                data["client_secret"] = secret
            try:
                answer = await http.post(url, data=data, headers=headers)
            except httpx.HTTPError:
                return False
            agreed = agreed and answer.status_code == 200
    return agreed


def describe(error: BaseException) -> tuple[str, str]:
    """(code, detail) of any failure to reach a server."""
    error = _flat(error)
    if isinstance(error, McpError):
        return error.code, error.detail
    if isinstance(error, asyncio.TimeoutError):
        return "timeout", ""
    return "protocol", type(error).__name__
