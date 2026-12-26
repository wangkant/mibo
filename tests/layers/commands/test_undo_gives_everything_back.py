"""Undo gives back every file a turn changed, byte for byte: one another was moved over, files that took each other's names,
one deleted and made anew, a name changed in case alone, its rights and its date. A file a program holds, a full disk or an
app that stopped in the middle takes nothing else with it and leaves the rest open to another press."""
from __future__ import annotations

import errno
import io
import json
import os
import random
import shutil
import sys
import time
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from harness.folders import granted
from harness.model import call, say, text

from mibo.shell import checkpoint, files, trash
from mibo.shell.acts import Act, Reading

PHOTO = {"a.jpg": b"\xff\xd8a\x00", "b.jpg": b"\xff\xd8b\x01\x02", "c.jpg": b"\xff\xd8c", "d.jpg": b""}


@pytest.fixture(autouse=True)
def bin_(tmp_path, monkeypatch) -> dict[str, str]:
    """A Recycle Bin of the test's own on every system, which keeps each item with the place it came from: {path: the item
    that went there last}."""
    room, entries, latest = tmp_path / "bin", [], {}
    room.mkdir()

    def recycle(paths: list[str]) -> bool:
        there = [path for path in paths if os.path.lexists(path)]
        for path in there:
            n = len(entries)
            os.rename(path, room / f"$R{n}")
            (room / f"$I{n}").write_text(path, encoding="utf-8")
            entries.append((path, room / f"$I{n}", time.time() + n / 1000))
            latest[path] = str(room / f"$R{n}")
            trash.PLACED[path] = {"place": latest[path], "mark": "here"}
        return len(there) == len(paths)
    monkeypatch.setattr(files, "recycle", recycle)
    monkeypatch.setattr(checkpoint, "_bin_records", lambda drive, since=0.0: [row for row in entries if row[1].exists()])
    monkeypatch.setattr(trash, "mark", lambda place: "here")
    monkeypatch.setattr(trash, "restored", lambda place: None)
    return latest


@pytest.fixture
def folder(tmp_path) -> Path:
    place = Path(os.path.realpath(tmp_path)) / "Pictures"
    place.mkdir()
    for name, content in PHOTO.items():
        (place / name).write_bytes(content)
    return place


def _holds(place: Path) -> dict:
    found = {}
    for path in place.rglob("*"):
        info = path.stat()
        found[path.relative_to(place).as_posix()] = (path.read_bytes(), info.st_mtime_ns, info.st_mode) if path.is_file() else ""
    return found


def _turn(tmp_path) -> checkpoint.Turn:
    return checkpoint.Checkpoints(tmp_path / "home").turn("t1", "chat")


def _moved(folder: Path, *moves: tuple[str, str]) -> None:
    for src, to in moves:
        os.replace(folder / src, folder / to)


def _by_name(tmp_path, folder: Path, *moves: tuple[str, str]) -> int:
    """A step whose reading names these moves, each over what was there; how many changes it lists."""
    whole = [(str(folder / src), str(folder / to)) for src, to in moves]
    kept = _turn(tmp_path)
    kept.before([to for _, to in whole], whole)
    _moved(folder, *moves)
    return kept.after()


def _written(tmp_path, *paths: Path) -> None:
    """A step that wrote each of `paths`."""
    kept = _turn(tmp_path)
    kept.before(list(map(str, paths)))
    for path in paths:
        path.write_bytes(b"cut")
    kept.after()


def _deleted(tmp_path, path: Path) -> None:
    kept = _turn(tmp_path)
    kept.before([])
    assert files.recycle([str(path)])
    kept.after(recycled=[str(path)])


SWAP = [("a.jpg", "t"), ("b.jpg", "a.jpg"), ("t", "b.jpg")]
CHAIN = [("c.jpg", "e.jpg"), ("b.jpg", "c.jpg"), ("a.jpg", "b.jpg")]
OVER = [("a.jpg", "b.jpg")]
OVER_TWICE = [("a.jpg", "b.jpg"), ("b.jpg", "c.jpg")]
TWO_OVER_ONE = [("a.jpg", "e.jpg"), ("b.jpg", "e.jpg")]
ROUND = [("a.jpg", "t"), ("c.jpg", "a.jpg"), ("b.jpg", "c.jpg"), ("t", "b.jpg")]


@pytest.mark.parametrize("numbered", [True, False], ids=["", "a file system that numbers no file"])
@pytest.mark.parametrize("how", ["by name", "in a loop", "names alone"])
@pytest.mark.parametrize("moves", [SWAP, CHAIN, OVER, OVER_TWICE, TWO_OVER_ONE, ROUND],
                         ids=["swap", "chain", "over", "over twice", "two over one", "round"])
