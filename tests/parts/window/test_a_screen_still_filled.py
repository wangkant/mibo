"""A video or slides that fill one screen go on filling it while the person works on another (quiet.fills): told by the
windows from the top down and the program that made it quiet, with stand-ins for Windows' calls, one test a rule. And what
fills a screen is no full screen when the app's own screenshot lies there."""
from __future__ import annotations

import ctypes
import sys
from types import SimpleNamespace

import pytest

from mibo.system import quiet

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="the window in front is followed on Windows")

PLAYER, EDITOR = 100, 200
SCREENS = {1: (0, 0, 1920, 1080), 2: (1920, 0, 3840, 1080)}


def window(pid: int, box: tuple, full: bool = False, shown: bool = True, style: int = 0) -> SimpleNamespace:
    return SimpleNamespace(pid=pid, box=box, full=full, shown=shown, style=style)


@pytest.fixture
def screens(monkeypatch):
    """The windows from the top down, the person's editor on the first screen and the video on the second; each may be
    changed."""
    from mibo.system import win32
    now = SimpleNamespace(windows=[window(EDITOR, (0, 0, 1920, 1040)), window(PLAYER, SCREENS[2], full=True)])

    def monitor_info(monitor, info) -> None:
        r = info._obj.rcMonitor
        r.left, r.top, r.right, r.bottom = SCREENS[monitor]
    at = lambda hwnd: now.windows[hwnd]  # noqa: E731
    monkeypatch.setattr(quiet, "_hook", SimpleNamespace())
    monkeypatch.setattr(quiet, "_signalled", PLAYER)
    monkeypatch.setattr(quiet, "_covers_monitor", lambda hwnd: at(hwnd).full)
    monkeypatch.setattr(quiet, "win32", SimpleNamespace(
        MONITORINFO=win32.MONITORINFO, top_windows=lambda: range(len(now.windows)), rect=lambda hwnd: at(hwnd).box,
        shown=lambda hwnd: at(hwnd).shown, pid_of=lambda hwnd: at(hwnd).pid,
        user32=SimpleNamespace(GetMonitorInfoW=monitor_info, GetWindowLongW=lambda hwnd, which: at(hwnd).style)))
    assert ctypes.sizeof(win32.MONITORINFO) == 40
    return now


def test_it_fills_its_own_screen_and_no_other(screens):
    assert quiet.fills(2) and not quiet.fills(1)


def test_a_small_window_over_it_leaves_it_filled_and_a_large_one_does_not(screens):
    over = window(EDITOR, (3000, 100, 3700, 600))
    screens.windows.insert(0, over)
    assert quiet.fills(2)
    over.box = (1920, 0, 3840, 1040)
    assert not quiet.fills(2)
    # Out of sight, or an overlay the pointer goes through, it covers nothing.
    over.shown = False
    assert quiet.fills(2)
    over.shown, over.style = True, 0x20
    assert quiet.fills(2)


def test_slides_on_the_wall_fill_it_when_their_presenter_view_was_in_front(screens):
    # The program's two windows, the presenter view on the first screen, where the person now works in the editor.
    screens.windows.insert(1, window(PLAYER, SCREENS[1], full=True))
    assert quiet.fills(2) and not quiet.fills(1)


def test_out_of_full_screen_or_before_anything_was_it_fills_nothing(screens, monkeypatch):
    screens.windows[1].full = False
    assert not quiet.fills(2)
    screens.windows[1].full = True
    monkeypatch.setattr(quiet, "_signalled", 0)
    assert not quiet.fills(2)


@pytest.mark.parametrize("own, signal", [(False, "fullscreen"), (True, "")])
def test_the_apps_own_screenshot_over_the_whole_screen_is_no_full_screen(monkeypatch, own, signal):
    monkeypatch.setattr(quiet, "_covers_monitor", lambda hwnd: True)
    monkeypatch.setattr(quiet, "win32", SimpleNamespace(
        own_tree=lambda: {PLAYER} if own else set(), shell32=SimpleNamespace(SHQueryUserNotificationState=lambda out: 1),
        user32=SimpleNamespace(GetClassNameW=lambda hwnd, name, most: 0)))
    assert quiet._judge(7, PLAYER, r"C:\tools\viewer.exe", "") == (signal, False)
