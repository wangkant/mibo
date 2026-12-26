"""No letter of the person's lost while a window of Mibo's work has the front for a moment: their keys that would land
there are kept, the front goes back to where they were typing, and the keys follow it there in their order. A browser that
has just started comes to the front some seconds after its window is there, so the watch over it can last on (`stay`).

A browser puts its window in front for a new tab, a new window or a file dialog, and what only real keys can fill needs
the front for some tenths of a second. The keys Mibo sends carry win32.MARK and pass; so do Esc and Ctrl+Alt+M, which
stop it."""
from __future__ import annotations

import ctypes
import ctypes.wintypes as w
import threading
import time
from collections.abc import Callable

from mibo.system import win32
from mibo.system.win32 import HOOKPROC, KBDLLHOOKSTRUCT, MSLLHOOKSTRUCT

user32, kernel32 = win32.user32, win32.kernel32

WH_KEYBOARD_LL, WH_MOUSE_LL, WM_QUIT, WM_KEYUP, WM_SYSKEYUP = 13, 14, 0x0012, 0x0101, 0x0105
# WM_LBUTTONDOWN, WM_RBUTTONDOWN, WM_MBUTTONDOWN
DOWNS = (0x0201, 0x0204, 0x0207)
LLKHF_EXTENDED, LLKHF_ALTDOWN = 0x01, 0x20
# On a key given back, so that it is not kept a second time.
GIVEN = 0x4D69626B
VK_TAB, VK_ESCAPE, VK_CONTROL, VK_MENU, VK_PACKET = 0x09, 0x1B, 0x11, 0x12, 0xE7
ALTS, WINS = (0x12, 0xA4, 0xA5), (0x5B, 0x5C)
# How often the front is looked at, and how short a time ago a click, Alt+Tab or a Windows key brought up the window that has it now
# [own choice].
LOOKS_S, BROUGHT_S = 0.01, 2.5
# How long a window given the front back takes to have the keys where they were in it [own choice].
SETTLES_S = 0.06
# How long the front is tried to be given back, or waited for [own choice].
BACK_S = 0.6

# The watch that lasts on after its context (`Held.stay`), one at a time.
_lasting: Held | None = None


def over() -> None:
    """The watch that lasts on ends: another begins, or its window is to be in front."""
    global _lasting
    held, _lasting = _lasting, None
    if held is not None:
        held.close()


