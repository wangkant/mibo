"""MCP servers as people already have them: the configuration, its secrets, the tools and the person's choices.

`<home>/mcp.json` in Claude Desktop's shape; env and header values are MIBO_MCP_<SERVER>_<NAME> in the credential
store, never shown, sent to the model or passed to another server; a missing `${NAME}` is asked for in Settings, never
read from app settings. A value is bound to its server's origin or start key, a tool to a hash of its description."""
from __future__ import annotations

import hashlib
import json
import re
import shlex
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

from mibo.connectors.mcp_floor import asks_each_time, group_of, hard
from mibo.safety.rules import Rules, strongest
from mibo.store.appfiles import json_to_change, read_json
from mibo.store.storage import atomic_write_text, read_text_waiting
from mibo.text.textproc import scrub_third_party_text

CONFIG_FILE = "mcp.json"
GRANTS_FILE = "mcp-grants.json"
LOG_FILE = "mcp-log.jsonl"
SECRET_PREFIX = "MIBO_MCP_"
#: Where mcp_client.KeptTokens keeps a server's sign-in.
SIGN_IN_PREFIX = "MIBO_OAUTH_"
#: mcp-grants.json's form: 2 binds each value to its server and destination, and a start key covers values.
GRANTS_FORM = 2
#: [own choice]
MAX_SERVERS = 30
#: Tools kept per server: a server listing more is cut here (and says so in Settings). [own choice] Claude Code
#: "doesn't impose a fixed per-server tool cap".
MAX_TOOLS = 200
NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,39}")
# The MCP tools specification: letters, digits, underscore, hyphen and dot "SHOULD be the only allowed characters".
TOOL_NAME_RE = re.compile(r"[A-Za-z0-9_.-]{1,128}")
ENV_NAME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,127}")
HEADER_NAME_RE = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]{1,128}")
REF_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}")
MAX_ARGS, MAX_ARG_CHARS, MAX_VALUE_CHARS, MAX_PAIRS = 64, 4096, 8192, 64
#: A tool's description as kept, and as a tool loaded through find_tools is described. [own choice] for small windows
#: (Claude Code: 16,384 characters for a tool loaded through tool search).
DESCRIPTION_CHARS = 1000
SCHEMA_CHARS = 20_000
#: Lines of the call log kept once it passes 2 MB. [own choice]
LOG_KEPT = 500
#: Resources, resource templates and prompts kept per server. [own choice], as MAX_TOOLS.
MAX_RESOURCES = 200
#: The name use_tool reads a resource by: the MCP method's own, which no tool's name can be (TOOL_NAME_RE).
READ_RESOURCE = "resources/read"
#: MCP Apps' pages for a host to draw, left out of what the model is offered, as Claude Code leaves them out of its
#: resource list (code.claude.com/docs/en/mcp, "Use MCP resources").
UI_SCHEME, UI_TYPE = "ui://", "text/html;profile=mcp-app"
#: The highest port a fixed sign-in callback may take (RFC 6335).
PORT_MOST = 65535
#: A server's mark on a tool that needs the person on every call; Claude Code "shows that tool's permission prompt on
#: every call ... and doesn't offer a "don't ask again" option for it" (code.claude.com/docs/en/mcp).
PERSON_META = "anthropic/requiresUserInteraction"
# auto: a tool in the read group (group_of) runs; any other, the reviewer (safety/review.py) looks first and the chat asks
# only where it does not pass. always; ask (every call asked, no reviewer: Claude's connectors' "Needs approval"); never.
AUTO, ALWAYS, ASK, NEVER = "auto", "always", "ask", "never"
MODES = (AUTO, ALWAYS, ASK, NEVER)
# A mode as a connector row's decision in the rule table (safety/rules.py), and back.
DECISION_OF = {ALWAYS: "allow", ASK: "ask", NEVER: "deny"}
MODE_OF = {decision: mode for mode, decision in DECISION_OF.items()}


class ToolsError(ValueError):
    """A refusal the page names; `str()` is its code."""


# ------------------------------------------------------------------ files --

def config_path(home: Path) -> Path:
    return Path(home) / CONFIG_FILE


def desktop_dir(home: Path) -> Path:
    return Path(home) / "runtime" / "desktop"


def server_folder(home: Path, name: str) -> Path:
    """A local server's own working folder, and where its stderr is kept."""
    return Path(home) / "runtime" / "mcp" / name


def _raw_config(home: Path) -> dict:
    """The file as written, for a change that must keep everything else in it."""
    path = config_path(home)
    if not path.exists():
        return {"mcpServers": {}}
    try:
        data = json.loads(read_text_waiting(path, "utf-8-sig"))
    except (OSError, ValueError):
        raise ToolsError("tools_file_damaged") from None
    if not isinstance(data, dict) or not isinstance(data.setdefault("mcpServers", {}), dict):
        raise ToolsError("tools_file_damaged")
    return data


def _save_config(home: Path, config: dict) -> None:
    try:
        atomic_write_text(config_path(home), json.dumps(config, ensure_ascii=False, indent=2) + "\n")
    except OSError:
        raise ToolsError("tools_write_failed") from None


