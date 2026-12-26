"""Writing files as Claude Code's Write and Edit do: a file that is there is read whole before it is written over or
edited, its reads together showing every line, and a new file needs none; a change made after the file changed on
disk says so, or asks for a fresh read; a file in a legacy encoding is changed in that encoding or not at all, never with a
byte lost; a scratch file over Claude.ai's 30 MB is not copied into the library; and each chat keeps the copies of
its own newest turns for 30 days, which go with the chat when it is deleted."""
from __future__ import annotations

import codecs
import json
import os
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from harness.folders import granted
from harness.model import call, say

from mibo.engine import lookups
from mibo.shell import checkpoint, filejob, files, panel, scratch

UNREAD = "Not done: " + panel.UNREAD


@pytest.fixture
def folder(app, tmp_path):
    """A folder granted to change in, holding notes.txt."""
    place = tmp_path / "work"
    place.mkdir()
    (place / "notes.txt").write_text("one\ntwo\nthree\n", encoding="utf-8")
    granted(app, place)
    return place


def _results(done) -> list[str]:
    return [done.result_of(c["id"]) for c in done.calls()]


# ---------------------------------------------------------------- read before a change

def test_a_file_never_read_is_not_written_over_or_edited_and_a_new_one_is_made(turn, folder):
    write = call("write_file", path="notes.txt", content="new\n", folder=str(folder))
    edit = call("edit_file", path="notes.txt", old_string="two", new_string="2", folder=str(folder))
    made = call("write_file", path="fresh.txt", content="fresh\n", folder=str(folder))
    done = turn("Tidy notes.txt", write, edit, made, say("Done."))  # copy: voice
    written, edited, new = _results(done)
    assert written.endswith(UNREAD) and edited.endswith(UNREAD)
    assert (folder / "notes.txt").read_text(encoding="utf-8") == "one\ntwo\nthree\n"
    assert new.startswith("write_file (") and (folder / "fresh.txt").read_text(encoding="utf-8") == "fresh\n"
    # Nothing was asked about the change that was not done.
    assert done.cards == []


def test_a_partial_read_does_not_count_and_a_whole_one_does(turn, folder):
    part = call("read_file", path="notes.txt", limit=1, folder=str(folder))
    write = call("write_file", path="notes.txt", content="new\n", folder=str(folder))
    whole = call("read_file", path="notes.txt", folder=str(folder))
    done = turn("Rewrite notes.txt", part, write, whole, write, say("Done."))  # copy: voice
    results = _results(done)
    notes = folder / "notes.txt"
    assert results[1].endswith("Not done: " + panel.PARTLY.format(path=str(notes), line=2))
    assert results[3].startswith("write_file (")
    assert (folder / "notes.txt").read_text(encoding="utf-8") == "new\n"


def test_a_file_the_chat_wrote_counts_as_read_in_its_next_turn(turn, folder):
    made = call("write_file", path="plan.txt", content="a\nb\n", folder=str(folder))
    turn("Write plan.txt", made, say("Done."))  # copy: voice
    edit = call("edit_file", path="plan.txt", old_string="b", new_string="c", folder=str(folder))
    done = turn("Change b to c", edit, say("Done."))  # copy: voice
    assert _results(done)[0].startswith("edit_file (") and "changes made since" not in _results(done)[0]
    assert (folder / "plan.txt").read_text(encoding="utf-8") == "a\nc\n"


def test_a_file_changed_since_the_read_is_edited_with_a_note_but_not_written_over(turn, folder):
    turn("Read notes.txt", call("read_file", path="notes.txt", folder=str(folder)), say("Read."))  # copy: voice
    notes = folder / "notes.txt"
    notes.write_text("one\ntwo\nthree\nfour from them\n", encoding="utf-8")
    edit = call("edit_file", path="notes.txt", old_string="two", new_string="2", folder=str(folder))
    write = call("write_file", path="notes.txt", content="whole\n", folder=str(folder))
    done = turn("Change two to 2, then rewrite it", edit, write, say("Done."))  # copy: voice
    edited, written = _results(done)
    assert edited.startswith("edit_file (") and "also holds changes made since you last read it" in edited
    assert written.endswith("Not done: " + panel.STALE.format(path=str(notes)))
    assert notes.read_text(encoding="utf-8") == "one\n2\nthree\nfour from them\n"


