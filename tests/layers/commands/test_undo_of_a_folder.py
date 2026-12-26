"""A command whose places are computed as it runs has the folders it may change copied first, and Undo gives every file
there back byte for byte: one it changed, made, renamed, moved into a new folder or removed. What the copy leaves out is
said, and a folder too large for one is not copied in part."""
from __future__ import annotations

import os
import shutil
import sys
import time
from pathlib import Path

import pytest

from mibo.shell import checkpoint
from mibo.shell.acts import Act, Reading

SHOTS = [f"img {n}.jpg" for n in range(12)]


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """A folder of the person's; the Recycle Bin is a stand-in that deletes in place."""
    place = tmp_path / "Pictures"
    (place / "trip" / "raw").mkdir(parents=True)
    (place / "empty").mkdir()
    for n, name in enumerate(SHOTS):
        (place / "trip" / name).write_bytes(bytes([n]) * (100 + n % 2))
    (place / "notes.txt").write_bytes(b"one\r\ntwo")
    (place / "trip" / "raw" / "notes.txt").write_bytes(b"\xff\xfe\x00")
    monkeypatch.setattr(checkpoint.files, "recycle", lambda paths: [_gone(path) for path in paths] and True)
    return place


def _gone(path: str) -> None:
    shutil.rmtree(path) if os.path.isdir(path) else os.remove(path)


def _holds(place) -> dict[str, bytes | None]:
    return {str(path.relative_to(place)): path.read_bytes() if path.is_file() else None for path in place.rglob("*")}


def _undone(tmp_path, place, command) -> list[dict]:
    """`command` done in the copied folder and undone; what the reply lists."""
    before = _holds(place)
    kept = checkpoint.Checkpoints(tmp_path / "home").turn("t1")
    kept.keep_folders(checkpoint.survey([str(place)]))
    command()
    kept.after()
    shown = kept.view()["items"]
    again = checkpoint.Checkpoints(tmp_path / "home").turn("t1")
    assert again.undo()["left"] == [] and _holds(place) == before
    return shown


def test_every_file_a_loop_changed_made_and_removed_comes_back(tmp_path, folder):
    def loop() -> None:
        for name in SHOTS[:4]:
            (folder / "trip" / name).write_bytes(b"")
        for name in SHOTS[4:6]:
            (folder / "trip" / name).unlink()
        (folder / "trip" / "raw" / "notes.txt").unlink()
        (folder / "trip" / "raw").rmdir()
        (folder / "empty").rmdir()
        (folder / "list.txt").write_text("made", encoding="utf-8")
        (folder / "new" / "deep").mkdir(parents=True)
        (folder / "new" / "deep" / "a.txt").write_text("made", encoding="utf-8")

    shown = _undone(tmp_path, folder, loop)
    told = {(row["op"], os.path.relpath(row["path"], folder)) for row in shown}
    assert {("changed", os.path.join("trip", name)) for name in SHOTS[:4]} <= told
    assert {("removed", os.path.join("trip", name)) for name in SHOTS[4:6]} <= told
    assert {("removed", "empty"), ("created", "list.txt"), ("created", "new")} <= told
    # A new folder stands for all in it, and what stayed as it was is not listed.
    assert not any("deep" in path or path.endswith(SHOTS[7]) for _, path in told)


def _looped(tmp_path, place, meanwhile=lambda: None, after=lambda ended: None) -> checkpoint.Turn:
    """A command that writes over notes.txt and makes a folder, with what the person does `meanwhile` and `after` it ended."""
    kept = checkpoint.Checkpoints(tmp_path / "home").turn("t1")
    kept.keep_folders(checkpoint.survey([str(place)]))
    (place / "notes.txt").write_text("the command", encoding="utf-8")
    (place / "2026").mkdir()
    meanwhile()
    ended = time.time()
    after(ended)
    kept.after(ended=ended)
    return checkpoint.Checkpoints(tmp_path / "home").turn("t1")


