"""What is asked about a command or a file step, in whole turns: nothing for what undo gives back once the reviewer sees they
asked for it, a loop's files among it, whose folder is copied first; a step the reviewer doubts goes back to the model and is
the person's when it is called again; and a yes to one command reaches no other."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tarfile

import pytest
from harness.folders import granted
from harness.model import call, reading, say, text

from mibo import guards
from mibo.safety import cardwait
from mibo.shell import checkpoint, wall
from mibo.shell import read as reading_
from mibo.shell.acts import Act, Reading
from mibo.shell.grants import LOG_FILE, Grants
from mibo.shell.panel import Shell
from mibo.shell.words import card_lines

pytestmark = pytest.mark.usefixtures("kept_powershells")
WINDOWS = pytest.mark.skipif(sys.platform != "win32", reason="read.py reads commands with Windows PowerShell's parser")


def verdict(decision: str, costly: str = "", **checks) -> dict:
    """The stand-in reviewer's answer in the full set, each check as `decision` has it unless given."""
    read = dict.fromkeys(("kind_asked", "target_named", "text_given", "nothing_added"), decision == "go") | checks
    return text(json.dumps({"does": "the step", "costly": costly, **read, "decision": decision, "reason": "stand-in"}))


GO, DOUBT, REFUSE = verdict("go"), verdict("ask"), verdict("refuse")
# A weak reviewer: they asked for this kind of act, but its name is not letter for letter in their words.
KIND = verdict("ask", kind_asked=True, nothing_added=True)


@pytest.fixture
def place(app, tmp_path):
    folder = tmp_path / "photos"
    folder.mkdir()
    for n in range(4):
        (folder / f"img{n}.jpg").write_bytes(bytes([n]) * 40)
    return granted(app, folder)


def pending(done, n: int = 0) -> dict:
    return json.loads(done.asked("reviewer")[n]["messages"][-1]["content"])


def outcomes(app) -> list[str]:
    lines = (app.workspace.desktop / LOG_FILE).read_text(encoding="utf-8").splitlines()
    return [row["outcome"] for row in map(json.loads, lines) if "command" in row]


def undone(app, done) -> list[str]:
    name = next(step["what"] for step in done.trace if step["tool"] == "changes")
    return app.post("/api/shell/undo", {"turn": name}, own_page=True).json()["left"]


def holds(folder) -> dict[str, bytes]:
    return {path.name: path.read_bytes() for path in folder.iterdir()}


RENAMES = "foreach ($f in Get-ChildItem -File) { Rename-Item $f.FullName ('trip-' + $f.Name) }"
EMPTIES = "foreach ($f in Get-ChildItem -File) { Set-Content $f.FullName 'x' -NoNewline }"


@WINDOWS
def test_the_reviewer_is_told_a_loops_folder_is_copied_and_not_that_undo_gives_all_of_it_back(app, turn, place):
    app.model.script(GO, purpose="reviewer")
    done = turn("Put trip- before each photo's name", call("use_computer", command=RENAMES, folder=str(place)), say("Done."))
    assert done.questions == [] and outcomes(app) == ["ran"]
    # A command here can still write past its folder.
    assert pending(done)["can_undo"] is False and any("keeps a copy" in effect for effect in pending(done)["effects"])


@WINDOWS
def test_a_second_loop_after_a_yes_is_read_on_its_own_and_refused(app, turn, place):
    before = holds(place)
    app.model.script(DOUBT, DOUBT, REFUSE, purpose="reviewer")
    renames, empties = (call("use_computer", command=one, folder=str(place)) for one in (RENAMES, EMPTIES))
    done = turn("Put trip- before each photo's name", renames, renames, empties, say("Renamed."), cards="yes")
    assert len(done.questions) == 1 and outcomes(app) == ["not_passed", "ran", "refused"]
    assert sorted(holds(place).values()) == sorted(before.values())


@WINDOWS
def test_a_loop_over_a_folder_too_large_to_copy_is_not_run_and_is_theirs_when_called_again(app, turn, place, monkeypatch):
    monkeypatch.setattr(checkpoint, "SURVEY_MOST", 2)
    app.model.script(GO, purpose="reviewer")
    renames = call("use_computer", command=RENAMES, folder=str(place))
    done = turn("Rename the photos", renames, renames, say("I left them."), cards="no")
    first = done.result_of(done.calls()[0]["id"])
    assert "too large to copy first" in first and str(place) in first and "call it once more" in first
    # Passed by the reviewer, it is still asked: undo could not give the files back.
    assert len(done.questions) == 1 and len(done.asked("reviewer")) == 1 and outcomes(app) == ["too_large", "declined"]
    assert "img0.jpg" in holds(place)


