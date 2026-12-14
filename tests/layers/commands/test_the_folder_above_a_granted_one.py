"""A step in the folder above one the person granted: the first time it is pointed back to the granted folder with
no question, as a badly built path would be, and so is every call written beside it; named again in a later round of
the same turn, the folder above is what the task needs, and the person is asked for it (panel.judged). Before, it
could never be asked for, and a task whose files were there stopped. A path plainly in the folder above, which no
granted folder could hold, is asked for at once: pointing it back cost a round and led the model to the wrong place."""
from __future__ import annotations

import pytest
from harness.folders import Profile
from harness.model import call, say

from mibo.shell import posixplaces
from mibo.shell.grants import Grants


@pytest.fixture
def closed(tmp_path, monkeypatch):
    """tmp_path outside every place open with no grant: the profile beside it, its drive Windows' own, no temporary
    folder open elsewhere, and on a Mac not counted as inside /private."""
    Profile(tmp_path / "profile", monkeypatch)
    monkeypatch.setenv("SystemDrive", tmp_path.drive)
    monkeypatch.setattr(posixplaces, "TEMPS", ())
    monkeypatch.delenv("TMPDIR", raising=False)
    monkeypatch.setattr(posixplaces, "_SYSTEM_PLACES", tuple(p for p in posixplaces._SYSTEM_PLACES if p != "/private"))


@pytest.fixture
def place(app, tmp_path, closed):
    folder = tmp_path / "work"
    (folder / "docs").mkdir(parents=True)
    # The folder above is open to no step without their yes; docs they granted.
    assert Grants(app.home / "runtime" / "desktop", app.home).add(str(folder / "docs")) == ""
    return folder


def test_the_folder_above_a_granted_one_is_pointed_back_once_and_then_asked_for(app, turn, place):
    def listed():
        return call("list_files", folder=str(place))

    done = turn("What is in work?", [listed(), listed()], listed(), say("docs."), cards="yes")
    first, beside, again = (done.result_of(c["id"]) for c in done.calls())
    # Both calls of the first round are pointed back alike, with no question.
    for said in (first, beside):
        assert "holds the ones they granted" in said and str(place / "docs") in said, said
    # One question, for the folder above, in the next round; then it is listed.
    assert [c["card"]["type"] for c in done.cards] == ["folder"]
    assert again.startswith("list_files (working folder") and "docs" in again, again


def test_a_file_named_plainly_in_the_folder_above_is_asked_for_at_once(app, turn, place):
    def write(name):
        return call("write_file", path=str(place / name), content="x\n")

    done = turn("Write out.json and reply.md in work", [write("out.json"), write("reply.md")], say("Written."),
                cards="yes")
    first, second = (done.result_of(c["id"]) for c in done.calls())
    assert [c["card"]["type"] for c in done.cards] == ["folder"]
    for said in (first, second):
        assert said.startswith("write_file (working folder") and "holds the ones they granted" not in said, said
    assert (place / "out.json").read_text(encoding="utf-8") == (place / "reply.md").read_text(encoding="utf-8") == "x\n"


def test_a_file_in_the_folder_above_that_is_not_there_is_pointed_back(app, turn, place):
    done = turn("Read notes.txt in work", call("read_file", path=str(place / "notes.txt")), say("Not there."),
                cards="yes")
    assert "holds the ones they granted" in done.result_of(done.calls()[0]["id"]) and done.cards == []