def test_a_replace_all_on_a_file_changed_since_the_read_asks_for_a_fresh_read(turn, folder):
    turn("Read notes.txt", call("read_file", path="notes.txt", folder=str(folder)), say("Read."))  # copy: voice
    (folder / "notes.txt").write_text("o\no\n", encoding="utf-8")
    edit = call("edit_file", path="notes.txt", old_string="o", new_string="0", replace_all=True, folder=str(folder))
    done = turn("Change every o", edit, say("Done."))  # copy: voice
    assert "changed on disk since you read it" in _results(done)[0]
    assert (folder / "notes.txt").read_text(encoding="utf-8") == "o\no\n"


def test_a_read_names_the_lines_it_showed(tmp_path):
    notes = tmp_path / "notes.txt"
    notes.write_text("one\ntwo\n", encoding="utf-8")
    assert files.taken(str(notes))[2] == (1, 2, 2)
    assert files.taken(str(notes), limit=1)[2] == (1, 1, 2)
    assert files.taken(str(notes), offset=2)[2] == (2, 2, 2)
    assert files.taken(str(notes), offset=3)[2] is None
    (tmp_path / "empty.txt").write_bytes(b"")
    assert files.taken(str(tmp_path / "empty.txt"))[2] == (1, 0, 0)


def test_a_long_file_read_in_ranges_that_cover_it_is_edited(turn, folder):
    long = folder / "long.txt"
    long.write_text("".join(f"line {n}\n" for n in range(1, 2501)), encoding="utf-8")
    first = call("read_file", path="long.txt", folder=str(folder))
    edit = call("edit_file", path="long.txt", old_string="line 2500\n", new_string="last\n", folder=str(folder))
    rest = call("read_file", path="long.txt", offset=2001, limit=500, folder=str(folder))
    done = turn("Rename the last line", first, edit, rest, edit, say("Done."))  # copy: voice
    results = _results(done)
    # One read shows at most 2000 lines, so the first leaves the rest unseen and the refusal says where to go on.
    assert "lines 1-2000 of 2500" in results[0]
    assert results[1].endswith("Not done: " + panel.PARTLY.format(path=str(long), line=2001))
    assert results[3].startswith("edit_file (")
    assert long.read_text(encoding="utf-8").endswith("line 2499\nlast\n")


def test_ranges_read_before_the_file_changed_do_not_add_up(turn, folder):
    long = folder / "long.txt"
    long.write_text("".join(f"line {n}\n" for n in range(1, 2501)), encoding="utf-8")
    turn("Read it", call("read_file", path="long.txt", folder=str(folder)), say("Read."))  # copy: voice
    long.write_text("".join(f"line {n}\n" for n in range(1, 2502)), encoding="utf-8")
    rest = call("read_file", path="long.txt", offset=2001, folder=str(folder))
    edit = call("edit_file", path="long.txt", old_string="line 2501\n", new_string="last\n", folder=str(folder))
    done = turn("Rename the last line", rest, edit, say("Done."))  # copy: voice
    assert _results(done)[1].endswith("Not done: " + panel.PARTLY.format(path=str(long), line=1))


# ---------------------------------------------------------------- encodings

@pytest.fixture
def windows(monkeypatch):
    """Windows' way with an older file: its one ANSI code page, whichever system the tests run on."""
    monkeypatch.setattr(files.sys, "platform", "win32")


def _job(op: str, path, **args) -> dict:
    return filejob._text_change(op, str(path), args)[0]


