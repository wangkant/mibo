"""move_files takes each item on its own: one that is in use stays whole where it was, with nothing of it in the new
place, and the others go; onto another volume the original goes only once its copy is whole; a copy that failed
leaves no part behind, and one that could not take every file of a folder names those it left out; nothing there is
replaced; undo keeps to the same. A change that was not made whole holds back the later changes of its batch, and its
entry says so."""
from __future__ import annotations

import errno
import os
import shutil

import pytest
from harness.folders import granted
from harness.model import call, say

from mibo.engine import loop
from mibo.shell import checkpoint, files, words


@pytest.fixture
def folder(app, tmp_path):
    """A folder granted to change in, holding a.txt, b.txt, c.txt and the folder box with two files."""
    place = tmp_path / "work"
    (place / "box").mkdir(parents=True)
    for name in ("a.txt", "b.txt", "c.txt", "box/one.txt", "box/two.txt"):
        (place / name).write_text(name, encoding="utf-8")
    granted(app, place)
    return place


def _names(place) -> set[str]:
    return {os.path.relpath(os.path.join(at, name), place).replace(os.sep, "/")
            for at, _, held in os.walk(place) for name in held}


def _in_use(monkeypatch, *paths) -> None:
    """`paths` cannot be renamed or deleted, as Windows holds a file another program has open."""
    held = {os.path.normcase(p) for p in paths}
    rename, remove = os.rename, os.remove

    def refuse(path) -> None:
        if any(h == os.path.normcase(path) or h.startswith(os.path.normcase(path) + os.sep) for h in held):
            raise PermissionError(errno.EACCES, "in use", str(path))

    def renamed(src, to):
        refuse(src)
        rename(src, to)

    def removed(path):
        refuse(path)
        remove(path)
    monkeypatch.setattr(os, "rename", renamed)
    monkeypatch.setattr(os, "remove", removed)
    monkeypatch.setattr(os, "unlink", removed)


def _another_volume(monkeypatch) -> None:
    def renamed(src, to):
        raise OSError(errno.EXDEV, "not the same device", str(src))
    monkeypatch.setattr(os, "rename", renamed)


def _results(done) -> list[str]:
    return [done.result_of(c["id"]) for c in done.calls()]


def test_a_file_in_use_stays_and_the_others_go_and_the_rest_of_the_batch_waits(app, turn, folder, monkeypatch):
    _in_use(monkeypatch, str(folder / "b.txt"))
    move = call("move_files", folder=str(folder), moves=[{"from": f"{n}.txt", "to": "out\\" if os.sep == "\\" else "out/"}
                                                         for n in "abc"])
    done = turn("Sort them into out", [move, call("delete_files", folder=str(folder), paths=["box"])],  # copy: voice
                say("b.txt is open somewhere."))
    moved, deleted = _results(done)
    assert _names(folder) == {"b.txt", "out/a.txt", "out/c.txt", "box/one.txt", "box/two.txt"}
    assert f"Moved {folder / 'a.txt'} -> " in moved and f"Moved {folder / 'c.txt'} -> " in moved
    assert f"Not moved, still where it was: {folder / 'b.txt'} (in use)" in moved
    assert deleted == loop.NOT_RUN.format(name="move_files") and not done.cards
    assert [a["status"] for a in done.entries[-1]["activity"]] == ["error"]
    # The step says how many went, and undo takes back those.
    (step,) = (s for s in done.trace if s["tool"] == "shell")
    assert "2" in step["what"] and "3" not in step["what"]
    kept = checkpoint.Checkpoints(app.home).turn(next(s["what"] for s in done.trace if s["tool"] == "changes"))
    assert sum(i["op"] == "moved" for i in kept.state["items"]) == 2


