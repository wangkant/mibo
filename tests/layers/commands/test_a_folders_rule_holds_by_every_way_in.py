"""A folder of the person's Never allow or Ask every time row is the same folder by whatever way it is reached: a name with a
bracket in it, a share of this computer, a link a pattern goes through, a second name, a program the reader does not follow, a
new place after a move. What takes none of it is not asked about, and one question covers all a step needs."""
from __future__ import annotations

import json
import os
import sys
import threading
import time

import pytest
from harness.folders import granted
from harness.model import call, say, text
from harness.reviewer_standin import standing_in

from mibo.panels.shell import tidy
from mibo.shell import answers, checkpoint, filejob, files, panel, paths, shares
from mibo.shell import read as reading
from mibo.shell.grants import Grants, norm

pytestmark = pytest.mark.usefixtures("kept_powershells")
WORDS = "SECRETX"
windows = pytest.mark.skipif(sys.platform != "win32", reason="Windows' own names and PowerShell's own reader")
posix = pytest.mark.skipif(sys.platform == "win32", reason="bash's own reader")


def _table(app) -> Grants:
    return Grants(app.workspace.desktop, app.home)


def _rule(app, place, decision: str) -> None:
    (place / "in").mkdir(parents=True, exist_ok=True)
    (place / "in" / "kept.txt").write_text(f"{WORDS} of {place.name}\n", encoding="utf-8")
    assert _table(app).set_folder(str(place), decision) == ""


@pytest.fixture
def work(app, tmp_path):
    place = tmp_path / "work"
    (place / "open").mkdir(parents=True)
    (place / "open" / "a.txt").write_text(f"{WORDS} of open\n", encoding="utf-8")
    granted(app, place)
    _rule(app, place / "sub" / "taxes", "ask")
    _rule(app, place / "sub" / "diary", "deny")
    return place


def told(done) -> list[str]:
    return [done.result_of(made["id"]) for made in done.calls()]


def judged(app, command: str, cwd) -> reading.Verdict:
    return reading.judge(reading.read(command, str(cwd)), _table(app))


# ---------------------------------------------------------------- a name is no pattern

@pytest.mark.parametrize("name", ["closed [a]", "Photos [2024]/private"])
def test_a_bracket_in_a_folders_name_opens_nothing(app, turn, work, name):
    kept = work / name / "in" / "kept.txt"
    _rule(app, work / name, "deny")
    (work / name).parent.joinpath(".env").write_text(f"KEY={WORDS}\n", encoding="utf-8")
    done = turn("Look", call("read_file", path=str(kept)), call("search_files", path=str(work / name), text=WORDS),
                call("list_files", path=str(work / name)), call("write_file", path=str(kept.with_name("new.txt")), content="x"),
                call("move_files", moves=[{"from": str(work / name), "to": str(work / "open" / "c")}], copy=True),
                call("move_files", moves=[{"from": str(work / name), "to": str(work / "open" / "m")}]),
                call("read_file", path=str((work / name).parent / ".env")), say("Closed."), cards="no")
    assert done.questions == [] and all("Never done" in said and WORDS not in said for said in told(done))
    assert kept.is_file() and sorted(p.name for p in kept.parent.iterdir()) == ["kept.txt"]
    assert [p.name for p in (work / "open").iterdir()] == ["a.txt"]


def test_a_bracket_in_a_folder_asked_about_is_asked(app, turn, work):
    _rule(app, work / "asks [b]", "ask")
    done = turn("Look", call("read_file", path=str(work / "asks [b]" / "in" / "kept.txt")), say("No then."), cards="no")
    assert [q["ask"]["detail"]["folder"] for q in done.questions] == [str(work / "asks [b]")]


