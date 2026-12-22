"""What a temporary chat makes on the disk goes when the app closes, as its banner says: the file it gave the person, the
undo copy of the one it changed, its scratch folder and the tool results kept for the model. An app ended before it
could close leaves them to the next start, which keeps those of the other chats, and no backup holds any."""
from __future__ import annotations

import base64
import os
import zipfile
from pathlib import Path

import pytest
from harness.folders import granted
from harness.home import holding
from harness.model import call, say

from mibo.app import welcome
from mibo.engine import spill
from mibo.engine.chatmedia import read_attachments
from mibo.engine.pagechat import PageChat
from mibo.panels import desk
from mibo.panels.shell import tidy
from mibo.shell import checkpoint, files, library, scratch
from mibo.text import channels

WORDS = "a letter about the divorce"
BEFORE = "the savings are 4200"


@pytest.fixture
def folder(app, tmp_path):
    place = tmp_path / "work"
    place.mkdir()
    (place / "notes.txt").write_text(BEFORE, encoding="utf-8")
    granted(app, place)
    return place


def _made(home: Path) -> list[Path]:
    """The home's files and its chats' scratch folders that hold what the chat wrote or changed."""
    return [root / name for root in (home, scratch.root(home)) for names in holding(root, [WORDS, BEFORE]).values()
            for name in names]


def test_closing_the_app_leaves_none_of_a_temporary_chats_files(app, turn, folder):
    chat = app.post("/api/chats", {"private": True}).json()["id"]
    turn("Write the letter and correct the notes",
         call("write_file", path="letter.txt", content=WORDS, folder="scratch"),
         call("present_files", paths=["letter.txt"], folder="scratch"),
         call("read_file", path="notes.txt", folder=str(folder)),
         call("write_file", path="notes.txt", content="the savings are 9000", folder=str(folder)),
         say("Done."), conversation=chat, cards="no")
    room, media = app.workspace.room(chat), app.workspace.media
    spill.save(app.home, WORDS, channels.file_name(room.conversation))
    attached = {"kind": "file", "name": "will.txt", "data": base64.b64encode(WORDS.encode()).decode()}
    room.append([{"role": "user", "text": "And this", "attachments": media.keep(read_attachments([attached]))}])
    kinds = {path.relative_to(app.home).parts[:2] for path in _made(app.home) if path.is_relative_to(app.home)}
    assert {("library", "files"), ("runtime", "checkpoints"), ("runtime", "spill"), ("runtime", "desktop")} <= kinds
    assert [path for path in _made(app.home) if not path.is_relative_to(app.home)] != [], "in its scratch folder"
    with zipfile.ZipFile(desk.Desk(app.workspace).backup("backups", False)["path"]) as archive:
        assert [name for name in archive.namelist() if WORDS.encode() in archive.read(name)] == []
        assert [name for name in archive.namelist() if name.startswith("library/")] == []
    app.close()
    assert _made(app.home) == []
    assert (folder / "notes.txt").read_text(encoding="utf-8") == "the savings are 9000", "their own file stays"


def _leave(home: Path, conversation: str, turn: str, work: Path) -> list[Path]:
    """What a chat's turn has on the disk: a file given, one changed, its scratch folder and a tool result."""
    made = Path(scratch.made(home, conversation)) / "letter.txt"
    made.write_text(WORDS, encoding="utf-8")
    kept = Path(library.keep(home, conversation, turn, str(made), True)["path"])
    changes = checkpoint.Checkpoints(home).turn(turn, conversation)
    # Ended before the step was over: the copy is listed all the same.
    changes.before([str(work)])
    private = channels.private_chat(conversation)
    return [made, kept, changes.dir, Path(spill.save(home, WORDS, *([channels.file_name(conversation)] if private else [])))]


def test_the_next_start_clears_what_a_killed_app_left_and_keeps_the_other_chats(tmp_path):
    home, work = tmp_path / "home", tmp_path / "work.txt"
    work.write_text(BEFORE, encoding="utf-8")
    ended = _leave(home, channels.PRIVATE_CHAT + "0" * 24, "t1", work)
    usual = _leave(home, "c1", "t2", work)
    workspace = welcome.Workspace(home)
    open_now = PageChat(workspace.db, "new")
    open_now.conversation = channels.PRIVATE_CHAT + "1" * 24
    workspace._chats["new"] = open_now
    mine = _leave(home, open_now.conversation, "t3", work)
    tidy(workspace)
    assert [path.exists() for path in ended] == [False] * 4
    assert all(path.exists() for path in usual + mine)
    assert not (library.root(home) / "turns" / "t1.json").exists()
    workspace.close()
    assert [path.exists() for path in mine] == [False] * 4 and all(path.exists() for path in usual)


def test_a_copy_still_open_in_another_program_when_its_chat_is_deleted_goes_the_next_time(app, turn, monkeypatch):
    chat = app.post("/api/chats", {}).json()["id"]
    turn("Write the letter", call("write_file", path="letter.txt", content=WORDS, folder="scratch"),
         call("present_files", paths=["letter.txt"], folder="scratch"), say("Done."), conversation=chat, cards="no")
    (copy,) = (library.root(app.home) / "files").glob("*/letter.txt")
    remove, held = files.os.remove, [os.path.realpath(copy)]

    def removing(path, *args, **kwargs):
        if os.path.realpath(path) in held:
            raise PermissionError(13, "in use")
        return remove(path, *args, **kwargs)
    monkeypatch.setattr(files.os, "remove", removing)
    monkeypatch.setattr(files.os, "chmod", lambda path, mode: None)
    assert app.post("/api/chats/delete", {"id": chat}).json() == {"ok": True}
    assert copy.exists()
    with zipfile.ZipFile(desk.Desk(app.workspace).backup("backups", False)["path"]) as archive:
        assert [name for name in archive.namelist() if name.startswith("library/")] == []
    held.clear()
    tidy(app.workspace)
    assert not copy.exists() and list((library.root(app.home) / "turns").iterdir()) == []


def test_what_cannot_be_tidied_keeps_nothing_else_from_going(app, monkeypatch, tmp_path):
    old = checkpoint.Checkpoints(app.home).root / "old"
    old.mkdir(parents=True)
    (old / "1.before").write_bytes(b"x")
    os.utime(old, (1.0, 1.0))

    def refuse():
        raise PermissionError(13, "in use")
    monkeypatch.setattr(app.workspace, "forget_private", refuse)
    tidy(app.workspace)
    assert not old.exists()