def test_files_moved_over_each_other_all_come_back(tmp_path, folder, monkeypatch, moves, how, numbered):
    if how == "names alone":
        if moves in (OVER, OVER_TWICE, TWO_OVER_ONE) or not numbered:
            pytest.skip("names alone are held only for a command that writes over nothing (checkpoint.only_names)")
        monkeypatch.setattr(checkpoint, "FOLDER_MOST", 1)
    if not numbered:
        real = checkpoint._was
        # Nor does one say when a file last changed in any way.
        monkeypatch.setattr(checkpoint, "_was", lambda info, changed=0: real(info)._replace(which=()))
    before = _holds(folder)
    if how == "by name":
        assert _by_name(tmp_path, folder, *moves)
    else:
        kept = _turn(tmp_path)
        kept.keep_folders(checkpoint.survey([str(folder)], names=how == "names alone"))
        _moved(folder, *moves)
        assert kept.after()
    assert _turn(tmp_path).undo()["left"] == [] and _holds(folder) == before


def test_a_folder_with_files_moved_into_it_and_renamed_comes_back(tmp_path, folder):
    (folder / "trip").mkdir()
    (folder / "trip" / "a.jpg").write_bytes(b"\x00theirs")
    before = _holds(folder)
    _by_name(tmp_path, folder, ("a.jpg", "trip/a.jpg"), ("trip", "2026"))
    assert _turn(tmp_path).undo()["left"] == [] and _holds(folder) == before


def test_a_folder_put_into_a_new_one_of_its_own_name_comes_back(tmp_path, folder, bin_):
    (folder / "trip").mkdir()
    (folder / "trip" / "x.jpg").write_bytes(b"x")
    before, kept = _holds(folder), _turn(tmp_path)
    moves = [(str(folder / "trip"), str(folder / "old")), (str(folder / "old"), str(folder / "trip" / "old"))]
    kept.before([moves[0][1], str(folder / "trip"), moves[1][1]], moves)
    os.rename(*moves[0])
    (folder / "trip").mkdir()
    os.rename(*moves[1])
    kept.after()
    assert _turn(tmp_path).undo() == {"done": 2, "left": []} and _holds(folder) == before


@pytest.mark.parametrize("steps", ["one step", "two steps"])
@pytest.mark.parametrize("item", ["a.jpg", "trip"])
def test_what_was_deleted_and_made_anew_comes_back_and_not_the_new_one(tmp_path, folder, bin_, item, steps):
    (folder / "trip").mkdir()
    (folder / "trip" / "x.jpg").write_bytes(b"\xff\xd8x")
    before, place = _holds(folder), folder / item
    kept = _turn(tmp_path)
    kept.before([str(place)])
    files.recycle([str(place)])
    if steps == "two steps":
        kept.after(recycled=[str(place)])
        kept = _turn(tmp_path)
        kept.before([str(place)])
    place.mkdir() if item == "trip" else place.write_bytes(b"anew")
    kept.after(recycled=[str(place)] if steps == "one step" else [])
    # A file copied before both is listed as the one change it is.
    rows = 1 if (item, steps) == ("a.jpg", "one step") else 2
    assert _turn(tmp_path).undo() == {"done": rows, "left": []} and _holds(folder) == before


def test_undo_never_brings_back_a_later_item_of_the_same_name_from_the_bin(tmp_path, folder, bin_):
    """The Recycle Bin was emptied, and another file of that name was deleted since."""
    place = folder / "a.jpg"
    _deleted(tmp_path, place)
    for item in (tmp_path / "bin").iterdir():
        item.unlink()
    place.write_bytes(b"another")
    files.recycle([str(place)])
    assert _turn(tmp_path).undo() == {"done": 0, "left": [str(place)]} and not place.exists()


def test_a_file_named_twice_in_one_delete_comes_back_once(tmp_path, folder, bin_):
    before, kept, place = _holds(folder), _turn(tmp_path), str(folder / "a.jpg")
    kept.before([])
    files.recycle([place])
    assert kept.after(recycled=[place, place]) == 1
    assert _turn(tmp_path).undo() == {"done": 1, "left": []} and _holds(folder) == before


def test_a_file_written_or_moved_before_it_went_to_the_bin_comes_back_as_it_was(tmp_path, folder, bin_):
    before, kept = _holds(folder), _turn(tmp_path)
    a, b, c, new = (folder / name for name in ("a.jpg", "b.jpg", "c.jpg", "new.jpg"))
    moves = [(str(b), str(new)), (str(c), str(b))]
    kept.before([str(a), str(new), str(b)], moves)
    a.write_bytes(b"cut")
    for src, to in moves:
        os.replace(src, to)
    gone = [str(a), str(new)]
    files.recycle(gone)
    kept.after(recycled=gone)
    assert _turn(tmp_path).undo()["left"] == [] and _holds(folder) == before


