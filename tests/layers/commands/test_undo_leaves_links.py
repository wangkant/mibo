"""Undo never writes through a link, as Claude Code's rewind skips a path that "is, or became, a symlink, hard link,
or other non-regular file" or whose "directory changed since the checkpoint": such a path is left as it is now and
counted among those not put back, while the rest of the turn is put back."""
from __future__ import annotations

import os

import pytest

from mibo.shell import checkpoint


@pytest.fixture
def binned(tmp_path, monkeypatch) -> list[str]:
    """What goes to the Recycle Bin, moved into a bin of the test's own instead of the person's; restoring puts the
    latest item of a path back, as Explorer's Restore does."""
    moved: list[str] = []
    room = tmp_path / "bin"
    room.mkdir()
    held: dict[str, list[str]] = {}

    def recycle(paths: list[str]) -> bool:
        there = [path for path in paths if os.path.lexists(path)]
        for path in there:
            moved.append(path)
            place = str(room / str(len(moved)))
            os.replace(path, place)
            held.setdefault(os.path.normcase(path), []).append(place)
        return len(there) == len(paths)

    def unrecycle(path: str, since: float = 0.0) -> bool:
        places = held.get(os.path.normcase(path))
        if not places or os.path.lexists(path):
            return False
        os.replace(places.pop(), path)
        return True
    monkeypatch.setattr(checkpoint.files, "recycle", recycle)
    monkeypatch.setattr(checkpoint, "unrecycle", unrecycle)
    return moved


def _turn(tmp_path, name: str = "t1") -> checkpoint.Turn:
    return checkpoint.Checkpoints(tmp_path / "home").turn(name)


def _changed(tmp_path, place, before: str, after: str) -> checkpoint.Turn:
    """A turn that changed `place` from `before` to `after`."""
    place.write_text(before, encoding="utf-8")
    kept = _turn(tmp_path)
    kept.before([str(place)])
    place.write_text(after, encoding="utf-8")
    assert kept.after() == 1
    return kept


def _junction(target, link) -> None:
    if os.name == "nt":
        # A junction needs no privilege on Windows.
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        os.symlink(target, link, target_is_directory=True)


def test_a_file_that_gained_a_hard_link_since_is_left_and_its_other_name_keeps_what_it_holds(tmp_path, binned):
    work = tmp_path / "work"
    work.mkdir()
    notes = work / "notes.txt"
    kept = _changed(tmp_path, notes, "theirs\n", "the turn's\n")
    os.link(notes, tmp_path / "elsewhere.txt")
    assert kept.undo() == {"done": 0, "left": [str(notes)]}
    assert (tmp_path / "elsewhere.txt").read_text(encoding="utf-8") == "the turn's\n"
    assert notes.read_text(encoding="utf-8") == "the turn's\n"


def test_a_file_the_turn_made_that_gained_a_hard_link_is_left(tmp_path, binned):
    made = tmp_path / "made.txt"
    kept = _turn(tmp_path)
    kept.before([str(made)])
    made.write_text("new\n", encoding="utf-8")
    kept.after()
    os.link(made, tmp_path / "second.txt")
    assert kept.undo() == {"done": 0, "left": [str(made)]} and binned == [] and made.exists()


def test_a_file_that_became_a_symbolic_link_is_left_and_what_it_points_to_is_not_written(tmp_path, binned):
    notes = tmp_path / "notes.txt"
    kept = _changed(tmp_path, notes, "theirs\n", "the turn's\n")
    # Another file holding just what the turn left, so the check of what is there now alone would pass it.
    other = tmp_path / "other.txt"
    other.write_text("the turn's\n", encoding="utf-8")
    notes.unlink()
    try:
        os.symlink(other, notes)
    except (OSError, NotImplementedError) as e:
        pytest.skip(f"this system makes no symbolic link here: {e}")
    assert kept.undo() == {"done": 0, "left": [str(notes)]}
    assert other.read_text(encoding="utf-8") == "the turn's\n" and os.path.islink(notes)


