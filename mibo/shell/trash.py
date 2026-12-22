"""The Trash on macOS and Linux, where files.recycle sends what is deleted there: Foundation's on macOS, the
freedesktop.org Trash specification's on Linux (specifications.freedesktop.org/trash/1.0). Where each item went is
kept, so that undo can bring it back (shell/checkpoint.py)."""
from __future__ import annotations

import contextlib
import functools
import os
import stat
import sys
import time
from urllib.parse import quote

# {path: {"place": where it lies in the Trash, "mark": what tells it there}}, until the turn's list takes it over.
PLACED: dict[str, dict] = {}
# A file name's most bytes on Linux (limits.h, NAME_MAX), which the name of its .trashinfo file must keep to.
_NAME_MAX = 255
# NSSearchPathDirectory's NSTrashDirectory and NSSearchPathDomainMask's NSUserDomainMask (NSPathUtilities.h).
_TRASH_DIRECTORY, _USER_DOMAIN = 102, 1


def move(path: str) -> bool:
    """One item moved to the Trash whole, a link as itself; False when it is still where it was."""
    path = os.path.abspath(path)
    place = _mac_move(path) if sys.platform == "darwin" else _linux_move(path)
    if place:
        PLACED[path] = {"place": place, "mark": mark(place)}
    return bool(place)


def takes(path: str) -> bool:
    """Whether the volume `path` is on has a Trash to move it to."""
    path = os.path.abspath(path)
    return _mac_takes(path) if sys.platform == "darwin" else any(_usable(trash) for trash, _ in _trashes(path))


