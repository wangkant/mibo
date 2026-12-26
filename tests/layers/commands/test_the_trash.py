"""What is deleted on macOS and Linux goes to the Trash and undo brings it back (shell/trash.py). The freedesktop.org
rules are plain file work, read here on every system in a home of the test's own; the calls of macOS and Windows are made
for real on each alone, and macOS's is stood in for elsewhere."""
from __future__ import annotations

import json
import os
import re
import stat
import sys
from pathlib import Path
from urllib.parse import unquote

import pytest
from harness.folders import granted
from harness.model import call, say, text

from mibo.shell import checkpoint, files, trash
from mibo.text import i18n

PASSES = text(json.dumps({"does": "deletes one file", "costly": "", "kind_asked": True, "target_named": True,
                          "text_given": True, "nothing_added": True, "decision": "go", "reason": "They asked for it."}))


@pytest.fixture
def data(tmp_path, monkeypatch):
    """Linux, whose home Trash is under `data`."""
    place = tmp_path / "share"
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("XDG_DATA_HOME", str(place))
    monkeypatch.setattr(trash, "PLACED", {})
    if not hasattr(os, "getuid"):
        monkeypatch.setattr(os, "getuid", lambda: 0, raising=False)
    return place


@pytest.fixture
def work(tmp_path):
    place = tmp_path / "work"
    (place / "old").mkdir(parents=True)
    (place / "a b.txt").write_text("keep me\n", encoding="utf-8")
    (place / "old" / "in.txt").write_text("inside\n", encoding="utf-8")
    return place


def _record(data, name: str) -> dict:
    lines = (data / "Trash" / "info" / f"{name}.trashinfo").read_text(encoding="utf-8").splitlines()
    assert lines[0] == "[Trash Info]"
    return dict(line.split("=", 1) for line in lines[1:])


def test_a_file_and_a_folder_go_to_the_home_trash_with_their_records(data, work):
    paths = [str(work / "a b.txt"), str(work / "old")]
    assert files.recycle(paths) is True
    assert not any(os.path.lexists(p) for p in paths)
    held = data / "Trash" / "files"
    assert (held / "a b.txt").read_text(encoding="utf-8") == "keep me\n" and (held / "old" / "in.txt").exists()
    record = _record(data, "a b.txt")
    assert " " not in record["Path"] and unquote(record["Path"]) == paths[0]
    assert len(record["DeletionDate"]) == len("2026-12-22T10:00:00") and record["DeletionDate"][10] == "T"


def test_two_items_of_one_name_and_one_left_with_no_record_are_all_kept(data, work):
    held = data / "Trash" / "files"
    held.mkdir(parents=True)
    (held / "a b.txt").write_text("somebody's\n", encoding="utf-8")
    for body in ("first", "second"):
        (work / "a b.txt").write_text(body, encoding="utf-8")
        assert files.recycle([str(work / "a b.txt")])
    assert sorted(p.read_text(encoding="utf-8").strip() for p in held.iterdir()) == ["first", "second", "somebody's"]
    assert len(list((data / "Trash" / "info").iterdir())) == 2


def test_a_name_as_long_as_the_system_takes_still_goes(data, work):
    long = work / ("가" * 81 + ".txt")
    long.write_text("x", encoding="utf-8")
    assert files.recycle([str(long)])
    [kept] = (data / "Trash" / "files").iterdir()
    assert len(os.fsencode(kept.name + ".trashinfo")) <= 255 and kept.suffix == ".txt"


def test_undo_brings_back_what_a_turn_deleted_and_takes_its_record_away(data, work, tmp_path):
    kept = checkpoint.Checkpoints(tmp_path / "home").turn("t1")
    paths = [str(work / "a b.txt"), str(work / "old")]
    kept.before([])
    assert files.recycle(paths)
    assert kept.after(recycled=paths) == 2
    # The list says where each lies, for an undo after a restart.
    again = checkpoint.Checkpoints(tmp_path / "home").turn("t1")
    assert again.undo() == {"done": 2, "left": []}
    assert (work / "a b.txt").read_text(encoding="utf-8") == "keep me\n" and (work / "old" / "in.txt").exists()
    assert list((data / "Trash" / "info").iterdir()) == [] and trash.PLACED == {}


