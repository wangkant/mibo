"""A delete of a whole place (a drive or a folder at its top, the home folder, a granted folder or one holding it,
all a folder holds, or more files than can be counted first) is asked on a card every time, saying how many files
it takes, even with a reviewer that would pass anything, and no other yes reaches it. What the Recycle Bin refuses is
copied before it is deleted, with no question, and undo gives it back byte for byte; what cannot be copied is left where it
was and deleted for good only on a yes, asked once. An item larger than the bin holds, which Windows would delete for good, is never
handed to it, by the file tools or by Remove-Item in a command. A script given to a PowerShell of its own is read as
deleting past the bin."""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
import threading

import pytest
from harness.model import call, say, text

from mibo import asked, cardwait, guards
from mibo.shell import checkpoint
from mibo.shell import files as file_tools
from mibo.shell import read as reading
from mibo.shell import run as running
from mibo.shell.acts import Act
from mibo.shell.grants import Grants
from mibo.shell.panel import Shell, critical

PASSES = [text(json.dumps({"does": "完成这一步", "costly": "", "kind_asked": True, "target_named": True, "text_given": True, "nothing_added": True,
                           "decision": "go", "reason": "They asked for exactly this."}))] * 3
BIN_ONLY = pytest.mark.skipif(sys.platform != "win32", reason="the Recycle Bin is Windows'")
WINDOWS = pytest.mark.skipif(sys.platform != "win32", reason="read.py reads commands with Windows PowerShell's parser")


@pytest.fixture
def folder(app, tmp_path, monkeypatch):
    """A folder granted to change in, holding two notes; the Recycle Bin is a stand-in that deletes in place."""
    place = tmp_path / "files"
    place.mkdir()
    (place / "notes.txt").write_text("keep me\n", encoding="utf-8")
    (place / "more.txt").write_text("and me\n", encoding="utf-8")
    assert Grants(app.home / "runtime" / "desktop", app.home).add(str(place)) == ""

    def recycle(paths: list) -> bool:
        for path in paths:
            os.remove(path)
        return True

    monkeypatch.setattr(file_tools, "recycle", recycle)
    return place


@pytest.fixture
def no_bin(monkeypatch):
    """A Recycle Bin that looked able to take the delete beforehand and cannot when it runs: nothing is moved and
    everything is left where it was."""
    monkeypatch.setattr(file_tools, "recycle", lambda paths: False)
    monkeypatch.setattr(file_tools, "bin_keeps", lambda paths, size: True)
    monkeypatch.setattr(file_tools, "bin_room", lambda path: 0)


@pytest.fixture
def no_copy(monkeypatch):
    """No room to copy anything before it is deleted for good."""
    monkeypatch.setattr(checkpoint, "DELETED_MOST", 0)


def test_a_critical_delete_is_asked_alone_and_no_yes_reaches_it():
    assert cardwait.tier("critical") == "card" and "critical" not in cardwait.COSTLY
    assert not any(cardwait.reaches(answered, "critical") for answered in ("critical", "recycle", "act", "delete"))


def test_which_deletes_are_critical(tmp_path):
    granted = tmp_path / "work"
    (granted / "sub").mkdir(parents=True)
    for name in ("old.txt", "new.txt", "sub/a.log", "sub/b.log", "sub/c.md"):
        (granted / name).write_text("x", encoding="utf-8")
    inside = str(granted / "old.txt")
    delete = [Act("delete", "delete", "deletes it")]

    def judged(path: str, files: int = 1, unlisted: bool = False):
        verdict = reading.Verdict("ask", delete, deletes=[{"path": path, "files": files}], unlisted=unlisted)
        return critical(verdict, str(granted), [str(granted)])

    # One file inside a granted folder is not; the folder itself, one holding it and a drive's top folder are.
    assert judged(inside) is None
    assert judged(str(granted), 2) == {"files": 2, "unknown": False}
    assert judged(str(tmp_path)) is not None
    assert judged(os.path.join(os.path.abspath(os.sep), "Stuff")) is not None
    # A delete whose files could not be found first.
    assert judged(inside, unlisted=True) == {"files": 1, "unknown": True}

    # All a folder holds, by a pattern or a listing piped in; a pattern that leaves something is not.
    def by_pattern(*names: str):
        took = [{"path": str(granted / "sub" / name), "files": 1} for name in names]
        listed = Act("delete", "delete", "deletes them", wild=True, listing=[str(granted / "sub")])
        return critical(reading.Verdict("ask", [listed], deletes=took), str(tmp_path), [])

    # The lean set leaves all a folder holds to the reviewer, with its count (design 3.4).
    full = guards.now() == guards.FULL
    assert by_pattern("a.log", "b.log", "c.md") == ({"files": 3, "unknown": False} if full else None)
    assert by_pattern("a.log", "b.log") is None
    # Every file at every depth, with the folders left (Get-ChildItem -Recurse -File), is all it holds too.
    (granted / "sub" / "deep" / "empty").mkdir(parents=True)
    (granted / "sub" / "deep" / "d.log").write_text("x", encoding="utf-8")
    assert by_pattern("a.log", "b.log", "c.md") is None
    assert by_pattern("a.log", "b.log", "c.md", "deep/d.log") == ({"files": 4, "unknown": False} if full else None)
    shutil.rmtree(granted / "sub" / "deep")
    # The same files named one by one are the person's own list.
    named = reading.Verdict("ask", delete, deletes=[{"path": str(granted / "sub" / n), "files": 1}
                                                    for n in ("a.log", "b.log", "c.md")])
    assert critical(named, str(tmp_path), []) is None
    assert critical(reading.Verdict("ask", [Act("read", "list", "lists")]), str(granted), [str(granted)]) is None


