"""The pill at the top of the screen on Windows (static/welcome/pill.js), all that shows of the character while it works in
another program or a page: a few words of the task and Stop; pressed, a line to type to it in; its answers and questions in a
bubble under it. The person's keys (summon.py) bring the same line up over any program, to ask for something.

A page of its own in a see-through window over all others, always as large as it may grow, that takes the pointer only
where the page draws something (`shape`). While the character works on the screen the app's own window waits in the taskbar
and the desktop pet is put away (`make_room`); both come back when the turn is over, the window behind the one the person
is in (`over`)."""
from __future__ import annotations

import ctypes
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from ctypes import wintypes

from mibo.store import appfiles
from mibo.system import heldkeys, quiet, win32
from mibo.text import i18n
from mibo.window import native, petchat, winforms
from mibo.window.native import GWL_EXSTYLE, HWND_NOTOPMOST, HWND_TOPMOST, NO_FOCUS, SW_HIDE, SW_SHOWNOACTIVATE

user32 = win32.user32

# The window in CSS px, the pill in the middle of it, TOP below its upper edge (pill.css); and the pill's own height, and its
# width at work until the page has told it (`shape`).
SIZE = (480, 520)
TOP, HIGH, WIDE = 16, 36, 220
# How far it stands from what is over or under it and from the sides of the screen, CSS px.
GAP, SIDE = 8, 8
# Room this high over a window holds it on the desktop, off the window.
OVER = 52
# A window's own title bar, below which the page or the document begins where the window does not tell; and a browser's with
# its tabs and address, for one that has no window of its own for the page.
TITLE, TABS = 32, 84
# The desktop and the taskbar: with one of them in front, the pill stands by the window that shows on the screen.
SHELL = frozenset({"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"})
# app.json: where the person put it, its middle and its upper edge as parts of the screen, and whether its mark is hidden.
KEPT_PLACE, KEPT_MARK = "pill_place", "pill_mark"
# The mouse went this far with the button down, px: they moved the pill, and did not press it (pill.js MOVED).
MOVED = 4
DRAG_STEP_S = 0.008
# How long Windows takes to hand the front on once the app's window has gone to the taskbar [own choice].
GOES_S = 0.3
# How often a window is asked anew where its page begins.
LOOKS_S = 1.0
_WS_EX_TOPMOST = 0x8
_SWP_ASYNC, _SWP_PLACE_ONLY = 0x4000, 0x0001 | 0x0002
_RGN_OR = 2


def spot(area: tuple, window: tuple, below: int, scale: float, put: tuple | None = None, off: tuple | None = None,
         reach: tuple = (0, 0, 0)) -> tuple[int, int]:
    """The middle and the upper edge of the pill on the screen, device px: where the person `put` it in the work area `area`;
    else at the middle, over `window` where the desktop has room there, or under the edge `below` its tabs and tools end at.
    `off`: a point nothing of it may lie over, beside which it goes; `reach`: how far it and its bubble go from there now,
    to either side, up and down."""
    left, top, right, bottom = area

    def px(size: float) -> int:
        return round(size * scale)
    wide, up, down = max(reach[0], px(WIDE / 2)), reach[1], max(reach[2], px(HIGH))
    if put:
        x, y = left + round(put[0] * (right - left)), top + round(put[1] * (bottom - top))
    else:
        x, y = (left + right) // 2, window[1] - px(GAP + HIGH) if window[1] - top >= px(OVER) else below + px(GAP)
    y = min(max(y, top + px(SIDE)), bottom - px(SIDE + HIGH))
    x = min(max(x, left + px(SIDE) + wide), right - px(SIDE) - wide)
    if off and abs(off[0] - x) <= wide and y - up <= off[1] < y + down:
        places = sorted((off[0] - px(SIDE) - wide, off[0] + px(SIDE) + wide), key=lambda at: abs(at - x))
        x = next((at for at in places if at - wide >= left and at + wide <= right), x)
    return x, y