def test_a_file_in_the_ansi_code_page_is_changed_in_it_byte_for_byte(tmp_path, monkeypatch, windows):
    monkeypatch.setattr(files, "ansi", lambda: "shift_jis")
    memo = tmp_path / "memo.txt"
    memo.write_bytes("会議、明日\r\n".encode("shift_jis"))
    assert files.decode(memo.read_bytes()) == ("会議、明日\r\n", "shift_jis")
    job = _job("edit", memo, old_string="明日", new_string="今日")
    assert job["bytes"] == "会議、今日\r\n".encode("shift_jis")
    # A character the code page does not hold is never written as a stand-in.
    with pytest.raises(ValueError, match="does not hold"):
        _job("edit", memo, old_string="明日", new_string="내일")


def test_bytes_the_code_page_does_not_hold_are_never_changed(tmp_path, monkeypatch, windows):
    monkeypatch.setattr(files, "ansi", lambda: "cp1252")
    menu = tmp_path / "menu.txt"
    # 0x81 is not a cp1252 character: shown as U+FFFD, and the file is never written back.
    menu.write_bytes(b"caf\xe9 \x81 cr\xe8me\r\n")
    text, encoding = files.decode(menu.read_bytes())
    assert encoding == "cp1252" and "�" in text and text.startswith("café")
    with pytest.raises(ValueError, match="convert it to UTF-8"):
        _job("edit", menu, old_string="café", new_string="tea")
    with pytest.raises(ValueError, match="convert it to UTF-8"):
        _job("write", menu, content="tea\n")
    # A Shift-JIS file read under cp1252 is not valid there either.
    (tmp_path / "jp.txt").write_bytes("会議、明日\r\n".encode("shift_jis"))
    with pytest.raises(ValueError, match="nothing was written"):
        files.read_for_change(str(tmp_path / "jp.txt"))
    # A cp1252 file it holds whole changes in cp1252.
    (tmp_path / "ok.txt").write_bytes(b"caf\xe9\r\n")
    assert _job("edit", tmp_path / "ok.txt", old_string="café", new_string="thé")["bytes"] == b"th\xe9\r\n"


def test_a_refused_character_names_the_encoding_the_write_would_use(tmp_path):
    script = tmp_path / "run.ps1"
    script.write_bytes(b"Write-Host hi\r\n")
    # A lone surrogate is held by no UTF encoding; the .ps1 would have gone out as UTF-8 with a BOM.
    with pytest.raises(ValueError, match=r"\(utf-8-sig\) does not hold"):
        _job("edit", script, old_string="hi", new_string="é\ud800")


def test_new_lines_end_as_every_line_of_the_file_does(tmp_path):
    """(2026-12-24: a line put in after words found within one line ended with a bare line feed in a file of Windows'.)"""
    notes = tmp_path / "notes.txt"
    notes.write_bytes(b"one\r\ntwo\r\n")
    assert _job("edit", notes, old_string="one", new_string="one\nand a half")["bytes"] == b"one\r\nand a half\r\ntwo\r\n"
    notes.write_bytes(b"one\r\ntwo\n")
    assert _job("edit", notes, old_string="two", new_string="2\n3")["bytes"] == b"one\r\n2\n3\n"
    notes.write_bytes(b"one\ntwo\n")
    assert _job("edit", notes, old_string="two", new_string="2\n3")["bytes"] == b"one\n2\n3\n"


def test_a_utf16_big_endian_file_is_changed_in_its_own_byte_order(tmp_path):
    memo = tmp_path / "memo.txt"
    memo.write_bytes(codecs.BOM_UTF16_BE + "会議、明日\r\n".encode("utf-16-be"))
    job = _job("edit", memo, old_string="明日", new_string="今日")
    assert job["bytes"] == codecs.BOM_UTF16_BE + "会議、今日\r\n".encode("utf-16-be")
    little = tmp_path / "little.txt"
    little.write_bytes(codecs.BOM_UTF16_LE + "a\r\n".encode("utf-16-le"))
    assert _job("edit", little, old_string="a", new_string="b")["bytes"] == \
        codecs.BOM_UTF16_LE + "b\r\n".encode("utf-16-le")


def test_a_file_not_in_utf8_is_read_in_the_systems_own_code_page(tmp_path, monkeypatch, windows):
    monkeypatch.setattr(files, "ansi", lambda: "cp1252")
    assert files.decode("中文".encode("gbk"))[1] == "cp1252"
    assert "gb18030" not in Path(files.__file__).read_text(encoding="utf-8").lower()


