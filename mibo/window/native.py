"""Win32 calls the app window and the pet make through ctypes: the frameless title bar, a window's moves and
monitor scale heard as they happen, monitors, and the process's own standing. Each function imports ctypes'
Windows parts when called, so the package still loads on macOS and Linux."""
from __future__ import annotations

import contextlib
from collections.abc import Callable

from mibo.window import winforms

# Windows files taskbar buttons under this, not under Python.
APP_ID = "wangkant.mibo"
# winuser.h: the extended styles of a window that takes no focus and has no
# taskbar button, and of one that has a taskbar button.
GWL_EXSTYLE, WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW, WS_EX_APPWINDOW = -20, 0x08000000, 0x00000080, 0x00040000
# The owner of a window that is not a child.
GWLP_HWNDPARENT = -8
# A window drawn see-through as a whole (SetLayeredWindowAttributes).
WS_EX_LAYERED, LWA_ALPHA = 0x00080000, 0x2
# SetWindowPos: keep focus; move only, keeping size, order and focus; keep
# order and focus; keep place, size and focus; and where in the order.
NO_FOCUS = 0x0010
MOVE_ONLY = 0x0001 | 0x0004 | NO_FOCUS
KEEP_ORDER = 0x0004 | NO_FOCUS
ORDER_ONLY = 0x0001 | 0x0002 | NO_FOCUS
HWND_TOPMOST, HWND_NOTOPMOST = -1, -2
RGN_OR = 2
SW_HIDE, SW_SHOWMAXIMIZED, SW_SHOWNOACTIVATE, SW_SHOWMINNOACTIVE, SW_RESTORE = 0, 3, 4, 7, 9
WPF_RESTORETOMAXIMIZED = 2
# Which mouse button is the primary one.
_SM_SWAPBUTTON, _VK_LBUTTON, _VK_RBUTTON = 23, 0x01, 0x02
# A window's style, and the frame full screen takes off it; SetWindowPos for it: the frame worked out again.
GWL_STYLE, WS_CAPTION, WS_THICKFRAME = -16, 0x00C00000, 0x00040000
FULL_POS = 0x0020 | 0x0200
# SetWindowPos: keep place, size and order, and work the frame out again.
FRAME_CHANGED = 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020
# DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2, and the message a window gets on a monitor of another scale.
_PER_MONITOR_V2, _WM_DPICHANGED = -4, 0x02E0
# Window messages and metrics the frameless window handles (winuser.h).
_WM_WINDOWPOSCHANGED, _WM_NCDESTROY, _WM_NCCALCSIZE, _WM_WINDOWPOSCHANGING = 0x0047, 0x0082, 0x0083, 0x0046
_SWP_NOSIZE = 0x0001
_WM_SIZE, _SIZE_RESTORED, _SIZE_MINIMIZED, _SIZE_MAXIMIZED = 0x0005, 0, 1, 2
_SM_CYSIZEFRAME, _SM_CXPADDEDBORDER = 33, 92
# shellapi.h: is there a taskbar that hides itself at this edge of this screen,
# and how far a maximized page stays from it.
_ABM_GETAUTOHIDEBAREX = 0x0000000B
_HIDDEN_TASKBAR_GAP = 2
# Where Windows keeps the text size; not there until it is first changed.
TEXT_SIZE_KEY = r"Software\Microsoft\Accessibility"
# The ids of the window subclasses: the title bar's, the moves', the scale's, the screens', the hot key's.
_FRAME_ID, _MOVES_ID, _SCALE_ID, _SCREENS_ID, _KEYS_ID = 1, 2, 3, 4, 5
# A hot key (summon.py): its message; the keys that may be held, in the order they are written, by RegisterHotKey's flags
# and their virtual keys; the keys themselves, by the names Settings sends (F12 is a debugger's); and what is said of others.
_WM_HOTKEY, _MOD_NOREPEAT, _VK_RMENU = 0x0312, 0x4000, 0xA5
HELD = {"Ctrl": (0x0002, 0x11), "Alt": (0x0001, 0x12), "Shift": (0x0004, 0x10)}
KEYS = {"Space": 0x20, **{chr(code): code for code in (*range(0x30, 0x3A), *range(0x41, 0x5B))},
        **{f"F{n}": 0x6F + n for n in range(1, 25) if n != 12}}
