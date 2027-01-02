"""The app's Win32 bindings through ctypes: windows and their processes, signers, real input, window pictures.
Each function is declared once on this module's own library handles, because pywebview declares the shared
ctypes.windll with other types."""
from __future__ import annotations

import base64
import contextlib
import ctypes
import ctypes.wintypes as w
import functools
import io
import itertools
import json
import locale
import os
import re
import threading
import time
from pathlib import Path

from mibo.system import keynames

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32")
dwmapi = ctypes.WinDLL("dwmapi")
gdi32 = ctypes.WinDLL("gdi32")
version = ctypes.WinDLL("version")
wintrust = ctypes.WinDLL("wintrust")
crypt32 = ctypes.WinDLL("crypt32")

HWND, DWORD, BOOL, LPARAM = w.HWND, w.DWORD, w.BOOL, w.LPARAM
ENUM = ctypes.WINFUNCTYPE(BOOL, HWND, LPARAM)

user32.EnumWindows.argtypes = [ENUM, LPARAM]
user32.EnumChildWindows.argtypes = [HWND, ENUM, LPARAM]
user32.GetWindowThreadProcessId.argtypes = [HWND, ctypes.POINTER(DWORD)]
user32.SetForegroundWindow.argtypes = [HWND]
user32.GetWindowThreadProcessId.restype = DWORD
user32.GetClassNameW.argtypes = [HWND, w.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.argtypes = [HWND, w.LPWSTR, ctypes.c_int]
user32.GetWindowTextLengthW.argtypes = [HWND]
user32.IsWindow.argtypes = [HWND]
user32.IsWindowVisible.argtypes = [HWND]
user32.IsIconic.argtypes = [HWND]
user32.GetWindowDisplayAffinity.argtypes = [HWND, ctypes.POINTER(DWORD)]
user32.GetWindow.argtypes = [HWND, ctypes.c_uint]
user32.GetWindow.restype = HWND
user32.GetAncestor.argtypes = [HWND, ctypes.c_uint]
user32.GetAncestor.restype = HWND
user32.GetForegroundWindow.restype = HWND
user32.GetWindowRect.argtypes = [HWND, ctypes.POINTER(w.RECT)]
user32.SetWindowPos.argtypes = [HWND, HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
user32.PostMessageW.argtypes = [HWND, ctypes.c_uint, w.WPARAM, w.LPARAM]
user32.GetWindowLongPtrW.argtypes = [HWND, ctypes.c_int]
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.WindowFromPoint.argtypes = [w.POINT]
user32.WindowFromPoint.restype = HWND
user32.GetDC.argtypes = [HWND]
user32.GetDC.restype = w.HDC
user32.ReleaseDC.argtypes = [HWND, w.HDC]
user32.PrintWindow.argtypes = [HWND, w.HDC, ctypes.c_uint]
user32.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
user32.GetSystemMetrics.argtypes = [ctypes.c_int]
user32.SendMessageTimeoutW.argtypes = [HWND, ctypes.c_uint, w.WPARAM, ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint,
                                       ctypes.POINTER(ctypes.c_size_t)]
user32.LockSetForegroundWindow.argtypes = [ctypes.c_uint]
user32.ShowWindowAsync.argtypes = [HWND, ctypes.c_int]
shell32.ShellExecuteW.argtypes = [HWND, w.LPCWSTR, w.LPCWSTR, w.LPCWSTR, w.LPCWSTR, ctypes.c_int]
shell32.ShellExecuteW.restype = ctypes.c_ssize_t
dwmapi.DwmGetWindowAttribute.argtypes = [HWND, DWORD, ctypes.c_void_p, DWORD]
kernel32.OpenProcess.argtypes = [DWORD, BOOL, DWORD]
kernel32.OpenProcess.restype = w.HANDLE
kernel32.CloseHandle.argtypes = [w.HANDLE]
kernel32.QueryFullProcessImageNameW.argtypes = [w.HANDLE, DWORD, w.LPWSTR, ctypes.POINTER(DWORD)]
kernel32.CreateToolhelp32Snapshot.argtypes = [DWORD, DWORD]
kernel32.CreateToolhelp32Snapshot.restype = w.HANDLE
advapi32.OpenProcessToken.argtypes = [w.HANDLE, DWORD, ctypes.POINTER(w.HANDLE)]
advapi32.GetTokenInformation.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, DWORD, ctypes.POINTER(DWORD)]
gdi32.CreateCompatibleDC.argtypes = [w.HDC]
gdi32.CreateCompatibleDC.restype = w.HDC
gdi32.CreateCompatibleBitmap.argtypes = [w.HDC, ctypes.c_int, ctypes.c_int]
gdi32.CreateCompatibleBitmap.restype = w.HBITMAP
gdi32.SelectObject.argtypes = [w.HDC, w.HGDIOBJ]
gdi32.SelectObject.restype = w.HGDIOBJ
gdi32.DeleteObject.argtypes = [w.HGDIOBJ]
gdi32.BitBlt.argtypes = [w.HDC, *[ctypes.c_int] * 4, w.HDC, ctypes.c_int, ctypes.c_int, DWORD]
gdi32.DeleteDC.argtypes = [w.HDC]
gdi32.GetDIBits.argtypes = [w.HDC, w.HBITMAP, ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p,
                            ctypes.c_uint]
version.GetFileVersionInfoSizeW.argtypes = [w.LPCWSTR, ctypes.POINTER(DWORD)]
version.GetFileVersionInfoW.argtypes = [w.LPCWSTR, DWORD, DWORD, ctypes.c_void_p]
version.VerQueryValueW.argtypes = [ctypes.c_void_p, w.LPCWSTR, ctypes.POINTER(ctypes.c_void_p),
                                   ctypes.POINTER(ctypes.c_uint)]
user32.IsZoomed.argtypes = [HWND]
user32.GetWindowLongW.argtypes = [HWND, ctypes.c_int]
user32.GetWindowLongW.restype = w.LONG
user32.SetWindowLongW.argtypes = [HWND, ctypes.c_int, w.LONG]
user32.SetWindowLongPtrW.argtypes = [HWND, ctypes.c_int, ctypes.c_ssize_t]
user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowRgn.argtypes = [HWND, w.HANDLE, BOOL]
user32.ShowWindow.argtypes = [HWND, ctypes.c_int]
user32.GetClientRect.argtypes = [HWND, ctypes.POINTER(w.RECT)]
user32.GetCursorPos.argtypes = [ctypes.POINTER(w.POINT)]
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.RegisterHotKey.argtypes = [HWND, ctypes.c_int, ctypes.c_uint, ctypes.c_uint]
user32.UnregisterHotKey.argtypes = [HWND, ctypes.c_int]
user32.GetKeyboardLayoutList.argtypes = [ctypes.c_int, ctypes.c_void_p]
user32.GetKeyboardLayout.argtypes = [DWORD]
user32.GetKeyboardLayout.restype = ctypes.c_void_p
user32.MapVirtualKeyExW.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p]
user32.ToUnicodeEx.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p, w.LPWSTR, ctypes.c_int, ctypes.c_uint,
                               ctypes.c_void_p]
user32.VkKeyScanExW.argtypes = [w.WCHAR, ctypes.c_void_p]
user32.VkKeyScanExW.restype = ctypes.c_short
user32.MonitorFromRect.argtypes = [ctypes.POINTER(w.RECT), DWORD]
user32.MonitorFromRect.restype = w.HMONITOR
user32.MonitorFromPoint.restype = w.HMONITOR
user32.AttachThreadInput.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.c_int]
user32.BringWindowToTop.argtypes = [HWND]
kernel32.GetCurrentThreadId.restype = DWORD
kernel32.GetCurrentProcess.restype = w.HANDLE
kernel32.GetPriorityClass.argtypes = [w.HANDLE]
kernel32.SetPriorityClass.argtypes = [w.HANDLE, DWORD]
kernel32.GetModuleHandleW.argtypes = [w.LPCWSTR]
kernel32.GetModuleHandleW.restype = w.HMODULE
dwmapi.DwmSetWindowAttribute.argtypes = [HWND, DWORD, ctypes.c_void_p, DWORD]

# --- window classes, hooks, message loops and window events (desk/strip, quiet, the app's frame)

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, HWND, ctypes.c_uint, w.WPARAM, w.LPARAM)
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, w.WPARAM, w.LPARAM)
WINEVENTPROC = ctypes.WINFUNCTYPE(None, w.HANDLE, DWORD, HWND, w.LONG, w.LONG, DWORD, DWORD)
SUBCLASSPROC = ctypes.WINFUNCTYPE(LRESULT, HWND, w.UINT, w.WPARAM, w.LPARAM, ctypes.c_size_t, ctypes.c_size_t)


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", DWORD), ("scanCode", DWORD), ("flags", DWORD), ("time", DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("pt", w.POINT), ("mouseData", DWORD), ("flags", DWORD), ("time", DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("style", ctypes.c_uint), ("lpfnWndProc", WNDPROC),
                ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int), ("hInstance", w.HINSTANCE),
                ("hIcon", w.HICON), ("hCursor", w.HANDLE), ("hbrBackground", w.HBRUSH),
                ("lpszMenuName", w.LPCWSTR), ("lpszClassName", w.LPCWSTR), ("hIconSm", w.HICON)]


class PAINTSTRUCT(ctypes.Structure):
    _fields_ = [("hdc", w.HDC), ("fErase", BOOL), ("rcPaint", w.RECT), ("fRestore", BOOL),
                ("fIncUpdate", BOOL), ("rgbReserved", ctypes.c_byte * 32)]


class APPBARDATA(ctypes.Structure):
    _fields_ = [("cbSize", DWORD), ("hWnd", HWND), ("uCallbackMessage", w.UINT), ("uEdge", w.UINT),
                ("rc", w.RECT), ("lParam", LPARAM)]


class WINDOWPOS(ctypes.Structure):
    _fields_ = [("hwnd", HWND), ("hwndInsertAfter", HWND), ("x", ctypes.c_int), ("y", ctypes.c_int),
                ("cx", ctypes.c_int), ("cy", ctypes.c_int), ("flags", w.UINT)]


user32.DefWindowProcW.argtypes = [HWND, ctypes.c_uint, w.WPARAM, w.LPARAM]
user32.DefWindowProcW.restype = LRESULT
user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, w.HINSTANCE, DWORD]
user32.SetWindowsHookExW.restype = w.HHOOK
user32.CallNextHookEx.argtypes = [w.HHOOK, ctypes.c_int, w.WPARAM, w.LPARAM]
user32.CallNextHookEx.restype = LRESULT
user32.UnhookWindowsHookEx.argtypes = [w.HHOOK]
user32.SetLayeredWindowAttributes.argtypes = [HWND, w.COLORREF, ctypes.c_ubyte, DWORD]
user32.SetWindowTextW.argtypes = [HWND, w.LPCWSTR]
user32.SendMessageW.argtypes = [HWND, ctypes.c_uint, w.WPARAM, w.LPARAM]
user32.SendMessageW.restype = LRESULT
user32.BeginPaint.argtypes = [HWND, ctypes.c_void_p]
user32.BeginPaint.restype = w.HDC
user32.EndPaint.argtypes = [HWND, ctypes.c_void_p]
user32.FillRect.argtypes = [w.HDC, ctypes.POINTER(w.RECT), w.HBRUSH]
user32.SetTimer.argtypes = [HWND, ctypes.c_size_t, ctypes.c_uint, ctypes.c_void_p]
user32.InvalidateRect.argtypes = [HWND, ctypes.c_void_p, BOOL]
user32.GetMessageW.argtypes = [ctypes.POINTER(w.MSG), HWND, ctypes.c_uint, ctypes.c_uint]
user32.PeekMessageW.argtypes = [ctypes.POINTER(w.MSG), HWND, w.UINT, w.UINT, w.UINT]
user32.TranslateMessage.argtypes = [ctypes.POINTER(w.MSG)]
user32.DispatchMessageW.argtypes = [ctypes.POINTER(w.MSG)]
user32.PostThreadMessageW.argtypes = [DWORD, ctypes.c_uint, w.WPARAM, w.LPARAM]
user32.MsgWaitForMultipleObjects.argtypes = [DWORD, ctypes.c_void_p, BOOL, DWORD, DWORD]
user32.SetWinEventHook.argtypes = [DWORD, DWORD, w.HMODULE, WINEVENTPROC, DWORD, DWORD, DWORD]
user32.SetWinEventHook.restype = w.HANDLE
user32.UnhookWinEvent.argtypes = [w.HANDLE]
user32.LoadCursorW.argtypes = [w.HINSTANCE, ctypes.c_void_p]
user32.LoadCursorW.restype = ctypes.c_void_p
gdi32.CreateSolidBrush.argtypes = [w.COLORREF]
gdi32.CreateSolidBrush.restype = w.HBRUSH
gdi32.CreateFontW.argtypes = [ctypes.c_int] * 5 + [DWORD] * 8 + [w.LPCWSTR]
gdi32.CreateFontW.restype = w.HFONT
gdi32.SetBkColor.argtypes = [w.HDC, w.COLORREF]
gdi32.SetTextColor.argtypes = [w.HDC, w.COLORREF]
gdi32.GetTextExtentPoint32W.argtypes = [w.HDC, w.LPCWSTR, ctypes.c_int, ctypes.POINTER(w.SIZE)]
shell32.SHAppBarMessage.argtypes = [DWORD, ctypes.POINTER(APPBARDATA)]
shell32.SHAppBarMessage.restype = ctypes.c_size_t