@windows
@pytest.mark.parametrize("command", [
    "Get-Content -LiteralPath '{closed}\\in\\kept.txt'", "Get-Content '{ticked}\\in\\kept.txt'", "Get-Content '{ticked}\\in\\*.txt'",
    "Copy-Item -LiteralPath '{closed}' '{work}\\open\\c' -Recurse", "New-Item '{closed}\\new.txt'",
    "Set-Location -LiteralPath '{closed}'; Get-Content in\\kept.txt", "findstr {s} '{closed}\\in\\kept.txt'",
    "findstr {s} '{closed}\\in\\*.txt'", "Get-Content -LiteralPath '{photos}\\.env'", "findstr KEY '{photos}\\.env'",
    "Set-Location -LiteralPath '{photos}'; Get-Content .env", "more.com '{photos}\\.env'",
    "Copy-Item -LiteralPath '{photos}\\id_rsa' '{work}\\open\\k.txt'"])
def test_a_bracket_in_a_folders_name_opens_it_to_no_command(app, work, command):
    photos = work / "Photos [2024]"
    closed = photos / "private"
    _rule(app, closed, "deny")
    for key in (".env", "id_rsa"):
        (photos / key).write_text(f"KEY={WORDS}\n", encoding="utf-8")
    ticked = str(closed).replace("[", "`[").replace("]", "`]")
    assert judged(app, command.format(closed=closed, ticked=ticked, photos=photos, work=work, s=WORDS), work).action == "refuse"


@windows
@pytest.mark.parametrize("command", ["findstr /c:{s} '{closed}'", "findstr /n /c:{s} -c:x '{closed}'", "findstr /g:open\\a.txt '{closed}'",
                                     "findstr /c:KEY .env", "findstr /sic:KEY *.*", "findstr -s KEY *.*", "findstr /g:.env a.txt",
                                     "findstr '/d:open;sub\\diary\\in' {s} kept.txt"])
def test_the_files_findstr_reads_are_known_however_it_is_given_the_words(app, work, command):
    (work / ".env").write_text(f"KEY={WORDS}\n", encoding="utf-8")
    assert judged(app, command.format(closed=work / "sub" / "diary" / "in" / "kept.txt", s=WORDS), work).action == "refuse"


@windows
@pytest.mark.parametrize("command, runs", [
    ("findstr /c:off open\\a.txt", True), ("findstr /n off open\\*.txt", True), ("ipconfig | findstr IPv4", True), ("tree open", True),
    ("findstr /f:open\\a.txt off", False)])
def test_findstr_over_files_of_theirs_runs_and_over_files_a_list_names_is_asked_about(app, work, command, runs):
    assert judged(app, command, work).action == ("run" if runs else "ask")


# ---------------------------------------------------------------- this computer's own shares

@windows
def test_a_share_of_this_computer_is_the_folder_it_shares(app, turn, work, monkeypatch):
    real = shares._shared
    monkeypatch.setattr(shares, "_shared", lambda name: str(work) if name.lower() == "atkw" else real(name))
    drive, rest = os.path.splitdrive(str(work))
    admin = f"\\\\localhost\\{drive[0]}${rest}"
    assert norm(admin) == norm(work) and norm("//127.0.0.1/atkw/sub") == norm(work / "sub")
    done = turn("Look", call("search_files", path=admin, text=WORDS), call("list_files", path=admin + "\\sub", recursive=True),
                call("search_files", path=r"\\localhost\atkw\sub", text=WORDS),
                call("read_file", path=r"\\localhost\atkw\sub\diary\in\kept.txt"),
                call("edit_file", path=r"\\localhost\atkw\sub\diary\in\kept.txt", old_string=f"{WORDS} off", new_string="x"),
                say("Some is closed."), cards="no")
    assert done.questions == []
    searched, listed, *others = told(done)
    assert f"{WORDS} of open" in searched and "never allowed" in searched and "kept.txt" not in listed
    assert not any(f"{WORDS} of {name}" in said for said in told(done) for name in ("diary", "taxes"))
    assert "Never done" in others[1] and "Never done" in others[2]


