"""What tells that a file was not written to since it was looked at: a mark the file system itself moves at every change, which no
program sets as it keeps or copies a file's dates."""
from __future__ import annotations

import ctypes
import functools
import os
import sys
import time

# FILE_READ_ATTRIBUTES, which reads nothing of what the file holds, all sharing, OPEN_EXISTING, and a folder or a link itself.
_LOOKS, _SHARED, _EXISTING, _ITSELF = 0x80, 0x7, 3, 0x02200000
# FSCTL_READ_FILE_USN_DATA, asked for records of version 2, and where one keeps its number in the drive's journal.
_READ_USN, _VERSIONS, _USN = 0x000900EB, (2).to_bytes(2, "little") * 2, 24
# How long ago a change must be for the next one to get another time, off Windows: some file systems keep a second or two [own
# choice, after Git's racy-git rule].
SETTLED_NS = 2_000_000_000


@functools.cache
def _kernel():
    from ctypes import wintypes  # noqa: PLC0415 platform
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD,
                                   wintypes.HANDLE]
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.DeviceIoControl.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                                       ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    return kernel


def changed_at(path: str, info: os.stat_result) -> int:
    """The mark of the last change of the file at `path`, whose lstat is `info`: its number in the drive's change journal, off
    Windows the time its inode last changed; 0 where there is none, or one a change right after may have too."""
    if sys.platform != "win32":
        return info.st_ctime_ns if time.time_ns() - info.st_ctime_ns > SETTLED_NS else 0
    kernel, record, size = _kernel(), ctypes.create_string_buffer(1024), ctypes.c_ulong()
    handle = kernel.CreateFileW(path, _LOOKS, _SHARED, None, _EXISTING, _ITSELF, None)
    if handle in (None, ctypes.c_void_p(-1).value):
        return 0
    try:
        said = kernel.DeviceIoControl(handle, _READ_USN, _VERSIONS, len(_VERSIONS), record, len(record), ctypes.byref(size), None)
    finally:
        kernel.CloseHandle(handle)
    return int.from_bytes(record[_USN:_USN + 8], "little") if said else 0
