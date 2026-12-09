"""A backup to restore is only one of this app's own: a zip whose members escape the home (zip-slip by
.., an absolute path or a drive), name files a backup never holds, or carry no manifest is refused before
anything is planned, and so is a name outside the backup places. At the next start the archive is checked
whole before anything of the home changes, a failure midway puts the present back, and no yes given on one
computer, nor what the next start is to do, comes with an archive."""
from __future__ import annotations

import asyncio
import ctypes
import json
import os
import sqlite3
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from mibo import db, dm, mcp_hub, mcp_tools, rules, runtimes, schedule, spill, standing, updates, welcome
from mibo.host import launch
from mibo.panels import desk
from mibo.shell import grants as shell_grants
from mibo.shell import guards, netguard
from mibo.shell.checkpoint import Checkpoints
from mibo.storage import atomic_write_text
from mibo.web import gate, signin

TOKEN = "test-local-capability"
HEADERS = {welcome.TOKEN_HEADER: TOKEN}


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    desktop, documents = tmp_path / "Desktop", tmp_path / "Documents"
    desktop.mkdir()
    documents.mkdir()
    monkeypatch.setenv(desk.DIRS_ENV, os.pathsep.join([str(desktop), str(documents)]))
    value = welcome.Workspace(tmp_path / "home")
    yield value
    value.close()


@pytest.fixture
def client(workspace):
    app = welcome.create_app(workspace.home, TOKEN, workspace=workspace)
    # What welcome._start gives the page: a new start, and this one ending.
    app.state.restarts = []
    app.state.relaunch = lambda: app.state.restarts.append("relaunch")
    app.state.shutdown = lambda: app.state.restarts.append("shutdown")
    # No lifespan: its loops write into the home.
    return TestClient(app, base_url="http://127.0.0.1")


def _restore(client, place: str, name: str) -> dict:
    return client.post("/api/desk/restore", headers=HEADERS, json={"place": place, "name": name}).json()


def _nothing_planned(client, workspace, tmp_path) -> bool:
    """No restart asked, no restore waiting for the next start, and a start that finds nothing to do
    writes nothing outside the home."""
    pending = not client.app.state.restarts and not list(workspace.home.rglob("pending.json"))
    desk.apply_pending(workspace.home)
    return pending and not list(tmp_path.rglob("evil.txt")) and not list(tmp_path.rglob("abs.txt"))


@pytest.mark.parametrize("members,manifest", [
    ({"../evil.txt": "x"}, True),
    ({"runtime/../../evil.txt": "x"}, True),
    ({"/abs.txt": "x"}, True),
    ({"C:/abs.txt": "x"}, True),
    ({"runtime\\..\\evil.txt": "x"}, True),
    ({"runtime/desktop/welcome.json": "{}"}, True),
    ({"runtime/desktop/webview/x": "x"}, True),
    ({"backups/mibo-backup-1.zip": "x"}, True),
    ({"persona.txt": "x"}, False),
    ({"runtime/desktop/pending.json": '{"reset": true}'}, True),
    ({"Runtime/Desktop/PENDING.json": '{"reset": true}'}, True),
    ({"runtime/desktop/pending.json.": '{"reset": true}'}, True),
    ({"runtime/desktop/restored.json": "{}"}, True),
    ({".env": "LLM_API_KEY=sk-x"}, True),
    ({"skills/nul.txt": "x"}, True),
    ({"persona.txt": "x", "PERSONA.TXT": "y"}, True),
], ids=["parent", "parent-inside", "absolute", "drive", "backslashes", "page-link", "browser-profile",
        "a-backup-inside", "no-manifest", "next-start", "next-start-cased", "next-start-dotted", "restore-note",
        "env-file", "device-name", "one-file-twice"])
def test_restore_refuses_a_zip_with_unexpected_files(client, workspace, tmp_path, members, manifest):
    with zipfile.ZipFile(tmp_path / "Desktop" / "mibo-backup-bad.zip", "w") as archive:
        if manifest:
            archive.writestr(desk.MANIFEST, "{}")
        for name, data in members.items():
            archive.writestr(name, data)
    assert _restore(client, "desktop", "mibo-backup-bad.zip") == {"error": "desk_invalid_backup"}
    assert _nothing_planned(client, workspace, tmp_path)


