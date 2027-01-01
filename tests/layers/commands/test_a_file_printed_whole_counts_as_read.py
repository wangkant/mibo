"""A file a command printed whole counts as read before a change, as Claude Code's Edit takes cat run on one file with no
pipes or redirects: cat, or Get-Content and its aliases on Windows; a piped print, a part of a file or a print of two
does not."""
from __future__ import annotations

import sys

import pytest
from harness.folders import granted
from harness.model import call, say

from mibo.shell import panel
from mibo.shell.acts import Act, Reading

WINDOWS = sys.platform == "win32"
PRINT = "Get-Content notes.txt" if WINDOWS else "cat notes.txt"
PIPED = "Get-Content notes.txt | Select-Object -First 5" if WINDOWS else "cat notes.txt | head -n 5"


@pytest.fixture
def folder(app, tmp_path):
    place = tmp_path / "work"
    place.mkdir()
    (place / "notes.txt").write_text("one\ntwo\nthree\n", encoding="utf-8")
    granted(app, place)
    return place


def test_a_file_printed_whole_counts_as_read_and_one_printed_through_a_pipe_does_not(turn, folder):
    edit = call("edit_file", path="notes.txt", old_string="two", new_string="2", folder=str(folder))
    piped, printed = (call("use_computer", command=command, folder=str(folder)) for command in (PIPED, PRINT))
    done = turn("Fix notes.txt", piped, edit, printed, edit, say("Done."), cards="yes")  # copy: voice
    results = [done.result_of(c["id"]) for c in done.calls()]
    assert "Exit code: 0" in results[0] and results[1].endswith("Not done: " + panel.UNREAD)
    assert "Exit code: 0" in results[2] and results[3].startswith("edit_file (")
    assert (folder / "notes.txt").read_text(encoding="utf-8") == "one\n2\nthree\n"


@pytest.mark.parametrize(("command", "whole"), [
    *([("gc 'notes.txt' -Raw", True), ("Get-Content -LiteralPath notes.txt -Encoding utf8", True),
       ("type notes.txt", True), ("Get-Content notes.txt -Encoding Byte", False),
       ("Get-Content notes.txt -TotalCount 2", False), ("Get-Content notes.txt | Sort-Object", False),
       ("Get-Content notes.txt > copy.txt", False)] if WINDOWS else
      [("cat 'notes.txt'", True), ("cat notes.txt", True), ("cat -n notes.txt", False), ("cat notes.txt | sort", False),
       ("cat notes.txt > copy.txt", False), ("head notes.txt", False)])])
def test_only_a_plain_print_of_one_file_is_a_whole_read(tmp_path, command, whole):
    path = tmp_path / "notes.txt"
    path.write_text("one\n", encoding="utf-8")
    read = Reading(command, str(tmp_path), [Act("read", "read", "reads notes.txt", paths=[str(path)])], [])
    assert panel._printed_whole(read) == (str(path) if whole else "")
    # Read as doing more than that one read, it is none.
    read.acts.append(Act("read", "read", "reads other.txt", paths=[str(tmp_path / "other.txt")]))
    assert panel._printed_whole(read) == ""
