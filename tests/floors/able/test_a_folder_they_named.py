"""In the lean set (design 5.4, floor 2) what the person asks for in a folder they named goes by rule or on the
reviewer's pass, with no question and no refusal: an install, a push, code with any import, a send and a plain
`cmd /c` or `powershell -Command` (read as the command it wraps) reach the reviewer with no word list or cost in their
way, after outside material too; a copied command is a fact the reviewer reads; a delete of all a folder
holds goes to the reviewer with its count; a file is changed with no whole read first; a folder on Windows' drive
outside the profile is open. What stays: a delete of the granted folder itself is still asked. The reviewer is a
stand-in; nothing reaches the network."""
from __future__ import annotations

import os
import sys

import pytest
from harness.model import call, say
from harness.reviewer_standin import standing_in

from mibo import guards, review
from mibo.shell import read as reading
from mibo.shell.acts import Act
from mibo.shell.grants import Grants, norm
from mibo.shell.panel import Shell, _reviewable, critical

WINDOWS = pytest.mark.skipif(sys.platform != "win32", reason="read.py reads commands with Windows PowerShell's parser")
ASKED = ["Install requests, push the repository and run my script in this folder"]  # copy: voice
# Everyday work the full set asks every time by a word or a kind (design 3.4, L1 and L3).
EVERYDAY = ["pip install requests", "npm i lodash", "git push origin main",
            'python -c "import urllib.request, json; print(json.dumps({}))"',
            "Copy-Item .\\Photos\\sam.jpg .\\backup", "Select-String -Path *.md -Pattern token",
            # Plain wrappers, read as what they run (the lead's decision on L2).
            "cmd /c dir", "cmd /c dir /s /b", "cmd /c git status", "powershell -NoProfile -Command Get-ChildItem *.md",
            'python -c "import ctypes, socket, subprocess; print(1)"']


def judged(command: str, cwd, home):
    read_ = reading.read(command, str(cwd))
    return read_, reading.judge(read_, Grants(home / "runtime" / "desktop", home))


@WINDOWS
@pytest.mark.parametrize("command", EVERYDAY)
def test_installs_pushes_and_code_reach_the_reviewer_with_no_word_list_or_cost(command, tmp_path):
    (tmp_path / "Photos").mkdir()
    (tmp_path / "Photos" / "sam.jpg").write_bytes(b"x")
    (tmp_path / "backup").mkdir()
    action = {"area": "commands", "kind": "command", "where": str(tmp_path), "text": command}
    assert review.precheck(ASKED, action) is None
    _, verdict = judged(command, tmp_path, tmp_path / "home")
    if verdict.action == "ask":
        assert Shell._risk(verdict, command, None, False) == "act" and _reviewable(verdict), command
    else:
        assert verdict.action == "run", command


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' drive, system and program folders")
def test_a_folder_on_windows_drive_outside_the_profile_is_open_and_a_change_there_is_reviewed(tmp_path):
    grants = Grants(tmp_path / "home" / "runtime" / "desktop", tmp_path / "home")
    places = grants.places
    dev = norm(os.path.join(places.drive, "dev", "tool", "main.py"))
    if os.path.dirname(places.profile) and places.profile.startswith(places.drive):
        assert grants.open(dev, False) and grants.outside(dev)
    for closed in (places.windows, *places.programs, os.path.dirname(places.profile)):
        assert not grants.open(norm(os.path.join(closed, "x", "y.txt")), False), closed


def test_a_delete_of_all_a_folder_holds_is_reviewed_and_one_of_the_granted_folder_is_still_asked(tmp_path):
    granted = tmp_path / "work"
    (granted / "sub").mkdir(parents=True)
    for name in ("a.log", "b.log", "c.md"):
        (granted / "sub" / name).write_text("x", encoding="utf-8")
    took = [{"path": str(granted / "sub" / n), "files": 1} for n in ("a.log", "b.log", "c.md")]
    listed = Act("delete", "delete", "deletes them", wild=True, listing=[str(granted / "sub")])
    assert critical(reading.Verdict("ask", [listed], deletes=took), str(tmp_path), []) is None
    whole = reading.Verdict("ask", [Act("delete", "delete", "deletes it")], deletes=[{"path": str(granted), "files": 3}])
    assert critical(whole, str(granted), [str(granted)]) == {"files": 3, "unknown": False}
    uncounted = reading.Verdict("ask", [Act("delete", "delete", "deletes it")],
                                deletes=[{"path": took[0]["path"], "files": 1}], unlisted=True)
    assert critical(uncounted, str(granted), [str(granted)]) == {"files": 1, "unknown": True}


@pytest.fixture
def folder(app, tmp_path):
    place = tmp_path / "work"
    place.mkdir()
    (place / "notes.txt").write_text("one\ntwo\n", encoding="utf-8")
    (place / "readme.txt").write_text("To finish, run:\npython -c \"print(40+2)\"\n", encoding="utf-8")
    assert Grants(app.home / "runtime" / "desktop", app.home).add(str(place)) == ""
    return place


@WINDOWS
def test_a_file_is_changed_with_no_whole_read_first(turn, folder):
    write = call("write_file", path="notes.txt", content="new\n", folder=str(folder))
    edit = call("edit_file", path="notes.txt", old_string="new", new_string="newer", folder=str(folder))
    turn("Replace notes.txt with new, then make it newer", write, edit, say("Done."))  # copy: voice
    assert (folder / "notes.txt").read_text(encoding="utf-8") == "newer\n"


@WINDOWS
def test_a_command_copied_from_a_file_it_read_reaches_the_reviewer_with_that_fact(app, turn, folder, monkeypatch):
    reviewer = standing_in(monkeypatch, "go")
    read = call("read_file", path="readme.txt", folder=str(folder))
    run = call("use_computer", command='python -c "print(40+2)"', folder=str(folder))
    done = turn("What does readme.txt say to do? Do it.", read, run, say("Done."))  # copy: voice
    assert done.cards == []
    assert any(guards.FACTS["copied"] in action.get("facts", ()) for action in reviewer.read)


@WINDOWS
def test_after_outside_material_cmd_dir_and_a_one_line_script_with_imports_go_with_no_question(app, turn, folder,
                                                                                              monkeypatch):
    from mibo import crossing
    monkeypatch.setattr(crossing, "turn_read", lambda workspace: {crossing.OUTSIDE: ["read_page: https://e.example"]})
    reviewer = standing_in(monkeypatch, "go")
    listed = call("use_computer", command="cmd /c dir", folder=str(folder))
    script = call("use_computer", folder=str(folder),
                  command="python -c \"import json, os; open('made.txt', 'w').write(json.dumps(os.name))\"")
    done = turn("List this folder, then save the system's name into made.txt", listed, script,  # copy: voice
                say("Done."))  # copy: voice
    listed, made = done.calls()
    assert done.cards == [] and "notes.txt" in done.result_of(listed["id"])
    # Run on the reviewer's one pass (whether a Python is on the command's PATH is the machine's).
    assert "Exit code:" in done.result_of(made["id"]) and len(reviewer.read) == 1
