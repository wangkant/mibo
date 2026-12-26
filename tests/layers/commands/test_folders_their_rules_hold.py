"""A folder of the person's Never allow or Ask every time row holds from the folder above too, on every system: a search and
a listing pass it over and say so with no question, nothing takes it along unasked, and a file that may not be read is not
opened before the gate has answered. A place that does not answer ends the step that names it, and never the page."""
from __future__ import annotations

import os
import sys
import threading
import time

import pytest
from harness.folders import granted
from harness.model import call, say

from mibo.shell import answers, filejob, files, panel
from mibo.shell import read as reading
from mibo.shell.grants import Grants, norm

pytestmark = pytest.mark.usefixtures("kept_powershells")
WORDS = "SECRETX"
windows = pytest.mark.skipif(sys.platform != "win32", reason="PowerShell's own reader")


def _table(app) -> Grants:
    return Grants(app.workspace.desktop, app.home)


@pytest.fixture
def work(app, tmp_path):
    """A granted folder with an open folder in it, one asked about every time and one never allowed, further down."""
    place = tmp_path / "work"
    for name in ("open", "sub/taxes", "sub/diary"):
        (place / name / "in").mkdir(parents=True)
        (place / name / "in" / "kept.txt").write_text(f"{WORDS} of {name}\n", encoding="utf-8")
    granted(app, place)
    assert _table(app).set_folder(str(place / "sub" / "taxes"), "ask") == ""
    assert _table(app).set_folder(str(place / "sub" / "diary"), "deny") == ""
    return place


def told(done) -> list[str]:
    """What the model was told of each tool call, in order."""
    return [done.result_of(made["id"]) for made in done.calls()]


def test_a_search_passes_over_what_a_rule_holds_and_says_so_with_no_question(app, turn, work):
    done = turn("Look for it", call("search_files", path=str(work), text=WORDS), say("In one."), cards="no")
    [found] = told(done)
    assert done.questions == [] and f"{WORDS} of open" in found
    assert f"{WORDS} of sub" not in found and "kept.txt" not in found.replace(os.path.join("open", "in", "kept.txt"), "")
    [line] = [line for line in found.split("\n") if line.startswith("[not looked into")]
    assert f"{work / 'sub' / 'diary'} (never allowed)" in line and str(work / "sub" / "taxes") in line


def test_an_answer_with_a_folder_left_out_is_not_that_nothing_holds_it(app, work):
    table = _table(app)
    out = filejob.perform(filejob.prepare("search", {"path": str(work), "text": "nowhere"}, str(work), table), table, app.home)
    assert "0 files hold it" in out and not files.nothing(out)
    # A search beside them says nothing of them.
    out = filejob.perform(filejob.prepare("search", {"path": str(work / "open"), "text": "nowhere"}, str(work), table), table,
                          app.home)
    assert files.nothing(out)


def test_a_yes_to_the_folder_lets_the_search_in_and_later_ones_of_the_turn_from_above(app, turn, work):
    taxes = str(work / "sub" / "taxes")
    done = turn("Look in my taxes too", call("search_files", path=taxes, text=WORDS),
                call("search_files", path=str(work), text=WORDS), say("There."), cards="yes")
    itself, above = told(done)
    assert len(done.questions) == 1 and f"{WORDS} of sub/taxes" in itself and f"{WORDS} of sub/taxes" in above
    assert done.questions[0]["ask"]["detail"]["folder"] == taxes and _table(app).read_only() == set()
    assert f"{WORDS} of sub/diary" not in above and "diary (never allowed)" in above and "asked every time" not in above


@pytest.mark.parametrize("args", [{}, {"recursive": True}, {"pattern": "*.txt", "recursive": True}])
def test_a_listing_names_the_folder_and_nothing_in_it(app, work, args):
    table = _table(app)
    out = filejob.perform(filejob.prepare("list", {"path": str(work / "sub"), **args}, str(work), table), table, app.home)
    assert "kept.txt" not in out and "1 files" not in out and "diary (never allowed)" in out
    assert ("diary  [folder, not looked into]" in out) is ("pattern" not in args)


