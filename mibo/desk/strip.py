"""The person's hand on a run in another program: Stop, Esc and Ctrl+Alt+M, and the pause while they use the window
themselves. What it says and what may be typed to it stand on the pill at the top of the screen (window/pill.py), which
follows the window by this.

Win32 on a thread with its own message loop, which the low-level input hooks need. Input this layer sends carries
win32.MARK, so only the person's own keys, clicks and moves count."""
from __future__ import annotations

import ctypes
import ctypes.wintypes as w
import os
import threading
import time

from mibo.system import win32
from mibo.system.win32 import HOOKPROC, KBDLLHOOKSTRUCT, MSLLHOOKSTRUCT

user32, kernel32 = win32.user32, win32.kernel32

# Why a run is paused: the person kept using the computer while real input waited; they moved the mouse over the window, or
# turned its wheel; or they typed or clicked in it, which may have changed something.
BUSY = "the person kept using the computer"
MOVED = "the person moved the mouse over the window"
TYPED = "the person typed in the window"
CLICKED = "the person used the mouse in the window"
CLOSED = "the window closed"
# A part of the task handed to the person (pagehands hand_over): on Continue, or once the page moved on (Operator's takeover).
YOURS = "it is the person's turn in the window"
# After these it goes on by itself, once they have been still for RESTS_S (the owner's); after the others on Continue.
BY_ITSELF = (BUSY, MOVED)
RESTS_S = 3.0
# [own choice] Work over sooner than this shows no pill and leaves the app's own window where it is, so nothing flickers;
# what waits on the person shows at once.
SHOWS_AFTER_S = 0.8
# [own choice] The app's window is not put away under someone who typed or clicked in it this short a time ago.
WRITES_S = 3.0
# Two presses of Esc within this stop the run from any program; in the window it works in one does.
TWICE_S = 1.0
# [own choice] The mouse has moved over the window once it went this far, px: a knock on the desk has not.
MOVE_PX = 8
TICK_MS = 100
WM_BYE = 0x0400 + 2
LLKHF_INJECTED, LLMHF_INJECTED = 0x10, 0x01
WM_TIMER = 0x0113
WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP = 0x0100, 0x0101, 0x0104, 0x0105
WM_MOUSEMOVE, WM_LBUTTONDOWN, WM_RBUTTONDOWN, WM_MBUTTONDOWN, WM_MOUSEWHEEL, WM_MOUSEHWHEEL = (
    0x0200, 0x0201, 0x0204, 0x0207, 0x020A, 0x020E)
VK_ESCAPE, VK_M, VK_RETURN = 0x1B, 0x4D, 0x0D
MODIFIERS = {0x10, 0x11, 0x12, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0x5B, 0x5C, 0x14, 0x90}


class GUITHREADINFO(ctypes.Structure):
    _fields_ = [("cbSize", w.DWORD), ("flags", w.DWORD), *((name, w.HWND) for name in (
        "hwndActive", "hwndFocus", "hwndCapture", "hwndMenuOwner", "hwndMoveSize", "hwndCaret")), ("rcCaret", w.RECT)]


user32.GetGUIThreadInfo.argtypes = [w.DWORD, ctypes.POINTER(GUITHREADINFO)]


