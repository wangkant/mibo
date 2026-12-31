"""The browser the person opens links with, and a window of its own in it for Mibo's work: their profile, so they are signed
in where they are signed in."""
from __future__ import annotations

import contextlib
import ctypes
import ctypes.wintypes as w
import os
import subprocess
import time
import uuid
from collections.abc import Callable
from pathlib import Path

from mibo.system import uia, win32
from mibo.system.heldkeys import Held

# How long a browser has to show its new window: one that is not running yet starts first [own choice].
OPENS_S = 25.0
# How long after it is asked a browser that shows no window is taken to have been closing [own choice].
CLOSED_S = 5.0
# The front is taken once the person left the keyboard and the mouse alone this long, and longer where a word may stand half
# typed in an input method, and where one does: choosing its characters takes a moment. It waits for that so long at most, and
# for the end of a word that is being written then so much longer [own choice].
RESTS_S, COMPOSES_S, HALF_S, RESTS_MAX_S, WORD_MAX_S = 1.5, 3.5, 8.0, 10.0, 15.0
# How long a window of a kind not known here has to show that it holds a page [own choice].
SHOWS_S = 8.0
# How long after its window is there a browser may still take the front: one that has just started does so late [own choice].
COMES_S = 12.0
# How long a new window of Firefox's that others cover is in sight at a time, until it tells its page [own choice].
DRAWN_S = 0.4
# The library beside Firefox's program file and its kin's; every other browser on Windows is of Chromium's.
GECKO_LIBRARY = "xul.dll"
# What each kind takes for "a new window", and the class of the windows it draws.
NEW_WINDOW = {True: "-new-window", False: "--new-window"}
WINDOW_CLASSES = ("Chrome_WidgetWin_1", "MozillaWindowClass")


# How the browsers mark a private window: Firefox by the program id it gives it, Edge in its title in every language, Chrome
# by its profile button alone, whose word is known here for the languages of the interface.
PRIVATE_ID, PRIVATE_TITLE, PROFILE_BUTTON = "PrivateBrowsingAUMID", "InPrivate", "AvatarToolbarButton"
PRIVATE_WORDS = ("incognito", "inkognito", "incógnito", "navigation privée", "anônima", "инкогнито", "シークレット", "시크릿", "无痕", "無痕")


def rests(waited: float = 0) -> float:
    """How long the person has to be still before the front is taken; who writes on in an input method is not waited for so long
    once half of the time to wait is over, unless the word is known to be half typed."""
    if win32.half_typed():
        return HALF_S
    if win32.half_typed() is False:
        return RESTS_S
    return COMPOSES_S if waited < RESTS_MAX_S / 2 and win32.composes() else RESTS_S


