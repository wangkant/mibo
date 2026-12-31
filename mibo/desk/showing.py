"""Mibo shows the person on their own screen where and how, and draws there: marks bound to controls and places of a window
(thing.py), drawn by the pen (cues/slate.py), one step after another or all at once. It changes nothing in the window: the
person does each step, which is noticed here without a model, and the next mark comes.

One `Showing` at a time, on a thread that looks a few times a second while something is shown and ends with it."""
from __future__ import annotations

import ctypes
import logging
import math
import threading
import time
from dataclasses import dataclass, field

from mibo.cues import letters, pen
from mibo.cues import place as placing
from mibo.cues.board import DONE_S, WIPE_S, Mark, Words
from mibo.cues.pen import Box, Point
from mibo.cues.slate import Easel, Slate
from mibo.desk.thing import Thing
from mibo.see.frame import CHANGED
from mibo.system import win32

logger = logging.getLogger("mibo.desk")

# How often it is looked whether a button or Esc is down, and how often the control is read again: seldom while the person
# rests, often while they do something, since a scroll sends no event.
LOOK_S = 1 / 30
READ_S, REST_READ_S, RESTS_S = 0.06, 0.4, 1.0
# [own choice] A field counts as filled once what it holds stayed the same for so long, or the cursor left it.
QUIET_S = 1.2
# A click into a field that opened something beside it (a calendar) shows by then.
OPENS_S = 0.7
# [own choice] A step nobody does for so long is given up: they went on to something else.
WAITS_S = 300.0
# The pointer waits for the next mark this long before it flies home.
HOME_S = 6.0
# Where the pointer comes from while no pill is up: the middle of the screen's upper edge, px at 100 % below it.
TOP = 26
# Fields: done by what they hold. Choices: done by how they are set. All else is done by a press.
FIELDS = {"textbox", "document", "combobox", "spinbutton", "slider", "editor", "date"}
# A drawing's strokes follow each other this fast.
BETWEEN_S = 0.06
VK_ESCAPE, VK_LBUTTON, VK_RBUTTON, SM_SWAPBUTTON = 0x1B, 0x01, 0x02, 23
# A picture of what a drawing lies on, made so small to be compared, and the part of it that may differ.
THUMB, DIFFERS = (24, 24), 0.35
# What opened at a field is looked for finer: so much of a larger picture that is this much lighter or darker.
FINE, OPENS, LIGHTER = (160, 160), 0.012, 10
# A strip of the screen at the control, px at 100 %, by which a scroll is seen before the page tells of it; looked at
# for so long after a turn of the wheel or a key.
STRIP, STIRS_S, STIRRED = (120, 160), 0.4, 0.06
# The button's own coming up is no turn of the wheel.
CLICKED_S = 0.3
# What opens at a field opens within so many px of it, at 100 %.
ROUND_IT = 260


@dataclass
class Step:
    """One thing to mark. `box` is the place itself in device px where it is no whole control; `points` a way or a line in
    device px; `words` what the note says, `written` a label the pen writes by hand."""
    thing: Thing
    draw: str = ""
    words: str = ""
    box: tuple | None = None
    points: list[Point] = field(default_factory=list)
    second: bool = False

    def where(self) -> tuple[float, float, float, float]:
        """The place now, in device px."""
        return _since(self.thing, self.box) if self.box else self.thing.now.box


class Around:
    """What stands round the marks: the pill at the top of the screen, and the chat they were asked for in. This one is none."""

    def box(self) -> tuple[int, int, int, int] | None:
        """The pill on the screen: the pointer comes out of it, and it stays over every mark."""
        return None

    def window(self) -> int:
        return 0

    def clear(self, x: int, y: int) -> None:
        """The pill moved off a point."""

    def on(self) -> bool:
        """Whether what is shown is still wanted: the turn goes on, or for a drawing no new one began."""
        return True

    def follow(self, showing: Showing) -> None:
        """Told as something changes, and while the person does something."""

    def say(self, key: str) -> str:
        """A word of the interface."""
        return key


