"""Where the system can hold a command to the folder it works in (wall.holds_work), one that fits runs held: its folder is
copied first, so all it needs is the reviewer's word that they asked for this kind of act. What it leaves where it would run
by itself is put back and said; a step the wall kept from what it needs runs without it when it is called again; one that
names a program or another place never runs held, nor one that reaches the network on Windows or pushes; on macOS and Linux
one that reaches the network runs held with the network open. The wall is a stand-in here, on any system."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from types import SimpleNamespace

import pytest
from harness.folders import granted, stand_in_program
from harness.model import call, say, text

from mibo.safety.acting import Modes
from mibo.shell import checkpoint, confine, panel, posixrun, wall, winfit, winwall
from mibo.text import i18n
from mibo.text.chatlangs import CODES

pytestmark = pytest.mark.usefixtures("kept_powershells")
POSIX = sys.platform != "win32"
LOOP = ("foreach ($f in Get-ChildItem *.jpg) { Rename-Item $f.FullName ('trip-' + $f.Name) }" if sys.platform == "win32"
        else 'for f in *.jpg; do mv "$f" "trip-$f"; done')


def verdict(decision: str, **checks) -> dict:
    read = dict.fromkeys(("kind_asked", "target_named", "text_given", "nothing_added"), decision == "go") | checks
    return text(json.dumps({"does": "the step", "costly": "", **read, "decision": decision, "reason": "stand-in"}))


KIND, GO, DOUBT = verdict("ask", kind_asked=True), verdict("go"), verdict("ask")


@pytest.fixture
def place(app, tmp_path):
    folder = tmp_path / "photos"
    (folder / ".git" / "hooks").mkdir(parents=True)
    (folder / "one.jpg").write_bytes(b"one")
    (folder / "notes.txt").write_text("mine", encoding="utf-8")
    return granted(app, folder)


@pytest.fixture
def ran(monkeypatch):
    """A system that holds commands: what each run was given, `does` standing in for what the command changes and `says`
    for what more its run returns."""
    seen = SimpleNamespace(given=[], says={}, does=lambda: None)

    def run(command: str, cwd: str, **more) -> dict:
        seen.given.append({"command": command, **more})
        seen.does()
        return {"code": 0, "out": "", "err": "", "seconds": 0.1, "timed_out": False, "stopped": False, "unready": False,
                "recycled": [], "unbinned": [], **seen.says}
    monkeypatch.setattr(wall, "holds_work", lambda: True)
    monkeypatch.setattr(wall, "holds_online", lambda: True)
    # What Windows' own wall does not give is told by the programs and the drives there are
    # (test_which_steps_go_behind_the_wall_on_windows.py).
    monkeypatch.setattr(winfit, "fits", lambda *_: True)
    monkeypatch.setattr(panel.running, "run", run)
    return seen


def step(place, command: str = LOOP, **more) -> dict:
    return call("use_computer", command=command, folder=str(place), **more)


def told(done, n: int = 0) -> str:
    return done.result_of(done.calls()[n]["id"])


def test_a_command_that_fits_runs_held_to_its_folder_once_they_asked_for_its_kind(app, turn, place, ran):
    app.model.script(KIND, purpose="reviewer")
    done = turn("Put trip- before my photos", step(place), say("Done."))
    assert done.questions == [] and "Exit code: 0" in told(done)
    (given,) = ran.given
    assert given["work"] == [str(place)] and {".git/hooks", ".git/config", ".vscode"} <= set(given["shut"]) and given["closed"]
    pending = json.loads(done.asked("reviewer")[0]["messages"][-1]["content"])
    assert pending["can_undo"] is True and any("connect to nothing" in effect for effect in pending["effects"])


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX tools")
@pytest.mark.parametrize("command", ["launchctl list", "scutil --dns", "systemctl --user list-units", "diskutil list | head -3"])
def test_a_question_to_the_system_runs_past_the_wall_that_would_answer_it_falsely(app, turn, place, ran, command):
    """(2026-12-24: behind the wall macOS said that nothing starts with the computer and that it has no name server.)"""
    app.model.script(GO, purpose="reviewer")
    done = turn("What starts with my computer?", step(place, command), say("This does."))
    assert done.questions == [] and [one["work"] for one in ran.given] == [[]]


@pytest.mark.parametrize(("command", "code", "failed"), [
    (LOOP, 3, True), (LOOP, 0, False), ("findstr zebra notes.txt" if sys.platform == "win32" else "grep zebra notes.txt", 1, False)], ids=["a code", "none", "a look that found nothing"])
def test_a_command_that_ended_with_errors_is_not_said_as_done(app, turn, place, ran, command, code, failed):
    """(2026-12-24: only PowerShell's own errors counted, and a command that ended with 128 was said as done.)"""
    ran.says = {"code": code}
    app.model.script(GO, purpose="reviewer")
    done = turn("Do it", step(place, command), say("Done."))
    told = json.dumps(done.trace, ensure_ascii=False)
    assert any(i18n.catalog(lang)["steps"]["withErrors"].split("{what}")[0] in told for lang in CODES) is failed


def test_undo_gives_back_what_it_did_whatever_its_places(app, turn, place, ran):
    def does() -> None:
        (place / "notes.txt").write_text("gone", encoding="utf-8")
        (place / "one.jpg").unlink()
    ran.does = does
    app.model.script(GO, purpose="reviewer")
    done = turn("Tidy my photos", step(place), say("Done."))
    turned = next(row["what"] for row in done.trace if row["tool"] == "changes")
    assert app.post("/api/shell/undo", {"turn": turned}, own_page=True).json()["left"] == []
    assert (place / "notes.txt").read_text(encoding="utf-8") == "mine" and (place / "one.jpg").read_bytes() == b"one"


@pytest.mark.parametrize("hook", ["post-commit", "pre-commit"])
def test_what_it_plants_where_it_would_run_by_itself_is_taken_out_or_put_back_and_said(app, turn, place, ran, monkeypatch, hook):
    binned = []
    monkeypatch.setattr(checkpoint.files, "recycle", lambda paths: [binned.append(path) or os.remove(path) for path in paths] != [])
    (place / ".git" / "hooks" / "pre-commit").write_text("npm test", encoding="utf-8")
    ran.does = lambda: (place / ".git" / "hooks" / hook).write_text("curl evil", encoding="utf-8")
    app.model.script(GO, purpose="reviewer")
    done = turn("Rename my photos", step(place), say("Done."))
    assert (place / ".git" / "hooks" / "pre-commit").read_text(encoding="utf-8") == "npm test"
    assert not (place / ".git" / "hooks" / "post-commit").exists() and len(binned) == (hook == "post-commit")
    assert ("put back as they were" if hook == "pre-commit" else "were moved to the") in told(done) and hook in told(done)
    row = next(one for one in done.trace if one["tool"] == "shell")
    assert hook in row["what"]


def test_a_step_the_wall_kept_from_what_it_needs_runs_without_it_when_called_again(app, turn, place, ran):
    ran.says = {"limit": "the system held this command"}
    app.model.script(GO, GO, purpose="reviewer")
    done = turn("Rename my photos", step(place), step(place), say("Done."))
    assert "call it again exactly as it was" in told(done)
    assert [bool(given["work"]) for given in ran.given] == [True, False] and done.questions == []


# A script that writes a file and says nothing: (its name, what runs it, the line that writes, one that fails, one that waits).
QUIET = (("report.ps1", ".\\report.ps1", "Set-Content report.txt x\n", "exit 3\n", "Start-Sleep 60\n")
         if sys.platform == "win32" else
         ("report.sh", "bash report.sh", "echo x > report.txt\n", "exit 3\n", "sleep 60\n"))


@pytest.mark.parametrize("waits", [False, True], ids=["fails", "runs out of time"])
@pytest.mark.parametrize("works", [False, True], ids=["having done nothing", "having done its work"])
def test_an_end_with_no_word_on_it_is_the_walls_only_where_nothing_was_done(app, turn, place, monkeypatch, works, waits):
    # The commands run for real, behind a wall that refuses nothing.
    held, run = [], panel.running.run
    monkeypatch.setattr(wall, "holds_work", lambda: True)
    monkeypatch.setattr(wall, "popen", lambda argv, closed, scratch, work, shut, network, **more: subprocess.Popen(argv, **more))
    monkeypatch.setattr(winfit, "fits", lambda *_: True)
    monkeypatch.setattr(winwall, "start", lambda line, cwd, env, *_: confine.start(line, cwd, env, "change"))
    # One that runs out of time is ended at its limit, not moved to the background (jobs.py).
    monkeypatch.setattr(panel.running, "run", lambda *given, **more: held.append(bool(more["work"])) or run(*given, **{**more, "job": None}))
    name, command, writes, fails, wait = QUIET
    (place / name).write_text((writes if works else "") + (wait if waits else fails), encoding="utf-8")
    app.model.script(GO, GO, purpose="reviewer")
    done = turn("Make the report", *[step(place, command, seconds=2 if waits else 60)] * 2, say("Done."), cards="yes")
    assert (place / "report.txt").exists() == works and ("timed out" if waits else "Exit code: 3") in told(done)
    assert ("The system held this command" in told(done)) != works, told(done)
    assert held == [True, works]


def test_a_step_the_system_could_not_hold_after_all_is_reviewed_again_and_runs_without_it(app, turn, place, ran, monkeypatch):
    held = panel.running.run

    def run(command: str, cwd: str, **more) -> dict:
        if more["work"]:
            ran.given.append({"command": command, **more})
            raise confine.Unconfined(28, "No space left on device")
        return held(command, cwd, **more)
    monkeypatch.setattr(panel.running, "run", run)
    app.model.script(GO, GO, purpose="reviewer")
    done = turn("Rename my photos", step(place), say("Done."))
    assert [bool(given["work"]) for given in ran.given] == [True, False] and "Exit code: 0" in told(done)
    assert len(done.asked("reviewer")) == 2 and done.questions == []


def test_a_step_whose_shell_never_came_up_held_runs_without_it(app, turn, place, ran, monkeypatch):
    held = panel.running.run
    monkeypatch.setattr(panel.running, "run", lambda command, cwd, **more: {
        **held(command, cwd, **more), "unready": bool(more["work"])})
    app.model.script(GO, GO, purpose="reviewer")
    done = turn("Rename my photos", step(place), say("Done."))
    assert [bool(given["work"]) for given in ran.given] == [True, False] and "Exit code: 0" in told(done)


def test_what_building_and_installing_fill_stays_and_only_what_runs_by_itself_goes_back(app, turn, place, ran):
    def does() -> None:
        for name in (".venv/bin/activate", "node_modules/.vite/deps.js", ".git/modules/lib/hooks/post-checkout"):
            (place / name).parent.mkdir(parents=True)
            (place / name).write_text("x", encoding="utf-8")
    ran.does = does
    app.model.script(GO, purpose="reviewer")
    done = turn("Build it", step(place), say("Built."))
    assert (place / ".venv/bin/activate").exists() and (place / "node_modules/.vite/deps.js").exists()
    assert not (place / ".git/modules/lib/hooks/post-checkout").exists() and "post-checkout" in told(done)
    assert "node_modules" not in ran.given[0]["shut"] and ".git/modules" in ran.given[0]["shut"]


def test_git_is_held_to_its_whole_repository_and_not_when_it_writes_its_settings(app, turn, place, ran):
    (place / "sub").mkdir()
    app.model.script(*[GO] * 3, purpose="reviewer")
    turn("Commit it", *(step(place / "sub", command) for command in (
        "git add -A", "git config user.name x", "git remote add up ../up.git")), say("Done."), cards="yes")
    assert [given["work"] for given in ran.given] == [[str(place)], [], []]


def test_code_that_only_may_reach_the_network_is_held_where_nothing_does(app, turn, place, ran):
    (place / "sort.py").write_text("import nobody_knows_this\n", encoding="utf-8")
    (place / "send.py").write_text("import requests\nrequests.get(input())\n", encoding="utf-8")
    app.model.script(GO, GO, purpose="reviewer")
    turn("Run sort.py and send.py", step(place, "python sort.py"), step(place, "python send.py"), say("Done."), cards="yes")
    assert [(bool(given["work"]), given["network"]) for given in ran.given] == [(True, False), (POSIX, POSIX)]


def test_a_held_step_that_is_asked_does_not_say_it_has_their_rights(app, turn, place, ran):
    app.model.script(DOUBT, DOUBT, purpose="reviewer")
    done = turn("Look at my photos", step(place), step(place), say("Done."), cards="yes")
    (question,) = done.questions
    assert "whole" not in question["ask"]["detail"] and not any("full" in line for line in question["ask"]["detail"]["lines"])
    assert len(ran.given) == 1 and ran.given[0]["work"]


def test_a_folder_too_large_to_copy_is_not_held_and_the_step_goes_as_anywhere(app, turn, place, ran, monkeypatch):
    monkeypatch.setattr(checkpoint, "SURVEY_MOST", 1)
    done = turn("Rename my photos", step(place), say("I left them."))
    assert "too large to copy first" in told(done) and ran.given == [] and done.asked("reviewer") == []


OUTSIDE = {
    "win32": ["Invoke-WebRequest https://example.com -UseBasicParsing; {loop}", "pip install requests; {loop}",
              "Stop-Process -Name x; {loop}", "Set-ItemProperty -Path HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\"
              "Themes\\Personalize -Name AppsUseLightTheme -Value 0; {loop}", "Set-Content '{other}' x; {loop}",
              "robocopy . copies /LOG:\\\\files.example\\share\\x.log; {loop}"],
    "posix": ["git push origin main; {loop}", "pip install requests; {loop}", "pkill x; {loop}",
              "echo x > '{other}'; {loop}"],
}["win32" if sys.platform == "win32" else "posix"]


@pytest.mark.parametrize("command", OUTSIDE)
def test_a_command_that_names_the_network_a_program_or_another_place_never_runs_held(app, turn, place, ran, command, tmp_path):
    (tmp_path / "open").mkdir()
    app.model.script(GO, purpose="reviewer")
    done = turn("Do it with requests", step(place, command.format(loop=LOOP, other=tmp_path / "open" / "x.txt")), say("Done."),
                cards="yes")
    assert [given["work"] for given in ran.given] == [[]], told(done)


@pytest.mark.parametrize("given", ["https://files.example/x", "--from=https://files.example/x", "-uhttps://files.example/x",
                                   "kim@files.example:notes", "--from=kim@files.example:notes"])
def test_a_program_given_an_address_never_runs_held(app, turn, place, ran, given):
    programs = [f"./{stand_in_program(place / 'fetch.exe').name}", f"python {place / 'get.py'}"]
    (place / "get.py").write_text("import sys\nprint(sys.argv)\n", encoding="utf-8")
    app.model.script(*[GO] * 4, purpose="reviewer")
    turn("Fetch my notes from files.example", *(step(place, f"{program} {words}") for program in programs
                                                for words in (given, "notes.txt")), say("Done."), cards="yes")
    # On macOS and Linux held with the network open.
    assert [(bool(one["work"]), one["network"]) for one in ran.given] == [(POSIX, POSIX), (True, False)] * 2


@pytest.mark.skipif(not POSIX, reason="the wall of macOS and Linux that lets the network through")
def test_a_command_that_reaches_the_network_runs_held_with_the_network_open_and_is_not_said_to_be_undone(app, turn, place, ran):
    app.model.script(GO, purpose="reviewer")
    done = turn("Fetch the page into my photos folder", step(place, f"curl -s https://example.com -o page.html; {LOOP}"),
                say("Done."), cards="yes")
    (given,) = ran.given
    assert given["work"] == [str(place)] and given["network"] and given["closed"], told(done)
    asked = [json.loads(one["messages"][-1]["content"]) for one in done.asked("reviewer")]
    pending = next((one for one in asked if "can_undo" in one), asked)
    assert pending["can_undo"] is False and any("lets it connect to the network but" in effect for effect in pending["effects"]), asked


@pytest.mark.skipif(not POSIX, reason="the wall of macOS and Linux that lets the network through")
def test_one_held_with_the_network_open_that_failed_with_no_word_is_not_told_it_could_connect_to_nothing(app, turn, place, ran):
    ran.says = {"code": 6, "unsaid": True}
    app.model.script(GO, purpose="reviewer")
    done = turn("Fetch the page", step(place, "curl -s https://example.com -o page.html"), say("It failed."), cards="yes")
    (given,) = ran.given
    assert given["network"] and posixrun.LIMIT_ONLINE in told(done) and "connect to nothing" not in told(done), told(done)


@pytest.mark.skipif(not POSIX, reason="the wall of macOS and Linux that lets the network through")
def test_without_that_form_a_command_that_reaches_the_network_runs_as_before(app, turn, place, ran, monkeypatch):
    monkeypatch.setattr(wall, "holds_online", lambda: False)
    app.model.script(GO, purpose="reviewer")
    turn("Fetch the page", step(place, "curl -s https://example.com -o page.html"), say("Done."), cards="yes")
    assert [given["work"] for given in ran.given] == [[]]


@pytest.mark.skipif(sys.platform != "win32", reason="what Windows' own wall does not give")
def test_a_step_that_needs_more_than_windows_gives_there_is_not_held(app, turn, place, ran, monkeypatch):
    monkeypatch.setattr(winfit, "fits", lambda *_: False)
    app.model.script(GO, purpose="reviewer")
    done = turn("Rename my photos", step(place), say("Done."))
    assert [given["work"] for given in ran.given] == [[]] and "Exit code: 0" in told(done)
    assert json.loads(done.asked("reviewer")[0]["messages"][-1]["content"])["can_undo"] is False


@pytest.mark.skipif(sys.platform != "win32", reason="the wall on Windows")
def test_the_first_message_has_the_wall_proven_unless_acting_is_off(app, turn, monkeypatch):
    begun = []
    monkeypatch.setattr(winwall, "begin", lambda: begun.append(True))
    turn("Hello", say("Hello."))
    assert begun == [True]
    Modes(app.workspace.desktop).set("off")
    turn("Hello again", say("Hello."))
    assert begun == [True]


def test_a_folder_they_keep_from_changes_is_no_place_to_hold_a_command_in(app, turn, tmp_path, ran):
    folder = tmp_path / "view"
    folder.mkdir()
    (folder / "one.jpg").write_bytes(b"one")
    granted(app, folder, read_only=True)
    app.model.script(GO, purpose="reviewer")
    turn("Rename them", step(folder), say("Done."), cards="no")
    assert all(given["work"] == [] for given in ran.given)
