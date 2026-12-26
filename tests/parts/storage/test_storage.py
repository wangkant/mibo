"""What the app keeps on disk survives (mibo/store/storage.py, mibo/store/paths.py): one running copy per home, whole
replacements readable only by the person, nothing written outside the home, and state that a power cut damaged
started over."""
from __future__ import annotations

import logging
import os
import stat
from pathlib import Path

import pytest

from mibo.store import paths, storage


def test_a_second_running_copy_is_refused_by_the_home_lock(tmp_path: Path) -> None:
    # As app/welcome.py holds one copy per home.
    lock = tmp_path / "welcome.lock"
    first, second = storage.FileLock(lock, timeout=0), storage.FileLock(lock, timeout=0)
    first.acquire()
    try:
        with pytest.raises(storage.LockUnavailable):
            second.acquire()
    finally:
        first.release()
    # Free again once the first lets go.
    second.acquire()
    second.release()


def test_a_replacement_is_whole_leaves_no_temporary_file_and_is_private(tmp_path: Path) -> None:
    path = tmp_path / "state.json"
    storage.atomic_write_text(path, '{"version":1}\n')
    storage.atomic_write_text(path, '{"version":2}\n')
    assert path.read_text(encoding="utf-8") == '{"version":2}\n'
    assert list(tmp_path.glob(f".{path.name}.*.tmp")) == []
    if os.name != "nt":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_the_runtime_folder_never_leaves_the_home(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(paths, "ROOT", tmp_path.resolve())
    monkeypatch.setenv("AGENT_RUNTIME_DIR", "state/runtime")
    assert paths.runtime_dir() == (tmp_path / "state" / "runtime").resolve()
    inside = (tmp_path / "absolute-runtime").resolve()
    monkeypatch.setenv("AGENT_RUNTIME_DIR", str(inside))
    assert paths.runtime_dir() == inside
    for outside in (str((tmp_path.parent / "outside").resolve()), "../escape"):
        monkeypatch.setenv("AGENT_RUNTIME_DIR", outside)
        with pytest.raises(ValueError):
            paths.runtime_dir()
    monkeypatch.setenv("AGENT_RUNTIME_DIR", "runtime")
    with pytest.raises(ValueError):
        paths.resolve_runtime_state_file("../../outside.json")
    monkeypatch.delenv("AGENT_RUNTIME_DIR")
    assert paths.runtime_dir() == (tmp_path / "runtime").resolve()


def test_a_rebuildable_file_loads_or_is_moved_aside(tmp_path: Path, caplog) -> None:
    """State written without fsync can come back empty or cut off after a power cut: its loader starts
    empty and keeps the file for a look."""
    caplog.set_level(logging.WARNING, logger="agent.storage")

    def as_dict(data):
        if not isinstance(data, dict):
            raise ValueError("not an object")
        return data

    assert storage.load_rebuildable_json(tmp_path / "absent.json", as_dict) is None
    assert not caplog.records and not list(tmp_path.iterdir())
    good = tmp_path / "good.json"
    good.write_text('{"a": 1}', encoding="utf-8")
    assert storage.load_rebuildable_json(good, as_dict) == {"a": 1}
    assert good.read_text(encoding="utf-8") == '{"a": 1}' and not caplog.records

    path, aside = tmp_path / "state.json", tmp_path / "state.json.corrupt"
    cases = (
        ("zero-byte", b"", as_dict),
        ("truncated", b'{"a": {"b": [1, 2', as_dict),
        ("not utf-8", b'{"a": "' + bytes([0xff, 0xfe]) + b'"}', as_dict),
        ("wrong top-level type", b"[1, 2]", as_dict),
        ("missing key", b"{}", lambda data: data["rows"]),
        ("wrong inner type", b'{"rows": 3}', lambda data: sorted(data["rows"])),
        ("not a mapping", b"7", lambda data: data.items()),
    )
    for label, blob, parse in cases:
        caplog.clear()
        path.write_bytes(blob)
        assert storage.load_rebuildable_json(path, parse) is None, label
        # Moved aside, replacing an older one, with one warning naming the file.
        assert not path.exists() and aside.read_bytes() == blob, label
        said = [r.getMessage() for r in caplog.records]
        assert len(said) == 1 and str(path) in said[0], label
    assert sorted(p.name for p in tmp_path.iterdir()) == ["good.json", "state.json.corrupt"]


def test_a_rebuildable_loader_hides_only_a_bad_file(tmp_path: Path, caplog, monkeypatch) -> None:
    caplog.set_level(logging.WARNING, logger="agent.storage")
    path = tmp_path / "state.json"
    path.write_text("{}", encoding="utf-8")

    def broken(data):
        raise RuntimeError("a bug in the loader")

    # A loader bug is not mistaken for a bad file.
    with pytest.raises(RuntimeError):
        storage.load_rebuildable_json(path, broken)
    assert path.exists() and not (tmp_path / "state.json.corrupt").exists()
    # A file that cannot be read still stops.
    folder = tmp_path / "folder.json"
    folder.mkdir()
    with pytest.raises(OSError):
        storage.load_rebuildable_json(folder, dict)
    assert folder.is_dir()

    def locked(src, dst):
        raise PermissionError("in use")

    # A bad file that cannot be moved still starts empty, with the one warning saying so.
    path.write_bytes(b"")
    caplog.clear()
    with monkeypatch.context() as patched:
        patched.setattr(storage.os, "replace", locked)
        assert storage.load_rebuildable_json(path, dict) is None
    said = [r.getMessage() for r in caplog.records]
    assert path.exists() and len(said) == 1 and "could not be moved aside" in said[0]


def _refusing(monkeypatch, name: str, held: Path, times: int) -> list:
    """`storage.os.<name>` as Windows answers while another program holds `held`, `times` times."""
    real, refusals = getattr(os, name), [PermissionError(13, "in use")] * times

    def refuse(path, *args, **kwargs):
        if Path(path) == held and refusals:
            raise refusals.pop()
        return real(path, *args, **kwargs)
    monkeypatch.setattr(storage.os, name, refuse)
    monkeypatch.setattr(storage, "_WINDOWS", True)
    monkeypatch.setattr(storage.time, "sleep", lambda seconds: None)
    return refusals


def test_files_are_deleted_read_only_ones_too_and_one_that_is_held_is_waited_for(tmp_path: Path, monkeypatch) -> None:
    fixed, held, stays = (tmp_path / name for name in ("fixed.txt", "held.txt", "stays.txt"))
    for path in (fixed, held, stays):
        path.write_text("x", encoding="utf-8")
    fixed.chmod(0o444)
    refusals = _refusing(monkeypatch, "unlink", held, 7)
    assert storage.remove([fixed, held, stays, tmp_path / "gone.txt"]) == [] and not refusals
    assert list(tmp_path.iterdir()) == []
    stays.write_text("x", encoding="utf-8")
    _refusing(monkeypatch, "unlink", stays, 10_000)
    assert storage.remove([stays]) == [stays] and stays.exists()


def test_a_file_to_write_back_is_waited_for_and_never_taken_for_a_missing_one(tmp_path: Path, monkeypatch) -> None:
    kept = tmp_path / "kept.json"
    kept.write_text("mine", encoding="utf-8")
    real, refusals = Path.read_text, [PermissionError(13, "in use")] * 3

    def reading(path, *args, **kwargs):
        if refusals:
            raise refusals.pop()
        return real(path, *args, **kwargs)
    monkeypatch.setattr(Path, "read_text", reading)
    monkeypatch.setattr(storage, "_WINDOWS", True)
    monkeypatch.setattr(storage.time, "sleep", lambda seconds: None)
    assert storage.read_text_waiting(kept) == "mine"
    refusals += [PermissionError(13, "in use")] * 10_000
    with pytest.raises(PermissionError):
        storage.read_text_waiting(kept)
    refusals.clear()
    with pytest.raises(FileNotFoundError):
        storage.read_text_waiting(tmp_path / "none.json")


def test_a_file_that_stays_held_is_waited_for_once_and_reads_as_it_was_known(tmp_path: Path, monkeypatch) -> None:
    kept = tmp_path / "kept.json"
    kept.write_text("mine", encoding="utf-8")
    real, held, waits = Path.read_text, [True], []

    def reading(path, *args, **kwargs):
        if held:
            raise PermissionError(13, "in use")
        return real(path, *args, **kwargs)
    monkeypatch.setattr(Path, "read_text", reading)
    monkeypatch.setattr(storage, "_WINDOWS", True)
    monkeypatch.setattr(storage.time, "sleep", waits.append)
    for _ in range(3):
        with pytest.raises(PermissionError):
            storage.read_text_known(kept)
    # About a second in all, however often a page or a step reads it.
    assert sum(waits) == pytest.approx(0.95)
    held.clear()
    assert storage.read_text_known(kept) == "mine"
    held.append(True)
    waits.clear()
    assert [storage.read_text_known(kept) for _ in range(3)] == ["mine"] * 3
    # Free in between, it is waited for anew.
    assert sum(waits) == pytest.approx(0.95)
    storage.atomic_write_text(kept, "mine, changed")
    assert storage.read_text_known(kept) == "mine, changed"
    held.clear()
    kept.unlink()
    with pytest.raises(FileNotFoundError):
        storage.read_text_known(kept)


def test_a_replace_waits_out_a_reader_on_windows(tmp_path: Path, monkeypatch) -> None:
    """The page reads .env on every poll; Windows refuses to replace an open file."""
    target = tmp_path / ".env"
    target.write_text("old", encoding="utf-8")
    real, refusals = os.replace, [PermissionError(5, "Access is denied")] * 3

    def busy(source, destination):
        if refusals:
            raise refusals.pop()
        real(source, destination)

    monkeypatch.setattr(storage.os, "replace", busy)
    monkeypatch.setattr(storage, "_WINDOWS", True)
    monkeypatch.setattr(storage.time, "sleep", lambda seconds: None)
    storage.atomic_write_text(target, "new")
    assert target.read_text(encoding="utf-8") == "new" and not refusals