@functools.cache
def comctl32() -> ctypes.WinDLL:
    """comctl32 for window subclasses, loaded when a window first asks: by then the window's own version of it
    is the one loaded."""
    dll = ctypes.WinDLL("comctl32")
    dll.DefSubclassProc.argtypes = [HWND, w.UINT, w.WPARAM, w.LPARAM]
    dll.DefSubclassProc.restype = LRESULT
    dll.SetWindowSubclass.argtypes = [HWND, SUBCLASSPROC, ctypes.c_size_t, ctypes.c_size_t]
    dll.SetWindowSubclass.restype = BOOL
    dll.RemoveWindowSubclass.argtypes = [HWND, SUBCLASSPROC, ctypes.c_size_t]
    return dll

PER_MONITOR_V2 = ctypes.c_void_p(-4)
GW_OWNER, GA_ROOT, GA_ROOTOWNER = 4, 2, 3
WM_CLOSE = 0x0010
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
GWL_STYLE, GWL_EXSTYLE = -16, -20
WS_EX_TOOLWINDOW = 0x80
ES_MULTILINE = 0x4


def dark_apps() -> bool:
    """Whether Windows shows programs in its dark mode."""
    import winreg  # noqa: PLC0415 platform
    with contextlib.suppress(OSError), winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                        r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
        return winreg.QueryValueEx(key, "AppsUseLightTheme")[0] == 0
    return False


def dpi_aware() -> None:
    """Physical pixels on this thread, so UI Automation's rectangles and the input agree on every monitor."""
    user32.SetThreadDpiAwarenessContext(PER_MONITOR_V2)


# --- windows

def top_windows() -> list[int]:
    found: list[int] = []
    user32.EnumWindows(ENUM(lambda h, _: found.append(h or 0) or True), 0)
    return [h for h in found if h]


def child_windows(hwnd: int) -> list[int]:
    found: list[int] = []
    user32.EnumChildWindows(hwnd, ENUM(lambda h, _: found.append(h or 0) or True), 0)
    return [h for h in found if h]


def pid_of(hwnd: int) -> int:
    pid = DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def thread_of(hwnd: int) -> int:
    return user32.GetWindowThreadProcessId(hwnd, None)


def class_of(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def title_of(hwnd: int) -> str:
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(min(n, 2000) + 1)
    user32.GetWindowTextW(hwnd, buf, len(buf))
    return buf.value


def alive(hwnd: int) -> bool:
    return bool(user32.IsWindow(hwnd))


def enabled(hwnd: int) -> bool:
    """False while a modal dialog of its own is up."""
    return bool(user32.IsWindowEnabled(hwnd))


def cloaked(hwnd: int) -> int:
    """Why the system draws the window nowhere though it is visible: 1 by its own program, 2 by the shell (another virtual
    desktop, a suspended app); 0 when it draws it."""
    why = DWORD()
    dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(why), 4)
    return why.value


def on_desktop(hwnd: int) -> bool:
    """Visible and not cloaked; it may be minimised."""
    return bool(user32.IsWindowVisible(hwnd)) and not cloaked(hwnd)


def minimized(hwnd: int) -> bool:
    return bool(user32.IsIconic(hwnd))


def capture_excluded(hwnd: int) -> bool:
    """The window asked Windows to keep it out of captures: a display affinity other than WDA_NONE (0).
    https://learn.microsoft.com/windows/win32/api/winuser/nf-winuser-getwindowdisplayaffinity"""
    affinity = DWORD()
    return bool(user32.GetWindowDisplayAffinity(hwnd, ctypes.byref(affinity))) and affinity.value != 0


def shown(hwnd: int) -> bool:
    """On the desktop and not minimised."""
    return on_desktop(hwnd) and not minimized(hwnd)


def tool_window(hwnd: int) -> bool:
    """A window the taskbar does not list: a splash screen, a palette, a floating bar."""
    ex = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
    return bool(ex & WS_EX_TOOLWINDOW) and not ex & 0x40000  # WS_EX_APPWINDOW


def restore(hwnd: int) -> None:
    """Bring a minimised window back to its place, without putting it in front."""
    user32.ShowWindowAsync(hwnd, 4)  # SW_SHOWNOACTIVATE


def owner_of(hwnd: int) -> int:
    return user32.GetWindow(hwnd, GW_OWNER) or 0


def root_owner(hwnd: int) -> int:
    return user32.GetAncestor(hwnd, GA_ROOTOWNER) or hwnd


def top_of(hwnd: int) -> int:
    return user32.GetAncestor(hwnd, GA_ROOT) or hwnd


def foreground() -> int:
    return user32.GetForegroundWindow() or 0


def give_back(hwnd: int) -> None:
    """Put `hwnd` in front again, after a program took the front for an action that did not need it (a packaged
    app activates itself when one of its buttons is invoked). Windows lets a thread joined to the front window's
    input do it."""
    if not hwnd or not user32.IsWindow(hwnd):
        return
    front = foreground()
    here = kernel32.GetCurrentThreadId()
    there = user32.GetWindowThreadProcessId(front, None)
    joined = bool(there) and there != here and user32.AttachThreadInput(here, there, True)
    user32.SetForegroundWindow(hwnd)
    if joined:
        user32.AttachThreadInput(here, there, False)


# A virtual key Windows assigns to nothing (winuser.h leaves 0xE8 unassigned), and how long the front takes to change.
NO_KEY, FRONT_S = 0xE8, 0.15
SW_MINIMIZE, SW_RESTORE = 6, 9


def bring(hwnd: int, keyed: bool = True) -> str:
    """`hwnd` in front by the steps pywinauto's set_focus and AutoHotkey's WinActivate take, as Windows lets only the
    process whose input came last change the front (once the person clicked another program, on Windows 11 and Windows
    Server alike): joined to the front's input; after a key that means nothing; with `keyed`, Alt held down across the
    change (neither window sees both its down and its up, so no menu opens); then minimised and restored. The step that
    brought it, "" when none did."""
    def there() -> bool:
        end = time.monotonic() + FRONT_S
        while top_of(foreground()) != top_of(hwnd):
            if time.monotonic() >= end:
                return False
            time.sleep(0.02)
        return True

    def alt_across() -> None:
        _send([_key(VK["Alt"], False)])
        try:
            give_back(hwnd)
        finally:
            _dispatch([_key(VK["Alt"], True)])

    def restored() -> None:
        user32.ShowWindow(hwnd, SW_MINIMIZE)
        user32.ShowWindow(hwnd, SW_RESTORE)
        user32.SetForegroundWindow(hwnd)
    steps = [("joined", lambda: give_back(hwnd)), ("no key", lambda: (chord([NO_KEY]), give_back(hwnd))),
             *([("alt", alt_across)] if keyed else []), ("restored", restored)]
    for name, step in steps:
        step()
        if there():
            return name
    return ""


# The windows that stand at the edge for a moment, each with its rect where it belongs (`at_the_edge`).
_homes: dict[int, tuple[int, int, int, int]] = {}


def rect(hwnd: int) -> tuple[int, int, int, int]:
    """(left, top, right, bottom) as drawn, without the invisible resize border; of one at the edge, where it belongs."""
    return _homes.get(hwnd) or _stands(hwnd)


def _stands(hwnd: int) -> tuple[int, int, int, int]:
    r = w.RECT()
    if dwmapi.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(r), ctypes.sizeof(r)) != 0:
        user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def scale_of(hwnd: int) -> float:
    """The scale of the monitor a window is on: 1.0 at 100 %. The monitor's, not the window's own DPI, which a
    program that is not DPI aware gives as 96 on every monitor."""
    dpi = w.UINT()
    shcore.GetDpiForMonitor(user32.MonitorFromWindow(hwnd, 2), 0, ctypes.byref(dpi), ctypes.byref(dpi))
    return (dpi.value or 96) / 96


def window_at(x: int, y: int) -> int:
    return top_of(user32.WindowFromPoint(w.POINT(x, y)) or 0)


# The window a Chromium-drawn page lives in (Electron, WebView2, CEF, Chrome and Edge), and the object id Chromium
# answers as a screen reader's probe (legacy_render_widget_host_win.cc, kIdScreenReaderHoneyPot).
CHROMIUM_PAGE = "Chrome_RenderWidgetHostHWND"
WM_GETOBJECT, SCREEN_READER_PROBE = 0x003D, 1


def chromium_pages(hwnd: int) -> list[int]:
    """The windows inside `hwnd` that hold a Chromium-drawn page."""
    return [h for h in child_windows(hwnd) if class_of(h) == CHROMIUM_PAGE]


def probe_page(hwnd: int) -> None:
    """Chromium's screen-reader probe, as assistive tools send it: WM_GETOBJECT with its probe id. Answered 0; it
    tells the page a client reads it, so the page sends its tree once one of its names is read."""
    done = ctypes.c_size_t()
    user32.SendMessageTimeoutW(hwnd, WM_GETOBJECT, 0, ctypes.c_void_p(SCREEN_READER_PROBE), 0x0002, 1000,
                               ctypes.byref(done))


user32.MonitorFromWindow.argtypes = [HWND, DWORD]
user32.MonitorFromWindow.restype = w.HMONITOR
user32.GetDpiForWindow.argtypes = [HWND]
user32.GetDpiForWindow.restype = ctypes.c_uint
user32.ClientToScreen.argtypes = [HWND, ctypes.POINTER(w.POINT)]
shcore = ctypes.WinDLL("shcore")
shcore.GetDpiForMonitor.argtypes = [w.HMONITOR, ctypes.c_int, ctypes.POINTER(w.UINT), ctypes.POINTER(w.UINT)]


def unscaled(hwnd: int) -> float:
    """How much larger the monitor draws `hwnd` than the window itself counts: 1.5 for a window that is not DPI
    aware on a monitor at 150%, 1 for one that is."""
    dpi = w.UINT()
    shcore.GetDpiForMonitor(user32.MonitorFromWindow(hwnd, 2), 0, ctypes.byref(dpi), ctypes.byref(dpi))
    return dpi.value / (user32.GetDpiForWindow(hwnd) or 96)


def client_origin(hwnd: int) -> tuple[int, int]:
    """The top left corner of the window's client area on the screen."""
    p = w.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(p))
    return p.x, p.y


WM_GETTEXT, WM_GETTEXTLENGTH = 0x000D, 0x000E
user32.GetParent.argtypes = [HWND]
user32.GetParent.restype = HWND
shell32.SHParseDisplayName.argtypes = [w.LPCWSTR, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p), DWORD,
                                       ctypes.POINTER(DWORD)]
shell32.SHGetPathFromIDListW.argtypes = [ctypes.c_void_p, w.LPWSTR]
# A path as a window's text shows it, a drive's or a share's, whatever words come before it.
SHOWN_PATH = re.compile(r"[A-Za-z]:\\.*|\\\\[^\\\s]+\\.*")