def test_a_delete_whose_count_stopped_short_is_costly_as_one_past_the_bin(tmp_path):
    (tmp_path / "big").mkdir()
    verdict = reading.Verdict("ask", [Act("delete", "delete", "deletes it")],
                              deletes=[{"path": str(tmp_path / "big"), "files": 2000, "bytes": 1, "more": True}])
    assert Shell._risk(verdict, "Remove-Item big -Recurse", None, False) == "delete"


def test_the_question_says_how_many_files_and_that_the_bin_gives_them_back():
    card = {"type": "command", "command": "Remove-Item D:\\work -Recurse", "cwd": "D:\\work",
            "where": {"zh": "work", "en": "work"}, "zh": {"title": "将文件夹「work」移到回收站", "lines": []},
            "en": {"title": "Move the folder “work” to the Recycle Bin", "lines": []},
            "removing": {"files": 1200, "unknown": False}}
    zh, en = asked.question(card, "critical", "zh"), asked.question(card, "critical", "en")
    assert zh["text"].startswith("共 1200 个文件，可从回收站恢复。") and zh["act"] == "移到回收站"
    assert en["text"].startswith("1200 files. You can restore them from the Recycle Bin.")
    assert en["act"] == "Move to the Recycle Bin"
    one = asked.question({**card, "removing": {"files": 1, "unknown": False}}, "critical", "en")
    assert one["text"].startswith("1 file. You can restore it")
    # A count that cannot be found first is said so, with no word on what the bin gives back.
    unknown = asked.question({**card, "removing": {"files": 0, "unknown": True}}, "critical", "zh")
    assert unknown["text"].startswith("无法预先得知会删除多少文件。") and "恢复" not in unknown["text"]


def test_a_delete_of_a_granted_folder_is_asked_on_a_card_with_its_count_and_never_reviewed(app, turn, folder):
    app.model.script(*PASSES, purpose="reviewer")
    done = turn("Delete my files folder", call("delete_files", paths=[str(folder)], folder=str(folder.parent)),  # copy: voice
                say("I left it."), cards="no")  # copy: voice
    assert [(c["kind"], c["card"]["risk"]) for c in done.cards] == [("shell", "critical")]
    assert done.cards[0]["card"]["removing"] == {"files": 2, "unknown": False}
    assert done.asked("reviewer") == []
    assert (folder / "notes.txt").exists() and (folder / "more.txt").exists()


def test_the_reviewer_reads_how_many_files_a_delete_takes(app, turn, folder):
    app.model.script(PASSES[0], purpose="reviewer")
    done = turn("Delete notes.txt", call("delete_files", paths=["notes.txt"], folder=str(folder)), say("Done."))  # copy: voice
    assert done.cards == [] and not (folder / "notes.txt").exists()
    sent = json.dumps(done.asked("reviewer")[0], ensure_ascii=False)
    assert "to the Recycle Bin: 1 files in 0 folders" in sent