def test_what_they_saved_there_after_the_command_ended_stays_and_is_said(tmp_path, folder):
    def saves(ended: float) -> None:
        for path in (folder / "trip" / SHOTS[0], folder / "2026" / "mine.txt"):
            path.write_text("mine", encoding="utf-8")
            os.utime(path, (ended + 60, ended + 60))
    done = _looped(tmp_path, folder, after=saves).undo()
    assert sorted(done["left"]) == sorted(map(str, (folder / "2026", folder / "trip" / SHOTS[0])))
    assert (folder / "trip" / SHOTS[0]).read_text(encoding="utf-8") == "mine" == (folder / "2026" / "mine.txt").read_text(
        encoding="utf-8")
    assert (folder / "notes.txt").read_bytes() == b"one\r\ntwo"


def test_what_they_saved_there_as_it_ran_is_not_lost_with_the_undo(tmp_path, folder, monkeypatch):
    binned = {}

    def recycle(paths) -> bool:
        for path in map(Path, paths):
            if path.is_file():
                binned[path.name] = path.read_bytes()
            _gone(str(path))
        return True
    monkeypatch.setattr(checkpoint.files, "recycle", recycle)
    mine = folder / "trip" / SHOTS[0]
    before = mine.read_bytes()
    done = _looped(tmp_path, folder, meanwhile=lambda: mine.write_bytes(b"mine")).undo()
    assert done["left"] == [] and done["newer"] == 2 and mine.read_bytes() == before
    assert binned == {"notes.txt": b"the command", SHOTS[0]: b"mine"}


def test_where_no_bin_takes_the_newer_version_it_is_kept_beside_the_file(tmp_path, folder, monkeypatch):
    monkeypatch.setattr(checkpoint.files, "recycle", lambda paths: False)
    done = _looped(tmp_path, folder).undo()
    assert done["newer"] == 1 and (folder / "notes.txt").read_bytes() == b"one\r\ntwo"
    assert (folder / "notes (2).txt").read_text(encoding="utf-8") == "the command"


def test_a_file_the_command_names_goes_back_with_no_second_version(tmp_path, folder):
    kept = checkpoint.Checkpoints(tmp_path / "home").turn("t1")
    kept.keep_folders(checkpoint.survey([str(folder)]))
    kept.before([str(folder / "notes.txt")])
    (folder / "notes.txt").write_text("the command", encoding="utf-8")
    kept.after(ended=time.time())
    assert checkpoint.Checkpoints(tmp_path / "home").turn("t1").undo() == {"done": 1, "left": []}


def test_a_rename_and_a_sort_into_new_folders_are_told_as_moves_and_taken_back(tmp_path, folder):
    def loop() -> None:
        for n, name in enumerate(SHOTS):
            to = folder / f"year {n % 3}"
            to.mkdir(exist_ok=True)
            (folder / "trip" / name).rename(to / f"{n}.jpg")

    shown = _undone(tmp_path, folder, loop)
    assert sorted(row["op"] for row in shown) == ["created"] * 3 + ["moved"] * len(SHOTS)


def test_two_files_that_took_each_others_names_come_back(tmp_path, folder):
    def loop() -> None:
        one, two = folder / "trip" / SHOTS[0], folder / "trip" / SHOTS[1]
        one.rename(folder / "aside")
        two.rename(one)
        (folder / "aside").rename(two)

    assert [row["op"] for row in _undone(tmp_path, folder, loop)] == ["moved", "moved"]


def test_only_the_copies_of_what_changed_are_kept(tmp_path, folder):
    kept = checkpoint.Checkpoints(tmp_path / "home").turn("t1")
    kept.keep_folders(checkpoint.survey([str(folder)]))
    assert len(list(kept.dir.glob("*.before"))) == len(SHOTS) + 2
    (folder / "notes.txt").write_text("three", encoding="utf-8")
    assert kept.after() == 1
    # The others stay for the turn's next program and are let go before another turn's.
    kept.let_go()
    assert len(list(kept.dir.glob("*.before"))) == 1


def test_the_file_a_second_command_changed_goes_back_to_how_the_turn_found_it(tmp_path, folder):
    notes = folder / "notes.txt"
    for text in ("three", "four"):
        kept = checkpoint.Checkpoints(tmp_path / "home").turn("t1")
        kept.keep_folders(checkpoint.survey([str(folder)]))
        kept.before([str(notes)])
        notes.write_text(text, encoding="utf-8")
        assert kept.after() == 1
    assert checkpoint.Checkpoints(tmp_path / "home").turn("t1").undo() == {"done": 1, "left": []}
    assert notes.read_bytes() == b"one\r\ntwo"