def mark(place: str) -> str:
    """What tells an item in the Trash from a later one of its name, put there once the Trash was emptied: its record
    on Linux, its file number on macOS; "" when that cannot be read."""
    try:
        if sys.platform == "darwin":
            return str(os.lstat(place).st_ino)
        with open(_record(place), encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def restored(place: str) -> None:
    """What belongs to an item moved back out of the Trash goes with it: its .trashinfo record on Linux."""
    if sys.platform != "darwin":
        with contextlib.suppress(OSError):
            os.unlink(_record(place))


# ---------------------------------------------------------------- Linux

def _record(place: str) -> str:
    """The .trashinfo record of an item in a Trash's files folder."""
    return os.path.join(os.path.dirname(os.path.dirname(place)), "info", os.path.basename(place) + ".trashinfo")


def _nearest(path: str) -> str:
    """`path`, or the nearest folder above it that is there."""
    while not os.path.exists(path) and os.path.dirname(path) != path:
        path = os.path.dirname(path)
    return path


def _trashes(path: str) -> list[tuple[str, str]]:
    """The Trash folders `path` may go to, in the specification's order, each with the folder its records are relative
    to ("" in the home's, which holds full paths): the home's for what is on its file system, else .Trash/<uid> at
    the top of the volume, where an administrator made .Trash, else .Trash-<uid>. The home's is not used for another
    volume's files, which the specification leaves open: a copy of what is deleted would take long."""
    data = os.environ.get("XDG_DATA_HOME") or ""
    if not os.path.isabs(data):
        data = os.path.join(os.path.expanduser("~"), ".local", "share")
    parent = _nearest(os.path.dirname(path))
    device = os.stat(parent).st_dev
    if os.stat(_nearest(data)).st_dev == device:
        return [(os.path.join(data, "Trash"), "")]
    top = os.path.realpath(parent)
    while not os.path.ismount(top):
        top = os.path.dirname(top)
    shared, own = os.path.join(top, ".Trash"), str(os.getuid())
    try:
        info = os.lstat(shared)
    except OSError:
        info = None
    # "The sticky bit is set" and "not a symbolic link", or it must not be used.
    checked = info is not None and stat.S_ISDIR(info.st_mode) and info.st_mode & stat.S_ISVTX
    return [*([(os.path.join(shared, own), top)] if checked else []), (os.path.join(top, f".Trash-{own}"), top)]


def _usable(trash: str) -> bool:
    """Whether a Trash folder is there, a plain folder of the person's own, or could be made."""
    if os.path.lexists(trash):
        info = os.lstat(trash)
        return stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and os.access(trash, os.W_OK | os.X_OK)
    return os.access(_nearest(trash), os.W_OK | os.X_OK)


def _linux_move(path: str) -> str:
    """Where `path` lies in the first Trash that took it, or ""."""
    for trash, top in _trashes(path):
        with contextlib.suppress(OSError):
            os.makedirs(trash, 0o700, exist_ok=True)
            if _usable(trash):
                return _put(path, trash, top)
    return ""


def _put(path: str, trash: str, top: str) -> str:
    """The record first, under a name taken with O_EXCL, then the item under the same name."""
    files = os.path.join(trash, "files")
    for folder in (files, os.path.join(trash, "info")):
        os.makedirs(folder, 0o700, exist_ok=True)
    # `top` is a real path, and the way to the item may be through a link.
    real = os.path.join(os.path.realpath(os.path.dirname(path)), os.path.basename(path))
    said = os.path.relpath(real, top) if top else path
    record = (f"[Trash Info]\nPath={quote(os.fsencode(said))}\n"
              f"DeletionDate={time.strftime('%Y-%m-%dT%H:%M:%S')}\n").encode()
    stem, ext = os.path.splitext(os.path.basename(path))
    room = _NAME_MAX - len(os.fsencode(ext)) - len(".trashinfo") - len(".999999")
    if len(os.fsencode(stem)) > room:
        stem = os.fsencode(stem)[:max(1, room)].decode("utf-8", "ignore")
    n = 1
    while True:
        name = f"{stem}.{n}{ext}" if n > 1 else stem + ext
        n += 1
        place = os.path.join(files, name)
        info = _record(place)
        try:
            handle = os.open(info, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            continue
        try:
            with os.fdopen(handle, "wb") as f:
                f.write(record)
            # An item left there with no record keeps its place: a rename would replace it.
            if not os.path.lexists(place):
                os.rename(path, place)
                return place
        except OSError:
            os.unlink(info)
            raise
        os.unlink(info)


# ---------------------------------------------------------------- macOS

@functools.cache
def _objc():
    """The Objective-C runtime, with Foundation loaded: through ctypes, since only an install with the app's window
    has PyObjC."""
    import ctypes  # noqa: PLC0415 platform
    ctypes.CDLL("/System/Library/Frameworks/Foundation.framework/Foundation")
    objc = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
    objc.objc_getClass.restype = objc.sel_registerName.restype = ctypes.c_void_p
    objc.objc_getClass.argtypes = objc.sel_registerName.argtypes = [ctypes.c_char_p]
    objc.objc_autoreleasePoolPush.restype = ctypes.c_void_p
    objc.objc_autoreleasePoolPop.argtypes = [ctypes.c_void_p]
    objc.objc_autoreleasePoolPop.restype = None
    return objc


def _send(result, target, message: bytes, kinds: tuple = (), *args):
    """objc_msgSend, called as the method it reaches is declared."""
    import ctypes  # noqa: PLC0415 platform
    call = ctypes.CFUNCTYPE(result, ctypes.c_void_p, ctypes.c_void_p, *kinds)(("objc_msgSend", _objc()))
    return call(target, _objc().sel_registerName(message), *args)


@contextlib.contextmanager
def _foundation(path: str):
    """(the default NSFileManager, `path` as an NSURL, a link as itself), in an autorelease pool of its own."""
    import ctypes  # noqa: PLC0415 platform
    objc = _objc()
    pool = objc.objc_autoreleasePoolPush()
    try:
        yield (_send(ctypes.c_void_p, objc.objc_getClass(b"NSFileManager"), b"defaultManager"),
               _send(ctypes.c_void_p, objc.objc_getClass(b"NSURL"),
                     b"fileURLWithFileSystemRepresentation:isDirectory:relativeToURL:",
                     (ctypes.c_char_p, ctypes.c_bool, ctypes.c_void_p), os.fsencode(path),
                     os.path.isdir(path) and not os.path.islink(path), None))
    finally:
        objc.objc_autoreleasePoolPop(pool)


def _mac_move(path: str) -> str:
    """-[NSFileManager trashItemAtURL:resultingItemURL:error:]: where the item lies in the Trash, "The actual name of
    the item may be changed when moving it", or "" when it was not moved."""
    import ctypes  # noqa: PLC0415 platform
    with _foundation(path) as (manager, url):
        place = ctypes.c_void_p()
        moved = _send(ctypes.c_bool, manager, b"trashItemAtURL:resultingItemURL:error:",
                      (ctypes.c_void_p,) * 3, url, ctypes.addressof(place), None)
        return os.fsdecode(_send(ctypes.c_char_p, place.value, b"fileSystemRepresentation")) if moved else ""


def _mac_takes(path: str) -> bool:
    """-[NSFileManager URLForDirectory:inDomain:appropriateForURL:create:error:] names the Trash of the URL's volume;
    none where the volume has none, as most network volumes."""
    import ctypes  # noqa: PLC0415 platform
    with _foundation(_nearest(path)) as (manager, url):
        return bool(_send(ctypes.c_void_p, manager, b"URLForDirectory:inDomain:appropriateForURL:create:error:",
                          (ctypes.c_ulong, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_bool, ctypes.c_void_p),
                          _TRASH_DIRECTORY, _USER_DOMAIN, url, False, None))