def test_what_the_bin_refuses_is_asked_on_its_own_card_and_a_no_leaves_it(app, turn, folder, no_bin, no_copy):
    app.model.script(PASSES[0], purpose="reviewer")
    delete = call("delete_files", paths=["notes.txt"], folder=str(folder))
    done = turn("Delete notes.txt", delete, say("It stays."), cards="no")  # copy: voice
    assert [(c["kind"], c["card"]["risk"], c["card"]["removes"]) for c in done.cards] == [("shell", "delete", "unbinned")]
    assert (folder / "notes.txt").read_text(encoding="utf-8") == "keep me\n"
    told = done.result_of(done.calls()[0]["id"])
    assert "said no to deleting it for good" in told and "Do not delete it another way this turn" in told


@pytest.mark.parametrize("known", [False, True], ids=["found as it runs", "known beforehand"])
@pytest.mark.parametrize("name", ["notes.txt", "old"])
def test_what_the_bin_refuses_is_copied_first_and_deleted_unasked_and_undo_gives_it_back_byte_for_byte(
        app, turn, folder, no_bin, monkeypatch, name, known):
    if known:
        monkeypatch.setattr(file_tools, "bin_keeps", lambda paths, size: False)
    (folder / "old" / "empty").mkdir(parents=True)
    (folder / "old" / "a.bin").write_bytes(b"\x00\r\n\xff")
    os.chmod(folder / "old" / "a.bin", 0o444)
    before = {path.relative_to(folder): path.is_file() and path.read_bytes() for path in folder.rglob("*")}
    app.model.script(PASSES[0], purpose="reviewer")
    done = turn(f"Delete {name}", call("delete_files", paths=[name], folder=str(folder)), say("Deleted."))  # copy: voice
    # The reviewer reads it as any delete: undo gives it back.
    assert done.cards == [] and len(done.asked("reviewer")) == 1
    assert not (folder / name).exists() and (folder / "more.txt").exists()
    assert "deleted for good after a copy was made" in done.result_of(done.calls()[0]["id"])
    row = next(step for step in done.trace if step.get("tool") == "shell")
    assert "A copy is kept for 30 days" in row["what"] or "备份保留 30 天" in row["what"]
    turned = next(step["what"] for step in done.trace if step.get("tool") == "changes")
    kept = checkpoint.Checkpoints(app.home).turn(turned)
    assert [(item["op"], os.path.basename(item["path"])) for item in kept.view()["items"]] == [("removed", name)]
    assert kept.undo() == {"done": 1, "left": []}
    assert {path.relative_to(folder): path.is_file() and path.read_bytes() for path in folder.rglob("*")} == before
    os.chmod(folder / "old" / "a.bin", 0o644)


def test_a_folder_the_bin_refuses_is_deleted_for_good_only_on_a_yes_and_undo_says_it_cannot(app, turn, folder, no_bin,
                                                                                            no_copy):
    (folder / "old").mkdir()
    (folder / "old" / "a.txt").write_text("a\n", encoding="utf-8")
    app.model.script(PASSES[0], purpose="reviewer")
    done = turn("Delete the old folder", call("delete_files", paths=["old"], folder=str(folder)), say("Deleted."))  # copy: voice
    assert [(c["card"]["risk"], c["card"]["removes"]) for c in done.cards] == [("delete", "unbinned")]
    assert not (folder / "old").exists()
    assert "cannot be put back" in done.result_of(done.calls()[0]["id"])
    name = next(step["what"] for step in done.trace if step.get("tool") == "changes")
    assert checkpoint.Checkpoints(app.home).turn(name).undo()["left"] == [str(folder / "old")]


def test_deleting_for_good_is_asked_once_on_the_card_that_says_so(app, turn, folder, no_copy, monkeypatch):
    # A volume with no bin, known beforehand, and no room for a copy: the step's own card says nothing comes back and names
    # the very paths, and no second card follows it.
    monkeypatch.setattr(file_tools, "recycle", lambda paths: False)
    monkeypatch.setattr(file_tools, "bin_keeps", lambda paths, size: False)
    monkeypatch.setattr(file_tools, "bin_room", lambda path: 0)
    app.model.script(*PASSES, purpose="reviewer")
    delete = call("delete_files", paths=["notes.txt"], folder=str(folder))
    kept = turn("Delete notes.txt", delete, say("It stays."), cards="no")  # copy: voice
    assert [(c["card"]["risk"], c["card"]["removes"]) for c in kept.cards] == [("delete", "delete")]
    assert kept.asked("reviewer") == [] and (folder / "notes.txt").exists()
    gone = turn("Delete notes.txt", delete, say("Deleted."))  # copy: voice
    assert len(gone.cards) == 1 and not (folder / "notes.txt").exists()
    assert "Deleted for good" in gone.result_of(gone.calls()[0]["id"])