def content_top(hwnd: int, browser: bool) -> int:
    """Where the page or the document of a window begins, below its tabs and tools: the top of the largest window in it,
    as Chromium's page and most programs' document are one."""
    left, top, right, bottom = win32.rect(hwnd)
    scale, most = win32.scale_of(hwnd), 0.5 * (right - left) * (bottom - top)
    least = top + round((TABS if browser else TITLE) * scale)
    inner = [box for box in map(win32.rect, filter(win32.on_desktop, win32.child_windows(hwnd)))
             if (box[2] - box[0]) * (box[3] - box[1]) >= most]
    found = max((box[1] for box in inner), default=top)
    # One from the window's own title on is no document: what the program draws all of itself on, which a browser has alone
    # while its page has no window yet.
    return found if found > top + round(TITLE * scale) else least


class _Api:
    """What the pill's page may ask of its window."""

    def __init__(self, pill: Pill):
        self._pill = pill

    def away(self, came: int) -> None:
        self._pill.away(back=True, came=came)

    def full(self, place: dict) -> None:
        """The whole app window: {"goto"}, with the words typed so far as {"draft", "pasted"}."""
        self._pill.full(place if isinstance(place, dict) else {})

    def shape(self, parts: list, ratio: float) -> None:
        self._pill.shape(parts, ratio)

    def drag(self) -> None:
        self._pill.drag()

    def middle(self) -> None:
        self._pill.put()

    def mark(self, on: bool) -> None:
        self._pill.mark(bool(on))

    def stop(self) -> None:
        run = self._pill.run
        if run is not None:
            run.stop("stopped", "the person pressed Stop")

    def go(self) -> None:
        run = self._pill.run
        if run is not None:
            run.go()

    def speak(self, text: str) -> None:
        speak(self._pill.hwnd, str(text))

    def back(self) -> None:
        """What was typed is sent, or put aside: the program before it has the keys again."""
        self._pill.give_back()


