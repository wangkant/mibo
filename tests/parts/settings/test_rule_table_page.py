"""Settings' table of permission rules (panels/rules.py): every row with the person's own folders as default rows, a
folder, a site or a program added with Always allow, Ask every time or Never allow, a default row changed into a row
of its own, a row deleted; a program is never always allowed by a word, and what is not a site is no site row. The
Connectors page's mode for a server's write tools replaces their own rows at once, and counts as letting them do more
when one of those rows was tighter."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from harness.app import TOKEN
from harness.folders import Profile

from mibo.app import welcome
from mibo.config import setup_wizard as sw
from mibo.connectors import mcp_tools
from mibo.safety.rules import Rules, wider
from mibo.shell import guards

OWN = {welcome.TOKEN_HEADER: TOKEN, "X-Mibo-Window": "own"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    Profile(tmp_path / "profile", monkeypatch)
    monkeypatch.setattr(sw, "probe_key", lambda *a, **kw: sw.Probe("http://127.0.0.1", 200, ""))
    monkeypatch.setattr(guards.Keeper, "keep", lambda self: self.read())
    workspace = welcome.Workspace(tmp_path / "app")
    app = welcome.create_app(workspace.home, TOKEN, workspace=workspace)
    app.state.window = SimpleNamespace(frame_key="own", is_own_page=lambda key: key == "own", pane=None)
    yield TestClient(app, base_url="http://127.0.0.1")
    workspace.close()


def rules(client, **change) -> list[dict]:
    answer = client.post("/api/rules", headers=OWN, json=change) if change else client.get("/api/rules", headers=OWN)
    assert answer.status_code == 200, answer.json()
    return answer.json()["rows"]


def test_the_table_lists_adds_changes_and_deletes_rows(client, tmp_path):
    profile = tmp_path / "profile"
    own = [r for r in rules(client) if r["id"] is None]
    assert {(r["kind"], r["decision"], r["access"]) for r in own} == {("folder", "allow", "change")}
    assert str(profile / "Desktop") in {r["key"] for r in own}
    # A default row changed: a row of its own, the default gone.
    rows = rules(client, change={"kind": "folder", "key": str(profile / "Desktop"), "decision": "allow",
                                 "access": "read"})
    (desktop,) = [r for r in rows if r["key"] == str(profile / "Desktop")]
    assert (desktop["decision"], desktop["access"], desktop["own"], desktop["by"]) == ("allow", "read", True,
                                                                                       "settings")
    # A site by its address, a program by a word, a folder by its path.
    rows = rules(client, add={"kind": "site", "key": "https://www.Example.com/item?x=1", "decision": "ask"})
    assert [(r["key"], r["decision"]) for r in rows if r["kind"] == "site"] == [("example.com", "ask")]
    rows = rules(client, add={"kind": "program", "key": "  Wallet  ", "decision": "deny"})
    assert [(r["key"], r["match"]) for r in rows if r["kind"] == "program"] == [("Wallet", "name")]
    work = tmp_path / "work"
    work.mkdir()
    rows = rules(client, add={"kind": "folder", "key": str(work), "decision": "deny"})
    (folder,) = [r for r in rows if r["key"] == str(work)]
    rows = rules(client, change={"id": folder["id"], "decision": "allow"})
    assert [(r["decision"], r["access"]) for r in rows if r["key"] == str(work)] == [("allow", "change")]
    rows = rules(client, remove=folder["id"])
    assert str(work) not in {r["key"] for r in rows}
    # A row of the same thing replaces it.
    rows = rules(client, add={"kind": "site", "key": "example.com", "decision": "deny"})
    assert [(r["key"], r["decision"]) for r in rows if r["kind"] == "site"] == [("example.com", "deny")]


def test_a_program_is_never_always_allowed_by_a_word_and_what_is_not_a_site_is_no_row(client):
    for add, error in (({"kind": "program", "key": "notepad", "decision": "allow"}, "program_allow"),
                       ({"kind": "program", "key": "a\\b", "decision": "deny"}, "program_invalid"),
                       ({"kind": "site", "key": "localhost-ish", "decision": "deny"}, "site_invalid"),
                       ({"kind": "connector", "key": "tracker", "decision": "deny"}, "rules_invalid"),
                       ({"kind": "site", "key": "example.com", "decision": "sometimes"}, "rules_invalid")):
        answer = client.post("/api/rules", headers=OWN, json={"add": add})
        assert (answer.status_code, answer.json()["error"]) == (400, error), add
    assert client.post("/api/rules", headers=OWN, json={"remove": 999}).status_code == 404


def test_a_write_groups_mode_replaces_its_tools_own_rows_at_once(tmp_path):
    issue = mcp_tools.clean_tool({"name": "create_issue", "description": "Opens an issue", "annotations": {},
                                  "inputSchema": {"type": "object", "properties": {"title": {"type": "string"}}}})
    grants = mcp_tools.Grants(tmp_path)
    grants.set_mode("tracker", issue, mcp_tools.NEVER)
    # The group set to auto review would take the tool's Never allow with it: it lets it do more.
    held = grants.group_held("tracker", [issue])
    assert held == ["deny"] and wider(mcp_tools.DECISION_OF.get(mcp_tools.AUTO, ""), held[0])
    grants.set_group("tracker", mcp_tools.ASK, [issue])
    rows = Rules(mcp_tools.desktop_dir(tmp_path)).rows("connector")
    assert [(r.get("group"), r.get("tool"), r["decision"]) for r in rows] == [("write", None, "ask")]
    assert grants.mode("tracker", issue)[0] == mcp_tools.ASK


def test_a_program_added_by_its_file_is_asked_or_never_allowed_too(client, tmp_path):
    exe = tmp_path / "tool.exe"
    exe.write_bytes(b"MZ")
    answer = client.post("/api/rules", headers=OWN, json={"add": {"kind": "program", "key": str(exe),
                                                                  "decision": "allow"}})
    assert (answer.status_code, answer.json()["error"]) == (400, "program_allow")
    rows = rules(client, add={"kind": "program", "key": str(exe), "decision": "ask"})
    assert [(r["match"], r["decision"]) for r in rows if r["kind"] == "program"] == [("path", "ask")]