def test_a_folder_the_turn_made_that_became_a_junction_is_left_with_what_it_leads_to(tmp_path, binned):
    folder = tmp_path / "out"
    kept = _turn(tmp_path)
    kept.before([str(folder)])
    folder.mkdir()
    kept.after()
    theirs = tmp_path / "theirs"
    theirs.mkdir()
    (theirs / "keep.txt").write_text("keep\n", encoding="utf-8")
    folder.rmdir()
    _junction(theirs, folder)
    assert kept.undo() == {"done": 0, "left": [str(folder)]}
    assert binned == [] and (theirs / "keep.txt").exists() and (folder / "keep.txt").exists()


def test_a_moved_file_that_gained_a_hard_link_is_not_moved_back(tmp_path, binned):
    source, dest = tmp_path / "a.txt", tmp_path / "b.txt"
    source.write_text("a\n", encoding="utf-8")
    kept = _turn(tmp_path)
    kept.before([str(dest)], [(str(source), str(dest))])
    source.rename(dest)
    kept.after()
    os.link(dest, tmp_path / "c.txt")
    assert kept.undo() == {"done": 0, "left": [str(source)]}
    assert not source.exists() and dest.exists()


def test_a_folder_the_turn_made_that_gained_a_file_since_is_left_and_the_turns_own_file_in_it_is_taken(
        tmp_path, binned):
    folder = tmp_path / "out"
    made = folder / "report.md"
    kept = _turn(tmp_path)
    kept.before([str(folder), str(made)])
    folder.mkdir()
    made.write_text("report\n", encoding="utf-8")
    kept.after()
    (folder / "mine.txt").write_text("theirs\n", encoding="utf-8")
    assert kept.undo() == {"done": 1, "left": [str(folder)]}
    assert binned == [str(made)] and (folder / "mine.txt").exists()


@pytest.mark.parametrize("since", ["changed", "removed", "nested"])
def test_a_folder_whose_contents_changed_in_any_way_since_is_left(tmp_path, binned, since):
    folder = tmp_path / "out"
    kept = _turn(tmp_path)
    kept.before([str(folder)])
    (folder / "sub").mkdir(parents=True)
    (folder / "sub" / "a.txt").write_text("a\n", encoding="utf-8")
    kept.after()
    if since == "changed":
        (folder / "sub" / "a.txt").write_text("a, and more of it\n", encoding="utf-8")
    elif since == "removed":
        (folder / "sub" / "a.txt").unlink()
    else:
        (folder / "sub" / "deeper").mkdir()
    assert kept.undo() == {"done": 0, "left": [str(folder)]} and binned == []


def test_a_folder_the_turn_made_and_filled_over_several_steps_goes_back_whole(tmp_path, binned):
    folder = tmp_path / "out"
    first = _turn(tmp_path)
    first.before([str(folder)])
    (folder / "sub").mkdir(parents=True)
    first.after()
    # A later step of the same turn, as each step comes as a request of its own.
    later = _turn(tmp_path)
    later.before([str(folder / "sub" / "a.txt")])
    (folder / "sub" / "a.txt").write_text("a\n", encoding="utf-8")
    # A command's own file there that its reading could not name is the turn's too.
    (folder / "log.txt").write_text("ran\n", encoding="utf-8")
    later.after()
    assert _turn(tmp_path).undo() == {"done": 2, "left": []}
    assert binned == [str(folder / "sub" / "a.txt"), str(folder)] and not folder.exists()


def test_a_plain_file_is_still_put_back(tmp_path, binned):
    notes = tmp_path / "notes.txt"
    kept = _changed(tmp_path, notes, "theirs\n", "the turn's\n")
    assert kept.undo() == {"done": 1, "left": []}
    assert notes.read_text(encoding="utf-8") == "theirs\n"


