"""A program runs with the person's own rights where the system does not hold it to its folder, and nobody can read first what
it will change. The folders it is given are copied before it starts, so that Undo gives back every file, and nothing is asked for
that; where they are too large to copy, the reviewer, the model and, where something there changed, the line under the reply
say so, and one that takes away what stands there (git clean, robocopy /MIR) is asked as a permanent deletion. A file in them that
nobody can read, or that is kept online only, is left out alone, and said. What nothing restores (the Recycle Bin emptied, the data
in a container's volumes) is asked every time, in both guardrail sets.

The command's run is a stand-in that changes the files it would. (2026-12-24: photos resized in place, notes rewritten by a
script and unsaved work thrown away by git had no undo, and nothing said so.)"""
from __future__ import annotations

import contextlib
import json
import os
import sys
from types import SimpleNamespace

import pytest
from harness.folders import granted
from harness.model import call, say, text

from mibo import guards
from mibo.shell import checkpoint, panel, wall
from mibo.text import i18n
from mibo.text.chatlangs import CODES

PYTHON = "python" if sys.platform == "win32" else "python3"
EMPTY = "Clear-RecycleBin -Force" if sys.platform == "win32" else "gio trash --empty"


def passes() -> dict:
    return text(json.dumps({"does": "the step", "costly": "", **dict.fromkeys(
        ("kind_asked", "target_named", "text_given", "nothing_added"), True), "decision": "go", "reason": "stand-in"}))


@pytest.fixture
def place(app, tmp_path):
    """A folder of theirs with a repository in it, and one beside it that a program is given by its name."""
    folder = tmp_path / "work"
    for name, words in (("tools/fix.py", "print('fixed')\n"), ("notes/a.txt", "mine"), ("draft.txt", "not saved yet"),
                        (".git/HEAD", "ref: refs/heads/main\n")):
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(words, encoding="utf-8")
    return granted(app, folder)


@pytest.fixture
def ran(monkeypatch):
    """The commands run, with `does` standing in for what one changes."""
    seen = SimpleNamespace(commands=[], does=lambda: None)

    def run(command: str, cwd: str, **more) -> dict:
        seen.commands.append(command)
        seen.does()
        return {"code": 0, "out": "", "err": "", "native": "", "clipped": False, "timed_out": False, "stopped": False, "unready": False,
                "seconds": 0.1, "recycled": [], "unbinned": []}
    monkeypatch.setattr(wall, "holds_work", lambda: False)
    monkeypatch.setattr(panel.running, "run", run)
    return seen


def step(folder, command: str) -> dict:
    return call("use_computer", command=command, folder=str(folder))


def undone(app, done) -> dict:
    turned = next(row["what"] for row in done.trace if row["tool"] == "changes")
    return app.post("/api/shell/undo", {"turn": turned}, own_page=True).json()


@contextlib.contextmanager
def shut(path):
    """A file another program holds for itself, as a mail program holds its store; off Windows one they have no right to read."""
    if sys.platform == "win32":
        import _winapi
        held = _winapi.CreateFile(str(path), _winapi.GENERIC_READ, 0, 0, _winapi.OPEN_EXISTING, 0, 0)
        try:
            yield
        finally:
            _winapi.CloseHandle(held)
    else:
        os.chmod(path, 0)
        try:
            yield
        finally:
            os.chmod(path, 0o600)


# A photo made smaller by .NET's own objects, whose steps nobody can sort.
PHOTO = ("Add-Type -AssemblyName System.Drawing; $p = \"$PWD\\notes\\a.txt\"; $i = [System.Drawing.Image]::FromFile($p); "
         "$b = New-Object System.Drawing.Bitmap($i, 200, 150); $i.Dispose(); $b.Save($p)")


@pytest.mark.parametrize(("folder", "command"), [
    ("", f"{PYTHON} tools/fix.py notes"), ("tools", f"{PYTHON} fix.py ../notes"), ("", "git clean -fd"),
    ("", "git reset --hard origin/main"), ("tools", "git -C .. clean -fd"), ("", "git pull"), ("", "npm install ../lib"),
    pytest.param("", PHOTO, marks=pytest.mark.skipif(sys.platform != "win32", reason="PowerShell"))],
    ids=["a script", "a folder beside its own", "git clean", "git reset", "git told where", "git pull", "npm install", ".NET"])
def test_undo_gives_back_what_a_program_changed_and_nothing_is_asked(app, turn, place, ran, folder, command, guard_set):
    def does() -> None:
        (place / "notes" / "a.txt").write_text("changed", encoding="utf-8")
        if "git" in command:
            (place / "draft.txt").unlink()
    ran.does = does
    app.model.script(passes(), purpose="reviewer")
    done = turn(f"Run {command}", step(place / folder, command), say("Done."))
    # The full set asks about a package from a folder of theirs, which it does not know by name.
    assert ran.commands == [command] and len(done.questions) == ("npm" in command and guard_set == guards.FULL)
    pending = json.loads(done.asked("reviewer")[0]["messages"][-1]["content"])
    assert any("with the person's own rights" in effect for effect in pending["effects"])
    assert "not what it changed in any other" in done.result_of(done.calls()[0]["id"])
    assert undone(app, done)["left"] == []
    assert (place / "notes" / "a.txt").read_text(encoding="utf-8") == "mine"
    assert (place / "draft.txt").read_text(encoding="utf-8") == "not saved yet"