class Showing:
    """`taken` are boxes in device px that no words may lie over."""

    def __init__(self, steps: list[Step], *, together: bool, taken: list[tuple], slate: Slate, around: Around):
        self.steps, self.together, self.taken = steps, together, taken
        self.slate, self.around = slate, around
        self.hwnd = steps[0].thing.hwnd
        self.at = self.done = 0
        # "" while it is shown, else how it ended: done, opened, moved, gone, wiped, hand, left, over.
        self.ended = ""
        # Set as it ends, and as the first mark is on the screen.
        self.news, self.shown = threading.Event(), threading.Event()
        self.marks: list[Mark] = []
        # Where the window was, and when the controls are read again (`_follow`).
        self._was: tuple | None = None
        self._reads = 0.0
        # Until when a scroll may show, the strip of the screen as it was last, and as it was with no mark on it (`_stirs`).
        self._watches, self._strip, self._bare = 0.0, None, None
        self.thread = threading.Thread(target=self._run, name="showing", daemon=True)

    # --- from outside

    def start(self) -> None:
        self.thread.start()

    def end(self, how: str) -> None:
        """Wiped by the person, handed over to Mibo's own hands, or over with the turn."""
        self.ended = self.ended or how
        self.news.set()

    def wait(self, seconds: float) -> str:
        """How it stands after so long at most: "" while a step still waits for the person."""
        self.news.wait(seconds)
        return self.ended

    # --- its thread

    def _run(self) -> None:
        win32.dpi_aware()
        try:
            self.ended = (self._drawing() if self.together else self._lesson()) or self.ended
        except Exception:
            logger.warning("what was shown could not go on", exc_info=True)
            self.ended = self.ended or "gone"
        rest = self.ended in ("done", "opened", "moved")
        self.slate.ask(lambda easel, now: self._off(easel, now, rest))
        self.shown.set()
        self.news.set()
        self.around.follow(self)

    def _lesson(self) -> str:
        while self.at < len(self.steps):
            step = self.steps[self.at]
            how = self._until_seen(step)
            if how:
                return how
            self._draw(step)
            how = self._until_done(step)
            if how in ("done", "opened"):
                self.slate.ask(self._tick_off)
            if how != "done":
                return how
            self.at += 1
            self.done += 1
            time.sleep(DONE_S / 2)
        self.at = len(self.steps) - 1
        return "done"

    def _drawing(self) -> str:
        for one in self.steps:
            one.thing.refresh()
            if one.thing.now is None:
                return "gone"
        for one in self.steps:
            self._draw(one)
        self.around.follow(self)
        self.shown.set()
        looks, things, asked = _Looks(), [one.thing for one in self.steps], 0.0
        bound = not any(one.points or one.box for one in self.steps)
        before = None if bound else self._ground()
        while not self.ended:
            person = looks.take()
            if person.escape:
                return "wiped"
            if not self.around.on():
                return "over"
            self._follow(things, person)
            if any(one.gone for one in things):
                return "gone"
            if any(one.resized for one in things):
                self._again(self.steps)
                before = None if bound else self._ground()
            # A map moved inside one control tells nothing of it: what lies under the ink does.
            if before is not None and person.idle < RESTS_S and time.monotonic() - asked > RESTS_S and all(one.visible for one in things):
                asked = time.monotonic()
                if _differs(before, self._ground()):
                    return "gone"
            time.sleep(LOOK_S)
        return self.ended

    # --- one step

    def _until_seen(self, step: Step) -> str:
        """Until the control is where the person sees it: out of view, the pointer waits at the edge it lies behind."""
        looks, edge, since = _Looks(), None, time.monotonic()
        while not self.ended:
            now = step.thing.refresh()
            if step.thing.gone:
                return "moved"
            if step.thing.visible:
                if edge:
                    self.slate.ask(self._wipe)
                return ""
            if edge:
                edge.refresh()
            elif now is not None and step.thing.past():
                edge = Thing(None, self.hwnd)
                self._point_past(step, now, edge)
            how = self._held(looks.take(), since)
            if how:
                return how
            time.sleep(LOOK_S)
        return self.ended

    def _until_done(self, step: Step) -> str:
        thing, looks = step.thing, _Looks()
        first, since = thing.now, time.monotonic()
        last, still_since, pressed, was_focused = first, since, 0.0, first.focused
        field = thing.role in FIELDS
        before = self._ground(ROUND_IT) if field else None
        self.around.follow(self)
        self.shown.set()
        while not self.ended:
            person, clock = looks.take(), time.monotonic()
            if person.pressed and self._on_it(person.at, step.where() if step.box and thing.now else last.box):
                pressed = clock
            now = self._follow([thing], person)
            if thing.gone:
                # Gone by their press, as a page that moves on; else by something else they did.
                return "done" if pressed else "moved"
            if thing.resized:
                self._again([step])
                continue
            if now is not None:
                if now.held != last.held:
                    still_since = clock
                was_focused = was_focused or now.focused
                last = now
            if did(thing.role, thing.secret, first, last, pressed=bool(pressed),
                   quiet=clock - still_since >= QUIET_S, was_focused=was_focused):
                return "done"
            if before is not None and pressed and clock - pressed > OPENS_S:
                if last.held == first.held and _differs(before, self._ground(ROUND_IT), OPENS, LIGHTER):
                    return "opened"
                # Only a place to write: what they write is waited for.
                before = None
            how = self._held(person, max(since, still_since))
            if how:
                return how
            time.sleep(LOOK_S)
        return self.ended

    def _again(self, steps: list[Step]) -> None:
        """Drawn anew where the window laid its controls out anew."""
        self.slate.ask(self._wipe)
        time.sleep(WIPE_S)
        for one in steps:
            one.thing.refresh()
            if one.thing.now is not None:
                self._draw(one)

    def _held(self, person: _Person, since: float) -> str:
        """Why nothing more is waited for: the person wiped it or closed the window, the turn is over, or nobody is doing it."""
        if person.escape:
            return "wiped"
        if not win32.alive(self.hwnd):
            return "gone"
        if not self.around.on():
            return "over"
        return "left" if time.monotonic() - since > WAITS_S else ""

    def _on_it(self, at: tuple[int, int], box: tuple) -> bool:
        x, y, wide, high = box
        return x <= at[0] < x + wide and y <= at[1] < y + high and win32.window_at(*at) == self.hwnd

    def _follow(self, things: list[Thing], person: _Person):
        """The controls read again when it is time, and the drawing told when one went anywhere."""
        clock, now, where = time.monotonic(), None, win32.rect(self.hwnd)
        if self._stirs(things, person, clock):
            for one in things:
                one.stir()
            self._reads = 0.0
            self.slate.wake()
        if clock >= self._reads:
            was = [(one.went, one.visible) for one in things]
            for one in things:
                now = one.refresh()
            if things[0].stirred and things[0].now is not None and self._bare is not None and not _differs(
                    self._bare, self._beside(things[0]), STIRRED):
                # Seen where the page says it is: no longer to be waited for.
                for one in things:
                    one.settle()
                    now = one.refresh()
            stirred = was != [(one.went, one.visible) for one in things]
            self._reads = clock + (0.0 if stirred else READ_S if win32.idle_s() < RESTS_S else REST_READ_S)
            self.around.follow(self)
            if stirred:
                self.slate.wake()
        if where != self._was:
            self._was, self._reads = where, 0.0
            self.slate.wake()
        return now

    def _stirs(self, things: list[Thing], person: _Person, clock: float) -> bool:
        """Whether the page is seen to scroll, by a strip of the screen beside the first control: looked at after the person did
        something that moved no pointer, as the wheel, a touchpad or a key, or while they drag."""
        if things[0].node is None or not things[0].visible:
            self._strip = None
            return person.turned and things[0].stirred
        if person.turned and not things[0].now.focused:
            self._watches = clock + STIRS_S
        if self._strip is not None and clock > self._watches:
            return False
        strip = self._beside(things[0])
        was, self._strip = self._strip, strip
        return was is not None and _differs(was, strip, STIRRED)

    def _beside(self, thing: Thing):
        x, y, wide, high = thing.now.box
        across, down = (round(side * win32.scale_of(self.hwnd)) for side in STRIP)
        _, top, _, bottom = thing.viewport(win32.rect(self.hwnd))
        begins = min(max(top, y + high // 2 - down // 2), bottom - down)
        return win32.on_screen(x + min(wide // 3, 40), begins, across, down).convert("L").resize((12, 80))

    # --- drawing

    def _area(self, scale: float) -> Box:
        """The work area of the screen the window is on, on the paper."""
        left, top, right, bottom = win32.rect(self.hwnd)
        middle = ((left + right) // 2, (top + bottom) // 2)
        screens = win32.monitors()
        one = next((s for s in screens if s["left"] <= middle[0] < s["right"] and s["top"] <= middle[1] < s["bottom"]), screens[0])
        return one["left"] / scale, one["top"] / scale, (one["right"] - one["left"]) / scale, (one["bottom"] - one["top"]) / scale

    def _home(self, scale: float) -> Point:
        pill = self.around.box()
        if pill:
            return (pill[0] + pill[2] / 2) / scale, (pill[1] + pill[3]) / scale
        x, y, wide, _ = self._area(scale)
        return x + wide / 2, y + TOP

    def _draw(self, step: Step) -> None:
        """The step's mark, given to the pen's own thread."""
        x, y, wide, high = step.where()
        self.around.clear(round(x + wide / 2), round(y + high / 2))
        scale, drawn = win32.scale_of(self.hwnd), threading.Event()
        if step.thing.node is not None and not self.marks:
            self._bare = self._beside(step.thing)
        step.thing.hold(scale)
        box = x / scale, y / scale, wide / scale, high / scale
        read = [_since(step.thing, one) for one in self.taken if step.thing.node is None or one != tuple(step.thing.node.rect)]
        taken = [tuple(side / scale for side in one) for one in (*read, *filter(None, [self.around.box()]))]
        area, home = self._area(scale), self._home(scale)
        points = [(x / scale, y / scale) for x, y in (step.thing.now_at(*point) for point in step.points)]

        def draw(easel: Easel, now: float) -> None:
            try:
                at = easel.paper(scale) or home
                self.marks += sketch(easel.board, step, box, points, taken + self._kept(easel), area, at, now,
                                     len(self.marks) + 1, self.together)
            finally:
                drawn.set()
        self.slate.ask(draw)
        drawn.wait(3)

    @staticmethod
    def _kept(easel: Easel) -> list[Box]:
        """The notes that stand already, and the ink, a little of it at a time."""
        marks = [mark for mark in easel.board.marks if math.isinf(mark.goes)]
        notes = [(m.words.x - 22, m.words.y - m.words.high / 2, m.words.wide + 22, m.words.high) for m in marks if m.words]
        return notes + [(x - 3, y - 3, 6, 6) for m in marks for one in m.strokes for x, y in one.points[::10]]

    def _point_past(self, step: Step, now, edge: Thing) -> None:
        """At the edge the control lies behind, a short arrow out over it and where to scroll."""
        scale = win32.scale_of(self.hwnd)
        left, top, right, bottom = (side / scale for side in step.thing.viewport(win32.rect(self.hwnd)))
        middle = (now.box[1] + now.box[3] / 2) / scale
        up = middle < (top + bottom) / 2
        edge.refresh()
        edge.hold(scale)
        x, home, words = (left + right) / 2, self._home(scale), self.around.say("up" if up else "down")

        def draw(easel: Easel, at: float) -> None:
            from mibo.cues import paint  # noqa: PLC0415 platform
            begins, ends = (top + 58, top + 16) if up else (bottom - 58, bottom - 16)
            wide, high = paint.measured(words, scale)
            rest = (x + 14, (begins + ends) / 2 - 9)
            self.marks.append(easel.board.draw(pen.arrow((x, begins), (x + 1, ends), 0.1, 2), edge, at, start=easel.paper(scale) or home,
                                               rest=rest, words=Words(words, rest[0] + 19, rest[1] + 9, wide, high)))
        self.slate.ask(draw)

    def _tick_off(self, easel: Easel, now: float) -> None:
        for mark in self.marks:
            easel.board.done(mark, now)
        self.marks = []

    def _wipe(self, easel: Easel, now: float) -> None:
        easel.board.wipe(now)
        self.marks = []

    def _off(self, easel: Easel, now: float, rest: bool) -> None:
        """Everything goes; where another mark may follow, the pointer waits for it a while first."""
        easel.board.wipe(now)
        easel.board.go_home(self._home(easel.scale), now + (HOME_S if rest else 0.4))

    def _ground(self, more: float = 0.0):
        """A small grey picture of what lies under a drawing, or a larger one of `more` px round the step's own control, without
        that."""
        steps = [self.steps[self.at]] if more else self.steps
        spots = [p for one in steps for p in (one.points or _corners(one.box or one.thing.now.box))]
        (xs, ys), more = zip(*spots), more * win32.scale_of(self.hwnd)
        image, (left, top) = win32.capture(self.hwnd)
        if not more:
            left, top = left - steps[0].thing.went[0], top - steps[0].thing.went[1]
        else:
            x, y, wide, high = steps[0].thing.now.box
            image.paste(0, (x - left - 6, y - top - 6, x - left + wide + 6, y - top + high + 6))
        return image.crop((int(min(xs) - more) - left, int(min(ys) - more) - top, int(max(xs) + more) - left + 1,
                           int(max(ys) + more) - top + 1)).convert("L").resize(FINE if more else THUMB)


def did(role: str, secret: bool, first, last, *, pressed: bool, quiet: bool, was_focused: bool) -> bool:
    """Whether the person has done the step on a control of `role`, from how it was as it was marked and how it is."""
    changed = last.held != first.held
    if secret:
        # What it holds is never read: that they were in it and left it is.
        return was_focused and not last.focused
    if role in FIELDS:
        return (changed and (quiet or not last.focused)) or (pressed and last.open != first.open)
    return changed or pressed or last.open != first.open


def sketch(board, step: Step, box: Box, points: list[Point], taken: list[Box], area: Box, at: Point, now: float, seed: int,
           together: bool) -> list[Mark]:
    """A step's marks put on the board: the stroke that suits the thing, and its words where they cover nothing."""
    from mibo.cues import paint  # noqa: PLC0415 platform
    x, y, wide, high = box
    color = pen.SECOND if step.second else pen.INK
    waits = None if together else (x + wide / 2, y + high / 2)
    if together and board.marks:
        now = max(now, board.free_at) + BETWEEN_S
    shape = "underline" if step.thing.secret else step.draw or (
        "line" if points else placing.suited(step.thing.role, box))
    words = step.words
    if shape == "write" and letters.writes(words):
        spot = points[0] if points else (x + wide + 10, y + high / 2 - letters.TALL / 2)
        strokes = letters.write(words, *spot, seed=seed)
        return [board.draw(strokes, step.thing, now, start=at, rest=(spot[0] + letters.width(words) + 14, spot[1] + 20), color=color)]
    if shape in ("route", "line", "arrow") and points:
        drawn = {"route": pen.route, "line": pen.line}.get(shape, lambda way, n: pen.arrow(way[0], way[-1], 0.16, n))(points, seed)
        ends = points[-1]
        box = (ends[0] - 4, ends[1] - 4, 8, 8)
        # The pointer rests by where the way ends, not beyond all of its ink.
        ink = []
    elif shape in ("write", "arrow", "line", "route"):
        drawn = ink = []
    else:
        drawn = ink = placing.strokes(shape, box, taken, seed, step.thing.role)
    size = paint.measured(words, step.thing.scale) if words else None
    spot = placing.spot(box, size, taken, area, under=shape == "underline", far=shape == "arrow" and not drawn and bool(words), ink=ink)
    note = Words(words, *spot.words, *size) if size else None
    if not drawn and spot.arrow is None:
        # An arrow with nothing to lead from: the stroke that suits the thing.
        drawn = placing.strokes(placing.suited(step.thing.role, box), box, taken, seed, step.thing.role)
    if spot.arrow is None or drawn:
        return [board.draw(drawn, step.thing, now, start=at, rest=spot.rest, words=note, color=color, waits_at=waits)]
    # Says it first, then points: the words stay where they are and the pen goes from them to the thing.
    a, b = spot.arrow
    said = board.draw([], step.thing, now, start=at, rest=spot.rest, words=note, color=color)
    dx, dy = b[0] - a[0], b[1] - a[1]
    far = math.hypot(dx, dy) or 1
    # Beside the head, on the side the arrow does not bow to.
    rest = (b[0] - dx / far * 26 + dy / far * 20, b[1] - dy / far * 26 - dx / far * 20)
    return [said, board.draw(pen.arrow(a, b, -0.13, seed), step.thing, now, start=at, rest=rest, color=color, waits_at=waits)]


# --- what the person does

@dataclass(frozen=True)
class _Person:
    escape: bool
    pressed: bool
    at: tuple[int, int]
    idle: float
    # They did something, and neither moved the pointer nor pressed its button; or they drag.
    turned: bool = False


class _Looks:
    """The person's Esc and main button, looked at while something is shown; nothing else of what they type or do."""

    def __init__(self) -> None:
        self.button = VK_RBUTTON if win32.user32.GetSystemMetrics(SM_SWAPBUTTON) else VK_LBUTTON
        self.down = self._is_down(self.button)
        self.escaped = self._is_down(VK_ESCAPE)
        self.at, self.clock, self.clicked = (0, 0), time.monotonic(), 0.0

    @staticmethod
    def _is_down(key: int) -> bool:
        return bool(win32.user32.GetAsyncKeyState(key) & 0x8000)

    def take(self) -> _Person:
        down, escape = self._is_down(self.button), self._is_down(VK_ESCAPE)
        at = ctypes.wintypes.POINT()
        win32.user32.GetCursorPos(ctypes.byref(at))
        pressed, escaped = down and not self.down, escape and not self.escaped
        moved, idle, clock = (at.x, at.y) != self.at, win32.idle_s(), time.monotonic()
        # Within the time since the last look, and what Windows' own counting is off by.
        acted = idle < clock - self.clock + 0.02
        if down or self.down:
            self.clicked = clock
        # What a click opened is no scroll.
        turned = (acted and not moved and clock - self.clicked > CLICKED_S) or (down and self.down and moved)
        self.down, self.escaped, self.at, self.clock = down, escape, (at.x, at.y), clock
        return _Person(escaped, pressed, (at.x, at.y), idle, turned)


def _since(thing: Thing, box: tuple) -> tuple[float, float, float, float]:
    (left, top), (right, bottom) = (thing.now_at(*corner) for corner in _corners(box))
    return left, top, right - left, bottom - top


def _corners(box: tuple) -> list[Point]:
    return [(box[0], box[1]), (box[0] + box[2], box[1] + box[3])]


def _differs(before, now, part: float = DIFFERS, by: int = CHANGED) -> bool:
    """Whether more than `part` of two small pictures is not the same."""
    a, b = before.tobytes(), now.tobytes()
    return sum(abs(x - y) > by for x, y in zip(a, b)) > part * len(a)