@pytest.mark.parametrize("system", ["linux", "darwin"])
def test_undo_never_brings_back_a_later_item_of_the_same_name(data, work, tmp_path, monkeypatch, system):
    """The Trash was emptied, and another file of that name was deleted since."""
    monkeypatch.setattr(sys, "platform", system)
    bin_ = tmp_path / ".Trash"
    bin_.mkdir()

    def moved(path: str) -> str:
        os.replace(path, bin_ / os.path.basename(path))
        return str(bin_ / os.path.basename(path))

    monkeypatch.setattr(trash, "_mac_move", moved)
    monkeypatch.setattr(trash, "_mac_takes", lambda path: True)
    now = iter(["2026-12-22T10:00:00", "2026-12-22T10:05:00"])
    monkeypatch.setattr(trash.time, "strftime", lambda form, *_: next(now))
    kept = checkpoint.Checkpoints(tmp_path / "home").turn("t1")
    path = str(work / "a b.txt")
    assert files.recycle([path])
    kept.after(recycled=[path])
    place = Path(kept.state["items"][0]["place"])
    # The first one's file number stays taken, as macOS never gives one out again.
    os.replace(place, tmp_path / "emptied")
    if system == "linux":
        os.unlink(trash._record(str(place)))
    (work / "a b.txt").write_text("another\n", encoding="utf-8")
    assert files.recycle([path]) and place.read_text(encoding="utf-8") == "another\n"
    assert kept.undo() == {"done": 0, "left": [path]} and not os.path.lexists(path) and place.exists()


def test_undo_takes_away_what_the_turn_made_and_is_done(data, work, tmp_path):
    kept = checkpoint.Checkpoints(tmp_path / "home").turn("t1")
    made = work / "new" / "b.txt"
    kept.before([str(work / "new"), str(made)])
    made.parent.mkdir()
    made.write_text("made\n", encoding="utf-8")
    kept.after()
    assert kept.undo()["left"] == [] and kept.state["undone"] and not made.exists()
    assert (data / "Trash" / "files" / "new").is_dir()


def test_what_macos_does_not_give_back_is_said_to_be_left(data, work, tmp_path, monkeypatch):
    """Its privacy settings may keep the Trash closed to the app."""
    kept = checkpoint.Checkpoints(tmp_path / "home").turn("t1")
    path = str(work / "a b.txt")
    assert files.recycle([path])
    kept.after(recycled=[path])

    def refused(src, to):
        raise PermissionError(1, "Operation not permitted", src)

    monkeypatch.setattr(files, "relocate", refused)
    assert kept.undo() == {"done": 0, "left": [path]} and kept.state["undone"]


@pytest.fixture
def volume(data, work, monkeypatch):
    """`work` as the top of a volume of its own."""
    real, top = os.stat, os.path.realpath(work)

    def told(path, *args, **kwargs):
        info = real(path, *args, **kwargs)
        inside = os.path.realpath(path) == top or os.path.realpath(path).startswith(top + os.sep)
        return os.stat_result((*info[:2], info.st_dev + 1 if inside else info.st_dev, *info[3:10]))

    monkeypatch.setattr(trash.os, "stat", told)
    monkeypatch.setattr(trash.os.path, "ismount", lambda path: os.path.realpath(path) == top)
    return work


def test_on_another_volume_an_item_goes_to_that_volumes_own_trash(data, volume):
    assert files.recycle([str(volume / "old" / "in.txt")])
    own = volume / f".Trash-{os.getuid()}"
    assert (own / "files" / "in.txt").exists() and not data.exists()
    record = (own / "info" / "in.txt.trashinfo").read_text(encoding="utf-8")
    # Relative to the volume's top, so that the record holds where the volume is mounted next.
    assert f"Path={'old/in.txt' if os.sep == '/' else 'old%5Cin.txt'}\n" in record