@WINDOWS
def test_only_what_the_command_was_read_as_deleting_is_asked_about_and_deleted(app, turn, folder, no_copy, monkeypatch):
    # The list of what the bin refused comes from a file the command could write: a path the gate did not read as
    # deleted is dropped, and the delete runs under the command's own tier.
    named, other = str(folder / "notes.txt"), str(folder / "more.txt")
    monkeypatch.setattr(file_tools, "bin_keeps", lambda paths, size: True)
    monkeypatch.setattr(file_tools, "bin_room", lambda path: 0)
    monkeypatch.setattr(running, "run", lambda command, cwd, **more: {
        "code": 0, "out": "", "err": "", "clipped": False, "timed_out": False, "unready": False, "stopped": False, "seconds": 0.1,
        "recycled": [], "unbinned": [named, other]})
    handed = []
    monkeypatch.setattr(running, "destroy", lambda paths, tier, online, home, stop=None, progress=None: handed.append(
        (list(paths), tier)) or [])
    app.model.script(PASSES[0], purpose="reviewer")
    done = turn("Delete notes.txt", call("use_computer", command="Remove-Item notes.txt", folder=str(folder)),  # copy: voice
                say("Deleted."))  # copy: voice
    assert [(c["card"]["risk"], c["card"]["count"]) for c in done.cards] == [("delete", 1)]
    assert handed == [([named], "change")]


def test_what_is_only_in_use_is_left_with_no_question(app, turn, folder, monkeypatch):
    # The bin could take it, yet Windows did not move it (a file in use): Windows asks nothing then, and neither does
    # the app.
    monkeypatch.setattr(file_tools, "recycle", lambda paths: False)
    monkeypatch.setattr(file_tools, "bin_refuses", lambda path: False)
    app.model.script(PASSES[0], purpose="reviewer")
    done = turn("Delete notes.txt", call("delete_files", paths=["notes.txt"], folder=str(folder)), say("It stays."))  # copy: voice
    assert done.cards == [] and (folder / "notes.txt").exists()
    assert "Not moved, and still there" in done.result_of(done.calls()[0]["id"])


@BIN_ONLY
def test_a_path_that_only_claims_the_bin_refused_it_is_not_asked_about(tmp_path):
    # What a command wrote into the list itself: this process measures each path against its bin again.
    (tmp_path / "mine.txt").write_text("x", encoding="utf-8")
    assert asyncio.run(Shell._past_bin(None, [str(tmp_path / "mine.txt")], "main", "t", None, {})) is None
    assert (tmp_path / "mine.txt").exists()


@WINDOWS
def test_a_delete_that_cannot_be_counted_stays_critical_beside_a_script_written_and_run(app, turn, folder):
    (folder / "sub").mkdir()
    (folder / "sub" / "a.log").write_text("a", encoding="utf-8")
    (folder / "which.txt").write_text("sub", encoding="utf-8")
    command = "Set-Content t.ps1 'Write-Output 1'; & .\\t.ps1; Remove-Item (Get-Content which.txt) -Recurse"
    app.model.script(*PASSES, purpose="reviewer")
    done = turn("Run t.ps1 and delete sub", call("use_computer", command=command, folder=str(folder)),  # copy: voice
                say("I left it."), cards="no")  # copy: voice
    assert [(c["kind"], c["card"]["risk"]) for c in done.cards] == [("shell", "critical")]
    assert done.asked("reviewer") == [] and (folder / "sub" / "a.log").exists()


@WINDOWS
def test_a_script_given_to_a_powershell_of_its_own_is_read_as_deleting_past_the_bin(app, turn, folder):
    (folder / "clean.ps1").write_text("Remove-Item notes.txt\n", encoding="utf-8")
    run = call("use_computer", command="powershell -NoProfile -File clean.ps1", folder=str(folder))
    done = turn("Run clean.ps1", run, say("It was not run."))  # copy: voice
    assert done.cards == [] and (folder / "notes.txt").exists()
    assert "deletes for good, past the Recycle Bin" in done.result_of(done.calls()[0]["id"])


