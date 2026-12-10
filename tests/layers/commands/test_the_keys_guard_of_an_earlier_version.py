"""The guard on network tools' sign-ins (.ssh and the like) is an entry for KEYS_SID, which a command not read as using
the network and a local connector program carry; earlier versions wrote it for OFFLINE_SID, which connector programs
no longer carry so that they keep the network. A computer guarded by an earlier version has the new entry written at
the next pass and the earlier one taken out once the new one is everywhere (shell/guards.py Keeper), the key still
refused to an offline command meanwhile and after, also when writing the new entry fails, and taking the guards out
leaves every descriptor as it was. A stand-in profile; nothing real is guarded."""
from __future__ import annotations

import sys

import pytest
from harness.guard_standin import KEY, descriptors, keys, lay_out

from mibo.shell import confine, guards
from mibo.shell import run as running

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="these are Windows' own limits on a command")


def _read(key, work, home, online: bool) -> bool:
    done = running.run(f"Get-Content '{key}'", str(work), tier="change", online=online, home=home)
    return KEY in done["out"]


def test_an_earlier_versions_keys_guard_is_moved_to_its_own_sid_and_holds_throughout(tmp_path, monkeypatch):
    root = tmp_path / "standin"
    root.mkdir()
    laid = lay_out(root)
    ssh, key = laid["profile"] / ".ssh", laid["profile"] / ".ssh" / "id_ed25519"
    current = guards.places

    def earlier(home):
        found = current(home)
        for place in found:
            if place.why == "keys":
                place.sid = confine.OFFLINE_SID
        return found

    with keys(monkeypatch, root) as stand_in:
        before = descriptors(root, stand_in)
        monkeypatch.setattr(guards, "places", earlier)
        keeper = guards.Keeper(laid["home"])
        keeper.keep()
        assert guards.carries(str(key), "file", confine.OFFLINE_SID)
        assert not guards.carries(str(key), "file", confine.KEYS_SID)
        assert not _read(key, tmp_path, laid["home"], False)
        monkeypatch.setattr(guards, "places", current)
        data = keeper.keep()
        assert data["places"][str(ssh)]["sid"] == confine.KEYS_SID and data["places"][str(ssh)]["done"]
        for path in (ssh, key):
            assert guards.carries(str(path), "file", confine.KEYS_SID)
            assert not guards.carries(str(path), "file", confine.OFFLINE_SID)
        assert not _read(key, tmp_path, laid["home"], False)
        assert _read(key, tmp_path, laid["home"], True)
        keeper.remove(everything=True)
        after = descriptors(root, stand_in)
    assert [p for p in before if after.get(p) != before[p]] == []


def _earlier_guard(tmp_path, monkeypatch, fails: str):
    """A stand-in .ssh guarded by an earlier version, then moved while writing the new entry fails on `fails` (the
    place itself, or a file inside it): (key, keeper, the descriptors before any guard, the real _add)."""
    ssh = tmp_path / "profile" / ".ssh"
    ssh.mkdir(parents=True)
    key = ssh / "id_ed25519"
    key.write_text(KEY, encoding="utf-8")
    before = descriptors(tmp_path / "profile")
    monkeypatch.setattr(guards, "places", lambda home: [guards.Place(str(ssh), "keys", confine.OFFLINE_SID,
                                                                     guards.FILE_ALL)])
    keeper = guards.Keeper(tmp_path / "home")
    keeper.keep()
    monkeypatch.setattr(guards, "places", lambda home: [guards.Place(str(ssh), "keys", confine.KEYS_SID,
                                                                     guards.FILE_ALL)])
    real = guards._add

    def add(path, kind, sid, mask, container, root):
        if sid == confine.KEYS_SID and root == (fails == "place"):
            raise confine.Unconfined(32, "stand-in: the file is in use")
        return real(path, kind, sid, mask, container, root)
    monkeypatch.setattr(guards, "_add", add)
    keeper.keep()
    return key, keeper, before, real


@pytest.mark.parametrize("fails", ["place", "inside"])
def test_a_move_that_fails_keeps_the_earlier_entry_until_the_new_one_is_everywhere(tmp_path, monkeypatch, fails):
    key, keeper, before, real = _earlier_guard(tmp_path, monkeypatch, fails)
    row = keeper.read()["places"][str(key.parent)]
    assert guards.carries(str(key), "file", confine.OFFLINE_SID)
    assert row["sid"] == confine.KEYS_SID and row["was"]["sid"] == confine.OFFLINE_SID and not row["done"]
    monkeypatch.setattr(guards, "_add", real)
    row = keeper.keep()["places"][str(key.parent)]
    assert row["done"] and "was" not in row
    assert guards.carries(str(key), "file", confine.KEYS_SID)
    assert not guards.carries(str(key), "file", confine.OFFLINE_SID)
    keeper.remove(everything=True)
    assert descriptors(tmp_path / "profile") == before


def test_taking_the_guards_out_midway_through_a_move_takes_out_both_entries(tmp_path, monkeypatch):
    key, keeper, before, _ = _earlier_guard(tmp_path, monkeypatch, "inside")
    assert guards.carries(str(key.parent), "file", confine.KEYS_SID)
    assert guards.carries(str(key), "file", confine.OFFLINE_SID)
    keeper.remove(everything=True)
    assert descriptors(tmp_path / "profile") == before
