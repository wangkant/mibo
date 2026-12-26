"""The marks of the character's hands on the screen: one small topmost window per sprite of plan.Scene, layered,
click-through, never focused, in no task list and excluded from captures (WDA_EXCLUDEFROMCAPTURE). `Layer`'s calls
only leave a note for its own thread and return; a mark shows only where the window under it is the stage's.
`Stage` is the layer without its thread or Windows, for tests."""
from __future__ import annotations

import contextlib
import ctypes
import ctypes.wintypes as w
import logging
import queue
import threading
import time
from collections.abc import Callable

from mibo.cues.plan import Scene, Sprite

logger = logging.getLogger("mibo.cues")

# WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE; WS_POPUP.
LAYERED = 0x00080000
EX_STYLE = LAYERED | 0x00000020 | 0x00000008 | 0x00000080 | 0x08000000
GWL_EXSTYLE = -20
STYLE = 0x80000000
WDA_EXCLUDEFROMCAPTURE = 0x11
SPI_GETCLIENTAREAANIMATION = 0x1042
FRAME_MS = 16
WM_TIMER, WM_CUE, WM_BYE = 0x0113, 0x0400 + 11, 0x0400 + 12
CLASS = "MiboCue"


class Stage:
    """A scene shown through `screen`. `origin()` is where the stage's top left is on the screen now (None while
    it is out of sight: nothing shows); `on_stage(hwnd)` says whether the window found at a point is the stage's."""

    def __init__(self, screen, origin: Callable[[], tuple[int, int] | None], on_stage: Callable[[int], bool],
                 clock: Callable[[], float] = time.monotonic):
        self.screen, self.origin, self.on_stage, self.clock = screen, origin, on_stage, clock
        self.scene = Scene()
        # The pointer's window, what is drawn in it (the scale it is drawn at, its bitmap) and how it was last shown.
        self.window = 0
        self.drawn: tuple | None = None
        self.shown: tuple | None = None

    def cue(self, name: str, scale: float, *args) -> None:
        self.scene.scale = scale
        # The system's own setting for animations, the one prefers-reduced-motion tells a page.
        self.scene.still = not self.screen.animated()
        getattr(self.scene, name)(*args, self.clock())

    def clear(self) -> None:
        self.scene.clear()
        self.tick()

    def tick(self) -> bool:
        """Show the scene as it is now; whether anything of it is still to come."""
        now, origin = self.clock(), self.origin()
        sprite = self.scene.frame(now) if origin is not None else None
        if sprite is not None:
            x, y, half = origin[0] + sprite.x, origin[1] + sprite.y, sprite.side // 2
            if self.on_stage(self.screen.window_at(x + half, y + half)):
                self._show(sprite, (x, y, round(sprite.alpha * 255)))
                return self.scene.live(now)
        if self.shown is not None:
            self.screen.hide(self.window)
            self.shown = None
        return self.scene.live(now)

    def _show(self, sprite: Sprite, placed: tuple[int, int, int]) -> None:
        if not self.window:
            self.window = self.screen.window()
        if self.drawn is None or self.drawn[0] != sprite.scale:
            if self.drawn is not None:
                self.drawn[1].close()
            self.drawn, self.shown = (sprite.scale, self.screen.draw(sprite)), None
        if self.shown != placed:
            self.screen.show(self.window, self.drawn[1], *placed[:2], sprite.side, placed[2])
            self.shown = placed

    def close(self) -> None:
        if self.drawn is not None:
            self.drawn[1].close()
            self.screen.destroy(self.window)
        self.window, self.drawn, self.shown = 0, None, None


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [("op", ctypes.c_ubyte), ("flags", ctypes.c_ubyte), ("alpha", ctypes.c_ubyte),
                ("format", ctypes.c_ubyte)]


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("style", ctypes.c_uint), ("lpfnWndProc", ctypes.c_void_p),
                ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int), ("hInstance", w.HINSTANCE),
                ("hIcon", w.HICON), ("hCursor", w.HANDLE), ("hbrBackground", w.HBRUSH),
                ("lpszMenuName", w.LPCWSTR), ("lpszClassName", w.LPCWSTR), ("hIconSm", w.HICON)]


