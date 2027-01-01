"""The MCP servers a skill brings with it, written into the catalog as MCP Registry items ({"server": server.json,
"listing"}), which the app reads as it reads its connector list (mibo/connectors/mcp_market.entry).

Where they are declared:

- A plugin's MCP servers: "MCP server configurations", by default `.mcp.json` at the plugin root, or `mcpServers` in
  plugin.json as a path or inline (https://code.claude.com/docs/en/plugins-reference, MCP servers). The file is
  {"mcpServers": {name: config}}, or the servers alone as many plugins ship it. `${VAR}` and `${VAR:-default}` take a
  value from the environment (https://code.claude.com/docs/en/mcp, Environment variable expansion).
- A skill's own dependencies: `agents/openai.yaml` in its folder, `dependencies.tools` entries of `type: mcp` with a
  `value` (its name), `description`, `transport` (`streamable_http` by default, with `url`; or `stdio` with
  `command`), as Codex reads them (openai/codex codex-rs/skills/src/metadata.rs and core/src/mcp_skill_dependencies.rs).

A server is taken when it runs at an https address, or from npm or PyPI through npx or uvx. One that runs a program
shipped beside the skill (`${CLAUDE_PLUGIN_ROOT}`) or any other command is left out: the app installs a skill's folder
only. A value read from the environment is asked for in the install form and kept as a secret. A package named
without a version is pinned at npm's or PyPI's latest on the day of the build, as the connector list pins its own."""
from __future__ import annotations

import json
import re
import shlex
from pathlib import PurePosixPath
from urllib.parse import quote

import yaml

# Claude Code's expansion: ${VAR} and ${VAR:-default}.
VAR = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}")
COMMANDS = {"npx": "npm", "uvx": "pypi"}
LATEST = {"npm": "https://registry.npmjs.org/{}/latest", "pypi": "https://pypi.org/pypi/{}/json"}
_VERSION = re.compile(r"^[0-9][0-9A-Za-z.+_-]{0,63}$")
# The most servers one skill brings that the app reads (mibo/skills/market.py).
MOST = 4


def configs(data: dict | None) -> dict[str, dict]:
    """The servers of a `.mcp.json` or of plugin.json's inline `mcpServers`, by name."""
    data = data if isinstance(data, dict) else {}
    servers = data["mcpServers"] if isinstance(data.get("mcpServers"), dict) else data
    return {name: spec for name, spec in servers.items() if isinstance(name, str) and isinstance(spec, dict)}


def _whole(value: str) -> tuple[str, str] | None:
    """(the variable, its default) when `value` is one ${VAR} and nothing else."""
    m = VAR.fullmatch(value)
    return (m.group(1), m.group(2) or "") if m else None


def _asked(default: str) -> dict:
    return {"isRequired": not default, "isSecret": True, **({"default": default} if default else {})}


def _remote(spec: dict) -> dict | None:
    url = spec.get("url")
    if spec.get("type", "http") not in ("http", "sse", "streamable-http") or not isinstance(url, str):
        return None
    variables = {name: _asked(default) for name, default in VAR.findall(url)}
    url = VAR.sub(lambda m: "{" + m.group(1) + "}", url)
    if not url.startswith("https://") or "{" in url.split("/")[2]:
        return None
    headers = []
    for name, value in (spec.get("headers") if isinstance(spec.get("headers"), dict) else {}).items():
        if not isinstance(value, str):
            return None
        own = {var: _asked(default) for var, default in VAR.findall(value)}
        headers.append({"name": name, "value": VAR.sub(lambda m: "{" + m.group(1) + "}", value),
                        **({"variables": own} if own else {})})
    return {"type": "sse" if spec.get("type") == "sse" else "streamable-http", "url": url,
            **({"variables": variables} if variables else {}), **({"headers": headers} if headers else {})}


