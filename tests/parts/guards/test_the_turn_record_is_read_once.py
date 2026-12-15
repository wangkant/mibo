"""The guardrail set of a page request is read from the turn record (chat-doing.json) once while the file stays as it
was, and again as soon as it changes (mibo/guards now and turn)."""
from __future__ import annotations

import json
import os
import time
from types import SimpleNamespace

from mibo import cardwait, guards


def _write(home, record: dict, age_s: float = 0) -> None:
    path = home / "runtime" / "desktop" / "chat-doing.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record), encoding="utf-8")
    if age_s:
        then = time.time() - age_s
        os.utime(path, (then, then))


def _counted(monkeypatch) -> list:
    reads = []
    real = cardwait.doing

    def doing(workspace):
        reads.append(workspace)
        return real(workspace)
    monkeypatch.setattr(cardwait, "doing", doing)
    return reads


def test_many_calls_with_the_file_unchanged_read_it_once(tmp_path, monkeypatch):
    reads = _counted(monkeypatch)
    _write(tmp_path, {"turn": "t1", "set": guards.LEAN, "run": "scheduled"}, age_s=10)
    with guards.serving(SimpleNamespace(home=tmp_path)):
        for _ in range(50):
            assert guards.now() == guards.LEAN and guards.turn()["run"] == "scheduled"
    assert len(reads) == 1


def test_a_change_between_two_calls_is_seen_by_the_second(tmp_path, monkeypatch):
    _write(tmp_path, {"turn": "t1", "set": guards.LEAN}, age_s=10)
    with guards.serving(SimpleNamespace(home=tmp_path)):
        assert guards.now() == guards.LEAN
        _write(tmp_path, {"turn": "t1", "set": guards.FULL})
        assert guards.now() == guards.FULL
        (tmp_path / "runtime" / "desktop" / "chat-doing.json").unlink()
        assert guards.now() == guards.FULL and guards.turn() == {}


def test_a_file_written_just_now_is_read_every_time(tmp_path, monkeypatch):
    # Two writes inside one tick of the file clock, of the same size, carry the same stamp: a fresh file is not
    # trusted by its stamp.
    reads = _counted(monkeypatch)
    with guards.serving(SimpleNamespace(home=tmp_path)):
        _write(tmp_path, {"turn": "t1", "set": guards.LEAN})
        assert guards.now() == guards.LEAN
        _write(tmp_path, {"turn": "t1", "set": "none"})
        assert guards.now() == guards.FULL
    assert len(reads) == 2


def test_a_stamp_in_whole_seconds_is_never_trusted(tmp_path, monkeypatch):
    # A file system that keeps whole seconds may run its clock late: an old-looking stamp there proves nothing.
    reads = _counted(monkeypatch)
    _write(tmp_path, {"turn": "t1", "set": guards.LEAN})
    then = (int(time.time()) - 60) * 1_000_000_000
    os.utime(tmp_path / "runtime" / "desktop" / "chat-doing.json", ns=(then, then))
    with guards.serving(SimpleNamespace(home=tmp_path)):
        assert guards.now() == guards.LEAN and guards.now() == guards.LEAN
    assert len(reads) == 2


def test_a_file_put_in_its_place_with_the_same_size_and_time_is_seen(tmp_path):
    path = tmp_path / "runtime" / "desktop" / "chat-doing.json"
    _write(tmp_path, {"turn": "t1", "set": guards.LEAN}, age_s=10)
    kept = path.stat().st_mtime_ns
    with guards.serving(SimpleNamespace(home=tmp_path)):
        assert guards.now() == guards.LEAN
        # As the turn record is written: a new file, moved over the old one.
        new = path.with_suffix(".tmp")
        new.write_text(json.dumps({"turn": "t1", "set": guards.FULL}), encoding="utf-8")
        os.utime(new, ns=(kept, kept))
        os.replace(new, path)
        assert path.stat().st_size == len(json.dumps({"turn": "t1", "set": guards.LEAN}))
        assert guards.now() == guards.FULL