@WINDOWS
def test_a_script_written_and_run_in_a_shell_of_its_own_in_one_step_is_not_run(app, turn, folder):
    # What a shell of its own would run is read from its file; a file the same command writes cannot be.
    command = "Set-Content clean.ps1 'Remove-Item notes.txt'; powershell -NoProfile -File clean.ps1"
    done = turn("Clean up", call("use_computer", command=command, folder=str(folder)), say("It was not run."))  # copy: voice
    assert done.cards == [] and (folder / "notes.txt").exists() and not (folder / "clean.ps1").exists()
    assert "cannot be read first" in done.result_of(done.calls()[0]["id"])


@WINDOWS
@pytest.mark.parametrize("command", ["cmd /c clean.bat", ".\\clean.bat"])
def test_a_batch_file_that_deletes_is_read_as_deleting_past_the_bin(app, turn, folder, command):
    (folder / "clean.bat").write_text("@echo off\r\nrem del nothing here\r\nif exist notes.txt del /q notes.txt\r\n",
                                      encoding="utf-8")
    done = turn("Run clean.bat", call("use_computer", command=command, folder=str(folder)), say("It was not run."))  # copy: voice
    assert done.cards == [] and (folder / "notes.txt").exists()
    assert "deletes for good, past the Recycle Bin" in done.result_of(done.calls()[0]["id"])


@BIN_ONLY
def test_an_item_larger_than_the_bin_holds_is_left_where_it_is(tmp_path, monkeypatch):
    (tmp_path / "big.bin").write_bytes(b"x" * 100)
    (tmp_path / "d").mkdir()
    (tmp_path / "d" / "a.bin").write_bytes(b"y" * 100)
    monkeypatch.setattr(file_tools, "bin_room", lambda path: 99)
    assert file_tools.recycle([str(tmp_path / "big.bin"), str(tmp_path / "d")]) is False
    assert (tmp_path / "big.bin").exists() and (tmp_path / "d" / "a.bin").exists()


@BIN_ONLY
def test_remove_item_in_a_command_measures_the_bin_as_the_file_tools_do(tmp_path):
    (tmp_path / "small.bin").write_bytes(b"x" * 100)
    (tmp_path / "d").mkdir()
    (tmp_path / "d" / "a.bin").write_bytes(b"y" * 50)
    asked_of = [str(tmp_path), str(tmp_path / "small.bin"), str(tmp_path / "d")]
    script = running.BIN + "\n" + "\n".join(f"[Mibo.Room]::Of('{p}')" for p in asked_of) + "\n" + "\n".join(
        f"[Mibo.Room]::Larger('{p}', {n})" for p in asked_of[1:] for n in (49, 50, 99, 100))
    out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", "-"], input=script, text=True,
                         capture_output=True, creationflags=0x08000000, timeout=120)
    assert out.stderr == ""
    rooms, larger = out.stdout.split()[:3], out.stdout.split()[3:]
    assert [int(r) for r in rooms] == [file_tools.bin_room(p) for p in asked_of]
    assert larger == [str(file_tools._larger(p, n)) for p in asked_of[1:] for n in (49, 50, 99, 100)]