def edge() -> str:
    """Microsoft Edge's program file, which Windows has; "" where it was taken off."""
    import winreg  # noqa: PLC0415 platform
    with contextlib.suppress(OSError):
        return winreg.QueryValue(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe")
    return ""


def default() -> str:
    """The program file that opens https links for this person, "" when Windows names none."""
    shlwapi = ctypes.WinDLL("shlwapi")
    size = w.DWORD(1024)
    path = ctypes.create_unicode_buffer(size.value)
    # ASSOCF_IS_PROTOCOL, ASSOCSTR_EXECUTABLE (shlwapi.h).
    failed = shlwapi.AssocQueryStringW(0x1000, 2, "https", "open", path, ctypes.byref(size))
    return "" if failed or not os.path.isfile(path.value) else path.value


def is_browser(hwnd: int) -> bool:
    """A window that could hold a page of a browser: drawn by an engine that draws them, by a program that opens links."""
    return win32.class_of(hwnd) in WINDOW_CLASSES and (
        os.path.normcase(win32.exe_of(win32.pid_of(hwnd))) in _programs())


def private(hwnd: int, profile: str = "") -> bool:
    """A private window, which is not read; `profile` the name of its profile button."""
    return PRIVATE_TITLE in win32.title_of(hwnd) or PRIVATE_ID in _program_id(hwnd) or any(
        word in profile.casefold() for word in PRIVATE_WORDS)


class _Key(ctypes.Structure):
    _fields_ = [("fmtid", ctypes.c_ubyte * 16), ("pid", w.DWORD)]


def _program_id(hwnd: int) -> str:
    """The id a window goes by on the taskbar (System.AppUserModel.ID), "" when it has none of its own."""
    def ident(text: str):
        return (ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID(text).bytes_le)
    store, value = ctypes.c_void_p(), (ctypes.c_ulonglong * 3)()
    shell32 = ctypes.WinDLL("shell32")
    with contextlib.suppress(OSError):
        ctypes.WinDLL("ole32").CoInitializeEx(None, 0)
    # propsys.h: IPropertyStore, its GetValue the sixth entry of its table.
    if shell32.SHGetPropertyStoreForWindow(w.HWND(hwnd), ident("886d8eeb-8cf2-4446-8d02-cdba1dbdcf99"), ctypes.byref(store)):
        return ""
    table = ctypes.cast(store, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    key = _Key(ident("9f4c2855-9f79-4b39-a8d0-e1d42de1d5f3"), 5)
    ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(table[5])(store, ctypes.byref(key), value)
    ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(table[2])(store)
    # VT_LPWSTR
    return ctypes.wstring_at(value[1]) if value[0] & 0xFFFF == 31 and value[1] else ""


def _programs() -> set[str]:
    """The browsers Windows lists on this computer (StartMenuInternet), and the default one."""
    import winreg  # noqa: PLC0415 platform
    found = {default()}
    for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for key in (r"SOFTWARE\Clients\StartMenuInternet", r"SOFTWARE\WOW6432Node\Clients\StartMenuInternet"):
            try:
                with winreg.OpenKey(root, key) as listed:
                    for n in range(winreg.QueryInfoKey(listed)[0]):
                        with winreg.OpenKey(listed, winreg.EnumKey(listed, n) + r"\shell\open\command") as command:
                            found.add(winreg.QueryValue(command, "").split('"')[1::2][0] if '"' in winreg.QueryValue(
                                command, "") else winreg.QueryValue(command, ""))
            except OSError:
                continue
    return {os.path.normcase(path) for path in found if path}


def _windows(exe: str, known: bool = True) -> set[int]:
    """The browser's own windows; `known` off, those of a kind not known here too, which have a title."""
    return {h for h in win32.top_windows() if win32.shown(h) and not win32.owner_of(h) and (
                win32.class_of(h) in WINDOW_CLASSES or (not known and win32.title_of(h)))
            and os.path.normcase(win32.exe_of(win32.pid_of(h))) == os.path.normcase(exe)}


def _comes_of_it(hwnd: int, exe: str, there: set[int], found: int = 0) -> bool:
    """Whether a window in front came of the browser being asked for a page: any new one of its, as one that starts has others before
    its own, or one nobody sees, which a Firefox that runs brings up to be told the address. In a browser that ran, once the page's
    window is `found` any other is theirs: they press Ctrl+N, or a button that opens a sign-in or a file window."""
    if found:
        return found in (hwnd, win32.owner_of(hwnd))
    return (hwnd not in there or not win32.shown(hwnd)) and os.path.normcase(win32.exe_of(win32.pid_of(hwnd))) == os.path.normcase(exe)


def _under(hwnd: int, front: int) -> None:
    """A new window behind the one they are in, whose place over the others it may have taken: the uppermost of those that are not
    over all others, behind which it would be one itself."""
    if win32.foreground() != front:
        return
    # GWL_EXSTYLE, WS_EX_TOPMOST
    over = next((one for one in win32.top_windows() if one != hwnd and win32.shown(one) and not win32.user32.GetWindowLongW(one, -20) & 0x8), 0)
    if over:
        # SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE
        win32.user32.SetWindowPos(hwnd, over, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)


def _start(command: list[str]) -> subprocess.Popen:
    return subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)


def open_window(url: str, *, halted: Callable[[], str] = lambda: "", exe: str = "", arguments: tuple[str, ...] = (),
                holds: Callable[[int], int] = lambda hwnd: 1) -> int:
    """A new window of the person's browser on `url`, behind the one they are in: its handle. `exe` and `arguments` stand
    for the browser and what it is started with where that is not theirs (a test's own profile). `holds`: how many tabs a window
    has where the one in front has that page, else 0; asked where a browser that was not running brings back others with it.
    Stopped once the browser was asked, the window is closed where it holds that page alone."""
    exe = exe or default()
    if not exe:
        raise uia.Refused("[failed] Windows names no browser that opens links on this computer")
    gecko = (Path(exe).parent / GECKO_LIBRARY).exists()
    before, unlike, there = _windows(exe), _windows(exe, known=False), set(win32.top_windows())
    began = time.monotonic()
    while win32.idle_s() < rests(waited := time.monotonic() - began) and not halted() and (
            waited < RESTS_MAX_S or (waited < RESTS_MAX_S + WORD_MAX_S and win32.half_typed())):
        time.sleep(0.05)
    if halted():
        raise uia.Refused(f"[{halted()}] nothing was opened")

    locked = win32.pid_of(win32.foreground()) in win32.own_tree() and win32.lock_front(True)
    try:
        # Until its window is there the one they are in is the only one that is no work of it: a Firefox that runs brings the one of
        # theirs used last in front to open another.
        stays, alone = {win32.foreground()}, [0]
        with Held(lambda hwnd: _comes_of_it(hwnd, exe, stays, alone[0])) as held:
            started = _start([exe, *arguments, NEW_WINDOW[gecko], url])
            began, found = time.monotonic(), 0
            # Once asked, the browser opens the page whatever comes: its window is waited for though they stop, to be closed then.
            while not found and time.monotonic() < began + OPENS_S:
                time.sleep(0.05)
                found = next(iter(_windows(exe) - before), 0)
                if not found and time.monotonic() > began + SHOWS_S:
                    found = next(iter(_windows(exe, known=False) - unlike), 0)
                if not found and started.poll() is not None and not before and time.monotonic() > began + CLOSED_S and not _windows(exe):
                    if halted():
                        break
                    # It handed the page to a browser that was just closing: nothing of it runs now, so it is started anew.
                    started, began = _start([exe, *arguments, NEW_WINDOW[gecko], url]), time.monotonic()
            if found:
                # It comes to the front a moment after it is there, or much later.
                _under(found, held.front)
                time.sleep(0.3)
                _under(found, held.front)
                stays |= there
                alone[0] = found if before else 0
                held.stay(COMES_S)
    finally:
        if locked:
            win32.lock_front(False)
    until = time.monotonic() + SHOWS_S
    # The person's own windows come back with it: the page's is told by its address. Where they stopped it, that is the one closed.
    while found and (len(new := _windows(exe) - before) > 1 or halted()) and time.monotonic() < until:
        found = next(filter(holds, new), 0) or found
        if holds(found):
            break
        for one in filter(win32.covered_whole, new if gecko else ()):
            # Firefox loads nothing in a window that was never drawn (page.Sight).
            with win32.at_the_edge(one):
                time.sleep(DRAWN_S)
        time.sleep(0.2)
    if halted():
        if found and holds(found) == 1:
            win32.close(found)
        raise uia.Refused(f"[{halted()}] nothing was opened")
    if not found:
        raise uia.Refused(f"[failed] {Path(exe).name} was asked for a new window and showed none")
    return found
