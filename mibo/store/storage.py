"""Crash-conscious primitives for the runtime's plain files: file locks,
durable atomic replacement, private permissions, and rebuildable JSON.
"""
from __future__ import annotations

import contextlib
import errno
import json
import logging
import math
import os
import shutil
import stat
import tempfile
import time
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import TypeVar

logger = logging.getLogger("agent.storage")

PRIVATE_FILE_MODE = 0o600

_T = TypeVar("_T")


def dated_copy(path: str | Path) -> Path:
    """Copy `path` (a `.bak`) beside itself under a name that carries the
    time, which no later backup overwrites: `x.bak` -> `x.20261115-123456.bak`."""
    path = Path(path)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    stem = path.name[:-len(path.suffix)] if path.suffix else path.name
    dated = path.with_name(f"{stem}.{stamp}{path.suffix}")
    n = 1
    while dated.exists():
        n += 1
        dated = path.with_name(f"{stem}.{stamp}-{n}{path.suffix}")
    shutil.copy2(path, dated)
    return dated


def num(value, kind=float):
    """`value` as a number; 0 for anything that is not one."""
    try:
        return kind(value or 0)
    except (TypeError, ValueError):
        return kind(0)


def file_stamp(path: str | Path) -> tuple[int, int, int] | None:
    """(size, mtime_ns, file id) of ``path``, the id telling a file put in its place from the one before; None when
    it cannot be stat'ed."""
    try:
        info = Path(path).stat()
        return info.st_size, info.st_mtime_ns, info.st_ino
    except OSError:
        return None


def disk_full(error: BaseException | None) -> bool:
    """Whether a write failed for want of space; SQLite says so in words of its own ("database or disk is full")."""
    return getattr(error, "errno", None) == errno.ENOSPC or "disk is full" in str(error)


class LockUnavailable(RuntimeError):
    """Raised when a file lock cannot be acquired within its timeout."""


def _set_private_permissions(path: Path) -> None:
    # Windows ACLs do not map to POSIX mode bits.
    with contextlib.suppress(OSError):
        os.chmod(path, PRIVATE_FILE_MODE)


def _sync_directory(directory: Path) -> None:
    """Persist a directory entry update where the platform supports it."""
    if os.name == "nt" or not hasattr(os, "O_DIRECTORY"):
        return
    fd = -1
    try:
        fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
        os.fsync(fd)
    except OSError:
        pass  # some filesystems reject directory fsync
    finally:
        if fd >= 0:
            os.close(fd)


class FileLock:
    """Cross-platform advisory exclusive lock backed by a sidecar file."""

    def __init__(self, path: str | Path, *, timeout: float | None = None):
        self.path = Path(path)
        self.timeout = timeout
        self._fd = -1

    def acquire(self) -> FileLock:
        if self._fd >= 0:
            return self
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, PRIVATE_FILE_MODE)
        _set_private_permissions(self.path)
        deadline = (
            None if self.timeout is None
            else time.monotonic() + max(0.0, float(self.timeout))
        )
        while True:
            try:
                self._try_lock(fd)
                self._fd = fd
                return self
            except OSError as exc:
                if not self._is_busy(exc):
                    os.close(fd)
                    raise
                if deadline is not None and time.monotonic() >= deadline:
                    os.close(fd)
                    raise LockUnavailable(
                        f"lock already held: {self.path}") from exc
                time.sleep(0.02)

    @staticmethod
    def _is_busy(exc: OSError) -> bool:
        return exc.errno in (
            errno.EACCES, errno.EAGAIN, errno.EDEADLK,
            getattr(errno, "EWOULDBLOCK", errno.EAGAIN),
        )

    @staticmethod
    def _try_lock(fd: int) -> None:
        if os.name == "nt":
            import msvcrt  # noqa: PLC0415 platform

            if os.fstat(fd).st_size == 0:
                os.write(fd, b"\0")
                os.fsync(fd)
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl  # noqa: PLC0415 platform

            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

    @staticmethod
    def _unlock(fd: int) -> None:
        if os.name == "nt":
            import msvcrt  # noqa: PLC0415 platform

            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        else:
            import fcntl  # noqa: PLC0415 platform

            fcntl.flock(fd, fcntl.LOCK_UN)

    def release(self) -> None:
        if self._fd < 0:
            return
        fd, self._fd = self._fd, -1
        try:
            self._unlock(fd)
        finally:
            os.close(fd)

    def __enter__(self) -> FileLock:
        return self.acquire()

    def __exit__(self, *_exc) -> None:
        self.release()


