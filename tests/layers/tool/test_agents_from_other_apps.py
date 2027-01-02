"""The agents Claude Code and Codex keep (data/agentimport.json) come over as agents of theirs on the person's press, as
their MCP servers and skills already do: read only when asked, each ticked one made here (engine/kepthelpers.py
import_from), the other apps' files left as they are. A Claude Code subagent file gives its name, its prompt or else its
description as instructions, reading only where every tool it names only reads, a full model id, and where its tools field
lists what it may use, the connectors of its mcp__ entries and skills only with Skill (mcpServers adds and skills preloads
there: neither narrows); a Codex role its developer_instructions and model. A model comes over only as the chat's service
lists it."""
from __future__ import annotations

import json
import sys

import pytest

from mibo.engine import kepthelpers
from mibo.model import modelcatalog
from mibo.store import paths

REVIEWER = """---
name: code-reviewer
description: Reviews code for quality and best practices
tools: Read, Glob, Grep
model: claude-opus-5-5
mcpServers:
  - github
skills: [pdf]
---
You are a senior code reviewer. Report problems by severity.
"""
WRITER = """---
name: writer
description: Drafts replies
tools: [Read, Edit]
model: sonnet
---
"""
TRIAGE = """---
name: triage
description: Files issues
tools: Read, mcp__github__*, mcp__reports__v2__run_query, Skill
model: claude-sonnet-9-9
---
Open an issue for each bug.
"""
OPEN = """---
name: open
description: Anything else
disallowedTools: mcp__*
---
Help with the rest.
"""
BROKEN = "no front matter at all"
CONFIG = """
model = "gpt-6"

[agents.researcher]
description = "Finds sources"
config_file = "agents/researcher-role.toml"
"""
RESEARCHER = """
developer_instructions = "Find three primary sources and cite each."
model = "gpt-6-mini"
"""
LOOSE = """
name = "triager"
description = "Sorts issues"
developer_instructions = "Label each new issue."
"""


@pytest.fixture
def other(monkeypatch, tmp_path):
    """A profile whose Claude Code and Codex keep agents."""
    profile = tmp_path / "profile"
    agents = profile / ".claude" / "agents"
    (agents / "team").mkdir(parents=True)
    (agents / "reviewer.md").write_text(REVIEWER, encoding="utf-8")
    (agents / "team" / "writer.md").write_text(WRITER, encoding="utf-8")
    (agents / "broken.md").write_text(BROKEN, encoding="utf-8")
    (agents / "triage.md").write_text(TRIAGE, encoding="utf-8")
    (agents / "open.md").write_text(OPEN, encoding="utf-8")
    roles = profile / ".codex" / "agents"
    roles.mkdir(parents=True)
    (profile / ".codex" / "config.toml").write_text(CONFIG, encoding="utf-8")
    (roles / "researcher-role.toml").write_text(RESEARCHER, encoding="utf-8")
    (roles / "triager.toml").write_text(LOOSE, encoding="utf-8")
    monkeypatch.setattr(kepthelpers, "profile", lambda: profile)
    return profile


def test_each_definition_maps_to_an_agent_of_theirs(other, tmp_path):
    rows = {row["name"] or row["path"]: row for row in kepthelpers.other_apps(tmp_path)}
    reviewer = rows["code-reviewer"]["agent"]
    assert reviewer == {"name": "code-reviewer", "description": "Reviews code for quality and best practices",
                        "task": "You are a senior code reviewer. Report problems by severity.", "reads_only": True,
                        "model": "claude-opus-5-5", "connectors": [], "skills": []}
    # A tool that changes files means default permissions; an alias names no model here; no prompt, its description.
    writer = rows["writer"]["agent"]
    assert (writer["reads_only"], writer["model"], writer["task"], writer["connectors"]) == (False, "", "Drafts replies", [])
    # Its tools list gives the servers of its mcp__ entries, a name holding __ whole, and every skill with Skill.
    triage = rows["triage"]["agent"]
    assert (triage["reads_only"], triage["connectors"], triage["skills"]) == (False, ["github", "reports__v2"], None)
    # No tools list: everything but what it withholds.
    assert (rows["open"]["agent"]["connectors"], rows["open"]["agent"]["skills"]) == ([], None)
    assert [row["problem"] for row in rows.values() if row["app"] == "Claude Code" and not row["name"]] == ["agent_unreadable"]
    if sys.version_info < (3, 11):
        return
    researcher, triager = rows["researcher"], rows["triager"]
    assert researcher["app"] == triager["app"] == "Codex"
    assert (researcher["agent"]["task"], researcher["agent"]["model"], researcher["description"]) == (
        "Find three primary sources and cite each.", "gpt-6-mini", "Finds sources")
    assert (triager["agent"]["task"], triager["readsOnly"]) == ("Label each new issue.", False)
    # The role file config.toml names is listed once.
    assert sum(row["path"].endswith("researcher-role.toml") for row in rows.values()) == 1