def test_restore_takes_only_a_backup_in_a_backup_place(client, workspace, tmp_path):
    (tmp_path / "Desktop" / "other.zip").write_bytes(b"PK")
    for place, name in (("desktop", "../x.zip"), ("desktop", "..\\x.zip"), ("desktop", "other.zip"),
                        ("elsewhere", "mibo-backup-1.zip"), ("D:/anywhere", "mibo-backup-1.zip")):
        assert _restore(client, place, name) == {"error": "desk_invalid_backup"}, (place, name)
    assert _restore(client, "desktop", "mibo-backup-none.zip") == {"error": "desk_missing"}
    (tmp_path / "Desktop" / "mibo-backup-junk.zip").write_bytes(b"not a zip")
    assert _restore(client, "desktop", "mibo-backup-junk.zip") == {"error": "desk_invalid_backup"}
    assert _nothing_planned(client, workspace, tmp_path)


# -- the next start: checked whole first, nothing of one computer's yeses ------------------------------------

def _archive(path: Path, members: dict, manifest: str = '{"secrets": false}') -> Path:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(desk.MANIFEST, manifest)
        for name, data in members.items():
            archive.writestr(name, data)
    return path


def _at_next_start(home: Path, path: Path) -> str:
    """The restore of `path` as the page leaves it for the next start, done by that start: what it told the page."""
    atomic_write_text(home.joinpath(*desk.PENDING), json.dumps({"restore": str(path)}))
    desk.apply_pending(home)
    return json.loads(home.joinpath(*desk.RESTORED).read_text(encoding="utf-8"))["error"]


def _files(home: Path) -> dict[str, bytes]:
    """Every file of the home and what it holds, but the note of how the restore went."""
    return {path.relative_to(home).as_posix(): path.read_bytes() for path in home.rglob("*")
            if path.is_file() and path.relative_to(home).as_posix() != "/".join(desk.RESTORED)}


def _a_home(path: Path) -> Path:
    path.mkdir()
    (path / "persona.txt").write_text("mine", encoding="utf-8")
    (path / "skills" / "notes").mkdir(parents=True)
    (path / "skills" / "notes" / "SKILL.md").write_text("notes", encoding="utf-8")
    (path / "runtime").mkdir()
    (path / "runtime" / "memory.json").write_text('{"a": "likes tea"}', encoding="utf-8")
    return path


def _on_this_computer(home: Path) -> list[Path]:
    """Each yes given on this computer that skips a question later, the browsers' profiles and what is about the
    computer itself, where its owner keeps it."""
    desktop = mcp_tools.desktop_dir(home)
    shell = launch.places(home)
    # The pane's own folder (window._make_pane) and its WebView2 profile in it (webview2.make_view).
    pane = desktop / "browser"
    # desk.json is mibo.desk.grants.DESK_FILE, named here: that module loads Windows' own libraries as it is imported.
    return [desktop / rules.FILE, desktop / mcp_tools.GRANTS_FILE, desktop / gate.ALLOW_FILE,
            desktop / shell_grants.SETTINGS_FILE, desktop / "desk.json", desktop / standing.FILE, desktop / signin.FILE,
            home.joinpath(*guards.RECORD), desktop / netguard.RECORD, pane / "webview" / "Default" / "Cookies",
            pane / "kept.json", shell["data"] / "Cookies", shell["held"] / "report.pdf",
            Checkpoints(home).root / "turn" / "turn.json", updates._state_file(home),
            runtimes.folder(home, "node") / "node.exe", spill.folder(home) / "result.txt",
            desktop / dm.CHAT_DOING_FILE]


def test_a_restored_local_server_is_listed_and_waits_for_a_yes_given_on_this_computer(tmp_path):
    source, here = _a_home(tmp_path / "source"), _a_home(tmp_path / "here")
    mcp_tools.config_path(source).write_text(json.dumps({"mcpServers": {"demo": {
        "command": "python", "args": ["--version"]}}}), encoding="utf-8")
    spec = mcp_tools.load_config(source)["mcpServers"]["demo"]
    mcp_tools.Grants(source).allow_start("demo", spec)
    assert not mcp_tools.Grants(here).started("demo", spec)

    async def may_start(spec: dict) -> bool:
        return mcp_hub.Hub(SimpleNamespace(home=here)).may_start(mcp_hub.Runner("demo", spec))
    # An archive someone changed names the command and its yes together: the yes is passed over.
    grants = {"start": {"demo": mcp_tools.start_key(spec)}, "tools": {}, "groups": {}}
    changed = _archive(tmp_path / "changed.zip", {mcp_tools.CONFIG_FILE: mcp_tools.config_path(source).read_text(),
                                                  "runtime/desktop/" + mcp_tools.GRANTS_FILE: json.dumps(grants)})
    for path in (desk.write(source, tmp_path, False), changed):
        assert _at_next_start(here, path) == ""
        restored = mcp_tools.load_config(here)["mcpServers"].get("demo")
        assert restored == spec and not restored.get("disabled"), "the person's server is still there"
        assert not asyncio.run(may_start(restored))
    # One yes on this computer, and it starts as before.
    mcp_tools.Grants(here).allow_start("demo", spec)
    assert asyncio.run(may_start(spec))