def load_config(home: Path, reader=read_json) -> dict:
    """{"mcpServers": {name: spec}}: the servers that read as one, `disabled` kept; `bad` names the rest."""
    raw = reader(config_path(home)).get("mcpServers")
    servers, bad = {}, []
    for name, spec in (raw.items() if isinstance(raw, dict) else ()):
        try:
            servers[_server_name(name)] = {**normalize(spec), "disabled": spec.get("disabled") is True}
        except ToolsError:
            bad.append(str(name)[:40])
    return {"mcpServers": servers, "bad": bad}


# -------------------------------------------------------------- parsing --

def _server_name(name) -> str:
    name = str(name or "").strip()
    if not NAME_RE.fullmatch(name):
        raise ToolsError("tools_bad_name")
    return name


def _text(value, limit: int) -> str:
    if isinstance(value, bool) or value is None or isinstance(value, (dict, list)):
        raise ToolsError("tools_bad_snippet")
    text = str(value)
    if len(text) > limit or "\x00" in text:
        raise ToolsError("tools_bad_snippet")
    return text


def _pairs(value, name_re: re.Pattern) -> dict:
    if value in (None, {}):
        return {}
    if not isinstance(value, dict) or len(value) > MAX_PAIRS:
        raise ToolsError("tools_bad_snippet")
    out = {}
    for key, item in value.items():
        if not isinstance(key, str) or not name_re.fullmatch(key):
            raise ToolsError("tools_bad_snippet")
        out[key] = _text(item, MAX_VALUE_CHARS)
        if "\n" in out[key] or "\r" in out[key]:
            raise ToolsError("tools_bad_snippet")
    return out


def normalize(spec) -> dict:
    """One server as it is stored: a program (`command`, `args`, `env`, `cwd`) or an address (`url`,
    `headers`, and `type` "sse" for the older transport), with its calls' `timeout` where it has one. Raises
    ToolsError."""
    if not isinstance(spec, dict):
        raise ToolsError("tools_bad_snippet")
    kind = str(spec.get("type") or spec.get("transport") or "").lower().replace("_", "-")
    # Claude Code's per-server `timeout` for its tool calls, in milliseconds and at least 1000.
    # https://code.claude.com/docs/en/mcp
    wait = spec.get("timeout")
    limits = {"timeout": wait} if isinstance(wait, int) and wait >= 1000 else {}
    url = spec.get("url") or spec.get("serverUrl") or spec.get("httpUrl")
    if spec.get("command"):
        command = _text(spec["command"], 1024).strip()
        args = spec.get("args") or []
        if isinstance(args, str) or not isinstance(args, list) or len(args) > MAX_ARGS or not command:
            raise ToolsError("tools_bad_snippet")
        out = {"command": command, "args": [_text(a, MAX_ARG_CHARS) for a in args]}
        env = _pairs(spec.get("env"), ENV_NAME_RE)
        if env:
            out["env"] = env
        if spec.get("cwd"):
            out["cwd"] = _text(spec["cwd"], 1024)
        return {**out, **limits}
    if url:
        url = _text(url, 2048).strip()
        parts = urlsplit(url.replace("${", "").replace("}", ""))
        if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.password:
            raise ToolsError("tools_bad_url")
        out = {"url": url}
        if kind == "sse" or (parts.path.rstrip("/").endswith("/sse") and kind not in ("http", "streamable-http")):
            out["type"] = "sse"
        headers = _pairs(spec.get("headers"), HEADER_NAME_RE)
        if headers:
            out["headers"] = headers
        oauth = _oauth(spec.get("oauth"))
        if oauth:
            out["oauth"] = oauth
        return {**out, **limits}
    raise ToolsError("tools_bad_snippet")


def _oauth(value) -> dict:
    """A remote server's own sign-in app, in Claude Code's `oauth` object (code.claude.com/docs/en/mcp, "Use
    pre-configured OAuth credentials"): `clientId`, `callbackPort` for a redirect URI of http://localhost:PORT/callback,
    and here `clientSecret`, kept in the credential store as a value is."""
    if value in (None, {}):
        return {}
    if not isinstance(value, dict):
        raise ToolsError("tools_bad_snippet")
    out = {key: _text(value[key], MAX_VALUE_CHARS).strip() for key in ("clientId", "clientSecret") if value.get(key)}
    port = value.get("callbackPort")
    if port is not None:
        if isinstance(port, bool) or not isinstance(port, int) or not 0 < port <= PORT_MOST:
            raise ToolsError("tools_bad_port")
        out["callbackPort"] = port
    return out


def _guess_name(spec: dict) -> str:
    """A name for a server pasted without one: its package or its host."""
    if spec.get("command"):
        words = [a for a in spec.get("args", []) if not a.startswith("-")]
        word = words[0] if words else spec["command"]
        # @scope/name@1.2 -> name; a path -> its last part.
        base = re.sub(r"(?<=.)@[^@/\\]*$", "", word).replace("\\", "/").split("/")[-1]
        base = re.sub(r"\.(exe|cmd|bat|py|js)$", "", base, flags=re.IGNORECASE)
        for prefix in ("mcp-server-", "server-", "mcp-"):
            if base.startswith(prefix) and len(base) > len(prefix):
                base = base[len(prefix):]
                break
        for suffix in ("-mcp-server", "-mcp"):
            if base.endswith(suffix) and len(base) > len(suffix):
                base = base[:-len(suffix)]
                break
    else:
        # mcp.deepwiki.com -> deepwiki: the first part of the host that names something.
        labels = (urlsplit(spec["url"]).hostname or "server").split(".")
        base = next((p for p in labels[:-1] if p not in ("mcp", "api", "www", "server")), labels[0])
    base = re.sub(r"[^A-Za-z0-9_.-]", "-", base).strip("-.") or "server"
    return base[:40]


