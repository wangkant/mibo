"""Reads the plugin marketplace format that publishers ship skills in, as Claude Code reads it, for build.py's packages.

Sources (read 2026-12-03): https://code.claude.com/docs/en/plugins/marketplace-reference and
https://code.claude.com/docs/en/plugins/manifest-reference.

- "Each object in the top-level `plugins` array of `marketplace.json` names a plugin and says where to fetch it."
- "The directory that contains `.claude-plugin/` is called the marketplace root, and every relative plugin source
  resolves from it, not from `.claude-plugin/`."
- A relative source "Must start with `./`"; "A path containing `..` fails validation."
- A plugin's skills are its default `skills/` folder ("One `<name>/SKILL.md` per skill") and the folders its
  `skills` key names, "each a directory of `<name>/SKILL.md` folders or one folder holding `SKILL.md` directly";
  the key "Adds to the default `skills/` scan", except that "When a marketplace entry whose `source` is the
  marketplace root lists specific `skills` subdirectories, only those subdirectories load".
- "A plugin with `SKILL.md` at its root, no `skills/`, and no `skills` key loads as a single skill".
- "With `strict: false`, an entry that declares any component field is a conflict, and the plugin fails to load."
- Its MCP servers: `.mcp.json` at the plugin root by default, or `mcpServers`, "MCP config paths or inline
  configuration" (https://code.claude.com/docs/en/plugins-reference, MCP servers and Component path fields).
"""
from __future__ import annotations

import json
import re
from pathlib import PurePosixPath

MARKETPLACE = ".claude-plugin/marketplace.json"
PLUGIN_FILE = ".claude-plugin/plugin.json"
# The entry fields strict mode weighs against plugin.json (marketplace reference, Strict mode).
COMPONENTS = ("commands", "agents", "skills", "hooks", "outputStyles", "themes")
# "letters, digits, `.`, `_`, and `-`, starting with a letter or digit" (marketplace reference, Plugin entries).
PLUGIN_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")


def json_object(data: bytes | None) -> dict | None:
    """A manifest's object, or None for a file that is absent or does not read (Claude Code loads nothing from it)."""
    try:
        value = json.loads(data.decode("utf-8-sig")) if data else None
    except (ValueError, UnicodeDecodeError):
        return None
    return value if isinstance(value, dict) else None


def inside(path, base: str = "") -> str | None:
    """A relative path a manifest gives ("./x", or "." for where it starts) as a folder below `base`, or None when
    it is not one."""
    if not isinstance(path, str) or not (path == "." or path.startswith("./")) or "\\" in path:
        return None
    parts = [p for p in path.split("/") if p not in ("", ".")]
    if ".." in parts:
        return None
    return "/".join([*([base] if base else []), *parts])


def _repo_named(where) -> str:
    """owner/repo from a GitHub `owner/repo` shorthand or a github.com git address, lowercased; "" otherwise."""
    m = re.fullmatch(r"(?:https://github\.com/)?([\w.-]+/[\w.-]+?)(?:\.git)?/?", where if isinstance(where, str) else "")
    return m.group(1).lower() if m else ""


def plugin_root(entry: dict, market: dict, repo: str, commit: str) -> str | None:
    """The folder of this repository at `commit` that a marketplace entry's plugin is, "" for the root; None for a
    plugin fetched from anywhere else. A bare name resolves under `metadata.pluginRoot`. [own choice] A `github`,
    `url` or `git-subdir` source naming this same repository, with no `ref` and no other `sha`, is the same files."""
    source = entry.get("source")
    if isinstance(source, str):
        meta = market.get("metadata") if isinstance(market.get("metadata"), dict) else {}
        if "/" not in source and source != "." and isinstance(meta.get("pluginRoot"), str):
            base = inside(meta["pluginRoot"])
            return None if base is None else inside(f"./{source}", base)
        return inside(source)
    if not isinstance(source, dict) or source.get("ref") or source.get("sha") not in (None, commit):
        return None
    kind = source.get("source")
    if kind not in ("github", "url", "git-subdir") or _repo_named(source.get("repo" if kind == "github" else "url")) \
            != repo.lower():
        return None
    return inside(f"./{source.get('path') or ''}") if kind == "git-subdir" else ""


def manifest_paths(market: dict | None, repo: str, commit: str) -> list[str]:
    """The plugin.json files to read beside a marketplace file: one per plugin it lists inside this repository; the
    root's own when there is no marketplace file, since such a repository is one plugin."""
    if not market:
        return [PLUGIN_FILE]
    roots = {plugin_root(p, market, repo, commit) for p in market.get("plugins") or [] if isinstance(p, dict)}
    return [f"{root}/{PLUGIN_FILE}" if root else PLUGIN_FILE for root in sorted(r for r in roots if r is not None)]


def _paths(value) -> list:
    return value if isinstance(value, list) else [value] if isinstance(value, str) else []


def plugins_of(found: dict, repo: str, commit: str, folders: list[str]) -> list[dict]:
    """The plugins the manifests `found` (by path) describe, each with the skill folders it loads, in the order it
    names them, among `folders` (every skill folder the walk found)."""
    market = found.get(MARKETPLACE)
    if market:
        entries, where = [p for p in market.get("plugins") or [] if isinstance(p, dict)], MARKETPLACE
    elif found.get(PLUGIN_FILE):
        entries, where = [{"name": found[PLUGIN_FILE].get("name"), "source": "./"}], PLUGIN_FILE
    else:
        return []
    have = set(folders)
    out = []
    for entry in entries:
        root = plugin_root(entry, market or {}, repo, commit)
        if root is None or not isinstance(entry.get("name"), str) or not PLUGIN_NAME.match(entry["name"]):
            continue
        own = found.get(f"{root}/{PLUGIN_FILE}" if root else PLUGIN_FILE)
        if own and entry.get("strict") is False and any(k in entry for k in COMPONENTS):
            continue
        named = _paths(entry.get("skills")) + (_paths(own.get("skills")) if own else [])
        dirs = ([] if not root and entry.get("skills") else ["./skills"]) + named
        skills: list[str] = []
        for d in dirs:
            folder = inside(d, root)
            if folder is None:
                continue
            here = [folder] if folder in have else sorted(
                f for f in have if PurePosixPath(f).parent == PurePosixPath(folder))
            skills += [f for f in here if f not in skills]
        if not skills and root in have and not named:
            skills = [root]
        description = entry.get("description") if isinstance(entry.get("description"), str) else \
            own.get("description") if own and isinstance(own.get("description"), str) else ""
        out.append({"name": entry["name"], "root": root, "manifest": where, "skills": skills,
                    "description": " ".join(description.split())[:1024],
                    "mcp": mcp_of(entry.get("mcpServers", (own or {}).get("mcpServers", "./.mcp.json")), root)})
    return out


def mcp_of(declared, root: str) -> dict:
    """Where a plugin's MCP servers are: {"paths": files below the repository root, "inline": servers written in the
    manifest itself}."""
    if isinstance(declared, dict):
        return {"paths": [], "inline": declared}
    paths = [inside(p, root) for p in _paths(declared)]
    return {"paths": [p for p in paths if p], "inline": {}}
