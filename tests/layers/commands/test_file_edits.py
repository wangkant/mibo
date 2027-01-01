"""Changing files as Codex and Claude Code do: apply_patch takes Codex's patch format across files, finds every hunk before
anything is written and is one question and one undo step, offered to the models trained on it; an exact match that fails
is tried with looser spaces and punctuation and taken only where it is the one there; a notebook is edited by its cells,
and a changed code cell loses its outputs; a file is replaced by one written beside it, so a crash never leaves it cut
short, and it keeps its rights and marks."""
from __future__ import annotations

import ctypes
import io
import json
import os
import shutil
import stat
import subprocess
import sys

import pytest
from harness.ended import reviewed
from harness.folders import granted, recycle_in_place
from harness.model import call, say

from mibo.model import modelprofile
from mibo.safety import review
from mibo.shell import checkpoint, filejob, files, loose, panel, patch
from mibo.shell.grants import Grants


@pytest.fixture
def folder(app, tmp_path):
    """A folder granted to change in, holding a.txt, c.txt and d.txt."""
    place = tmp_path / "work"
    place.mkdir()
    (place / "a.txt").write_text("def f():\n    x = 1\n    return x\n", encoding="utf-8")
    (place / "c.txt").write_text("gone soon\n", encoding="utf-8")
    (place / "d.txt").write_text("alpha\nbeta\n", encoding="utf-8")
    granted(app, place)
    return place


@pytest.fixture
def trained(monkeypatch):
    """The reply model's profile says it was trained on apply_patch (data/modelprofiles.json)."""
    real = modelprofile.profile
    monkeypatch.setattr(modelprofile, "profile", lambda model, host="": {**real(model, host), "apply_patch": True})


def _results(done) -> list[str]:
    return [done.result_of(c["id"]) for c in done.calls()]


def _read_all(folder, *names) -> list[dict]:
    return [call("read_file", path=name, folder=str(folder)) for name in names]


PATCH = """*** Begin Patch
*** Update File: a.txt
@@ def f():
-    x = 1
+    x = 2
*** Add File: b.txt
+new file
*** Update File: d.txt
*** Move to: e.txt
 alpha
-beta
+gamma
*** End Patch"""


# ---------------------------------------------------------------- the patch format

def test_a_patch_is_parsed_and_applied_as_codex_does():
    ops = patch.parse("<<'EOF'\n" + PATCH.replace("*** Add File: b.txt\n+new file\n", "*** Delete File: c.txt\n") + "\nEOF")
    assert [(op.kind, op.path, op.move_to) for op in ops] == [("update", "a.txt", ""), ("delete", "c.txt", ""),
                                                             ("update", "d.txt", "e.txt")]
    assert patch.applied("def f():\n    x = 1\n    return x", ops[0].hunks) == "def f():\n    x = 2\n    return x\n"
    # Two insertions at the end keep the patch's order; a hunk that ends the file is looked for at the end alone.
    two = patch.parse("*** Begin Patch\n*** Update File: x\n@@\n+one\n@@\n+two\n*** End Patch")[0].hunks
    assert patch.applied("a\n", two) == "a\none\ntwo\n"
    tail = patch.parse("*** Begin Patch\n*** Update File: x\n-a\n+b\n*** End of File\n*** End Patch")[0].hunks
    assert patch.applied("a\nz\na\n", tail) == "a\nz\nb\n"
    # Even where its @@ line stands on that last line, as Codex's seek_sequence looks (`eof`: the tail alone).
    after = patch.parse("*** Begin Patch\n*** Update File: x\n@@ a\n-a\n+b\n*** End of File\n*** End Patch")[0].hunks
    assert patch.applied("x\na\n", after) == "x\nb\n"
    with pytest.raises(patch.Miss, match="hunk at line 4"):
        patch.applied("other\n", ops[0].hunks)
    with pytest.raises(patch.PatchError, match="line 2: Expected an Add File"):
        patch.parse("*** Begin Patch\n+stray\n*** End Patch")
    assert patch.paths("not a patch") == [] and patch.paths(PATCH) == ["a.txt", "b.txt", "d.txt", "e.txt"]