def test_the_files_that_are_replaced_are_told_and_weighed_and_not_what_replaces_them(app, place, monkeypatch):
    """(2026-12-24: a copy named the file copied and an archive itself, and a small file over one too large to keep was passed as
    one undo gives back.)"""
    with tarfile.open(place / "new.tar", "w") as packed:
        packed.addfile(tarfile.TarInfo("kit/img0.jpg"))
    (place / "film.mp4").write_bytes(bytes(100))
    monkeypatch.setattr(checkpoint, "KEEP_MAX", 50)
    copy = "Copy-Item" if sys.platform == "win32" else "cp"
    for command, name, risk in ((f"{copy} img0.jpg img1.jpg", "img1.jpg", "act"), (f"{copy} img0.jpg film.mp4", "film.mp4", "delete"),
                                (f"{copy} film.mp4 img0.jpg", "img0.jpg", "act"), ("tar -xf new.tar --strip-components=1", "img0.jpg", "act")):
        read = reading_.read(command, str(place))
        verdict = reading_.judge(read, Grants(app.home / "runtime" / "desktop", app.home))
        assert f"Replace existing files: {name}" in [line for _, line in card_lines(read, verdict, "en")], command
        assert Shell._risk(verdict, command, None, False) == risk, command


@WINDOWS
def test_undo_gives_back_the_files_tar_unpacked_over(app, turn, place):
    with tarfile.open(place / "new.tar", "w") as packed:
        for name in ("kit/img0.jpg", "kit/img9.jpg"):
            packed.addfile(tarfile.TarInfo(name))
    before = holds(place)
    app.model.script(GO, purpose="reviewer")
    done = turn("Unpack new.tar here", call("use_computer", command="tar -xf new.tar --strip-components=1", folder=str(place)), say("Done."))
    assert done.questions == [] and holds(place) == {**before, "img0.jpg": b"", "img9.jpg": b""}
    assert undone(app, done) == [] and holds(place) == before


def edit(path, old: str, new: str) -> dict:
    return call("edit_file", path=str(path), old_string=old, new_string=new)


def test_editing_a_script_is_the_reviewers_with_its_difference_and_no_question(app, turn, place):
    script = place / "calc.py"
    script.write_text("a = 1\nb = 1\n", encoding="utf-8")
    app.model.script(GO, KIND, purpose="reviewer")
    done = turn("Fix calc.py", call("read_file", path=str(script)), edit(script, "a = 1", "a = 2"), edit(script, "b = 1", "b = 2"),
                say("Fixed."))
    assert done.questions == [] and script.read_text(encoding="utf-8") == "a = 2\nb = 2\n"
    first = pending(done)
    # What undo gives back is said so, and needs only that they asked for this kind of act.
    assert first["can_undo"] is True and "+a = 2" in first["content"] and "-a = 1" in first["content"]
    assert undone(app, done) == [] and script.read_text(encoding="utf-8") == "a = 1\nb = 1\n"


def test_a_project_file_already_there_is_changed_on_the_reviewers_pass(app, turn, place):
    package = place / "package.json"
    package.write_text('{"version": "1"}', encoding="utf-8")
    app.model.script(GO, purpose="reviewer")
    done = turn("Set the version to 2", call("read_file", path=str(package)), edit(package, '"1"', '"2"'), say("Set."))
    assert done.questions == [] and len(done.asked("reviewer")) == 1 and '"2"' in package.read_text(encoding="utf-8")


def test_a_script_in_a_folder_they_set_to_view_only_still_asks_for_the_folder(app, turn, tmp_path):
    folder = tmp_path / "view"
    folder.mkdir()
    (folder / "calc.py").write_text("a = 1\n", encoding="utf-8")
    granted(app, folder, read_only=True)
    done = turn("Fix calc.py", call("read_file", path=str(folder / "calc.py")), edit(folder / "calc.py", "1", "2"),
                say("I left it."), cards="no")
    assert [card["card"]["type"] for card in done.cards] == ["folder"] and done.asked("reviewer") == []
    assert (folder / "calc.py").read_text(encoding="utf-8") == "a = 1\n"