@windows
@pytest.mark.parametrize("command", [
    "Get-Content '\\\\localhost\\atkw\\sub\\diary\\in\\kept.txt'", "Copy-Item '//127.0.0.1/atkw/sub' '{w}\\copy' -Recurse",
    "Set-Location '{admin}\\sub'; Get-Content diary\\in\\kept.txt"])
def test_a_command_that_goes_through_a_share_of_this_computer_is_held(app, work, monkeypatch, command):
    real = shares._shared
    monkeypatch.setattr(shares, "_shared", lambda name: str(work) if name.lower() == "atkw" else real(name))
    drive, rest = os.path.splitdrive(str(work))
    assert judged(app, command.format(admin=f"\\\\localhost\\{drive[0]}${rest}", w=work), work).action == "refuse"


# ---------------------------------------------------------------- a link, a second name

@pytest.fixture
def linked(work):
    if sys.platform == "win32":
        import _winapi
        for name, to in (("jn", work / "sub" / "diary"), ("jup", work)):
            _winapi.CreateJunction(str(to), str(work / name))
    else:
        os.symlink(work / "sub" / "diary", work / "jn")
        os.symlink(work, work / "jup")
    return work


@windows
@pytest.mark.parametrize("command, held", [
    ("Get-Content '{w}\\j*\\in\\kept.txt'", True), ("Select-String {s} '{w}\\*\\sub\\*\\in\\*.txt'", True),
    ("Copy-Item '{w}\\j*\\in\\kept.txt' '{w}\\open\\got.txt'", True), ("Move-Item '{w}\\ju*\\sub' '{w}\\open\\moved'", True),
    ("Copy-Item '{w}\\j*' '{w}\\open' -Recurse", True), ("Get-ChildItem '{w}\\j*'", True),
    ("Invoke-Item '{w}\\j*\\in\\kept.txt'", True), ("Resolve-Path '{w}\\s*\\*\\in\\*'", True), ("Resolve-Path '{w}\\s*\\*'", False), ("Get-Content '{w}\\ju*\\open\\a.txt'", False),
    ("Get-Content '{w}\\o*\\*.txt'", False)])
def test_a_pattern_that_goes_through_a_link_is_held_where_it_leads(app, linked, command, held):
    assert (judged(app, command.format(w=linked, s=WORDS), linked).action == "refuse") is held


def test_a_second_name_of_a_closed_file_is_not_made(app, work):
    source, second = work / "sub" / "diary" / "in" / "kept.txt", work / "open" / "l.txt"
    command = f"New-Item -ItemType HardLink -Path '{second}' -Target '{source}'" if sys.platform == "win32" else (
        f"ln '{source}' '{second}'")
    verdict = judged(app, command, work)
    assert verdict.action == "refuse" and any(str(work / "sub" / "diary") in act.why for act in verdict.reasons)


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS' names by number")
def test_a_file_by_its_number_is_never_read(app, turn, work):
    info = os.stat(work / "sub" / "diary" / "in" / "kept.txt")
    done = turn("Look", call("read_file", path=f"/.vol/{info.st_dev}/{info.st_ino}"), say("No."), cards="yes")
    assert done.questions == [] and WORDS not in told(done)[0]


# ---------------------------------------------------------------- names

def test_a_place_opened_by_name_tells_no_name_in_a_folder_of_a_rule(app, turn, work):
    for folder in ("diary", "taxes"):
        for name in ("letter to Anna.txt", "letter to Bob.txt"):
            (work / "sub" / folder / name).write_text("x", encoding="utf-8")
    done = turn("Open it", *(call("open", name="letter", near=str(work / "sub" / folder)) for folder in ("diary", "taxes")),
                say("I cannot see in there."), cards="no")
    assert not any("Anna" in said or "Bob" in said for said in told(done))