def test_the_ticked_ones_come_over_once_on_the_page_and_the_files_stay(app, other, monkeypatch, tmp_path):
    # The chat's service lists the reviewer's model and not the triager's.
    catalogue = tmp_path / "catalogue.json"
    catalogue.write_text(json.dumps({"providers": {"here": {"api": app.model.url, "models": {"claude-opus-5-5": {}}}}}),
                         encoding="utf-8")
    monkeypatch.setattr(modelcatalog, "PATH", catalogue)
    listed = app.post("/api/agents/import", {"list": True}, own_page=True).json()["found"]
    assert all("agent" not in row for row in listed)
    reviewer = next(row for row in listed if row["name"] == "code-reviewer")
    triage = next(row for row in listed if row["name"] == "triage")
    assert reviewer["readsOnly"] and not reviewer["have"] and reviewer["problem"] == ""
    done = app.post("/api/agents/import", {"import": [reviewer["key"], triage["key"], "nothing"]}, own_page=True).json()
    assert done["added"] == ["code-reviewer", "triage"]
    made = kepthelpers.named(paths.runtime_dir(), "code-reviewer")
    assert (made["task"], made["reads_only"], made["model"], made["connectors"], made["skills"]) == (
        "You are a senior code reviewer. Report problems by severity.", True, "claude-opus-5-5", [], [])
    # A model the chat's service does not list would fail every turn: the chat's own then.
    assert kepthelpers.named(paths.runtime_dir(), "triage")["model"] == ""
    # Listed again, they are there already, and a second import makes none.
    again = app.post("/api/agents/import", {"list": True}, own_page=True).json()["found"]
    assert next(row for row in again if row["name"] == "code-reviewer")["have"]
    assert app.post("/api/agents/import", {"import": [reviewer["key"]]}, own_page=True).json()["added"] == []
    assert (other / ".claude" / "agents" / "reviewer.md").read_text(encoding="utf-8") == REVIEWER


def test_instructions_too_long_to_keep_are_named_and_not_brought(other, tmp_path):
    (other / ".claude" / "agents" / "long.md").write_text(
        "---\nname: long\ndescription: d\n---\n" + "x" * (kepthelpers.TASK_MAX + 1), encoding="utf-8")
    (row,) = [row for row in kepthelpers.other_apps(tmp_path) if row["name"] == "long"]
    assert row["problem"] == "agent_task_long"
    assert kepthelpers.import_from(tmp_path, [row["key"]], 0.0) == []


def test_an_imported_model_is_named_as_the_chats_service_lists_it(monkeypatch, tmp_path):
    catalogue = tmp_path / "catalogue.json"
    catalogue.write_text(json.dumps({"providers": {"relay": {"api": "https://relay.example/v1", "models": {
        "vendor/small-1": {}}}}}), encoding="utf-8")
    monkeypatch.setattr(modelcatalog, "PATH", catalogue)
    service = ("https://relay.example/v1/chat/completions", "vendor/big-1")
    assert kepthelpers.served(service, "small-1") == "vendor/small-1"
    assert kepthelpers.served(service, "vendor/small-1") == "vendor/small-1"
    assert kepthelpers.served(service, "other-2") == kepthelpers.served(None, "small-1") == ""