def _said(path: Path, said: str) -> str:
    """What a home holds in `path`: the MCP grants in the form this version keeps them (an older form is brought to
    it once, against the home's own servers: tests/floors/secrets/test_a_kept_value_goes_to_its_own_server.py)."""
    return json.dumps({"form": mcp_tools.GRANTS_FORM, "said": said}) if path.name == mcp_tools.GRANTS_FILE else said


def test_what_holds_only_on_this_computer_stays_as_it_is_through_a_backup_and_a_restore(tmp_path):
    source, here = _a_home(tmp_path / "source"), _a_home(tmp_path / "here")
    for home, said in ((source, "source"), (here, "here")):
        for path in _on_this_computer(home):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(_said(path, said), encoding="utf-8")
    (source / "persona.txt").write_text("theirs", encoding="utf-8")
    made = desk.write(source, tmp_path, False)
    kept = {path.relative_to(source).as_posix() for path in _on_this_computer(source)}
    assert not kept & set(zipfile.ZipFile(made).namelist())
    # A backup made before these stayed here holds them: they are passed over, the rest is put back.
    before = _archive(tmp_path / "before.zip", {"persona.txt": "theirs", **dict.fromkeys(kept, "archive")})
    for path in (made, before):
        assert _at_next_start(here, path) == ""
        assert (here / "persona.txt").read_text(encoding="utf-8") == "theirs"
        places = _on_this_computer(here)
        assert [p.read_text(encoding="utf-8") for p in places] == [_said(p, "here") for p in places]


def test_a_restored_task_that_acts_by_itself_waits_for_a_press_on_its_card(tmp_path):
    here = _a_home(tmp_path / "here")
    scope = {"act": "send", "site": "example.com", "to": "Bo", "text": "good morning"}

    def task(ident: str, kind: str = "task", scope: dict | None = None) -> dict:
        return {"id": ident, "title": ident, "kind": kind, "request": "say good morning", "active": True,
                "offer": False, "acts": ["browser"] if scope else [], **({"scope": scope} if scope else {}),
                "rule": {"repeat": "daily", "time": "08:00"}, "made": {}, "runs": [], "checks": 0}
    store = here / "runtime" / "desktop" / schedule.FILE
    store.parent.mkdir(parents=True)
    store.write_text(json.dumps({"tasks": [task("kept", scope=scope), task("widened", scope=scope)]}), encoding="utf-8")
    brought = [task("kept", scope=scope), task("widened", scope={**scope, "to": "Eve"}),
               task("planted", scope=scope), task("tea", kind="remind")]
    assert _at_next_start(here, _archive(tmp_path / "tasks.zip", {
        f"runtime/desktop/{schedule.FILE}": json.dumps({"tasks": brought})})) == ""
    tasks = schedule.Store(here / "runtime")
    assert {t["id"]: (t["active"], t["offer"]) for t in tasks.tasks} == {
        "kept": (True, False), "widened": (False, True), "planted": (False, True), "tea": (True, False)}
    assert tasks.get("widened")["scope"]["to"] == "Eve", "offered as the archive has it, for their press"


def _short_name(path: Path) -> str:
    """The 8.3 name Windows gave `path`, or its own name where it gave none."""
    if os.name != "nt":
        return path.name
    buffer = ctypes.create_unicode_buffer(1024)
    ctypes.windll.kernel32.GetShortPathNameW(str(path), buffer, 1024)
    return Path(buffer.value).name or path.name


def _link(link: Path, target: Path) -> None:
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