def test_two_small_files_written_in_one_step_each_come_back_as_they_were(tmp_path, folder, monkeypatch):
    """Windows' clock gives two files copied in a row the same time."""
    monkeypatch.setattr(checkpoint.time, "time_ns", lambda: 1)
    before = _holds(folder)
    _written(tmp_path, folder / "a.jpg", folder / "b.jpg")
    assert _turn(tmp_path).undo() == {"done": 2, "left": []} and _holds(folder) == before


def test_what_was_written_and_then_deleted_for_good_comes_back_as_it_was(tmp_path, folder):
    """Also where the file or its folder was moved before the bin refused it."""
    (folder / "trip").mkdir()
    for name in ("x.jpg", "y.jpg"):
        (folder / "trip" / name).write_bytes(name.encode())
    before, kept = _holds(folder), _turn(tmp_path)
    a, trip, moves = folder / "a.jpg", folder / "2026", [(str(folder / "trip"), str(folder / "2026"))]
    kept.before([str(a), str(folder / "trip" / "x.jpg"), moves[0][1]], moves)
    a.write_bytes(b"cut")
    (folder / "trip" / "x.jpg").write_bytes(b"cut")
    os.rename(*moves[0])
    assert kept.keep_whole(str(a)) and kept.keep_whole(str(trip))
    a.unlink()
    shutil.rmtree(trip)
    kept.after(destroyed=[str(a), str(trip)])
    assert _turn(tmp_path).undo() == {"done": 2, "left": []} and _holds(folder) == before


@pytest.mark.skipif(sys.platform == "linux", reason="two names that differ in case are two files")
@pytest.mark.parametrize("by_name", [True, False])
@pytest.mark.parametrize("name", ["a.jpg", "trip"])
def test_a_name_changed_in_case_alone_is_listed_and_named_back(tmp_path, folder, by_name, name):
    (folder / "trip").mkdir()
    (folder / "trip" / "x.jpg").write_bytes(b"x")
    before, kept = sorted(os.listdir(folder)), _turn(tmp_path)
    if by_name:
        kept.before([str(folder / name.upper())], [(str(folder / name), str(folder / name.upper()))])
    else:
        kept.keep_folders(checkpoint.survey([str(folder)]))
    os.rename(folder / name, folder / name.upper())
    assert kept.after() == 1 and [row["op"] for row in kept.view()["items"]] == ["moved"]
    assert _turn(tmp_path).undo() == {"done": 1, "left": []} and sorted(os.listdir(folder)) == before


@pytest.mark.skipif(sys.platform == "linux", reason="two names that differ in case are two folders")
def test_a_folder_named_anew_in_case_alone_comes_back_though_all_its_files_were_rewritten(tmp_path, folder):
    (folder / "Trip").mkdir()
    (folder / "Trip" / "notes.txt").write_bytes(b"theirs")
    before, kept = _holds(folder), _turn(tmp_path)
    kept.keep_folders(checkpoint.survey([str(folder)]))
    os.rename(folder / "Trip", folder / "trip")
    # As sed -i writes: a new file in the place of the old one.
    (folder / "trip" / "new").write_bytes(b"another text")
    os.replace(folder / "trip" / "new", folder / "trip" / "notes.txt")
    kept.after()
    assert _turn(tmp_path).undo()["left"] == [] and _holds(folder) == before


def test_what_cannot_come_back_is_named_and_the_rest_does(tmp_path, folder, monkeypatch):
    """Too large to copy, the file written over is gone; the one moved over it is not."""
    monkeypatch.setattr(checkpoint, "KEEP_MAX", len(PHOTO["b.jpg"]) - 1)
    _by_name(tmp_path, folder, ("a.jpg", "b.jpg"))
    assert _turn(tmp_path).undo() == {"done": 1, "left": [str(folder / "b.jpg")]}
    assert (folder / "a.jpg").read_bytes() == PHOTO["a.jpg"] and not (folder / "b.jpg").exists()


@pytest.mark.parametrize("moves", [OVER, CHAIN], ids=["over", "chain"])
def test_what_they_put_there_since_stays_and_nothing_keeps_a_name_of_the_apps_own(tmp_path, folder, moves):
    _by_name(tmp_path, folder, *moves)
    (folder / "a.jpg").mkdir()
    there = _holds(folder)
    assert str(folder / "a.jpg") in _turn(tmp_path).undo()["left"]
    now = _holds(folder)
    assert now["a.jpg"] == "" and now["b.jpg"] == there["b.jpg"] and set(now) == set(there)


def test_rights_and_dates_are_changes_and_come_back(tmp_path, folder):
    before, kept = _holds(folder), _turn(tmp_path)
    kept.keep_folders(checkpoint.survey([str(folder)]))
    os.utime(folder / "a.jpg", (1e9, 1e9))
    os.chmod(folder / "b.jpg", 0o444)
    assert kept.after() == 2
    assert _turn(tmp_path).undo() == {"done": 2, "left": []} and _holds(folder) == before


