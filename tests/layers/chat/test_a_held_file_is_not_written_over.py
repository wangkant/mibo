"""A file of the home that another program holds as the app reads it (antivirus, a backup, a sync program) is no empty
file: the reminders wait for it, and nothing saved then replaces what it holds."""
from __future__ import annotations

import asyncio
import contextlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from harness.wait import until_async

from mibo.app import welcome
from mibo.engine import kepthelpers
from mibo.engine import schedule as sd
from mibo.feed import foryou
from mibo.panels import desk, schedule
from mibo.shell import library
from mibo.store import appfiles, storage
from mibo.text import channels
from mibo.window import autostart

TASK = {"id": "t1", "title": "喝水", "kind": "remind", "request": "该喝水了", "active": True,  # copy: voice
        "rule": {"repeat": "daily", "time": "08:00"}, "made": {}, "runs": []}


@pytest.fixture
def held(monkeypatch):
    """The names of the files another program holds, as Windows answers a read of one while it does."""
    names, real = set(), Path.read_text

    def reading(path, *args, **kwargs):
        if path.name in names:
            raise PermissionError(13, "in use")
        return real(path, *args, **kwargs)
    monkeypatch.setattr(Path, "read_text", reading)
    monkeypatch.setattr(storage.time, "sleep", lambda seconds: None)
    return names


async def test_the_reminders_stay_and_are_read_once_the_file_is_free(tmp_path, held, monkeypatch, capsys):
    file = tmp_path / "desktop" / sd.FILE
    storage.atomic_write_text(file, json.dumps({"tasks": [TASK]}))
    passes = []

    async def woken(event, seconds):
        passes.append(seconds)
        await asyncio.sleep(0)
    monkeypatch.setattr(schedule, "woken", woken)
    held.add(sd.FILE)
    board = schedule.Board(SimpleNamespace(home=tmp_path.parent, _runtime=lambda: tmp_path, closed=False,
                                           config=lambda: {"AGENT_LANG": "zh"}, _main=SimpleNamespace(history=[])))
    loop = asyncio.create_task(board.loop())
    try:
        await until_async(lambda: len(passes) > 2)
        assert board.store is None
        held.clear()
        await until_async(lambda: board.store is not None and board.store.data.get("zone"))
    finally:
        loop.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await loop
    assert [t["id"] for t in json.loads(file.read_text(encoding="utf-8"))["tasks"]] == ["t1"]


def test_an_agent_made_or_a_setting_saved_then_is_refused_and_replaces_nothing(tmp_path, held):
    kepthelpers.make(tmp_path, "Flights", "Find cheap flights", True, 1.0)
    appfiles.save_app_settings(tmp_path, toured=True)
    held.update({kepthelpers.FILE, "app.json"})
    with pytest.raises(PermissionError):
        kepthelpers.make(tmp_path, "Weekly report", "Write it", True, 2.0)
    with pytest.raises(PermissionError):
        appfiles.save_app_settings(tmp_path, pet="mibo")
    # The start asks again at the next one, and goes on.
    welcome.settle_keeping(tmp_path)
    held.clear()
    assert [h["name"] for h in kepthelpers.load(tmp_path)["kept"]] == ["Flights"]
    assert appfiles.app_settings(tmp_path) == {"toured": True}
    welcome.settle_keeping(tmp_path)
    assert appfiles.app_settings(tmp_path) == {"toured": True, foryou.SWITCH: True}


def test_a_turns_list_of_given_files_is_not_begun_anew_and_no_backup_guesses_whose_it_is(tmp_path, held):
    for name in ("a.txt", "b.txt"):
        (tmp_path / name).write_text(name, encoding="utf-8")
    home = tmp_path / "home"
    library.keep(home, channels.PRIVATE_CHAT + "0" * 24, "t1", str(tmp_path / "a.txt"), True)
    held.add("t1.json")
    with pytest.raises(PermissionError):
        library.keep(home, channels.PRIVATE_CHAT + "0" * 24, "t1", str(tmp_path / "b.txt"), True)
    with pytest.raises(ValueError, match="desk_backup_failed"):
        desk.write(home, tmp_path / "out", False)
    held.clear()
    assert list(library.kept(home, "t1")) == ["a.txt"]


def test_start_at_sign_in_turned_off_stays_off(tmp_path, held, monkeypatch):
    asked = []
    monkeypatch.setattr(autostart, "supported", lambda: True)
    monkeypatch.setattr(autostart, "_own_suffix", lambda home: "")
    monkeypatch.setattr(autostart, "frozen", lambda: False)
    monkeypatch.setattr(autostart, "status", lambda home: "off")
    monkeypatch.setattr(autostart, "set_login", lambda home, on: asked.append(on) or "")
    appfiles.save_app_settings(tmp_path / "runtime" / "desktop", **{autostart.CHOSEN: True})
    held.add("app.json")
    autostart.first_run(tmp_path)
    assert asked == []