def control_text(hwnd: int) -> str:
    """A control's text in another process, which GetWindowText does not read (WM_GETTEXT); "" when it hangs."""
    done = ctypes.c_size_t()
    if not user32.SendMessageTimeoutW(hwnd, WM_GETTEXTLENGTH, 0, None, 0x0002, 500, ctypes.byref(done)):
        return ""
    buf = ctypes.create_unicode_buffer(min(done.value, 4000) + 1)
    if not user32.SendMessageTimeoutW(hwnd, WM_GETTEXT, len(buf), ctypes.addressof(buf), 0x0002, 500,
                                      ctypes.byref(done)):
        return ""
    return buf.value


def band_path(hwnd: int) -> str:
    """The folder the address band of window `hwnd` shows (a common file dialog; File Explorer before Windows 11's
    new address bar): the path in the text of the toolbar Windows puts under "Breadcrumb Parent", found by the
    window classes and read past the label in any language; "" when none shows."""
    for child in child_windows(hwnd):
        if class_of(child) == "ToolbarWindow32" and class_of(user32.GetParent(child) or 0) == "Breadcrumb Parent":
            found = SHOWN_PATH.search(control_text(child))
            if found:
                return found.group(0).strip()
    return ""


def _com(program: str):
    """A COM object by its ProgID, and how to call and to read a member of it or of what it gives:
    (object, call(object, name, *args), read(object, name))."""
    import clr  # noqa: F401, PLC0415 platform  pythonnet, which pywebview has loaded
    from System import Activator, Type  # noqa: PLC0415 platform
    from System.Reflection import BindingFlags  # noqa: PLC0415 platform

    def member(how):
        return lambda obj, name, *args: obj.GetType().InvokeMember(name, how, None, obj, list(args) or None)
    return (Activator.CreateInstance(Type.GetTypeFromProgID(program)), member(BindingFlags.InvokeMethod),
            member(BindingFlags.GetProperty))


def explorer_folders(hwnd: int) -> list[str]:
    """The folders File Explorer's window `hwnd` shows, one per tab, as the shell's own objects give them: each of
    Shell.Application's Windows whose HWND it is, by its Document.Folder.Self.Path
    (learn.microsoft.com/windows/win32/shell/shell-windows). A view of no folder on disk gives a name, not a path."""
    try:
        shell, call, read = _com("Shell.Application")
        windows = call(shell, "Windows")
        count = int(read(windows, "Count"))
    except Exception:
        # The shell's objects not reachable from here: the address band is read instead.
        return []
    from System import Int32  # noqa: PLC0415 platform
    out = []
    for i in range(count):
        try:
            window = call(windows, "Item", Int32(i))
            if window is None or int(read(window, "HWND")) != hwnd:
                continue
            folder = read(read(read(window, "Document"), "Folder"), "Self")
            out.append(str(read(folder, "Path") or ""))
        except Exception:
            # A window of another kind in the list (no folder view): it shows no folder.
            continue
    return out


def explorer_selected(hwnd: int) -> list[str]:
    """The paths of the items selected in File Explorer's window `hwnd`, each tab's, as the shell's own objects give them:
    Document.SelectedItems(), each FolderItem's Path (learn.microsoft.com/windows/win32/shell/shellfolderview-selecteditems);
    [] where they cannot be reached."""
    try:
        shell, call, read = _com("Shell.Application")
        windows = call(shell, "Windows")
        count = int(read(windows, "Count"))
    except Exception:
        return []
    from System import Int32  # noqa: PLC0415 platform
    out = []
    for i in range(count):
        try:
            window = call(windows, "Item", Int32(i))
            if window is None or int(read(window, "HWND")) != hwnd:
                continue
            items = call(read(window, "Document"), "SelectedItems")
            out += [str(read(call(items, "Item", Int32(j)), "Path") or "") for j in range(int(read(items, "Count")))]
        except Exception:
            continue
    return [path for path in out if os.path.isabs(path)]


def display_name(path: str) -> str:
    """What File Explorer shows a file as, in this Windows' language (SHGetFileInfo, SHGFI_DISPLAYNAME)."""
    info = SHFILEINFOW()
    ctypes.windll.shell32.SHGetFileInfoW(path, 0, ctypes.byref(info), ctypes.sizeof(info), 0x200)
    return info.szDisplayName


def type_name(ext: str) -> str:
    """What File Explorer calls files of extension `ext` ("Text Document"), with no disk access (SHGFI_TYPENAME |
    SHGFI_USEFILEATTRIBUTES)."""
    info = SHFILEINFOW()
    ctypes.windll.shell32.SHGetFileInfoW("x" + ext, 0x80, ctypes.byref(info), ctypes.sizeof(info), 0x400 | 0x10)
    return info.szTypeName


def extensions_hidden() -> bool:
    """Whether File Explorer hides the extensions of known file types (its HideFileExt setting, on unless changed)."""
    import winreg  # noqa: PLC0415 platform
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced") as key:
            return bool(winreg.QueryValueEx(key, "HideFileExt")[0])
    except OSError:
        return True


def known_type(ext: str) -> bool:
    """Whether files of extension `ext` are of a type Windows knows (a key of its own under HKEY_CLASSES_ROOT), the ones
    File Explorer hides the extension of while its HideFileExt setting is on."""
    import winreg  # noqa: PLC0415 platform
    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, ext))
        return bool(ext)
    except OSError:
        return False


@functools.lru_cache(maxsize=1)
def new_types() -> tuple[str, ...]:
    """The extensions File Explorer's New menu makes a file of: each with a ShellNew key, under it or under its ProgID
    (learn.microsoft.com/windows/win32/shell/context-menu-handlers, Extending the New Submenu)."""
    import winreg  # noqa: PLC0415 platform
    root = winreg.HKEY_CLASSES_ROOT

    def value(name: str) -> str | None:
        try:
            return str(winreg.QueryValue(root, name) or "")
        except OSError:
            return None
    out = []
    for i in itertools.count():
        try:
            ext = winreg.EnumKey(root, i)
        except OSError:
            break
        progid = value(ext) if ext.startswith(".") else None
        if progid is not None and any(value(f"{under}\\ShellNew") is not None for under in filter(None, (ext, progid and f"{ext}\\{progid}"))):
            out.append(ext)
    return tuple(out)


def parent_class(hwnd: int) -> str:
    """The window class of a child window's parent, "" for none."""
    return class_of(user32.GetParent(hwnd) or 0) if hwnd else ""


def shell_path(text: str) -> str:
    """The folder or file a shell name stands for (shell:AppData, ::{CLSID}), as Explorer's address bar parses it
    (SHParseDisplayName); "" for one that is no place on disk."""
    pidl = ctypes.c_void_p()
    if shell32.SHParseDisplayName(text, None, ctypes.byref(pidl), 0, None) != 0 or not pidl.value:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(32768)
        return buf.value if shell32.SHGetPathFromIDListW(pidl, buf) else ""
    finally:
        ctypes.windll.ole32.CoTaskMemFree(pidl)


def popup(hwnd: int) -> bool:
    """A pop-up with no title bar: WS_POPUP without WS_CAPTION."""
    style = user32.GetWindowLongPtrW(hwnd, GWL_STYLE)
    return bool(style & 0x80000000) and (style & 0x00C00000) != 0x00C00000


def multiline(hwnd: int) -> bool:
    return bool(user32.GetWindowLongPtrW(hwnd, GWL_STYLE) & ES_MULTILINE)


def in_combo(hwnd: int) -> bool:
    """The edit box of a combo box (a file dialog's File name): its program hears only typed changes."""
    return bool(hwnd) and class_of(user32.GetAncestor(hwnd, 1) or 0) in ("ComboBox", "ComboBoxEx32")


def edit_box(hwnd: int) -> bool:
    """A Win32 edit or rich edit control (a WinForms text box is one too)."""
    return "EDIT" in class_of(hwnd).upper()


def edit_replace(hwnd: int, text: str, whole: bool = True, end: bool = False) -> None:
    """Put `text` into an edit control with the control's own messages, as a paste does: over all it holds,
    at its end, or over its selection. No keys and no focus are taken, the input method has no part in it,
    and the program hears of the change as it does of typing."""
    text = text.replace("\r\n", "\n").replace("\n", "\r\n")
    buf = ctypes.create_unicode_buffer(text)
    done = ctypes.c_size_t()
    far = 0x7FFFFFFF
    steps = ([(0x00B1, 0, -1)] if whole else [(0x00B1, far, far)] if end else []) + [(0x00C2, 1, ctypes.addressof(buf))]
    for message, wparam, lparam in steps:  # EM_SETSEL, EM_REPLACESEL
        if not user32.SendMessageTimeoutW(hwnd, message, wparam, lparam, 0x0002, 3000, ctypes.byref(done)):
            raise OSError("the text box did not answer")


def lock_front(on: bool) -> bool:
    """While on, no other program can put its window in front (a packaged app does when one of its buttons is
    invoked). Windows grants it only to the program whose window is in front, and lifts it at the person's next
    click or Alt key."""
    return bool(user32.LockSetForegroundWindow(1 if on else 2))


def place(hwnd: int, x: int, y: int, wide: int = 0, high: int = 0) -> None:
    """Move a window, and size it when `wide` is given; without a size Windows keeps the program's own,
    rescaled for the monitor it lands on."""
    user32.SetWindowPos(hwnd, None, x, y, wide, high, 0x0014 | (0 if wide else 0x0001))