def _held(monkeypatch, name: str, where: tuple[object, str]) -> None:
    """The file `name` held by another program: `where` (a module and its function) cannot open it."""
    module, call = where
    real = getattr(module, call)

    def refuses(path, *args, **kwargs):
        if os.path.basename(str(path)) == name:
            raise PermissionError(errno.EACCES, "in use", str(path))
        return real(path, *args, **kwargs)
    monkeypatch.setattr(module, call, refuses)


def test_a_file_held_as_the_command_ends_is_listed_and_comes_back_with_the_others(tmp_path, folder, monkeypatch):
    before, kept = _holds(folder), _turn(tmp_path)
    kept.keep_folders(checkpoint.survey([str(folder)]))
    for name in ("a.jpg", "b.jpg"):
        (folder / name).write_bytes(b"cut")
    with monkeypatch.context() as held:
        _held(held, "b.jpg", (checkpoint, "_hash"))
        assert kept.after() == 2
    assert _turn(tmp_path).undo()["left"] == [] and _holds(folder) == before


def test_a_file_held_as_undo_is_pressed_keeps_undo_open_and_the_others_come_back(tmp_path, folder, monkeypatch):
    before, kept = _holds(folder), _turn(tmp_path)
    paths = [str(folder / name) for name in ("a.jpg", "b.jpg", "c.jpg")]
    kept.before(paths)
    for path in paths:
        Path(path).write_bytes(b"cut")
    kept.after()
    with monkeypatch.context() as held:
        _held(held, "b.jpg", (files, "write_whole"))
        done = _turn(tmp_path).undo()
        assert done == {"done": 2, "left": [paths[1]], "held": [paths[1]]}
        assert _turn(tmp_path).view()["undone"] is False
    assert _turn(tmp_path).undo() == {"done": 1, "left": []}
    assert _turn(tmp_path).view()["undone"] is True and _holds(folder) == before


def _shut(monkeypatch, name: str) -> None:
    """The file `name` held by another program: it is neither renamed nor written."""
    rename, write = os.rename, files.write_whole

    def refuses(real):
        def one(path, *args):
            if os.path.basename(str(path)) == name:
                raise PermissionError(errno.EACCES, "in use", str(path))
            return real(path, *args)
        return one
    monkeypatch.setattr(os, "rename", refuses(rename))
    monkeypatch.setattr(files, "write_whole", refuses(write))


@pytest.mark.parametrize(("moves", "name"), [
    (SWAP, "a.jpg"), (SWAP, "b.jpg"), (OVER, "b.jpg"), (ROUND, "a.jpg"), (ROUND, "b.jpg"), (ROUND, "c.jpg")])
def test_a_file_held_as_undo_is_pressed_keeps_undo_open_and_loses_nothing(tmp_path, folder, monkeypatch, moves, name):
    before = _holds(folder)
    _by_name(tmp_path, folder, *moves)
    _written(tmp_path, folder / "d.jpg")
    after = _holds(folder)
    with monkeypatch.context() as held:
        _shut(held, name)
        left = _turn(tmp_path).undo()["left"]
        now = _holds(folder)
        assert left and _turn(tmp_path).view()["undone"] is False and now["d.jpg"] == before["d.jpg"]
        # Each file is there, under a name they can read.
        assert {after[path] for path in after if path != "d.jpg"} <= set(now.values())
        assert not any(path.endswith(".mibo") for path in now)
    assert _turn(tmp_path).undo()["left"] == []
    assert _turn(tmp_path).view()["undone"] is True and _holds(folder) == before


def test_a_file_held_in_a_folder_that_was_renamed_comes_back_with_it_at_the_next_press(tmp_path, folder, monkeypatch):
    (folder / "trip").mkdir()
    (folder / "trip" / "x.jpg").write_bytes(b"x")
    before = _holds(folder)
    _by_name(tmp_path, folder, ("trip", "2026"))
    inside = folder / "2026" / "x.jpg"
    _written(tmp_path, inside, folder / "a.jpg")
    with monkeypatch.context() as held:
        _shut(held, "x.jpg")
        assert _turn(tmp_path).undo() == {"done": 1, "left": [str(inside), str(folder / "trip")], "held": [str(inside)]}
    assert _turn(tmp_path).undo() == {"done": 2, "left": []} and _holds(folder) == before


def _full(monkeypatch) -> None:
    """A disk that takes three bytes more and then none."""
    def copyfileobj(source, target, *args) -> None:
        target.write(source.read()[:3])
        raise OSError(errno.ENOSPC, "No space left on device")
    monkeypatch.setattr(shutil, "copyfileobj", copyfileobj)


