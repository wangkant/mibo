"""The small chat: the app's own page, open on the main conversation, in a small frameless window beside the pet's
figure; on a Mac the person's keys bring it up (macchat.py), as they do the pill on Windows (pill.py). A window of its own
because the app page refuses to be framed and the pet's window takes no focus. Hidden, never closed, so it keeps its
scroll place and an unsent draft, its page at rest meanwhile."""
from __future__ import annotations

import ctypes
import json
import sys
import threading
import time
from ctypes import wintypes
from urllib.parse import urlsplit, urlunsplit

from mibo.window import native, winforms

# Its size in CSS px, and the gap between it and the figure.
SIZE = (380, 520)
GAP = 6
# How far above the Dock it stands when a Mac's keys bring it up (px) [own choice].
EDGE = 24
# Coming out and going: frames of its fade, and how far it slides from the figure as it comes (CSS px).
STEPS = 8
STEP_S = 0.016
SLIDE = 12
LOAD_S = 20
# Made this long after the pet came up, so the start is not slower for it.
WARM_S = 6
_GWL_EXSTYLE, _WS_EX_TOOLWINDOW, _WS_EX_APPWINDOW = -20, 0x80, 0x40000
_SWP_NOACTIVATE = 0x0010
# SPI_GETCLIENTAREAANIMATION: off is what the page reads as reduced motion.
_SPI_GETCLIENTAREAANIMATION = 0x1042


def _motion() -> bool:
    on = wintypes.BOOL(True)
    ctypes.windll.user32.SystemParametersInfoW(_SPI_GETCLIENTAREAANIMATION, 0, ctypes.byref(on), 0)
    return bool(on.value)


class _Api:
    """What the compact page may ask of its window."""

    def __init__(self, chat: Compact):
        self._chat = chat

    def away(self) -> None:
        self._chat.away(back=True)

    def full(self, place: dict) -> None:
        """The whole app window at the same place: {seq, bottom, draft} or {goto}."""
        self._chat.full(place if isinstance(place, dict) else {})