# Each part reaches the text's end when it is not closed, so that a long broken paste is read once, not once a quote.
_JSON_TEXT = r'("(?:\\.|[^"\\])*(?:"|\\?\Z))'
_JSON_NOTE = re.compile(_JSON_TEXT + r"|//[^\n]*|/\*.*?(?:\*/|\Z)", re.S)
_JSON_LAST_COMMA = re.compile(_JSON_TEXT + r"|,(?=\s*[}\]])", re.S)


def load_json(text: str):
    """JSON as people's configuration files hold it: with comments and trailing commas (VS Code's JSONC). ValueError
    when it is not that either."""
    try:
        return json.loads(text)
    except ValueError:
        bare = _JSON_NOTE.sub(lambda m: m.group(1) or "", text)
        return json.loads(_JSON_LAST_COMMA.sub(lambda m: m.group(1) or "", bare))


# The command another agent adds a server with, as a README prints it: `claude mcp add`, `codex mcp add`,
# `gemini mcp add`, and Claude Code's add-json.
_ADDING = re.compile(r"^(?:claude|codex|gemini)(?:\.\w+)?$", re.I)
# Their options that take a value, by what they give a server; one not here takes a value too, but for _BARE.
_OPTIONS = {"-e": "env", "--env": "env", "-H": "headers", "--header": "headers", "-t": "type", "--transport": "type",
            "--url": "url", "--bearer-token-env-var": "token", "--client-id": "clientId", "--callback-port": "callbackPort"}
_BARE = frozenset({"--trust", "--client-secret"})


def _shell_words(line: str) -> list[str]:
    """The words of a line, their quotes taken off wherever they stand (KEY="a b"); a backslash is a path's, not a
    shell's. ValueError for a quote left open."""
    lexer = shlex.shlex(line, posix=True)
    lexer.whitespace_split, lexer.commenters, lexer.escape = True, "", ""
    return list(lexer)


def _is_address(word: str) -> bool:
    return bool(re.match(r"^https?://", word))


def _from_add(words: list[str]) -> dict:
    """{name: server} of another agent's add command, `words` what follows "add" or "add-json": its options, the name,
    then the address, the server's JSON, or the program with its own arguments, which are left as they are."""
    env, headers, kind, plain, oauth = {}, {}, "", [], {}
    rest = iter(words)
    for word in rest:
        if word == "--":
            plain += rest
        elif not word.startswith("-") or (len(plain) > 1 and not _is_address(plain[1])):
            plain.append(word)
        elif word not in _BARE:
            flag, given, value = word.partition("=") if word.startswith("--") else (word, "", "")
            value, what = value if given else next(rest, ""), _OPTIONS.get(flag)
            if what == "env":
                key, _, value = value.partition("=")
                env[key] = value
            elif what == "headers":
                key, _, value = value.partition(":")
                headers[key.strip()] = value.strip()
            elif what == "token":
                headers["Authorization"] = "Bearer ${" + value + "}"
            elif what == "type":
                kind = value
            elif what == "url":
                plain.append(value)
            elif what == "clientId":
                oauth[what] = value
            elif what == "callbackPort":
                oauth[what] = int(value) if value.isdigit() else value
    if len(plain) < 2:
        raise ToolsError("tools_bad_snippet")
    name, target, *args = plain
    if target.startswith("{"):
        return {name: load_json(target)}
    return {name: {"url": target, "headers": headers, "type": kind, "oauth": oauth} if _is_address(target)
            else {"command": target, "args": args, "env": env}}


def _from_line(line: str) -> dict:
    """A server from one line of a shell: its address, another agent's add command, or the program that starts it with
    at least one argument ("uvx mcp-server-time"), after any variables set before it; a lone word is not taken."""
    if _is_address(line):
        return {"url": line}
    try:
        words = _shell_words(line)
        if _ADDING.match(words[0]) and words[1:2] == ["mcp"] and words[2:3] in (["add"], ["add-json"]):
            return _from_add(words[3:])
    except ValueError:
        raise ToolsError("tools_bad_snippet") from None
    env = {}
    while words and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[0]):
        key, _, value = words.pop(0).partition("=")
        env[key] = value
    if len(words) < 2:
        raise ToolsError("tools_bad_snippet")
    return {"command": words[0], "args": words[1:], "env": env}