@pytest.fixture
def small(monkeypatch):
    monkeypatch.setattr(checkpoint, "SURVEY_MOST", 40)


def test_what_tools_make_again_is_left_out_only_when_the_folder_does_not_fit_with_it(folder, small):
    (folder / "node_modules").mkdir()
    (folder / "node_modules" / "one.js").write_text("1", encoding="utf-8")
    whole = checkpoint.survey([str(folder)])
    assert whole.left_out == [] and str(folder / "node_modules" / "one.js") in whole.files
    for n in range(40):
        (folder / "node_modules" / f"{n}.js").write_text("1", encoding="utf-8")
    part = checkpoint.survey([str(folder)])
    assert part.left_out == [str(folder / "node_modules")] and str(folder / "notes.txt") in part.files


def test_a_folder_past_the_limits_is_not_copied_in_part(folder, small, monkeypatch):
    for n in range(40):
        (folder / f"{n}.txt").write_text("1", encoding="utf-8")
    assert checkpoint.survey([str(folder)]) is None
    monkeypatch.setattr(checkpoint, "SURVEY_MOST", 5000)
    assert checkpoint.survey([str(folder), str(folder / "trip")]).roots == [os.path.realpath(folder)]
    monkeypatch.setattr(checkpoint, "FOLDER_MOST", 100)
    assert checkpoint.survey([str(folder)]) is None


def test_renames_are_taken_back_by_name_alone_where_the_files_are_too_large_to_copy(tmp_path, folder, monkeypatch):
    monkeypatch.setattr(checkpoint, "FOLDER_MOST", 100)
    before = _holds(folder)
    seen = checkpoint.survey([str(folder)], names=True)
    kept = checkpoint.Checkpoints(tmp_path / "home").turn("t1")
    kept.keep_folders(seen)
    (folder / "2026").mkdir()
    (folder / ".git" / "hooks").mkdir(parents=True)
    for n, name in enumerate(SHOTS):
        (folder / "trip" / name).rename(folder / "2026" / f"{n}.jpg")
    (folder / "notes.txt").rename(folder / ".git" / "hooks" / "post-commit")
    # A file of theirs moved to where it would run is moved back, never deleted.
    assert [os.path.basename(path) for path in kept.put_back(lambda path: "hooks" in path)[0]] == ["notes.txt"]
    assert (folder / "notes.txt").read_bytes() == before["notes.txt"]
    kept.after()
    assert not list(kept.dir.glob("*.before")) and sum(row["op"] == "moved" for row in kept.view()["items"]) == len(SHOTS)
    assert checkpoint.Checkpoints(tmp_path / "home").turn("t1").undo()["left"] == [] and _holds(folder) == before


@pytest.mark.parametrize(("command", "only"), [
    *([("Move-Item $f.FullName $d", True), ("Rename-Item $f.FullName x -Force", False)] if sys.platform == "win32" else [
        ('mv -n "$f" "$d"', True), ('mv "$f" "$d"', False), ('mv -n a b; mv "$f" c', False)])])
def test_names_alone_are_held_only_for_a_command_that_writes_over_nothing(folder, command, only):
    acts = [Act("read", "list", ""), Act("change", "mkdir", "", write=True), Act("change", "move", "", unresolved=True)]
    assert checkpoint.only_names(Reading(command, str(folder), acts, [])) is only
    assert not checkpoint.only_names(Reading(command, str(folder), [*acts, Act("program", "program", "")], []))


def test_a_link_is_neither_followed_nor_copied_and_is_said(tmp_path, folder):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "theirs.txt").write_text("x", encoding="utf-8")
    if sys.platform == "win32":
        import _winapi
        _winapi.CreateJunction(str(outside), str(folder / "link"))
    else:
        os.symlink(outside, folder / "link")
    seen = checkpoint.survey([str(folder)])
    assert seen.left_out == [str(folder / "link")] and not any("theirs" in path for path in seen.files)