def covered_whole(hwnd: int) -> bool:
    """Whether others lie over all of a window, by points across it."""
    left, top, right, bottom = rect(hwnd)
    return not any(top_of(window_at(left + (right - left) * i // 8, top + (bottom - top) * j // 8)) == hwnd
                   for i in range(1, 8) for j in range(1, 8))


def edge_spot(window: tuple[int, int, int, int], shown: tuple[int, int, int, int], screen: tuple[int, int, int, int],
              screens: list[tuple[int, int, int, int]]) -> tuple[int, int]:
    """Where a window goes (its GetWindowRect corner) to show two pixels of the frame it draws (`shown`) at an edge of a monitor
    with the rest of it beside every monitor: at the right edge of `screen`, its own, else at its left edge (on another monitor
    Windows would rescale it), else at the right edge of the monitor furthest right. The rest is never drawn on a monitor next
    to it, where the person would see it over their work. Its top stays unless no row of it would be on that monitor."""
    wide, high = shown[2] - shown[0], shown[3] - shown[1]

    def spot(m: tuple[int, int, int, int], right: bool) -> tuple[int, int, tuple[int, int, int, int]]:
        top = min(max(shown[1], m[1] - high + 2), m[3] - 2)
        left = m[2] - 2 if right else m[0] + 2 - wide
        beyond = (m[2], top, left + wide, top + high) if right else (left, top, m[0], top + high)
        return window[0] + left - shown[0], window[1] + top - shown[1], beyond

    ways = [spot(screen, True), spot(screen, False), *(spot(m, True) for m in sorted(screens, key=lambda m: -m[2]))]
    x, y, _beyond = next((one for one in ways if not any(
        one[2][0] < m[2] and m[0] < one[2][2] and one[2][1] < m[3] and m[1] < one[2][3] for m in screens)), ways[0])
    return x, y


def screen_of(hwnd: int) -> tuple[int, int, int, int]:
    """The whole of the monitor a window is on (rcMonitor), or the nearest one."""
    info = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
    user32.GetMonitorInfoW(user32.MonitorFromWindow(hwnd, 2), ctypes.byref(info))
    r = info.rcMonitor
    return r.left, r.top, r.right, r.bottom


@contextlib.contextmanager
def at_the_edge(hwnd: int):
    """A window others cover shown by two pixels at an edge of a monitor (`edge_spot`), over all others and without the front, and
    put back under them where it was; gives how far to the right it went (less than zero to the left). Brought in front meanwhile,
    or with the window that lay over it put away, it stays over the others."""
    r, home = w.RECT(), _stands(hwnd)
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    above = user32.GetWindow(hwnd, 3)  # GW_HWNDPREV
    # Only the shift across is given: it moves up or down only from off the monitor, where no point of it is clicked anyway.
    edge, y = edge_spot((r.left, r.top, r.right, r.bottom), home, screen_of(hwnd), screens())
    # SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOOWNERZORDER, HWND_TOPMOST and HWND_NOTOPMOST.
    flags = 0x0001 | 0x0010 | 0x0200
    _homes[hwnd] = home
    user32.SetWindowPos(hwnd, -1, edge, y, 0, 0, flags)
    try:
        yield edge - r.left
    finally:
        user32.SetWindowPos(hwnd, -2, r.left, r.top, 0, 0, flags)
        if above and foreground() != hwnd and not minimized(above):
            user32.SetWindowPos(hwnd, above, 0, 0, 0, 0, flags | 0x0002)
        del _homes[hwnd]


def nudge(hwnd: int) -> None:
    """Moved by a pixel and back: Chromium looks whether its window can be seen when something moves, and may take one that came
    out from under others for covered until then."""
    r = w.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    for x in (r.left + 1, r.left):
        # SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE.
        user32.SetWindowPos(hwnd, None, x, r.top, 0, 0, 0x0015)
        time.sleep(0.05)


def close(hwnd: int) -> None:
    user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", DWORD), ("rcMonitor", w.RECT), ("rcWork", w.RECT), ("dwFlags", DWORD)]


MONITORENUMPROC = ctypes.WINFUNCTYPE(BOOL, w.HMONITOR, w.HDC, ctypes.POINTER(w.RECT), LPARAM)
user32.GetMonitorInfoW.argtypes = [w.HANDLE, ctypes.POINTER(MONITORINFO)]


def screens() -> list[tuple[int, int, int, int]]:
    """Every monitor's whole rect, as one desktop's coordinates."""
    out: list[tuple[int, int, int, int]] = []

    def each(_handle, _dc, rect, _data):
        out.append((rect.contents.left, rect.contents.top, rect.contents.right, rect.contents.bottom))
        return True
    user32.EnumDisplayMonitors(None, None, MONITORENUMPROC(each), 0)
    return out


def monitors() -> list[dict]:
    """Each monitor's work area, the primary first."""
    out: list[dict] = []

    def each(handle, _dc, _rect, _data):
        info = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
        user32.GetMonitorInfoW(handle, ctypes.byref(info))
        r = info.rcWork
        out.append({"left": r.left, "top": r.top, "right": r.right, "bottom": r.bottom,
                    "primary": bool(info.dwFlags & 1)})
        return True
    user32.EnumDisplayMonitors(None, None, MONITORENUMPROC(each), 0)
    return sorted(out, key=lambda m: not m["primary"])


def on_work_area(box: tuple[int, int, int, int], areas: list[dict]) -> tuple[int, int, int, int] | None:
    """The biggest part of `box` (left, top, right, bottom) on one monitor's work area, as pywinauto's click_input
    clicks the visible rectangle; None when no part of it is on a screen."""
    parts = [(max(box[0], a["left"]), max(box[1], a["top"]), min(box[2], a["right"]), min(box[3], a["bottom"]))
             for a in areas]
    parts = [p for p in parts if p[2] > p[0] and p[3] > p[1]]
    return max(parts, key=lambda p: (p[2] - p[0]) * (p[3] - p[1]), default=None)


# --- what Start lists

def start_apps() -> list[tuple[str, str, str]]:
    """Every entry of Start's list of apps (shell:AppsFolder, what PowerShell's Get-StartApps reads), through
    the shell's own object: the name Start shows in this Windows' language, the AppUserModelID that starts
    it, and the file it starts ("" for an app from a package)."""
    shell, call, read = _com("Shell.Application")
    from System import Int32  # noqa: PLC0415 platform
    items = call(call(shell, "NameSpace", "shell:AppsFolder"), "Items")
    out = []
    for i in range(read(items, "Count")):
        item = call(items, "Item", Int32(i))
        out.append((str(read(item, "Name")), str(read(item, "Path")),
                    str(call(item, "ExtendedProperty", "System.Link.TargetParsingPath") or "")))
    return out


# Windows' ids for the Public Desktop and for the Start menu's Programs folders, the person's own and everyone's.
PUBLIC_DESKTOP = "{C4AA340D-F20F-4863-AFEF-F87EF2E6BA25}"
PROGRAMS = ("{A77F5D77-2E2B-44C3-A6A2-ABA601054A51}", "{0139D44E-6AFE-49F2-8690-3DAFCAE6FFB8}")


def shortcuts() -> list[tuple[str, str, str]]:
    """What a person opens from the Desktop and Start besides Start's own programs: every .lnk, .url and .exe on
    their Desktop (shell.grants.known_folder, which MIBO_USER_DIRS can point elsewhere) and on the Public
    Desktop, and every .lnk in Start's Programs folders that starts no program (a script, a folder). As (name,
    the file, what it opens): the name is the file's without its extension; a shortcut's target is read through
    the shell's own object, as Explorer reads it ("" when it names none)."""
    from mibo.shell.grants import KNOWN, known_folder  # noqa: PLC0415 up
    target = link_reader()
    out = []
    for folder in (known_folder(KNOWN[2][1]), known_folder(PUBLIC_DESKTOP)):
        if folder and os.path.isdir(folder):
            out += [(os.path.splitext(entry.name)[0], entry.path, target(entry.path)) for entry in os.scandir(folder)
                    if entry.is_file() and entry.name.lower().endswith((".lnk", ".url", ".exe"))]
    return out + [row for row in start_links(target) if row[2] and not row[2].lower().endswith(".exe")]


def start_links(target=None) -> list[tuple[str, str, str]]:
    """Every .lnk in Start's Programs folders, the person's own and everyone's, as (name, the file, what it opens)."""
    from mibo.shell.grants import known_folder  # noqa: PLC0415 up
    target = target or link_reader()
    out = []
    for folder in filter(None, map(known_folder, PROGRAMS)):
        for root, _dirs, files in os.walk(folder):
            out += [(os.path.splitext(name)[0], os.path.join(root, name), target(os.path.join(root, name)))
                    for name in files if name.lower().endswith(".lnk")]
    return out


# Where Windows registers a program by its file name, for Run and Start's search (winword for Word).
APP_PATHS = r"Software\Microsoft\Windows\CurrentVersion\App Paths"


def app_paths() -> list[tuple[str, str]]:
    """The programs registered under App Paths for the person and for everyone: (the name without .exe, the
    file), the ones whose file is there."""
    import winreg  # noqa: PLC0415 platform
    out = []
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            key = winreg.OpenKey(root, APP_PATHS)
        except OSError:
            continue
        with key:
            for i in range(winreg.QueryInfoKey(key)[0]):
                name = winreg.EnumKey(key, i)
                try:
                    file = os.path.expandvars(winreg.QueryValue(key, name)).strip().strip('"')
                except OSError:
                    continue
                if name.lower().endswith(".exe") and os.path.isfile(file):
                    out.append((os.path.splitext(name)[0], file))
    return out


def link_reader():
    """A reader of what a shortcut (.lnk, .url) opens, through the shell's own object as Explorer reads it ("" when
    it names none); a program file opens itself."""
    shell, call, read = _com("WScript.Shell")

    def target(path: str, field: str = "TargetPath") -> str:
        if path.lower().endswith(".exe"):
            return path if field == "TargetPath" else ""
        return str(read(call(shell, "CreateShortcut", path), field) or "")
    return target


def link_arguments(path: str) -> str:
    """What a .lnk gives the program it starts, as Explorer passes it ("" for none, and for anything else)."""
    return link_reader()(path, "Arguments") if path.lower().endswith(".lnk") else ""


def open_app(aumid: str) -> bool:
    """Start an entry of Start's list by its AppUserModelID, as a click in Start does."""
    return shell32.ShellExecuteW(None, "open", "shell:AppsFolder\\" + aumid, None, None, 1) > 32


def open_file(path: str) -> None:
    """Open a shortcut or a program file itself, as a double-click on it does: a program in its own folder, a
    shortcut in the folder it names. On a thread of its own: for a file from the web, Windows holds the call until the
    person answers SmartScreen, and ShellExecute wants COM on its thread (shellapi.h: ShellExecuteW)."""
    folder = os.path.dirname(path) if path.lower().endswith(".exe") else None

    def run() -> None:
        # COINIT_APARTMENTTHREADED | COINIT_DISABLE_OLE1DDE, as the ShellExecute documentation asks.
        ctypes.WinDLL("ole32").CoInitializeEx(None, 0x2 | 0x4)
        shell32.ShellExecuteW(None, "open", path, None, folder, 1)
    threading.Thread(target=run, name="open-file", daemon=True).start()


def ui_language() -> str:
    """The language Windows shows its own names in, as a tag (en_US, zh_CN)."""
    return locale.windows_locale.get(kernel32.GetUserDefaultUILanguage(), "")


# --- processes

def exe_of(pid: int) -> str:
    """The executable's full path, or "" when the process cannot be opened even to ask (a protected one)."""
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        size = DWORD(1024)
        buf = ctypes.create_unicode_buffer(1024)
        return buf.value if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)) else ""
    finally:
        kernel32.CloseHandle(handle)


def elevated(pid: int) -> bool:
    """Running as administrator, or so protected this process may not even ask: either way not ours to touch."""
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return True
    token = w.HANDLE()
    try:
        if not advapi32.OpenProcessToken(handle, 0x0008, ctypes.byref(token)):
            return True
        value, size = DWORD(), DWORD()
        ok = advapi32.GetTokenInformation(token, 20, ctypes.byref(value), 4, ctypes.byref(size))
        kernel32.CloseHandle(token)
        return not ok or bool(value.value)
    finally:
        kernel32.CloseHandle(handle)


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", DWORD), ("cntUsage", DWORD), ("th32ProcessID", DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", DWORD), ("cntThreads", DWORD),
                ("th32ParentProcessID", DWORD), ("pcPriClassBase", ctypes.c_long), ("dwFlags", DWORD),
                ("szExeFile", ctypes.c_wchar * 260)]


def parents() -> dict[int, int]:
    """{pid: parent pid} of every process."""
    snap = kernel32.CreateToolhelp32Snapshot(0x2, 0)
    entry = PROCESSENTRY32W(dwSize=ctypes.sizeof(PROCESSENTRY32W))
    out: dict[int, int] = {}
    try:
        ok = kernel32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            out[entry.th32ProcessID] = entry.th32ParentProcessID
            ok = kernel32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snap)
    return out


def _grown(found: set[int], tree: dict[int, int], keep=lambda pid: True) -> set[int]:
    """`found` with every process below it in `tree` that `keep` takes, through the ones it takes."""
    found, grew = set(found), True
    while grew:
        more = {child for child, parent in tree.items() if parent in found and child not in found and keep(child)}
        found |= more
        grew = bool(more)
    return found


def descendants(pid: int, tree: dict[int, int] | None = None) -> set[int]:
    return _grown({pid}, parents() if tree is None else tree)


APP_EXE = re.compile(r"^(?:pythonw?|mibo|msedgewebview2)\w*\.exe$", re.I)


def own_tree() -> set[int]:
    """This app's processes, whose windows the character never operates: this one, the ones above it up to
    the first that is not Python or the app, and the Python and WebView2 processes they started. A program
    the app starts for the person is not the app."""
    tree = parents()
    pid, mine = os.getpid(), set()
    while pid and pid not in mine:
        mine.add(pid)
        parent = tree.get(pid, 0)
        if not parent or not APP_EXE.match(Path(exe_of(parent)).name):
            break
        pid = parent
    return _grown(mine, tree, lambda child: bool(APP_EXE.match(Path(exe_of(child)).name)))


