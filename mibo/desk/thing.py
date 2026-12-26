"""A control of another program's window, or of a page in their browser, as a mark on the screen is bound to it: where it is
now, whether the person can see it, and what of it changed. Reads one element at a time, and changes nothing."""
from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass

from mibo.cues.board import Tie
from mibo.cues.pen import Point
from mibo.desk.page import shell
from mibo.system import access, uia, win32

# A control that did not answer is gone once it stayed silent for so long: a page drawn anew answers again.
SILENT_S = 0.5
# A page that was scrolled stands still once its control was found at one place for so long: Chromium tells where it is some
# tenths of a second after it drew it.
SETTLES_S = 0.35
# A control this much larger or smaller than when it was marked has been laid out anew.
RESIZED = 3
# An element that covers more of the window than this holds what is to be read, and is none of it.
HOLDS = 0.2


@dataclass(frozen=True)
class Now:
    """An element read anew. `held` is what it holds or how it is set, never the text of a secret field."""
    box: tuple[int, int, int, int]
    seen: bool
    focused: bool
    held: tuple
    open: object = None


_requests: dict[bool, object] = {}


def _request(secret: bool):
    if secret not in _requests:
        A = uia.automation()
        E = A.AutomationElement
        asked = A.CacheRequest()
        for prop in (E.BoundingRectangleProperty, E.IsOffscreenProperty, E.HasKeyboardFocusProperty,
                     A.TogglePattern.ToggleStateProperty, A.SelectionItemPattern.IsSelectedProperty, A.RangeValuePattern.ValueProperty,
                     A.ExpandCollapsePattern.ExpandCollapseStateProperty, *(() if secret else (A.ValuePattern.ValueProperty,))):
            asked.Add(prop)
        _requests[secret] = asked
    return _requests[secret]


def read(node, secret: bool) -> Now | None:
    """The element of a look at a program (looking.View) or a page (page.PageView) as it is now; None once it is gone."""
    try:
        return _of_page(node, secret) if isinstance(node, access.Node) else _of_program(node, secret)
    except Exception:
        return None


def _of_page(node: access.Node, secret: bool) -> Now:
    now = access.again(node, access.CHILDREN)
    held = (now.read(access.TOGGLE), now.read(access.SELECTED), now.read(access.RANGE_VALUE), "" if secret else now.value)
    return Now(now.rect, now.rect[2] > 0 and not now.off, now.focused, tuple(map(str, held)), str(now.read(access.EXPANDED)))


def _of_program(node: uia.Node, secret: bool) -> Now:
    A = uia.automation()
    E = A.AutomationElement
    el = node.el.GetUpdatedCache(_request(secret))
    r = uia.cached(el, E.BoundingRectangleProperty)
    box = (int(r.X), int(r.Y), int(r.Width), int(r.Height)) if r is not None and not r.IsEmpty else (0, 0, 0, 0)
    held = [uia.cached(el, prop) for prop in (A.TogglePattern.ToggleStateProperty, A.SelectionItemPattern.IsSelectedProperty,
                                              A.RangeValuePattern.ValueProperty)]
    if not secret:
        held.append(uia.cached(el, A.ValuePattern.ValueProperty))
    return Now(box, box[2] > 0 and not uia.cached(el, E.IsOffscreenProperty), bool(uia.cached(el, E.HasKeyboardFocusProperty)),
               tuple(map(str, held)), str(uia.cached(el, A.ExpandCollapsePattern.ExpandCollapseStateProperty)))


def _shown_in(node, window: tuple) -> tuple[int, int, int, int]:
    """How far inside its window's edges the page or document that shows an element begins: left, top, right, bottom."""
    left, top, right, bottom = window
    a, b, c, d = window
    page = node
    while page is not None and (page := page.parent) is not None:
        if page.role == "document" and page.rect[2]:
            x, y, wide, high = page.rect
            a, b, c, d = max(a, x), max(b, y), min(c, x + wide), min(d, y + high)
    return a - left, b - top, right - c, bottom - d


def texts(view) -> list[tuple[str, tuple]]:
    """The texts of the last look, with where they stand."""
    return view.texts if isinstance(view.texts, list) else [(n.name, n.rect) for nodes in view.placed.values() for n in nodes]


def readable(view) -> list[tuple[int, int, int, int]]:
    """Where the last look found controls and texts: what no mark's words may lie over."""
    left, top, right, bottom = win32.rect(view.hwnd)
    most = HOLDS * (right - left) * (bottom - top)
    found = [*(n.rect for n in view.nodes.values()), *(box for _, box in texts(view))]
    return [box for box in dict.fromkeys(found) if 0 < box[2] * box[3] < most and box[1] < bottom and box[1] + box[3] > top]