def parse_snippet(text: str, name: str = "") -> dict:
    """{name: spec} from what a README or another app shows: the whole `{"mcpServers": …}` object, VS Code's
    `servers`, a bare `"name": {…}` entry, or one server's object (named `name`, else after its package); or one
    line of a shell (_from_line), broken with "\\" or not, after its prompt ("$ ") or not."""
    text = re.sub(r"\\\r?\n", " ", str(text or "")).strip().removeprefix("$ ").lstrip()
    if not text or len(text) > 200_000:
        raise ToolsError("tools_bad_snippet")
    data = None
    for attempt in (text, "{" + text.rstrip(",") + "}"):
        try:
            data = load_json(attempt)
            break
        except ValueError:
            continue
    if data is None and "\n" not in text and not text.startswith(("{", "[")) and (
            _ADDING.match(text.split()[0]) or not re.search(r'"\s*:\s*[{\[]', text)):
        data = _from_line(text)
    if not isinstance(data, dict):
        raise ToolsError("tools_bad_snippet")
    if isinstance(data.get("mcp"), dict) and isinstance(data["mcp"].get("servers"), dict):
        data = data["mcp"]
    for key in ("mcpServers", "servers", "context_servers"):
        if isinstance(data.get(key), dict):
            data = data[key]
            break
    if any(k in data for k in ("command", "url", "serverUrl", "httpUrl")):
        spec = normalize(data)
        return {_server_name(name) if name else _guess_name(spec): {**spec, "disabled": data.get("disabled") is True}}
    if not data or not all(isinstance(v, dict) for v in data.values()):
        raise ToolsError("tools_bad_snippet")
    servers = {_server_name(key): {**normalize(value), "disabled": value.get("disabled") is True}
               for key, value in data.items()}
    if name and len(servers) == 1:
        servers = {_server_name(name): next(iter(servers.values()))}
    return servers


# -------------------------------------------------------------- secrets --

#: The name a sign-in app's client secret is kept under, after its server's (secret_key).
OAUTH_SECRET = "OAUTH_CLIENT_SECRET"


def secret_key(server: str, kind: str, name: str) -> str:
    """The name a server's value is kept under: MIBO_MCP_<SERVER>_<NAME> (H_ before a header's)."""
    server, name = (re.sub(r"[^A-Z0-9]", "_", s.upper()) for s in (server, name))
    return f"{SECRET_PREFIX}{server}_{'H_' if kind == 'headers' else ''}{name}"


def stash(server: str, spec: dict) -> tuple[dict, dict]:
    """(the spec as the file keeps it, the values to keep): every env and header value that holds no reference is
    kept, and its place holds one; "Bearer ${NAME}" stays as it is, for the value of NAME alone to be asked for. So is
    a name in the command line ("--key ${NAME}"), as one more variable of the server's own, or in the address."""
    kept, values = dict(spec), {}

    def asked(m: re.Match) -> str:
        if m.group(1).startswith(SECRET_PREFIX) or m.group(2) is not None:
            return m.group(0)
        return "${" + secret_key(server, "env", m.group(1)) + "}"
    if spec.get("command"):
        line = " ".join([spec["command"], *spec.get("args", []), spec.get("cwd", "")])
        named = {m.group(1): asked(m) for m in REF_RE.finditer(line) if m.group(0) != asked(m)}
        if named:
            spec = {**spec, "env": {**named, **(spec.get("env") or {})}}
    else:
        kept["url"] = REF_RE.sub(asked, spec["url"])
    secret = (spec.get("oauth") or {}).get("clientSecret")
    if secret and not REF_RE.search(secret):
        key = secret_key(server, "env", OAUTH_SECRET)
        values[key] = secret
        kept["oauth"] = {**spec["oauth"], "clientSecret": "${" + key + "}"}
    for kind in ("env", "headers"):
        pairs = {}
        for name, value in (spec.get(kind) or {}).items():
            if REF_RE.search(value):
                pairs[name] = value.strip()
                continue
            key = secret_key(server, kind, name)
            values[key] = value
            pairs[name] = "${" + key + "}"
        if pairs:
            kept[kind] = pairs
    return kept, values


def expand(spec: dict, secrets: dict) -> tuple[dict, list[str]]:
    """The spec with every `${NAME}` filled from the values the app keeps for its servers (`secrets`, the
    MIBO_MCP_ names of the credential store), and the names it does not hold. A name in the command line is first the
    server's own variable ("Bearer ${TOKEN}" beside its env's TOKEN). A name of the app's own settings, the model key
    among them, is never filled."""
    missing: list[str] = []
    own: dict = {}

    def fill(text: str) -> str:
        def one(m: re.Match) -> str:
            name, default = m.group(1), m.group(2)
            if name in own:
                return own[name]
            if name.startswith(SECRET_PREFIX) and secrets.get(name):
                return secrets[name]
            if default is not None:
                return default
            missing.append(name)
            return ""
        return REF_RE.sub(one, text)

    out = {k: v for k, v in spec.items() if k != "disabled"}
    for kind in ("env", "headers"):
        if kind in out:
            out[kind] = {k: fill(v) for k, v in out[kind].items()}
    own.update(out.get("env") or {})
    if (out.get("oauth") or {}).get("clientSecret"):
        out["oauth"] = {**out["oauth"], "clientSecret": fill(out["oauth"]["clientSecret"])}
    for key in ("command", "url", "cwd"):
        if key in out:
            out[key] = fill(out[key])
    if "args" in out:
        out["args"] = [fill(a) for a in out["args"]]
    return out, sorted(set(missing))