def file_facts(path: str) -> dict:
    """FileDescription, ProductName and CompanyName from the executable's version resource."""
    size = version.GetFileVersionInfoSizeW(path, None)
    if not size:
        return {}
    data = ctypes.create_string_buffer(size)
    if not version.GetFileVersionInfoW(path, 0, size, data):
        return {}
    ptr, n = ctypes.c_void_p(), ctypes.c_uint()
    langs = []
    if version.VerQueryValueW(data, "\\VarFileInfo\\Translation", ctypes.byref(ptr), ctypes.byref(n)) and n.value:
        pairs = ctypes.cast(ptr, ctypes.POINTER(ctypes.c_uint16 * 2 * (n.value // 4))).contents
        langs = [f"{lang:04x}{page:04x}" for lang, page in pairs]
    out: dict = {}
    for code in [*langs, "040904b0", "040904e4", "000004b0"]:
        for key in ("FileDescription", "ProductName", "CompanyName"):
            if key in out:
                continue
            if version.VerQueryValueW(data, f"\\StringFileInfo\\{code}\\{key}", ctypes.byref(ptr),
                                      ctypes.byref(n)) and n.value:
                out[key] = ctypes.wstring_at(ptr.value, n.value).rstrip("\0").strip()
    return out


class SHFILEINFOW(ctypes.Structure):
    _fields_ = [("hIcon", w.HICON), ("iIcon", ctypes.c_int), ("dwAttributes", DWORD),
                ("szDisplayName", ctypes.c_wchar * 260), ("szTypeName", ctypes.c_wchar * 80)]


def folder_type() -> str:
    """What File Explorer's Type column says of a folder in this Windows' language ("File folder", its Chinese equivalent)."""
    info = SHFILEINFOW()
    # FILE_ATTRIBUTE_DIRECTORY with SHGFI_TYPENAME | SHGFI_USEFILEATTRIBUTES: no disk access.
    ctypes.windll.shell32.SHGetFileInfoW("folder", 0x10, ctypes.byref(info), ctypes.sizeof(info), 0x400 | 0x10)
    return info.szTypeName


# --- who signed a file: WinVerifyTrust, then the signer certificate's display name

class GUID(ctypes.Structure):
    _fields_ = [("a", DWORD), ("b", w.WORD), ("c", w.WORD), ("d", ctypes.c_ubyte * 8)]


class WINTRUST_FILE_INFO(ctypes.Structure):
    _fields_ = [("cbStruct", DWORD), ("pcwszFilePath", w.LPCWSTR), ("hFile", w.HANDLE),
                ("pgKnownSubject", ctypes.c_void_p)]


class WINTRUST_DATA(ctypes.Structure):
    _fields_ = [("cbStruct", DWORD), ("pPolicyCallbackData", ctypes.c_void_p),
                ("pSIPClientData", ctypes.c_void_p), ("dwUIChoice", DWORD), ("fdwRevocationChecks", DWORD),
                ("dwUnionChoice", DWORD), ("pFile", ctypes.POINTER(WINTRUST_FILE_INFO)),
                ("dwStateAction", DWORD), ("hWVTStateData", w.HANDLE), ("pwszURLReference", w.LPCWSTR),
                ("dwProvFlags", DWORD), ("dwUIContext", DWORD), ("pSignatureSettings", ctypes.c_void_p)]


class CRYPT_PROVIDER_CERT(ctypes.Structure):
    _fields_ = [("cbStruct", DWORD), ("pCert", ctypes.c_void_p)]


class CRYPT_PROVIDER_SGNR(ctypes.Structure):
    _fields_ = [("cbStruct", DWORD), ("sftVerifyAsOf", w.FILETIME), ("csCertChain", DWORD),
                ("pasCertChain", ctypes.POINTER(CRYPT_PROVIDER_CERT))]


wintrust.WinVerifyTrust.argtypes = [HWND, ctypes.POINTER(GUID), ctypes.POINTER(WINTRUST_DATA)]
wintrust.WinVerifyTrust.restype = ctypes.c_long
wintrust.WTHelperProvDataFromStateData.argtypes = [w.HANDLE]
wintrust.WTHelperProvDataFromStateData.restype = ctypes.c_void_p
wintrust.WTHelperGetProvSignerFromChain.argtypes = [ctypes.c_void_p, DWORD, BOOL, DWORD]
wintrust.WTHelperGetProvSignerFromChain.restype = ctypes.POINTER(CRYPT_PROVIDER_SGNR)
crypt32.CertGetNameStringW.argtypes = [ctypes.c_void_p, DWORD, DWORD, ctypes.c_void_p, w.LPWSTR, DWORD]
VERIFY_V2 = GUID(0xAAC56B, 0xCD44, 0x11D0, (ctypes.c_ubyte * 8)(0x8C, 0xC2, 0x00, 0xC0, 0x4F, 0xC2, 0x95, 0xEE))


def signer(path: str) -> str:
    """The name on a valid embedded signature, or "" (unsigned, broken, or signed only through a catalog)."""
    info = WINTRUST_FILE_INFO(cbStruct=ctypes.sizeof(WINTRUST_FILE_INFO), pcwszFilePath=path)
    # No UI, no revocation round trip to the network, verify and keep the state to read the signer.
    data = WINTRUST_DATA(cbStruct=ctypes.sizeof(WINTRUST_DATA), dwUIChoice=2, fdwRevocationChecks=0,
                         dwUnionChoice=1, pFile=ctypes.pointer(info), dwStateAction=1, dwProvFlags=0x1000)
    try:
        if wintrust.WinVerifyTrust(None, ctypes.byref(VERIFY_V2), ctypes.byref(data)) != 0:
            return ""
        provider = wintrust.WTHelperProvDataFromStateData(data.hWVTStateData)
        sgnr = wintrust.WTHelperGetProvSignerFromChain(provider, 0, False, 0) if provider else None
        if not sgnr or not sgnr.contents.csCertChain:
            return ""
        buf = ctypes.create_unicode_buffer(256)
        crypt32.CertGetNameStringW(sgnr.contents.pasCertChain[0].pCert, 4, 0, None, buf, 256)
        return buf.value
    finally:
        data.dwStateAction = 2
        wintrust.WinVerifyTrust(None, ctypes.byref(VERIFY_V2), ctypes.byref(data))


def package_of(path: str) -> str:
    """For an app installed from a package (under WindowsApps, which only the system writes), its family
    name: the package name and its publisher's hash, e.g. Microsoft.WindowsCalculator_8wekyb3d8bbwe."""
    m = re.search(r"\\WindowsApps\\([^\\_]+)_[^\\_]*_[^\\_]*_[^\\_]*_([a-z0-9]{13})\\", path, re.I)
    return f"{m.group(1)}_{m.group(2)}" if m else ""


# --- real input, for controls that offer no automation pattern

class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long), ("mouseData", DWORD), ("dwFlags", DWORD),
                ("time", DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", w.WORD), ("wScan", w.WORD), ("dwFlags", DWORD), ("time", DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("pad", ctypes.c_byte * 32)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", DWORD), ("u", _INPUTUNION)]


user32.SendInput.argtypes = [ctypes.c_uint, ctypes.POINTER(INPUT), ctypes.c_int]
# Marks the input this layer sends, so the watch on the person's own keys and mouse can tell it apart.
MARK = 0x4D69626F
KEYUP, UNICODE, EXTENDED = 0x2, 0x4, 0x1
VK = {name: keynames.vk(name) for group in ("modifiers", "keys") for name in keynames.table()[group]}
EXTENDED_KEYS = keynames.extended()
# MOUSEEVENTF_LEFTDOWN, RIGHTDOWN and MIDDLEDOWN, each with its up.
BUTTON_UPS = {0x0002: 0x0004, 0x0008: 0x0010, 0x0020: 0x0040}


class Refused(Exception):
    """An action this layer will not do; its text goes back to the loop as is."""


class Blocked(Refused):
    """SendInput took only part of a batch, as dsh's INPUT_BLOCKED: what went down of it was let up again."""

    def __init__(self) -> None:
        super().__init__("[failed] Windows did not dispatch all input; privileges or the person's own input may have "
                         "intervened. Look again before retrying")


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", DWORD)]


user32.GetLastInputInfo.argtypes = [ctypes.POINTER(LASTINPUTINFO)]
# The tick counts just before and just after this layer's latest input went out.
_sent = (0, 0)


class _SessionInfo(ctypes.Structure):
    # WTSINFOEXW with the head of its WTSINFOEX_LEVEL1_W, which begins on eight bytes (wtsapi32.h).
    _fields_ = [("level", w.DWORD), ("_", w.DWORD), ("session", w.ULONG), ("state", ctypes.c_int), ("flags", ctypes.c_long)]


def locked() -> bool:
    """Whether the person's screen is locked: another desktop takes the keys, and no window of theirs is drawn."""
    wtsapi32, info, size = ctypes.WinDLL("wtsapi32"), ctypes.POINTER(_SessionInfo)(), w.DWORD()
    # WTS_CURRENT_SESSION, WTSSessionInfoEx.
    if not wtsapi32.WTSQuerySessionInformationW(None, w.DWORD(-1), 25, ctypes.byref(info), ctypes.byref(size)):
        return False
    try:
        return info.contents.flags == 0
    finally:
        wtsapi32.WTSFreeMemory(info)


# The languages people write by choosing among characters while a word is half typed: Chinese, Japanese, Korean.
COMPOSED = {0x04, 0x11, 0x12}


def composes() -> bool:
    """Whether the window in front is written in through an input method, whose half-typed word goes with the front."""
    return _composer() in COMPOSED


def _composer() -> int:
    """The language the window in front is written in, by its number."""
    return (user32.GetKeyboardLayout(user32.GetWindowThreadProcessId(foreground(), None)) or 0) & 0x3FF


# What ends a word written in an input method: Enter, Esc and a click; and the space bar, digits, comma and full stop, with which one
# in a Japanese input method still chooses.
_ENDS, _CHOOSES = {0x0D, 0x1B, 0x01}, {0x20, 0xBC, 0xBE, *range(0x30, 0x3A), *range(0x60, 0x6A)}
_wrote: bool | None = None


def wrote(vk: int | None) -> None:
    """A key or click of the person's, which may leave a word half typed; None as nobody has seen their keys till now."""
    global _wrote
    if vk is None:
        _wrote = None
    elif 0x41 <= vk <= 0x5A:
        _wrote = not user32.GetAsyncKeyState(0x11) & 0x8000 and not user32.GetAsyncKeyState(0x12) & 0x8000
    elif vk in _ENDS or (vk in _CHOOSES and _composer() != 0x11):
        _wrote = False


def half_typed() -> bool | None:
    """Whether a word stands half typed in the input method of the window in front; None where nobody has seen."""
    return _wrote if composes() else None


def idle_s() -> float:
    """Seconds since the person last pressed a key, clicked or moved the mouse anywhere (GetLastInputInfo).
    Input this layer sent is not theirs: when it is the latest, they have been still since before it."""
    info = LASTINPUTINFO(cbSize=ctypes.sizeof(LASTINPUTINFO))
    user32.GetLastInputInfo(ctypes.byref(info))
    now = kernel32.GetTickCount()
    if (info.dwTime - _sent[0]) & 0xFFFFFFFF <= (_sent[1] - _sent[0]) & 0xFFFFFFFF:
        return 3600.0
    return ((now - info.dwTime) & 0xFFFFFFFF) / 1000


def _key(vk: int, up: bool) -> INPUT:
    flags = (KEYUP if up else 0) | (EXTENDED if vk in EXTENDED_KEYS else 0)
    return INPUT(type=1, u=_INPUTUNION(ki=KEYBDINPUT(wVk=vk, dwFlags=flags, dwExtraInfo=MARK)))


def _dispatch(inputs: list[INPUT]) -> int:
    """How many of the inputs Windows took."""
    global _sent
    arr = (INPUT * len(inputs))(*inputs)
    before = kernel32.GetTickCount()
    sent = user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))
    _sent = (before, kernel32.GetTickCount() + 30)
    return sent


def _send(inputs: list[INPUT]) -> None:
    """The inputs, all of them or Blocked, as dsh's SendSequence: a prefix taken leaves nothing held down."""
    sent = _dispatch(inputs)
    if sent != len(inputs):
        _let_up(inputs[:sent])
        raise Blocked


def _let_up(taken: list[INPUT]) -> None:
    """As dsh's Release: the up of each key and button that went down in `taken` and did not come up, the last first, one
    at a time and whatever Windows answers."""
    held: dict[tuple, INPUT] = {}
    for one in taken:
        if one.type == 1:
            k = one.u.ki
            ident = (k.wVk, k.wScan, k.dwFlags & ~KEYUP)
            if k.dwFlags & KEYUP:
                held.pop(ident, None)
            else:
                held[ident] = INPUT(type=1, u=_INPUTUNION(ki=KEYBDINPUT(wVk=k.wVk, wScan=k.wScan, dwFlags=k.dwFlags | KEYUP,
                                                                        dwExtraInfo=MARK)))
            continue
        for down, up in BUTTON_UPS.items():
            if one.u.mi.dwFlags & down:
                held[up] = INPUT(type=0, u=_INPUTUNION(mi=MOUSEINPUT(dwFlags=up, dwExtraInfo=MARK)))
            if one.u.mi.dwFlags & up:
                held.pop(up, None)
    for up in reversed(held.values()):
        _dispatch([up])