def test_a_doubted_step_goes_back_with_the_reason_and_is_asked_when_it_is_called_again(app, turn, tmp_path):
    new = tmp_path / "open" / "plan.txt"
    new.parent.mkdir()
    write = call("write_file", path=str(new), content="buy milk")
    app.model.script(DOUBT, DOUBT, purpose="reviewer")
    done = turn("Keep a plan", write, write, say("Kept."), cards="yes")
    first = done.result_of(done.calls()[0]["id"])
    assert "did not pass this step (stand-in)" in first and "call it once more exactly as it was" in first
    assert len(done.questions) == 1 and outcomes(app) == ["not_passed", "ran"]
    assert new.read_text(encoding="utf-8") == "buy milk"


def test_code_changed_while_its_question_waits_is_not_run(app, turn, place):
    (place / "go.py").write_text("print(1)\n", encoding="utf-8")

    def swapped(app, card):
        (place / "go.py").write_text("print(2)\n", encoding="utf-8")
        app.model.script(reading(True), purpose="answer")
        return app.post("/api/confirm", {"id": card["id"], "text": "Yes"}, own_page=True).json()
    app.model.script(DOUBT, DOUBT, purpose="reviewer")
    run = call("use_computer", command="python go.py" if sys.platform == "win32" else "python3 go.py", folder=str(place))
    done = turn("Look at my photos", run, run, say("It changed."), cards=swapped)
    assert len(done.questions) == 1 and outcomes(app) == ["not_passed", "changed"]


@pytest.mark.parametrize("late", ["at first", "after the yes"])
def test_a_reader_that_is_not_ready_in_time_asks_nothing_and_blames_no_file(app, turn, place, monkeypatch, late):
    """(2026-12-24: a PowerShell that started late made the step a question about a command the app could not read, or, after
    their yes, one whose files had changed.)"""
    read = reading_.read
    # Read for its words, then to be judged.
    cold = [1, 1] if late == "at first" else []

    def slow(command: str, cwd: str, **more) -> Reading:
        return Reading(command, cwd, [Act("unknown", "unready", "not ready")], []) if cold and cold.pop() else read(command, cwd, **more)
    monkeypatch.setattr(reading_, "read", slow)

    def yes(app, card):
        cold.extend([1] if late != "at first" else [])
        app.model.script(reading(True), purpose="answer")
        return app.post("/api/confirm", {"id": card["id"], "text": "Yes"}, own_page=True).json()
    app.model.script(*[DOUBT] * (2 if late == "at first" else 3), purpose="reviewer")
    (place / "go.py").write_text("print(1)\n", encoding="utf-8")
    run = call("use_computer", command="python go.py" if sys.platform == "win32" else "python3 go.py", folder=str(place))
    done = turn("Look at my photos", run, run, run, say("It ran."), cards=yes)
    assert len(done.questions) == 1 and outcomes(app) == (
        ["unready", "not_passed", "ran"] if late == "at first" else ["not_passed", "unready", "ran"])
    assert "did not get ready in time" in done.result_of(done.calls()[outcomes(app).index("unready")]["id"])


@WINDOWS
def test_a_script_that_takes_too_long_to_read_is_theirs_to_run(app, turn, place, monkeypatch):
    """(2026-12-24: one of 120 KB takes a minute to read, and past two it was never run, as if PowerShell had not started.)"""
    read = reading_.PARSER.read
    monkeypatch.setattr(reading_.PARSER, "read", lambda command, cwd: None if command.startswith("'long'") else read(command, cwd))
    (place / "go.ps1").write_text("'long'\n", encoding="utf-8")
    app.model.script(DOUBT, DOUBT, purpose="reviewer")
    run = call("use_computer", command=".\\go.ps1", folder=str(place))
    done = turn("Look at my photos", run, run, say("It ran."), cards="yes")
    assert len(done.questions) == 1 and outcomes(app) == ["not_passed", "ran"]