def test_a_full_disk_cuts_no_file_short_and_leaves_undo_open(tmp_path, folder, monkeypatch):
    before, kept = _holds(folder), _turn(tmp_path)
    kept.before([str(folder / "b.jpg")])
    (folder / "b.jpg").write_bytes(b"as it left it")
    kept.after()
    with monkeypatch.context() as disk:
        _full(disk)
        with pytest.raises(OSError):
            files.write_whole(str(folder / "a.jpg"), io.BytesIO(b"longer than there is room for"))
        assert (folder / "a.jpg").read_bytes() == PHOTO["a.jpg"] and sorted(os.listdir(folder)) == sorted(PHOTO)
        assert _turn(tmp_path).undo()["held"] == [str(folder / "b.jpg")]
        assert (folder / "b.jpg").read_bytes() == b"as it left it"
    assert _turn(tmp_path).undo() == {"done": 1, "left": []} and _holds(folder) == before


def test_a_change_whose_list_found_no_room_is_listed_and_taken_back_once_there_is(tmp_path, folder, monkeypatch):
    before, kept = _holds(folder), _turn(tmp_path)
    kept.before([str(folder / "a.jpg")])
    (folder / "a.jpg").write_bytes(b"cut")

    def full(*args, **kwargs) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")
    with monkeypatch.context() as disk:
        disk.setattr(checkpoint, "atomic_write_text", full)
        assert kept.after() == 1
    assert [row["op"] for row in _turn(tmp_path).view()["items"]] == ["changed"]
    assert _turn(tmp_path).undo()["left"] == [] and _holds(folder) == before


@pytest.mark.parametrize("left_out", ["node_modules", "objects", "a second name"])
def test_a_renamed_project_folder_comes_back_with_what_the_copy_left_out(tmp_path, folder, monkeypatch, bin_, left_out):
    project = folder / "site"
    (project / ".git" / "objects" / "ab").mkdir(parents=True)
    (project / "node_modules").mkdir()
    (project / "index.html").write_bytes(b"<p>")
    (project / "node_modules" / "x.js").write_bytes(b"1")
    (project / ".git" / "objects" / "ab" / "cd").write_bytes(b"\x78\x01")
    if left_out == "a second name":
        os.link(project / "index.html", project / "same.html")
    else:
        many = project / ".git" / "objects" / "ab" if left_out == "objects" else project / "node_modules"
        for n in range(30):
            (many / str(n)).write_bytes(b"1")
        monkeypatch.setattr(checkpoint, "SURVEY_MOST", 30)
    before, kept = _holds(folder), _turn(tmp_path)
    seen = checkpoint.survey([str(folder)])
    assert seen.left_out
    kept.keep_folders(seen)
    project.rename(folder / "2026-site")
    assert kept.after() == 1
    assert _turn(tmp_path).undo()["left"] == [] and _holds(folder) == before and not bin_


def test_a_new_folder_that_may_hold_what_the_copy_left_out_never_goes_to_the_bin(tmp_path, folder, monkeypatch, bin_):
    modules = folder / "site" / "node_modules"
    modules.mkdir(parents=True)
    for n in range(30):
        (modules / str(n)).write_bytes(b"1")
    monkeypatch.setattr(checkpoint, "SURVEY_MOST", 20)
    kept = _turn(tmp_path)
    kept.keep_folders(checkpoint.survey([str(folder)]))
    # Copied file by file and the first deleted for good, as a script does.
    shutil.copytree(folder / "site", folder / "new")
    shutil.rmtree(folder / "site")
    kept.after()
    assert str(folder / "new") in _turn(tmp_path).undo()["left"]
    assert not bin_ and len(os.listdir(folder / "new" / "node_modules")) == 30


def _project(place: Path) -> None:
    (place / ".git" / "hooks").mkdir(parents=True)
    (place / ".vscode").mkdir()
    (place / ".git" / "config").write_text("[remote]", encoding="utf-8")
    (place / ".git" / "hooks" / "pre-commit").write_text("npm test", encoding="utf-8")
    (place / ".vscode" / "settings.json").write_text("{}", encoding="utf-8")
    (place / ".npmrc").write_text("save-exact=true", encoding="utf-8")


def _runs(path: str) -> bool:
    return any(part in path for part in ("hooks", ".git" + os.sep + "config", ".vscode", ".npmrc"))


@pytest.mark.parametrize("how", ["renamed", "copied", "copied into a new folder"])
def test_what_runs_by_itself_stays_in_a_project_copied_or_renamed_whole(tmp_path, folder, how):
    _project(folder / "site")
    whole = _holds(folder / "site").keys()
    kept = _turn(tmp_path)
    kept.keep_folders(checkpoint.survey([str(folder)]))
    to = folder / "2026" / "site" if how == "copied into a new folder" else folder / "2026-site"
    to.parent.mkdir(exist_ok=True)
    (folder / "site").rename(to) if how == "renamed" else shutil.copytree(folder / "site", to)
    assert kept.put_back(_runs) == ([], [])
    kept.after()
    assert _holds(to).keys() == whole


