"""A picture of one granted window, and nothing else.

Nothing while it is minimised or hidden, or it asked to be kept out of captures; nor while another program covers it,
unless the window is worked where it stands (input posted to it, desk/surface.py), as it then draws itself whole
(PrintWindow's PW_RENDERFULLCONTENT) and nothing of the other program is in the picture.
Calls run on a per-monitor-aware thread (`aware()`), since the app is not, so every box is in physical pixels.
Password fields the structure knows of are painted over first; one drawn on a canvas is not known."""
from __future__ import annotations

import contextlib
import os

from mibo.see.frame import LONG_EDGE, Frame, fit, paint_over
from mibo.system import uia, win32
from mibo.text.pagewords import SECRET_LABEL

user32 = win32.user32
GW_HWNDPREV = 3
# Never counted as covering: drop shadows, the input method's windows, click-through overlays (below).
NOT_COVERING = {"SysShadow", "IME", "MSCTFIME UI", "tooltips_class32", "Progman", "WorkerW"}
WS_EX_TRANSPARENT, WS_EX_LAYERED = 0x20, 0x80000
# Another program over more than this share of the window, and no picture is taken.
COVERED_SHARE = 0.005


class Refused(Exception):
    """No picture: the text says why, as a line for the loop."""


@contextlib.contextmanager
def aware():
    """Physical pixels on this thread for the duration, whatever the process is."""
    old = user32.SetThreadDpiAwarenessContext(win32.PER_MONITOR_V2)
    try:
        yield
    finally:
        user32.SetThreadDpiAwarenessContext(old)


def _overlap(a: tuple, b: tuple) -> int:
    wide = min(a[2], b[2]) - max(a[0], b[0])
    high = min(a[3], b[3]) - max(a[1], b[1])
    return max(0, wide) * max(0, high)


def _above(hwnd: int):
    h = user32.GetWindow(hwnd, GW_HWNDPREV)
    while h:
        yield h
        h = user32.GetWindow(h, GW_HWNDPREV)


def covering(hwnd: int, pids: set[int], own: set[int]) -> tuple[list[int], str]:
    """The program's own windows lying over the target (menus, dialogs), and what covers it otherwise ("" when
    nothing): another program's shown window over more than COVERED_SHARE of it."""
    box = win32.rect(hwnd)
    area = max(1, (box[2] - box[0]) * (box[3] - box[1]))
    mine: list[int] = []
    for h in _above(hwnd):
        if not win32.shown(h) or win32.class_of(h) in NOT_COVERING:
            continue
        ex = user32.GetWindowLongPtrW(h, win32.GWL_EXSTYLE)
        if ex & WS_EX_TRANSPARENT and ex & WS_EX_LAYERED:
            continue
        over = _overlap(box, win32.rect(h))
        if not over:
            continue
        pid = win32.pid_of(h)
        belongs = win32.root_owner(h) == hwnd or win32.owner_of(h) == hwnd or win32.class_of(h) == "#32768" or (
            win32.owner_of(h) == 0 and win32.popup(h))
        if pid in pids and belongs:
            mine.append(h)
        elif pid not in own and over / area > COVERED_SHARE:
            # Another program, or another main window of the same one.
            return mine, os.path.basename(win32.exe_of(pid)) or "a protected program"
    return mine, ""


def secret_boxes(hwnd: int) -> list[tuple]:
    """Physical boxes of the window's password fields, as UI Automation knows them (call inside aware())."""
    A = uia.automation()
    el = uia.element(hwnd)
    found = []
    E = A.AutomationElement
    for cond in (A.PropertyCondition(E.IsPasswordProperty, True),
                 A.PropertyCondition(E.ControlTypeProperty, A.ControlType.Edit)):
        for e in el.FindAll(A.TreeScope.Descendants, cond):
            c = e.Current
            if c.IsPassword or SECRET_LABEL.search(f"{c.Name} {c.AutomationId}"):
                r = c.BoundingRectangle
                if r.Width > 0 and r.Height > 0:
                    found.append((r.X, r.Y, r.Width, r.Height))
    return list(dict.fromkeys(found))


def window(hwnd: int, pids: set[int], own: set[int] | None = None, long_edge: int = LONG_EDGE, behind: bool = False) -> Frame:
    """One granted window (`pids` its program's processes; `own` this app's, whose strip may lie over it), in
    physical screen pixels; `behind`: worked where it stands, so another program over it is no reason to refuse. Raises
    Refused when no picture may be taken."""
    own = win32.own_tree() if own is None else own
    with aware():
        if not win32.alive(hwnd):
            raise Refused("[failed] the window is gone")
        if not win32.shown(hwnd):
            raise Refused("[refused] the window is minimised or hidden; nothing was captured")
        if win32.capture_excluded(hwnd):
            raise Refused("[refused] this window asks Windows to keep it out of pictures; nothing was captured")
        mine, other = covering(hwnd, pids, own)
        if other and not behind:
            raise Refused(f"[refused] another program ({other}) covers the window; nothing was captured until "
                          f"the window is in view")
        image, (left, top) = win32.capture(hwnd)
        box = win32.rect(hwnd)
        for h in reversed(mine):
            if win32.capture_excluded(h):
                raise Refused("[refused] a window of the program over it asks to be kept out of pictures")
            part, (x, y) = win32.capture(h)
            image.paste(part, (x - left, y - top))
        dpi = user32.GetDpiForWindow(hwnd)
        try:
            secrets = secret_boxes(hwnd)
        except Exception:
            # No automation tree to ask: nothing known to paint over (the module's words say so).
            secrets = []
    paint_over(image, secrets, (left, top))
    real = image.size
    image, k = fit(image, long_edge)
    return Frame(image, "window", (float(left), float(top)), k, real, hwnd=hwnd, rect=box, dpi=dpi)


def stale(frame: Frame) -> str:
    """Why a window's picture no longer maps to the screen ("" when it still does): moved, resized or on a
    monitor of another DPI since it was taken."""
    if frame.kind != "window":
        return ""
    with aware():
        if not win32.alive(frame.hwnd):
            return "the window is gone"
        if win32.rect(frame.hwnd) != frame.rect:
            return "the window moved or changed size since the picture"
        if user32.GetDpiForWindow(frame.hwnd) != frame.dpi:
            return "the window is on a monitor of another scale since the picture"
    return ""