_WINDOWS = os.name == "nt"


def _waited(do: Callable[[], _T], tries: int = 20) -> _T:
    """What `do` gives once no other program holds its file: antivirus, a backup or a sync program holds one on Windows
    for an instant. Held for longer than a second, its PermissionError is raised."""
    for _ in range(tries - 1):
        try:
            return do()
        except PermissionError:
            if not _WINDOWS:
                raise
            time.sleep(0.05)
    return do()


def replace(source: str | Path, target: str | Path) -> None:
    """os.replace that waits out a reader. On Windows a file someone has open
    for an instant cannot be replaced, and the page reads settings.json on every poll."""
    _waited(lambda: os.replace(source, target))


# The files whose wait ran out, until one is read again.
_given_up: set[str] = set()
# The text of each file `read_text_known` read, as it was then.
_known: dict[str, str] = {}


def read_waiting(path: str | Path, read: Callable[[Path], _T]) -> _T:
    """What `read` gives of a file that another program may hold: one that is held is waited for (`_waited`), and never
    taken for one that is not there, or the save after it would write over it. While it stays held the next reads of it
    do not wait again: a page or a step reads one many times."""
    key = os.path.abspath(path)
    try:
        found = _waited(lambda: read(Path(path)), 1 if key in _given_up else 20)
    except PermissionError:
        _given_up.add(key)
        raise
    except FileNotFoundError:
        _given_up.discard(key)
        raise
    _given_up.discard(key)
    return found


def read_text_waiting(path: str | Path, encoding: str = "utf-8") -> str:
    """The text of a file that is written back after it is read (`read_waiting`)."""
    return read_waiting(path, lambda file: file.read_text(encoding=encoding))


def forget_known() -> None:
    """What was read is read anew: the home's files were put back from a backup."""
    _known.clear()
    _last.clear()


def read_text_known(path: str | Path, encoding: str = "utf-8") -> str:
    """The text of a small file that only this app writes; while another program holds it, as it was last read or written
    here. PermissionError when it was never read."""
    key = os.path.abspath(path)
    try:
        text = read_text_waiting(path, encoding)
    except FileNotFoundError:
        _known.pop(key, None)
        raise
    except PermissionError:
        text = _known.get(key)
        if text is None:
            raise
    _known[key] = text
    return text


# Ends the name of the copy beside a file whose damage would lose what the person chose (`keep_whole`).
LAST = ".last"
# The text of each such copy, as this process last read or wrote it.
_last: dict[str, str] = {}


def last_whole(path: str | Path) -> str:
    """The text `path` had when it last read as it should; "" where none was kept."""
    try:
        return Path(f"{path}{LAST}").read_bytes().decode("utf-8")
    except (OSError, ValueError):
        return ""


def keep_whole(path: str | Path, text: str) -> None:
    """`text`, which read as the file at `path` should, kept to stand in for it once it no longer does (`last_whole`)."""
    key = os.path.abspath(path)
    if key not in _last:
        _last[key] = last_whole(path)
    if _last[key] != text:
        _last[key] = text
        # The file itself was read all the same.
        with contextlib.suppress(OSError):
            atomic_write_text(f"{path}{LAST}", text)


def unlock(path: str | Path) -> None:
    """Clears what keeps a file from being changed or deleted: Windows' read-only attribute, the Finder's Locked."""
    info = os.stat(path)
    if hasattr(os, "chflags"):
        os.chflags(path, info.st_flags & ~stat.UF_IMMUTABLE)
    os.chmod(path, stat.S_IMODE(info.st_mode) | stat.S_IWUSR)


def _removed(path: str | Path) -> bool:
    try:
        try:
            os.unlink(path)
        except PermissionError:
            # A link's target is not the app's.
            if os.path.islink(path):
                return False
            unlock(path)
            os.unlink(path)
    except FileNotFoundError:
        return True
    except OSError:
        return False
    return True


