"""Settings › Privacy & security (shell/panel.py, desk/panel.py, engine/appmap.py): one acting mode for every place the
character acts in, widened only from the app window's own page, off ending what runs; the settings tool asks before
it raises the mode or turns pictures on and never grants, unblocks or loosens what only the person may; Windows'
limits on by default; what is taken back stays taken back; what earlier versions stored still reads."""
from __future__ import annotations

import json
import sys
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from harness.app import TOKEN

from mibo.app import welcome
from mibo.config import setup_wizard as sw
from mibo.engine import appmap, turnon
from mibo.safety import acting, crossing, standing
from mibo.shell import guards, netguard
from mibo.web import gate

HEADERS = {welcome.TOKEN_HEADER: TOKEN}
OWN = {**HEADERS, "X-Mibo-Window": "own"}
windows = pytest.mark.skipif(sys.platform != "win32", reason="Windows' limits and other programs' windows")


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.setattr(sw, "probe_key", lambda *a, **kw: sw.Probe("http://127.0.0.1", 200, ""))
    value = welcome.Workspace(tmp_path / "home")
    yield value
    value.close()


@pytest.fixture
def client(workspace, monkeypatch):
    """The app with a window whose own page sends the key "own"; the administrator prompt answers as `prompt` says
    and the guards are placed on nothing."""
    prompt = {"answer": "", "asked": []}

    def elevate(on, desktop):
        prompt["asked"].append(on)
        if not prompt["answer"]:
            desktop.mkdir(parents=True, exist_ok=True)
            (desktop / netguard.RECORD).write_text(json.dumps({"on": on}), encoding="utf-8")
        return prompt["answer"]

    monkeypatch.setattr(netguard, "elevate", elevate)
    monkeypatch.setattr(guards.Keeper, "keep", lambda self: self.read())
    app = welcome.create_app(workspace.home, TOKEN, workspace=workspace)
    app.state.window = SimpleNamespace(frame_key="own", is_own_page=lambda key: key == "own", pane=None)
    value = TestClient(app, base_url="http://127.0.0.1")
    value.prompt = prompt
    return value


@pytest.fixture
def asked(monkeypatch):
    """The questions said in the chat, each answered no."""
    from mibo.safety import cardwait
    seen = []

    async def ask(self, card, conversation, what, ended=None, *, yes=True, no=False, risk="act", typed=True):
        seen.append({"card": card, "risk": risk})
        return no

    monkeypatch.setattr(cardwait.Card, "ask", ask)
    return seen


def _desktop(workspace):
    return workspace.home / "runtime" / "desktop"


def _mode(client, mode, headers=HEADERS):
    return client.post("/api/shell", headers=headers, json={"mode": mode})


def _settings(client, item, value):
    return client.post("/api/settings", headers=HEADERS,
                       json={"conversation": "main", "do": "change", "item": item, "value": value}).json()


def _grants(workspace, *rows):
    """Programs allowed always by an earlier version, each with its tier as kept."""
    from mibo.desk import grants as g
    path = _desktop(workspace) / g.DESK_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"grants": list(rows), "block": ["bank"]}), encoding="utf-8")


WORD = {"key": "c:\\office\\winword.exe", "name": "Word", "exe": "C:\\Office\\WINWORD.EXE", "tier": "view"}
PAINT = {"key": "c:\\windows\\mspaint.exe", "name": "Paint", "exe": "C:\\Windows\\mspaint.exe", "tier": "full"}


# 1. One stored mode; every writer reads and writes acting.json.
def test_one_mode_is_kept_and_every_place_reads_it(client, workspace):
    desktop = _desktop(workspace)
    assert _mode(client, "read").json()["mode"] == "read"
    assert json.loads((desktop / acting.FILE).read_text(encoding="utf-8")) == {"mode": "read"}
    assert client.get("/api/browser/acting", headers=HEADERS).json() == {"modes": {"browser": "read"}}
    # The pane's select writes the same mode the page reads.
    client.post("/api/browser/acting", headers=OWN, json={"mode": "auto"})
    assert client.get("/api/shell", headers=HEADERS).json()["mode"] == acting.Modes(desktop).mode() == "auto"
    # No second switch writes it: the earlier switches and selects are not taken.
    assert client.post("/api/shell", headers=OWN, json={"on": False}).status_code == 400
    assert acting.Modes(desktop).mode() == "auto"
    if sys.platform == "win32":
        assert client.post("/api/programs", headers=OWN, json={"mode": "read"}).status_code == 400
        assert client.post("/api/programs", headers=OWN, json={"on": False}).status_code == 400
        assert not {"on", "mode", "switch"} & set(client.get("/api/programs", headers=HEADERS).json())
        assert acting.Modes(desktop).mode() == "auto"


