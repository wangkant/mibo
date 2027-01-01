"""Keeps the computer from sleeping while a reply, a scheduled run or a background job (shell/jobs.py) is under way, as
Codex does (codex-rs/utils/sleep-inhibitor): a power request on Windows, an IOKit assertion on macOS, systemd-inhibit
or gnome-session-inhibit on Linux. Idle sleep only: the display may still turn off. One hold for however many runs
overlap; the system drops it too when the app ends."""
from __future__ import annotations

import contextlib
import ctypes
import logging
import subprocess
import sys
import threading
from collections.abc import Callable, Iterator
from pathlib import Path

from mibo.store.appfiles import app_settings

logger = logging.getLogger("agent.awake")

# What `powercfg /requests`, `pmset -g assertions` and `systemd-inhibit --list` show as the reason.
REASON = "Mibo is working on a task"
# Windows SDK (winnt.h, minwinbase.h): POWER_REQUEST_CONTEXT_VERSION, POWER_REQUEST_CONTEXT_SIMPLE_STRING,
# PowerRequestSystemRequired.
CONTEXT_VERSION, SIMPLE_STRING, SYSTEM_REQUIRED = 0, 0x1, 1
# IOKit (IOPMLib.h): the assertion Codex takes, and kIOPMAssertionLevelOn; CoreFoundation's kCFStringEncodingUTF8.
MAC_ASSERTION, LEVEL_ON, CF_UTF8 = b"PreventUserIdleSystemSleep", 255, 0x08000100
IOKIT = "/System/Library/Frameworks/IOKit.framework/IOKit"
CORE_FOUNDATION = "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation"
# Codex's Linux backends, in its order. The blocker is `cat` on a pipe rather than Codex's long `sleep`: it ends when
# the app does, crash or not, with no parent-death signal to set.
LINUX = (("systemd-inhibit", "--what=idle", "--mode=block", "--who=Mibo", f"--why={REASON}", "--", "cat"),
         ("gnome-session-inhibit", "--inhibit", "idle", "--reason", REASON, "cat"))

_lock = threading.Lock()
_count = 0
_release: Callable[[], None] | None = None
# Told once until a blocker runs again, as Codex's missing_backend_logged: otherwise every turn would say it.
_missing_told = False


@contextlib.contextmanager
def held(on: bool = True) -> Iterator[None]:
    """Awake for as long as the block runs, however it ends (`on`: the person's switch, Settings › General)."""
    if not on:
        yield
        return
    _take()
    try:
        yield
    finally:
        _give()


def wanted(desktop: Path) -> bool:
    """The person's switch (Settings › General), on unless they turned it off, as Codex's prevent_idle_sleep."""
    return bool(app_settings(desktop).get("awake", True))


def _take() -> None:
    global _count, _release
    with _lock:
        _count += 1
        if _count == 1:
            try:
                _release = _hold()
            except OSError as error:
                # Kept running all the same, as Codex does: the run matters more than the hold.
                logger.warning("no sleep hold: %s", error)


def _give() -> None:
    global _count, _release
    with _lock:
        _count -= 1
        if _count == 0 and _release is not None:
            release, _release = _release, None
            release()


def _hold() -> Callable[[], None] | None:
    if sys.platform == "win32":
        return _windows()
    if sys.platform == "darwin":
        return _mac()
    return _linux()


class _Detailed(ctypes.Structure):
    _fields_ = [("module", ctypes.c_void_p), ("id", ctypes.c_ulong), ("count", ctypes.c_ulong),
                ("strings", ctypes.c_void_p)]


class _Reason(ctypes.Union):
    _fields_ = [("detailed", _Detailed), ("simple", ctypes.c_wchar_p)]


class _Context(ctypes.Structure):
    """REASON_CONTEXT (minwinbase.h)."""
    _fields_ = [("version", ctypes.c_ulong), ("flags", ctypes.c_ulong), ("reason", _Reason)]


def _windows() -> Callable[[], None]:
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.PowerCreateRequest.restype = ctypes.c_void_p
    kernel.PowerCreateRequest.argtypes = [ctypes.POINTER(_Context)]
    kernel.PowerSetRequest.argtypes = kernel.PowerClearRequest.argtypes = [ctypes.c_void_p, ctypes.c_int]
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    context = _Context(CONTEXT_VERSION, SIMPLE_STRING, _Reason(simple=REASON))
    handle = kernel.PowerCreateRequest(ctypes.byref(context))
    # NULL or INVALID_HANDLE_VALUE.
    if not handle or handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    if not kernel.PowerSetRequest(handle, SYSTEM_REQUIRED):
        error = ctypes.get_last_error()
        kernel.CloseHandle(handle)
        raise ctypes.WinError(error)

    def release() -> None:
        kernel.PowerClearRequest(handle, SYSTEM_REQUIRED)
        kernel.CloseHandle(handle)
    return release


def _mac() -> Callable[[], None]:
    iokit, cf = ctypes.CDLL(IOKIT), ctypes.CDLL(CORE_FOUNDATION)
    cf.CFStringCreateWithCString.restype = ctypes.c_void_p
    cf.CFStringCreateWithCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32]
    cf.CFRelease.argtypes = [ctypes.c_void_p]
    iokit.IOPMAssertionCreateWithName.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p,
                                                  ctypes.POINTER(ctypes.c_uint32)]
    iokit.IOPMAssertionRelease.argtypes = [ctypes.c_uint32]
    kind = cf.CFStringCreateWithCString(None, MAC_ASSERTION, CF_UTF8)
    name = cf.CFStringCreateWithCString(None, REASON.encode(), CF_UTF8)
    ident = ctypes.c_uint32(0)
    try:
        failed = iokit.IOPMAssertionCreateWithName(kind, LEVEL_ON, name, ctypes.byref(ident))
    finally:
        cf.CFRelease(kind)
        cf.CFRelease(name)
    if failed:
        raise OSError(f"IOPMAssertionCreateWithName: {failed:#x}")
    return lambda: iokit.IOPMAssertionRelease(ident.value)


def _linux() -> Callable[[], None] | None:
    global _missing_told
    for command in LINUX:
        try:
            blocker = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL)
        except FileNotFoundError:
            continue
        # One that ended at once found no session or no right to block.
        if blocker.poll() is None:
            _missing_told = False
            return lambda: _end(blocker)
    if not _missing_told:
        logger.warning("no sleep hold: neither systemd-inhibit nor gnome-session-inhibit runs here")
        _missing_told = True
    return None


def _end(blocker: subprocess.Popen) -> None:
    blocker.stdin.close()
    blocker.kill()
    blocker.wait()