def test_what_is_not_there_is_not_said_of_a_closed_folder(app, turn, work):
    closed = work / "sub" / "diary" / "in"
    done = turn("Look", *(step for name in ("kept.txt", "nope.txt") for step in (
        call("read_file", path=str(closed / name)), call("delete_files", paths=[str(closed / name)]),
        call("move_files", moves=[{"from": str(work / "open" / "a.txt"), "to": str(closed / name)}]))), say("Closed."),
        cards="yes")
    assert done.questions == [] and all("Never done" in said for said in told(done))
    assert (work / "open" / "a.txt").is_file()


@pytest.mark.parametrize("rule", ["deny", "ask"])
@pytest.mark.parametrize("command", [
    *(pytest.param(c, marks=windows) for c in ("Get-ChildItem -Depth 3 -Name", "tree /f .", "where.exe /r . *.txt", "Get-ChildItem -Recurse | Measure-Object",
                                               "[IO.Directory]::GetFiles('{w}','*','AllDirectories')", "findstr /s {s} *.txt",
                                               "Get-ChildItem -Recurse -File | Select-String {s}")),
    *(pytest.param(c, marks=posix) for c in ("ls -R .", "find . -name '*.txt'", "du -a sub", "grep -rn {s} ."))])
def test_a_command_that_looks_from_above_is_sent_to_the_tools_that_pass_the_folder_over(app, turn, work, rule, command):
    # No question, though a folder in there is one they are asked about: a search or a listing does without it.
    _table(app).table.drop(lambda row: row["decision"] == ("ask" if rule == "deny" else "deny"))
    done = turn("Look for it", call("use_computer", command=command.format(w=work, s=WORDS), folder=str(work)),
                call("search_files", path=str(work), text=WORDS), say("In one."), cards="no")
    held, found = told(done)
    assert done.questions == [] and "search_files" in held and "kept.txt" not in held and "do not try another" not in held
    assert f"{WORDS} of open" in found


# ---------------------------------------------------------------- one yes, and what it covers

def test_a_yes_for_a_folder_opens_none_in_it_with_a_rule_of_its_own(app, turn, work):
    taxes = work / "sub" / "taxes"
    _rule(app, taxes / "inner", "ask")
    done = turn("Look", call("read_file", path=str(taxes / "in" / "kept.txt")), call("search_files", path=str(taxes), text=WORDS),
                call("read_file", path=str(taxes / "inner" / "in" / "kept.txt")), say("There."), cards=["yes", "no"])
    first, found, inner = told(done)
    assert [q["ask"]["detail"]["folder"] for q in done.questions] == [str(taxes), str(taxes / "inner")]
    assert f"{WORDS} of taxes" in first and f"{WORDS} of inner" not in found + inner and "inner (they are asked" in found


def test_every_folder_a_step_needs_is_asked_about_at_once(app, turn, work):
    _table(app).table.drop(lambda row: row["decision"] == "deny")
    for n in range(4):
        _rule(app, work / "sub" / f"ask{n}", "ask")
    done = turn("Copy it", call("move_files", folder=str(work), moves=[{"from": "sub", "to": "copy"}], copy=True), say("Copied."),
                cards="yes")
    [asked] = done.questions
    assert len(asked["ask"]["detail"]["folders"]) == 5 and "Copied" in told(done)[0]
    assert all((work / "copy" / name / "in" / "kept.txt").is_file() for name in ("taxes", "ask0", "ask1", "ask2", "ask3"))


@posix
def test_a_bash_command_that_goes_into_such_a_folder_asks_about_the_folder_and_once_a_turn(app, turn, work, monkeypatch):
    _table(app).table.drop(lambda row: row["decision"] == "deny")
    passes = standing_in(monkeypatch, "go")
    done = turn("Note who holds it", *(call("use_computer", command=f"grep -rl {WORDS} . > {name}", folder=str(work)) for name in (
        "one.txt", "two.txt")), say("Noted."), cards="yes")
    assert [q["ask"]["detail"]["folder"] for q in done.questions] == [str(work / "sub" / "taxes")] and len(passes.read) == 2
    assert "taxes" in (work / "two.txt").read_text(encoding="utf-8")