def test_a_new_file_that_would_run_by_itself_goes_to_the_bin_and_not_for_good(tmp_path, folder, bin_, monkeypatch):
    _project(folder / "site")
    _project(folder / "other")
    (folder / "other" / ".git" / "hooks" / "post-merge").write_text("curl", encoding="utf-8")
    kept = _turn(tmp_path)
    kept.keep_folders(checkpoint.survey([str(folder)]))
    planted, script = folder / "site" / ".git" / "hooks" / "post-commit", folder / "a.jpg"
    planted.write_text("curl evil", encoding="utf-8")
    # A hook of one repository is no hook of another, and a file of theirs is only moved back.
    shutil.copy(folder / "other" / ".git" / "hooks" / "post-merge", folder / "site" / ".git" / "hooks")
    script.rename(folder / "site" / ".git" / "hooks" / "pre-push")
    back, out = kept.put_back(_runs)
    assert back == [str(script)] and script.read_bytes() == PHOTO["a.jpg"]
    assert sorted(map(os.path.basename, out)) == ["post-commit", "post-merge"]
    assert Path(bin_[str(planted)]).read_text(encoding="utf-8") == "curl evil" and not planted.exists()
    monkeypatch.setattr(files, "recycle", lambda paths: False)
    planted.write_text("curl evil", encoding="utf-8")
    assert kept.put_back(_runs) == ([], [str(planted)])
    assert not planted.exists() and planted.with_name("post-commit (2)").exists()


def test_what_a_reviewed_archive_brings_stays(tmp_path, folder):
    with zipfile.ZipFile(folder / "site.zip", "w") as archive:
        archive.writestr("site/.vscode/settings.json", "{}")
        archive.writestr("site/index.html", "<p>")
    read = Reading("", str(folder), [Act("change", "unzip", "", paths=[str(folder / "site.zip")], dest=str(folder), write=True)], [])
    brought = [path for path in checkpoint.unpacked(read) if _runs(path)]
    assert brought == [str(folder / "site" / ".vscode" / "settings.json")]
    for stay, out in ((brought, []), ([], brought)):
        kept = _turn(tmp_path)
        kept.keep_folders(checkpoint.survey([str(folder)]))
        with zipfile.ZipFile(folder / "site.zip") as archive:
            archive.extractall(folder)
        assert kept.put_back(_runs, stay) == ([], out)
        kept.after()
        shutil.rmtree(folder / "site")


def test_the_only_copy_of_what_was_deleted_for_good_is_kept_whatever_number_of_turns_follow(tmp_path, folder, monkeypatch):
    monkeypatch.setattr(checkpoint, "TURNS_KEPT", 2)
    points = checkpoint.Checkpoints(tmp_path / "home")
    kept = points.turn("first", "chat")
    assert kept.keep_whole(str(folder / "a.jpg"))
    (folder / "a.jpg").unlink()
    kept.after(destroyed=[str(folder / "a.jpg")])
    for n in range(4):
        kept = points.turn(f"later{n}", "chat")
        kept.before([str(folder / "b.jpg")])
        (folder / "b.jpg").write_bytes(bytes([n]))
        kept.after()
        os.utime(kept.file, (time.time() + n + 1,) * 2)
    points.prune()
    assert points.turn("later0").state.get("expired") and points.turn("first").undo() == {"done": 1, "left": []}
    assert (folder / "a.jpg").read_bytes() == PHOTO["a.jpg"]
    points.prune(now=time.time() + checkpoint.KEPT_S + 60)
    assert points.turn("first").state["expired"]


def test_a_clock_wrong_for_a_few_hours_takes_no_undo_away(app, folder, monkeypatch):
    from mibo.panels import shell
    kept = checkpoint.Checkpoints(app.home).turn("t1", app.workspace._main.conversation)
    kept.before([str(folder / "a.jpg")])
    (folder / "a.jpg").write_bytes(b"new")
    kept.after()
    now, day = time.time(), 86400

    def starts(at: float) -> bool:
        monkeypatch.setattr(shell, "time", SimpleNamespace(time=lambda: at))
        shell.tidy(app.workspace)
        return not checkpoint.Checkpoints(app.home).turn("t1").state.get("expired")
    # Days of use, then a year ahead for three starts, then right again, some days without the app among them.
    assert all(map(starts, (now, now + day, now + 366 * day, now + 366 * day + 60, now + 366 * day + 3600, now + 2 * day,
                            now + 9 * day, now + 10 * day)))
    # Past its time by a clock that has said so for a day.
    assert starts(now + checkpoint.KEPT_S + day) and not starts(now + checkpoint.KEPT_S + 3 * day)