def test_a_patch_changes_every_file_at_once_and_one_undo_gives_all_of_them_back(app, turn, folder, trained):
    done = turn("Change them", _read_all(folder, "a.txt", "d.txt"), call("apply_patch", patch=PATCH, folder=str(folder)),
                say("Done."))  # copy: voice
    told = _results(done)[-1]
    assert told.startswith("apply_patch (") and "Made " in told and "(moved from " in told
    assert (folder / "a.txt").read_text(encoding="utf-8") == "def f():\n    x = 2\n    return x\n"
    assert (folder / "b.txt").read_text(encoding="utf-8") == "new file\n"
    assert not (folder / "d.txt").exists() and (folder / "e.txt").read_text(encoding="utf-8") == "alpha\ngamma\n"
    name = next(step["what"] for step in done.trace if step.get("tool") == "changes")
    kept = checkpoint.Checkpoints(app.home).turn(name)
    assert len({item["step"] for item in kept.state["items"]}) == 1
    assert app.post("/api/shell/undo", {"turn": name}, own_page=True).json()["left"] == []
    assert (folder / "a.txt").read_text(encoding="utf-8") == "def f():\n    x = 1\n    return x\n"
    assert sorted(os.listdir(folder)) == ["a.txt", "c.txt", "d.txt"]


def test_a_hunk_that_does_not_match_leaves_every_file_as_it_was(turn, folder, trained):
    broken = PATCH.replace("-beta\n", "-delta\n")
    before = {name: (folder / name).read_bytes() for name in os.listdir(folder)}
    done = turn("Change them", _read_all(folder, "a.txt", "d.txt"), call("apply_patch", patch=broken, folder=str(folder)),
                say("Done."))  # copy: voice
    told = _results(done)[-1]
    assert "d.txt: the hunk at line 10 of the patch does not match" in told and "Nothing was changed" in told
    assert {name: (folder / name).read_bytes() for name in os.listdir(folder)} == before and done.cards == []


def test_a_patch_over_a_file_never_read_is_not_done(turn, folder, trained):
    done = turn("Change them", call("apply_patch", patch=PATCH, folder=str(folder)), say("Done."))  # copy: voice
    assert _results(done)[0].endswith("Not done: " + panel.UNREAD)
    assert not (folder / "b.txt").exists()


def test_a_patch_deletes_to_the_recycle_bin(app, turn, folder, trained, monkeypatch):
    recycle_in_place(monkeypatch)
    reviewed(app, "go")
    gone = "*** Begin Patch\n*** Delete File: c.txt\n*** End Patch"
    done = turn("Delete c.txt", _read_all(folder, "c.txt"), call("apply_patch", patch=gone, folder=str(folder)),
                say("Done."))  # copy: voice
    assert "Moved to the " in _results(done)[-1] and not (folder / "c.txt").exists()