def _package(spec: dict, latest) -> dict | None:
    command, args = spec.get("command"), spec.get("args") or []
    if not isinstance(command, str) or not isinstance(args, list) or not all(isinstance(a, str) for a in args):
        return None
    kind = COMMANDS.get(re.sub(r"\.(cmd|exe)$", "", PurePosixPath(command.replace("\\", "/")).name.lower()))
    at = next((n for n, a in enumerate(args) if not a.startswith("-")), -1)
    # uvx --from names the package apart from the program it runs: not a form the app writes.
    if not kind or at < 0 or (kind == "pypi" and "--from" in args[:at]):
        return None
    word = args[at]
    if kind == "npm":
        scope = "@" if word.startswith("@") else ""
        name, _, version = word[len(scope):].partition("@")
        name = scope + name
    else:
        name, _, version = word.partition("==") if "==" in word else word.partition("@")
    version = version if _VERSION.match(version) else latest(kind, name)
    if not version:
        return None
    arguments = []
    for arg in args[at + 1:]:
        found = _whole(arg)
        if found:
            # Required with its default: the form fills a blank one with it, and an argument is never left out.
            arguments.append({"type": "positional", "valueHint": found[0], **_asked(found[1]), "isRequired": True})
        elif VAR.search(arg) or "CLAUDE_PLUGIN_ROOT" in arg:
            return None
        else:
            arguments.append({"type": "positional", "value": arg})
    env = []
    for key, value in (spec.get("env") if isinstance(spec.get("env"), dict) else {}).items():
        found = _whole(value) if isinstance(value, str) else None
        if found:
            env.append({"name": key, **_asked(found[1])})
        elif isinstance(value, str) and not VAR.search(value):
            env.append({"name": key, "value": value})
        else:
            return None
    return {"registryType": kind, "identifier": name, "version": version, "transport": {"type": "stdio"},
            **({"packageArguments": arguments} if arguments else {}), **({"environmentVariables": env} if env else {})}


def item(repo: str, name: str, spec: dict, latest, description: str = "") -> dict | None:
    """One server as a registry item, or None when it is not one the app can run. `latest(kind, package)` gives the
    version to pin a package named without one ("" when none is known)."""
    owner = repo.split("/")[0]
    key = re.sub(r"[^\w.-]", "-", name).strip("-.")[:60] or "server"
    remote = _remote(spec) if "url" in spec else None
    package = None if remote or "url" in spec else _package(spec, latest)
    if not remote and not package:
        return None
    server = {"name": f"io.github.{owner}/{key}", "description": " ".join(description.split())[:300],
              "version": package["version"] if package else "", "repository": {"url": f"https://github.com/{repo}"},
              **({"remotes": [remote]} if remote else {"packages": [package]})}
    # A remote that asks for no key signs in, when it asks at all, from the browser (panels/tools.py carry_on).
    signin = bool(remote) and not any("variables" in h for h in remote.get("headers", []))
    return {"server": server, "listing": {"name": key, "owner": owner, "signin": signin}}


def from_configs(repo: str, data: dict | None, latest) -> list[dict]:
    """The servers of a plugin's MCP configuration that the app can run."""
    found = (item(repo, name, spec, latest) for name, spec in configs(data).items())
    return [one for one in found if one][:MOST]


def from_openai_yaml(repo: str, text: str, latest) -> list[dict]:
    """The MCP servers a skill's agents/openai.yaml names in `dependencies.tools`."""
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError:
        return []
    deps = data.get("dependencies") if isinstance(data, dict) else None
    tools = deps.get("tools") if isinstance(deps, dict) else None
    out = []
    for tool in tools if isinstance(tools, list) else []:
        if not isinstance(tool, dict) or tool.get("type") != "mcp" or not isinstance(tool.get("value"), str):
            continue
        transport = str(tool.get("transport") or "streamable_http").lower()
        if transport == "stdio" and isinstance(tool.get("command"), str):
            try:
                words = shlex.split(tool["command"])
            except ValueError:  # an unclosed quote: the publisher's file, not a command the app can write
                continue
            spec = {"command": words[0], "args": words[1:]} if words else {}
        elif transport == "streamable_http":
            spec = {"type": "http", "url": tool.get("url")}
        else:
            continue
        one = item(repo, tool["value"], spec, latest, str(tool.get("description") or ""))
        if one:
            out.append(one)
    return out[:MOST]


def latest_from(get):
    """latest(kind, package) over `get(url) -> bytes | None`: npm's "latest" tag or PyPI's current release."""
    def latest(kind: str, package: str) -> str:
        data = get(LATEST[kind].format(quote(package, safe="@") if kind == "npm" else package))
        try:
            answer = json.loads(data) if data else {}
            version = str(answer["version"] if kind == "npm" else answer["info"]["version"])
        except (ValueError, LookupError, TypeError):
            return ""
        return version if _VERSION.match(version) else ""
    return latest