def mouse_nowhere() -> None:
    """Input of this program's that moves and presses nothing; whether Windows took it changes nothing."""
    _dispatch([INPUT(type=0, u=_INPUTUNION(mi=MOUSEINPUT(dwExtraInfo=MARK)))])


def char_key(ch: str, hwnd: int) -> tuple[int, list[int]]:
    """The virtual key of a character in the keyboard layout of window `hwnd`'s thread, with the modifiers it needs there
    (VkKeyScanExW, as dsh's ResolveKey); Refused where the layout has no key for it."""
    layout = user32.GetKeyboardLayout(thread_of(hwnd))
    scanned = user32.VkKeyScanExW(ch, layout) if ord(ch) <= 0xFFFF else -1
    if scanned == -1:
        raise Refused(f"[failed] {ch!r} has no key in the window's keyboard layout; type it as text")
    return scanned & 0xFF, [VK[name] for bit, name in ((0x100, "Shift"), (0x200, "Ctrl"), (0x400, "Alt")) if scanned & bit]


def chord(vks: list[int]) -> None:
    """Press the keys in order and release them in reverse: one keystroke with its modifiers. An input method open in the
    window with the focus would take a key without Ctrl or Alt for a word: it is closed for it and opened again once the
    program has read the key (IMM32's IMC_SETOPENSTATUS, as AutoHotkey's IME scripts set it across processes); it passes
    Ctrl and Alt shortcuts on as they are. A word half written there is the person's, and no key goes in."""
    with _ime_closed(vks) as ime, _read_through(vks[-1]) if ime else contextlib.nullcontext():
        _pressed(vks)


@contextlib.contextmanager
def _ime_closed(vks: list[int]):
    """The input method open in the window with the focus closed for keys without Ctrl or Alt and opened again once the program
    handled them (`chord`); Refused while a word stands half written there. Yields the IME window, 0 where none was closed."""
    if composing():
        raise Refused("[paused] the person is writing a word in an input method; nothing was pressed. Wait, then look again")
    ime = 0 if {VK["Ctrl"], VK["Alt"]} & set(vks) else _open_ime()
    if ime:
        _ime_control(ime, IMC_SETOPENSTATUS, 0)
    try:
        yield ime
    finally:
        if ime:
            handled(foreground())
            _ime_control(ime, IMC_SETOPENSTATUS, 1)


@contextlib.contextmanager
def _read_through(vk: int):
    """Once the keys are sent, until the thread with the focus has read the press and the release of `vk`, HANDLED_S at
    most. Joined to its input, this thread sees the key state that thread's reading leaves (GetKeyState), whose low bit
    turns at each press read. A message sent to it is answered before keys queued ahead of it: an input method opened
    again that way took the key for a word (Windows Server 2022, run 53198446633)."""
    here, there = kernel32.GetCurrentThreadId(), user32.GetWindowThreadProcessId(foreground(), None)
    joined = bool(there) and there != here and user32.AttachThreadInput(here, there, True)
    try:
        was = user32.GetKeyState(vk) & 1
        yield
        end = time.monotonic() + HANDLED_S
        while joined and ((user32.GetKeyState(vk) & 1) == was or user32.GetKeyState(vk) & 0x8000) and \
                time.monotonic() < end:
            time.sleep(0.01)
    finally:
        if joined:
            user32.AttachThreadInput(here, there, False)


def _pressed(vks: list[int]) -> None:
    """The modifiers down, the key pressed once the program has taken them, and the modifiers up once it has taken the key,
    as pywinauto waits between the keys it sends: a Windows 11 app reads whether Ctrl is down when it handles the key, so
    a batch it took late typed Ctrl+V as a "v" (Notepad on Windows 11 on Arm, run 53154846818). Whatever went down comes
    up."""
    *mods, last = vks
    if not mods:
        _send([_key(last, False), _key(last, True)])
        return
    _send([_key(v, False) for v in mods])
    try:
        handled(foreground())
        _send([_key(last, False), _key(last, True)])
        handled(foreground())
    finally:
        for v in reversed(mods):
            _dispatch([_key(v, True)])


imm32 = ctypes.WinDLL("imm32")
user32.GetKeyState.argtypes, user32.GetKeyState.restype = [ctypes.c_int], ctypes.c_short
imm32.ImmGetDefaultIMEWnd.argtypes = [HWND]
imm32.ImmGetDefaultIMEWnd.restype = HWND
user32.WaitForInputIdle.argtypes = [w.HANDLE, DWORD]
# WM_IME_CONTROL and its IMC_GETOPENSTATUS and IMC_SETOPENSTATUS (imm.h), sent to a window's default IME window.
WM_IME_CONTROL, IMC_GETOPENSTATUS, IMC_SETOPENSTATUS = 0x283, 0x5, 0x6
# The windows an input method shows while a word is half written: TSF's composition window over a Win32 edit and the
# candidate list Microsoft Pinyin shows over WPF (seen on Windows Server 2022, runs 53082234259 and 53083709651).
COMPOSING = {"MSCTFIME Composition", "Microsoft.IME.UIManager.CandidateWindow.Host"}
# How long a program is given to handle the input sent to it, and the time after its queue empties that it takes to act
# on the last key (an input method reads a key as the program takes it) [own choice].
HANDLED_S, HANDLED_AFTER_S = 0.5, 0.05
# How long a program busy elsewhere is waited for to answer before keys go to it: Notepad on Windows 11 on Arm reads the
# clipboard on a click, and while another program held it read Ctrl+V as "v" and typed text as its last character
# (run 53158695523); as long as the clipboard is waited for (CLIPBOARD_S).
RESPONDS_S = 2.0


class GUITHREADINFO(ctypes.Structure):
    _fields_ = [("cbSize", DWORD), ("flags", DWORD), ("hwndActive", HWND), ("hwndFocus", HWND), ("hwndCapture", HWND),
                ("hwndMenuOwner", HWND), ("hwndMoveSize", HWND), ("hwndCaret", HWND), ("rcCaret", w.RECT)]


# A prototype of its own: desk/strip.py gives user32's shared one its own structure.
_gui_thread_info = ctypes.WINFUNCTYPE(BOOL, DWORD, ctypes.POINTER(GUITHREADINFO))(("GetGUIThreadInfo", user32))


def focus_window() -> int:
    """The window with the keyboard focus in the thread of the window in front, else the window in front."""
    front = foreground()
    info = GUITHREADINFO(cbSize=ctypes.sizeof(GUITHREADINFO))
    if front and _gui_thread_info(user32.GetWindowThreadProcessId(front, None), ctypes.byref(info)):
        return info.hwndFocus or front
    return front


def _ime_control(ime: int, command: int, value: int = 0) -> int:
    out = ctypes.c_size_t()
    # SMTO_ABORTIFHUNG: a program that hangs holds up no key.
    if not user32.SendMessageTimeoutW(ime, WM_IME_CONTROL, command, ctypes.c_void_p(value), 0x0002, 200, ctypes.byref(out)):
        return 0
    return out.value


def _open_ime() -> int:
    """The default IME window of the window with the focus when its input method is open, else 0."""
    hwnd = focus_window()
    ime = imm32.ImmGetDefaultIMEWnd(hwnd) if hwnd else 0
    return ime if ime and _ime_control(ime, IMC_GETOPENSTATUS) else 0


def composing() -> bool:
    """Whether a word stands half written in an input method: one the person's keys left, or a composition window shown."""
    return half_typed() is True or any(class_of(h) in COMPOSING and shown(h) for h in top_windows())


def handled(hwnd: int) -> None:
    """Until the program of `hwnd` has handled the input queued for it and waits for more (WaitForInputIdle), HANDLED_S
    at most, then until its window answers a message that does nothing (WM_NULL, the usual check that a window is not
    hung), RESPONDS_S at most, and a moment after."""
    handle = kernel32.OpenProcess(0x100000 | PROCESS_QUERY_LIMITED_INFORMATION, False, pid_of(hwnd)) if hwnd else None
    if handle:
        user32.WaitForInputIdle(handle, int(HANDLED_S * 1000))
        kernel32.CloseHandle(handle)
        user32.SendMessageTimeoutW(hwnd, 0, 0, None, 0, int(RESPONDS_S * 1000), None)
    time.sleep(HANDLED_AFTER_S)


def type_text(text: str) -> None:
    """Each character as a Unicode keystroke; a line break as Shift+Enter, a new line in editors that never
    sends in a chat program."""
    batch: list[INPUT] = []
    for ch in text.replace("\r\n", "\n"):
        if ch == "\n":
            one = [_key(0x10, False), _key(0x0D, False), _key(0x0D, True), _key(0x10, True)]
        else:
            one = []
            for unit in ch.encode("utf-16-le").hex(" ", 2).split():
                code = int(unit[2:4] + unit[0:2], 16)
                one += [INPUT(type=1, u=_INPUTUNION(ki=KEYBDINPUT(wScan=code, dwFlags=UNICODE, dwExtraInfo=MARK))),
                        INPUT(type=1, u=_INPUTUNION(ki=KEYBDINPUT(wScan=code, dwFlags=UNICODE | KEYUP,
                                                                   dwExtraInfo=MARK)))]
        # A character never split across batches: a Shift that went down in one must come up in the same one.
        if len(batch) + len(one) > 64:
            _send(batch)
            batch = []
        batch += one
    if batch:
        _send(batch)


def _move_to(x: int, y: int) -> INPUT:
    """The pointer moved to a screen point (physical pixels), across the whole virtual desktop."""
    left, top = user32.GetSystemMetrics(76), user32.GetSystemMetrics(77)
    wide, high = user32.GetSystemMetrics(78), user32.GetSystemMetrics(79)
    # Rounded, not cut, as dsh's Move: a cut put the pointer a pixel short at some widths.
    nx = round((x - left) * 65535 / max(wide - 1, 1))
    ny = round((y - top) * 65535 / max(high - 1, 1))
    # MOUSEEVENTF_MOVE | ABSOLUTE | VIRTUALDESK
    return INPUT(type=0, u=_INPUTUNION(mi=MOUSEINPUT(dx=nx, dy=ny, dwFlags=0x0001 | 0x8000 | 0x4000, dwExtraInfo=MARK)))


def click_at(x: int, y: int, double: bool = False, right: bool = False) -> None:
    """A real click at a screen point (physical pixels), across the whole virtual desktop."""
    down, up = (0x0008, 0x0010) if right else (0x0002, 0x0004)
    press = [INPUT(type=0, u=_INPUTUNION(mi=MOUSEINPUT(dwFlags=f, dwExtraInfo=MARK))) for f in (down, up)]
    _send([_move_to(x, y), *press])
    if double:
        # The second click a moment later, as a hand gives it: a list selects on the first before it opens on both.
        time.sleep(0.08)
        _send(press)


def pointer() -> tuple[int, int]:
    at = w.POINT()
    user32.GetCursorPos(ctypes.byref(at))
    return at.x, at.y


def put_pointer(x: int, y: int) -> None:
    _send([_move_to(x, y)])


@contextlib.contextmanager
def left_held():
    """The left button down for the body and up after it, whatever ends it: never left down in the person's session."""
    _send([INPUT(type=0, u=_INPUTUNION(mi=MOUSEINPUT(dwFlags=0x0002, dwExtraInfo=MARK)))])
    up = INPUT(type=0, u=_INPUTUNION(mi=MOUSEINPUT(dwFlags=0x0004, dwExtraInfo=MARK)))
    try:
        yield
    except BaseException:
        _dispatch([up])
        raise
    _send([up])


@contextlib.contextmanager
def keys_held(vks: list[int]):
    """The keys down for the body and up after it, the last first, whatever ends it (Space or Shift held through a drag). An open
    input method is closed meanwhile, as for `chord`: Shift alone switches its mode and Space writes its word."""
    if not vks:
        yield
        return
    with _ime_closed(vks):
        _send([_key(v, False) for v in vks])
        ups = [_key(v, True) for v in reversed(vks)]
        try:
            yield
        except BaseException:
            _let_up([_key(v, False) for v in vks])
            raise
        _send(ups)