@pytest.mark.parametrize("linked", ["hard link before", "hard link after", "junction"])
def test_an_item_of_theirs_left_in_a_folder_the_turn_made_keeps_that_folder_out_of_the_bin(tmp_path, binned, linked):
    archive = tmp_path / "Archive"
    if linked == "junction":
        theirs = tmp_path / "theirs"
        theirs.mkdir()
        (theirs / "keep.txt").write_text("keep\n", encoding="utf-8")
        item = tmp_path / "photos"
        _junction(theirs, item)
    else:
        item = tmp_path / "photo.jpg"
        item.write_bytes(b"photo")
        if linked == "hard link before":
            os.link(item, tmp_path / "backup.jpg")
    kept = _turn(tmp_path)
    kept.before([str(archive)], [(str(item), str(archive))])
    archive.mkdir()
    item.rename(archive / item.name)
    kept.after()
    if linked == "hard link after":
        os.link(archive / item.name, tmp_path / "backup.jpg")
    assert kept.undo() == {"done": 0, "left": [str(item), str(archive)]}
    assert binned == [] and os.path.lexists(archive / item.name)


def test_a_file_the_turn_made_in_its_own_folder_that_gained_a_hard_link_is_left_with_the_folder(tmp_path, binned):
    folder = tmp_path / "out"
    made = folder / "report.md"
    kept = _turn(tmp_path)
    kept.before([str(folder), str(made)])
    folder.mkdir()
    made.write_text("report\n", encoding="utf-8")
    kept.after()
    os.link(made, tmp_path / "copy.md")
    assert kept.undo() == {"done": 0, "left": [str(made), str(folder)]} and binned == [] and made.exists()


def test_a_folder_the_turn_made_and_then_sent_to_the_bin_is_back_in_the_bin(tmp_path, binned):
    scratch = tmp_path / "scratch"
    first = _turn(tmp_path)
    first.before([str(scratch), str(scratch / "a.txt")])
    scratch.mkdir()
    (scratch / "a.txt").write_text("a\n", encoding="utf-8")
    first.after()
    later = _turn(tmp_path)
    checkpoint.files.recycle([str(scratch)])
    later.after(recycled=[str(scratch)])
    assert _turn(tmp_path).undo() == {"done": 3, "left": []}
    assert binned == [str(scratch), str(scratch / "a.txt"), str(scratch)] and not scratch.exists()


@pytest.mark.parametrize("since", ["as the turn left it", "gained a file"])
def test_a_folder_the_turn_made_and_then_renamed_is_named_back_and_taken_unless_it_changed_since(
        tmp_path, binned, since):
    draft, final = tmp_path / "draft", tmp_path / "final"
    first = _turn(tmp_path)
    first.before([str(draft)])
    draft.mkdir()
    first.after()
    later = _turn(tmp_path)
    later.before([str(final)], [(str(draft), str(final))])
    draft.rename(final)
    later.after()
    if since == "gained a file":
        (final / "mine.txt").write_text("theirs\n", encoding="utf-8")
        assert _turn(tmp_path).undo() == {"done": 1, "left": [str(draft)]}
        assert binned == [] and (draft / "mine.txt").exists() and not final.exists()
    else:
        assert _turn(tmp_path).undo() == {"done": 2, "left": []}
        assert binned == [str(draft)] and not draft.exists() and not final.exists()


def test_a_name_that_is_not_valid_unicode_in_a_folder_the_turn_made_is_listed_and_taken_with_it(tmp_path, binned):
    folder = tmp_path / "out"
    kept = _turn(tmp_path)
    kept.before([str(folder)])
    folder.mkdir()
    try:
        # A lone UTF-16 surrogate, which NTFS names may hold (an extracted archive's, say).
        (folder / "a\ud800.txt").write_bytes(b"a")
    except (OSError, UnicodeError) as e:
        pytest.skip(f"this system makes no such name: {e}")
    kept.after()
    assert kept.undo() == {"done": 1, "left": []} and binned == [str(folder)]