class Compact:
    path, size = "/compact", SIZE

    def __init__(self, owner):
        self.owner = owner
        self.window = None
        self.hwnd = 0
        self.out = False
        # The window in front as it came out, which has the focus again when it is put away; and whether the keys brought it
        # (macchat.py, pill.py).
        self.front = 0
        self.summoned = False
        self._lock = threading.Lock()
        # .NET holds no reference to its handler.
        self._lost = None

    def do(self, how: str, payload=None) -> None:
        if how == "show":
            self.show()
        elif how == "take":
            # Something to go with a message (pet.js petbox): the chat comes out with it.
            self.show()
            self._page(f"window.paCompact && paCompact.take({json.dumps(payload or {})})")
        elif how == "away":
            self.away()

    def _page(self, script: str) -> None:
        if self.window is not None:
            self.window.evaluate_js(script)

    # What of the window is its own: what its page may ask, by which key, how it is made, and dressed.

    def _api(self):
        return _Api(self)

    def _key(self) -> str:
        return self.owner.compact_key

    def _looks(self) -> dict:
        return {"shadow": True}

    def _dress(self, form) -> None:
        # DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_ROUND: Windows 11's rounded corners; nothing on Windows 10.
        ctypes.WinDLL("dwmapi").DwmSetWindowAttribute(ctypes.c_void_p(self.hwnd), 33, ctypes.byref(ctypes.c_int(2)), 4)

    def _make(self) -> None:
        import webview  # noqa: PLC0415 heavy

        from mibo.window.app import TITLE  # noqa: PLC0415 cycle

        owner = self.owner
        address = urlsplit(owner.url)
        api = self._api()
        # As the app window: an empty page first, as WebView2 takes its menu setting from the next load on.
        win = webview.create_window(TITLE, html="<!doctype html><title></title>", width=self.size[0], height=self.size[1],
                                    hidden=True, frameless=True, on_top=True, resizable=False, easy_drag=False,
                                    text_select=True, **self._looks())
        # Known at once, so that quitting closes it too (AppWindow.close); quit before that, it goes here.
        self.window = win
        if owner._leaving:
            win.destroy()
            return
        win.expose(*(getattr(api, name) for name in dir(api) if not name.startswith("_")))
        win.events.loaded.wait(LOAD_S)
        winforms.text_menus(win)
        winforms.unheard(win)
        winforms.own_pages(win, f"{address.scheme}://{address.netloc}", owner.open_link)
        win.events.loaded.clear()
        win.load_url(urlunsplit((address.scheme, address.netloc, self.path, "", f"{address.fragment}&press={self._key()}")))
        win.events.loaded.wait(LOAD_S)
        form = win.native
        user32 = owner._user32

        def dress() -> None:
            self.hwnd = form.Handle.ToInt64()
            # A panel: no taskbar button and not in Alt+Tab.
            style = user32.GetWindowLongW(self.hwnd, _GWL_EXSTYLE)
            user32.SetWindowLongW(self.hwnd, _GWL_EXSTYLE, (style | _WS_EX_TOOLWINDOW) & ~_WS_EX_APPWINDOW)
            self._dress(form)
            self._lost = lambda sender, args: self.lost()
            form.Deactivate += self._lost

        owner._on_pet(dress)

    def _spot(self) -> tuple[int, int, int, int, int]:
        """On the pet's thread: beside the figure, on the side with room, its bottom on the figure's feet,
        all of it on the pet's monitor's work area, at that monitor's scale. Left, top, width, height,
        and which way it slid in from (1 from the left, -1 from the right)."""
        from System.Windows.Forms import Screen  # noqa: PLC0415 platform

        from mibo.window.pet import PET_FIGURE, PET_SIZE  # noqa: PLC0415 cycle

        owner = self.owner
        box, scale = wintypes.RECT(), owner._pet_scale
        owner._user32.GetWindowRect(owner._pet_hwnd, ctypes.byref(box))
        x0, _, x1, y1 = (round(v * scale) for v in owner._outline)
        fx = box.right - box.left - round(PET_SIZE[0] * scale) if owner._card == "left" else 0
        fy = box.bottom - box.top - round(PET_FIGURE[1] * scale)
        # A card on its way out may still hold the window's bottom below the ground.
        left, right, feet = box.left + fx + x0, box.left + fx + x1, box.top + fy + y1 - owner._drop
        area, gap = Screen.FromHandle(owner._pet.native.Handle).WorkingArea, round(GAP * scale)
        # No larger than the screen, as a large text size would have it.
        wide, high = min(round(SIZE[0] * scale), area.Width), min(round(SIZE[1] * scale), area.Height)
        if right + gap + wide <= area.Right:
            x, side = right + gap, 1
        elif left - gap - wide >= area.Left:
            x, side = left - gap - wide, -1
        else:
            x, side = min(max(right + gap, area.Left), area.Right - wide), 1
        y = min(max(feet - high, area.Top), area.Bottom - high)
        return x, y, wide, high, side

    def show(self) -> None:
        """Beside the figure while it stands on the ground."""
        owner = self.owner
        if owner._pet is None or owner._attached or owner._hushed:
            return
        with self._lock:
            if self.window is None:
                self._make()
            if self.out:
                return
            self.out = True
            form, user32 = self.window.native, owner._user32
            self.front = user32.GetForegroundWindow()
            moving = _motion()
            spot = {}

            def place() -> None:
                # Its page rested while it was put away (away): it wakes before its window shows.
                winforms.wake(form.browser.webview)
                x, y, wide, high, side = self._spot()
                spot.update(x=x, y=y, across=round(SLIDE * owner._pet_scale) * side if moving else 0)
                native.opacity(user32, self.hwnd, 0 if moving else 1)
                # Twice: moved onto a monitor of another scale, Windows may size it for the old one first.
                for _ in range(2):
                    user32.SetWindowPos(self.hwnd, wintypes.HWND(-1), x - spot["across"], y, wide, high,
                                        _SWP_NOACTIVATE)
                form.Show()
                form.Activate()
                user32.SetForegroundWindow(self.hwnd)
                form.browser.webview.Focus()

            owner._on_pet(place)
            self._page("window.paCompact && paCompact.shown(false)")
            owner._tell(owner._pet, "window.petChat && petChat(true)")
            if moving:
                for i in range(1, STEPS + 1):
                    share = 1 - (1 - i / STEPS) ** 3
                    owner._on_pet(lambda share=share: (
                        native.opacity(user32, self.hwnd, share),
                        user32.SetWindowPos(self.hwnd, None, spot["x"] - round(spot["across"] * (1 - share)),
                                            spot["y"], 0, 0, 0x0001 | 0x0004 | _SWP_NOACTIVATE)))
                    time.sleep(STEP_S)

    def lost(self) -> None:
        """The system took it out of the front. Put away by the app, it was let go already: the keys pressed again at once
        bring it up, and it stays."""
        if self.out:
            threading.Thread(target=self._left, name="mibo-compact", daemon=True).start()

    def _left(self) -> None:
        """Out of the front: put away, unless what came in front is its own, as "+"'s file picker is, or it is out of the
        way of a screenshot taken for it (panels/compose.py snip)."""
        from mibo.system import win32  # noqa: PLC0415 platform
        time.sleep(0.05)
        if win32.root_owner(win32.foreground()) != self.hwnd and win32.cloaked(self.hwnd) != 1:
            self.away()

    def away(self, fade: bool = True, back: bool = False) -> None:
        """With `back`, the focus goes back to the window that had it: put away by the person, not left for another."""
        # One at a time with show(): a click on the figure can put it away twice (the focus lost, then the click).
        with self._lock:
            if not self.out:
                return
            self.out = False
            if back:
                self.owner._on_pet(lambda: self.owner._user32.SetForegroundWindow(self.front))
            if fade and _motion():
                for i in range(STEPS - 2, -1, -2):
                    self.owner._on_pet(lambda share=i / STEPS: native.opacity(self.owner._user32, self.hwnd, share))
                    time.sleep(STEP_S)
            self._rest()
            if not self.owner._hushed:
                self.owner._tell(self.owner._pet, "window.petChat && petChat(false)")

    def _rest(self) -> None:
        """Out of sight, its page rests (winforms.rest) and its window hides. Hidden, it still holds its scroll place and
        its draft, and wakes as it comes out (show)."""
        form = self.window.native

        def rest() -> None:
            winforms.rest(form.browser.webview)
            form.Hide()

        self.owner._on_pet(rest)

    def full(self, place: dict) -> None:
        """The whole window, on the same place in the conversation and with the draft, or on `goto`."""
        self.away(fade=False)
        owner = self.owner
        goto = str(place.get("goto") or "chat")
        owner.open_at(goto if goto in ("chat", "settings") else "chat")
        if goto == "chat":
            keep = {"seq": int(place.get("seq") or 0), "bottom": bool(place.get("bottom")),
                    "draft": str(place.get("draft") or "")[:8000], "pasted": place.get("pasted") or []}
            owner._tell(owner._window, f"window.paCompact && paCompact.arrive({json.dumps(keep)})")


def warm(owner, chat: Compact | None = None, after: float | None = None) -> None:
    """The small chat, or the pill as `chat`, made out of sight in `after` seconds, else a while after the start: made on the
    first click or press of the keys, it would be a second or two late. It rests until then."""
    chat = chat or of(owner)

    def make() -> None:
        with chat._lock:
            if chat.window is None and not owner._leaving:
                chat._make()
                if not owner._leaving:
                    chat._rest()

    timer = threading.Timer(WARM_S if after is None else after, make)
    timer.daemon = True
    timer.start()


def of(owner) -> Compact:
    """The app window's compact chat, made the first time it is asked for."""
    chat = getattr(owner, "_compact", None)
    if chat is None:
        from mibo.window import macchat  # noqa: PLC0415 cycle
        chat = owner._compact = (macchat.Panel if sys.platform == "darwin" else Compact)(owner)
    return chat