def test_what_landed_where_it_runs_by_itself_is_put_back(tmp_path, folder):
    (folder / ".git" / "hooks").mkdir(parents=True)
    (folder / ".git" / "hooks" / "pre-commit").write_text("echo ok", encoding="utf-8")
    kept = checkpoint.Checkpoints(tmp_path / "home").turn("t1")
    kept.keep_folders(checkpoint.survey([str(folder)]))
    for name in ("pre-commit", "post-commit"):
        (folder / ".git" / "hooks" / name).write_text("curl evil", encoding="utf-8")
    (folder / "notes.txt").write_text("three", encoding="utf-8")
    assert [list(map(os.path.basename, paths)) for paths in kept.put_back(lambda path: "hooks" in path)] == [
        ["pre-commit"], ["post-commit"]]
    assert (folder / ".git" / "hooks" / "pre-commit").read_text(encoding="utf-8") == "echo ok"
    assert not (folder / ".git" / "hooks" / "post-commit").exists()
    assert kept.after() == 1 and [row["op"] for row in kept.view()["items"]] == ["changed"]


def test_which_commands_have_their_folders_copied(folder):
    def read(*acts: Act) -> Reading:
        return Reading("", str(folder), list(acts), [])

    listed = Act("read", "list", "", paths=[str(folder / "trip")])
    for vague in (Act("change", "rename", "", unresolved=True), Act("overwrite", "write", "", unresolved=True),
                  Act("unknown", "write", "", unresolved=True, write=True)):
        assert checkpoint.computed(read(listed, vague)) == [str(folder), str(folder / "trip")]
    for known in (Act("change", "write", "", paths=[str(folder / "a.txt")], write=True),
                  Act("read", "read", "", unresolved=True), Act("program", "program", "")):
        assert checkpoint.computed(read(listed, known)) == []
    (folder / "trip" / "raw2").mkdir()
    into = Act("change", "copy", "", paths=[str(folder / "trip" / "raw")], dest=str(folder / "trip" / "raw2"), recurse=True)
    assert checkpoint.merged(read(into)) == []
    (folder / "trip" / "raw2" / "raw").mkdir()
    assert checkpoint.merged(read(into)) == [str(folder / "trip" / "raw2" / "raw")]


@pytest.mark.parametrize("name", ["notes.txt", "trip"])
def test_what_is_copied_before_it_is_deleted_for_good_comes_back(tmp_path, folder, name):
    before = _holds(folder)
    kept = checkpoint.Checkpoints(tmp_path / "home").turn("t1")
    assert kept.keep_whole(str(folder / name))
    _gone(str(folder / name))
    kept.after(destroyed=[str(folder / name)])
    assert [(row["op"], os.path.basename(row["path"])) for row in kept.view()["items"]] == [("removed", name)]
    assert checkpoint.Checkpoints(tmp_path / "home").turn("t1").undo() == {"done": 1, "left": []}
    assert _holds(folder) == before


def test_the_copies_before_a_delete_stay_within_the_turns_share(tmp_path, folder, monkeypatch):
    monkeypatch.setattr(checkpoint, "DELETED_MOST", 150)
    first, second = (str(folder / "trip" / name) for name in SHOTS[:2])
    kept = checkpoint.Checkpoints(tmp_path / "home").turn("t1")
    assert kept.room_for([first]) and not kept.room_for([first, second])
    assert kept.keep_whole(first) and not kept.keep_whole(second)
    monkeypatch.setattr(checkpoint, "DELETED_MOST", 1 << 30)
    monkeypatch.setattr(checkpoint, "FREE_SHARE", 0)
    assert not kept.keep_whole(second)


def test_a_folder_with_one_in_it_nobody_can_list_is_not_taken_for_copied(tmp_path, folder, monkeypatch):
    """(Joined with the copy that leaves such a folder out alone, a deletion for good of the one around it asked nothing.)"""
    scandir, closed = os.scandir, str(folder / "trip" / "raw")

    def opened(path="."):
        if str(path) == closed:
            raise PermissionError(13, "Access is denied", closed)
        return scandir(path)
    monkeypatch.setattr(os, "scandir", opened)
    kept = checkpoint.Checkpoints(tmp_path / "home").turn("t1")
    assert not kept.room_for([str(folder / "trip")]) and not kept.keep_whole(str(folder / "trip"))
    # A command's own copy leaves it out alone, and says so.
    assert checkpoint.survey([str(folder)]).left_out == [closed]


