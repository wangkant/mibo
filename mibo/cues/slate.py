"""The pen's drawings on the screen (Windows): the board (board.py) shown over every other program, each mark, each note and
the pointer in a layered window of its own as large as what is drawn in it, all of them click-through, never focused, in no
task list and out of captures (layer.Screen).

`Easel` turns the board's moments into windows; `Slate` runs one on a thread of its own, in step with the screen while something
moves and asleep while nothing does."""
from __future__ import annotations

import contextlib
import ctypes
import ctypes.wintypes as w
import logging
import math
import queue
import threading
import time
from collections.abc import Callable

from mibo.cues import paint
from mibo.cues.board import Board, Mark, MarkNow, PointerNow
from mibo.cues.layer import BLENDFUNCTION, WM_BYE, WM_CUE, Screen
from mibo.cues.pen import Point

logger = logging.getLogger("mibo.cues")

# A thing that has just moved is followed on every frame for so long, its next move being likely.
FOLLOWS_S = 0.3
SWP_MOVE, SWP_UNDER = 0x0001 | 0x0004 | 0x0010, 0x0001 | 0x0002 | 0x0010
WM_QUIT = 0x0012


class LAYERINFO(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("screen", w.HDC), ("at", ctypes.POINTER(w.POINT)), ("wide", ctypes.POINTER(w.SIZE)),
                ("source", w.HDC), ("source_at", ctypes.POINTER(w.POINT)), ("key", w.COLORREF),
                ("blend", ctypes.POINTER(BLENDFUNCTION)), ("flags", w.DWORD), ("dirty", ctypes.POINTER(w.RECT))]


class Pane:
    """One layered window and the bitmap it shows."""

    def __init__(self, screen: Screen, bitmap: paint.Bitmap, under: int = 0):
        self.screen, self.bitmap = screen, bitmap
        self.hwnd = screen.window()
        self.at: tuple[int, int] | None = None
        self.alpha = -1
        self.up = False
        if under:
            screen.user32.SetWindowPos(self.hwnd, under, 0, 0, 0, 0, SWP_UNDER)

    def show(self, x: int, y: int, alpha: int, dirty: tuple[int, int, int, int] | None) -> None:
        """At a point of the screen; `dirty` is the part of its bitmap that is new."""
        if self.at is None or alpha != self.alpha or dirty is not None:
            size, blend = w.SIZE(self.bitmap.wide, self.bitmap.high), BLENDFUNCTION(0, 0, alpha, 1)  # AC_SRC_OVER, AC_SRC_ALPHA
            info = LAYERINFO(ctypes.sizeof(LAYERINFO), None, ctypes.pointer(w.POINT(x, y)), ctypes.pointer(size), self.bitmap.dc,
                             ctypes.pointer(w.POINT(0, 0)), 0, ctypes.pointer(blend), 2)
            if self.at is not None and alpha == self.alpha:
                info.dirty = ctypes.pointer(w.RECT(*dirty))
            self.screen.user32.UpdateLayeredWindowIndirect(self.hwnd, ctypes.byref(info))
        elif (x, y) != self.at:
            self.screen.user32.SetWindowPos(self.hwnd, None, x, y, 0, 0, SWP_MOVE)
        self.at, self.alpha = (x, y), alpha
        if not self.up:
            self.screen.user32.ShowWindow(self.hwnd, 4)  # SW_SHOWNOACTIVATE
            self.up = True

    def hide(self) -> None:
        if self.up:
            self.screen.hide(self.hwnd)
            self.up = False

    def close(self) -> None:
        self.screen.destroy(self.hwnd)
        self.bitmap.close()