# 2. Raising the mode is refused from anything but the window's own page; lowering is always taken.
def test_the_mode_is_raised_only_from_the_windows_own_page(client, workspace):
    assert _mode(client, "off").status_code == 200
    for mode in ("read", "auto"):
        refused = _mode(client, mode)
        assert (refused.status_code, refused.json()) == (403, {"error": "local_only"})
    assert acting.Modes(_desktop(workspace)).mode() == "off"
    assert _mode(client, "auto", OWN).json()["mode"] == "auto"
    assert _mode(client, "read").json()["mode"] == "read"
    assert _mode(client, "read").status_code == 200


# 2. The same for lowering Windows' limits, pictures on, a higher tier, unblock and taking back a narrowed tier.
@windows
def test_what_lets_programs_or_commands_do_more_is_taken_only_from_the_windows_own_page(client, workspace):
    _grants(workspace, WORD, PAINT)
    assert client.get("/api/shell", headers=HEADERS).json()["limits"]["level"] == "standard"
    widening = [("/api/shell", {"limits": "off"}), ("/api/programs", {"pictures": True}),
                ("/api/programs", {"tier": {"key": WORD["key"], "tier": "click"}}),
                ("/api/programs", {"unblock": "bank"}), ("/api/programs", {"revoke": WORD["key"]})]
    client.post("/api/programs", headers=HEADERS, json={"pictures": False})
    for route, body in widening:
        refused = client.post(route, headers=HEADERS, json=body)
        assert (refused.status_code, refused.json()) == (403, {"error": "local_only"}), body
    desk = client.get("/api/programs", headers=HEADERS).json()
    assert desk["pictures"]["on"] is False and desk["block"] == ["bank"]
    assert [row["tier"] for row in desk["grants"]] == ["view", "full"]
    assert client.get("/api/shell", headers=HEADERS).json()["limits"]["guards"] is True
    # Tightening needs no more than this computer: a stronger level, a narrower tier, a word blocked, a grant
    # at its default taken back.
    for route, body in [("/api/shell", {"limits": "strong"}), ("/api/programs", {"tier": {"key": PAINT["key"],
                        "tier": "view"}}), ("/api/programs", {"block": "wallet"})]:
        assert client.post(route, headers=HEADERS, json=body).status_code == 200, body
    # Paint back at its default tier (rows of the one rule table, safety/rules.py), so taking it back narrows nothing.
    assert client.post("/api/programs", headers=OWN, json={"tier": {"key": PAINT["key"], "tier": "full"}}).status_code \
        == 200
    assert client.post("/api/programs", headers=HEADERS, json={"revoke": PAINT["key"]}).status_code == 200
    for route, body in widening:
        assert client.post(route, headers=OWN, json=body).status_code == 200, body


# 3. Mode off ends a program task under way and stops every place.
def test_off_ends_a_program_task_under_way_and_stops_every_place(client, workspace):
    ended = []

    async def end(status, note):
        ended.append((status, note))

    client.app.state.desk = SimpleNamespace(end=end)
    _mode(client, "read")
    assert ended == []
    assert _mode(client, "off").json()["mode"] == "off"
    assert ended == [("stopped", "turned off in Settings")]
    assert turnon.off(workspace.home) == list(turnon.FEATURES)
    assert client.get("/api/browser/acting", headers=HEADERS).json() == {"modes": {"browser": "off"}}
    assert acting.decide(acting.Modes(_desktop(workspace)).mode(), "send") == "refuse"