class Held:
    """A context: while it is open `takes(front window)` says whether keys going there are kept. The front they had is
    put back as soon as another of `takes` has it, and what was kept sent on then, unless `keep` is on (real input is under way
    there)."""

    def __init__(self, takes: Callable[[int], bool], keep: bool = False):
        self.takes, self.keep = takes, keep
        self.front = win32.foreground()
        self.keys: list[tuple[int, int, int]] = []
        # An act is under way that the window needs the front for if it took it: it is given back for a key of theirs alone.
        self.patient = False
        # Kept keys are on their way: what is pressed now goes after them.
        self.sending = False
        # When they last clicked on another window or went to one by the keys, and whether Alt+Tab is under way.
        self.brought, self.switching = 0.0, False
        # Until when it lasts on, 0 while its context is open; whether it is over; and the one that lasted as it began, which goes
        # on after it.
        self.until, self.ended = 0.0, threading.Event()
        self.lasted: Held | None = None
        self._up = threading.Event()
        self._thread = threading.Thread(target=self._run, name="held-keys", daemon=True)
        self._watch = threading.Thread(target=self._looks, name="held-front", daemon=True)
        self._ident = 0

    def __enter__(self) -> Held:
        self.lasted = _lasting
        over()
        self._thread.start()
        self._up.wait(2)
        self._watch.start()
        return self

    def __exit__(self, *exc) -> None:
        if not self.until:
            self.close()

    def stay(self, seconds: float) -> None:
        """It lasts on after its context, for so long or until the person themselves brings the window in front; the one that lasted
        before it goes on in it."""
        global _lasting
        before, self.lasted = self.lasted, None
        if before is not None and before.until > time.monotonic():
            mine = self.takes
            self.takes = lambda hwnd: mine(hwnd) or before.takes(hwnd)
        self.until, _lasting = time.monotonic() + seconds, self

    def close(self) -> None:
        if self.ended.is_set():
            return
        self.ended.set()
        self._watch.join(2)
        self.keep = False
        self.back()
        if self.keys:
            time.sleep(SETTLES_S)
            end = time.monotonic() + BACK_S
            while not win32.foreground() and time.monotonic() < end:
                # Sent while nobody has the front they would be lost after all.
                time.sleep(LOOKS_S)
        while self.keys:
            self._on()
            time.sleep(LOOKS_S)
        user32.PostThreadMessageW(self._ident, WM_QUIT, 0, 0)
        self._thread.join(2)
        _send_on(self.keys)
        rest = self.lasted.until - time.monotonic() if self.lasted is not None else 0
        if rest > 0 and not self.lasted.takes(win32.foreground()):
            with Held(self.lasted.takes) as again:
                again.stay(rest)

    def _looks(self) -> None:
        """The front given back whenever a window of Mibo's work takes it, and the keys kept since sent after it."""
        away = 0.0
        while not self.ended.wait(LOOKS_S):
            now = time.monotonic()
            if self.keep:
                continue
            front = win32.foreground()
            taken = self.takes(front)
            if self.until and (now > self.until or not self._there() or (taken and self._theirs())):
                # Theirs now, or its time is over: the front stays where it is.
                self.until, self.front = now, 0
                threading.Thread(target=self.close, daemon=True).start()
                return
            if taken and self._theirs():
                continue
            if taken or not front:
                away = now
                if taken and (self.keys or not self.patient):
                    self.back()
            elif self.keys and now - away >= SETTLES_S:
                self._on()

    def _on(self) -> None:
        """What was kept sent on to the window in front; everything pressed meanwhile is kept, so no letter overtakes another."""
        self.sending = True
        keys, self.keys = self.keys, []
        _send_on(keys)
        self.sending = False

    def back(self) -> None:
        """The front given back to the window they were in."""
        end = time.monotonic() + BACK_S
        while self._there() and self.takes(win32.foreground()) and time.monotonic() < end:
            win32.give_back(self.front)
            if self.takes(win32.foreground()):
                # Windows lets the program change the front whose input came last, and at times no other. No key: a page may answer any.
                win32.mouse_nowhere()
                win32.give_back(self.front)
            time.sleep(0.01)

    def _there(self) -> bool:
        """Whether the window that had the front is still one to give it to, and not in the taskbar."""
        return bool(self.front) and win32.alive(self.front) and not win32.minimized(self.front)

    def _run(self) -> None:
        self._ident = kernel32.GetCurrentThreadId()
        procs = [(WH_KEYBOARD_LL, HOOKPROC(self._on_key)), (WH_MOUSE_LL, HOOKPROC(self._on_mouse))]
        hooks = [user32.SetWindowsHookExW(kind, proc, kernel32.GetModuleHandleW(None), 0) for kind, proc in procs]
        self._up.set()
        msg = w.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            pass
        for hook in hooks:
            user32.UnhookWindowsHookEx(hook)

    def _on_key(self, code, wparam, lparam):
        if code == 0:
            k = KBDLLHOOKSTRUCT.from_address(lparam)
            if k.dwExtraInfo not in (win32.MARK, GIVEN):
                self._goes(k.vkCode, bool(k.flags & LLKHF_ALTDOWN))
            stops = k.vkCode == VK_ESCAPE or (user32.GetAsyncKeyState(VK_CONTROL) & 0x8000 and user32.GetAsyncKeyState(VK_MENU) & 0x8000)
            if k.dwExtraInfo not in (win32.MARK, GIVEN) and not stops and (
                    self.keep or self.keys or self.sending or self._astray(win32.foreground())):
                up = win32.KEYUP if wparam in (WM_KEYUP, WM_SYSKEYUP) else 0
                self.keys.append((k.vkCode, k.scanCode, up | (win32.EXTENDED if k.flags & LLKHF_EXTENDED else 0)))
                return 1
        return user32.CallNextHookEx(None, code, wparam, lparam)

    def _astray(self, front: int) -> bool:
        """Whether a key would land in a window of Mibo's work, or in none: as one gives the front to another nobody has it."""
        return not front or (self.takes(front) and not self._theirs())

    def _theirs(self) -> bool:
        """Whether they brought up the window that has the front now."""
        return time.monotonic() - self.brought < BROUGHT_S

    def _goes(self, key: int, alt: bool) -> None:
        """A key of theirs that goes to another window; Alt in another chord, such as the pill's own, does not."""
        ends = self.switching and key in ALTS
        self.switching = (self.switching or (key == VK_TAB and alt)) and not ends
        if self.switching or ends or key in WINS:
            self.brought = time.monotonic()

    def _on_mouse(self, code, wparam, lparam):
        if code == 0 and wparam in DOWNS:
            m = MSLLHOOKSTRUCT.from_address(lparam)
            if m.dwExtraInfo != win32.MARK:
                self.brought = time.monotonic() if win32.window_at(m.pt.x, m.pt.y) != self.front else 0.0
        return user32.CallNextHookEx(None, code, wparam, lparam)


def _send_on(keys: list[tuple[int, int, int]]) -> None:
    """Kept keys given to the window in front, as the person's own."""
    if keys:
        inputs = (win32.INPUT * len(keys))(*(win32.INPUT(type=1, u=win32._INPUTUNION(ki=win32.KEYBDINPUT(
            wVk=0 if vk == VK_PACKET else vk, wScan=scan, dwFlags=flags | (win32.UNICODE if vk == VK_PACKET else 0),
            dwExtraInfo=GIVEN))) for vk, scan, flags in keys))
        user32.SendInput(len(keys), inputs, ctypes.sizeof(win32.INPUT))
