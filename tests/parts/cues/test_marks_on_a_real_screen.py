"""The marks of the character's hand on a real screen (mibo/cues/layer.Layer), over a plain window the test makes:
they show, the window in front stays in front, a click at a mark still reaches the window under it, Windows keeps
them out of captures and the window's own picture is the same with and without them, and nothing of them is left
once they are cleared. Needs a display: the sandbox's programs suite runs it (tools/sandbox/programs.py)."""
from __future__ import annotations

import ctypes
import ctypes.wintypes as w
import sys
import threading
import time

import pytest

if sys.platform != "win32":
    pytest.skip("the layer's windows are Windows'", allow_module_level=True)

from mibo.cues import layer
from mibo.system import win32

pytestmark = pytest.mark.window
user32 = win32.user32
WDA_EXCLUDEFROMCAPTURE = 0x11
# GWL_EXSTYLE's bits: layered, lets input through, never activated, no taskbar button.
QUIET = 0x00080000 | 0x00000020 | 0x08000000 | 0x00000080


def marks_up() -> list[int]:
    return [h for h in win32.top_windows() if win32.class_of(h) == layer.CLASS and user32.IsWindowVisible(h)]


def until(holds, seconds: float = 3.0) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if holds():
            return True
        time.sleep(0.03)
    return bool(holds())


def picture(hwnd: int) -> bytes:
    """The window's own picture, once it stays the same: a window just made is composed a moment after it is drawn."""
    seen = [b""]

    def still() -> bool:
        time.sleep(0.2)
        seen.append(win32.capture(hwnd)[0].tobytes())
        return seen[-1] == seen[-2]
    assert until(still, 5.0), "its picture keeps changing"
    return seen[-1]


class Shown:
    """A plain window of the test's own at `box` (x, y, wide, high), made and answered on a thread of its own as a
    program's is: UI Automation and PrintWindow ask the window's thread, and a hit test from the window's own thread
    would ask the window itself (a static answers HTTRANSPARENT there)."""

    def __init__(self, box: tuple[int, int, int, int], ex: int = 0):
        self.hwnd = self.thread_id = 0
        made = threading.Event()

        def run() -> None:
            win32.dpi_aware()
            # WS_POPUP | WS_VISIBLE | SS_NOTIFY.
            self.hwnd = user32.CreateWindowExW(ex, "STATIC", "marks", 0x80000000 | 0x10000000 | 0x100, *box, None,
                                               None, None, None) or 0
            user32.UpdateWindow(self.hwnd)
            self.thread_id = win32.kernel32.GetCurrentThreadId()
            made.set()
            msg = w.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                user32.DispatchMessageW(ctypes.byref(msg))
            user32.DestroyWindow(self.hwnd)
        self.thread = threading.Thread(target=run, daemon=True)
        self.thread.start()
        assert made.wait(5) and self.hwnd

    def close(self) -> None:
        user32.PostThreadMessageW(self.thread_id, 0x0012, 0, 0)  # WM_QUIT
        self.thread.join(5)


@pytest.fixture
def target():
    """A plain window of the test's own at a known place, in front."""
    win32.dpi_aware()
    shown = Shown((100, 100, 600, 400))
    user32.SetForegroundWindow(shown.hwnd)
    yield shown.hwnd
    shown.close()


def test_marks_show_over_the_window_take_nothing_from_it_and_leave_no_trace(target) -> None:
    marks = layer.Layer(lambda: (0, 0), lambda hwnd: win32.top_of(hwnd) == target)
    front, plain = win32.foreground(), picture(target)
    try:
        marks.click(400, 300, (340, 280, 120, 40), 1.0)
        marks.reading((100, 100, 600, 400), 1.0)
        assert until(lambda: len(marks_up()) >= 3), "the outline, the band and the pointer are on the screen"
        up = marks_up()
        for hwnd in up:
            assert user32.GetWindowLongPtrW(hwnd, win32.GWL_EXSTYLE) & QUIET == QUIET
            assert win32.capture_excluded(hwnd), "Windows keeps it out of captures"
            affinity = win32.DWORD()
            user32.GetWindowDisplayAffinity(hwnd, ctypes.byref(affinity))
            assert affinity.value == WDA_EXCLUDEFROMCAPTURE
            left, top, right, bottom = win32.rect(hwnd)
            assert right - left > 1 and bottom - top > 1, "its picture is drawn, which gives it its size"
        assert win32.foreground() == front, "no mark took the front"
        assert win32.window_at(400, 300) == target, "a click there reaches the window, not a mark"
        # UI Automation, which the character finds a control at a point with, sees the window too.
        from mibo.see.act import _point_type
        from mibo.system import uia
        found = uia.automation().AutomationElement.FromPoint(_point_type()(400, 300))
        assert win32.top_of(found.Current.NativeWindowHandle) == target
        # Told as yes or no: pytest takes minutes to lay two such pictures side by side.
        same = win32.capture(target)[0].tobytes() == plain
        assert same, "the window's own picture holds none of them"
        # Covered by another window there, nothing is drawn over it.
        cover = Shown((80, 80, 700, 500), ex=0x00000008)  # WS_EX_TOPMOST
        try:
            marks.click(420, 310, (340, 280, 120, 40), 1.0)
            assert until(lambda: marks_up() == []), "nothing shows over a window that is not the stage's"
        finally:
            cover.close()
        marks.click(400, 300, (340, 280, 120, 40), 1.0)
        assert until(lambda: len(marks_up()) >= 2)
        marks.clear()
        assert until(lambda: marks_up() == []), "cleared, nothing is left on the screen"
    finally:
        marks.close()
    assert [h for h in win32.top_windows() if win32.class_of(h) == layer.CLASS] == [] and not marks.failed


def test_marks_go_by_themselves(target) -> None:
    marks = layer.Layer(lambda: (0, 0), lambda hwnd: win32.top_of(hwnd) == target)
    try:
        marks.click(400, 300, (340, 280, 120, 40), 1.0)
        assert until(lambda: marks_up() != [])
        assert until(lambda: marks_up() == [], 5.0), "with no one clearing them, they still go within a few seconds"
    finally:
        marks.close()