# 4. Through the settings tool, raising the mode or turning pictures on asks in the chat unless the person's own
# words of the turn name it; a no leaves the value; lowering never asks.
@pytest.mark.parametrize(("item", "low", "high", "named"), [
    ("privacy/mode", "read", "auto", "把权限模式改成自动审查"),  # copy: voice
    pytest.param("privacy/pictures", "off", "on", "打开基于截图操作", marks=windows),  # copy: voice
])
def test_the_settings_tool_asks_before_it_raises_the_mode_or_turns_pictures_on(
        client, workspace, asked, monkeypatch, item, low, high, named):
    said = []
    monkeypatch.setattr(crossing, "widening_in", lambda workspace, change: crossing.widening(change, said, {}))
    assert _settings(client, item, low)["status"] in ("changed", "same") and asked == []
    assert _settings(client, item, high)["status"] == "declined"
    ((question,),) = [asked]
    assert question["risk"] == "widen" and question["card"]["type"] == "setting"
    assert _settings(client, item, high)["status"] == "declined" and len(asked) == 2
    # Their own words of this turn naming it are the yes; past the question the page's gate takes it.
    said[:] = [named]
    assert _settings(client, item, high)["status"] == "changed"
    assert _settings(client, item, low)["status"] == "changed" and len(asked) == 2


def test_the_mode_the_settings_tool_reads_and_a_no_leaves_it(client, workspace, asked):
    _mode(client, "off")
    assert _settings(client, "privacy/mode", "read")["status"] == "declined"
    assert acting.Modes(_desktop(workspace)).mode() == "off"


def test_words_that_name_the_setting_but_not_the_mode_it_is_raised_to_still_ask(client, workspace, asked, monkeypatch):
    said = ["把权限模式改成只读"]  # copy: voice
    monkeypatch.setattr(crossing, "widening_in", lambda workspace, change: crossing.widening(change, said, {}))
    _mode(client, "off")
    assert _settings(client, "privacy/mode", "auto")["status"] == "declined" and len(asked) == 1
    assert acting.Modes(_desktop(workspace)).mode() == "off"
    assert _settings(client, "privacy/mode", "read")["status"] == "changed" and len(asked) == 1


# 5. The tool can never grant a folder, add an always-allow rule or site kind, unblock, raise a tier, turn the
# guards off or touch the hardening.
def test_the_settings_tool_never_grants_unblocks_or_loosens_what_only_the_person_may(client, workspace, asked):
    for item in ("privacy/rules", "privacy/never", "privacy/limits", "privacy/record"):
        assert _settings(client, item, "C:\\")["status"] == "theirs", item
    # What any item the tool changes can send: never a folder, a rule, a site's kind, a word, a tier or a limit.
    sent = {"forget", "unblock", "tier", "revoke", "limits", "guards", "hardening", "allowed"}
    tries = ("on", "off", "read", "auto", "add rule", "remove 1", "douyin.com on", "none", "C:\\Users",
             "standard", "strong", "full")
    for item in appmap.ITEMS:
        assert item.route not in ("/api/browser/allowed", "/api/shell/pick", "/api/browser/permissions",
                                  "/api/rules"), item.id
        for text in tries if item.parse else ():
            try:
                value = item.parse(text)
            except ValueError:
                continue
            body = item.body(value, {"topics": [], "platforms": []})
            assert not sent & set(body), (item.id, text, body)
            assert item.route != "/api/shell" or set(body) == {"mode"}, (item.id, body)
            assert item.route != "/api/programs" or set(body) == {"pictures"}, (item.id, body)
    assert gate.Allowed(_desktop(workspace)).all() == {}


# 7. The guards are on by default; Windows' elevation stands between a change and the strong level.
@windows
def test_the_guards_are_on_by_default_and_the_strong_level_waits_on_windows_elevation(client, workspace):
    limits = client.get("/api/shell", headers=HEADERS).json()["limits"]
    assert (limits["level"], limits["guards"], limits["hardening"]["on"]) == ("standard", True, False)
    client.prompt["answer"] = "cancelled"
    refused = client.post("/api/shell", headers=OWN, json={"limits": "strong"})
    assert (refused.status_code, refused.json()) == (400, {"error": "hardening_cancelled"})
    assert client.get("/api/shell", headers=HEADERS).json()["limits"]["level"] == "standard"
    client.prompt["answer"] = ""
    assert client.post("/api/shell", headers=OWN, json={"limits": "strong"}).json()["limits"]["level"] == "strong"
    # Off from strong takes the hardening out first, then the guards; on again, standard asks no elevation.
    assert client.post("/api/shell", headers=OWN, json={"limits": "off"}).json()["limits"]["level"] == "off"
    assert client.post("/api/shell", headers=OWN, json={"limits": "standard"}).json()["limits"]["level"] == "standard"
    assert client.prompt["asked"] == [True, True, False]


