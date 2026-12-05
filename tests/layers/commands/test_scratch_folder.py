"""The chats' scratch folders (shell/scratch.py): a step that names no folder starts in its chat's scratch folder,
or in the granted folder the chat last worked in; the folders nothing changed in for a while, and the oldest past
the size kept, are removed at the start without following a link; and what Python code names past its folder is
read from its text, or not told at all when it finds places by asking."""
from __future__ import annotations

import os
import re
import sys
import time

import pytest
from harness.model import call, say

from mibo.shell import scratch
from mibo.shell.code import places
from mibo.shell.grants import Grants

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="the scratch folders hold Windows' own limits")


def worked_in(done) -> list[str]:
    """The working folder of each step of a turn, as its result names it."""
    return [re.search(r"Working folder: (.+?)(?: \(|\n)", done.result_of(c["id"]) or "").group(1) for c in done.calls()]


def test_a_step_that_names_no_folder_starts_in_the_scratch_folder_or_the_granted_one_last_used(app, turn, tmp_path,
                                                                                             kept_powershells):
    work = tmp_path / "work"
    work.mkdir()
    assert Grants(app.home / "runtime" / "desktop", app.home).add(str(work)) == ""
    done = turn("看看这几个文件夹", call("use_computer", command="Get-ChildItem ."),  # copy: voice
                call("use_computer", command="Get-ChildItem .", folder=str(work)),
                call("use_computer", command="Get-ChildItem ."), say("Done."))
    first, granted, last = worked_in(done)
    assert os.path.dirname(first) == str(scratch.root(app.home)) and os.path.isdir(first)
    assert granted == last == str(work)
    # A file tool's change there names it as `scratch`, and is made with no question.
    done = turn("先起个草稿", call("write_file", path="draft.md", content="# Draft\n", folder="scratch"),  # copy: voice
                say("Done."), cards="no")
    assert done.cards == [] and os.path.isfile(os.path.join(first, "draft.md"))


def _dated(path, when: float) -> None:
    """Everything in a folder with no link in it, and the folder, last changed at `when`."""
    for inner, _, names in os.walk(path):
        for name in names:
            os.utime(os.path.join(inner, name), (when, when))
        os.utime(inner, (when, when))


def test_prune_removes_folders_left_alone_and_the_oldest_past_the_size_never_following_a_link(tmp_path, monkeypatch):
    monkeypatch.setattr(scratch, "BASE", tmp_path / "base")
    outside = tmp_path / "theirs"
    outside.mkdir()
    (outside / "keep.txt").write_text("theirs", encoding="utf-8")
    # Looked at eight days from now: "idle" (with a junction out of it, whose own date Python cannot set) was last
    # changed eight days before, "older" three, "newer" not at all.
    now, later = time.time(), time.time() + 8 * 86400
    folders = {}
    for name, size, when in (("idle", 10, now), ("older", 600, later - 3 * 86400), ("newer", 600, later)):
        place = scratch.folder(tmp_path / "home", name)
        place.mkdir(parents=True)
        (place / "work.bin").write_bytes(b"x" * size)
        _dated(place, when)
        folders[name] = place
    import _winapi
    _winapi.CreateJunction(str(outside), str(folders["idle"] / "out"))
    monkeypatch.setattr(scratch, "MOST_BYTES", 1000)
    gone = scratch.prune(later)
    assert sorted(gone) == sorted([str(folders["idle"]), str(folders["older"])]) and folders["newer"].is_dir()
    assert (outside / "keep.txt").read_text(encoding="utf-8") == "theirs"


@pytest.mark.parametrize(("code", "named"), [
    ("import pptx, sys; print(pptx.__version__)", []),
    ("open('out.txt', 'w').write('2')", []),
    ("open(r'D:\\data\\a.csv')", ["D:\\data\\a.csv"]),
    ("open('../a.txt')", ["E:\\work\\a.txt"]),
    ("open('C:secret.txt')", ["C:\\secret.txt"]),
    ("import os; open(os.path.expanduser('~/.ssh/id_rsa'))", None),
    ("import pathlib; print(pathlib.Path.home())", None),
])
def test_what_python_code_names_past_its_folder_is_read_from_its_text(code, named):
    assert places(code, "E:\\work\\scratch") == named