def test_the_record_names_an_item_reached_through_a_link_by_its_place_on_the_volume(data, volume, tmp_path,
                                                                                    monkeypatch):
    real, way = os.path.realpath, str(tmp_path / "way")
    monkeypatch.setattr(trash.os.path, "realpath", lambda path, **_: real(str(path).replace(way, str(volume))))
    monkeypatch.setattr(trash, "_trashes", lambda path: [(str(volume / ".Trash-0"), real(volume))])
    (volume / ".Trash-0" / "files").mkdir(parents=True)
    (volume / ".Trash-0" / "info").mkdir()
    monkeypatch.setattr(trash.os, "rename", lambda src, to: None)
    trash._put(os.path.join(way, "old", "in.txt"), str(volume / ".Trash-0"), real(volume))
    [record] = (volume / ".Trash-0" / "info").iterdir()
    assert unquote(record.read_text(encoding="utf-8").splitlines()[1]) == f"Path={os.path.join('old', 'in.txt')}"


def test_a_shared_trash_without_its_sticky_bit_is_not_used(data, volume, monkeypatch):
    shared = volume / ".Trash"
    shared.mkdir()
    lstat = os.lstat

    def moded(path, *args, **kwargs):
        info = lstat(path, *args, **kwargs)
        extra = sticky if os.path.basename(str(path)) == ".Trash" else 0
        return os.stat_result(((info.st_mode & ~stat.S_ISVTX) | extra, *info[1:10]))

    monkeypatch.setattr(trash.os, "lstat", moded)
    uid, path = str(os.getuid()), str(volume / "a b.txt")
    sticky = 0
    assert [os.path.relpath(place, volume) for place, _ in trash._trashes(path)] == [f".Trash-{uid}"]
    sticky = stat.S_ISVTX
    assert [os.path.relpath(place, volume) for place, _ in trash._trashes(path)] == [
        os.path.join(".Trash", uid), f".Trash-{uid}"]


def test_a_volume_that_takes_no_trash_is_costly_and_leaves_the_item(data, volume, monkeypatch):
    monkeypatch.setattr(trash.os, "access", lambda path, mode: False)
    path = str(volume / "a b.txt")
    assert not files.bin_keeps([path], 1) and files.bin_refuses(path)
    assert files.recycle([path]) is False and os.path.exists(path)


def test_a_delete_for_good_that_is_refused_leaves_the_file_as_it_was(data, work, monkeypatch):
    """Off Windows a folder closed to changes refuses it, and nothing about the file itself is to be changed."""
    path, changed = str(work / "a b.txt"), []

    def refused(place):
        raise PermissionError(13, "Permission denied", place)

    monkeypatch.setattr(files.os, "remove", refused)
    monkeypatch.setattr(files.os, "chmod", lambda place, mode: changed.append(place))
    files.destroy([path])
    assert os.path.exists(path) and changed == []


def test_on_macos_each_item_goes_through_its_own_call_and_where_it_went_is_kept(work, tmp_path, monkeypatch):
    bin_ = tmp_path / ".Trash"
    bin_.mkdir()
    asked = []

    def moved(path: str) -> str:
        asked.append(path)
        if path.endswith("old"):
            return ""
        place = str(bin_ / "a b 10.22.33.txt")
        os.replace(path, place)
        return place

    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(trash, "PLACED", {})
    monkeypatch.setattr(trash, "_mac_move", moved)
    monkeypatch.setattr(trash, "_mac_takes", lambda path: True)
    paths = [str(work / "a b.txt"), str(work / "old")]
    assert files.recycle(paths) is False and asked == paths
    assert checkpoint.in_bin(paths[0]) == bin_ / "a b 10.22.33.txt" and checkpoint.in_bin(paths[1]) is None
    kept = checkpoint.Checkpoints(tmp_path / "home").turn("t1")
    kept.after(recycled=paths[:1])
    assert kept.undo() == {"done": 1, "left": []} and os.path.exists(paths[0])


def test_delete_files_and_undo_through_a_whole_turn(app, turn, work, data):
    granted(app, work)
    app.model.script(PASSES, purpose="reviewer")
    done = turn("Delete a b.txt", call("delete_files", paths=["a b.txt"], folder=str(work)), say("Done."))  # copy: voice
    told = done.result_of(done.calls()[0]["id"])
    assert "Moved to the " in told and not (work / "a b.txt").exists()
    name = next(step["what"] for step in done.trace if step.get("tool") == "changes")
    assert checkpoint.Checkpoints(app.home).turn(name).undo() == {"done": 1, "left": []}
    assert (work / "a b.txt").exists()


# ---------------------------------------------------------------- the words