INVALID = "summon_invalid"
# What every window gets when a screen came, went or changed size, and when a taskbar did.
_WM_DISPLAYCHANGE, _WM_SETTINGCHANGE, _SPI_SETWORKAREA = 0x007E, 0x001A, 0x002F


def own_process() -> None:
    """This process as Windows should take it: sharp on every monitor, and the app's own entry on the taskbar."""
    import ctypes  # noqa: PLC0415 platform
    # Per-monitor aware (v2) before any window is made. The first call wins, so pywebview's
    # SetProcessDPIAware later changes nothing; the packaged app's manifest says the same.
    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(_PER_MONITOR_V2))
    with contextlib.suppress(Exception):
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)


def _frame_height(hwnd) -> int:
    from mibo.system import win32  # noqa: PLC0415 platform
    dpi = win32.user32.GetDpiForWindow(hwnd) or 96
    return (win32.user32.GetSystemMetricsForDpi(_SM_CYSIZEFRAME, dpi)
            + win32.user32.GetSystemMetricsForDpi(_SM_CXPADDEDBORDER, dpi))


def _leave_hidden_taskbar(hwnd, rect) -> None:
    """A page that covers the whole screen counts as full screen, and a
    taskbar set to hide itself would never come back: stop short of its edge."""
    import ctypes  # noqa: PLC0415 platform

    from mibo.system import win32  # noqa: PLC0415 platform
    info = win32.MONITORINFO(cbSize=ctypes.sizeof(win32.MONITORINFO))
    if not win32.user32.GetMonitorInfoW(win32.user32.MonitorFromWindow(hwnd, 2), ctypes.byref(info)):
        return
    for edge, side, step in ((0, "left", 1), (1, "top", 1), (2, "right", -1), (3, "bottom", -1)):
        bar = win32.APPBARDATA(cbSize=ctypes.sizeof(win32.APPBARDATA), uEdge=edge, rc=info.rcMonitor)
        if win32.shell32.SHAppBarMessage(_ABM_GETAUTOHIDEBAREX, ctypes.byref(bar)):
            setattr(rect, side, getattr(rect, side) + step * _HIDDEN_TASKBAR_GAP)