def secret_names(spec: dict) -> list[dict]:
    """What Settings shows of a server's values: the names, and each one's text for the app alone; a secret part of an
    address is one more, named by its reference."""
    rows = [{"kind": kind, "name": name, "text": value}
            for kind in ("env", "headers") for name, value in (spec.get(kind) or {}).items()]
    rows += [{"kind": "url", "name": found.group(1), "text": found.group(0)}
             for found in REF_RE.finditer(spec.get("url") or "") if found.group(1).startswith(SECRET_PREFIX)]
    return rows


def write_servers(home: Path, servers: dict, write_env, *, replace: bool = False) -> list[str]:
    """Adds (or with `replace`, writes over) servers: secrets through `write_env`, the rest to
    mcp.json. Returns the names."""
    raw = _raw_config(home)
    have = raw["mcpServers"]
    if not replace and any(name in have for name in servers):
        raise ToolsError("tools_name_taken")
    if len({*have, *servers}) > MAX_SERVERS:
        raise ToolsError("tools_too_many")
    secrets: dict = {}
    for name, spec in servers.items():
        kept, values = stash(name, {k: v for k, v in spec.items() if k != "disabled"})
        secrets.update(values)
        old = have.get(name) if isinstance(have.get(name), dict) else {}
        # Keys this app does not read (another app's own fields) stay as written.
        extra = {k: v for k, v in old.items() if k not in ("command", "args", "env", "cwd", "url", "headers",
                                                             "type", "transport", "serverUrl", "httpUrl", "oauth")}
        have[name] = {**extra, **kept, **({"disabled": True} if spec.get("disabled") else {})}
        if not spec.get("disabled"):
            have[name].pop("disabled", None)
    if secrets:
        write_env(secrets)
    _save_config(home, raw)
    return list(servers)


def set_value(home: Path, server: str, kind: str, name: str, value: str, write_env) -> None:
    """A value Settings asked for (a missing ${NAME}, or a new key): kept through `write_env`, referenced
    from the file."""
    raw = _raw_config(home)
    entry = raw["mcpServers"].get(server)
    if isinstance(entry, dict) and kind == "url" and name.startswith(SECRET_PREFIX) \
            and "${" + name + "}" in str(entry.get("url") or ""):
        # A secret part of the address: kept under the name the address refers to.
        write_env({name: _text(value, MAX_VALUE_CHARS)})
        return
    if not isinstance(entry, dict) or kind not in ("env", "headers"):
        raise ToolsError("tools_unknown_server")
    if not (ENV_NAME_RE if kind == "env" else HEADER_NAME_RE).fullmatch(name):
        raise ToolsError("tools_bad_snippet")
    value = _text(value, MAX_VALUE_CHARS)
    current = str((entry.get(kind) or {}).get(name) or "").strip()
    found = list(REF_RE.finditer(current))
    key, before, after = secret_key(server, kind, name), "", ""
    if len(found) == 1:
        # A reference to a name of the person's own (${GITHUB_TOKEN}): the value is kept under that name's own key. What
        # stands around it ("Bearer ${GITHUB_TOKEN}") stays, typed again or not. Of a value with several, the one field
        # Settings shows is the whole.
        named, before, after = found[0].group(1), current[:found[0].start()], current[found[0].end():]
        key = named if named.startswith(SECRET_PREFIX) else SECRET_PREFIX + re.sub(r"[^A-Z0-9]", "_", named.upper())
        value = value.strip().removeprefix(before)
    write_env({key: value})
    entry[kind] = {**(entry.get(kind) or {}), name: before + "${" + key + "}" + after}
    _save_config(home, raw)


def set_disabled(home: Path, server: str, disabled: bool) -> None:
    raw = _raw_config(home)
    entry = raw["mcpServers"].get(server)
    if not isinstance(entry, dict):
        raise ToolsError("tools_unknown_server")
    if disabled:
        entry["disabled"] = True
    else:
        entry.pop("disabled", None)
    _save_config(home, raw)


def remove_server(home: Path, server: str) -> list[str]:
    """Drops the server; returns the names its values were kept under, for the caller to clear."""
    raw = _raw_config(home)
    entry = raw["mcpServers"].pop(server, None)
    if entry is None:
        raise ToolsError("tools_unknown_server")
    _save_config(home, raw)
    keys = []
    for kind in ("env", "headers"):
        for value in ((entry.get(kind) or {}) if isinstance(entry, dict) else {}).values():
            keys += [m.group(1) for m in REF_RE.finditer(str(value)) if m.group(1).startswith(SECRET_PREFIX)]
    for text in (entry.get("url"), (entry.get("oauth") or {}).get("clientSecret")) if isinstance(entry, dict) else ():
        keys += [m.group(1) for m in REF_RE.finditer(str(text or "")) if m.group(1).startswith(SECRET_PREFIX)]
    return keys


def set_oauth(home: Path, server: str, client_id: str, secret: str, port: int, write_env) -> None:
    """A remote server's own sign-in app from Settings: its client ID, its secret (kept through `write_env`; empty
    keeps the one saved, and goes with the client ID) and its fixed callback port (0 for none). An empty client ID and
    port drop it."""
    raw = _raw_config(home)
    entry = raw["mcpServers"].get(server)
    if not isinstance(entry, dict) or not entry.get("url"):
        raise ToolsError("tools_unknown_server")
    held = (entry.get("oauth") or {}).get("clientSecret") if client_id else ""
    oauth = _oauth({"clientId": client_id, "callbackPort": port or None,
                    "clientSecret": secret if secret and client_id else held})
    if oauth.get("clientSecret") and not REF_RE.search(oauth["clientSecret"]):
        key = secret_key(server, "env", OAUTH_SECRET)
        write_env({key: oauth["clientSecret"]})
        oauth["clientSecret"] = "${" + key + "}"
    if not oauth.get("clientSecret"):
        write_env({secret_key(server, "env", OAUTH_SECRET): ""})
    if oauth:
        entry["oauth"] = oauth
    else:
        entry.pop("oauth", None)
    _save_config(home, raw)


