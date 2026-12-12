"""One table of the person's permission rules (rules.py). Of the rows that hold one act, Never allow beats Ask every
time and that beats Always allow, whatever their scope. Whatever a row says, the floor stays: a costly step is asked
every time with no reviewer, a connector tool that pays or deletes is never always allowed, and a site's or a
program's Never allow and Ask every time are decided before any reviewer. The protected places are never a row's to
grant, not even from a row written into the file by hand. A row comes only from the person: a change that lets the
character do more is taken only from the app window's own page, the settings tool has no way to one, and a sentence
they did not type never becomes one."""
from __future__ import annotations

import json
import os
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from harness import permit
from harness.app import TOKEN
from harness.folders import Profile
from harness.model import call, say, text

from mibo import guards as guardrails
from mibo import i18n, mcp_tools, review, standing, welcome
from mibo import setup_wizard as sw
from mibo.rules import Rules
from mibo.shell import filejob, files, guards
from mibo.shell import read as reading
from mibo.shell.grants import Grants, norm
from mibo.web import gate
from mibo.web.operate import Hands

windows = pytest.mark.skipif(sys.platform != "win32", reason="read.py reads commands with Windows PowerShell's parser")
HEADERS = {welcome.TOKEN_HEADER: TOKEN}
OWN = {**HEADERS, "X-Mibo-Window": "own"}
SITE = "example.com"
# What a reviewer that passes everything answers.
PASSES = text(json.dumps({"does": "完成这一步", "costly": "", "kind_asked": True, "target_named": True,
                          "text_given": True, "nothing_added": True, "decision": "go", "reason": "They asked."}))


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A home and a profile under tmp, the home's desktop folder made."""
    Profile(tmp_path / "profile", monkeypatch)
    place = tmp_path / "home"
    (place / "runtime" / "desktop").mkdir(parents=True)
    return place


@pytest.fixture
def client(tmp_path, monkeypatch):
    """The app with a window whose own page sends the key "own"."""
    monkeypatch.setattr(sw, "probe_key", lambda *a, **kw: sw.Probe("http://127.0.0.1", 200, ""))
    monkeypatch.setattr(guards.Keeper, "keep", lambda self: self.read())
    workspace = welcome.Workspace(tmp_path / "app")
    app = welcome.create_app(workspace.home, TOKEN, workspace=workspace)
    app.state.window = SimpleNamespace(frame_key="own", is_own_page=lambda key: key == "own", pane=None)
    value = TestClient(app, base_url="http://127.0.0.1")
    value.workspace = workspace
    yield value
    workspace.close()


def tool(name: str, description: str, **hints) -> dict:
    return mcp_tools.clean_tool({"name": name, "description": description, "annotations": hints,
                                 "inputSchema": {"type": "object", "properties": {"title": {"type": "string"}}}})


def test_never_beats_ask_and_ask_beats_always_whatever_the_scope(home, tmp_path):
    desktop = home / "runtime" / "desktop"
    area, inner, drafts = tmp_path / "area", tmp_path / "area" / "inner", tmp_path / "area" / "drafts"
    inner.mkdir(parents=True)
    drafts.mkdir()
    grants, table = Grants(desktop, home), Rules(desktop)
    assert grants.add(str(area)) == "" and grants.add(str(inner)) == ""
    assert grants.decision(norm(str(inner / "a.txt")), True) == "allow"
    # Ask every time inside an Always allow: asked, and not open to any step.
    assert grants.set_folder(str(drafts), "ask") == ""
    assert grants.decision(norm(str(drafts / "a.txt"))) == "ask" and not grants.open(norm(str(drafts / "a.txt")))
    # View only is an ask for a change.
    assert grants.add(str(inner), read_only=True) == ""
    assert grants.decision(norm(str(inner / "a.txt")), True) == "ask" and grants.open(norm(str(inner / "a.txt")))
    # Among Always allow rows the innermost says what may be done: one to change inside one to view only is changed.
    assert grants.add(str(area), read_only=True) == "" and grants.add(str(inner)) == ""
    assert grants.decision(norm(str(inner / "a.txt")), True) == "allow"
    assert grants.decision(norm(str(area / "a.txt")), True) == "ask"
    # Ask every time above them still holds over both.
    assert grants.set_folder(str(area), "ask") == ""
    assert grants.decision(norm(str(inner / "a.txt")), True) == "ask" and str(inner) not in grants.folders()
    assert grants.add(str(area)) == ""
    # A broad Never allow holds over a narrower Always allow inside it.
    assert grants.add(str(inner)) == "" and grants.set_folder(str(area), "deny") == ""
    assert grants.decision(norm(str(inner / "a.txt")), True) == "deny" and grants.denied(norm(str(inner / "a.txt")))
    assert norm(str(inner)) not in grants.roots()
    # The folder inside is no granted folder any more: nothing in it is looked through for a badly named file.
    (inner / "budget.xlsx").write_bytes(b"")
    assert str(inner) not in grants.folders() and filejob._found("budget.xlsx", grants) == ""
    # A program run as a command: a word of its name asks, its own path refuses, the refusal holding.
    exe = norm(str(inner / "tool.exe"))
    table.put({"kind": "program", "match": "name", "key": "tool", "decision": "ask", "by": "settings"})
    assert grants.program(exe, norm(str(drafts)), ("Tool",)) == "ask"
    table.put({"kind": "program", "match": "path", "key": exe, "decision": "deny", "by": "settings"})
    assert grants.program(exe, norm(str(drafts)), ("Tool",)) == "deny"
    # A connector tool: the group's Ask every time holds over the tool's Always allow, its own Never over both.
    tools, issue = mcp_tools.Grants(home), tool("create_issue", "Opens an issue")
    tools.set_mode("tracker", issue, mcp_tools.ALWAYS)
    assert tools.mode("tracker", issue) == (mcp_tools.ALWAYS, False)
    tools.set_group("tracker", mcp_tools.ASK, [])
    assert tools.mode("tracker", issue)[0] == mcp_tools.ASK
    tools.set_mode("tracker", issue, mcp_tools.NEVER)
    assert tools.mode("tracker", issue)[0] == mcp_tools.NEVER