class Screen:
    """Windows itself, as Stage asks for it. Used on the layer's thread only."""

    def __init__(self):
        from mibo.cues import paint  # noqa: PLC0415 platform
        self.paint = paint
        self.user32 = user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        user32.CreateWindowExW.argtypes = [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, ctypes.c_int, ctypes.c_int,
                                           ctypes.c_int, ctypes.c_int, w.HWND, w.HMENU, w.HINSTANCE, ctypes.c_void_p]
        user32.CreateWindowExW.restype = w.HWND
        user32.DestroyWindow.argtypes = [w.HWND]
        user32.ShowWindow.argtypes = [w.HWND, ctypes.c_int]
        user32.SetWindowDisplayAffinity.argtypes = [w.HWND, w.DWORD]
        user32.SetWindowLongPtrW.argtypes = [w.HWND, ctypes.c_int, ctypes.c_ssize_t]
        user32.UpdateLayeredWindow.argtypes = [w.HWND, w.HDC, ctypes.POINTER(w.POINT), ctypes.POINTER(w.SIZE), w.HDC,
                                               ctypes.POINTER(w.POINT), w.COLORREF, ctypes.POINTER(BLENDFUNCTION),
                                               w.DWORD]
        user32.WindowFromPoint.argtypes = [w.POINT]
        user32.WindowFromPoint.restype = w.HWND
        user32.SystemParametersInfoW.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint]
        user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
        self.kernel32.GetModuleHandleW.argtypes = [w.LPCWSTR]
        self.kernel32.GetModuleHandleW.restype = w.HMODULE
        self.instance = self.kernel32.GetModuleHandleW(None)
        # Registered once for the process: a second registration fails and changes nothing.
        cls = WNDCLASSEXW(cbSize=ctypes.sizeof(WNDCLASSEXW), hInstance=self.instance, lpszClassName=CLASS,
                          lpfnWndProc=ctypes.cast(user32.DefWindowProcW, ctypes.c_void_p))
        user32.RegisterClassExW(ctypes.byref(cls))
        # Whether Windows keeps every one of these windows out of captures (it does from Windows 10 2004 on).
        self.excluded = True

    def window(self) -> int:
        # Layered only once it is excluded: Windows Server 2022 refuses an affinity to a new layered window.
        hwnd = self.user32.CreateWindowExW(EX_STYLE & ~LAYERED, CLASS, "", STYLE, 0, 0, 1, 1, None, None, self.instance,
                                           None)
        if not self.user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE):
            self.excluded = False
        self.user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, EX_STYLE)
        return hwnd

    def draw(self, sprite: Sprite):
        return self.paint.draw(sprite)

    def show(self, hwnd: int, bitmap, x: int, y: int, side: int, alpha: int) -> None:
        """`bitmap`, a square, at a screen point with an opacity of 0 to 255."""
        blend = BLENDFUNCTION(0, 0, alpha, 1)  # AC_SRC_OVER, AC_SRC_ALPHA
        self.user32.UpdateLayeredWindow(hwnd, None, ctypes.byref(w.POINT(x, y)), ctypes.byref(w.SIZE(side, side)),
                                        bitmap.dc, ctypes.byref(w.POINT(0, 0)), 0, ctypes.byref(blend), 2)
        self.user32.ShowWindow(hwnd, 4)  # SW_SHOWNOACTIVATE

    def hide(self, hwnd: int) -> None:
        self.user32.ShowWindow(hwnd, 0)

    def destroy(self, hwnd: int) -> None:
        self.user32.DestroyWindow(hwnd)

    def window_at(self, x: int, y: int) -> int:
        """The window a click at the point would reach: these windows let clicks through, so never one of them."""
        return self.user32.WindowFromPoint(w.POINT(x, y)) or 0

    def animated(self) -> bool:
        on = w.BOOL(True)
        self.user32.SystemParametersInfoW(SPI_GETCLIENTAREAANIMATION, 0, ctypes.byref(on), 0)
        return bool(on.value)


