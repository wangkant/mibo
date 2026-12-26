"""PowerShell's own commands on the app's Remove-Item: a delete told not to ask, and an archive unpacked over a file that is
there, do their work, and Undo gives back the file as it was and takes out a folder made for what was unpacked. A command that
ended with errors is not said to be done. (2026-12-24: both failed, the step reading "Extracted" and "Moved to the Recycle
Bin", and an empty folder was left behind an undo that reported everything restored.)"""
from __future__ import annotations

import json
import re
import sys

import pytest
from harness.folders import granted
from harness.model import call, say, text

from mibo.shell import tool

pytestmark = [pytest.mark.usefixtures("kept_powershells"),
              pytest.mark.skipif(sys.platform != "win32", reason="runs Windows PowerShell")]
GO = text(json.dumps({"does": "the step", "costly": "", **dict.fromkeys(
    ("kind_asked", "target_named", "text_given", "nothing_added"), True), "decision": "go", "reason": "stand-in"}))
ZIP = "Compress-Archive -Path sub\\* -DestinationPath sub.zip"


@pytest.fixture
def place(app, tmp_path):
    folder = tmp_path / "work"
    (folder / "sub").mkdir(parents=True)
    (folder / "old.txt").write_text("old", encoding="utf-8")
    (folder / "sub" / "a.txt").write_text("new a", encoding="utf-8")
    (folder / "sub" / "b.txt").write_text("new b", encoding="utf-8")
    return granted(app, folder)


def run(app, turn, place, command: str):
    app.model.script(GO, GO, purpose="reviewer")
    return turn("Do it", call("use_computer", command=command, folder=str(place), seconds=120), say("Done."))


def undone(app, done) -> dict:
    turned = [row["what"] for row in done.trace if row["tool"] == "changes"][-1]
    return app.post("/api/shell/undo", {"turn": turned}, own_page=True).json()


def test_a_delete_told_not_to_ask_goes_to_the_bin(app, turn, place):
    done = run(app, turn, place, "Remove-Item old.txt -Confirm:$false")
    told = done.result_of(done.calls()[0]["id"])
    assert "Errors:" not in told and not (place / "old.txt").exists(), told
    assert undone(app, done)["left"] == [] and (place / "old.txt").read_text(encoding="utf-8") == "old"


def test_an_archive_unpacked_over_a_file_there_replaces_it_and_undo_gives_it_back(app, turn, place):
    run(app, turn, place, ZIP)
    (place / "out").mkdir()
    (place / "out" / "a.txt").write_text("mine", encoding="utf-8")
    done = run(app, turn, place, "Expand-Archive -Path sub.zip -DestinationPath out -Force")
    told = done.result_of(done.calls()[0]["id"])
    assert (place / "out" / "a.txt").read_text(encoding="utf-8") == "new a", told
    assert undone(app, done)["left"] == []
    assert (place / "out" / "a.txt").read_text(encoding="utf-8") == "mine" and not (place / "out" / "b.txt").exists()


def test_undo_takes_out_the_folder_an_archive_was_unpacked_into(app, turn, place):
    run(app, turn, place, ZIP)
    done = run(app, turn, place, "Expand-Archive -Path sub.zip -DestinationPath new -Force")
    assert (place / "new" / "a.txt").exists()
    assert undone(app, done)["left"] == [] and not (place / "new").exists()


def test_a_command_that_met_an_error_is_not_said_to_be_done(app, turn, place):
    done = run(app, turn, place, "Copy-Item old.txt copy.txt; Remove-Item missing.txt")
    told = done.result_of(done.calls()[0]["id"])
    assert "Errors:" in told and "as the app read it: Finished with errors: " in told


def test_the_line_the_tool_gives_for_many_files_renames_each_once(app, turn, place):
    """(2026-12-24: the listing was still going as the first files got their names, and met them again: trip_trip_1.jpg.)"""
    line = re.search(r"`([^`]*Get-ChildItem[^`]*)`", tool.TOOL["function"]["description"])[1]
    names = [f"IMG_{n:04}.jpg" for n in range(1500)]
    for name in names:
        (place / name).write_bytes(b"x")
    run(app, turn, place, line)
    assert sorted(p.name for p in place.glob("*.jpg")) == [f"trip_{name}" for name in names]
