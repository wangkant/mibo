"""A skill that needs an MCP server brings it: the catalog's build reads a plugin's MCP configuration as Claude Code
documents it and a skill's own dependencies in Codex's agents/openai.yaml (tools/skillmarket/servers.py), gives a
plugin's servers to its skills and lists a skill that brings its server as one that works whole. The app lists the
skill with the server, installs the skill alone, and adds the server only on the press of its own form, which goes on
to the sign-in as any connector's does (mibo/connectors/mcp_market.carried). A scheduled run may load the person's
skills and still acts only within its areas (mibo/engine/schedule_tool.py). No test reaches the network."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest
from harness.model import call, say
from harness.wait import until

from mibo.connectors import mcp_hub, mcp_market, mcp_tools
from mibo.connectors.mcp_client import McpError
from mibo.safety import acting
from mibo.skills import market, store

ROOT = Path(__file__).resolve().parents[3]
TOOL = ROOT / "tools" / "skillmarket"
REPO, COMMIT = "someone/kit", "a" * 40


def _load():
    """build.py, loaded as it runs; the names it takes leave sys.modules and sys.path again."""
    path = list(sys.path)
    sys.path[:0] = [str(TOOL), str(ROOT / "tools")]
    try:
        spec = importlib.util.spec_from_file_location("build", TOOL / "build.py")
        module = sys.modules["build"] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        sys.path[:] = path
        for name in ("build", "places", "plugins", "servers"):
            sys.modules.pop(name, None)
    return module


build = _load()
servers = build.servers
LATEST = {("npm", "@acme/tracker-mcp"): "2.1.0"}
MCP_JSON = {"mcpServers": {
    "notes": {"type": "http", "url": "https://mcp.notes.example/mcp"},
    "tracker": {"command": "npx", "args": ["-y", "@acme/tracker-mcp", "--board", "${BOARD:-main}"],
                "env": {"TRACKER_TOKEN": "${TRACKER_TOKEN}", "MODE": "read"}},
    "keyed": {"type": "http", "url": "https://api.keyed.example/mcp", "headers": {"Authorization": "Bearer ${KEY}"}},
    # A program shipped inside the plugin: the app installs a skill's folder only.
    "bundled": {"command": "${CLAUDE_PLUGIN_ROOT}/bin/server", "args": []},
    "unpinnable": {"command": "npx", "args": ["-y", "nobody-knows-mcp"]}}}


def _latest(kind: str, package: str) -> str:
    return LATEST.get((kind, package), "")


def _read(items: list[dict]) -> dict[str, dict]:
    """The items as the app reads them, by name."""
    return {one["name"]: one for one in (mcp_market.entry(item) for item in items)}


def test_a_plugins_servers_and_a_skills_dependencies_read_as_the_connector_market_reads_its_own() -> None:
    read = _read(servers.from_configs(REPO, MCP_JSON, _latest))
    assert sorted(read) == ["keyed", "notes", "tracker"]
    # The form the bare file takes (no mcpServers) reads the same.
    assert _read(servers.from_configs(REPO, MCP_JSON["mcpServers"], _latest)) == read
    (notes,), (tracker,), (keyed,) = read["notes"]["ways"], read["tracker"]["ways"], read["keyed"]["ways"]
    assert (notes["kind"], notes["url"], notes["inputs"], notes["signin"]) == ("remote", "https://mcp.notes.example/mcp",
                                                                             [], True)
    assert read["notes"]["id"] == "io.github.someone/notes" and read["notes"]["repo"] == f"https://github.com/{REPO}"
    # A package named without a version is pinned at its latest; a value from the environment is asked for, secret.
    assert tracker["where"] == "MODE=read npx -y @acme/tracker-mcp@2.1.0 --board <BOARD>" and tracker["fixed"] == {"MODE": "read"}
    asked = {row["name"]: (row["required"], row["secret"], row["default"]) for row in tracker["inputs"]}
    assert asked == {"BOARD": (True, True, "main"), "TRACKER_TOKEN": (True, True, "")}
    assert [(row["name"], row["secret"]) for row in keyed["inputs"]] == [("KEY", True)] and keyed["signin"] is False
    spec, _ = mcp_market.build(read["tracker"], 0, {"env:TRACKER_TOKEN": "tok"}, "tracker")
    assert spec["tracker"]["args"] == ["-y", "@acme/tracker-mcp@2.1.0", "--board", "main"] and spec["tracker"]["env"]["TRACKER_TOKEN"]

    yaml_text = ("dependencies:\n  tools:\n"
                 "    - {type: mcp, value: docs, description: Searches the docs, url: 'https://docs.example/mcp'}\n"
                 "    - {type: mcp, value: local-docs, transport: stdio, command: 'uvx docs-mcp==1.4.0'}\n"
                 "    - {type: env_var, value: DOCS_KEY}\n")
    read = _read(servers.from_openai_yaml(REPO, yaml_text, _latest))
    assert sorted(read) == ["docs", "local-docs"]
    assert read["docs"]["about"]["en"] == "Searches the docs" and read["docs"]["ways"][0]["url"] == "https://docs.example/mcp"
    assert read["local-docs"]["ways"][0]["where"] == "uvx docs-mcp==1.4.0"
    assert servers.from_openai_yaml(REPO, "dependencies: [", _latest) == []
    # A command with an unclosed quote is left out, and the build reads the skill's other servers all the same.
    broken = yaml_text.replace("command: 'uvx docs-mcp==1.4.0'", "command: 'uvx \"docs-mcp'")
    assert sorted(_read(servers.from_openai_yaml(REPO, broken, _latest))) == ["docs"]


def test_the_build_gives_a_plugins_servers_to_its_skills_and_lists_a_skill_that_brings_its_server(tmp_path) -> None:
    found = {build.MARKETPLACE: {"plugins": [{"name": "kit", "source": "./plugins/kit"},
                                             {"name": "inline", "source": "./plugins/inline"}]},
             "plugins/kit/.claude-plugin/plugin.json": {"name": "kit"},
             "plugins/inline/.claude-plugin/plugin.json": {"name": "inline", "mcpServers": {"notes": MCP_JSON["mcpServers"]["notes"]}}}
    folders = ["plugins/kit/skills/a", "plugins/kit/skills/b", "plugins/inline/skills/c"]
    plugins = build.plugins_of(found, REPO, COMMIT, folders)
    assert [p["mcp"] for p in plugins] == [{"paths": ["plugins/kit/.mcp.json"], "inline": {}},
                                           {"paths": [], "inline": {"notes": MCP_JSON["mcpServers"]["notes"]}}]
    net = build.Net(tmp_path / "cache", "2027-01-01", offline=False)
    asked = []

    def read(url, headers=None):
        asked.append(url)
        if url.endswith("/.mcp.json"):
            return json.dumps(MCP_JSON).encode()
        # npm knows the tracker's latest version, and no package of the unpinnable one's name.
        return json.dumps({"version": "2.1.0"}).encode() if "tracker-mcp" in url else None
    net.read = read
    result = {"repo": REPO, "commit": COMMIT, "plugins": plugins, "skills": [
        {"path": folder, "servers": [], "signals": {"tools": ["mcp"], "coding": 0, "coding_body": 0, "host": 0,
                                                    "host_body": 0}, "runtimes": []} for folder in folders]}
    build.plugin_servers(net, result)
    assert asked[0] == f"https://raw.githubusercontent.com/{REPO}/{COMMIT}/plugins/kit/.mcp.json"
    assert [[s["listing"]["name"] for s in one["servers"]] for one in result["skills"]] == [
        ["notes", "tracker", "keyed"], ["notes", "tracker", "keyed"], ["notes"]]
    # Kept by commit: read again, the cache answers.
    asked.clear()
    build.mcp_files(net, REPO, COMMIT, ["plugins/kit/.mcp.json"])
    assert asked == []
    # A skill that needs an MCP server and brings it works whole; one that brings none still does part of its work.
    one = result["skills"][0]
    assert build.fit_of(one, "", "") == ("ready", "")
    assert build.fit_of({**one, "servers": []}, "", "") == ("partial", build.FIT_NOTES["mcp"])


# ------------------------------------------------------------------- the app

def _home() -> Path:
    return Path(os.environ["AGENT_HOME"])


SKILL_FILES = {"SKILL.md": b"---\nname: notes-digest\ndescription: Sums up the week's notes.\n---\n\nUse the notes tools.\n"}
SKILL_ID, SERVER_ID = "someone/notes-digest", "io.github.someone/notes"


def _catalog(home: Path) -> None:
    """A refreshed catalog holding one skill that brings the notes server."""
    listed = {path: hashlib.sha256(data).hexdigest() for path, data in SKILL_FILES.items()}
    entry = {"id": SKILL_ID, "name": "notes-digest", "title": {"zh": "笔记摘要", "en": "Notes digest"},
             "source": {"repo": REPO, "path": "plugins/kit/skills/notes-digest", "commit": COMMIT,
                        "url": f"https://github.com/{REPO}/tree/{COMMIT}/plugins/kit/skills/notes-digest"},
             "licence": {"spdx": "MIT", "installable": True}, "fit": "ready", "files": listed,
             "hash": market.listed_hash(listed), "scan": {"risk": "none", "notes": []},
             "servers": servers.from_configs(REPO, {"notes": MCP_JSON["mcpServers"]["notes"]}, _latest)}
    kept = store._records_path(home).parent / "market" / "skills.json"
    kept.parent.mkdir(parents=True, exist_ok=True)
    kept.write_text(json.dumps({"version": market.VERSION, "built_at": "9999", "sources": [], "skills": [entry]}),
                    encoding="utf-8")


async def _clean(system: str, messages: list[dict]) -> str:
    return json.dumps({"turns_on_person": False, "sends_data": False, "why": ""})


@pytest.fixture
def offered(app, monkeypatch):
    """The catalog above; the skill's files fetched as listed and read clean by the reviewer; the server asking for a
    sign-in when it is reached, and the sign-ins begun kept."""
    _catalog(_home())

    async def fetched(home, one):
        return dict(SKILL_FILES)

    async def refused(self, timeout):
        raise McpError("oauth", "401")

    async def kept(*args, **kwargs):
        return False
    signed = []
    monkeypatch.setattr(market, "fetch", fetched)
    monkeypatch.setattr(market, "refresh", kept)
    monkeypatch.setattr(market, "_answered", {})
    monkeypatch.setattr(acting, "reviewer", lambda workspace: _clean)
    monkeypatch.setattr(mcp_hub.Connection, "open", refused)
    monkeypatch.setattr(mcp_hub.Hub, "sign_in", lambda self, name, callback, lang: signed.append(name))
    return signed


def _row(app) -> dict:
    return next(one for one in app.get("/api/skills/market").json()["skills"] if one["id"] == SKILL_ID)


def test_the_market_lists_the_skill_with_its_server_and_installing_the_skill_adds_no_server(app, offered) -> None:
    (server,) = _row(app)["servers"]
    assert (server["id"], server["installed"], server["reviewed"]) == (SERVER_ID, "", False)
    answer = app.post("/api/skills/market", {"install": SKILL_ID}, own_page=True).json()
    assert next(row for row in answer["skills"] if row["id"] == SKILL_ID)["installed"]
    # Until the person takes the offer, or if they decline it, the skill alone is installed.
    assert mcp_tools.load_config(_home())["mcpServers"] == {}
    assert _row(app)["servers"][0]["installed"] == ""


def test_the_servers_form_installs_it_from_the_skills_entry_and_goes_on_to_the_sign_in(app, offered) -> None:
    carried = app.get(f"/api/mcp/market/carried?skill={SKILL_ID}").json()["servers"]
    assert [(one["id"], one["installed"]) for one in carried] == [(SERVER_ID, "")]
    answer = app.post("/api/mcp/market", {"install": SERVER_ID, "skill": SKILL_ID, "way": 0, "values": {}, "signin": True},
                      own_page=True).json()
    assert answer["added"] == ["notes"]
    assert mcp_tools.load_config(_home())["mcpServers"]["notes"]["url"] == "https://mcp.notes.example/mcp"
    until(lambda: offered == ["notes"], seconds=10, step=0.05, what="the sign-in")
    assert _row(app)["servers"][0]["installed"] == "notes"
    # Only a server the catalog's entry for the skill names is installed so.
    for skill, ident in ((SKILL_ID, "io.github.someone/other"), ("someone/missing", SERVER_ID)):
        refused = app.post("/api/mcp/market", {"install": ident, "skill": skill}, own_page=True)
        assert refused.json()["error"] == "market_gone"
    assert app.get("/api/mcp/market/carried?skill=someone/missing").json()["error"] == "market_gone"


# ------------------------------------------------------------- scheduled runs

TASK = {"title": "Brief", "kind": "task", "request": "Write my morning brief with my brief skill",
        "rule": {"repeat": "daily", "time": "08:00"}}


def test_a_run_loads_a_skill_and_still_cannot_act_beyond_its_areas(app, tmp_path) -> None:
    folder = _home() / "skills" / "morning-brief"
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text("---\nname: morning-brief\ndescription: Writes the morning brief. Use for a brief."
                                     "\n---\n\n1. Read the calendar.\n2. Save brief.txt.\n", encoding="utf-8")
    target = tmp_path / "brief.txt"
    (task,) = app.post("/api/schedule", {"action": "create", "fields": TASK}).json()["tasks"]
    app.model.script(call("use_skill", name="morning-brief"), call("write_file", path=str(target), content="Brief."),
                     say("The brief waits for you."))
    app.post("/api/schedule", {"action": "run", "id": task["id"]})
    until(lambda: (r := app.get("/api/schedule").json()["tasks"][0]["runs"]) and r[0]["state"] == "done", 60, 0.05,
          "the run")
    first, loaded, wrote = (r["body"]["messages"] for r in app.model.asked("reply")[:3])
    assert "morning-brief" in json.dumps(first) and "<available_skills>" in json.dumps(first)
    assert "<skill_content" in loaded[-1]["content"] and "Read the calendar" in loaded[-1]["content"]
    # The skill grants nothing: writing a file stays outside what this task may do, while use_skill is among its tools.
    refused = wrote[-1]["content"]
    assert refused.startswith('Error: unknown tool "write_file"') and "use_skill" in refused and not target.exists()
