"""A new file, an edit, a move into a place or a delete there, by a file tool, is the reviewer's first when the place
is open to reads but in no folder granted to change and not the chat's scratch folder; in a folder granted to change
it goes by rule (an overwrite by auto-edit). Reads stay open, and a folder row's Ask every time, view only or Never
allow keeps its precedence: the folder is asked for, or the step refused. A link or junction is judged by where it
leads, a copy into a folder not there yet by where it lands, and a delete the reviewer's answer cannot be read for
is asked.

The profile is a stand-in in a temp folder with no known folder granted; nothing runs and no model is called but the
one turn's stand-in."""
from __future__ import annotations

import os
import sys
from types import SimpleNamespace

import pytest
from harness.model import call, say, text

from mibo.shell import checkpoint, files, scratch
from mibo.shell import read as reading
from mibo.shell.grants import DIRS_ENV, Grants, norm
from mibo.shell.panel import Shell, _reviewable


@pytest.fixture
def places(tmp_path, monkeypatch):
    """A profile holding a folder granted to change, one granted to view only, one asked every time, one never
    allowed and an open folder nobody granted, each with a.txt in it."""
    profile = tmp_path / "profile"
    made = {name: profile / name for name in ("granted", "view", "asked", "never", "open")}
    for place in made.values():
        place.mkdir(parents=True)
        (place / "a.txt").write_text("one\n", encoding="utf-8")
    for name in ("USERPROFILE", "HOME"):
        monkeypatch.setenv(name, str(profile))
    monkeypatch.setenv(DIRS_ENV, os.pathsep)
    home = profile / "mibo"
    grants = Grants(home / "runtime" / "desktop", home)
    assert grants.add(str(made["granted"])) == "" and grants.add(str(made["view"]), read_only=True) == ""
    assert grants.set_folder(str(made["asked"]), "ask") == "" and grants.set_folder(str(made["never"]), "deny") == ""
    return SimpleNamespace(grants=grants, home=home, **made)


def judged(job: dict, places, cwd: str = ""):
    job = {"recursive": False, "copy": False, "kind": "write", **job}
    job.setdefault("folder", os.path.dirname(job.get("path") or ""))
    cwd = cwd or str(places.granted)
    read_ = reading.Reading(files.call(job), cwd, files.acts(job, cwd), [])
    return read_, reading.judge(read_, places.grants)


def how(job: dict, places) -> str:
    """How the shell's page takes the step in automatic review: "rule", "edit" (auto-edit), "review", "asked",
    "folder" or "refuse"."""
    read_, verdict = judged(job, places)
    if verdict.action in ("run", "folder", "refuse"):
        return {"run": "rule"}.get(verdict.action, verdict.action)
    if Shell._risk(verdict, read_.command, job, False) not in ("act", "recycle"):
        return "asked"
    me = SimpleNamespace(grants=places.grants)
    if Shell._passed(me, Shell._scope(me, read_, verdict, str(places.granted)), "auto"):
        return "edit"
    return "review" if _reviewable(verdict) else "asked"


def test_a_change_open_to_reads_but_in_no_folder_granted_to_change_is_the_reviewers(places):
    cases = {
        "new file": {"op": "write", "path": str(places.open / "new.txt")},
        "edit": {"op": "write", "kind": "edit", "path": str(places.open / "a.txt")},
        "new folder": {"op": "write", "path": str(places.open / "sub" / "new.txt")},
        "delete": {"op": "delete", "paths": [str(places.open / "a.txt")]},
        "move into": {"op": "move", "moves": [{"from": str(places.granted / "a.txt"), "to": str(places.open / "b.txt"),
                                               "folder": ""}]},
        "move out": {"op": "move", "moves": [{"from": str(places.open / "a.txt"), "to": str(places.granted / "b.txt"),
                                              "folder": ""}]},
        "copy over": {"op": "move", "copy": True, "moves": [{"from": str(places.granted / "a.txt"),
                                                             "to": str(places.open), "folder": ""}]},
    }
    for name, job in cases.items():
        assert how(job, places) == "review", name
        _, verdict = judged(job, places)
        assert any(a.kind == "outside" and a.write for a in verdict.reasons), name
    assert not (places.open / "new.txt").exists() and (places.open / "a.txt").read_text(encoding="utf-8") == "one\n"


def test_in_a_folder_granted_to_change_and_in_the_scratch_folder_a_change_goes_by_rule(places):
    assert how({"op": "write", "path": str(places.granted / "new.txt")}, places) == "rule"
    assert how({"op": "write", "kind": "edit", "path": str(places.granted / "a.txt")}, places) == "edit"
    # What a copy replaces is in the folder it lands in: a file copied from an open place over one of theirs.
    assert how({"op": "move", "copy": True, "moves": [{"from": str(places.open / "a.txt"), "to": str(places.granted),
                                                       "folder": ""}]}, places) == "edit"
    here = scratch.made(places.home, "c1")
    assert how({"op": "write", "path": os.path.join(here, "new.txt")}, places) == "rule"