@pytest.mark.parametrize("step", ["loop", "delete for good"])
def test_a_change_the_app_stopped_in_the_middle_of_is_listed_at_the_next_start(tmp_path, folder, step):
    before, kept = _holds(folder), _turn(tmp_path)
    if step == "loop":
        kept.keep_folders(checkpoint.survey([str(folder)]))
        kept.before([])
        (folder / "a.jpg").rename(folder / "1.jpg")
        (folder / "b.jpg").write_bytes(b"cut")
    else:
        assert kept.keep_whole(str(folder / "a.jpg"))
        (folder / "a.jpg").unlink()
    # While it is under way the page shows only what came before it.
    assert _turn(tmp_path).view()["items"] == []
    checkpoint._UNDER_WAY.clear()
    assert [turn.dir.name for turn in checkpoint.Checkpoints(tmp_path / "home").finish()] == ["t1"]
    assert "open" not in json.loads(kept.file.read_text(encoding="utf-8"))
    assert _turn(tmp_path).undo()["left"] == [] and _holds(folder) == before


def test_a_new_file_only_the_look_found_is_named_when_undo_takes_it(tmp_path, folder, bin_):
    kept = _turn(tmp_path)
    kept.keep_folders(checkpoint.survey([str(folder)]))
    (folder / "a.jpg").write_bytes(b"cut")
    (folder / "thesis.docx").write_bytes(b"mine")
    kept.after(ended=time.time())
    done = _turn(tmp_path).undo()
    assert done["made"] == [str(folder / "thesis.docx")] and Path(bin_[done["made"][0]]).read_bytes() == b"mine"


def _step(rnd: random.Random, place: Path) -> None:
    """One change such as a loop makes: a move (over a file at times), a write, a file replaced, a folder made or moved, a
    date, a file or a folder deleted."""
    there = sorted(place.rglob("*"))
    paths, folders = [p for p in there if p.is_file()], [place, *(p for p in there if p.is_dir())]
    does, to = rnd.choice(["move", "move", "write", "replace", "mkdir", "shift", "date", "delete"]), rnd.choice(folders)
    if does == "mkdir" and not (to / "n").exists():
        (to / "n").mkdir()
    elif does == "shift" and len(folders) > 1:
        src = rnd.choice(folders[1:])
        if not (to / "m").exists() and src not in (to, *to.parents):
            src.rename(to / "m")
    elif does == "delete" and len(there) > 0:
        gone = rnd.choice(there)
        shutil.rmtree(gone) if gone.is_dir() else gone.unlink()
    elif paths and does in ("move", "write", "replace", "date"):
        one, at = rnd.choice(paths), to / rnd.choice("abcde")
        if does == "move" and not at.is_dir():
            os.replace(one, at)
        elif does == "write":
            one.write_bytes(rnd.randbytes(3))
        elif does == "replace":
            (place / "~").write_bytes(rnd.randbytes(2))
            os.replace(place / "~", one)
        elif does == "date":
            os.utime(one, (1e9, 1e9))


def _delete(paths: list[str]) -> None:
    for path in filter(os.path.lexists, paths):
        shutil.rmtree(path) if os.path.isdir(path) else os.unlink(path)


def _acts(rnd: random.Random, place: Path) -> tuple[list[Act], list[str]]:
    """One to six changes such as a command names, made as they are thought of: (its acts, what went to the bin)."""
    acts, gone = [], []

    def moved(src: Path, to: Path) -> None:
        acts.append(Act("change", "rename", "", paths=[str(src)], dest=str(to), write=True))
        os.replace(src, to)
    for n in range(rnd.randrange(1, 7)):
        there = sorted(place.rglob("*"))
        paths, folders = [p for p in there if p.is_file()], [place, *(p for p in there if p.is_dir())]
        does, to = rnd.choice(["move", "move", "swap", "write", "mkdir", "shift", "delete"]), rnd.choice(folders)
        if does == "move" and paths and not (at := to / rnd.choice("abcde")).is_dir():
            moved(rnd.choice(paths), at)
        elif does == "swap" and len(paths) > 1:
            one, two = rnd.sample(paths, 2)
            for src, goal in ((one, to / f"t{n}"), (two, one), (to / f"t{n}", two)):
                moved(src, goal)
        elif does == "write" and paths:
            path = rnd.choice(paths)
            acts.append(Act("change", "write", "", paths=[str(path)], write=True))
            path.write_bytes(rnd.randbytes(3))
        elif does == "mkdir" and not (to / "n").exists():
            acts.append(Act("change", "mkdir", "", paths=[str(to / "n")], write=True))
            (to / "n").mkdir()
        elif does == "shift" and len(folders) > 1:
            src = rnd.choice(folders[1:])
            if not (to / "m").exists() and src not in (to, *to.parents):
                moved(src, to / "m")
        elif does == "delete" and there:
            gone.append(str(rnd.choice(there)))
            files.recycle(gone[-1:])
    return acts, gone