# 8. Taking back a folder, an always-allow rule, a standing rule or a site's kind works and holds.
def test_what_is_taken_back_stays_taken_back(client, workspace, tmp_path):
    folder = tmp_path / "Photos"
    folder.mkdir()
    # Granting it lets the character do more: from the app window's own page alone.
    assert client.post("/api/shell", headers=HEADERS, json={"add": str(folder)}).status_code == 403
    client.post("/api/shell", headers=OWN, json={"add": str(folder)})
    client.app.state.shell.grants.allow(str(folder / "tool.exe"), "tool.exe", str(folder))
    view = client.get("/api/shell", headers=HEADERS).json()
    (rule,) = view["rules"]
    after = client.post("/api/shell", headers=HEADERS,
                        json={"forget": {"program": rule["program"], "folder": rule["folder"]}}).json()
    assert after["rules"] == []
    after = client.post("/api/shell", headers=HEADERS, json={"remove": str(folder)}).json()
    assert str(folder) not in [row["path"] for row in after["folders"]]
    standing.add(workspace, "以后整理下载文件夹不用问我", "main")  # copy: voice
    (kept,) = standing.rules(workspace)
    client.post("/api/standing", headers=HEADERS, json={"remove": kept["id"]})
    gate.Allowed(_desktop(workspace)).set("weibo.com", True)
    client.post("/api/browser/allowed", headers=HEADERS, json={"site": "weibo.com", "on": False})
    # Read again from what is kept, by a fresh app on the same home.
    again = TestClient(welcome.create_app(workspace.home, TOKEN, workspace=workspace), base_url="http://127.0.0.1")
    view = again.get("/api/shell", headers=HEADERS).json()
    assert view["rules"] == [] and str(folder) not in [row["path"] for row in view["folders"]]
    assert again.get("/api/standing", headers=HEADERS).json()["rules"] == []
    assert again.get("/api/browser/allowed", headers=HEADERS).json()["sites"] == {}


# 9. Every stored value of 0.1 to 0.3 still reads; none is dropped.
@pytest.mark.parametrize(("kept", "mode"), [
    ({"mode": "off"}, "off"), ({"mode": "read"}, "read"), ({"mode": "auto"}, "auto"), ({}, "auto"),
    ({"mode": "ask"}, "auto"), ([], "auto")])
def test_the_mode_earlier_versions_kept_still_reads(client, workspace, kept, mode):
    desktop = _desktop(workspace)
    desktop.mkdir(parents=True, exist_ok=True)
    (desktop / acting.FILE).write_text(json.dumps(kept), encoding="utf-8")
    assert client.get("/api/shell", headers=HEADERS).json()["mode"] == mode


@windows
def test_the_programs_guards_and_hardening_earlier_versions_kept_still_read(client, workspace):
    from mibo.see import when
    desktop = _desktop(workspace)
    _grants(workspace, WORD, {**PAINT, "tier": None})
    (desktop / when.SWITCH_FILE).write_text(json.dumps({"always": ""}), encoding="utf-8")
    desk = client.get("/api/programs", headers=HEADERS).json()
    assert [(row["name"], row["tier"]) for row in desk["grants"]] == [("Word", "view"), ("Paint", "full")]
    assert desk["block"] == ["bank"] and desk["pictures"]["on"] is False
    guards.keeper(workspace.home).write({"on": False, "places": {}})
    (desktop / netguard.RECORD).write_text(json.dumps({"on": True, "at": 1}), encoding="utf-8")
    limits = client.get("/api/shell", headers=HEADERS).json()["limits"]
    assert (limits["level"], limits["guards"], limits["hardening"]["on"]) == ("off", False, True)
    guards.keeper(workspace.home).write({"on": True, "places": {}})
    assert client.get("/api/shell", headers=HEADERS).json()["limits"]["level"] == "strong"