def test_reads_stay_open_and_the_folder_rows_keep_their_precedence(places):
    for op in ("read", "list"):
        assert how({"op": op, "path": str(places.open / "a.txt") if op == "read" else str(places.open),
                    "sort": "name", "pattern": ""}, places) == "rule"
    write = {"op": "write", "path": ""}
    assert how({**write, "path": str(places.view / "new.txt")}, places) == "folder"
    assert how({**write, "path": str(places.asked / "new.txt")}, places) == "folder"
    assert how({**write, "path": str(places.never / "new.txt")}, places) == "refuse"
    grants = places.grants
    assert not grants.outside(norm(str(places.view / "new.txt")))
    assert not grants.outside(norm(str(places.asked / "new.txt")))
    assert grants.outside(norm(str(places.open / "new.txt")))
    assert grants.open(norm(str(places.open / "a.txt"))) and not grants.open(norm(str(places.open / "a.txt")), True)


def _link(target, link) -> None:
    """A junction on Windows, which needs no privilege there; a symbolic link elsewhere."""
    if sys.platform == "win32":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        os.symlink(target, link, target_is_directory=True)


def test_a_link_in_a_granted_or_the_scratch_folder_is_judged_by_where_it_leads(places):
    here = scratch.made(places.home, "c1")
    _link(places.open, places.granted / "through")
    _link(places.open, os.path.join(here, "through"))
    for base in (str(places.granted / "through"), os.path.join(here, "through")):
        assert how({"op": "write", "path": os.path.join(base, "new.txt")}, places) == "review", base
        assert how({"op": "write", "kind": "edit", "path": os.path.join(base, "a.txt")}, places) == "review", base
        assert how({"op": "delete", "paths": [os.path.join(base, "a.txt")]}, places) == "review", base


def test_a_copy_or_move_between_granted_and_outside_is_the_reviewers_and_a_large_overwrite_is_asked(places,
                                                                                                    monkeypatch):
    def move(src, dest, copy: bool = False, folder: str = "") -> dict:
        return {"op": "move", "copy": copy, "moves": [{"from": str(src), "to": str(dest), "folder": folder}]}

    new = places.open / "new"
    # Into a folder not there yet: what it makes and what lands there are outside, and nothing is replaced.
    assert how(move(places.granted / "a.txt", new / "a.txt", True, str(new)), places) == "review"
    assert how(move(places.open / "a.txt", places.granted / "new" / "a.txt", True, str(places.granted / "new")),
               places) == "rule"
    assert how(move(places.granted / "a.txt", places.open / "b.txt"), places) == "review"
    assert how(move(places.open / "a.txt", places.granted / "b.txt"), places) == "review"
    assert how(move(places.open / "a.txt", places.open / "b.txt"), places) == "review"
    # An overwrite the turn's checkpoint cannot keep stays costly, outside the granted folders too.
    monkeypatch.setattr(checkpoint, "KEEP_MAX", 3)
    assert how({"op": "write", "kind": "edit", "path": str(places.open / "a.txt")}, places) == "asked"
    assert how(move(places.granted / "a.txt", places.open, True), places) == "asked"


def test_a_whole_folder_deleted_outside_with_an_answer_that_cannot_be_read_is_asked(app, turn, tmp_path):
    old = tmp_path / "open" / "old"
    (old / "sub").mkdir(parents=True)
    for name in ("a.txt", "sub/b.txt"):
        (old / name).write_text("x", encoding="utf-8")
    app.model.script(text("I cannot tell."), text("I cannot tell."), purpose="reviewer")
    done = turn("删掉 old 文件夹", call("delete_files", paths=[str(old)]), say("没有删。"),  # copy: voice
                cards="no")
    assert len(done.cards) == 1 and len(done.asked("reviewer")) == 2
    assert (old / "a.txt").exists() and (old / "sub" / "b.txt").exists()


@pytest.mark.skipif(sys.platform != "win32", reason="read.py reads commands with Windows PowerShell's parser")
@pytest.mark.usefixtures("kept_powershells")
def test_a_command_through_a_link_or_into_a_folder_not_there_yet_is_held_to_the_same_places(places):
    _link(places.open, places.granted / "through")

    def command(line: str) -> str:
        verdict = reading.judge(reading.read(line, str(places.granted)), places.grants)
        if verdict.action != "ask":
            return {"run": "rule"}.get(verdict.action, verdict.action)
        return "review" if _reviewable(verdict) else "asked"

    assert command(f"Set-Content -Path '{places.granted / 'through' / 'new.txt'}' -Value x") == "review"
    assert command(f"Copy-Item a.txt '{places.open / 'new'}\\'") == "review"
    assert command(f"Copy-Item a.txt '{places.granted / 'new'}\\'") == "rule"
    assert command(f"Move-Item '{places.open / 'a.txt'}' b.txt") == "review"
    assert command(f"Move-Item a.txt '{places.open / 'b.txt'}'") == "review"


@pytest.mark.skipif(sys.platform != "win32", reason="read.py reads commands with Windows PowerShell's parser")
@pytest.mark.usefixtures("kept_powershells")
def test_a_command_is_held_to_the_same_places(places):
    def command(text: str) -> str:
        read_ = reading.read(text, str(places.granted))
        verdict = reading.judge(read_, places.grants)
        if verdict.action != "ask":
            return {"run": "rule"}.get(verdict.action, verdict.action)
        return "review" if _reviewable(verdict) else "asked"

    assert command(f"Set-Content -Path '{places.open / 'new.txt'}' -Value x") == "review"
    assert command(f"Copy-Item a.txt '{places.open / 'b.txt'}'") == "review"
    assert command(f"Get-Content '{places.open / 'a.txt'}'") == "rule"
    assert command("Set-Content -Path new.txt -Value x") == "rule"
    assert command(f"Set-Content -Path '{places.view / 'new.txt'}' -Value x") == "folder"