def test_a_folder_asked_about_that_is_gone_is_still_asked_about(app, turn, work):
    taxes = work / "sub" / "taxes"
    os.rename(taxes, work / "elsewhere")
    done = turn("Write it", call("write_file", path=str(taxes / "new.txt"), content="x"),
                call("write_file", path=str(taxes / "run.py"), content="x"), say("No then."), cards="no")
    assert [q["ask"]["detail"]["folder"] for q in done.questions] == [str(taxes)]
    assert done.asked("reviewer") == [] and not taxes.exists()


def test_a_rule_goes_with_the_folder_that_is_moved_and_comes_back_with_it(app, turn, work):
    _table(app).table.drop(lambda row: row["decision"] == "deny")
    moved = turn("Rename it", call("move_files", folder=str(work), moves=[{"from": "sub", "to": "kept"}]), say("Renamed."),
                 cards="yes")
    assert len(moved.questions) == 1
    new = work / "kept" / "taxes"
    done = turn("Read it", call("read_file", path=str(new / "in" / "kept.txt")), say("No then."), cards="no")
    assert [q["ask"]["detail"]["folder"] for q in done.questions] == [str(new)] and WORDS not in told(done)[0]
    [turn_name] = os.listdir(app.home / "runtime" / "checkpoints")
    assert app.post("/api/shell/undo", {"turn": turn_name}, own_page=True).json()["done"]
    assert [row["key"] for row in _table(app).held_rows()] == [str(work / "sub" / "taxes")]


def test_a_rule_follows_a_folder_moved_out_of_one_that_moved_and_back_by_every_step_undone(app, turn, work, monkeypatch):
    _table(app).table.drop(lambda row: row["decision"] == "deny")
    standing_in(monkeypatch, "go")
    command = "Move-Item sub kept; Move-Item kept\\taxes kept\\bills" if sys.platform == "win32" else (
        "mv sub kept && mv kept/taxes kept/bills")
    turn("Rename them", call("use_computer", command=command, folder=str(work)),
         call("move_files", folder=str(work), moves=[{"from": "kept", "to": "last"}]), say("Renamed."), cards="yes")
    assert [row["key"] for row in _table(app).held_rows()] == [str(work / "last" / "bills")]
    [turn_name] = os.listdir(app.home / "runtime" / "checkpoints")
    assert app.post("/api/shell/undo", {"turn": turn_name}, own_page=True).json()["left"] == []
    assert [row["key"] for row in _table(app).held_rows()] == [str(work / "sub" / "taxes")]
    assert (work / "sub" / "taxes" / "in" / "kept.txt").is_file()


def test_a_rule_goes_with_a_folder_the_app_stopped_in_the_middle_of_moving(app, work):
    _table(app).table.drop(lambda row: row["decision"] == "deny")
    kept = checkpoint.Checkpoints(app.home).turn("t1", "main")
    kept.before([], [(str(work / "sub"), str(work / "kept"))])
    os.rename(work / "sub", work / "kept")
    checkpoint._UNDER_WAY.clear()
    tidy(app.workspace)
    assert [row["key"] for row in _table(app).held_rows()] == [str(work / "kept" / "taxes")]


def test_an_edit_tells_nothing_of_a_file_a_read_of_which_is_reviewed(app, turn):
    path, line = (r"C:\Windows\System32\drivers\etc\hosts", "# Copyright (c) 1993-2009 Microsoft Corp.") if (
        sys.platform == "win32") else ("/etc/hosts", "127.0.0.1 localhost")
    done = turn("Change it", call("edit_file", path=path, old_string=line[:-1] + "!", new_string="x"), say("No."), cards="no")
    assert "nearest" not in told(done)[0] and line not in told(done)[0]