def fitted(size: tuple[int, int], area: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    """(left, top, wide, high) of a window asked at `size` on a screen whose work area is `area` (left, top, wide,
    high): no larger than the area, in its middle."""
    wide, high = min(size[0], area[2]), min(size[1], area[3])
    return area[0] + (area[2] - wide) // 2, area[1] + (area[3] - high) // 2, wide, high


def text_size() -> float:
    """The person's text size (Settings > Accessibility > Text size), 1 to 2.25: WebView2 draws a page that much
    larger, UISettings.TextScaleFactor's number, kept by Windows as a percentage."""
    import winreg  # noqa: PLC0415 platform
    with contextlib.suppress(OSError), winreg.OpenKey(winreg.HKEY_CURRENT_USER, TEXT_SIZE_KEY) as key:
        return winreg.QueryValueEx(key, "TextScaleFactor")[0] / 100
    return 1.0


def fit_screen(window) -> None:
    """Before it shows: the window goes to the middle of its screen's work area, larger by the person's text size, so
    its page has the room it is laid out for, and no larger than the area. pywebview asks WinForms to centre the form
    after its handle is made, which is too late: it would open where Windows puts a new window, at the size asked, and
    on a screen smaller than that (1920 x 1080 at 150% is 1280 x 672 of the window's px) its lower edge, where the
    chat's box is, would lie under the taskbar."""
    from System.Drawing import Rectangle  # noqa: PLC0415 platform
    from System.Windows.Forms import Screen  # noqa: PLC0415 platform
    form = window.native
    area = Screen.FromHandle(form.Handle).WorkingArea
    size = tuple(round(side * text_size()) for side in (form.Width, form.Height))
    form.Bounds = Rectangle(*fitted(size, (area.Left, area.Top, area.Width, area.Height)))


def strip_title_bar(window):
    """Takes the title bar off a Windows window, keeping its borders, shadow, snapping and taskbar entry; returns what
    must stay referenced while it lives and how to give the bar back, or None when the bar is still there."""
    import ctypes  # noqa: PLC0415 platform
    from ctypes import wintypes  # noqa: PLC0415 platform

    from mibo.system import win32  # noqa: PLC0415 platform
    form = window.native
    user32, comctl32 = win32.user32, win32.comctl32()
    # Back from the taskbar or from maximized, WinForms sizes the window once
    # more from its page as if it had a title bar: a bar's height taller each
    # time (and, on a monitor scaled unlike the main one, with that one's frame,
    # narrower too). That one change keeps the size the system brought it back at.
    back = {"away": False, "size": None}

    def proc(hwnd, message, wparam, lparam, _subclass, _data):
        if message == _WM_SIZE:
            if wparam in (_SIZE_MINIMIZED, _SIZE_MAXIMIZED):
                back["away"] = True
            elif back["away"]:
                back["away"] = False
                if wparam == _SIZE_RESTORED:
                    rect = wintypes.RECT()
                    user32.GetWindowRect(hwnd, ctypes.byref(rect))
                    back["size"] = (rect.right - rect.left, rect.bottom - rect.top)
        elif message == _WM_WINDOWPOSCHANGING and back["size"]:
            pos = ctypes.cast(ctypes.c_void_p(lparam), ctypes.POINTER(win32.WINDOWPOS))[0]
            (wide, high), back["size"] = back["size"], None
            if not pos.flags & _SWP_NOSIZE and (pos.cx, pos.cy) != (wide, high):
                pos.cx, pos.cy = wide, high
        if message == _WM_NCCALCSIZE and wparam:
            # The system works out the sides and the bottom; the top stays where
            # the window begins, so there is no title bar. A maximized window
            # reaches past the screen by its frame, and the top comes back in.
            rect = ctypes.cast(ctypes.c_void_p(lparam), ctypes.POINTER(wintypes.RECT))
            top = rect[0].top
            result = comctl32.DefSubclassProc(hwnd, message, wparam, lparam)
            if result == 0:
                with contextlib.suppress(Exception):
                    zoomed = bool(user32.IsZoomed(hwnd))
                    rect[0].top = top + (_frame_height(hwnd) if zoomed else 0)
                    if zoomed:
                        _leave_hidden_taskbar(hwnd, rect[0])
            return result
        if message == _WM_NCDESTROY:
            comctl32.RemoveWindowSubclass(hwnd, callback, _FRAME_ID)
        return comctl32.DefSubclassProc(hwnd, message, wparam, lparam)

    callback = win32.SUBCLASSPROC(proc)

    def undo() -> None:
        """Give the window its title bar back."""
        def remove() -> None:
            hwnd = form.Handle.ToInt64()
            comctl32.RemoveWindowSubclass(hwnd, callback, _FRAME_ID)
            user32.SetWindowPos(hwnd, None, 0, 0, 0, 0, FRAME_CHANGED)
        winforms.on_thread(form, remove)

    # Called from the window's own thread before it shows, so no title bar is ever drawn.
    hwnd = form.Handle.ToInt64()
    if not comctl32.SetWindowSubclass(hwnd, callback, _FRAME_ID, 0):
        return None
    user32.SetWindowPos(hwnd, None, 0, 0, 0, 0, FRAME_CHANGED)
    return callback, undo


def _subclass(hwnd: int, ident: int, heard: Callable[[int, int, int], None]):
    """Hand `heard(message, wparam, lparam)` each message the window gets, once the window has handled it.
    Called on the window's own thread; returns what must stay referenced while the window lives."""
    from mibo.system import win32  # noqa: PLC0415 platform
    comctl32 = win32.comctl32()

    def proc(hwnd, message, wparam, lparam, _subclass, _data):
        result = comctl32.DefSubclassProc(hwnd, message, wparam, lparam)
        if message == _WM_NCDESTROY:
            comctl32.RemoveWindowSubclass(hwnd, callback, ident)
        else:
            heard(message, wparam, lparam)
        return result

    callback = win32.SUBCLASSPROC(proc)
    comctl32.SetWindowSubclass(hwnd, callback, ident, 0)
    return callback


def watch_moves(hwnd: int, moved: Callable[[], None]):
    """Call `moved` on the window's own thread each time it has moved, changed
    size, shown or hidden: in the same instant, not on a timer that trails it.
    Called on that thread; returns what must stay referenced while the window lives."""
    def heard(message: int, wparam: int, lparam: int) -> None:
        # The window is where it is going first, then what goes with it follows.
        if message == _WM_WINDOWPOSCHANGED:
            moved()

    return _subclass(hwnd, _MOVES_ID, heard)


def watch_scale(hwnd: int, changed: Callable[[float, tuple[int, int, int, int]], None]):
    """Call `changed(scale, suggested)` on the window's own thread when it comes onto a monitor
    of another scale, or its monitor's scale changes: its new device px per CSS px, and the
    (left, top, right, bottom) Windows suggests for the same size in CSS px. WinForms on the
    .NET Framework leaves the window as it was in device px; WebView2 draws at the new scale
    by itself. Called on that thread; returns what must stay referenced while the window lives."""
    import ctypes  # noqa: PLC0415 platform
    from ctypes import wintypes  # noqa: PLC0415 platform

    def heard(message: int, wparam: int, lparam: int) -> None:
        if message == _WM_DPICHANGED:
            box = ctypes.cast(ctypes.c_void_p(lparam), ctypes.POINTER(wintypes.RECT))[0]
            changed((wparam & 0xFFFF) / 96, (box.left, box.top, box.right, box.bottom))

    return _subclass(hwnd, _SCALE_ID, heard)


def watch_screens(hwnd: int, changed: Callable[[], None]):
    """Call `changed` on the window's own thread when a screen came, went or changed size, or its taskbar did. Called on
    that thread; returns what must stay referenced while the window lives."""
    def heard(message: int, wparam: int, lparam: int) -> None:
        if message == _WM_DISPLAYCHANGE or (message == _WM_SETTINGCHANGE and wparam == _SPI_SETWORKAREA):
            changed()

    return _subclass(hwnd, _SCREENS_ID, heard)


class HotKey:
    """One hot key of pywebview's `window`, `pressed(front)` called with the window in front each time it is pressed. Made,
    taken and dropped on the window's own thread, which hears it (RegisterHotKey)."""

    def __init__(self, window, pressed: Callable[[int], None]) -> None:
        from mibo.system import win32  # noqa: PLC0415 platform
        self._hwnd, self._user32 = window.native.Handle.ToInt64(), win32.user32

        def heard(message: int, wparam: int, lparam: int) -> None:
            if message == _WM_HOTKEY and wparam == _KEYS_ID and not self._altgr(front := win32.foreground()):
                pressed(front)

        # .NET holds no reference to it.
        self._watch = _subclass(self._hwnd, _KEYS_ID, heard)

    def take(self, held: tuple[str, ...], key: str) -> str:
        """"" once the keys are this window's; else why they are not: "taken" by another program, or "types", as a keyboard
        of the person's writes a character with them (AltGr is Ctrl and Alt to Windows)."""
        code = KEYS[key]
        if any(self._types(held, code, layout) for layout in self._layouts()):
            return "types"
        flags = sum(HELD[name][0] for name in held) | _MOD_NOREPEAT
        return "" if self._user32.RegisterHotKey(self._hwnd, _KEYS_ID, flags, code) else "taken"

    def drop(self) -> None:
        self._user32.UnregisterHotKey(self._hwnd, _KEYS_ID)

    def _layouts(self) -> list[int]:
        import ctypes  # noqa: PLC0415 platform
        found = (ctypes.c_void_p * self._user32.GetKeyboardLayoutList(0, None))()
        self._user32.GetKeyboardLayoutList(len(found), found)
        return list(found)

    def _types(self, held: tuple[str, ...], code: int, layout: int) -> bool:
        import ctypes  # noqa: PLC0415 platform
        down, wrote = (ctypes.c_ubyte * 256)(), ctypes.create_unicode_buffer(8)
        for name in held:
            down[HELD[name][1]] = 0x80
        # 4: the keyboard keeps its state, a dead key waiting in it too.
        count = self._user32.ToUnicodeEx(code, self._user32.MapVirtualKeyExW(code, 0, layout), down, wrote, 8, 4, layout)
        # A space counts where AltGr writes it, as on Romanian (Legacy): held on from the character before, it would be lost.
        return count < 0 or (count > 0 and wrote[0] >= (" " if {"Ctrl", "Alt"} <= set(held) else "!"))

    def _altgr(self, front: int) -> bool:
        """AltGr itself is down on a keyboard that has one: it was held on from the character before."""
        user32 = self._user32
        layout = user32.GetKeyboardLayout(user32.GetWindowThreadProcessId(front, None))
        shifts = [user32.VkKeyScanExW(sign, layout) for sign in "€@{}[]|~"]
        return bool(user32.GetAsyncKeyState(_VK_RMENU) & 0x8000) and any(
            found != -1 and found >> 8 & 6 == 6 for found in shifts)


def opacity(user32, hwnd: int, share: float) -> None:
    """A window `share` opaque, 0 to 1, by the system's layered attributes. WinForms' Form.Opacity puts the styles the form was
    made with back each time it turns see-through or opaque, a taskbar button among them, over a window dressed as a panel."""
    style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    layered = style | WS_EX_LAYERED if share < 1 else style & ~WS_EX_LAYERED
    if layered != style:
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, layered)
    if share < 1:
        user32.SetLayeredWindowAttributes(hwnd, 0, round(share * 255), LWA_ALPHA)