# ---------------------------------------------------------------- present_files

def test_a_scratch_file_over_30_mb_is_not_copied_and_one_of_theirs_is_shown_in_place(app, turn, folder):
    here = Path(scratch.made(app.home, app.workspace._main.conversation))
    with open(here / "big.bin", "wb") as f:
        f.truncate(panel.PRESENT_COPY_MAX + 1)
    with open(folder / "big.bin", "wb") as f:
        f.truncate(panel.PRESENT_COPY_MAX + 1)
    scratched = call("present_files", paths=["big.bin"], folder="scratch")
    theirs = call("present_files", paths=[str(folder / "big.bin")])
    done = turn("Give me big.bin", scratched, theirs, say("Done."), cards="no")  # copy: voice
    refused, shown = _results(done)
    assert "move it to one of their folders with move_files, then present it there" in refused
    assert "big.bin" in shown and "move_files" not in shown
    assert not list((app.home / "library" / "files").rglob("big.bin"))


# ---------------------------------------------------------------- checkpoints

def _turns(root, chat: str, n: int, start: float, prefix: str) -> list:
    out = []
    for i in range(n):
        kept = checkpoint.Turn(root, f"{prefix}{i:03d}", chat)
        kept.state["items"].append({"op": "changed", "path": "x", "before": "1.before"})
        kept.save()
        (kept.dir / "1.before").write_bytes(b"x")
        os.utime(kept.file, (start + i, start + i))
        out.append(kept.dir)
    return out


def test_each_chat_keeps_its_own_newest_turns_for_30_days(tmp_path):
    keeper = checkpoint.Checkpoints(tmp_path)
    now = time.time()
    busy = _turns(keeper.root, "busy", checkpoint.TURNS_KEPT + 2, now - 1000, "b")
    quiet = _turns(keeper.root, "quiet", 1, now - 2000, "q")
    old = _turns(keeper.root, "quiet", 1, now - checkpoint.KEPT_S - 10, "o")
    # A turn saved before turns named their chat: kept by its age alone.
    unnamed = _turns(keeper.root, "", 2, now - checkpoint.KEPT_S - 10, "u")
    for folder in unnamed:
        state = json.loads((folder / "turn.json").read_text(encoding="utf-8"))
        assert "chat" not in state
    os.utime(unnamed[1] / "turn.json", (now, now))
    keeper.prune(now)

    def kept(folder) -> bool:
        return (folder / "1.before").exists() and not json.loads((folder / "turn.json").read_text()).get("expired")
    assert [kept(f) for f in busy] == [False, False] + [True] * checkpoint.TURNS_KEPT
    assert kept(quiet[0]) and not kept(old[0])
    assert [kept(f) for f in unnamed] == [False, True]
    # An expired turn keeps its list.
    assert json.loads((busy[0] / "turn.json").read_text())["items"]


def test_a_read_only_file_is_put_back_read_only_and_its_copy_goes_in_time(tmp_path):
    theirs = tmp_path / "theirs.txt"
    theirs.write_text("one", encoding="utf-8")
    theirs.chmod(0o444)
    keeper = checkpoint.Checkpoints(tmp_path)
    for name in ("t1", "t2"):
        kept = keeper.turn(name, "c1")
        kept.before([str(theirs)])
        theirs.chmod(0o644)
        theirs.write_text("two", encoding="utf-8")
        theirs.chmod(0o444)
        assert kept.after() == 1
        assert keeper.turn(name).undo() == {"done": 1, "left": []}
        assert theirs.read_text(encoding="utf-8") == "one" and not os.access(theirs, os.W_OK)
    keeper.prune(time.time() + checkpoint.KEPT_S + 10)
    assert [path.name for name in ("t1", "t2") for path in keeper.turn(name).dir.iterdir()] == ["turn.json"] * 2
    theirs.chmod(0o644)