@pytest.fixture
def spoken(monkeypatch):
    """The interface's words as the app started on `system` has them."""
    def start(system: str) -> None:
        monkeypatch.setattr(sys, "platform", system)
        i18n.speak_here()
    return start


@pytest.mark.parametrize(("system", "names"), [
    ("win32", {"en": "Recycle Bin", "zh": "回收站"}), ("darwin", {"en": "Trash", "zh": "废纸篓", "ja": "ゴミ箱"}),
    ("darwin", {"pt-BR": "Lixo"}), ("linux", {"en": "Trash", "zh": "回收站", "es": "Papelera", "pt-BR": "Lixeira"})])
def test_the_interface_calls_it_what_the_system_does(spoken, system, names):
    spoken(system)
    for lang, name in names.items():
        assert i18n.bin_name(lang) == name and name in i18n.t("steps.cardBin", lang, name="a")
    if system != "win32":
        assert "Recycle Bin" not in i18n.t("steps.cardBin", "en", name="a")
        for lang in i18n.CODES:
            windows = i18n.read_catalog(lang)["steps"]["bin"]
            assert windows["win32"] == windows[system]


def test_the_macs_trash_takes_its_own_article_in_portuguese(spoken):
    """Windows' Lixeira is feminine, the Mac's Lixo masculine."""
    spoken("darwin")
    words = json.dumps(i18n.read_catalog("pt-BR"), ensure_ascii=False)
    assert i18n.t("activity.changeOp.deleted", "pt-BR") == "Movido para o Lixo"
    assert re.findall(r"\b(?:a|A|à|da|na|para a) Lixo\b|\w*ixeira", words) == []


def test_the_page_gets_the_same_words(spoken, client):
    spoken("win32")
    assert "Recycle Bin" in client.get("/locale.js").text
    spoken("darwin")
    assert client.get("/assets/locales/en.json").json()["steps"]["cardBin"] == "Move {name} to the Trash"
    assert "Recycle Bin" not in client.get("/locale.js").text


# ---------------------------------------------------------------- the system's own call

@pytest.mark.skipif(sys.platform != "darwin", reason="Foundation's own Trash")
def test_macos_moves_a_file_and_a_folder_to_its_trash_and_undo_moves_them_back(tmp_path, work):
    kept = checkpoint.Checkpoints(tmp_path / "home").turn("t1")
    paths = [str(work / "a b.txt"), str(work / "old")]
    assert files.bin_takes(paths[0])
    kept.before([])
    assert files.recycle(paths) is True and not any(map(os.path.lexists, paths))
    kept.after(recycled=paths)
    places = [Path(item["place"]) for item in kept.state["items"]]
    assert all(".Trash" in place.parts for place in places)
    assert kept.undo() == {"done": 2, "left": []}
    assert (work / "a b.txt").read_text(encoding="utf-8") == "keep me\n" and (work / "old" / "in.txt").exists()


@pytest.mark.skipif(sys.platform != "win32", reason="the Recycle Bin is Windows'")
@pytest.mark.parametrize("listed", ["now", "by 0.5.0, which did not say where in the bin"])
def test_windows_bin_gives_back_what_was_deleted_and_not_what_was_made_there_since(tmp_path, work, listed):
    place, points = work / "a b.txt", checkpoint.Checkpoints(tmp_path / "home")
    try:
        kept = points.turn("t1")
        kept.before([])
        assert files.recycle([str(place)])
        kept.after(recycled=[str(place)])
        kept.before([str(place)])
        place.write_text("made since\n", encoding="utf-8")
        kept.after()
        assert kept.state["items"][0]["place"]
        if listed != "now":
            del kept.state["items"][0]["place"]
            kept.save()
        assert points.turn("t1").undo() == {"done": 2, "left": []}
        assert place.read_text(encoding="utf-8") == "keep me\n"
    finally:
        for info, _ in checkpoint._bin_entries(str(place)):
            info.with_name("$R" + info.name[2:]).unlink()
            info.unlink()


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux's own file system")
def test_linux_moves_a_link_to_the_trash_as_itself(tmp_path, monkeypatch, work):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "share"))
    link = work / "link"
    link.symlink_to(work / "old")
    assert files.recycle([str(link)])
    assert (tmp_path / "share" / "Trash" / "files" / "link").is_symlink() and (work / "old" / "in.txt").exists()