def placement(user32, hwnd: int):
    """The window's WINDOWPLACEMENT: how it is shown, and how it comes back from the taskbar (`flags`)."""
    import ctypes  # noqa: PLC0415 platform
    from ctypes import wintypes  # noqa: PLC0415 platform

    class Placement(ctypes.Structure):
        _fields_ = [("length", wintypes.UINT), ("flags", wintypes.UINT), ("show", wintypes.UINT),
                    ("min", wintypes.POINT), ("max", wintypes.POINT), ("normal", wintypes.RECT)]

    found = Placement()
    found.length = ctypes.sizeof(Placement)
    user32.GetWindowPlacement(wintypes.HWND(hwnd), ctypes.byref(found))
    return found


def work_area(user32, box: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    """What the taskbar leaves of the screen nearest to `box`, each (left, top, right, bottom)."""
    import ctypes  # noqa: PLC0415 platform
    from ctypes import wintypes  # noqa: PLC0415 platform

    from mibo.system import win32  # noqa: PLC0415 platform
    info = win32.MONITORINFO(cbSize=ctypes.sizeof(win32.MONITORINFO))
    # MONITOR_DEFAULTTONEAREST.
    user32.GetMonitorInfoW(user32.MonitorFromRect(ctypes.byref(wintypes.RECT(*box)), 2), ctypes.byref(info))
    w = info.rcWork
    return w.left, w.top, w.right, w.bottom


def primary_button(user32) -> int:
    """The virtual key of the primary mouse button, swapped or not."""
    return _VK_RBUTTON if user32.GetSystemMetrics(_SM_SWAPBUTTON) else _VK_LBUTTON


def monitor(user32, box: tuple[int, int, int, int] | int) -> tuple[tuple[int, int, int, int], float]:
    """The monitor a window is on, by its handle, or would be on at `box` (left, top, right,
    bottom): the one most of it covers, as Windows chooses its scale. Its whole rectangle,
    and its device px per CSS px."""
    import ctypes  # noqa: PLC0415 platform
    from ctypes import wintypes  # noqa: PLC0415 platform

    from mibo.system import win32  # noqa: PLC0415 platform

    # MONITOR_DEFAULTTONEAREST.
    handle = (user32.MonitorFromWindow(box, 2) if isinstance(box, int)
              else user32.MonitorFromRect(ctypes.byref(wintypes.RECT(*box)), 2))
    info, dpi = win32.MONITORINFO(cbSize=ctypes.sizeof(win32.MONITORINFO)), wintypes.UINT()
    user32.GetMonitorInfoW(handle, ctypes.byref(info))
    # MDT_EFFECTIVE_DPI.
    win32.shcore.GetDpiForMonitor(handle, 0, ctypes.byref(dpi), ctypes.byref(dpi))
    m = info.rcMonitor
    return (m.left, m.top, m.right, m.bottom), dpi.value / 96


def onto(user32, box: tuple[int, int, int, int], screen: tuple[int, int, int, int]) -> tuple[int, int]:
    """Where a window at `box` goes, moved as little as it takes, for most of it to be on the
    monitor `screen`: (left, top). Otherwise its new size would put it back on the last monitor,
    and the two scales would take turns."""
    left, top, right, bottom = box
    wide, high = right - left, bottom - top
    # Its middle on the monitor first; then, for a monitor it only partly lies beside, all of it.
    x = min(max(left + wide // 2, screen[0] + 2), screen[2] - 2) - wide // 2
    y = min(max(top + high // 2, screen[1] + 2), screen[3] - 2) - high // 2
    if monitor(user32, (x, y, x + wide, y + high))[0] != screen:
        x = min(max(x, screen[0]), screen[2] - wide)
        y = min(max(y, screen[1]), screen[3] - high)
    return x, y