@pytest.mark.parametrize("how", ["shut", "online only"])
def test_a_file_nobody_can_read_is_left_out_alone_and_said(app, turn, place, ran, monkeypatch, how):
    """(2026-12-24: one file a mail program held meant that nothing was copied, and all were told that Undo covered it.)"""
    held = place / "notes" / "mail.pst"
    held.write_text("mails", encoding="utf-8")
    ran.does = lambda: (place / "notes" / "a.txt").write_text("changed", encoding="utf-8")
    if how == "online only":
        real, which = checkpoint.online_only, held.stat().st_ino
        monkeypatch.setattr(checkpoint, "online_only", lambda info: info.st_ino == which or real(info))
    app.model.script(passes(), purpose="reviewer")
    with shut(held) if how == "shut" else contextlib.nullcontext():
        done = turn("Run the fix", step(place, f"{PYTHON} tools/fix.py notes"), say("Done."))
    pending = json.loads(done.asked("reviewer")[0]["messages"][-1]["content"])
    # The reviewer is told which, before anything else that is left out.
    assert any(one.startswith("undo does not give back") and "mail.pst" in one for one in pending["effects"])
    assert "mail.pst" in done.result_of(done.calls()[0]["id"])
    assert undone(app, done)["left"] == [] and (place / "notes" / "a.txt").read_text(encoding="utf-8") == "mine"


def test_the_next_program_of_the_turn_copies_only_what_changed(app, turn, place, ran, monkeypatch):
    """(2026-12-24: ten runs of a script in a full folder copied all of it ten times.)"""
    for n in range(30):
        (place / "notes" / f"{n}.txt").write_text(f"note {n}", encoding="utf-8")
    monkeypatch.setattr(checkpoint, "changed_at", lambda path, info: info.st_mtime_ns)
    copied, real = [], checkpoint.Turn._copy
    monkeypatch.setattr(checkpoint.Turn, "_copy", lambda self, path, tag, most=None: copied.append((tag, path)) or real(self, path, tag, most))
    ran.does = lambda: (place / "notes" / f"{len(ran.commands)}.txt").write_text("changed", encoding="utf-8")
    app.model.script(passes(), passes(), purpose="reviewer")
    done = turn("Run the fix twice", step(place, f"{PYTHON} tools/fix.py notes"), step(place, f"{PYTHON} tools/fix.py notes again"), say("Done."))
    assert len(ran.commands) == 2
    before = [os.path.basename(path) for tag, path in copied if tag == "before"]
    assert len(before) > 30 and before.count("1.txt") == 2 and before.count("7.txt") == 1
    assert undone(app, done)["left"] == []
    assert [(place / "notes" / f"{n}.txt").read_text(encoding="utf-8") for n in (1, 2, 7)] == ["note 1", "note 2", "note 7"]


def test_where_the_folders_are_too_large_to_copy_it_is_said_to_all(app, turn, place, ran, monkeypatch):
    monkeypatch.setattr(checkpoint, "FOLDER_MOST", 1)
    command = f"{PYTHON} tools/fix.py notes"
    # The program only looks: nothing changed there, and nothing is said of it under the reply.
    app.model.script(passes(), purpose="reviewer")
    told = json.dumps(turn(f"Run {command}", step(place, command), say("Done.")).trace, ensure_ascii=False)
    assert not any(max(i18n.catalog(code)["steps"]["notHeld"].split("{names}"), key=len) in told for code in CODES)
    ran.does = lambda: (place / "notes" / "a.txt").write_text("changed", encoding="utf-8")
    app.model.script(passes(), purpose="reviewer")
    done = turn(f"Run {command}", step(place, command), say("Done."))
    pending = json.loads(done.asked("reviewer")[0]["messages"][-1]["content"])
    assert any("undo gives back nothing of what its program changes" in effect for effect in pending["effects"])
    assert "Undo gives back nothing" in done.result_of(done.calls()[0]["id"])
    # The step's own row says it too.
    told = json.dumps(done.trace, ensure_ascii=False)
    assert any(max(i18n.catalog(code)["steps"]["notHeld"].split("{names}"), key=len) in told for code in CODES)


@pytest.mark.parametrize("command", ["git clean -fd", "git -C . clean -fd", "git -C . reset --hard"])
def test_a_program_that_takes_files_away_unheld_is_asked_as_a_permanent_deletion(app, turn, place, ran, monkeypatch, command, guard_set):
    monkeypatch.setattr(checkpoint, "FOLDER_MOST", 1)
    done = turn("Clean my repository", step(place, command), say("I left it."), cards="no")
    assert [card["card"]["risk"] for card in done.cards] == ["delete"] and ran.commands == []


@pytest.mark.parametrize("command", ["git restore --staged draft.txt", "git rm --cached draft.txt"])
def test_a_file_taken_out_of_the_next_commit_is_no_deletion(app, turn, place, ran, monkeypatch, command, guard_set):
    monkeypatch.setattr(checkpoint, "FOLDER_MOST", 1)
    app.model.script(passes(), purpose="reviewer")
    done = turn("I staged draft.txt by mistake", step(place, command), say("It is out of the next commit."))
    assert done.questions == [] and done.cards == [] and ran.commands == [command]


@pytest.mark.parametrize("command", [EMPTY, "docker volume prune -f", "docker-compose down -v"])
def test_what_nothing_restores_is_asked_every_time(app, turn, place, ran, command, guard_set):
    done = turn("Free up some space", step(place, command), say("I left it."), cards="no")
    assert [card["card"]["risk"] for card in done.cards] == ["delete"] and ran.commands == []
