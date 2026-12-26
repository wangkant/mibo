"""Settings › General, "Data" over a year of use: a backup holds every file the person was given and is one a
restore takes, or it is not made and says why; a restore says what room it needs; a reset goes past a file another program
holds, names it and finishes at the next start, and neither deletes anything a link of the home leads to."""
from __future__ import annotations

import json
import os
import stat
import time
import zipfile

import pytest
from harness.app import TOKEN
from harness.home import holding

from mibo.panels import desk
from mibo.shell import library
from mibo.store import db, secretstore, settingsfile, storage
from mibo.store.appfiles import TOKEN_HEADER

HEADERS = {TOKEN_HEADER: TOKEN}
KEY = "sk-desk-secret-0123456789"
MCP_KEY = "ghp-desk-secret-0123456789"


@pytest.fixture
def places(tmp_path, monkeypatch):
    """The person's Desktop and Documents under tmp."""
    desktop, documents = tmp_path / "Desktop", tmp_path / "Documents"
    desktop.mkdir()
    documents.mkdir()
    monkeypatch.setenv(desk.DIRS_ENV, os.pathsep.join([str(desktop), str(documents)]))
    return tmp_path


@pytest.fixture
def restarts(client):
    """What welcome._start gives the page: a new start, and this one ending, each noted."""
    asked: list[str] = []
    client.app.state.relaunch = lambda: asked.append("relaunch")
    client.app.state.shutdown = lambda: asked.append("shutdown")
    return asked


def seed(home) -> None:
    """A home set up, with a connector whose token the credential store keeps, a skill and something kept of them."""
    settingsfile.write(home, {"LLM_API_KEY": KEY, "PERSONA_NAME": "Ann"})
    (home / "persona.txt").write_text("You are Ann.\n", encoding="utf-8")
    (home / "mcp.json").write_text(json.dumps({"mcpServers": {"github": {
        "command": "npx", "env": {"GITHUB_TOKEN": "${MIBO_MCP_GITHUB_TOKEN}"}}}}), encoding="utf-8")
    secretstore.put(home, "MIBO_MCP_GITHUB_TOKEN", MCP_KEY)
    (home / "skills" / "notes").mkdir(parents=True)
    (home / "skills" / "notes" / "SKILL.md").write_text("notes", encoding="utf-8")
    (home / "runtime" / "desktop").mkdir(parents=True, exist_ok=True)
    (home / "runtime" / "memory.json").write_text('{"a": "likes tea"}', encoding="utf-8")
    (home / "runtime" / "desktop" / "app.log").write_text("log line\n", encoding="utf-8")


def post(client, path, payload):
    return client.post(f"/api/desk{path}", headers=HEADERS, json=payload)


def _link(link, target) -> None:
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


def _holding(monkeypatch, *held) -> list:
    """Another program holds the files in the list, as Windows answers while it does."""
    held, real = list(held), os.unlink

    def unlink(path, *args, **kwargs):
        if os.fspath(path) in map(str, held):
            raise PermissionError(13, "in use")
        return real(path, *args, **kwargs)
    monkeypatch.setattr(storage.os, "unlink", unlink)
    monkeypatch.setattr(storage.time, "sleep", lambda seconds: None)
    return held


def test_a_backup_holds_every_file_they_were_given_whatever_its_name_ends_in_and_its_date(tmp_path):
    home, work = tmp_path / "home", tmp_path / "work"
    work.mkdir()
    for name, day in (("build.log", 0.0), ("part.tmp", time.time()), ("credentials.json", 5e9)):
        (work / name).write_text(name, encoding="utf-8")
        os.utime(work / name, (day, day))
        library.keep(home, "c1", "t1", str(work / name), True)
    (home / "runtime").mkdir()
    (home / "runtime" / "own.log").write_text("the app's", encoding="utf-8")
    made = desk.write(home, tmp_path / "out", False)
    with zipfile.ZipFile(made) as archive:
        assert {name for name in archive.namelist() if name != desk.MANIFEST} == {
            "library/turns/t1.json", *(f"library/files/t1/{name}" for name in ("build.log", "part.tmp", "credentials.json"))}
    assert [path.name for path in (tmp_path / "out").iterdir()] == [made.name]
    there = tmp_path / "there"
    storage.atomic_write_text(there.joinpath(*desk.PENDING), json.dumps({"restore": str(made)}))
    desk.apply_pending(there)
    assert (there / "library" / "files" / "t1" / "build.log").read_text(encoding="utf-8") == "build.log"