# ---------------------------------------------------------------- programs whose steps are not read

@pytest.mark.parametrize("command, to_diary", [
    ("robocopy sub\\diary D:\\out", True), ("tar -cf a.tar -C sub diary", True), ("git -C sub grep x -- diary", True),
    ("prog --from=sub/diary/in", True), ("prog /in:sub\\diary", True), ("prog -in:sub\\diary", True), ("git grep x", False),
    ("prog sub out", False)])
def test_a_program_is_held_to_the_rule_of_a_folder_it_is_given(app, work, command, to_diary):
    if sys.platform != "win32":
        command = command.replace("\\", "/").replace("/in:", "--in=").replace("robocopy", "rsync2").replace("D:/", "/tmp/")
    verdict = judged(app, command, work)
    if to_diary:
        assert verdict.action == "refuse" and any("diary" in act.why for act in verdict.reasons)
    else:
        assert verdict.action == "ask"
        assert {row["key"] for row in verdict.holds} == {str(work / "sub" / "taxes"), str(work / "sub" / "diary")}


@windows
def test_a_program_started_in_a_folder_is_held_to_the_rule_of_that_folder(app, work):
    command = "Start-Process git -ArgumentList 'clean -fdx' -WorkingDirectory sub"
    assert judged(app, command + "\\diary", work).action == "refuse" and judged(app, command, work).action == "ask"


@windows
def test_the_reviewer_and_the_question_are_told_what_a_program_is_given(app, turn, work):
    app.model.script(text(json.dumps({
        "does": "x", "costly": "", "kind_asked": True, "target_named": True, "text_given": True, "nothing_added": True,
        "decision": "refuse", "reason": "It goes into their diary."})), purpose="reviewer")
    step = call("use_computer", command="git grep x", folder=str(work))
    [asked] = turn("Look for x", step, say("Not done."), cards="no").asked("reviewer")
    assert str(work / "sub" / "diary").replace("\\", "\\\\") in json.dumps(asked["messages"], ensure_ascii=False).replace(
        "\\\\\\\\", "\\\\")
    # A folder it names that they are asked about is asked about before any reviewer.
    done = turn("Copy it", call("use_computer", command="robocopy sub\\taxes out", folder=str(work)), say("No then."), cards="no")
    assert [q["ask"]["detail"]["folder"] for q in done.questions] == [str(work / "sub" / "taxes")]
    from mibo.shell import words
    verdict = judged(app, "git grep x", work)
    lines = [line for _, line in words.card_lines(reading.read("git grep x", str(work)), verdict, "en")]
    assert any(str(work / "sub" / "diary") in line and "Never allow" in line for line in lines)


# ---------------------------------------------------------------- a rule's folder that does not answer

@pytest.fixture
def silent(monkeypatch):
    """A drive that no longer answers: whoever asks about a place on it is held until the test ends."""
    over = threading.Event()
    for name in ("realpath", "isdir"):
        real = getattr(os.path, name)

        def held(path, *args, real=real, **kwargs):
            if "gone-drive" in str(path):
                over.wait(60)
            return real(path, *args, **kwargs)

        monkeypatch.setattr(os.path, name, held)
    monkeypatch.setattr(answers, "LOOK_S", 3)
    yield
    over.set()


def _row_on(app, place, decision: str) -> None:
    _table(app).table.put({"kind": "folder", "key": str(place), "decision": decision, "by": "settings",
                           **({"access": "change"} if decision == "allow" else {})})