@pytest.mark.parametrize("held", ["another program", "windows"])
def test_a_folder_with_a_file_in_use_stays_whole(turn, folder, monkeypatch, held):
    if held == "windows" and os.name != "nt":
        pytest.skip("only Windows keeps an open file from being renamed")
    with (folder / "box" / "two.txt").open(encoding="utf-8"):
        if held != "windows":
            _in_use(monkeypatch, str(folder / "box" / "two.txt"))
        done = turn("Rename box to crate", call("move_files", folder=str(folder),  # copy: voice
                                                moves=[{"from": "box", "to": "crate"}]), say("It is in use."))
    assert "Not done: Failed: " in _results(done)[0]
    assert _names(folder) == {"a.txt", "b.txt", "c.txt", "box/one.txt", "box/two.txt"}


def test_onto_another_volume_the_original_goes_after_its_whole_copy(tmp_path, folder, monkeypatch):
    _another_volume(monkeypatch)
    assert files.relocate(str(folder / "box"), str(tmp_path / "box"))
    assert _names(tmp_path / "box") == {"one.txt", "two.txt"} and not (folder / "box").exists()


def test_an_original_that_cannot_be_deleted_after_its_copy_is_said_and_undo_keeps_the_copy(app, turn, folder,
                                                                                         monkeypatch):
    _in_use(monkeypatch, str(folder / "box" / "two.txt"))
    _another_volume(monkeypatch)
    done = turn("Move box to crate", call("move_files", folder=str(folder), moves=[{"from": "box", "to": "crate"}]),
                say("Copied; part of the original is in use."))  # copy: voice
    [moved] = _results(done)
    assert "Copied whole" in moved and "the original could not be deleted whole" in moved
    assert _names(folder / "crate") == {"one.txt", "two.txt"} and (folder / "box" / "two.txt").exists()
    # The step does not say it was moved.
    (step,) = (s for s in done.trace if s["tool"] == "shell")
    assert step["what"] == words.move_said([{"from": str(folder / "box"), "to": str(folder / "crate")}], True, "en")
    # The copy may be the only whole one: the turn's undo has nothing that would take it away.
    assert not any(s["tool"] == "changes" for s in done.trace)


def test_a_copy_that_fails_leaves_no_part_and_the_originals_are_not_deleted(turn, folder, monkeypatch):
    real = shutil.copytree

    def full(src, to, **kwargs):
        real(src, to, **kwargs)
        os.remove(os.path.join(to, "two.txt"))
        raise OSError(errno.ENOSPC, "no space left", str(to))
    monkeypatch.setattr(shutil, "copytree", full)
    done = turn("Back up box and delete it", [  # copy: voice
        call("move_files", folder=str(folder), moves=[{"from": "box", "to": "backup"}], copy=True),
        call("delete_files", folder=str(folder), paths=["box"])], say("The copy failed."))
    copied, deleted = _results(done)
    assert "Not done: Failed: no space left" in copied and deleted == loop.NOT_RUN.format(name="move_files")
    assert not (folder / "backup").exists() and _names(folder / "box") == {"one.txt", "two.txt"} and not done.cards


def _cut_off(monkeypatch) -> None:
    """Copying a folder, two.txt cannot be read past its first bytes, as a file another program has locked."""
    real = shutil.copytree

    def one(src, to, **kwargs):
        shutil.copy(src, to)
        if os.path.basename(src) == "two.txt":
            with open(to, "w", encoding="utf-8") as f:
                f.write("bo")
            raise PermissionError(errno.EACCES, "locked", str(src))
        return to
    monkeypatch.setattr(shutil, "copytree", lambda src, to, **kwargs: real(src, to, copy_function=one, **kwargs))


def test_a_copy_of_a_folder_with_a_locked_file_keeps_the_rest_and_names_it(turn, folder, monkeypatch):
    _cut_off(monkeypatch)
    done = turn("Back up box and delete it", [  # copy: voice
        call("move_files", folder=str(folder), moves=[{"from": "box", "to": "backup"}], copy=True),
        call("delete_files", folder=str(folder), paths=["box"])], say("two.txt is locked."))
    copied, deleted = _results(done)
    assert "but not all of it" in copied and "locked" in copied and "two.txt" in copied
    # Nothing cut off part way stands there as if whole, and the original waits.
    assert _names(folder / "backup") == {"one.txt"} and _names(folder / "box") == {"one.txt", "two.txt"}
    assert deleted == loop.NOT_RUN.format(name="move_files") and not done.cards