class Layer:
    """The marks over one stage, on a thread of its own that starts with the first mark and ends with `close`.
    Coordinates are physical px from the stage's top left, as `origin` gives it."""

    def __init__(self, origin: Callable[[], tuple[int, int] | None], on_stage: Callable[[int], bool]):
        self.origin, self.on_stage = origin, on_stage
        self.notes: queue.SimpleQueue = queue.SimpleQueue()
        self.thread: threading.Thread | None = None
        self.thread_id = 0
        self.lock = threading.Lock()
        # Once drawing failed here, nothing more is tried: the marks are only for show.
        self.failed = False

    def point(self, x: float, y: float, scale: float = 1.0) -> None:
        self._note(("point", scale, x, y))

    def left(self, scale: float = 1.0) -> None:
        self._note(("left", scale))

    def clear(self) -> None:
        if self.thread is not None:
            self._note(("clear",))

    def close(self) -> None:
        with self.lock:
            thread, self.thread = self.thread, None
        if thread is not None:
            self.notes.put(("bye",))
            self._wake(WM_BYE)
            thread.join(2)

    def _note(self, note: tuple) -> None:
        if self.failed:
            return
        self.notes.put(note)
        with self.lock:
            if self.thread is None:
                self.thread_id = 0
                self.thread = threading.Thread(target=self._run, name="cues", daemon=True)
                self.thread.start()
                return
        self._wake(WM_CUE)

    def _wake(self, message: int) -> None:
        if self.thread_id:
            ctypes.windll.user32.PostThreadMessageW(self.thread_id, message, 0, 0)

    def _run(self) -> None:
        try:
            self._loop()
        except Exception:
            self.failed = True
            logger.debug("the marks could not be drawn", exc_info=True)

    def _loop(self) -> None:
        from mibo.system import win32  # noqa: PLC0415 platform
        win32.dpi_aware()
        screen = Screen()
        user32 = screen.user32
        user32.GetMessageW.argtypes = [ctypes.POINTER(w.MSG), w.HWND, ctypes.c_uint, ctypes.c_uint]
        user32.PeekMessageW.argtypes = [ctypes.POINTER(w.MSG), w.HWND, ctypes.c_uint, ctypes.c_uint, ctypes.c_uint]
        user32.SetTimer.argtypes = [w.HWND, ctypes.c_size_t, ctypes.c_uint, ctypes.c_void_p]
        user32.SetTimer.restype = ctypes.c_size_t
        user32.KillTimer.argtypes = [w.HWND, ctypes.c_size_t]
        user32.DispatchMessageW.argtypes = [ctypes.POINTER(w.MSG)]
        stage = Stage(screen, self.origin, self.on_stage)
        msg = w.MSG()
        # The thread's message queue exists from here on, so a wake posted from now arrives.
        user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)
        self.thread_id = screen.kernel32.GetCurrentThreadId()
        timer = 0
        try:
            while True:
                live = self._take(stage)
                if live is None:
                    break
                live = stage.tick() or live
                if live and not timer:
                    timer = user32.SetTimer(None, 0, FRAME_MS, None)
                elif not live and timer:
                    user32.KillTimer(None, timer)
                    timer = 0
                if user32.GetMessageW(ctypes.byref(msg), None, 0, 0) <= 0 or msg.message == WM_BYE:
                    break
                if msg.message not in (WM_TIMER, WM_CUE):
                    user32.DispatchMessageW(ctypes.byref(msg))
        finally:
            if timer:
                user32.KillTimer(None, timer)
            stage.close()

    def _take(self, stage: Stage) -> bool | None:
        """The notes left since the last look, given to the stage; None when the layer is to end."""
        took = False
        with contextlib.suppress(queue.Empty):
            while True:
                name, *args = self.notes.get_nowait()
                if name == "bye":
                    return None
                if name == "clear":
                    stage.clear()
                else:
                    stage.cue(name, *args)
                    took = True
        return took