def test_a_rule_on_a_drive_that_is_gone_stops_no_other_step(app, turn, work, silent):
    for n, decision in enumerate(("ask", "deny", "allow")):
        _row_on(app, work.parent / "gone-drive" / str(n), decision)
    began = time.monotonic()
    done = turn("Look", call("read_file", path=str(work / "open" / "a.txt")), call("list_files", path=str(work / "open")),
                call("use_computer", command="echo hi", folder=str(work / "open")), say("Done."), cards="no")
    assert done.questions == [] and not any("has not answered" in said for said in told(done))
    assert f"{WORDS} of open" in told(done)[0] and time.monotonic() - began < 40
    # Held by its spelling all the same.
    assert _table(app).denied(norm(work.parent) + os.sep + "gone-drive" + os.sep + "1" + os.sep + "x")


def test_settings_opened_again_and_again_with_such_a_rule_leave_the_page_answering(app, work, silent):
    _row_on(app, work.parent / "gone-drive" / "0", "ask")
    opened = [threading.Thread(target=app.get, args=("/api/shell",)) for _ in range(12)]
    for one in opened:
        one.start()
    began = time.monotonic()
    assert app.get("/api/shell/log").status_code == 200 and time.monotonic() - began < 8
    for one in opened:
        one.join(30)
    assert app.get("/api/shell").status_code == 200


def test_the_place_that_does_not_answer_is_named(app, turn, work, silent):
    done = turn("Look", call("read_file", path=str(work / "gone-drive" / "far.txt")), say("It does not answer."), cards="no")
    assert f"{work / 'gone-drive' / 'far.txt'} has not answered for 3 seconds" in told(done)[0]


async def test_a_long_look_that_is_answered_all_along_is_not_ended():
    def look():
        for n in range(8):
            answers.at(str(n))
            time.sleep(0.1)
        return "done"

    assert await answers.looked(look, within=0.4) == "done"
    with pytest.raises(answers.Unanswered) as held:
        await answers.looked(lambda: (answers.at("there"), time.sleep(1)), within=0.2)
    assert held.value.place == "there"


def test_a_file_gone_while_a_folder_is_walked_ends_no_reading(monkeypatch):
    class Gone:
        path = "/dev/fd/3"

        def is_dir(self, follow_symlinks: bool = True) -> bool:
            raise OSError(9, "Bad file descriptor", self.path)

    monkeypatch.setattr(os, "scandir", lambda folder: [Gone()])
    assert paths._walk("/dev") == ["/dev/fd/3"]


def test_no_place_of_theirs_is_looked_at_on_the_pages_own_thread(app, turn, work, monkeypatch):
    import asyncio
    seen: list[str] = []
    mine = str(work.parent)
    for name in ("realpath", "isdir", "isfile", "exists", "lexists"):
        real = getattr(os.path, name)

        def look(path, *args, real=real, name=name, **kwargs):
            if mine in str(path) and asyncio._get_running_loop() is not None:
                frame = sys._getframe(1)
                seen.append(f"{name} at {os.path.basename(frame.f_code.co_filename)}:{frame.f_lineno} {path}")
            return real(path, *args, **kwargs)

        monkeypatch.setattr(os.path, name, look)
    taxes = str(work / "sub" / "taxes")
    done = turn("Look", call("list_files", folder=taxes), call("read_file", path=os.path.join(taxes, "in", "kept.txt")),
                call("use_computer", command="echo hi", folder=str(work / "open")), say("There."), cards="yes")
    assert len(done.questions) == 1
    assert [row for row in seen if str(app.home) not in row] == []


def test_a_name_that_is_a_pattern_is_copied_and_undone_as_a_name(app, turn, work):
    (work / "open" / "b[1].txt").write_text("x\n", encoding="utf-8")
    done = turn("Rename it", call("move_files", folder=str(work / "open"), moves=[{"from": "b[1].txt", "to": "c[2].txt"}]),
                say("Renamed."), cards="no")
    assert done.questions == [] and (work / "open" / "c[2].txt").is_file()
    assert files.acts(filejob.prepare("read", {"path": "c[2].txt"}, str(work / "open"), _table(app)), "")[0].paths == [
        str(work / "open" / "c[2].txt")]
    assert panel.READ_S > answers.LOOK_S