@functools.cache
def pace() -> dict:
    """How a drag and a wheel are paced (data/hand_pace.json)."""
    return json.loads((Path(__file__).resolve().parents[1] / "data" / "hand_pace.json").read_text(encoding="utf-8"))


def _hand_steps(start: tuple[int, int], points, past: int):
    """The points a hand passes on its way: the first move just past the system's drag rectangle, then at most a step apart."""
    hand = pace()["drag"]
    first = True
    for (x, y), (to_x, to_y) in itertools.pairwise([start, *points]):
        far = max(abs(to_x - x), abs(to_y - y))
        if first and far > past:
            x, y = round(x + (to_x - x) * past / far), round(y + (to_y - y) * past / far)
            yield x, y
            far -= past
        first = False
        steps = min(hand["moves_max"], max(hand["moves_min"], round(far / hand["step_px"])))
        for n in range(1, steps + 1):
            yield round(x + (to_x - x) * n / steps), round(y + (to_y - y) * n / steps)


def drag(points: list[tuple[int, int]], hold: list[int] = ()) -> None:
    """The left button held from the first point to the last as a hand moves it (data/hand_pace.json): a hover, a hold, the
    first move past the drag rectangle, moves a frame apart, and a rest with a small jiggle over the target. `hold`: keys held
    all the while."""
    hand = pace()["drag"]
    start = points[0]
    _send([_move_to(*start)])
    time.sleep(hand["hover_s"])
    past = max(user32.GetSystemMetrics(68), user32.GetSystemMetrics(69)) + hand["past_px"]
    with keys_held(list(hold)), left_held():
        time.sleep(hand["hold_s"])
        end = start
        for end in _hand_steps(start, itertools.islice(points, 1, None), past):
            _send([_move_to(*end)])
            time.sleep(hand["move_s"])
        # Many libraries take the target only once the pointer moved over it and rested.
        for dx in (hand["jiggle_px"], 0):
            _send([_move_to(end[0] + dx, end[1])])
            time.sleep(hand["move_s"])
        time.sleep(hand["rest_s"])


def wheel_at(x: int, y: int, notches: int, sideways: bool = False) -> None:
    """Turn the wheel over a point: positive reveals what is above; `sideways` tilts it, positive revealing what is to the right
    (MOUSEEVENTF_HWHEEL)."""
    _send([_move_to(x, y),
           INPUT(type=0, u=_INPUTUNION(mi=MOUSEINPUT(mouseData=ctypes.c_uint32(notches * 120).value,
                                                     dwFlags=0x1000 if sideways else 0x0800, dwExtraInfo=MARK)))])


# --- input to a window where it stands, not brought in front: dsh's cua-windows Input.cs (data/behind.json)

WM_KEYDOWN, WM_KEYUP, WM_CHAR, WM_MOUSEMOVE, WM_MOUSEWHEEL = 0x0100, 0x0101, 0x0102, 0x0200, 0x020A
# (down, up, double click, button flag) of the left and the right button.
BUTTON_MESSAGES = {False: (0x0201, 0x0202, 0x0203, 0x0001), True: (0x0204, 0x0205, 0x0206, 0x0002)}
# A modifier's key state is set on its generic and left key alike (Input.cs UpdateKeyboardState).
SIDES = {0x10: (0x10, 0xA0), 0x11: (0x11, 0xA2), 0x12: (0x12, 0xA4)}
CWP_SKIP = 0x0001 | 0x0002 | 0x0004  # CWP_SKIPINVISIBLE | CWP_SKIPDISABLED | CWP_SKIPTRANSPARENT
CS_DBLCLKS, GCL_STYLE, SW_SHOWMINNOACTIVE = 0x0008, -26, 7
user32.SetFocus.argtypes = [HWND]
user32.SetFocus.restype = HWND
user32.IsChild.argtypes = [HWND, HWND]
user32.GetKeyboardState.argtypes = [ctypes.c_void_p]
user32.SetKeyboardState.argtypes = [ctypes.c_void_p]
user32.ScreenToClient.argtypes = [HWND, ctypes.POINTER(w.POINT)]
user32.ChildWindowFromPointEx.argtypes = [HWND, w.POINT, ctypes.c_uint]
user32.ChildWindowFromPointEx.restype = HWND
user32.GetClassLongPtrW.argtypes = [HWND, ctypes.c_int]
user32.GetClassLongPtrW.restype = ctypes.c_size_t


@functools.cache
def _behind() -> dict:
    return json.loads((Path(__file__).resolve().parents[1] / "data" / "behind.json").read_text(encoding="utf-8"))


def _front_only(hwnd: int, what: str) -> bool:
    return class_of(hwnd).startswith(tuple(_behind()[f"{what}_front_only"]))


def posts(hwnd: int, what: str) -> bool:
    """Whether input of `what` ("keys" or "mouse") may go to `hwnd` where it stands: a live window of a framework that takes
    posted input (data/behind.json)."""
    return bool(thread_of(hwnd)) and not _front_only(top_of(hwnd), what)


@contextlib.contextmanager
def _joined(hwnd: int):
    """This thread joined to the input of `hwnd`'s thread for the body (AttachThreadInput), so that its focus and key state are
    this thread's to set; yields that thread, 0 when Windows refused (a UWP app's, or one on another desktop)."""
    there, here = thread_of(hwnd), kernel32.GetCurrentThreadId()
    joined = bool(there) and there != here and bool(user32.AttachThreadInput(here, there, True))
    try:
        yield there if joined else 0
    finally:
        if joined:
            user32.AttachThreadInput(here, there, False)


def _thread_focus(thread: int) -> int:
    info = GUITHREADINFO(cbSize=ctypes.sizeof(GUITHREADINFO))
    return (info.hwndFocus or 0) if _gui_thread_info(thread, ctypes.byref(info)) else 0


def _inside(top: int, hwnd: int) -> bool:
    return bool(hwnd) and (hwnd == top or bool(user32.IsChild(top, hwnd)))


def focus_in(hwnd: int, child: int = 0) -> int:
    """The window keys for `hwnd` go to while it stays where it is: with `child`, the focus of its thread put there; without, the
    focus its thread has inside it, else the focus put on `hwnd` itself, which a program hands on to its own field (dsh's
    SetFocus, then GetGUIThreadInfo). 0 where Windows lets this thread join none of its input, or the focus did not go to
    `child`."""
    with _joined(hwnd) as there:
        if not there:
            return 0
        now = _thread_focus(there)
        if not child and _inside(hwnd, now):
            return now
        user32.SetFocus(child or hwnd)
        now = _thread_focus(there)
        if child:
            return child if now == child else 0
        return now if _inside(hwnd, now) else hwnd


def _key_state(state, vk: int, down: bool) -> None:
    for code in SIDES.get(vk, (vk,)):
        state[code] = state[code] | 0x80 if down else state[code] & 0x7F


def post_keys(to: int, vks: list[int]) -> bool:
    """A chord posted to `to` (from `focus_in`) as dsh's SendWindowKeyEvents posts it: joined to its thread, each key down in turn
    and up in reverse, the thread's key state set to match (a posted message carries none), each held a moment for the program
    to take. False when Windows took none of it."""
    if _front_only(to, "keys"):
        return False
    with _joined(to) as there:
        state = (ctypes.c_ubyte * 256)()
        if not there or not user32.GetKeyboardState(state):
            return False
        layout = user32.GetKeyboardLayout(there)
        for n, (vk, down) in enumerate([(vk, True) for vk in vks] + [(vk, False) for vk in reversed(vks)]):
            _key_state(state, vk, down)
            user32.SetKeyboardState(state)
            scan = user32.MapVirtualKeyExW(vk, 4, layout)  # MAPVK_VK_TO_VSC_EX
            info = 1 | (scan & 0xFF) << 16 | (1 << 24 if vk in EXTENDED_KEYS or scan & 0xFF00 == 0xE000 else 0)
            if not user32.PostMessageW(to, WM_KEYDOWN if down else WM_KEYUP, vk, info if down else info | 0xC0000000) \
                    and n == 0:
                return False
            time.sleep(_behind()["hold_s"])
    return True


def post_chars(to: int, text: str) -> bool:
    """`text` posted to `to` (from `focus_in`) as characters, one per UTF-16 unit, as dsh's ResolveType posts WM_CHAR; a line
    break as Shift+Enter, as `type_text` sends it. False when Windows took none of it."""
    if _front_only(to, "keys"):
        return False
    posted = False
    for part in filter(None, re.split(r"(\n)", text.replace("\r\n", "\n"))):
        took = post_keys(to, [VK["Shift"], VK["Enter"]]) if part == "\n" else all(
            user32.PostMessageW(to, WM_CHAR, unit, 1) for unit in memoryview(part.encode("utf-16-le")).cast("H"))
        if not took and not posted:
            return False
        posted = True
    return posted


@contextlib.contextmanager
def _aware():
    """Physical pixels on this thread for the body, as UI Automation gives points."""
    old = user32.SetThreadDpiAwarenessContext(PER_MONITOR_V2)
    try:
        yield
    finally:
        user32.SetThreadDpiAwarenessContext(old)


def _pointed(hwnd: int, x: int, y: int) -> tuple[int, int]:
    """(the innermost child of `hwnd` under a screen point, as dsh's MouseRecipient finds it with ChildWindowFromPointEx; the
    point's place in the units of that child, for a window that is not DPI aware too: WindowMousePoint), or (0, 0) where the
    point is not in its client area."""
    to = hwnd
    with _aware():
        while True:
            at = w.POINT(x, y)
            user32.ScreenToClient(to, ctypes.byref(at))
            child = user32.ChildWindowFromPointEx(to, at, CWP_SKIP) or 0
            if not child:
                return 0, 0
            if child == to:
                break
            to = child
        at = w.POINT(x, y)
        user32.ScreenToClient(to, ctypes.byref(at))
    scale = unscaled(to)
    return to, (round(at.y / scale) & 0xFFFF) << 16 | (round(at.x / scale) & 0xFFFF)


def post_click(hwnd: int, x: int, y: int, double: bool = False, right: bool = False) -> bool:
    """A click posted at a screen point of `hwnd` (physical pixels) to the child window under it, as dsh's
    ResolveClickWindowMouse posts it: a move, then down and up, the second down of a double click as one where the child's
    class takes double clicks. False where no child of `hwnd` is there or Windows took none of it."""
    to, at = _pointed(hwnd, x, y)
    if not to or _front_only(to, "mouse") or _front_only(top_of(to), "mouse"):
        return False
    down, up, twice, button = BUTTON_MESSAGES[right]
    if not user32.PostMessageW(to, WM_MOUSEMOVE, 0, at):
        return False
    doubles = bool(user32.GetClassLongPtrW(to, GCL_STYLE) & CS_DBLCLKS)
    for n in range(2 if double else 1):
        user32.PostMessageW(to, twice if n and doubles else down, button, at)
        time.sleep(_behind()["hold_s"])
        user32.PostMessageW(to, up, 0, at)
    return True


def post_wheel(hwnd: int, x: int, y: int, notches: int) -> bool:
    """The wheel turned over a screen point of `hwnd`, posted to the child window under it; positive reveals what is above
    (WM_MOUSEWHEEL carries the point on the screen: learn.microsoft.com/windows/win32/inputdev/wm-mousewheel). False where no
    child is there or Windows took none of it."""
    to, _at = _pointed(hwnd, x, y)
    if not to or _front_only(top_of(to), "mouse"):
        return False
    scale = unscaled(to)
    at = (round(y / scale) & 0xFFFF) << 16 | (round(x / scale) & 0xFFFF)
    return bool(user32.PostMessageW(to, WM_MOUSEWHEEL, (notches * 120 & 0xFFFF) << 16, at))


def minimize(hwnd: int) -> None:
    """Back to the taskbar without another window coming in front."""
    user32.ShowWindowAsync(hwnd, SW_SHOWMINNOACTIVE)


# --- a window's picture