CLASSED = [
    # (the folder under the granted one the command runs in, the command, files it is listed as taking or None for a
    # count that cannot be found first, whether it is asked every time)
    ("", r"Remove-Item a.txt", 1, False),
    ("", r"Remove-Item * -Recurse", 9, True),
    ("", r"Remove-Item ?* -Recurse", 9, True),
    ("", r"Remove-Item . -Recurse", 9, True),
    ("", r"Remove-Item .\sub\*.*", 3, True),
    ("", r"Remove-Item .\sub\*.log", 1, False),
    ("", r"Remove-Item .\sub -Recurse", 3, False),
    ("", r"Get-ChildItem .\sub | Remove-Item", 3, True),
    ("", r"Get-ChildItem .\sub\*.log | Remove-Item", 1, False),
    ("", r"Get-ChildItem *.txt -Recurse | Remove-Item", 3, False),
    # Every file at every depth, the folders left empty.
    ("", r"Get-ChildItem -Recurse -File | Remove-Item", 9, True),
    # A listing that matches nothing takes nothing; one a filter narrows is listed by all it could take.
    ("", r"Get-ChildItem *.tmp | Remove-Item", 0, False),
    ("", r"Get-ChildItem -Recurse -Filter *.tmp | Remove-Item", 0, False),
    ("", r"Get-ChildItem -Recurse -Filter *.pyc | Remove-Item", 1, False),
    ("", r"Get-ChildItem -Recurse | Where-Object { $_.Length -gt 0 } | Remove-Item", 9, True),
    # One that keeps the folders with nothing in them takes no file.
    ("", r"Get-ChildItem -Recurse -Directory | Where-Object { (Get-ChildItem $_.FullName -Force).Count -eq 0 } | Remove-Item", 0, False),
    ("", r"gci -Directory | ? { -not (gci $_ -Recurse -File) } | ri -Recurse", 0, False),
    ("", r"Get-ChildItem -Recurse | Where-Object { (Get-ChildItem $_.FullName).Count -eq 1 } | Remove-Item", 9, True),
    ("", r"Remove-Item .\sub\* -Include *.log", 3, True),
    # A listing's items are names as written: a [ in one is no pattern.
    ("", r"Get-ChildItem .\show | Remove-Item", 2, True),
    # Handed on to a stage that binds it as a pattern, such a name is not known first.
    ("", r"Get-ChildItem .\show | Get-Item | Remove-Item", None, True),
    ("", r"Resolve-Path '.\show\*1080*' | Remove-Item", None, True),
    # A wildcard earlier in the path still empties the folder it matches; one that picks a name in each does not.
    ("", r"Remove-Item .\su?\*", 3, True),
    ("", r"Remove-Item .\*\a.txt", 1, False),
    ("", r"Get-ChildItem .\sub | Remove-Item -Exclude *.log", 3, True),
    # Targets computed as it runs, bare names a listing hands on, and a block that deletes: not counted first.
    ("", r"Remove-Item (Get-Content a.txt) -Recurse", None, True),
    ("", r"Get-ChildItem .\sub -Name | Remove-Item -Recurse", None, True),
    # A place put together of known parts is that place.
    ("", r"Remove-Item (Join-Path . sub) -Recurse", 3, False),
    ("", r"Get-ChildItem .\sub | ForEach-Object { Remove-Item $_.FullName }", None, True),
    # Files named one by one are the person's own list, even when they are all the folder holds.
    ("sub", r"Remove-Item a.txt, b.log, c.md", 3, False),
    ("", r"Get-Item .\sub\a.txt, .\sub\b.log, .\sub\c.md | Remove-Item", 3, False),
    # A name given as itself counts as itself.
    ("", r"Remove-Item -LiteralPath '.\show\ep [1080p] 01.mkv'", 1, False),
]


@WINDOWS
def test_how_commands_that_delete_are_classed(tmp_path):
    granted, home = tmp_path / "g", tmp_path / "home"
    for name in ("a.txt", "b.txt", "sub/a.txt", "sub/b.log", "sub/c.md", "show/ep [1080p] 01.mkv",
                 "show/ep [1080p] 02.mkv", "pkg/mod.py", "pkg/__pycache__/mod.pyc"):
        (granted / name).parent.mkdir(parents=True, exist_ok=True)
        (granted / name).write_text("x", encoding="utf-8")
    (granted / "none").mkdir()
    grants = Grants(home / "runtime" / "desktop", home)
    assert grants.add(str(granted)) == ""
    got = []
    for where, command, _, _ in CLASSED:
        cwd = str(granted / where)
        verdict = reading.judge(reading.read(command, cwd), grants)
        took = critical(verdict, cwd, grants.folders())
        got.append((where, command, None if verdict.unlisted else sum(d["files"] for d in verdict.deletes),
                    took is not None))
    assert got == CLASSED


def test_a_file_that_went_with_its_folder_is_not_called_deleted_for_good(app, turn, folder, monkeypatch):
    (folder / "old").mkdir()
    (folder / "old" / "a.txt").write_text("a\n", encoding="utf-8")

    def recycle(paths: list) -> bool:
        # The folder goes whole; the file named beside it is then no longer there to move.
        shutil.rmtree(folder / "old")
        return False

    monkeypatch.setattr(file_tools, "recycle", recycle)
    monkeypatch.setattr(checkpoint, "in_bin", lambda path, since=0.0: path if path.endswith("old") else None)
    app.model.script(PASSES[0], purpose="reviewer")
    done = turn("Delete the old folder", call("delete_files", paths=["old", "old/a.txt"], folder=str(folder)),  # copy: voice
                say("Deleted."))  # copy: voice
    told = done.result_of(done.calls()[0]["id"])
    assert done.cards == [] and "Moved to the Recycle Bin" in told and "for good" not in told