class Thing(Tie):
    """A control as a mark follows it, or the window itself where `node` is None. `refresh` reads it, on the thread that watches;
    `moved` is asked by the drawing on every frame, and asks Windows alone where the window is."""

    def __init__(self, node, hwnd: int, role: str = "", secret: bool = False, spots: list[Point] | None = None,
                 finds: Callable[[object], object] | None = None):
        self.node, self.hwnd = node, hwnd
        # Finds the same control again where its page drew it anew (page.PageView.fresh).
        self.finds = finds
        # The points of a drawing that only goes along with the control: they are to be seen, and not the control itself.
        self.spots = [(x - node.rect[0], y - node.rect[1]) for x, y in spots or []] if node is not None else []
        # As the look's lines say it, and whether what it holds is never read.
        self.role, self.secret = role, secret
        self.name = node.name if node is not None else ""
        self.insets = _shown_in(node, win32.rect(hwnd))
        self.now: Now | None = None
        self.visible = False
        # Where window and control were as the mark was drawn, and how far the control has gone in its window since.
        self.window = self.since = (0, 0)
        self.went = (0, 0)
        self.scale = 1.0
        self.size = (0, 0)
        # Its page is being scrolled: out of sight until it stands still (`stir`).
        self._stirred = 0.0
        # What the browser window was called, and whether the page in front in it was this one's then (`_on_its_tab`).
        self._tab = ("", True)
        self._heard = time.monotonic()
        self._found: tuple = ()

    @property
    def gone(self) -> bool:
        return self.now is None and time.monotonic() - self._heard > SILENT_S

    def refresh(self) -> Now | None:
        window = left, top, right, bottom = win32.rect(self.hwnd)
        now = read(self.node, self.secret) if self.node is not None else Now((left, top, right - left, bottom - top), win32.alive(self.hwnd), False, ())
        if now is None and self.finds is not None and not self.gone:
            now = self._found_anew()
        if now is not None:
            self._heard, self.now = time.monotonic(), now
            self.went = (now.box[0] - window[0] - self.since[0], now.box[1] - window[1] - self.since[1])
        elif time.monotonic() - self._heard > SILENT_S:
            self.now = None
        went = self.now is not None and self.now.box != self._found
        self._found = self.now.box if self.now is not None else ()
        if went and self._stirred:
            self._stirred = time.monotonic()
        elif time.monotonic() - self._stirred > SETTLES_S:
            self._stirred = 0.0
        self.visible = (not self._stirred and now is not None and (now.seen or bool(self.spots)) and self._uncovered(now.box, window)
                        and self._on_its_tab())
        return now

    def _found_anew(self) -> Now | None:
        try:
            anew = self.finds(self.node)
        except Exception:
            return None
        now = read(anew, self.secret)
        if now is None or not now.box[2]:
            return None
        # Where it stood at the look is what the drawing is reckoned from.
        anew.rect, self.node = self.node.rect, anew
        return now

    def stir(self) -> None:
        """What is on the screen there moves, before the page tells where to: the mark steps aside until it stands still."""
        self._stirred, self.visible = time.monotonic(), False

    @property
    def stirred(self) -> bool:
        return bool(self._stirred)

    def settle(self) -> None:
        """It was seen where the page says it is."""
        self._stirred = 0.0

    def _on_its_tab(self) -> bool:
        """Whether its page is the one its browser window shows: asked when the window's name changes, as a tab's does."""
        if not isinstance(self.node, access.Node):
            return True
        title = win32.title_of(self.hwnd)
        if title != self._tab[0]:
            page = [n for n in self.node.above() if n.role == "document"]
            front = shell(self.hwnd).doc
            self._tab = title, not page or (front is not None and front.key() == page[-1].key())
        return self._tab[1]

    def _uncovered(self, box: tuple, window: tuple) -> bool:
        """Whether most of the control can be seen: in its page, in the window, with no other window over it. Of a drawing every
        point has to be in the page: ink does not end at the window's edge."""
        if win32.minimized(self.hwnd) or not win32.on_desktop(self.hwnd):
            return False
        x, y, wide, high = box
        left, top, right, bottom = self.viewport(window)
        points = [(x + a, y + b) for a, b in self.spots] or [
            (x + wide * a, y + high * b) for a, b in ((0.5, 0.5), (0.15, 0.2), (0.85, 0.2), (0.15, 0.8), (0.85, 0.8))]
        inside = [(px, py) for px, py in points if left <= px < right and top <= py < bottom]
        least = len(points) if self.spots else 3
        return len(inside) >= least and 2 * sum(win32.window_at(int(px), int(py)) == self.hwnd for px, py in inside) > len(points)

    def past(self) -> bool:
        """Whether it was scrolled out of what the window shows."""
        window = win32.rect(self.hwnd)
        _, top, _, bottom = self.viewport(window)
        middle = self.now.box[1] + self.now.box[3] / 2
        return not self.now.seen or not top <= middle < bottom

    def viewport(self, window: tuple) -> tuple[int, int, int, int]:
        """(left, top, right, bottom) of the part of the window that shows the control."""
        (left, top, right, bottom), (a, b, c, d) = window, self.insets
        return left + a, top + b, right - c, bottom - d

    def hold(self, scale: float) -> None:
        """The control as the mark is drawn on it: from here on `moved` tells how far it went."""
        window, (x, y, wide, high) = win32.rect(self.hwnd), self.now.box
        self.window, self.since, self.went, self.scale = window[:2], (x - window[0], y - window[1]), (0, 0), scale
        self.size = (wide, high)

    def now_at(self, x: float, y: float) -> Point:
        """Where a point of the screen as the look saw it is now: gone along with the control, and further from it or nearer where
        the page was zoomed."""
        if self.node is None:
            return x, y
        (left, top, wide, _), (now_left, now_top, now_wide, _) = self.node.rect, self.now.box
        grown = now_wide / (wide or now_wide or 1)
        return now_left + (x - left) * grown, now_top + (y - top) * grown

    @property
    def resized(self) -> bool:
        return self.now is not None and any(abs(a - b) > RESIZED for a, b in zip(self.now.box[2:], self.size))

    def moved(self) -> Point | None:
        if not self.visible or win32.minimized(self.hwnd):
            return None
        left, top, _, _ = win32.rect(self.hwnd)
        return ((left - self.window[0] + self.went[0]) / self.scale, (top - self.window[1] + self.went[1]) / self.scale)