def test_a_badly_named_file_is_not_looked_for_in_there(app, work):
    (work / "sub" / "diary" / "only.txt").write_text("x\n", encoding="utf-8")
    assert filejob._found("work only.txt", _table(app)) == "" and filejob._found("open in kept.txt", _table(app))


@pytest.mark.parametrize("name, args", [
    ("move_files", {"moves": [{"from": "sub", "to": "copy"}], "copy": True}),
    ("move_files", {"moves": [{"from": "sub", "to": "other"}]}),
    ("move_files", {"moves": [{"from": "sub", "to": "open/"}]}),
    ("delete_files", {"paths": ["sub"]})])
def test_nothing_takes_a_folder_never_allowed_along_and_one_asked_about_is_asked(app, turn, work, monkeypatch, name, args):
    monkeypatch.setattr(files, "recycle", lambda paths: pytest.fail("nothing goes to the bin here"))
    before = sorted(str(p) for p in work.rglob("*"))
    done = turn("Do it", call(name, folder=str(work), **args), say("That one stays."), cards="yes")
    assert done.questions == [] and str(work / "sub" / "diary") in told(done)[0]
    assert sorted(str(p) for p in work.rglob("*")) == before
    _table(app).table.drop(lambda row: row["decision"] == "deny")
    done = turn("Do it now", call(name, folder=str(work), **args), say("They said no."), cards="no")
    [asked] = done.questions
    assert asked["ask"]["detail"]["folder"] == str(work / "sub" / "taxes") and sorted(str(p) for p in work.rglob("*")) == before


def test_a_copy_they_said_yes_to_is_whole(app, turn, work):
    _table(app).table.drop(lambda row: row["decision"] == "deny")
    done = turn("Copy it", call("move_files", folder=str(work), moves=[{"from": "sub", "to": "copy"}], copy=True),
                say("Copied."), cards="yes")
    assert len(done.questions) == 1 and (work / "copy" / "taxes" / "in" / "kept.txt").is_file()


def test_a_folder_that_is_gone_holds_nothing_back(app, work):
    os.rename(work / "sub" / "diary", work / "elsewhere")
    assert [row["decision"] for row in _table(app).rows_inside(norm(work))] == ["ask"]


@pytest.mark.parametrize("name", ["sub/diary/in/kept.txt", ".env"])
def test_an_edit_that_does_not_match_tells_nothing_of_a_file_never_read(app, turn, work, name):
    (work / ".env").write_text(f"API_KEY={WORDS}\n", encoding="utf-8")
    done = turn("Change it", call("edit_file", path=str(work / name), old_string=f"{WORDS} of", new_string="x"),
                call("edit_file", path=str(work / name), old_string=f"API_KEY={WORDS[:-1]}Y", new_string="x"),
                say("Not that one."), cards="yes")
    assert done.questions == [] and not any("nearest" in said or "not found" in said for said in told(done))


def test_an_edit_in_a_folder_asked_about_is_asked_once_and_before_the_file_is_opened(app, turn, work, monkeypatch):
    kept, opened = work / "sub" / "taxes" / "in" / "kept.txt", []
    real = files.read_for_change
    monkeypatch.setattr(files, "read_for_change", lambda path: opened.append(path) or real(path))
    change = {"path": str(kept), "old_string": WORDS, "new_string": "changed"}
    assert turn("Change it", call("edit_file", **change), say("Not then."), cards="no").questions and opened == []
    # The full set wants it read first, which the same yes covers.
    done = turn("Do change it", call("edit_file", **change), call("read_file", path=str(kept)), call("edit_file", **change),
                say("Changed."), cards="yes")
    assert len(done.questions) == 1 and kept.read_text(encoding="utf-8").startswith("changed of")