class Easel:
    """The board's moments as windows on the screen, `scale` device px to one of the paper. `under` gives a window that
    stays over all of them (the pill), 0 for none."""

    def __init__(self, screen: Screen, under: Callable[[], int] = lambda: 0):
        self.screen, self.under = screen, under
        self.board = Board()
        self.scale = 1.0
        self.inks: dict[int, tuple[Mark, paint.Ink, Pane]] = {}
        self.notes: dict[int, tuple[Mark, Pane, object]] = {}
        self.pointer: Pane | None = None
        self.leans: float | None = None
        self.placed: list = []

    def paper(self, scale: float) -> Point | None:
        """The board made ready to be drawn on at `scale`; where the pointer is on it now."""
        at = self.board.pointer(time.perf_counter())
        if scale == self.scale:
            return at
        old, self.scale = self.scale, scale
        self.wipe_off()
        return at and (at[0] * old / scale, at[1] * old / scale)

    def wipe_off(self) -> None:
        """Everything off at once."""
        self.board.clear()
        self.paint([], None)

    def tick(self, now: float) -> bool:
        """The moment shown; whether anything went along with its thing since the last one."""
        marks, pointer = self.board.frame(now)
        self.paint(marks, pointer)
        placed = [one.moved for one in marks]
        went, self.placed = placed != self.placed and len(placed) == len(self.placed), placed
        return went

    def paint(self, marks: list[MarkNow], pointer: PointerNow | None) -> None:
        s, live = self.scale, {id(mark) for mark in self.board.marks}
        for kept in (self.inks, self.notes):
            for key in [key for key in kept if key not in live]:
                next(part for part in kept.pop(key) if isinstance(part, Pane)).close()
        shown = {id(one.mark): one for one in marks}
        for key, (_, _, pane) in self.inks.items():
            if key not in shown:
                pane.hide()
        for key, (_, pane, _) in self.notes.items():
            if key not in shown or shown[key].note is None:
                pane.hide()
        for key, one in shown.items():
            if one.mark.strokes:
                self._ink(key, one, s)
            if one.note is not None:
                self._note(key, one, s)
        self._pointer(pointer, s)

    def _ink(self, key: int, one: MarkNow, s: float) -> None:
        if key not in self.inks:
            ink = paint.Ink(one.mark.strokes, one.mark.color, s)
            self.inks[key] = (one.mark, ink, Pane(self.screen, ink.bitmap, self.under()))
        _, ink, pane = self.inks[key]
        new = ink.paint(list(one.stretches))
        if pane.at is not None or new:
            pane.show(round((ink.left + one.moved[0]) * s), round((ink.top + one.moved[1]) * s), round(one.alpha * 255), new)

    def _note(self, key: int, one: MarkNow, s: float) -> None:
        words = one.mark.words
        if key not in self.notes:
            size = [math.ceil((side + 2 * paint.ROOM) * s) for side in (words.wide, words.high)]
            self.notes[key] = (one.mark, Pane(self.screen, paint.Bitmap(*size), self.under()), None)
        mark, pane, was = self.notes[key]
        now, new = one.note, None
        if now != was:
            paint.note(pane.bitmap, words.text, s, now.wide, now.high, now.words, now.slid, now.checked)
            self.notes[key], new = (mark, pane, now), (0, 0, pane.bitmap.wide, pane.bitmap.high)
        pane.show(round((words.x + one.moved[0] - paint.ROOM) * s), round((words.y + one.moved[1]) * s) - pane.bitmap.high // 2,
                  round(now.alpha * one.alpha * 255), new)

    def _pointer(self, now: PointerNow | None, s: float) -> None:
        side = math.ceil(paint.LEANING_BOX * s)
        if self.pointer is not None and self.pointer.bitmap.wide != side:
            self.pointer.close()
            self.pointer = self.leans = None
        if now is None:
            if self.pointer is not None:
                self.pointer.hide()
            return
        if self.pointer is None:
            self.pointer = Pane(self.screen, paint.Bitmap(side, side), self.under())
        lean, new = round(now.lean * 2) / 2, None
        if lean != self.leans:
            paint.leaning(self.pointer.bitmap, s, lean)
            self.leans, new = lean, (0, 0, side, side)
        tip = paint.LEANING_TIP * s
        self.pointer.show(round(now.x * s - tip), round(now.y * s - tip), round(now.alpha * 255), new)

    def close(self) -> None:
        self.wipe_off()
        if self.pointer is not None:
            self.pointer.close()
            self.pointer = None