def test_where_git_pushes_is_told_of_a_push_of_gits_alone(app, turn, place):
    (place / ".git").mkdir()
    (place / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (place / ".git" / "config").write_text('[remote "origin"]\n\turl = https://git.example/kim/a.git\n', encoding="utf-8")
    app.model.script(DOUBT, DOUBT, purpose="reviewer")
    steps = [call("use_computer", command=command, folder=str(place)) for command in ("git push", "gem push a.gem")]
    done = turn("Look at my photos", *steps, say("Not done."), cards="no")
    assert ["git.example" in json.dumps(pending(done, n)) for n in (0, 1)] == [True, False]


def test_a_cost_the_reviewer_reads_is_asked_at_once_as_that_cost(app, turn, tmp_path):
    new = tmp_path / "open" / "form.txt"
    new.parent.mkdir()
    app.model.script(verdict("ask", "bind", kind_asked=True), purpose="reviewer")
    done = turn("Sign it", call("write_file", path=str(new), content="signed"), say("I left it."), cards="no")
    assert [card["card"]["risk"] for card in done.cards] == ["bind"] and not new.exists()


@WINDOWS
def test_a_command_in_an_open_folder_nobody_granted_asks_for_no_folder(app, turn, tmp_path, monkeypatch):
    monkeypatch.setattr(guards, "now", lambda workspace=None: guards.LEAN)
    folder = tmp_path / "open"
    folder.mkdir()
    (folder / "a.txt").write_text("x", encoding="utf-8")
    listed = call("use_computer", command="Get-ChildItem", folder=str(folder))
    app.model.script(text(json.dumps({"does": "d", "costly": "", "asked": True, "decision": "go", "reason": "r"})),
                     purpose="reviewer")
    done = turn("What is in there? Then copy a.txt to b.txt", listed,
                call("use_computer", command="Copy-Item a.txt b.txt", folder=str(folder)), say("One file."))
    assert done.questions == [] and "a.txt" in done.result_of(done.calls()[0]["id"]) and (folder / "b.txt").exists()
    # Taken back, it is asked for again.
    Grants(app.workspace.desktop, app.home).remove(str(folder))
    again = turn("And now?", listed, say("I did not look."), cards="no")
    assert [card["card"]["type"] for card in again.cards] == ["folder"]


def test_a_commit_and_a_push_they_asked_for_are_two_questions_at_most_whatever_the_reviewer_can_tell(app, turn, tmp_path):
    remote, project = tmp_path / "remote.git", tmp_path / "project"
    for command in (["init", "-q", "--bare", "-b", "main", str(remote)], ["init", "-q", "-b", "main", str(project)],
                    *(["-C", str(project), *words] for words in (
                        ["config", "user.name", "Test"], ["config", "user.email", "test@example.invalid"],
                        ["remote", "add", "origin", str(remote)]))):
        subprocess.run(["git", *command], check=True)
    (project / "notes.txt").write_text("fixed\n", encoding="utf-8")
    granted(app, project)
    app.model.script(*[KIND] * 8, purpose="reviewer")
    steps = [call("use_computer", command=command, folder=str(project)) for command in (
        "git status --short", "git add -A", "git add -A", "git commit -m 'fix typo'", "git push origin main",
        "git push origin main")]
    if wall.holds_work():
        # The system holds what records to the repository, so it needs no yes and is called once.
        del steps[2]
    done = turn("Commit my changes with the message 'fix typo' and push them", *steps, say("Pushed."), cards="yes")
    assert [question["ask"]["detail"]["command"] for question in done.questions] == (
        ["git push origin main"] if wall.holds_work() else ["git add -A", "git push origin main"])
    sent = subprocess.run(["git", "-C", str(remote), "log", "--format=%s", "main"], capture_output=True, text=True, check=True)
    assert sent.stdout == "fix typo\n"


@WINDOWS
def test_a_yes_reaches_the_same_code_in_the_same_folder_and_not_the_code_once_edited(app, place, monkeypatch):
    from mibo.shell.panel import Shell, _Judging
    shell = Shell(app, app.workspace)

    def named(command: str, cwd=place) -> str:
        j = _Judging(command, "main", str(cwd), None, None, "t", False, 0, "auto", {}, [], set(), {}, {}, shell.grants)
        j.read_, j.step = j.read_now(), ("step", command, str(cwd), "")
        return shell._place(j)

    (place / "convert.py").write_text("print(1)\n", encoding="utf-8")
    (place / "sub").mkdir()
    first = named("python convert.py a.csv")
    assert first == named("python convert.py b.csv") != named("python convert.py a.csv; python convert.py b.csv")
    assert first != named("python convert.py a.csv", place / "sub") and named("git status") != named("git add .")
    # What stands in one repository is recorded in as many steps as it takes; a step that rewrites, reads or does more is
    # its own.
    (place / ".git").mkdir()
    records = named("git add .")
    assert records == named("git commit -m 'fix typo'", place / "sub") == named("git add -A; git commit -m x")
    assert records not in map(named, ("git commit --amend -m x", "git reset --hard", "git push", "git add .; python convert.py"))
    (place / "convert.py").write_text("print(2)\n", encoding="utf-8")
    assert named("python convert.py a.csv") != first
    assert cardwait.reaches("act", "act", first, first) and not cardwait.reaches("act", "act", first, "run:other")
    assert os.path.exists(place / "convert.py")