def test_a_record_cut_short_stops_neither_the_copies_going_nor_a_chat_being_deleted(tmp_path):
    keeper = checkpoint.Checkpoints(tmp_path)
    now = time.time()
    (old,) = _turns(keeper.root, "c1", 1, now - checkpoint.KEPT_S - 10, "o")
    (mine,) = _turns(keeper.root, "c2", 1, now - 10, "m")
    for name, said in (("cut", '{"started": 1, "ite'), ("empty", "")):
        (keeper.root / name).mkdir()
        (keeper.root / name / "turn.json").write_text(said, encoding="utf-8")
        (keeper.root / name / "1.before").write_bytes(b"x")
    # Copies an earlier version left with no record, of a step that changed nothing.
    (keeper.root / "none").mkdir()
    (keeper.root / "none" / "1.before").write_bytes(b"x")
    os.utime(keeper.root / "none", (now - checkpoint.KEPT_S - 10,) * 2)
    checkpoint.forget(tmp_path, "c2".__eq__)
    assert not mine.exists()
    keeper.prune(now)
    assert [folder.name for folder in keeper.root.iterdir()] == [old.name] and not (old / "1.before").exists()


def test_a_step_is_told_as_done_whatever_an_earlier_record_holds(app, turn, folder):
    bad = checkpoint.Checkpoints(app.home).root / "bad"
    bad.mkdir(parents=True)
    (bad / "turn.json").write_text("{", encoding="utf-8")
    chat = app.post("/api/chats", {}).json()["id"]
    done = turn("Write a.txt", call("write_file", path="a.txt", content="a", folder=str(folder)), say("Done."),
                conversation=chat)  # copy: voice
    assert _results(done)[0].startswith("write_file (") and "Not done" not in _results(done)[0]
    assert app.post("/api/chats/delete", {"id": chat}).json() == {"ok": True}


def test_a_turn_names_its_chat_and_saves_a_path_with_a_lone_surrogate(tmp_path):
    kept = checkpoint.Checkpoints(tmp_path).turn("t1", "c1")
    kept.state["items"].append({"op": "created", "path": "a\ud800.txt", "dir": False})
    kept.save()
    state = json.loads(kept.file.read_text(encoding="utf-8"))
    assert state["chat"] == "c1" and state["items"][0]["path"] == "a\ud800.txt"
    # Opened again by its name alone (the undo and changes routes), it stays the chat's.
    assert checkpoint.Checkpoints(tmp_path).turn("t1").state["chat"] == "c1"


def test_a_turn_whose_token_reads_like_a_card_number_still_finds_its_changes(app, turn, folder, monkeypatch):
    # A random token is all digits about once in 2000 turns, which the page's masking took for a card number.
    monkeypatch.setattr(lookups, "secrets", SimpleNamespace(token_hex=lambda n: "2992598120889745"))
    done = turn("Write a.txt", call("write_file", path="a.txt", content="a\n", folder=str(folder)), say("Done."))
    name = next(s["what"] for s in done.trace if s.get("tool") == "changes")
    assert name == "2992598120889745"
    shown = app.get(f"/api/shell/changes?turn={name}").json()
    assert [(i["op"], os.path.basename(i["path"])) for i in shown["items"]] == [("created", "a.txt")]


def test_a_deleted_chat_takes_its_checkpoints_with_it(app, turn, folder):
    chat = app.post("/api/chats", {}).json()["id"]
    made = turn("Write a.txt", call("write_file", path="a.txt", content="a", folder=str(folder)), say("Done."),
                conversation=chat)  # copy: voice
    kept = turn("Write b.txt", call("write_file", path="b.txt", content="b", folder=str(folder)), say("Done."))
    mine, other = (next(s["what"] for s in done.trace if s.get("tool") == "changes") for done in (made, kept))
    keeper = checkpoint.Checkpoints(app.home)
    assert keeper.has(mine) and keeper.turn(mine).state["chat"] != keeper.turn(other).state["chat"]
    assert app.post("/api/chats/delete", {"id": chat}).json() == {"ok": True}
    assert not keeper.has(mine) and keeper.has(other)