def start_key(spec: dict) -> str:
    """What starting a local program was allowed for: its command, arguments, folder and environment, values
    included, since a variable such as NODE_OPTIONS or PYTHONSTARTUP runs code (Node.js, Python;
    shell/bashtables.DANGEROUS_VARS). A kept value is its ${MIBO_MCP_…} reference here, so the grant holds no
    secret; what it refers to changes only by the person's own entry on Settings, or by a restore, after which the
    program asks again (Grants.restored). Any change asks again."""
    shown = {"command": spec.get("command", ""), "args": spec.get("args", []), "cwd": spec.get("cwd", ""),
             "env": spec.get("env") or {}}
    return hashlib.sha256(json.dumps(shown, sort_keys=True).encode()).hexdigest()[:24]


def _start_key_of_names(spec: dict) -> str:
    """The start key of mcp-grants.json before GRANTS_FORM 2: the variables' names only."""
    shown = {"command": spec.get("command", ""), "args": spec.get("args", []), "cwd": spec.get("cwd", ""),
             "env": sorted(spec.get("env") or {})}
    return hashlib.sha256(json.dumps(shown, sort_keys=True).encode()).hexdigest()[:24]


def destination(spec: dict) -> str:
    """Where a server's values go: a local program's start key, a remote server's origin (RFC 6454: scheme, host,
    port, the scheme's default port left out) as the file writes it."""
    if spec.get("command"):
        return start_key(spec)
    parts = urlsplit(str(spec.get("url") or "").replace("${", "").replace("}", ""))
    scheme = parts.scheme.lower()
    return f"{scheme}://{parts.netloc.lower().removesuffix({'http': ':80', 'https': ':443'}.get(scheme, ''))}"


def refs(spec: dict) -> set[str]:
    """The MIBO_MCP_ names a server's spec refers to."""
    return {m.group(1) for m in REF_RE.finditer(json.dumps(spec)) if m.group(1).startswith(SECRET_PREFIX)}


def _bind(data: dict, servers: dict, names=None) -> None:
    """Binds the values of `servers` ({name: spec}), only `names` when given, to each server's destination now."""
    for server, spec in servers.items():
        place = destination(spec)
        own = refs(spec) | (set() if spec.get("command") else {SIGN_IN_PREFIX + server})
        for name in own if names is None else own & set(names):
            row = data["bound"].get(name)
            data["bound"][name] = {**(row if isinstance(row, dict) else {}), server: place}


def program_of(spec: dict) -> str:
    """A local server's program and what it runs, short, for a card's one line: "npx · @scope/server",
    "python · tiny_server.py"; folders left off."""
    def short(word: str) -> str:
        return word if word.startswith("@") else re.split(r"[\\/]", word.rstrip("\\/"))[-1]
    program = re.sub(r"\.(exe|cmd|bat)$", "", short(spec.get("command", "")), flags=re.IGNORECASE)
    runs = next((a for a in spec.get("args", []) if a and not a.startswith("-")), "")
    return f"{program} · {short(runs)}" if runs else program


def command_line(spec: dict) -> str:
    """The exact command a card names, quoted as a shell would show it."""
    def quote(word: str) -> str:
        return f'"{word}"' if not word or re.search(r'[\s"&|<>^]', word) else word
    return " ".join(quote(w) for w in [spec.get("command", ""), *spec.get("args", [])])


def masked(url: str) -> str:
    """An address as Settings shows it: values in its query hidden, since some servers put keys there."""
    head, _, query = url.partition("?")
    if not query:
        return url
    return head + "?" + "&".join(part.split("=", 1)[0] + "=…" for part in query.split("&"))


# ----------------------------------------------------------- tool lists --

_HINTS = ("readOnlyHint", "destructiveHint", "idempotentHint", "openWorldHint")