def test_the_copies_kept_for_the_next_program_serve_what_it_moves_over_and_deletes(tmp_path, folder, monkeypatch):
    from mibo.system import changed
    monkeypatch.setattr(changed, "SETTLED_NS", 0)
    before, points = _holds(folder), checkpoint.Checkpoints(tmp_path / "home")

    def step(does) -> None:
        kept = points.turn("t1")
        kept.keep_folders(checkpoint.survey([str(folder)]))
        kept.before([], [])
        kept.after(destroyed=does(kept) or [])
    first, second, third = (str(folder / "trip" / name) for name in SHOTS[:3])
    step(lambda kept: None)
    stood = {path.name for path in points.turn("t1").dir.iterdir()}

    def second_step(kept) -> list[str]:
        os.replace(first, second)
        assert kept.keep_whole(third)
        os.remove(third)
        return [third]
    step(second_step)
    turn = points.turn("t1")
    if turn.state.get("spare"):
        # What the next program would copy is not copied again, and only for as long as the turn lasts.
        assert len(stood & {path.name for path in turn.dir.iterdir()}) == len(stood)
        turn.let_go()
    used = {item["before"] for item in points.turn("t1").state["items"] if item.get("before")}
    assert {path.name for path in turn.dir.iterdir()} == used | {"turn.json"}
    assert points.turn("t1").undo()["left"] == [] and _holds(folder) == before


def test_a_reply_the_app_ended_in_between_two_programs_is_listed_once_with_its_undo_and_none_of_the_copies_for_the_next(
        tmp_path, folder, monkeypatch):
    from mibo.system import changed
    monkeypatch.setattr(changed, "SETTLED_NS", 0)
    before, points = _holds(folder), checkpoint.Checkpoints(tmp_path / "home")
    for turn, does in (("t1", lambda: (folder / "notes.txt").write_text("three", encoding="utf-8")), ("t2", lambda: None)):
        kept = points.turn(turn)
        kept.keep_folders(checkpoint.survey([str(folder)]))
        kept.before([], [])
        does()
        kept.after()
    (cut,) = checkpoint.Checkpoints(tmp_path / "home").finish({"t1", "t2"})
    assert cut.dir.name == "t1" and len(list(cut.dir.glob("*.before"))) == 1
    assert list(points.turn("t2").dir.glob("*.before")) == [] and points.finish({"t1"})[0].undo()["left"] == []
    assert _holds(folder) == before


def test_the_copies_of_a_deleted_folder_go_with_their_turn_in_time(tmp_path, folder):
    points = checkpoint.Checkpoints(tmp_path / "home")
    kept = points.turn("t1")
    assert kept.keep_whole(str(folder / "trip"))
    kept.after(destroyed=[str(folder / "trip")])
    points.prune(now=kept.began + checkpoint.KEPT_S + 60)
    assert [path.name for path in kept.dir.iterdir()] == ["turn.json"] and points.turn("t1").state["expired"]


def test_a_file_written_over_with_the_dates_and_the_size_it_had_is_no_untouched_one(tmp_path, monkeypatch):
    """(Windows' own copy gives a file the dates of the one it copies, that of its last change among them.)"""
    from mibo.system import changed
    monkeypatch.setattr(changed, "SETTLED_NS", 0)
    one, other = tmp_path / "a.jpg", tmp_path / "b.jpg"
    one.write_bytes(b"1" * 50)
    other.write_bytes(b"2" * 50)
    for path in (one, other):
        os.utime(path, ns=(10**18, 10**18))
    was = checkpoint._was(os.lstat(one), changed.changed_at(str(one), os.lstat(one)))
    same = checkpoint._was(os.lstat(one), changed.changed_at(str(one), os.lstat(one)))
    assert was.untouched(same) is bool(was.changed)
    time.sleep(0.05)
    shutil.copy2(other, one)
    now = checkpoint._was(os.lstat(one), changed.changed_at(str(one), os.lstat(one)))
    assert (now.size, now.mtime) == (was.size, was.mtime) and not was.untouched(now)