def remove(paths: Iterable[str | Path], tries: int = 20) -> list:
    """Deletes each file for good, a read-only one too; on Windows one another program holds is tried again every 50 ms,
    `tries` times in all. Those still there."""
    left = [path for path in paths if not _removed(path)]
    for _ in range(tries - 1 if _WINDOWS else 0):
        if not left:
            break
        time.sleep(0.05)
        left = [path for path in left if not _removed(path)]
    return left


def atomic_write_text(path: str | Path, text: str, *,
                      encoding: str = "utf-8", fsync: bool = True) -> None:
    """Durably replace ``path`` through a same-directory temporary file.
    ``fsync=False`` stays atomic but skips the disk wait; only for state that
    can be rebuilt, never a ledger or a lineage."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        # No fchmod on Windows.
        with contextlib.suppress(AttributeError, OSError):
            os.fchmod(fd, PRIVATE_FILE_MODE)
        with os.fdopen(fd, "w", encoding=encoding, newline="\n") as handle:
            fd = -1
            handle.write(text)
            handle.flush()
            if fsync:
                os.fsync(handle.fileno())
        replace(tmp, path)
        if (key := os.path.abspath(path)) in _known:
            _known[key] = text
        _set_private_permissions(path)
        if fsync:
            _sync_directory(path.parent)
    except BaseException:
        if fd >= 0:
            os.close(fd)
        with contextlib.suppress(OSError):
            tmp.unlink()
        raise


def load_rebuildable_json(path: str | Path,
                          parse: Callable[[object], _T]) -> _T | None:
    """``parse(data)`` for a rebuildable JSON file written without fsync; None when absent or damaged, a damaged one
    moved aside as ``<name>.corrupt``. Never for a fsynced file (memory, settings): damage there must stop with an error."""
    path = Path(path)
    try:
        blob = read_waiting(path, Path.read_bytes)
    except FileNotFoundError:
        return None
    try:
        return parse(json.loads(blob.decode("utf-8")))
    except (ValueError, LookupError, TypeError, AttributeError) as exc:
        reason = type(exc).__name__
    aside = path.with_name(path.name + ".corrupt")
    try:
        os.replace(path, aside)
        kept = f"moved aside as {aside.name}"
    except OSError as exc:
        kept = f"could not be moved aside ({exc})"
    logger.warning("%s does not load (%s): %s, starting empty",
                   path, reason, kept)
    return None


def strict_json(data: bytes, error: str):
    """JSON from outside: UTF-8, no NaN or Infinity, no key given twice, no nesting deep enough to break the parser
    (json refuses brackets nested thousands deep with a RecursionError)."""
    def pairs(items: list) -> dict:
        if len({key for key, _ in items}) != len(items):
            raise ValueError(error)
        return dict(items)

    def constant(name: str):
        raise ValueError(error)

    def number(text: str) -> float:
        # 1e400 reads as infinity, which is written back as a word no JSON parser takes.
        value = float(text)
        if not math.isfinite(value):
            raise ValueError(error)
        return value

    try:
        return json.loads(data.decode("utf-8-sig"), object_pairs_hook=pairs, parse_constant=constant,
                          parse_float=number)
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise ValueError(error) from None


def swap_in(place: Path, name: str, files: dict[str, bytes]) -> None:
    """`files` kept as the folder `name` in `place`, in place of what was there: written whole beside it first, so a write that
    fails leaves the earlier folder as it was, then swapped in by two renames."""
    target, staged, aside = place / name, place / f"{name}.new", place / f"{name}.aside"
    if aside.exists() and not target.exists():
        # A swap stopped between its two renames: the earlier folder goes back before anything is cleared.
        os.replace(aside, target)
    for spare in (staged, aside):
        shutil.rmtree(spare, ignore_errors=True)
    staged.mkdir(parents=True)
    try:
        for file, content in files.items():
            (staged / file).write_bytes(content)
    except OSError:
        shutil.rmtree(staged, ignore_errors=True)
        raise
    if target.exists():
        os.replace(target, aside)
    try:
        os.replace(staged, target)
    except OSError:
        if aside.exists():
            os.replace(aside, target)
        raise
    shutil.rmtree(aside, ignore_errors=True)
