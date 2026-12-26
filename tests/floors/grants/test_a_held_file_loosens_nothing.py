"""A file of the home that another program holds as it is read (antivirus, a backup, a sync program) is never taken for one
that is not there: what the person chose, and what an update has to show, hold until it can be read. Nor is one that is
damaged: what it last held whole stands in for it, and the narrower mode where that is not known."""
from __future__ import annotations

import json
import os
from contextlib import contextmanager
from pathlib import Path

import pytest

from mibo import updates
from mibo.app import pastbrowser
from mibo.model import spend, usage
from mibo.safety import acting, rules
from mibo.see import when
from mibo.shell import confine, guards
from mibo.store import appfiles, storage


@contextmanager
def held(monkeypatch, name: str):
    """Another program holds the files of this name, for longer than the app waits."""
    real = Path.read_text

    def reading(path, *args, **kwargs):
        if path.name == name:
            raise PermissionError(13, "in use")
        return real(path, *args, **kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_text", reading)
        patch.setattr(storage.time, "sleep", lambda seconds: None)
        yield


@pytest.mark.parametrize("chosen", ["read", "off"])
def test_a_narrower_mode_is_never_taken_for_the_default(tmp_path, monkeypatch, chosen):
    modes = acting.Modes(tmp_path)
    modes.set(chosen)
    with held(monkeypatch, acting.FILE), pytest.raises(PermissionError):
        modes.mode()
    assert modes.mode() == chosen
    # Read once, it stands while the file is held, and so does what they choose after it.
    for choice in (chosen, "off", "read"):
        modes.set(choice)
        with held(monkeypatch, acting.FILE):
            assert modes.mode() == choice


def _allowed(desktop: Path) -> dict[str, bool]:
    """What stands only as long as nobody turned it off or used it up."""
    return {"unasked work spends": not spend.paused(desktop),
            "pictures go with no question": when.Switch(desktop).on()}


@pytest.mark.parametrize("name", [spend.FILE, usage.USAGE_FILE, when.SWITCH_FILE])
@pytest.mark.parametrize("before", [False, True], ids=["never read here", "read here before"])
def test_what_they_turned_off_or_used_up_stays_so(tmp_path, monkeypatch, name, before):
    when.Switch(tmp_path).set(False)
    book = usage.UsageBook(tmp_path / usage.USAGE_FILE)
    book.add("m", {"prompt_tokens": 90}, 1_700_000_000.0)
    book.flush(1_700_000_000.0)
    monkeypatch.setattr(spend.time, "time", lambda: 1_700_000_000.0)
    monkeypatch.setattr(spend, "STATE_EVERY_S", 0)
    spend.set_limit(tmp_path, {"kind": "tokens", "value": 10})
    storage._known.clear()
    if before:
        assert not any(_allowed(tmp_path).values())
    with held(monkeypatch, name):
        assert not any(_allowed(tmp_path).values())
    assert not any(_allowed(tmp_path).values())


DAMAGES = {"cut short": lambda data: data[:len(data) // 2], "zeroed": lambda data: bytes(len(data)),
           "emptied": lambda data: b"", "another encoding": lambda data: data.decode().encode("utf-16")}


@pytest.mark.parametrize("damage", DAMAGES)
@pytest.mark.parametrize("name", [pastbrowser.SITES, pastbrowser.EVERY_SITE, spend.FILE])
def test_what_they_turned_off_or_limited_stays_so_once_its_file_is_damaged(tmp_path, monkeypatch, name, damage):
    """(2026-12-24: a damaged file read as if they had chosen nothing.)"""
    monkeypatch.setattr(spend, "STATE_EVERY_S", 0)
    no = {pastbrowser.SITES: '{"bank.example": {"task": false}}', pastbrowser.EVERY_SITE: '{"task": false}'}
    chosen = (lambda: storage.atomic_write_text(tmp_path / name, no[name])) if name in no else (
        lambda: spend.set_limit(tmp_path, {"kind": "tokens", "value": 0.5}))
    # A no they said to an earlier version, as the first start without its browser reads it (app/pastbrowser.py).
    reads = (lambda: appfiles.json_to_change(tmp_path / name)) if name in no else lambda: spend.limit_of(tmp_path)
    chosen()
    held = reads()
    (tmp_path / name).write_bytes(DAMAGES[damage]((tmp_path / name).read_bytes()))
    storage.forget_known()
    assert reads() == held and held


@pytest.mark.parametrize("damage", DAMAGES)
@pytest.mark.parametrize("known", [True, False], ids=["read here before", "never read here"])
def test_a_damaged_mode_is_the_one_they_chose_or_the_one_that_only_reads(tmp_path, damage, known):
    """(2026-12-24: it read as the default, which acts.)"""
    modes = acting.Modes(tmp_path)
    assert modes.mode() == acting.DEFAULT, "nobody chose yet"
    modes.set("off")
    if known:
        assert modes.mode() == "off"
    modes.path.write_bytes(DAMAGES[damage](modes.path.read_bytes()))
    storage.forget_known()
    assert modes.mode() == ("off" if known else "read")
    assert modes.set("auto") == modes.mode() == "auto"


@pytest.mark.parametrize("damage", DAMAGES)
def test_a_damaged_rule_table_keeps_what_they_forbade_and_the_damaged_file(tmp_path, damage):
    """(2026-12-24: every row was gone, and a folder set to Never allow was read with no question.)"""
    table = rules.Rules(tmp_path)
    table.put({"kind": "folder", "key": str(tmp_path / "private"), "decision": "deny", "by": "settings"})
    table.put({"kind": "said", "key": "Ask me before every post", "decision": "ask", "by": "said"})
    held = table.rows()
    broken = DAMAGES[damage](table.path.read_bytes())
    table.path.write_bytes(broken)
    # Later than the last read of it by more than a tick of the clock.
    os.utime(table.path, (1, 1))
    assert rules.Rules(tmp_path).rows() == held
    (aside,) = tmp_path.glob(f"{rules.FILE}.corrupted.*")
    assert aside.read_bytes() == broken
    assert appfiles.told_damaged(tmp_path) == [("rules", aside.name)] and not appfiles.told_damaged(tmp_path)


def test_no_command_runs_and_no_guard_is_forgotten_while_their_record_is_held(tmp_path, monkeypatch):
    keeper, there = guards.Keeper(tmp_path), {"on": False, "places": {"mail": {"why": "secrets", "sid": "S-1-5-32-1"}}}
    keeper.write(there)
    with held(monkeypatch, guards.RECORD[-1]):
        # `keep` comes before each command; the others are Settings' and the uninstaller's.
        for change in (keeper.keep, keeper.turn_on, keeper.remove):
            with pytest.raises(confine.Unconfined):
                change()
    assert json.loads(keeper.path.read_text(encoding="utf-8")) == there


def test_a_home_that_took_a_signed_release_takes_no_unsigned_one(tmp_path, monkeypatch):
    monkeypatch.setattr(updates, "SIGNING_KEY", "")
    updates._save(tmp_path, signed=True, ran="0.0.1")
    with held(monkeypatch, updates._state_file(tmp_path).name):
        # The start goes on and settles the last update at the next one.
        updates.settle(tmp_path)
        with pytest.raises(PermissionError):
            updates._signed(tmp_path, b"", None)
    assert updates.outcome(tmp_path) is None
    updates.settle(tmp_path)
    assert updates.outcome(tmp_path)["from"] == "0.0.1"
    with pytest.raises(updates.Refused):
        updates._signed(tmp_path, b"", None)