class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", DWORD), ("biWidth", ctypes.c_long), ("biHeight", ctypes.c_long),
                ("biPlanes", w.WORD), ("biBitCount", w.WORD), ("biCompression", DWORD),
                ("biSizeImage", DWORD), ("biXPelsPerMeter", ctypes.c_long), ("biYPelsPerMeter", ctypes.c_long),
                ("biClrUsed", DWORD), ("biClrImportant", DWORD)]


def _drawn(wide: int, high: int, draw):
    """What `draw(memory dc, screen dc)` puts on a bitmap of this size, as a Pillow image."""
    from PIL import Image  # noqa: PLC0415 heavy
    screen = user32.GetDC(None)
    dc = gdi32.CreateCompatibleDC(screen)
    bmp = gdi32.CreateCompatibleBitmap(screen, wide, high)
    old = gdi32.SelectObject(dc, bmp)
    try:
        draw(dc, screen)
        header = BITMAPINFOHEADER(biSize=ctypes.sizeof(BITMAPINFOHEADER), biWidth=wide, biHeight=-high,
                                  biPlanes=1, biBitCount=32)
        buf = ctypes.create_string_buffer(wide * high * 4)
        gdi32.GetDIBits(dc, bmp, 0, high, buf, ctypes.byref(header), 0)
        return Image.frombuffer("RGB", (wide, high), buf, "raw", "BGRX", 0, 1)
    finally:
        gdi32.SelectObject(dc, old)
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(dc)
        user32.ReleaseDC(None, screen)


def capture(hwnd: int):
    """The window as a Pillow image, drawn by the window itself (PrintWindow), so nothing covering it shows."""
    left, top, right, bottom = _stands(hwnd)
    r = w.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    wide, high = r.right - r.left, r.bottom - r.top
    image = _drawn(wide, high, lambda dc, screen: user32.PrintWindow(hwnd, dc, 2))  # PW_RENDERFULLCONTENT
    scale = unscaled(hwnd)
    if scale != 1:
        # A window that does not know the monitor's scale draws itself at its own size, in the top left corner:
        # stretched as the monitor shows it, so the picture is the window and not a third of black around it.
        image = image.crop((0, 0, round(wide / scale), round(high / scale))).resize((wide, high))
    # Cut the invisible resize border, so picture pixels match the drawn window.
    return image.crop((left - r.left, top - r.top, right - r.left, bottom - r.top)), rect(hwnd)[:2]


def on_screen(x: int, y: int, wide: int, high: int):
    """A part of the screen as it is shown now, as a Pillow image; windows kept out of captures are not in it."""
    return _drawn(wide, high, lambda dc, screen: gdi32.BitBlt(dc, 0, 0, wide, high, screen, x, y, 0x00CC0020))  # SRCCOPY


def jpeg64(image, quality: int) -> str:
    """A Pillow picture as a JPEG, in base64."""
    buf = io.BytesIO()
    image.save(buf, "JPEG", quality=quality)
    return base64.b64encode(buf.getvalue()).decode("ascii")


# --- the clipboard: text put there for one paste, and the person's own put back after it

for _fn, _args, _res in (
        (user32.OpenClipboard, [HWND], BOOL), (user32.CloseClipboard, [], BOOL), (user32.EmptyClipboard, [], BOOL),
        (user32.EnumClipboardFormats, [ctypes.c_uint], ctypes.c_uint),
        (user32.GetClipboardData, [ctypes.c_uint], w.HANDLE),
        (user32.SetClipboardData, [ctypes.c_uint, w.HANDLE], w.HANDLE),
        (user32.RegisterClipboardFormatW, [w.LPCWSTR], ctypes.c_uint),
        (user32.GetClipboardFormatNameW, [ctypes.c_uint, w.LPWSTR, ctypes.c_int], ctypes.c_int),
        (user32.CreateWindowExW, [DWORD, w.LPCWSTR, w.LPCWSTR, DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                  ctypes.c_int, HWND, w.HMENU, w.HINSTANCE, ctypes.c_void_p], HWND),
        (user32.DestroyWindow, [HWND], BOOL),
        (kernel32.GlobalAlloc, [ctypes.c_uint, ctypes.c_size_t], w.HGLOBAL),
        (kernel32.GlobalLock, [w.HGLOBAL], ctypes.c_void_p), (kernel32.GlobalUnlock, [w.HGLOBAL], BOOL),
        (kernel32.GlobalSize, [w.HGLOBAL], ctypes.c_size_t), (kernel32.GlobalFree, [w.HGLOBAL], w.HGLOBAL),
        (gdi32.GetEnhMetaFileBits, [w.HANDLE, ctypes.c_uint, ctypes.c_void_p], ctypes.c_uint),
        (gdi32.SetEnhMetaFileBits, [ctypes.c_uint, ctypes.c_char_p], w.HANDLE)):
    _fn.argtypes, _fn.restype = _args, _res
CF_UNICODETEXT, CF_ENHMETAFILE = 13, 14
# Formats held as GDI handles or private data, not memory: Windows makes the bitmap and the old metafile again
# from the DIB and the enhanced metafile kept beside them.
HANDLE_FORMATS = {2, 3, 9, 0x80, 0x82, 0x83, 0x8E}
# OLE's pointers to the data object of the program that copied: meaningless once that program no longer owns the
# clipboard; without them OLE serves the same data from the plain formats.
OLE_OWN = {"DataObject", "Ole Private Data"}
# Text put there for a paste stays out of the clipboard history and the cloud clipboard (Windows' own formats, "Cloud
# Clipboard and Clipboard History Formats" on learn.microsoft.com); the person's own copy put back keeps its place in both.
UNSEEN = ("ExcludeClipboardContentFromMonitorProcessing", "CanIncludeInClipboardHistory", "CanUploadToCloudClipboard")
# How long a clipboard another program holds is waited for (pyperclip and Qt wait some seconds) [own choice].
CLIPBOARD_S = 2.0


class _Clipboard:
    """The clipboard open on a message-only window of this thread (an owner, so the data set stays there). Another
    program may hold it for a moment: tried again for CLIPBOARD_S with a growing wait, as pyperclip and Qt do, then
    refused naming the program that holds it (GetOpenClipboardWindow)."""

    def __enter__(self):
        self.hwnd = user32.CreateWindowExW(0, "STATIC", None, 0, 0, 0, 0, 0, HWND(-3), None, None, None)
        end, pause = time.monotonic() + CLIPBOARD_S, 0.01
        while not user32.OpenClipboard(self.hwnd):
            if time.monotonic() >= end:
                user32.DestroyWindow(self.hwnd)
                raise ClipboardHeld(holder())
            time.sleep(pause)
            pause = min(pause * 2, 0.2)
        return self

    def __exit__(self, *exc):
        user32.CloseClipboard()
        user32.DestroyWindow(self.hwnd)


class ClipboardHeld(OSError):
    """Another program kept the clipboard open past CLIPBOARD_S."""

    def __init__(self, program: str) -> None:
        self.program = program
        super().__init__(f"the clipboard is held by {program or 'another program'}")


user32.GetOpenClipboardWindow.restype = HWND


def holder() -> str:
    """The program file of the window that has the clipboard open, "" when Windows names none."""
    hwnd = user32.GetOpenClipboardWindow() or 0
    return os.path.basename(exe_of(pid_of(hwnd))) if hwnd else ""


def clipboard_save() -> list[tuple[int, bytes]]:
    """Everything on the clipboard now, format by format, as bytes."""
    kept = []
    with _Clipboard():
        fmt = user32.EnumClipboardFormats(0)
        while fmt:
            name = ctypes.create_unicode_buffer(80)
            user32.GetClipboardFormatNameW(fmt, name, 80)
            if fmt not in HANDLE_FORMATS and not 0x200 <= fmt <= 0x3FF and name.value not in OLE_OWN:
                handle = user32.GetClipboardData(fmt)
                if handle and fmt == CF_ENHMETAFILE:
                    size = gdi32.GetEnhMetaFileBits(handle, 0, None)
                    buf = ctypes.create_string_buffer(size)
                    gdi32.GetEnhMetaFileBits(handle, size, buf)
                    kept.append((fmt, buf.raw))
                elif handle:
                    size = kernel32.GlobalSize(handle)
                    ptr = kernel32.GlobalLock(handle)
                    if ptr:
                        kept.append((fmt, ctypes.string_at(ptr, size)))
                        kernel32.GlobalUnlock(handle)
            fmt = user32.EnumClipboardFormats(fmt)
    return kept


def clipboard_put(items: list[tuple[int, bytes]]) -> None:
    """The clipboard emptied and given `items` (format, bytes) as they are; left empty when there are none."""
    with _Clipboard():
        user32.EmptyClipboard()
        for fmt, data in items:
            if fmt == CF_ENHMETAFILE:
                user32.SetClipboardData(fmt, gdi32.SetEnhMetaFileBits(len(data), data))
                continue
            memory = kernel32.GlobalAlloc(0x0002, max(len(data), 1))
            ptr = kernel32.GlobalLock(memory)
            ctypes.memmove(ptr, data, len(data))
            kernel32.GlobalUnlock(memory)
            if not user32.SetClipboardData(fmt, memory):
                kernel32.GlobalFree(memory)


CF_HDROP = 15
shell32.DragQueryFileW.argtypes = [w.HANDLE, ctypes.c_uint, w.LPWSTR, ctypes.c_uint]
shell32.DragQueryFileW.restype = ctypes.c_uint


def clipboard_files() -> tuple[list[str], str]:
    """The files on the clipboard (CF_HDROP) and what a paste does with them, "move" after Ctrl+X, else "copy" (its
    Preferred DropEffect, DROPEFFECT_MOVE 2: learn.microsoft.com/windows/win32/shell/clipboard); ([], "") for none."""
    effect_format = user32.RegisterClipboardFormatW("Preferred DropEffect")
    with _Clipboard():
        drop = user32.GetClipboardData(CF_HDROP)
        if not drop:
            return [], ""
        files = []
        for i in range(shell32.DragQueryFileW(drop, 0xFFFFFFFF, None, 0)):
            size = shell32.DragQueryFileW(drop, i, None, 0) + 1
            buf = ctypes.create_unicode_buffer(size)
            shell32.DragQueryFileW(drop, i, buf, size)
            files.append(buf.value)
        effect, handle = 1, user32.GetClipboardData(effect_format)
        ptr = kernel32.GlobalLock(handle) if handle else None
        if ptr:
            effect = ctypes.c_uint32.from_address(ptr).value
            kernel32.GlobalUnlock(handle)
    return files, "move" if effect & 2 else "copy"


def clipboard_text(text: str) -> list[tuple[int, bytes]]:
    """`text` as the clipboard's Unicode text for one paste, lines ending as Windows' programs expect, kept out of the
    clipboard history and the cloud clipboard."""
    return [(CF_UNICODETEXT, (text.replace("\r\n", "\n").replace("\n", "\r\n") + "\0").encode("utf-16-le")),
            *((user32.RegisterClipboardFormatW(name), b"\0\0\0\0") for name in UNSEEN)]


# --- files

kernel32.ReplaceFileW.argtypes = [w.LPCWSTR, w.LPCWSTR, w.LPCWSTR, DWORD, ctypes.c_void_p, ctypes.c_void_p]
# ReplaceFileW's failures where the file replaced is still whole, as a file another program holds (winerror.h:
# ERROR_UNABLE_TO_REMOVE_REPLACED), and where it is gone and the replacement keeps its own name
# (ERROR_UNABLE_TO_MOVE_REPLACEMENT): learn.microsoft.com, ReplaceFileW.
_UNREMOVED, _UNMOVED = 1175, 1176


def replace_file(path: str, ready: str) -> None:
    """The file at `path` replaced by `ready`, on the same volume, in one step: it keeps its ACL, attributes, creation
    time and streams (ReplaceFileW, as dsh's fs-local win32.ts replaces a file). PermissionError where a program holds
    it or it is read-only, with the file as it was."""
    if kernel32.ReplaceFileW(path, ready, None, 0, None, None):
        return
    code = ctypes.get_last_error()
    if code == _UNMOVED:
        os.rename(ready, path)
        return
    if code == _UNREMOVED:
        raise PermissionError(13, "the file is in use", path)
    raise ctypes.WinError(code)