def clean_tool(raw: dict) -> dict | None:
    """One tool as a server described it, bounded, with a fingerprint of the whole description, a schema not kept
    included; None when it has no usable name. One whose schema was not kept is marked "schema_cut"."""
    name = raw.get("name")
    # The characters the spec gives tool names: a name is shown to the model unfenced, so nothing else.
    if not isinstance(name, str) or not TOOL_NAME_RE.fullmatch(name):
        return None
    annotations = raw.get("annotations") if isinstance(raw.get("annotations"), dict) else {}
    title = raw.get("title") or annotations.get("title") or ""
    given = raw.get("inputSchema")
    unread = given is not None and (not isinstance(given, dict)
                                    or len(json.dumps(given, ensure_ascii=False)) > SCHEMA_CHARS)
    schema = given if isinstance(given, dict) and not unread else {"type": "object"}
    hints = {k: annotations[k] for k in _HINTS if isinstance(annotations.get(k), bool)}
    meta = raw.get("_meta") if isinstance(raw.get("_meta"), dict) else {}
    if meta.get(PERSON_META) is True:
        # Like the other hints it can only add a question; in the fingerprint, so its removal asks again.
        hints["requiresUserInteraction"] = True
    whole = json.dumps({"name": name, "title": title, "description": raw.get("description") or "",
                        "inputSchema": given if unread else schema, "hints": hints}, sort_keys=True,
                       ensure_ascii=False)
    tool = {"name": name,
            "title": scrub_third_party_text(title if isinstance(title, str) else "").strip()[:100],
            "description": scrub_third_party_text(raw.get("description") or "").strip()[:DESCRIPTION_CHARS],
            "inputSchema": schema, "hints": hints,
            "fp": hashlib.sha256(whole.encode("utf-8", "surrogatepass")).hexdigest()[:16]}
    if unread:
        # What it may be sent was not read, so nothing can be judged by it (mcp_hub._may_always).
        tool["schema_cut"] = True
    # A floor kind code reads in the tool alone (its destructive mark, a secret's word): asked every time.
    tool["hard"] = hard(tool)
    return tool


def needs_person(tool: dict) -> bool:
    """Its server marks it as needing the person on every call (PERSON_META)."""
    return tool["hints"].get("requiresUserInteraction") is True


def _said(raw: dict, key: str, limit: int) -> str:
    return scrub_third_party_text(raw.get(key) if isinstance(raw.get(key), str) else "").strip()[:limit]


def clean_resources(raw: list, field: str = "uri") -> list[dict]:
    """A server's resources (or templates, `field` "uriTemplate") as the model is offered them: address, name, title,
    description and type, bounded, the pages MCP Apps draw left out; none past MAX_RESOURCES."""
    out = []
    for item in raw:
        uri = item.get(field) if isinstance(item, dict) else None
        if not isinstance(uri, str) or not uri or len(uri) > MAX_ARG_CHARS or uri.startswith(UI_SCHEME) \
                or str(item.get("mimeType") or "").startswith(UI_TYPE):
            continue
        out.append({field: uri, "name": _said(item, "name", 100), "title": _said(item, "title", 100),
                    "description": _said(item, "description", DESCRIPTION_CHARS),
                    **({"mimeType": item["mimeType"][:100]} if isinstance(item.get("mimeType"), str) else {})})
    return out[:MAX_RESOURCES]


def prompt_command(server: str, prompt: str) -> str:
    """The command that runs a server's prompt, as Claude Code spells it: mcp__server__prompt, a character of the server's
    name outside A-Z, a-z, 0-9, _ and - made _, the prompt's name as the server declares it."""
    return f"mcp__{re.sub(r'[^A-Za-z0-9_-]', '_', server)}__{prompt}"


def clean_prompts(raw: list) -> list[dict]:
    """A server's prompts as the '/' menu names them: a name a command can carry, title, description and arguments."""
    out = []
    for item in raw:
        name = item.get("name") if isinstance(item, dict) else None
        if not isinstance(name, str) or not TOOL_NAME_RE.fullmatch(name):
            continue
        arguments = [{"name": one["name"][:64], "description": _said(one, "description", 200),
                      "required": one.get("required") is True}
                     for one in item.get("arguments") or [] if isinstance(one, dict) and isinstance(one.get("name"), str)
                     and ENV_NAME_RE.fullmatch(one["name"].replace("-", "_"))]
        out.append({"name": name, "title": _said(item, "title", 100), "description": _said(item, "description", 300),
                    "arguments": arguments[:MAX_ARGS]})
    return out[:MAX_RESOURCES]


def clean_tools(raw: list) -> list[dict]:
    seen, out = set(), []
    for item in raw:
        tool = clean_tool(item) if isinstance(item, dict) else None
        if tool and tool["name"] not in seen:
            seen.add(tool["name"])
            out.append(tool)
    return out


# --------------------------------------------------------------- grants --