def test_a_long_patch_outside_the_granted_folders_that_holds_a_code_file_is_asked_whatever_its_first_file(
        app, turn, tmp_path, trained):
    folder = tmp_path / "open"
    folder.mkdir()
    reviewed(app, "go")
    report = "+line of the report\n" * (review.room(app.workspace) // 19)
    both = f"*** Begin Patch\n*** Add File: report.md\n{report}*** Add File: config.toml\n+run = 'x'\n*** End Patch"
    done = turn("Write the report and its settings", call("apply_patch", patch=both, folder=str(folder)), say("Left."),
                cards="no")  # copy: voice
    assert done.asked("reviewer") == [] and len(done.cards) == 1 and os.listdir(folder) == []


def test_apply_patch_is_offered_only_to_the_models_trained_on_it(turn, monkeypatch):
    def tools() -> str:
        (body,) = turn("Hello", say("Hello.")).asked()  # copy: voice
        return json.dumps(body["tools"])
    assert "apply_patch" not in tools()
    real = modelprofile.profile
    monkeypatch.setattr(modelprofile, "profile", lambda model, host="": {**real(model, host), "apply_patch": True})
    assert "apply_patch" in tools()
    assert real("gpt-5.5")["apply_patch"] and real("openai/gpt-6.1-sol")["apply_patch"]
    assert not real("deepseek-v4.1-flash")["apply_patch"] and not real("claude-sonnet-5")["apply_patch"]


# ---------------------------------------------------------------- a loose match

def test_quotes_dashes_and_odd_spaces_typed_plainly_match_only_where_they_stand_once():
    curly = "He said \u201chello\u201d \u2013 twice.\n"
    assert files.replaced(curly, 'said "hello" - twice', 'said "bye" - once', False) == \
        "He said \u201cbye\u201d - once.\n"
    assert files.replaced("price\u00a010\n", "price 10", "price 12", False) == "price 12\n"
    assert files.replaced("\u5408\u8ba1\u3000100\n", "\u5408\u8ba1 100", "\u5408\u8ba1 120", False) == "\u5408\u8ba1 120\n"
    # Trailing, then outer, spaces left out match whole lines, which keep their indentation.
    assert files.replaced("  a  \n  b\nc\n", "a\nb", "x\ny", False) == "  x\n  y\nc\n"
    code = "def f():\n    if x:\n        a = 1\n    return a\n"
    assert files.replaced(code, "if x:\n    a = 1", "if y:\n    a = 2", False) == \
        "def f():\n    if y:\n        a = 2\n    return a\n"
    with pytest.raises(ValueError, match="was not found"):
        files.replaced(code, "if x:\na = 1", "if y:\na = 2", False)
    with pytest.raises(ValueError, match="there 2 times"):
        files.replaced("\u201ca\u201d and \u201ca\u201d\n", '"a"', "b", False)
    with pytest.raises(ValueError, match="was not found"):
        files.replaced("plain\n", '"plain"', "b", False)
    assert loose.styled("it's \"done\"", "\u201cx\u201d \u2019") == "it\u2019s \u201cdone\u201d"


def test_a_crlf_file_matched_loosely_keeps_its_line_ends():
    assert files.replaced("one  \r\ntwo\r\n", "one\ntwo\n", "1\n2\n", False) == "1\r\n2\r\n"


# ---------------------------------------------------------------- notebooks

def _notebook() -> str:
    return json.dumps({"cells": [
        {"cell_type": "code", "execution_count": 4, "id": "c1", "metadata": {},
         "outputs": [{"name": "stdout", "output_type": "stream", "text": ["2\n"]}], "source": ["x = 1\n", "print(x + 1)"]},
        {"cell_type": "markdown", "id": "m1", "metadata": {}, "source": ["# \u201cResults\u201d"]},
        {"cell_type": "code", "execution_count": 5, "id": "c2", "metadata": {}, "outputs": [], "source": ["y = 2"]}],
        "metadata": {}, "nbformat": 4, "nbformat_minor": 5}, indent=1, sort_keys=True) + "\n"


def test_a_notebook_is_edited_by_its_cells_and_a_changed_code_cell_loses_its_outputs(turn, folder):
    book = folder / "work.ipynb"
    book.write_text(_notebook(), encoding="utf-8")
    edit = call("edit_file", path="work.ipynb", old_string="x = 1\nprint(x + 1)", new_string="x = 2\nprint(x + 1)",
                folder=str(folder))
    insert = call("edit_file", path="work.ipynb", old_string='# "Results"',
                  new_string='# "Results"\n[cell new: markdown]\nNotes', folder=str(folder))
    delete = call("edit_file", path="work.ipynb", old_string="\n[cell 4: code]\ny = 2", new_string="", folder=str(folder))
    done = turn("Change the notebook", call("read_file", path="work.ipynb", folder=str(folder)), edit, insert, delete,
                say("Done."))  # copy: voice
    assert all(result.startswith(("read_file (", "edit_file (")) for result in _results(done)), _results(done)
    cells = json.loads(book.read_text(encoding="utf-8"))["cells"]
    assert [c["cell_type"] for c in cells] == ["code", "markdown", "markdown"]
    assert cells[0]["source"] == ["x = 2\n", "print(x + 1)"] and cells[0]["outputs"] == [] and cells[0]["execution_count"] is None
    assert cells[0]["id"] == "c1" and cells[1]["source"] == ["# \u201cResults\u201d"] and cells[2]["source"] == ["Notes"]
    assert len(cells[2]["id"]) == 8 and book.read_text(encoding="utf-8").startswith('{\n "cells": [')


def test_a_notebook_left_as_it_was_is_written_back_byte_for_byte_and_a_cell_number_is_kept():
    text = _notebook()
    assert files.notebook_changed(text, files.cells_view(text)) == text
    with pytest.raises(ValueError, match=r"\[cell 7\] is not a cell"):
        files.notebook_changed(text, "[cell 7: code]\nz")


def test_a_miss_in_a_notebook_says_it_is_matched_by_its_cells(tmp_path):
    book = tmp_path / "work.ipynb"
    book.write_text(_notebook(), encoding="utf-8")
    with pytest.raises(ValueError, match=r"under its \[cell n: kind\] line, without its outputs"):
        filejob.prepare("edit", {"path": str(book), "old_string": '"source": [', "new_string": "x"}, str(tmp_path),
                        Grants(tmp_path / "desk", tmp_path / "home"))


# ---------------------------------------------------------------- a file replaced whole

def test_a_crash_part_way_through_a_write_leaves_the_file_whole(tmp_path, monkeypatch):
    notes = tmp_path / "notes.txt"
    notes.write_text("all of it\n", encoding="utf-8")
    real = shutil.copyfileobj

    def cut(source, target, *args):
        target.write(source.read(3))
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(shutil, "copyfileobj", cut)
    with pytest.raises(OSError):
        files.write_whole(str(notes), io.BytesIO(b"something much longer\n"))
    assert notes.read_text(encoding="utf-8") == "all of it\n" and os.listdir(tmp_path) == ["notes.txt"]

    def cut_at_the_file(source, target, *args):
        # Cut short where the file itself is written, as a write in place would be.
        if os.path.basename(target.name) == "notes.txt":
            cut(source, target)
        real(source, target, *args)
    monkeypatch.setattr(shutil, "copyfileobj", cut_at_the_file)
    files.write_whole(str(notes), io.BytesIO(b"something much longer\n"))
    monkeypatch.setattr(shutil, "copyfileobj", real)
    assert notes.read_text(encoding="utf-8") == "something much longer\n" and os.listdir(tmp_path) == ["notes.txt"]
    files.write_whole(str(notes), io.BytesIO(b"new\n"))
    assert notes.read_bytes() == b"new\n" and os.listdir(tmp_path) == ["notes.txt"]


def test_a_file_with_another_name_is_written_in_place_and_both_names_hold_it(tmp_path):
    first = tmp_path / "first.txt"
    first.write_text("one\n", encoding="utf-8")
    os.link(first, tmp_path / "second.txt")
    files.write_whole(str(first), io.BytesIO(b"two\n"))
    assert (tmp_path / "second.txt").read_bytes() == b"two\n"


@pytest.mark.skipif(sys.platform == "win32", reason="Windows keeps a file's rights by ReplaceFileW (the test below)")
def test_a_file_replaced_keeps_its_rights(tmp_path):
    notes = tmp_path / "notes.txt"
    notes.write_text("one\n", encoding="utf-8")
    notes.chmod(0o640)
    files.write_whole(str(notes), io.BytesIO(b"two\n"))
    assert stat.S_IMODE(notes.stat().st_mode) == 0o640 and notes.read_bytes() == b"two\n"
    # A read-only one is left alone, as a write in place left it, though its folder would take a rename.
    locked = tmp_path / "locked.txt"
    locked.write_bytes(b"mine\n")
    locked.chmod(0o444)
    with pytest.raises(PermissionError):
        files.write_whole(str(locked), io.BytesIO(b"x\n"))
    assert locked.read_bytes() == b"mine\n" and sorted(os.listdir(tmp_path)) == ["locked.txt", "notes.txt"]


def _dacl(path) -> bytes:
    """The file's DACL as GetFileSecurityW gives it (DACL_SECURITY_INFORMATION)."""
    get = ctypes.WinDLL("advapi32", use_last_error=True).GetFileSecurityW
    needed = ctypes.c_ulong()
    get(str(path), 4, None, 0, ctypes.byref(needed))
    held = ctypes.create_string_buffer(needed.value)
    assert get(str(path), 4, held, needed.value, ctypes.byref(needed))
    return held.raw


@pytest.mark.skipif(sys.platform != "win32", reason="ReplaceFileW is Windows'")
def test_a_file_replaced_on_windows_keeps_its_acl_and_marks_and_a_read_only_one_is_left_alone(tmp_path):
    notes = tmp_path / "notes.txt"
    notes.write_text("one\n", encoding="utf-8")
    # Everyone may read it (S-1-1-0), an entry of its own; and it is hidden.
    subprocess.run(["icacls", str(notes), "/grant", "*S-1-1-0:(R)"], check=True, capture_output=True)
    ctypes.windll.kernel32.SetFileAttributesW(str(notes), stat.FILE_ATTRIBUTE_HIDDEN)
    rights = _dacl(notes)
    files.write_whole(str(notes), io.BytesIO(b"two\n"))
    assert notes.read_bytes() == b"two\n" and _dacl(notes) == rights
    assert notes.stat().st_file_attributes & stat.FILE_ATTRIBUTE_HIDDEN
    locked = tmp_path / "locked.txt"
    locked.write_bytes(b"mine\n")
    locked.chmod(0o444)
    with pytest.raises(PermissionError):
        files.write_whole(str(locked), io.BytesIO(b"x\n"))
    assert locked.read_bytes() == b"mine\n" and not os.access(locked, os.W_OK)
    assert sorted(os.listdir(tmp_path)) == ["locked.txt", "notes.txt"]
    locked.chmod(0o644)