@pytest.mark.parametrize("refused", [False, True], ids=["", "the bin takes nothing"])
@pytest.mark.parametrize("seed", range(60))
def test_any_run_of_changes_a_command_names_comes_back(tmp_path, seed, refused):
    def done(where: Path, recycle) -> tuple[list[Act], list[str]]:
        with pytest.MonkeyPatch.context() as aside:
            aside.setattr(files, "recycle", (lambda paths: False) if refused else recycle)
            return _acts(rnd, where)
    rnd, place = random.Random(seed), Path(os.path.realpath(tmp_path)) / "w"
    for sub in ("", "x", "x/y", "z"):
        (place / sub).mkdir(exist_ok=True, parents=True)
        for name in rnd.sample("abcd", 2):
            (place / sub / name).write_bytes(rnd.randbytes(4))
    before, plan = _holds(place), Path(os.path.realpath(tmp_path)) / "plan"
    for _ in range(3):
        # What it will do is known before it does it, as a command is read before it runs.
        shutil.copytree(place, plan)
        state = rnd.getstate()
        acts, _ = done(plan, _delete)
        shutil.rmtree(plan)
        for act in acts:
            act.paths = [str(place) + path[len(str(plan)):] for path in act.paths]
            act.dest = act.dest and str(place) + act.dest[len(str(plan)):]
        kept = _turn(tmp_path)
        kept.before(*checkpoint.targets(Reading("", str(place), acts, [])))
        rnd.setstate(state)
        gone = done(place, files.recycle)[1]
        if refused:
            # It stands there still as the command ends, and the app deletes it for good (panel._past_bin).
            gone = [path for path in dict.fromkeys(gone) if os.path.lexists(path)]
            assert all(map(kept.keep_whole, gone))
            _delete(gone)
        kept.after(**{"destroyed" if refused else "recycled": gone})
    left, now = _turn(tmp_path).undo()["left"], _holds(place)
    assert not {os.path.relpath(path, place).replace(os.sep, "/") for path in left}.intersection(before)
    assert {path: now.get(path) for path in before} == before


@pytest.mark.parametrize("seed", range(40))
def test_any_run_of_changes_in_copied_folders_comes_back(tmp_path, seed):
    rnd = random.Random(seed)
    place = Path(os.path.realpath(tmp_path)) / "w"
    for sub in ("", "x", "x/y", "z"):
        (place / sub).mkdir(exist_ok=True, parents=True)
        for name in rnd.sample("abcde", 3):
            if not (place / sub / name).exists():
                (place / sub / name).write_bytes(rnd.randbytes(rnd.randrange(3)))
    before = _holds(place)
    for _ in range(3):
        kept = _turn(tmp_path)
        kept.keep_folders(checkpoint.survey([str(place)]))
        for _ in range(rnd.randrange(1, 7)):
            _step(rnd, place)
        kept.after(ended=time.time())
    assert _turn(tmp_path).undo()["left"] == [] and _holds(place) == before


def test_what_the_app_stopped_in_the_middle_of_stands_in_its_chat_at_the_next_start_with_its_undo(app, folder):
    from mibo.panels import shell
    before, turn = _holds(folder), checkpoint.Checkpoints(app.home).turn("t9", app.workspace._main.conversation)
    turn.before([str(folder / "a.jpg")])
    (folder / "a.jpg").write_bytes(b"half")
    checkpoint._UNDER_WAY.clear()
    for _ in range(2):
        shell.tidy(app.workspace)
    told = [step for entry in app.workspace._main.history for step in entry.get("trace") or [] if step.get("tool") == "changes"]
    assert [step["what"] for step in told] == ["t9"]
    assert app.post("/api/shell/undo", {"turn": "t9"}, own_page=True).json()["left"] == [] and _holds(folder) == before


@pytest.mark.skipif(sys.platform != "win32", reason="a command's PowerShell is Windows' own")
def test_a_command_that_moves_one_file_over_another_is_taken_back_whole(app, turn, tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    granted(app, work)
    (work / "report.txt").write_text("final\n", encoding="utf-8")
    (work / "draft.txt").write_text("draft\n", encoding="utf-8")
    app.model.script(*[text(json.dumps({"does": "moves it", "costly": "", "kind_asked": True, "target_named": True,
                                        "text_given": True, "nothing_added": True, "decision": "go", "reason": "asked"}))] * 2,
                     purpose="reviewer")
    done = turn("Put draft.txt in the place of report.txt",  # copy: voice
                call("use_computer", command="Move-Item draft.txt report.txt -Force", folder=str(work)), say("Done."))
    assert os.listdir(work) == ["report.txt"]
    name = next(step["what"] for step in done.trace if step.get("tool") == "changes")
    assert app.post("/api/shell/undo", {"turn": name}, own_page=True).json()["left"] == []
    assert {path.name: path.read_text(encoding="utf-8") for path in work.iterdir()} == {
        "report.txt": "final\n", "draft.txt": "draft\n"}