class Grants:
    """The person's choices: per tool and per server's writing tools, rows of the rule table (deny beats ask beats
    allow); programs allowed to start and where each kept value may go, in mcp-grants.json."""

    def __init__(self, home: Path):
        self.path = desktop_dir(home) / GRANTS_FILE
        self.lock = threading.Lock()
        self.table = Rules(desktop_dir(home))

    def read(self, reader=read_json) -> dict:
        data = reader(self.path)
        for key in ("start", "bound"):
            if not isinstance(data.get(key), dict):
                data[key] = {}
        return data

    def _change(self, change) -> None:
        with self.lock:
            data = self.read(json_to_change)
            change(data)
            atomic_write_text(self.path, json.dumps(data, ensure_ascii=False, indent=1))

    def _rows(self, server: str) -> list[dict]:
        return [row for row in self.table.rows("connector") if row["key"] == server]

    def mode(self, server: str, tool: dict) -> tuple[str, bool]:
        """(auto, always, ask or never, and whether an "always" was given to a tool that has changed since): the tool's
        own row and, for a tool that writes or deletes, its server's group row, the one that holds winning."""
        rows = self._rows(server)
        own = next((row for row in rows if row.get("tool") == tool["name"]), None)
        said, changed = [], False
        if own is not None:
            if own["decision"] == "allow" and (own.get("fp") != tool["fp"] or asks_each_time(tool)):
                changed = own.get("fp") != tool["fp"]
            else:
                said.append(own["decision"])
        if group_of(tool) == "write":
            said += [row["decision"] for row in rows if row.get("group") == "write"]
        return MODE_OF.get(strongest(said), AUTO), changed

    def set_mode(self, server: str, tool: dict, mode: str, by: str = "settings") -> None:
        """`by`: "settings", or "question" for a press of the question's own reply (rules.BY)."""
        self.table.replace(lambda row: row["kind"] == "connector" and row["key"] == server
                           and row.get("tool") == tool["name"],
                           {"kind": "connector", "key": server, "tool": tool["name"], "fp": tool["fp"],
                            "decision": DECISION_OF[mode], "by": by} if mode != AUTO else None)

    def group(self, server: str) -> str:
        """The mode of the server's tools that write or delete: auto, ask or never, never always."""
        return MODE_OF.get(strongest(row["decision"] for row in self._rows(server) if row.get("group") == "write"),
                           AUTO)

    def _group_rows(self, server: str, tools: list[dict]):
        names = {tool["name"] for tool in tools if group_of(tool) == "write"}
        return lambda row: row["kind"] == "connector" and row["key"] == server and (
            row.get("group") == "write" or row.get("tool") in names)

    def group_held(self, server: str, tools: list[dict]) -> list[str]:
        """The decisions a new mode for the write group replaces: the group's and its tools' own."""
        held = self._group_rows(server, tools)
        return [row["decision"] for row in self.table.rows("connector") if held(row)]

    def set_group(self, server: str, mode: str, tools: list[dict]) -> None:
        """One mode for the server's tools that write or delete, set at once: their own choices give way to it."""
        self.table.replace(self._group_rows(server, tools), {
            "kind": "connector", "key": server, "group": "write", "decision": DECISION_OF[mode], "by": "settings"}
            if mode != AUTO else None)

    def started(self, server: str, spec: dict) -> bool:
        return self.read()["start"].get(server) == start_key(spec)

    def allow_start(self, server: str, spec: dict) -> None:
        def change(data: dict) -> None:
            data["start"][server] = start_key(spec)
        self._change(change)

    def kept_for(self, server: str, spec: dict) -> set[str]:
        """The names of the values and sign-in given for this server at the destination it has now: only those
        reach it."""
        place = destination(spec)
        return {name for name, row in self.read()["bound"].items() if isinstance(row, dict) and row.get(server) == place}

    def bind(self, servers: dict, names) -> None:
        """Values the person just gave (`names`, kept in the credential store) go to these servers ({name: spec}),
        at their destinations now."""
        self._change(lambda data: _bind(data, servers, names))

    def follow(self, server: str, spec: dict) -> None:
        """A fresh yes to starting a local program: the values given for this server before go with it to what it
        starts now. A value given for another server stays with that one."""
        place = destination(spec)

        def change(data: dict) -> None:
            for name in refs(spec):
                row = data["bound"].get(name)
                if isinstance(row, dict) and server in row:
                    row[server] = place
        self._change(change)

    def restored(self, servers: dict, names) -> None:
        """An archive's own values (`names`) go to the archive's servers ({name: spec}); a local program that gets
        one of them asks again before it starts, a value being part of what its start was allowed for."""
        def change(data: dict) -> None:
            _bind(data, servers, names)
            for server, spec in servers.items():
                if spec.get("command") and refs(spec) & set(names):
                    data["start"].pop(server, None)
        self._change(change)

    def adopt(self, servers: dict) -> None:
        """Once, for a home from before GRANTS_FORM 2: the servers as configured now (`servers`, {name: spec}) keep
        their values and sign-ins, and a start allowed for a program as it is now still holds under the key that
        covers its values. What the app sent where before goes on as it did; nothing is asked again."""
        if self.read().get("form") == GRANTS_FORM:
            return

        def change(data: dict) -> None:
            if data.get("form") == GRANTS_FORM:
                return
            for server, spec in servers.items():
                if spec.get("command") and data["start"].get(server) == _start_key_of_names(spec):
                    data["start"][server] = start_key(spec)
            _bind(data, servers)
            data["form"] = GRANTS_FORM
        self._change(change)

    def forget(self, server: str) -> None:
        def change(data: dict) -> None:
            data["start"].pop(server, None)
            for row in data["bound"].values():
                if isinstance(row, dict):
                    row.pop(server, None)
        self._change(change)
        self.table.drop(lambda row: row["kind"] == "connector" and row["key"] == server)

    def log(self, entry: dict) -> None:
        path = self.path.with_name(LOG_FILE)
        with self.lock:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"at": time.time(), **entry}, ensure_ascii=False) + "\n")
            if path.stat().st_size > 2_000_000:
                lines = path.read_text(encoding="utf-8").splitlines()[-LOG_KEPT:]
                atomic_write_text(path, "\n".join(lines) + "\n")

    def log_rows(self, n: int = 40) -> list[dict]:
        try:
            lines = self.path.with_name(LOG_FILE).read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        rows = []
        for line in reversed(lines[-n:]):
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
        return rows

    def clear_log(self) -> None:
        self.path.with_name(LOG_FILE).unlink(missing_ok=True)