def test_the_copies_kept_of_what_stays_on_this_computer_stay_with_it(tmp_path):
    here = ["settings.json.last", "runtime/spend.json.last", *(f"runtime/desktop/{name}" for name in (
        "rules.json.last", "rules.json.corrupted.20261224-101500", "signins.json.last"))]
    here += [f"runtime/{db.FILE}{db.DAMAGED}20261224-101500{end}" for end in ("", "-wal")]
    source, there = tmp_path / "source", tmp_path / "there"
    for name in (*here, "skills/notes/plan.json.last"):
        storage.atomic_write_text(source / name, "of the first")
    made = desk.write(source, tmp_path / "out", False)
    assert set(zipfile.ZipFile(made).namelist()) - {desk.MANIFEST} == {"skills/notes/plan.json.last"}
    # An archive someone changed holds them all the same: they are passed over, as a log of a database makes it none of ours.
    with zipfile.ZipFile(made, "a") as archive:
        for name in here:
            if not name.endswith("-wal"):
                archive.writestr(name, "of the first")
    storage.atomic_write_text(there.joinpath(*desk.PENDING), json.dumps({"restore": str(made)}))
    desk.apply_pending(there)
    assert (there / "skills/notes/plan.json.last").exists() and not any((there / name).exists() for name in here)


@pytest.mark.skipif(os.name == "nt", reason="on Windows a profile's folders are their user's alone")
def test_a_backup_with_the_keys_is_the_persons_alone_in_a_folder_others_may_open(client, workspace, places):
    seed(workspace.home)
    before = os.umask(0o022)
    try:
        made = post(client, "/backup", {"to": "documents", "secrets": True}).json()
    finally:
        os.umask(before)
    assert KEY in zipfile.ZipFile(made["path"]).read(desk.KEYS).decode()
    assert stat.S_IMODE(os.stat(made["path"]).st_mode) == 0o600


def test_a_backup_a_restore_would_refuse_is_none_and_no_reset_follows_it(client, workspace, places, restarts, monkeypatch):
    seed(workspace.home)
    real = desk.members
    # A name another system takes: made by hand in a skill's folder.
    monkeypatch.setattr(desk, "members", lambda home, **how: [
        *real(home, **how), (home / "persona.txt", "skills/notes/Q1: plan.md")])
    assert post(client, "/reset", {"backupTo": "desktop"}).json() == {
        "error": "desk_bad_names", "slots": {"names": "skills/notes/Q1: plan.md"}}
    monkeypatch.setattr(desk, "members", real)

    def refuse(path):
        raise ValueError("desk_invalid_backup")
    monkeypatch.setattr(desk, "_inspect", refuse)
    assert post(client, "/reset", {"backupTo": "desktop"}).json() == {"error": "desk_backup_failed"}
    assert restarts == [] and not workspace.home.joinpath(*desk.PENDING).exists()
    assert list((places / "Desktop").iterdir()) == []


def test_a_restore_needs_room_on_the_drive_and_says_how_much(client, workspace, places, restarts, monkeypatch):
    seed(workspace.home)
    name = post(client, "/backup", {"to": "desktop"}).json()["name"]
    usage = desk.shutil.disk_usage(workspace.home)
    monkeypatch.setattr(desk.shutil, "disk_usage", lambda path: usage._replace(free=1024))
    refused = {"error": "desk_no_room", "slots": {"size": 1}}
    assert post(client, "/restore", {"place": "desktop", "name": name}).json() == refused
    assert restarts == [] and not workspace.home.joinpath(*desk.PENDING).exists()
    # The drive filled up before the start that was to do it.
    storage.atomic_write_text(workspace.home.joinpath(*desk.PENDING), json.dumps(
        {"restore": str(places / "Desktop" / name)}))
    desk.apply_pending(workspace.home)
    assert client.get("/api/desk/data", headers=HEADERS).json()["restored"] == refused
    assert (workspace.home / "persona.txt").exists() and not (workspace.home / "backups").exists()


def test_a_backup_from_a_later_version_is_refused_by_name_and_one_from_an_earlier_is_not(client, workspace, places,
                                                                                         restarts, monkeypatch):
    """What a later version keeps in ways this one does not know would be dropped without a word."""
    seed(workspace.home)
    made = {}
    for version in ("99.0.0", "0.4.3"):
        monkeypatch.setattr(desk, "__version__", version)
        with monkeypatch.context() as patch:
            patch.setattr(desk.updates, "newer", lambda latest: False)
            made[version] = post(client, "/backup", {"to": "backups"}).json()["name"]
    refused = post(client, "/restore", {"place": "backups", "name": made["99.0.0"]})
    assert (refused.status_code, refused.json()) == (
        400, {"error": "desk_newer_backup", "slots": {"version": "99.0.0"}})
    assert not restarts and not workspace.home.joinpath(*desk.PENDING).exists()
    assert post(client, "/restore", {"place": "backups", "name": made["0.4.3"]}).json() == {"restarting": True}


def test_a_restore_replaces_a_read_only_file_and_leaves_what_a_link_leads_to(client, workspace, places, restarts):
    seed(workspace.home)
    home, outside = workspace.home, places / "my skill"
    name = post(client, "/backup", {"to": "desktop"}).json()["name"]
    (home / "persona.txt").chmod(0o444)
    outside.mkdir()
    (outside / "SKILL.md").write_text("theirs", encoding="utf-8")
    _link(home / "skills" / "linked", outside)
    post(client, "/restore", {"place": "desktop", "name": name})
    desk.apply_pending(home)
    assert client.get("/api/desk/data", headers=HEADERS).json()["restored"] == {"error": ""}
    assert (home / "persona.txt").read_text(encoding="utf-8") == "You are Ann.\n"
    assert (outside / "SKILL.md").read_text(encoding="utf-8") == "theirs"