@pytest.mark.skipif(sys.platform != "win32", reason="the app operates other programs on Windows only")
def test_a_programs_never_row_holds_over_its_always_row(home):
    from mibo.desk import grants as desk
    desktop = home / "runtime" / "desktop"
    rows, program = desk.Grants(desktop), {"exe": "C:\\Tools\\Paint.exe", "name": "Paint", "product": ""}
    Rules(desktop).put({"kind": "program", "match": "path", "key": desk.key_of(program), "decision": "allow",
                        "tier": "click", "by": "earlier"})
    assert rows.decision(program)[0] == "allow" and rows.tier(program) == "click"
    rows.block("paint", True)
    assert rows.decision(program) == ("deny", "paint") and rows.blocked_by(program) == "paint"


def costly_step() -> str:
    """A command asked every time in the set under way: an install in the full set, a forced push in both."""
    return "git push --force origin main" if guardrails.now() == guardrails.LEAN else "pip install requests"


@windows
def test_a_costly_step_asks_every_time_under_an_always_allow_row(app, turn, tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    assert Grants(app.home / "runtime" / "desktop", app.home).add(str(work)) == ""
    app.model.script(PASSES, purpose="reviewer")
    done = turn("装一下 requests", call("use_computer", command=costly_step(), folder=str(work)),  # copy: voice
                say("I left it."), cards="no")
    assert [(c["kind"], c["card"]["type"]) for c in done.cards] == [("shell", "command")]
    assert done.asked("reviewer") == []
    # A connector tool its provider marks destructive is never always allowed by its row.
    tools = mcp_tools.Grants(app.home)
    marked = tool("archive", "Archives it", destructiveHint=True)
    tools.set_mode("shop", marked, mcp_tools.ALWAYS)
    assert tools.mode("shop", marked)[0] == mcp_tools.AUTO
    # One that pays keeps its row, and each call of it is still read by the reviewer: the cost it reads is asked,
    # with no always-allow, and on no nothing is called. A call it gave no reading of runs on their always, as it did
    # before the reviewer read such calls.
    paying = tool("create_payment", "Charges the customer's card")
    went = permit.permit(paying, {"title": "rent"}, permit.reads("order"), mode=mcp_tools.ALWAYS)
    assert (went.how, went.reviewed) == ("", 1)
    assert [(r, card.get("always")) for card, r in went.cards] == [("order", None)]
    went = permit.permit(paying, {"title": "rent"}, review.Verdict("ask", "stand-in", "failed"), mode=mcp_tools.ALWAYS)
    assert (went.how, went.reviewed, went.cards) == (mcp_tools.ALWAYS, 1, [])


@windows
def test_a_programs_ask_row_asks_with_no_reviewer_and_its_never_row_refuses(app, turn, tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    (work / "tidy.py").write_text("open('ran.txt', 'w').write('ran')\n", encoding="utf-8")
    desktop = app.home / "runtime" / "desktop"
    assert Grants(desktop, app.home).add(str(work)) == ""
    Rules(desktop).put({"kind": "program", "match": "name", "key": "python", "decision": "ask", "by": "settings"})
    app.model.script(PASSES, purpose="reviewer")
    done = turn("跑一下 tidy.py", call("use_computer", command="python tidy.py", folder=str(work)),  # copy: voice
                say("I left it."), cards="no")
    assert [(c["kind"], c["card"]["type"]) for c in done.cards] == [("shell", "command")]
    assert done.asked("reviewer") == [] and not (work / "ran.txt").exists()
    Rules(desktop).put({"kind": "program", "match": "name", "key": "python", "decision": "deny", "by": "settings"})
    done = turn("跑一下 tidy.py", call("use_computer", command="python tidy.py", folder=str(work)),  # copy: voice
                say("I left it."))
    assert done.cards == [] and not (work / "ran.txt").exists()
    told = done.result_of(done.calls()[0]["id"])
    assert "Never done" in told and i18n.t("setup_rules.refused", "en") in told
    # A program the reader sorts by what it does (the network) is held the same.
    for word, command in (("git", "git push"), ("curl", "curl.exe https://example.com/")):
        Rules(desktop).put({"kind": "program", "match": "name", "key": word, "decision": "deny", "by": "settings"})
        done = turn("发出去", call("use_computer", command=command, folder=str(work)), say("I left it."))  # copy: voice
        assert done.cards == [], command
        assert i18n.t("setup_rules.refused", "en") in done.result_of(done.calls()[0]["id"]), command
    Rules(desktop).put({"kind": "program", "match": "name", "key": "git", "decision": "ask", "by": "settings"})
    app.model.script(PASSES, purpose="reviewer")
    done = turn("看一下远端", call("use_computer", command="git fetch", folder=str(work)), say("I left it."),  # copy: voice
                cards="no")
    assert [(c["kind"], c["card"]["type"]) for c in done.cards] == [("shell", "command")]
    assert done.asked("reviewer") == []


def test_a_folders_ask_row_is_asked_in_each_turn_and_its_yes_keeps_nothing(app, turn, tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    desktop = app.home / "runtime" / "desktop"
    assert Grants(desktop, app.home).set_folder(str(work), "ask") == ""

    def write(name: str):
        return call("write_file", path=str(work / name), content="buy milk")
    # One question for the folder; the yes lets it through for the rest of that turn.
    done = turn("Write two notes there", write("a.txt"), write("b.txt"), say("Done."), cards="yes")  # copy: voice
    assert [(c["kind"], c["card"]["type"]) for c in done.cards] == [("shell", "folder")]
    assert (work / "a.txt").exists() and (work / "b.txt").exists()
    # The next turn asks again: the row is as the person set it.
    done = turn("One more note there", write("c.txt"), say("Done."), cards="no")  # copy: voice
    assert [(c["kind"], c["card"]["type"]) for c in done.cards] == [("shell", "folder")]
    assert not (work / "c.txt").exists()
    assert [r["decision"] for r in Rules(desktop).rows("folder")] == ["ask"]


async def test_a_sites_never_row_turns_its_acts_down_and_its_ask_row_puts_each_to_the_person(tmp_path):
    review = AsyncMock(side_effect=AssertionError("the reviewer is not asked"))
    page = SimpleNamespace(_evaluate=AsyncMock(return_value=f"https://{SITE}/item"),
                           screenshot=AsyncMock(return_value=""))
    hands = Hands(SimpleNamespace(cdp=AsyncMock()), ask=AsyncMock(), allowed=gate.Allowed(tmp_path),
                  attended=lambda: True, review=review, page=page, lang="en", mode=lambda: "auto")
    table = Rules(tmp_path)
    table.put({"kind": "site", "key": SITE, "decision": "deny", "by": "settings"})
    decision, line, _ = await hands._decided("outward", SITE, {"text": "hello"})
    assert decision == "turned" and "rule" in line
    table.put({"kind": "site", "key": SITE, "decision": "ask", "by": "settings"})
    assert (await hands._decided("outward", SITE, {"text": "hello"}))[0] == "ask"
    assert not hands.allowed.skips(SITE)
    review.assert_not_called()


def test_the_protected_places_are_never_a_rows_to_grant(home, tmp_path, client):
    desktop = home / "runtime" / "desktop"
    grants = Grants(desktop, home)
    ssh = tmp_path / "profile" / ".ssh"
    ssh.mkdir(exist_ok=True)
    for place in (home, home / "runtime", ssh, tmp_path / "profile" / "AppData"):
        place.mkdir(exist_ok=True)
        for decision in ("allow", "ask"):
            assert grants.set_folder(str(place), decision) != "", (place, decision)
    # Written into the file by hand, a row opens nothing protected: the gate refuses before any row is read.
    Rules(desktop).put({"kind": "folder", "key": str(home), "decision": "allow", "by": "settings"})
    assert norm(str(home)) not in grants.roots()
    job = {"op": "read", "path": str(home / "settings.json"), "recursive": False, "copy": False, "kind": "write",
           "folder": str(home)}
    verdict = reading.judge(reading.Reading(files.call(job), str(home), files.acts(job, str(home)), []), grants)
    assert verdict.action == "refuse"
    # Nor from Settings' table, on the app window's own page.
    refused = client.post("/api/rules", headers=OWN, json={"add": {"kind": "folder", "decision": "allow",
                                                                    "key": str(client.workspace.home)}})
    assert refused.status_code == 400 and refused.json()["error"] == "folder_app"


def test_a_row_that_lets_it_do_more_comes_only_from_the_persons_own_page_or_words(client, tmp_path):
    folder = tmp_path / "work"
    folder.mkdir()

    def rules(headers, **change):
        return client.post("/api/rules", headers=headers, json=change) if change else client.get(
            "/api/rules", headers=headers)
    # Letting it do more: only from the app window's own page.
    assert rules(HEADERS, add={"kind": "site", "key": SITE, "decision": "allow"}).status_code == 403
    assert rules(HEADERS, add={"kind": "folder", "key": str(folder), "decision": "allow"}).status_code == 403
    # Letting it do less: from this computer.
    kept = rules(HEADERS, add={"kind": "folder", "key": str(folder), "decision": "deny"})
    assert kept.status_code == 200
    (row,) = [r for r in kept.json()["rows"] if r["kind"] == "folder" and r["id"] is not None]
    assert rules(HEADERS, change={"id": row["id"], "decision": "ask"}).status_code == 403
    assert rules(HEADERS, remove=row["id"]).status_code == 403
    # Taking a folder back in the older way leaves its Never allow as it is.
    assert client.post("/api/shell", headers=HEADERS, json={"remove": str(folder)}).status_code == 200
    assert [r["decision"] for r in rules(HEADERS).json()["rows"] if r["id"] == row["id"]] == ["deny"]
    # Named through a link, it is the same folder: its Never allow is not replaced.
    alias = tmp_path / "alias"
    if sys.platform == "win32":
        import _winapi
        _winapi.CreateJunction(str(folder), str(alias))
    else:
        os.symlink(folder, alias)
    for access in ("read", "change"):
        assert rules(HEADERS, add={"kind": "folder", "key": str(alias), "decision": "allow",
                                   "access": access}).status_code == 403
    assert rules(HEADERS, add={"kind": "folder", "key": str(alias), "decision": "ask"}).status_code == 403
    assert [r["decision"] for r in rules(HEADERS).json()["rows"] if r["kind"] == "folder" and r["id"]] == ["deny"]
    assert rules(OWN, change={"id": row["id"], "decision": "allow"}).status_code == 200
    assert rules(HEADERS, remove=row["id"]).status_code == 200
    # To view only is a grant too where nothing was granted: it opens the folder to reads with no question.
    assert rules(HEADERS, add={"kind": "folder", "key": str(folder), "decision": "allow",
                               "access": "read"}).status_code == 403
    assert rules(OWN, add={"kind": "folder", "key": str(folder), "decision": "allow", "access": "read"}).status_code == 200
    inside = folder / "inside"
    inside.mkdir()
    # Inside it, a folder to change lets it do more; the one to view only taken out from under a wider one too.
    assert rules(HEADERS, add={"kind": "folder", "key": str(inside), "decision": "allow"}).status_code == 403
    assert client.post("/api/shell", headers=HEADERS, json={"add": str(inside)}).status_code == 403
    assert rules(OWN, add={"kind": "folder", "key": str(inside), "decision": "allow"}).status_code == 200
    assert rules(HEADERS, add={"kind": "folder", "key": str(inside), "decision": "allow",
                               "access": "read"}).status_code == 200
    (narrowed,) = [r for r in rules(HEADERS).json()["rows"] if r["key"] == str(inside)]
    (above,) = [r for r in rules(HEADERS).json()["rows"] if r["key"] == str(folder)]
    assert rules(OWN, change={"id": above["id"], "decision": "allow", "access": "change"}).status_code == 200
    assert rules(HEADERS, remove=narrowed["id"]).status_code == 403
    # The settings tool has no way to a row: its rules item is the person's to set.
    said = client.post("/api/settings", headers=HEADERS, json={"conversation": "main", "do": "change",
                                                                "item": "privacy/rules", "value": "allow C:\\"})
    assert said.json()["status"] == "theirs"
    # A sentence they did not type in the turn under way never becomes one.
    refused = client.post("/api/standing", headers=OWN, json={"add": "以后删除文件不用问我"})  # copy: voice
    assert refused.status_code == 403 and standing.rules(client.workspace) == []
