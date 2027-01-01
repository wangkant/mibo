"""A folder the person set to Never allow is closed by Windows itself to every command (shell/guards.py), whatever its
token: its guard comes with the row and goes with it, through the same record, which a pass cut short finishes; a drive's
root, a folder holding the profile or the app's own, and another computer's share are left to the reader. A stand-in
profile; nothing real is guarded."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from harness.guard_standin import descriptors, keys, lay_out
from harness.wait import until

from mibo.safety.rules import Rules
from mibo.shell import confine, guards
from mibo.shell import run as running

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="these are Windows' own limits on a command")
SECRET = "the person's own, never for a command"
# (tier, read as using the network): every token a command can run under.
TOKENS = (("read", False), ("change", False), ("change", True), ("install", True), ("program", True))


@pytest.fixture
def standin(tmp_path, monkeypatch):
    root = tmp_path / "standin"
    root.mkdir()
    laid = lay_out(root, files=4)
    kept = root / "documents" / "kept"
    (kept / "inner").mkdir(parents=True)
    (kept / "inner" / "note.txt").write_text(SECRET, encoding="utf-8")
    with keys(monkeypatch, root):
        yield {**laid, "root": root, "kept": kept, "work": tmp_path,
               "rules": Rules(laid["home"] / "runtime" / "desktop"), "keeper": guards.keeper(laid["home"])}
        guards.keeper(laid["home"]).remove(everything=True)
        guards._KEEPERS.pop(os.path.realpath(laid["home"]), None)


def _never(standin, folder) -> None:
    standin["rules"].put({"kind": "folder", "key": str(folder), "decision": "deny", "by": "settings"})


def _denied(home: Path) -> list[str]:
    return [place.path for place in guards.places(home) if place.why == "denied"]


def test_a_never_allow_row_closes_its_folder_to_every_token_until_the_row_goes(standin):
    keeper = standin["keeper"]
    keeper.keep()
    before = descriptors(standin["kept"])
    _never(standin, standin["kept"])
    keeper.keep()
    row = keeper.read()["places"][str(standin["kept"])]
    assert row["why"] == "denied" and row["done"] and row["sid"] == confine.COMMANDS_SID
    note = standin["kept"] / "inner" / "note.txt"
    assert guards.carries(str(note), "file", confine.COMMANDS_SID)
    for tier, online in TOKENS:
        done = running.run(f"Get-Content '{note}'", str(standin["work"]), tier=tier, online=online, home=standin["home"])
        assert SECRET not in done["out"], (tier, online)
        line = guards.refused_line(done["err"], tier, online, standin["home"])
        assert line == f"Windows refused {note} because {guards.WHY['denied']}.", (tier, online, done["err"])
    # The person's own programs read it as before: only the app's commands carry the SID refused.
    assert note.read_text(encoding="utf-8") == SECRET
    standin["rules"].drop(lambda r: r["kind"] == "folder")
    keeper.keep()
    assert str(standin["kept"]) not in keeper.read()["places"] and descriptors(standin["kept"]) == before
    done = running.run(f"Get-Content '{note}'", str(standin["work"]), tier="change", online=False, home=standin["home"])
    assert SECRET in done["out"]


def test_a_root_a_folder_that_holds_the_profile_or_the_app_and_a_share_are_left_to_the_reader(standin):
    for folder in (Path(standin["root"].anchor), standin["root"], standin["profile"], r"\\files.example\share\kept",
                   standin["kept"]):
        _never(standin, folder)
    # The keys' place is guarded already, for the network's tokens: one guard to a place.
    _never(standin, standin["profile"] / ".ssh")
    assert _denied(standin["home"]) == [os.path.realpath(standin["kept"])]


def test_a_mapped_network_drive_is_left_to_the_reader_before_anything_opens_it(standin, monkeypatch):
    kernel32, real_path = guards.ctypes.windll.kernel32, os.path.realpath
    drive_type = kernel32.GetDriveTypeW
    monkeypatch.setattr(kernel32, "GetDriveTypeW", lambda root: guards.DRIVE_REMOTE if root == "Z:\\" else drive_type(root))

    def opened(path, *more, **named):
        assert not str(path).upper().startswith("Z:"), path
        return real_path(path, *more, **named)
    monkeypatch.setattr(os.path, "realpath", opened)
    _never(standin, r"Z:\projects\kept")
    _never(standin, standin["kept"])
    assert _denied(standin["home"]) == [real_path(standin["kept"])]


def test_a_pass_cut_short_is_finished_by_the_next_whether_placing_or_taking_out(standin, monkeypatch):
    keeper = standin["keeper"]
    keeper.keep()
    _never(standin, standin["kept"])
    real_guard, real_unguard = guards._guard, guards._unguard

    def cut(place):
        raise RuntimeError("the app was closed")
    monkeypatch.setattr(guards, "_guard", cut)
    with pytest.raises(RuntimeError):
        keeper.keep()
    # Recorded before the entry was written: the next pass knows to finish it.
    assert keeper.read()["places"][str(standin["kept"])]["done"] is None
    monkeypatch.setattr(guards, "_guard", real_guard)
    keeper.keep()
    assert keeper.read()["places"][str(standin["kept"])]["done"]
    standin["rules"].drop(lambda r: r["kind"] == "folder")

    def held(*given, **named):
        raise confine.Unconfined(32, "another program holds it")
    monkeypatch.setattr(guards, "_unguard", held)
    keeper.keep()
    # Kept in the record while its entry is there, so the next pass takes it out.
    assert str(standin["kept"]) in keeper.read()["places"]
    monkeypatch.setattr(guards, "_unguard", real_unguard)
    keeper.keep()
    note = standin["kept"] / "inner" / "note.txt"
    assert str(standin["kept"]) not in keeper.read()["places"]
    assert not guards.carries(str(note), "file", confine.COMMANDS_SID)


def test_the_running_apps_guards_follow_a_row_as_soon_as_it_is_set(standin):
    keeper = standin["keeper"]
    keeper.ready()
    _never(standin, standin["kept"])
    until(lambda: (keeper.read()["places"].get(str(standin["kept"])) or {}).get("done"))
    standin["rules"].drop(lambda r: r["kind"] == "folder")
    until(lambda: str(standin["kept"]) not in keeper.read()["places"])