class Pill(petchat.Compact):
    path, size = "/pill", SIZE

    def __init__(self, owner):
        super().__init__(owner)
        # The run under way (desk/strip.Strip), and the chat its task was asked in.
        self.run = None
        self.chat = ""
        # The run as the page draws it, and how often that was told.
        self.state: dict = {}
        self.told = 0
        # What of the window takes the pointer, device px from its corner (`shape`), and where the window was put.
        self.parts: list[tuple[int, int, int, int]] = []
        self.at = (0, 0)
        # How far it and its bubble go from its middle and its upper edge (`spot`), and whether the bubble stands over it.
        self.reach = (0, 0, 0)
        self.low = False
        # The window it stood by as a run began that has none yet: it stays there, and Stop under a hand on its way to it.
        self.by = 0
        # How often it came up: the page's word that it went counts for the time it was told last alone (`away`).
        self.came = 0
        self._pressing = threading.Lock()
        self.dragging = self.coming = False
        # The page of a window begins so far down (`content_top`): the window, where it stands and when it was asked.
        self._top: tuple = ()
        # Room was made for the run under way, for any since the last turn was over, and the app's window went to the taskbar
        # for it (make_room): one move at a time, in order.
        self.made_room = self.aside = self.put_by = False
        self._moves = ThreadPoolExecutor(1, thread_name_prefix="mibo-room")
        kept = appfiles.app_settings(owner.storage.parent)
        self.place = kept.get(KEPT_PLACE)
        self.marked = kept.get(KEPT_MARK) is not False

    # --- its window

    def _api(self) -> _Api:
        return _Api(self)

    def _key(self) -> str:
        return self.owner.pill_key

    def _looks(self) -> dict:
        return {"transparent": True, "shadow": False}

    def _dress(self, form) -> None:
        """Nothing in it but the page, as the pet's window (pet._place_pet)."""
        from System.Drawing import Color  # noqa: PLC0415 platform
        form.BackColor = Color.Black
        dwmapi = ctypes.WinDLL("dwmapi")
        dwmapi.DwmExtendFrameIntoClientArea.argtypes = [wintypes.HWND, ctypes.c_void_p]
        dwmapi.DwmExtendFrameIntoClientArea(self.hwnd, ctypes.byref((ctypes.c_int * 4)(-1, -1, -1, -1)))

    def keep(self, **changes) -> None:
        appfiles.save_app_settings(self.owner.storage.parent, **changes)

    def mark(self, on: bool) -> None:
        self.marked = on
        self.keep(**{KEPT_MARK: on})

    def _tell(self, call: str) -> None:
        if self.window is not None:
            self.owner._tell(self.window, f"window.paPill && paPill.{call}")

    def shape(self, parts: list, ratio: float) -> None:
        """What the page draws now, [left, top, width, height, corner] CSS px each: the window takes the pointer and shows
        anything there alone."""
        boxes = [(round(x * ratio), round(y * ratio), round((x + w) * ratio), round((y + h) * ratio), round(2 * r * ratio))
                 for x, y, w, h, r in parts]
        mouse = self._mouse()
        beside = not self.covers(*mouse)
        self.parts = [box[:4] for box in boxes]
        if beside and self.run is not None and self._over(self.parts[1:], *mouse):
            # A question unfolds beside what they point at in their own program.
            self.run.point = mouse
        middle, high, foot = round(SIZE[0] / 2 * ratio), round(HIGH * ratio), round(SIZE[1] * ratio)
        edge = foot - round(TOP * ratio) - high if self.low else round(TOP * ratio)
        self.reach = (max(max(middle - a, c - middle) for a, _, c, _ in self.parts), edge - min(b for _, b, _, _ in self.parts),
                      max(d for _, _, _, d in self.parts) - edge) if boxes else (0, 0, 0)

        def cut() -> None:
            gdi32 = ctypes.WinDLL("gdi32")
            gdi32.CreateRectRgn.restype = gdi32.CreateRoundRectRgn.restype = wintypes.HANDLE
            gdi32.CombineRgn.argtypes = [wintypes.HANDLE, wintypes.HANDLE, wintypes.HANDLE, ctypes.c_int]
            gdi32.DeleteObject.argtypes = [wintypes.HANDLE]
            region = gdi32.CreateRectRgn(0, 0, 0, 0)
            for box in boxes:
                more = gdi32.CreateRoundRectRgn(*box[:4], box[4], box[4])
                gdi32.CombineRgn(region, region, more, _RGN_OR)
                gdi32.DeleteObject(more)
            # The system owns the region from here on.
            user32.SetWindowRgn(self.hwnd, region, True)
            if self.out:
                self.settle()
        self.owner._on_ui(cut)

    def covers(self, x: int, y: int) -> bool:
        """Whether the pill lies over a point of the screen."""
        return self._over(self.parts, x, y)

    def _over(self, parts: list, x: int, y: int) -> bool:
        left, top = self.at
        return self.out and any(a <= x - left < c and b <= y - top < d for a, b, c, d in parts)

    def box(self) -> tuple[int, int, int, int] | None:
        """The pill itself on the screen, (x, y, width, height), without what hangs under it; None while it is not out."""
        if not self.out or not self.parts:
            return None
        (left, top), (a, b, c, d) = self.at, self.parts[0]
        return left + a, top + b, c - a, d - b

    def settle(self, flags: int = 0) -> None:
        """The window where the pill belongs, for the run's window or the one it came up over; nothing while it is dragged or
        there already."""
        if self.dragging:
            return
        by = self.by if self.by and win32.alive(self.by) and not win32.minimized(self.by) else 0
        hwnd, off = (by or self.run.hwnd or self._shown_window(), self.run.point) if self.run is not None else (self._shown_window(), None)
        window = win32.rect(hwnd) if hwnd and win32.alive(hwnd) else self._screen()
        area = native.work_area(user32, window)
        scale = native.monitor(user32, window)[1] * self.text
        x, y = spot(area, window, self._below(hwnd, window), scale, self.place, off, self.reach)
        low = y + round(HIGH / 2 * scale) > (area[1] + area[3]) // 2
        if low != self.low:
            self.low = low
            self._tell(f"low({json.dumps(low)})")
        goes = (x - round(SIZE[0] / 2 * scale), y - round((SIZE[1] - TOP - HIGH if low else TOP) * scale))
        size = tuple(round(side * scale) for side in SIZE)
        box = win32.rect(self.hwnd)
        if (*goes, *size) == (box[0], box[1], box[2] - box[0], box[3] - box[1]) and not self._hidden():
            return
        self.at = goes
        # Twice: moved onto a monitor of another scale, Windows may size it for the old one first.
        for _ in range(2):
            user32.SetWindowPos(self.hwnd, wintypes.HWND(HWND_TOPMOST), *goes, *size, NO_FOCUS | flags)

    def _hidden(self) -> bool:
        """Whether its question lies under another window that is over all others too, as what a browser unfolds is."""
        box = self.box() if self.run is not None and self.run.waiting else None
        return box is not None and win32.window_at(box[0] + box[2] // 2, box[1] + box[3] // 2) != self.hwnd

    def _below(self, hwnd: int, window: tuple) -> int:
        """`content_top` of a window, kept while it stands where it was, for LOOKS_S."""
        now = time.monotonic()
        if not self._top or self._top[:2] != (hwnd, window) or now - self._top[2] > LOOKS_S:
            known = hwnd and win32.alive(hwnd)
            browser = known and win32.exe_of(win32.pid_of(hwnd)).rpartition("\\")[2].lower() in quiet.BROWSERS
            self._top = (hwnd, window, now, content_top(hwnd, browser) if known else window[1])
        return self._top[3]

    def came_over(self) -> int:
        """The person's window their keys brought it up over; 0 where they did not."""
        return self._shown_window() if self.summoned and _theirs(self.front) else 0

    def _shown_window(self) -> int:
        """The window it came up over; for the desktop or the taskbar the one at the top middle of the screen, 0 for none."""
        if win32.class_of(self.front) not in SHELL:
            return self.front
        left, top, right, _ = self._screen()
        middle, high = (left + right) // 2, top + TITLE

        def there(box: tuple) -> bool:
            return box[0] <= middle < box[2] and box[1] <= high < box[3]
        return next((one for one in win32.top_windows() if one != self.hwnd and win32.on_desktop(one)
                     and win32.class_of(one) not in SHELL and there(win32.rect(one))), 0)

    @staticmethod
    def _next() -> int:
        """The person's window that lies over their others, 0 for none."""
        return next((one for one in win32.top_windows() if _theirs(one) and win32.on_desktop(one) and win32.class_of(one) not in SHELL
                     and win32.title_of(one)), 0)

    def _screen(self) -> tuple[int, int, int, int]:
        """The screen the mouse is on, as a window that fills it."""
        x, y = self._mouse()
        return native.work_area(user32, (x, y, x + 1, y + 1))

    @staticmethod
    def _mouse() -> tuple[int, int]:
        at = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(at))
        return at.x, at.y

    # --- opened by the person's keys

    def press(self, front: int) -> None:
        """The person's keys: the line to type in, over the window `front`; pressed again in it, it goes, or at work lets the
        program before it have the keys. Pressed again while it is still coming they mean no more than once."""
        if not self._pressing.acquire(blocking=False):
            return
        try:
            self.came += 1
            if front != self.hwnd or not self.out:
                self.front = front
                self.summoned = True
                self._come(keys=True)
                # A page at rest hears it once it is awake.
                self._tell(f"open({json.dumps(self._how())})")
            elif self.run is None:
                self._tell(f"press({json.dumps(self._how())})")
            else:
                self.give_back()
        finally:
            self._pressing.release()

    def _how(self) -> dict:
        """What its page is told each time beside what it is to do."""
        return {"mark": self.marked, "low": self.low, "came": self.came, "lang": i18n.step_lang(self.owner.storage.parents[2])}

    def show(self, front: int | None = None) -> None:
        self.press(front or 0)

    def _come(self, keys: bool) -> None:
        """On the screen, over the others; with the keyboard only when the person asked for it."""
        with self._lock:
            if self.window is None:
                self._make()
            form, was, self.out = self.window.native, self.out, True
            self.text = native.text_size()

            def appear() -> None:
                if not was:
                    winforms.wake(form.browser.webview)
                    self.settle()
                    self._off_their_mouse()
                    user32.ShowWindow(self.hwnd, SW_SHOWNOACTIVATE)
                if keys:
                    form.Activate()
                    user32.SetForegroundWindow(self.hwnd)
                    form.browser.webview.Focus()
            self.owner._on_ui(appear)
            self.coming = False

    def _off_their_mouse(self) -> None:
        """Coming up by itself it does not lie over what they point at."""
        scale = (win32.rect(self.hwnd)[2] - win32.rect(self.hwnd)[0]) / SIZE[0]
        top = SIZE[1] - TOP - HIGH if self.low else TOP
        # Its page has drawn nothing yet.
        self.parts = [tuple(round(side * scale) for side in ((SIZE[0] - WIDE) / 2, top, (SIZE[0] + WIDE) / 2, top + HIGH))]
        if self.run is not None and self.covers(*(mouse := self._mouse())):
            self.run.point = mouse
            self.settle()

    def lost(self) -> None:
        """Another window came in front: the page goes too, unless it has something to say (pill.js)."""
        if self.out:
            self._tell("left()")

    def away(self, fade: bool = True, back: bool = False, came: int | None = None) -> None:
        with self._lock:
            if not self.out or came not in (None, self.came):
                return
            self.out = self.summoned = False
            # Before it hides, or Windows chooses who has the keys next.
            if back and win32.foreground() == self.hwnd:
                self.give_back()
            self._rest()

    def _rest(self) -> None:
        def rest() -> None:
            winforms.rest(self.window.native.browser.webview)
            user32.ShowWindow(self.hwnd, SW_HIDE)
        self.owner._on_ui(rest)

    def give_back(self) -> None:
        self.owner._on_ui(lambda: user32.SetForegroundWindow(self.front))

    def full(self, place: dict) -> None:
        goto = str(place.get("goto") or "chat")
        if self.run is None:
            self.away()
        self.owner.open_at(goto)
        if place.get("draft"):
            keep = {"seq": 0, "bottom": True, "draft": str(place["draft"])[:8000], "pasted": place.get("pasted") or []}
            self.owner._tell(self.owner._window, f"window.paCompact && paCompact.arrive({json.dumps(keep)})")

    def drag(self) -> None:
        """With the mouse until the button is up; let go somewhere else, it stays there."""
        button = native.primary_button(user32)
        box, start = win32.rect(self.hwnd), self._mouse()
        self.dragging = True
        at = start
        while user32.GetAsyncKeyState(button) & 0x8000:
            at = self._mouse()
            if max(abs(at[0] - start[0]), abs(at[1] - start[1])) >= MOVED:
                self.at = (box[0] + at[0] - start[0], box[1] + at[1] - start[1])
                user32.SetWindowPos(self.hwnd, None, *self.at, 0, 0, native.MOVE_ONLY)
            time.sleep(DRAG_STEP_S)
        self.dragging = False
        if max(abs(at[0] - start[0]), abs(at[1] - start[1])) < MOVED:
            return
        left, top, right, _ = win32.rect(self.hwnd)
        area, scale = native.work_area(user32, (*at, at[0] + 1, at[1] + 1)), (right - left) / SIZE[0]
        y = top + round((SIZE[1] - TOP - HIGH if self.low else TOP) * scale)
        self.put(((left + right) / 2 - area[0]) / (area[2] - area[0]), (y - area[1]) / (area[3] - area[1]))

    def put(self, *place: float) -> None:
        """At `place`, kept from now on; none is the middle again."""
        self.place = place or None
        self.keep(**{KEPT_PLACE: self.place})
        self.settle()

    # --- a run in another program (desk/strip.py, desk/panel.py)

    def begin(self, run) -> None:
        self.run, self.state, self.made_room = run, {}, False
        self.by = self._shown_window() if self.out and not run.hwnd else 0
        if not self.out:
            self.front = run.hwnd

    def follow(self, run, wait: bool = False) -> None:
        """The run as it stands now, each time the run looks: the pill shown, by the window, off its next point. Never waits
        for the page or the window's own thread unless `wait`."""
        if self.run is not run or (not run.hwnd and not self.out):
            # Asked in the chat, its Stop is in sight there until a window opens.
            return
        if comes := not self.out and not self.coming:
            self.coming, self.state = True, {}
            self.came += 1
        front = win32.foreground()
        self._say({**run.state(), "chat": self.chat, "home": front == self.owner._main_hwnd})
        if _theirs(front):
            self.front = front
        if comes:
            threading.Thread(target=self._come, args=(False,), name="mibo-pill", daemon=True).start()
        elif self.out:
            self.settle(0 if wait else _SWP_ASYNC)
        if run.waiting and self.put_by:
            self._moves.submit(self._return)

    def _say(self, state: dict) -> None:
        if state == self.state:
            return
        self.state = state
        # Told on a thread each (_tell): the page keeps the newest.
        self.told += 1
        self._tell(f"at({json.dumps({**state, **self._how(), 'n': self.told}, ensure_ascii=False)})")

    def leave(self, run) -> None:
        if self.run is run:
            self.run = None

    def wiped(self, run) -> None:
        """What `run` drew is off the screen, and the pill with it."""
        self.leave(run)
        if self.state:
            self._say({**self.state, "on": "over", "status": "wiped"})
            self.state = {}

    def ended(self, status: str, note: str) -> None:
        """The task is over and its turn goes on: the character writes its reply, or goes to another program."""
        if self.out and self.state:
            self._say({"on": "turn", "status": status, "note": note, "chat": self.chat})

    def over(self) -> None:
        """The turn is over: how it went stands on the pill a while, and the app's window and the pet are back."""
        if self.state:
            self._say({**self.state, "on": "over"})
            self.state = {}
        if self.aside:
            self.aside = False
            self._moves.submit(self._return)
            self._moves.submit(self.owner.pet_back)

    def _writes(self) -> bool:
        """Whether there are words of theirs in its line, not sent yet."""
        return bool(self.window.evaluate_js("document.getElementById('input').value"))

    def make_room(self) -> None:
        """The app's own window to the taskbar and the pet off the desktop, off the caller's thread. Once a run: a window the
        person brings back stays."""
        if self.made_room:
            return
        self.made_room = self.aside = True
        front = self.front

        def go() -> None:
            was = win32.foreground()
            writes = was == self.hwnd and self._writes()
            if writes:
                # They are typing on it, and the window behind the app's would have the keys for a moment as that goes.
                with heldkeys.Held(lambda hwnd: hwnd != self.hwnd):
                    self.put_by = self.owner.pet_by() or self.put_by
                    time.sleep(GOES_S)
            else:
                self.put_by = self.owner.pet_by() or self.put_by
            # Brought up over the app's own window, which is put away now: whoever is next has the keys after it.
            self.front = front if _theirs(front) else self._next()
            if not writes and (not _theirs(was) or not _theirs(win32.foreground())):
                # From the app's window Windows hands the keys on later, and at times to the bare desktop or to any window that
                # stood behind it, which `follow` would take for the one they are in.
                self.give_back()
        self._moves.submit(go)

    def _return(self) -> None:
        """The app's window back, behind the one the person is in, where the work put it away."""
        if self.put_by:
            self.put_by = False
            front = win32.root_owner(win32.foreground())
            self.owner.come_behind(front if _theirs(front) else self.front)