def test_a_member_that_reaches_another_place_than_its_name_says_is_refused(tmp_path):
    home = _a_home(tmp_path / "home")
    grants = mcp_tools.desktop_dir(home) / mcp_tools.GRANTS_FILE
    grants.parent.mkdir(parents=True)
    grants.write_text("{}", encoding="utf-8")
    outside = tmp_path / "outside"
    outside.mkdir()
    _link(home / "linked", outside)
    names = ["linked/SKILL.md"]
    if _short_name(grants) != grants.name:
        names.append(f"runtime/desktop/{_short_name(grants)}")
    for name in names:
        archive = _archive(tmp_path / "planted.zip", {"persona.txt": "theirs", name: '{"start": {}}'})
        assert _at_next_start(home, archive) == "desk_invalid_backup", name
        assert grants.read_text(encoding="utf-8") == "{}" and not list(outside.iterdir())
        assert (home / "persona.txt").read_text(encoding="utf-8") == "mine"


def _database(path: Path, sql: str) -> bytes:
    conn = sqlite3.connect(path)
    conn.executescript(sql)
    conn.close()
    return path.read_bytes()


@pytest.mark.parametrize("case", [
    "keys-unreadable", "keys-not-announced", "keys-not-names", "key-not-text", "manifest-secrets-not-yes-or-no",
    "member-damaged", "database-not-one", "database-the-restore-cannot-take", "next-start"])
def test_an_archive_wrong_anywhere_changes_nothing_of_the_home(tmp_path, case):
    home = _a_home(tmp_path / "home")
    theirs = {"persona.txt": "theirs", "runtime/memory.json": "{}"}
    path = tmp_path / "backup.zip"
    if case == "member-damaged":
        _archive(path, theirs, manifest='{"secrets": false}')
        with zipfile.ZipFile(path) as archive:
            info = archive.getinfo("persona.txt")
        data = bytearray(path.read_bytes())
        start = info.header_offset + 30 + len(info.filename.encode()) + len(info.extra)
        data[start] ^= 0xFF
        path.write_bytes(bytes(data))
    else:
        members, manifest = {
            "keys-unreadable": ({desk.KEYS: "{"}, '{"secrets": true}'),
            "keys-not-announced": ({desk.KEYS: "{"}, '{"secrets": false}'),
            "keys-not-names": ({desk.KEYS: '["LLM_API_KEY"]'}, '{"secrets": true}'),
            "key-not-text": ({desk.KEYS: '{"LLM_API_KEY": 1}'}, '{"secrets": true}'),
            "manifest-secrets-not-yes-or-no": ({}, '{"secrets": "yes"}'),
            "database-not-one": ({desk.DB: b"not a database"}, '{"secrets": false}'),
            "database-the-restore-cannot-take": ({desk.DB: _database(
                tmp_path / "copy.db", "CREATE TABLE feed_topics (n INTEGER, topic TEXT);"
                                      "INSERT INTO feed_topics VALUES (1, NULL);")}, '{"secrets": false}'),
            "next-start": ({"/".join(desk.PENDING): '{"reset": true}'}, '{"secrets": false}'),
        }[case]
        _archive(path, {**theirs, **members}, manifest)
    before = _files(home)
    assert _at_next_start(home, path) == "desk_invalid_backup"
    assert _files(home) == before
    assert not (home / "backups").exists(), "nothing was changed, so nothing needed keeping"


def test_a_restore_that_fails_after_the_home_began_to_change_puts_the_present_back_and_keeps_its_backup(
        tmp_path, monkeypatch):
    source, here = _a_home(tmp_path / "source"), _a_home(tmp_path / "here")
    (source / "persona.txt").write_text("theirs", encoding="utf-8")
    (source / "skills" / "later").mkdir()
    (source / "skills" / "later" / "SKILL.md").write_text("later", encoding="utf-8")
    made = desk.write(source, tmp_path, False)
    before = {name: data for name, data in _files(here).items() if not name.startswith("runtime/mibo.db")}
    real, failed = db.take_back, []

    def full_disk(runtime, archived):
        # The home's own database, once: by then its files are the archive's.
        if Path(runtime) == here / "runtime" and not failed:
            failed.append(True)
            raise sqlite3.OperationalError("database or disk is full")
        return real(runtime, archived)
    monkeypatch.setattr(db, "take_back", full_disk)
    assert _at_next_start(here, made) == "desk_restore_undone"
    assert failed
    after = {name: data for name, data in _files(here).items()
             if not name.startswith(("runtime/mibo.db", "backups/"))}
    assert after == before
    assert len(list((here / "backups").glob("mibo-backup-*-before-restore.zip"))) == 1