def test_a_stop_before_the_delete_for_good_leaves_everything(tmp_path, monkeypatch):
    # They stopped the turn while the command ran: no question comes after it and nothing is deleted.
    (tmp_path / "mine.txt").write_text("x", encoding="utf-8")
    monkeypatch.setattr(file_tools, "bin_room", lambda path: 0)

    class Stopped:
        _copies = staticmethod(lambda kept, paths: [])

        def turn_on(self, conversation):
            return False

        async def ask(self, card, conversation, risk):
            return None

    past = asyncio.run(Shell._past_bin(Stopped(), [str(tmp_path / "mine.txt")], "main", "t", None, {}))
    assert past["answer"] is None and past["destroyed"] == [] and (tmp_path / "mine.txt").exists()


@BIN_ONLY
def test_a_delete_for_good_of_what_a_command_named_runs_under_the_commands_own_limits(tmp_path):
    # A junction is removed as itself; what it points to stays.
    work, outside = tmp_path / "work", tmp_path / "outside"
    (work / "old").mkdir(parents=True)
    outside.mkdir()
    (outside / "keep.txt").write_text("kept\n", encoding="utf-8")
    (work / "old" / "deep").mkdir()
    (work / "old" / "a.txt").write_text("a\n", encoding="utf-8")
    (work / "old" / "deep" / "fixed.txt").write_text("b\n", encoding="utf-8")
    os.chmod(work / "old" / "deep" / "fixed.txt", 0o444)
    (work / "one.txt").write_text("1\n", encoding="utf-8")
    subprocess.run(["cmd", "/c", "mklink", "/J", str(work / "old" / "link"), str(outside)], capture_output=True,
                   creationflags=0x08000000, check=True)
    # A folder Explorer marked read-only, and a name with the quotes PowerShell also reads as quotes: the name is
    # data, so the folder it seems to name beside it stays.
    (work / "old" / "styled").mkdir()
    subprocess.run(["attrib", "+r", str(work / "old" / "styled")], capture_output=True, creationflags=0x08000000,
                   check=True)
    quoted = work / "x\u2019,\u2019Documents\u2019,\u2019y"
    quoted.mkdir()
    (work / "Documents").mkdir()
    (work / "Documents" / "thesis.txt").write_text("mine\n", encoding="utf-8")
    left = running.destroy([str(work / "old"), str(work / "one.txt"), str(quoted)], "change", False, None)
    assert left == [] and not (work / "old").exists() and not (work / "one.txt").exists() and not quoted.exists()
    assert (outside / "keep.txt").read_text(encoding="utf-8") == "kept\n"
    assert (work / "Documents" / "thesis.txt").read_text(encoding="utf-8") == "mine\n"
    # A stop already set ends it before it deletes.
    (work / "three.txt").write_text("3\n", encoding="utf-8")
    stopped = threading.Event()
    stopped.set()
    assert running.destroy([str(work / "three.txt")], "change", False, None, stopped) == [str(work / "three.txt")]
    # Under a tier that only reads, Windows refuses it and everything stays.
    (work / "two.txt").write_text("2\n", encoding="utf-8")
    assert running.destroy([str(work / "two.txt")], "read", False, None) == [str(work / "two.txt")]


def test_a_file_tools_delete_for_good_takes_a_link_as_itself_and_stops_with_the_turn(tmp_path):
    work, outside = tmp_path / "work", tmp_path / "outside"
    (work / "old" / "deep").mkdir(parents=True)
    outside.mkdir()
    (outside / "keep.txt").write_text("kept\n", encoding="utf-8")
    (work / "old" / "deep" / "fixed.txt").write_text("b\n", encoding="utf-8")
    os.chmod(work / "old" / "deep" / "fixed.txt", 0o444)
    if sys.platform == "win32":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(work / "old" / "link"), str(outside)], capture_output=True,
                       creationflags=0x08000000, check=True)
    else:
        os.symlink(outside, work / "old" / "link")
    stopped = threading.Event()
    stopped.set()
    file_tools.destroy([str(work / "old")], stopped)
    assert (work / "old" / "deep" / "fixed.txt").exists()
    # A path already gone is passed over; the rest still goes.
    file_tools.destroy([str(work / "none.txt"), str(work / "old")])
    assert not (work / "old").exists() and (outside / "keep.txt").read_text(encoding="utf-8") == "kept\n"