def test_a_reset_takes_read_only_files_and_leaves_what_a_link_leads_to(workspace, places):
    seed(workspace.home)
    home, outside = workspace.home, places / "my skill"
    (home / "library").mkdir()
    (home / "library" / "contract.pdf").write_bytes(b"signed")
    (home / "library" / "contract.pdf").chmod(0o444)
    outside.mkdir()
    (outside / "SKILL.md").write_text("theirs", encoding="utf-8")
    _link(home / "skills" / "linked", outside)
    storage.atomic_write_text(home.joinpath(*desk.PENDING), json.dumps({"reset": True}))
    desk.apply_pending(home)
    assert [path.relative_to(home).as_posix() for path in home.rglob("*") if path.is_file()] == ["runtime/desktop/app.log"]
    assert not (home / "skills").exists() and (outside / "SKILL.md").read_text(encoding="utf-8") == "theirs"


def test_a_reset_goes_past_a_file_that_is_held_says_which_and_the_next_start_takes_it(client, workspace, places, monkeypatch):
    seed(workspace.home)
    home = workspace.home
    letter = home / "library" / "files" / "t1" / "letter.docx"
    letter.parent.mkdir(parents=True)
    letter.write_bytes(b"private")
    held = _holding(monkeypatch, letter, home / "persona.txt")
    storage.atomic_write_text(home.joinpath(*desk.PENDING), json.dumps({"reset": True}))
    desk.apply_pending(home)
    for gone in ("settings.json", "mcp.json", "skills", "runtime/mibo.db", "runtime/memory.json"):
        assert not (home / gone).exists(), gone
    assert secretstore.get(home, "LLM_API_KEY") == "" and secretstore.get(home, "MIBO_MCP_GITHUB_TOKEN") == ""
    names = ["library/files/t1/letter.docx", "persona.txt"]
    assert sorted(client.get("/api/desk/data", headers=HEADERS).json()["left"]) == names
    # Set up anew since: what they wrote and typed stays, and the letter goes once it is free.
    settingsfile.write(home, {"LLM_API_KEY": KEY, "PERSONA_NAME": "Bo"})
    (home / "persona.txt").write_text("You are Bo.\n", encoding="utf-8")
    held.clear()
    desk.apply_pending(home)
    assert not letter.exists() and not home.joinpath(*desk.PENDING).exists()
    assert (home / "persona.txt").read_text(encoding="utf-8") == "You are Bo.\n"
    assert settingsfile.values(home)["LLM_API_KEY"] == KEY
    assert client.get("/api/desk/data", headers=HEADERS).json()["left"] == []


def test_a_reset_empties_the_database_another_program_keeps_and_deletes_none_written_since(workspace, places, monkeypatch):
    home, words = workspace.home, "a letter about the divorce"
    runtime = home / "runtime"
    with db.at(runtime).write() as conn:
        conn.execute("INSERT INTO page_messages(chat, seq, body) VALUES ('c1', 1, ?)", (words,))
        conn.execute("INSERT INTO chatlog VALUES ('c1', 1, 1.0, NULL, '', '', ?, 0, 0, NULL)", (words,))
    _holding(monkeypatch, runtime / "mibo.db")
    storage.atomic_write_text(home.joinpath(*desk.PENDING), json.dumps({"reset": True}))
    desk.apply_pending(home)
    assert holding(runtime, [words]) == {words: []} and not home.joinpath(*desk.PENDING).exists()
    monkeypatch.undo()
    with db.at(runtime).write() as conn:
        conn.execute("INSERT INTO page_messages(chat, seq, body) VALUES ('c2', 1, 'new')")
    db.close(runtime)
    desk.apply_pending(home)
    assert db.at(runtime).read("SELECT chat FROM page_messages") == [("c2",)]


def test_a_reset_cut_short_goes_on_at_the_next_start_and_never_keeps_the_app_from_opening(workspace, places, monkeypatch):
    seed(workspace.home)
    home, pending = workspace.home, workspace.home.joinpath(*desk.PENDING)
    real = secretstore.delete

    def refuse(home, name):
        raise RuntimeError("the credential store is locked")
    monkeypatch.setattr(secretstore, "delete", refuse)
    storage.atomic_write_text(pending, json.dumps({"reset": True}))
    with pytest.raises(RuntimeError):
        desk.apply_pending(home)
    assert not (home / "mcp.json").exists() and pending.exists()
    # The connector's token goes too, though the file that names it is gone.
    monkeypatch.setattr(secretstore, "delete", real)
    desk.apply_pending(home)
    assert secretstore.get(home, "MIBO_MCP_GITHUB_TOKEN") == "" and not pending.exists()
    monkeypatch.setattr(secretstore, "delete", refuse)
    storage.atomic_write_text(pending, json.dumps({"reset": True}))
    for _ in range(desk.RESET_STARTS):
        with pytest.raises(RuntimeError):
            desk.apply_pending(home)
    desk.apply_pending(home)
    assert not pending.exists()