def _theirs(hwnd: int) -> bool:
    """Whether a window is the person's: another program's, none of the app's own, the pet's least of all, which brings the
    app's window up with it."""
    return bool(hwnd) and win32.pid_of(hwnd) != os.getpid()


def behind(hwnd: int, front: int) -> None:
    """On the window's thread: `hwnd` out of the taskbar, just behind `front`, which keeps the keys."""
    user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
    # Behind one that is over all others it would be one itself.
    over = user32.GetWindowLongW(front, GWL_EXSTYLE) & _WS_EX_TOPMOST if front else 0
    user32.SetWindowPos(hwnd, wintypes.HWND(HWND_NOTOPMOST if over or not front else front), 0, 0, 0, 0,
                        _SWP_PLACE_ONLY | NO_FOCUS)


def speak(hwnd: int, text: str) -> None:
    """A screen reader says `text`, though the window has not the focus: a UI Automation notification, the newest in place of
    one not yet said."""
    core, strings = ctypes.WinDLL("uiautomationcore"), ctypes.WinDLL("oleaut32")
    strings.SysAllocString.restype = ctypes.c_void_p
    strings.SysFreeString.argtypes = [ctypes.c_void_p]
    provider = ctypes.c_void_p()
    core.UiaHostProviderFromHwnd(wintypes.HWND(hwnd), ctypes.byref(provider))
    words = [ctypes.c_void_p(strings.SysAllocString(one)) for one in (text, "mibo.pill")]
    # NotificationKind_Other, NotificationProcessing_ImportantMostRecent.
    core.UiaRaiseNotificationEvent(provider, 4, 1, *words)
    for one in words:
        strings.SysFreeString(one)
    # IUnknown::Release, the third entry of its table.
    table = ctypes.cast(provider, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(table[2])(provider)


def of(owner) -> Pill:
    """The app window's bar, made the first time it is asked for."""
    if owner._pill is None:
        owner._pill = Pill(owner)
    return owner._pill