def test_a_move_to_another_volume_that_cannot_copy_every_file_moves_nothing(tmp_path, folder, monkeypatch):
    _cut_off(monkeypatch)
    _another_volume(monkeypatch)
    with pytest.raises(OSError, match="locked"):
        files.relocate(str(folder / "box"), str(tmp_path / "box"))
    assert not (tmp_path / "box").exists() and _names(folder / "box") == {"one.txt", "two.txt"}


def test_a_file_made_there_since_the_move_was_judged_is_not_replaced(folder, monkeypatch):
    # A rename as macOS and Linux do it.
    monkeypatch.setattr(os, "rename", os.replace)
    with pytest.raises(FileExistsError):
        files.relocate(str(folder / "a.txt"), str(folder / "b.txt"))
    assert (folder / "a.txt").read_text(encoding="utf-8") == "a.txt"
    assert (folder / "b.txt").read_text(encoding="utf-8") == "b.txt"


def test_every_item_that_cannot_go_is_named_in_one_answer(turn, folder):
    (folder / "out").mkdir()
    for name in ("a.txt", "b.txt"):
        (folder / "out" / name).write_text("theirs", encoding="utf-8")
    into = "out" + os.sep
    moves = [{"from": f"{n}.txt", "to": into} for n in "abc"] + [
        {"from": "gone.txt", "to": into}, {"from": "box/one.txt", "to": "out/one.txt"},
        {"from": "box/two.txt", "to": "out/one.txt"}]
    done = turn("Sort them into out", call("move_files", folder=str(folder), moves=moves),  # copy: voice
                say("Some names are taken."))
    (told,) = _results(done)
    assert "Nothing was moved. 4 of 6 cannot go: " in told and "Call again without them" in told
    assert f"there is no {folder / 'gone.txt'}" in told and f"land on {folder / 'out' / 'one.txt'}" in told
    assert f"already there in {folder / 'out'}, and nothing is replaced this way: a.txt, b.txt;" in told
    assert "delete_files" not in told and (folder / "c.txt").exists() and not done.cards


def test_a_change_whose_place_was_not_named_in_full_holds_the_batch_too(turn, folder):
    done = turn("Copy a and delete it", [  # copy: voice
        call("move_files", moves=[{"from": "a.txt", "to": "copy of a.txt"}], copy=True),
        call("delete_files", folder=str(folder), paths=["a.txt"])], say("I need its folder."))
    assert _results(done)[1] == loop.NOT_RUN.format(name="move_files") and (folder / "a.txt").exists()


def test_files_that_could_not_be_given_hold_the_changes_after_them(turn, folder):
    done = turn("Give me x and delete a", [  # copy: voice
        call("present_files", folder=str(folder), paths=["x.docx"]),
        call("delete_files", folder=str(folder), paths=["a.txt"])], say("There is no x."))
    assert _results(done)[1] == loop.NOT_RUN.format(name="present_files") and (folder / "a.txt").exists()


def test_undo_leaves_a_moved_file_that_is_in_use_whole_where_it_is(tmp_path, monkeypatch):
    kept = checkpoint.Checkpoints(tmp_path / "home").turn("t1")
    old, new = tmp_path / "a.txt", tmp_path / "b.txt"
    old.write_text("a", encoding="utf-8")
    kept.before([str(new)], [(str(old), str(new))])
    assert files.relocate(str(old), str(new)) and kept.after() == 1
    _in_use(monkeypatch, str(new))
    assert kept.undo() == {"done": 0, "left": [str(old)], "held": [str(old)]}
    assert new.read_text(encoding="utf-8") == "a" and not old.exists()