def caret() -> tuple[int, int] | None:
    """Where the text cursor of the window in front is, for a program that has the system's own."""
    info = GUITHREADINFO(cbSize=ctypes.sizeof(GUITHREADINFO))
    if not user32.GetGUIThreadInfo(0, ctypes.byref(info)) or not info.hwndCaret:
        return None
    at = w.POINT(info.rcCaret.left, (info.rcCaret.top + info.rcCaret.bottom) // 2)
    user32.ClientToScreen(info.hwndCaret, ctypes.byref(at))
    return at.x, at.y


class Strip:
    """The run of a task in the window `hwnd`, 0 while that is still to open, shown on `pill` (window/pill.Pill). `windows()` gives the
    program's windows that belong with the target; `asks()` whether a question of the task waits, `on()` whether the turn it is for goes on. `halted` is "" while it
    may go on, else "stopped" or "paused". `writes()`: whether they have words in the app's box and are in its window."""

    # Called once the run is halted: the pointer of the character's hand goes at once (cues).
    on_halt = staticmethod(lambda: None)

    def __init__(self, hwnd: int, pill, *, windows=None, on_halt=None, asks=lambda: False, on=lambda: True, writes=lambda: False):
        if on_halt is not None:
            self.on_halt = on_halt
        self.pill, self.asks, self.on, self.writes = pill, asks, on, writes
        # The windows they typed or clicked in since it began, of any program.
        self.touched: set[int] = set()
        self.halted = self.why = self.doing = ""
        # Why the pause let go last stood.
        self.went_for = ""
        # What was said to the person last, and which one it is (`say`).
        self.reply = (0, "")
        self.use(hwnd, windows or (lambda: [hwnd]))
        # Until this moment an action of the character's own is running in the window.
        self.own_until = 0.0
        # The stop keys consumed on their way down, whose release is consumed too; Esc held, and when it was last pressed.
        self.eaten: set[int] = set()
        self.escaped, self.escape_down = 0.0, False
        # Where the mouse was over the window, and when it last moved there; when they last typed or clicked in the app's own window;
        # when they last clicked or pressed Enter in any other, which may open a page; and when they last let the run go on.
        self.mouse: tuple[int, int] | None = None
        self.moved_at = self.wrote_at = self.elsewhere_at = self.went_at = 0.0
        if win32.pid_of(win32.foreground()) == os.getpid():
            # The keys they sent the message with were the last.
            self.wrote_at = time.monotonic() - win32.idle_s()
        self.shows_at = time.monotonic() + SHOWS_AFTER_S
        self.put_away = False
        win32.wrote(None)
        self.ready = threading.Event()
        self.thread = threading.Thread(target=self._run, name="desk-strip", daemon=True)
        self.thread_id = 0
        self._keep: list = []
        pill.begin(self)
        self.thread.start()
        self.ready.wait(5)

    # --- from the working thread

    def use(self, hwnd: int, windows) -> None:
        """The program in use from now on. What the person stopped stays stopped; that the window before closed ends nothing."""
        self.hwnd, self.windows, self.handles = hwnd, windows, {hwnd} - {0}
        # The point the pill was last taken off (`clear`).
        self.point: tuple[int, int] | None = None
        if self.why == CLOSED:
            self.halted = self.why = ""

    def say(self, doing: str, reply: str = "") -> None:
        """What the character is doing now, a few words; and one line to the person, in answer to what they typed."""
        self.doing = doing or self.doing
        if reply:
            self.reply = (self.reply[0] + 1, reply)

    def stop(self, why: str = "stopped", detail: str = "") -> None:
        """Halt the run: "stopped" ends it, also a paused one; "paused" waits (BY_ITSELF)."""
        # Their own Stop after a window closed replaces CLOSED, which the next program would take back (`use`).
        if not self.halted or (self.halted == "paused" and why != "paused") or (self.why == CLOSED and why == "stopped" and detail != CLOSED):
            self.halted, self.why = why, detail
            self.on_halt()
        elif self.halted == "paused" and self.why in BY_ITSELF and detail not in BY_ITSELF:
            # The mouse first, then a click: from here on it waits for them.
            self.why = detail

    def go(self, rested: bool = False) -> None:
        """The person's Continue, or their rest after BY_ITSELF (`rested`)."""
        if not rested:
            self.went_at = time.monotonic()
        if self.halted == "paused":
            self.went_for, self.halted, self.why = self.why, "", ""

    def rested(self, hwnd: int) -> bool:
        """Whether the pause let go last was one that goes on by itself (BY_ITSELF) and the person has typed and clicked nowhere in
        `hwnd` since the run began: the step it held up was never begun, and nothing of theirs reached its window."""
        return self.went_for in BY_ITSELF and hwnd not in self.touched

    def goes_on(self) -> bool:
        """Whether they let the run go on since this was asked last, and pressed nothing in another program after that."""
        went, self.went_at = self.went_at, 0.0
        return went > self.elsewhere_at

    def busy(self) -> None:
        """The person kept using the computer while an action waited for real input."""
        self.stop("paused", BUSY)

    def yours(self, what: str) -> None:
        """`what` is theirs to do in the window now: the run waits for Continue or for the page to move on (`go`)."""
        self.doing = what or self.doing
        self.stop("paused", YOURS)

    def clear(self, x: int, y: int) -> None:
        """Move the pill off a point of the screen the character is about to work at, where it lies over it."""
        if self.pill.covers(x, y):
            self.point = (x, y)
            self.pill.follow(self, wait=True)

    def close(self) -> None:
        if self.thread_id:
            user32.PostThreadMessageW(self.thread_id, WM_BYE, 0, 0)
        self.thread.join(3)
        self.pill.leave(self)

    # --- its own thread

    def _run(self) -> None:
        win32.dpi_aware()
        self.thread_id = kernel32.GetCurrentThreadId()
        inst = kernel32.GetModuleHandleW(None)
        keys, mouse = HOOKPROC(self._on_key), HOOKPROC(self._on_mouse)
        self._keep += [keys, mouse]
        hooks = [user32.SetWindowsHookExW(13, keys, inst, 0), user32.SetWindowsHookExW(14, mouse, inst, 0)]
        user32.SetTimer(None, 0, TICK_MS, None)
        self.tick()
        self.ready.set()
        msg = w.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_BYE:
                break
            if msg.message == WM_TIMER:
                self.tick()
        for hook in hooks:
            user32.UnhookWindowsHookEx(hook)

    def tick(self) -> None:
        now = time.monotonic()
        if self.hwnd and not win32.alive(self.hwnd):
            # A page closed on their turn is theirs to close: the turn stays theirs, with its Continue and Stop (pagehands hand_over).
            if self.why != YOURS:
                self.stop("stopped", CLOSED)
            return
        # Read here, not in the watches: a low-level hook must answer at once.
        self.handles = set(self.windows())
        self.waiting = self.asks()
        if self.halted == "paused" and self.why in BY_ITSELF and self._still(now):
            self.go(rested=True)
        if now < self.shows_at and not self.waiting and self.halted != "paused":
            return
        if not self.put_away and not self.on():
            # The turn was over before the work showed: its answer stands already.
            return
        if self.hwnd and not self.put_away and now - self.wrote_at >= WRITES_S and not self.writes():
            self.put_away = True
            self.pill.make_room()
        place = caret()
        if place and self.pill.covers(*place):
            self.point = place
        self.pill.follow(self)

    def _still(self, now: float) -> bool:
        """Whether the person has rested for RESTS_S: in the window where they moved the mouse, else at all."""
        return (now - self.moved_at if self.why == MOVED else win32.idle_s()) >= RESTS_S

    def state(self) -> dict:
        """The run as the pill draws it."""
        return {"on": "work", "doing": self.doing, "halted": self.halted, "rests": self.why in BY_ITSELF, "busy": self.why == BUSY,
                "yours": self.halted == "paused" and self.why == YOURS, "reply": list(self.reply)}

    def _on_key(self, code, wparam, lparam):
        if code == 0 and wparam in (WM_KEYDOWN, WM_SYSKEYDOWN, WM_KEYUP, WM_SYSKEYUP):
            k = KBDLLHOOKSTRUCT.from_address(lparam)
            if k.dwExtraInfo != win32.MARK and self._pressed(k, wparam in (WM_KEYUP, WM_SYSKEYUP)):
                return 1
        return user32.CallNextHookEx(None, code, wparam, lparam)

    def _pressed(self, k, up: bool) -> bool:
        """The person's key; True when it is consumed. A stop key is while the run is under way (Claude Code: "the key press
        is consumed so prompt injection can't use it to dismiss dialogs"), and its repeats and release with it."""
        escape = k.vkCode == VK_ESCAPE
        held, self.escape_down = self.escape_down, escape and not up if escape else self.escape_down
        if up or k.vkCode in self.eaten:
            eaten = k.vkCode in self.eaten
            if up:
                self.eaten.discard(k.vkCode)
            return eaten
        win32.wrote(k.vkCode)
        front, now = win32.foreground(), time.monotonic()
        there = win32.top_of(front) in self.handles
        chord = k.vkCode == VK_M and user32.GetAsyncKeyState(0x11) & 0x8000 and user32.GetAsyncKeyState(0x12) & 0x8000
        twice = False
        if escape and not held:
            # On the pill Esc is the page's own (pill.js): once it leaves the box, twice it stops.
            twice, self.escaped = now - self.escaped <= TWICE_S and front != self.pill.hwnd, now
        # On their turn Esc in the window is the page's (a password manager's list closes by it); twice it still stops.
        if chord or (escape and ((there and self.why != YOURS) or twice)):
            running = self.halted in ("", "paused") or self.why == CLOSED
            self.stop("stopped", "the person pressed Esc" if escape else "the person pressed Ctrl+Alt+M")
            if running:
                self.eaten.add(k.vkCode)
            return running
        # Any other key some program injected while the character's own action runs is that action's doing (a classic menu
        # opens by simulated keys), not the person's hand, and does not pause.
        own = k.flags & LLKHF_INJECTED and now < self.own_until
        if own or escape or k.vkCode in MODIFIERS:
            return False
        self.touched.add(win32.top_of(front))
        if there:
            self.stop("paused", TYPED)
        else:
            self._used(front, k.vkCode == VK_RETURN)
        return False

    def _used(self, hwnd: int, opens: bool) -> None:
        """They typed or clicked in a window the run does not work in; `opens`: it may open something."""
        if win32.pid_of(hwnd) != os.getpid():
            self.elsewhere_at = time.monotonic() if opens else self.elsewhere_at
        elif hwnd != self.pill.hwnd:
            self.wrote_at = time.monotonic()

    def _on_mouse(self, code, wparam, lparam):
        if code == 0:
            m = MSLLHOOKSTRUCT.from_address(lparam)
            if m.dwExtraInfo != win32.MARK and not (m.flags & LLMHF_INJECTED and time.monotonic() < self.own_until):
                self._moused(wparam, m.pt.x, m.pt.y)
        return user32.CallNextHookEx(None, code, wparam, lparam)

    def _moused(self, message: int, x: int, y: int) -> None:
        """The person's mouse: over the window, where nothing of another program or the pill lies on it."""
        if message == WM_LBUTTONDOWN:
            win32.wrote(0x01)
        if message in (WM_LBUTTONDOWN, WM_RBUTTONDOWN, WM_MBUTTONDOWN, WM_MOUSEWHEEL, WM_MOUSEHWHEEL):
            at = win32.window_at(x, y)
            self.touched.add(at)
            if at not in self.handles:
                self._used(at, message not in (WM_MOUSEWHEEL, WM_MOUSEHWHEEL))
        if message == WM_MOUSEMOVE and self.mouse and max(abs(x - self.mouse[0]), abs(y - self.mouse[1])) < MOVE_PX:
            return
        if self.pill.covers(x, y) or win32.window_at(x, y) not in self.handles:
            self.mouse = None
            return
        moving = self.mouse is not None
        self.mouse = (x, y)
        if message in (WM_LBUTTONDOWN, WM_RBUTTONDOWN, WM_MBUTTONDOWN):
            self.stop("paused", CLICKED)
        elif message in (WM_MOUSEWHEEL, WM_MOUSEHWHEEL) or moving:
            self.moved_at = time.monotonic()
            self.stop("paused", MOVED)