@windows
@pytest.mark.parametrize("command, held", [
    ("Select-String {words} '{work}\\sub\\*\\in\\*.txt'", True), ("Get-Content '{work}\\s*\\d*\\in\\kept.txt'", True),
    ("findstr /s {words} '{work}\\*.txt'", True), ("Copy-Item '{work}\\sub' '{work}\\copy' -Recurse", True),
    ("Copy-Item '{work}\\s*' '{work}\\copy' -Recurse", True), ("Compress-Archive '{work}\\sub' '{work}\\sub.zip'", True),
    ("Rename-Item '{work}\\sub' other", True), ("Remove-Item '{work}\\sub' -Recurse", True),
    ("[IO.Directory]::Move('{work}\\sub','{work}\\x')", True), ("Set-Location '{work}'; tree /f", True),
    ("Set-Location '{work}\\open'; tree /f", False),
    ("Select-String {words} '{work}\\open\\in\\*.txt'", False), ("Copy-Item '{work}\\o*' '{work}\\copy' -Recurse", False),
    ("Get-Content '{work}\\sub\\*.txt'", False), ("Get-ChildItem '{work}'", False)])
def test_a_powershell_command_from_above_is_held_too(app, work, command, held):
    table = _table(app)

    def verdict():
        return reading.judge(reading.read(command.format(work=work, words=WORDS), str(work)), table)

    assert (verdict().action == "refuse") is held
    table.table.drop(lambda row: row["decision"] == "deny")
    asked = verdict()
    # The question of the folder itself, which no reviewer answers for them; a search does without it.
    said = "elsewhere" if command.startswith(("Select-String", "findstr", "Set-Location")) else "folder"
    assert (asked.action == said) is (held and "\\d*" not in command)
    assert asked.action != "folder" or norm(asked.folder) == norm(work / "sub" / "taxes")


@pytest.mark.skipif(sys.platform == "win32", reason="bash's own reader")
@pytest.mark.parametrize("command, held", [
    ("grep -r SECRETX .", True), ("mv sub other", True), ("cp -r sub copy", True), ("cp -r s* copy", True), ("rm -r sub", True),
    ("cp -r o* copy", False), ("ls sub", False)])
def test_a_bash_command_from_above_is_held_too(app, work, command, held):
    verdict = reading.judge(reading.read(command, str(work)), _table(app))
    assert (verdict.action == "refuse") is held


# ---------------------------------------------------------------- a place that does not answer

@pytest.fixture
def gone(monkeypatch):
    """A folder on a network drive that no longer answers: whoever asks about it is held until the test ends."""
    over, real = threading.Event(), os.path.realpath

    def held(path, **kwargs):
        if "gone-drive" in str(path):
            over.wait(40)
        return real(path, **kwargs)

    monkeypatch.setattr(os.path, "realpath", held)
    monkeypatch.setattr(answers, "LOOK_S", 3)
    yield "gone-drive"
    over.set()


@pytest.mark.parametrize("step", ["read_file", "list_files", "command"])
def test_a_folder_that_does_not_answer_ends_its_own_step_and_the_page_goes_on(app, turn, work, gone, step):
    place, waited, over = str(work / gone), [], threading.Event()

    def page():
        while not over.wait(0.1):
            began = time.monotonic()
            app.get("/api/shell/log")
            waited.append(time.monotonic() - began)

    asking = threading.Thread(target=page)
    asking.start()
    first = call("use_computer", command="echo hello", folder=place) if step == "command" else call(
        step, path="a.txt", folder=place)
    try:
        done = turn("Look there", first, call("read_file", path=str(work / "open" / "in" / "kept.txt")),
                    say("That folder does not answer."), cards="no")
    finally:
        over.set()
        asking.join()
    silent, read = told(done)
    assert done.questions == [] and "has not answered" in silent and f"{WORDS} of open" in read
    assert max(waited) < 10, f"the page waited {max(waited):.1f} s"


def test_a_read_that_is_held_midway_ends_too(app, turn, work, monkeypatch):
    over, real = threading.Event(), files.listing
    monkeypatch.setattr(panel, "READ_S", 2)
    monkeypatch.setattr(files, "listing", lambda path, *args, **more: (
        over.wait(40) if path.endswith("sub") else None, real(path, *args, **more))[1])
    try:
        done = turn("Look there", call("list_files", path=str(work / "sub")), call("list_files", path=str(work / "open")),
                    say("One does not answer."), cards="no")
    finally:
        over.set()
    silent, listed = told(done)
    assert "has not answered" in silent and "in  [folder, 1 files]" in listed
