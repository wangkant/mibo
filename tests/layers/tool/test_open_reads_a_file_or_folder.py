"""open on a file or a folder, show left out (engine/surface.py _open_file): the answer holds the place and the first
look of it, the file's lines or the folder's listing, read through the same gate as look and read_file, so no
second call is needed to see what was opened; a folder the app was not let into is asked for once, and a no leaves
the place and the refusal in one answer. The model is scripted."""
from __future__ import annotations

import re
from pathlib import Path

import pytest
from harness.folders import Profile
from harness.model import call, say

from mibo.shell import posixplaces
from mibo.shell.grants import Grants


@pytest.fixture
def folder(app, tmp_path):
    """A granted folder with a note and a list in it."""
    place = tmp_path / "work"
    place.mkdir()
    (place / "notes.txt").write_text("buy oat milk\ncall the plumber\n", encoding="utf-8")
    (place / "list.txt").write_text("one\n", encoding="utf-8")
    assert Grants(app.home / "runtime" / "desktop", app.home).add(str(place)) == ""
    return place


@pytest.fixture
def diary(tmp_path, monkeypatch):
    """A diary in a folder open to no step without their yes: tmp_path is outside every place open with no grant
    (the profile beside it, its drive Windows' own, no temporary folder open elsewhere)."""
    Profile(tmp_path / "profile", monkeypatch)
    monkeypatch.setenv("SystemDrive", tmp_path.drive)
    monkeypatch.setattr(posixplaces, "TEMPS", ())
    monkeypatch.delenv("TMPDIR", raising=False)
    monkeypatch.setattr(posixplaces, "_SYSTEM_PLACES", tuple(p for p in posixplaces._SYSTEM_PLACES if p != "/private"))
    (tmp_path / "private").mkdir()
    (tmp_path / "private" / "diary.txt").write_text("rained all day\n", encoding="utf-8")
    return tmp_path / "private" / "diary.txt"


def _opened(done) -> str:
    (one,) = done.calls()
    return done.result_of(one["id"])


def test_a_file_opened_out_of_sight_comes_back_with_its_place_and_its_lines_in_one_result(turn, folder):
    done = turn("What is in my notes?", call("open", name=str(folder / "notes.txt")), say("Oat milk and the plumber."))
    opened = _opened(done)
    line, _, first = opened.partition("\n")
    assert re.fullmatch(r".*notes\.txt is place p\d+ \(file\)\. look with place p\d+ reads it\.", line)
    assert "buy oat milk" in first and "call the plumber" in first
    assert done.cards == [] and len(done.asked()) == 2


def test_the_first_look_of_an_opened_file_is_what_a_look_at_its_place_reads(turn, folder):
    done = turn("Read my notes twice", call("open", name=str(folder / "notes.txt")), call("look", place="p1"),
                say("Read."))
    opened, looked = (done.result_of(one["id"]) for one in done.calls())
    assert opened.startswith(f"{folder / 'notes.txt'} is place p1 (file).")
    assert "buy oat milk" in looked and "buy oat milk" in opened.partition("\n")[2]


def test_a_folder_opened_out_of_sight_comes_back_with_its_place_and_its_listing(turn, folder):
    done = turn("What is in my work folder?", call("open", name=str(folder)), say("Two text files."))
    line, _, first = _opened(done).partition("\n")
    assert re.fullmatch(r".* is place p\d+ \(folder\)\. look with place p\d+ reads it\.", line)
    assert "notes.txt" in first and "list.txt" in first


def test_a_folder_the_app_was_not_let_into_is_asked_for_once_and_a_yes_gives_the_first_look(app, turn, diary):
    done = turn("Read my diary", call("open", name=str(diary)), say("It rained."))
    assert [(c["card"]["type"], Path(c["card"]["folder"]).name) for c in done.cards] == [("folder", "private")]
    opened = _opened(done)
    assert "is place p1 (file)" in opened and "rained all day" in opened


def test_a_no_to_the_folders_question_leaves_the_place_and_the_refusal_in_one_answer(app, turn, diary):
    done = turn("Read my diary", call("open", name=str(diary)), say("I left it."), cards="no")
    assert len(done.cards) == 1
    line, _, rest = _opened(done).partition("\n")
    assert "is place p1 (file)" in line and rest.strip() and "rained all day" not in rest