class Slate:
    """An easel on a thread that lives while something shows: begun by the first thing asked of it, over when all has gone.
    `ask(do)` runs `do(easel, now)` there."""

    def __init__(self, under: Callable[[], int] = lambda: 0):
        self.under = under
        self.asked: queue.SimpleQueue = queue.SimpleQueue()
        self.thread: threading.Thread | None = None
        self.thread_id = 0
        self.lock = threading.Lock()
        # Frames shown and the seconds they took, for tools/measure.
        self.frames: list[tuple[float, float]] | None = None

    def ask(self, do: Callable[[Easel, float], object]) -> None:
        self.asked.put(do)
        with self.lock:
            if self.thread is None:
                self.thread_id = 0
                self.thread = threading.Thread(target=self._run, name="pen", daemon=True)
                self.thread.start()
                return
        self.wake()

    def wake(self, message: int = WM_CUE) -> None:
        """Looked at again: something it follows has moved."""
        if self.thread_id:
            ctypes.windll.user32.PostThreadMessageW(self.thread_id, message, 0, 0)

    def close(self) -> None:
        with self.lock:
            thread, self.thread = self.thread, None
        if thread is not None:
            self.wake(WM_BYE)
            thread.join(2)

    def _over(self) -> bool:
        """The thread's end, unless something was asked just now."""
        with self.lock:
            if not self.asked.empty():
                return False
            if self.thread is threading.current_thread():
                self.thread = None
            return True

    def _run(self) -> None:
        try:
            self._loop()
        except Exception:
            # A drawing that fails takes nothing with it: what is said in words stands.
            logger.warning("the pen could not draw", exc_info=True)
            with self.lock:
                self.thread = None

    def _loop(self) -> None:
        from mibo.system import win32  # noqa: PLC0415 platform
        win32.dpi_aware()
        screen = Screen()
        user32, dwmapi = screen.user32, ctypes.WinDLL("dwmapi")
        user32.PeekMessageW.argtypes = [ctypes.POINTER(w.MSG), w.HWND, ctypes.c_uint, ctypes.c_uint, ctypes.c_uint]
        user32.UpdateLayeredWindowIndirect.argtypes = [w.HWND, ctypes.POINTER(LAYERINFO)]
        user32.MsgWaitForMultipleObjects.argtypes = [w.DWORD, ctypes.c_void_p, w.BOOL, w.DWORD, w.DWORD]
        user32.DispatchMessageW.argtypes = [ctypes.POINTER(w.MSG)]
        easel, msg = Easel(screen, self.under), w.MSG()
        # The thread's message queue exists from here on, so a wake posted from now arrives.
        user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)
        self.thread_id = screen.kernel32.GetCurrentThreadId()
        follows = 0.0
        try:
            while True:
                while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                    if msg.message in (WM_BYE, WM_QUIT):
                        return
                    if msg.message != WM_CUE:
                        user32.DispatchMessageW(ctypes.byref(msg))
                now = time.perf_counter()
                with contextlib.suppress(queue.Empty):
                    while True:
                        easel.board.still = not screen.animated()
                        self.asked.get_nowait()(easel, now)
                if easel.tick(now):
                    follows = now + FOLLOWS_S
                if self.frames is not None:
                    self.frames.append((now, time.perf_counter() - now))
                if easel.board.empty(now) and self._over():
                    return
                wakes = easel.board.wakes(now)
                if now < follows or (wakes is not None and wakes <= now):
                    # Until the screen has taken this moment.
                    if dwmapi.DwmFlush() or time.perf_counter() - now < 0.002:
                        time.sleep(1 / 60)
                else:
                    wait = 0xFFFFFFFF if wakes is None else max(1, round((wakes - now) * 1000))
                    # QS_ALLINPUT, so also the wake posted to this thread.
                    user32.MsgWaitForMultipleObjects(0, None, False, wait, 0x04FF)
        finally:
            easel.close()
