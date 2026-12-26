"""What the pen has drawn on the screen and where its pointer is, at each moment: one mark after another, each with the way of
the pointer to it, a few words beside it, and its going. Time alone, nothing of Windows; `frame(now)` gives what shows.

Places are px at 100 % of one paper laid over the screen, whose upper left is the screen's. A mark is tied to a thing: where
that thing has gone since the mark was drawn, the mark goes along (`Tie`)."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from mibo.cues.pen import INK, Gesture, Point, Stroke, clamp, gesture, mix, smooth

# How long the words take to unfold, and a done step to fold, tick and be wiped before the pointer goes on.
UNFOLDS_S, DONE_S = 0.22, 0.5
# The ink is wiped along its own way: a step's in one time, a drawing's strokes one after the other within the other.
WIPE_S, WIPE_ALL_S = 0.24, 0.75
# A step nobody did yet: the pointer leans towards the place once, and once more.
NUDGES, NUDGE_S, NUDGE_PX = (6.0, 27.0), 0.9, 3.0
# The pointer hangs from its tip: degrees for each px a second sideways, at most, and the spring it swings on.
LEAN, LEAN_MOST, LEAN_SPRING, LEAN_DAMPING = 0.0115, 11.0, 24.0, 0.66
SWING_STEP_S = 1 / 240
# A mark that was out of sight for a moment comes back in this time.
BACK_S = 0.14


def settled(t: float, spring: float) -> float:
    """How far a spring that never overshoots has come."""
    return 0.0 if t <= 0 else 1 - (1 + spring * t) * math.exp(-spring * t)


class Tie:
    """The thing a mark belongs to. `moved()` is how far it has gone since the mark was drawn, px at 100 %, None while it is
    not to be seen."""

    def moved(self) -> Point | None:
        return 0.0, 0.0


@dataclass
class Words:
    """A note: its left edge and the middle of its height, and its full size."""
    text: str
    x: float
    y: float
    wide: float
    high: float


@dataclass
class Mark:
    """One gesture: the strokes it draws, the words after it and the thing it is tied to."""
    gesture: Gesture
    tie: Tie
    words: Words | None = None
    color: tuple[int, int, int] = INK
    begins: float = 0.0
    # Wiped from this moment on, over so long; ticked first, as a step they did.
    goes: float = math.inf
    over: float = WIPE_S
    ticked: bool = False
    # The place its pointer leans towards while nothing happens; None for a drawing, which waits for nothing.
    waits_at: Point | None = None
    # Its thing was not to be seen at the last look; since when it is again.
    hidden: bool = False
    back: float = -math.inf

    def shade(self, now: float) -> float:
        """How far it has come back into sight, 0 to 1."""
        return clamp((now - self.back) / BACK_S, 0, 1)

    @property
    def strokes(self) -> list[Stroke]:
        return self.gesture.strokes

    @property
    def drawn_at(self) -> float:
        return self.begins + self.gesture.lasts

    @property
    def gone_at(self) -> float:
        return self.goes + (DONE_S if self.words else 0.06 + self.over)


@dataclass(frozen=True)
class NoteNow:
    """A note at one moment, as paint.note draws it, and its opacity."""
    wide: float
    high: float
    words: float
    slid: float
    checked: float
    alpha: float


@dataclass(frozen=True)
class MarkNow:
    mark: Mark
    moved: Point
    # From which to which point each stroke shows.
    stretches: tuple[tuple[int, int], ...]
    note: NoteNow | None
    alpha: float = 1.0


@dataclass(frozen=True)
class PointerNow:
    x: float
    y: float
    lean: float
    alpha: float = 1.0


@dataclass
class Board:
    # Animations off in the system: the pointer is at its place, stroke and words are there at once.
    still: bool = False
    marks: list[Mark] = field(default_factory=list)
    # The marks whose ways the pointer goes, one after the other: the one it is on or rests beside, and those to come.
    _ways: list[Mark] = field(default_factory=list)
    _leaves: float = math.inf
    # Where the pointer flies to, and when, unless another mark is asked for before.
    _homeward: tuple[Point, float] | None = None
    _lean: float = 0.0
    _swing: float = 0.0
    _was: tuple[float, float] | None = None

    @property
    def _last(self) -> Mark | None:
        return self._ways[-1] if self._ways else None

    def _way(self, now: float) -> Mark | None:
        """The mark the pointer is on its way to, or rests beside."""
        return next((mark for mark in reversed(self._ways) if mark.begins <= now), None)

    # --- what is asked of it

    def pointer(self, now: float) -> Point | None:
        """Where the pointer is on the paper, with its thing; None while there is none."""
        place = self._place(now)
        moved = self._way(now).tie.moved() if place else None
        return (place[0] + moved[0], place[1] + moved[1]) if moved else None

    def draw(self, strokes: list[Stroke], tie: Tie, now: float, *, start: Point, rest: Point | None, out: Point | None = None,
             words: Words | None = None, color: tuple[int, int, int] = INK, waits_at: Point | None = None) -> Mark:
        """The next gesture, from where the pointer is or from `start`, begun at `now` or once the one before is over."""
        begins = max(now, self.free_at)
        mark = Mark(gesture(self.pointer(begins) or start, strokes, rest, out), tie, words, color, begins, waits_at=waits_at)
        self.marks.append(mark)
        self._ways.append(mark)
        self._leaves, self._homeward = math.inf, None
        return mark

    @property
    def free_at(self) -> float:
        """When the pointer has done all it was given."""
        last = self._last
        if last is None:
            return 0.0
        return max(last.drawn_at + (UNFOLDS_S if last.words else 0), 0 if math.isinf(last.goes) else last.goes + DONE_S)

    def done(self, mark: Mark, now: float) -> None:
        """The step was done: the words fold to a tick, and the ink goes."""
        if math.isinf(mark.goes):
            mark.goes, mark.ticked = max(now, mark.drawn_at), True

    def wipe(self, now: float) -> None:
        """Everything goes, in the order it was drawn."""
        left = [mark for mark in self.marks if math.isinf(mark.goes)]
        whole = [0.14 + 0.26 * clamp(sum(len(one.points) for one in mark.strokes) / 900, 0, 1) for mark in left]
        fits = min(1.0, WIPE_ALL_S / (sum(whole) or 1))
        for mark, over in zip(left, whole):
            mark.goes, mark.over = now, over * fits
            now += over * fits

    def go_home(self, home: Point, now: float) -> None:
        """From `now` on the pointer flies back to where it came from, and is gone, unless it is to draw again before."""
        if self._ways and math.isinf(self._leaves):
            self._homeward = (home, max(now, self.free_at))

    def clear(self) -> None:
        self.marks.clear()
        self._ways.clear()
        self._was = self._homeward = None

    # --- what shows

    def _place(self, now: float) -> Point | None:
        way = self._way(now)
        if way is None or now >= self._leaves:
            return None
        x, y = way.gesture.at(way.gesture.lasts if self.still else now - way.begins)
        dx, dy = self._nudge(now)
        return x + dx, y + dy

    def _nudge(self, now: float) -> Point:
        last = self._last
        rests = now - self.free_at
        begun = next((n for n in NUDGES if 0 <= rests - n < NUDGE_S), None)
        if self.still or begun is None or last.waits_at is None or not math.isinf(last.goes):
            return 0.0, 0.0
        x, y = last.gesture.points[-1]
        dx, dy = last.waits_at[0] - x, last.waits_at[1] - y
        far = NUDGE_PX * math.sin(math.pi * smooth((rests - begun) / NUDGE_S)) / (math.hypot(dx, dy) or 1)
        return dx * far, dy * far

    def frame(self, now: float) -> tuple[list[MarkNow], PointerNow | None]:
        if self._homeward and now >= self._homeward[1]:
            home, _ = self._homeward
            back = self.draw([], Tie(), now, start=home, rest=home)
            back.goes = self._leaves = back.drawn_at
        self.marks = [mark for mark in self.marks if now < mark.gone_at]
        way = self._way(now)
        if way is not None:
            del self._ways[:self._ways.index(way)]
        shown = []
        for mark in self.marks:
            moved = mark.tie.moved()
            if mark.hidden and moved is not None and not self.still:
                mark.back = now
            mark.hidden = moved is None
            if moved is None or now < mark.begins:
                continue
            shown.append(MarkNow(mark, moved, self._stretches(mark, now), self._note(mark, now), mark.shade(now)))
        place = self._place(now)
        lean = self._leaning(place, now)
        moved = way.tie.moved() if place else None
        return shown, PointerNow(place[0] + moved[0], place[1] + moved[1], lean, way.shade(now)) if moved else None

    def _stretches(self, mark: Mark, now: float) -> tuple[tuple[int, int], ...]:
        ends = [len(one.points) if self.still else one.drawn(now - mark.begins) for one in mark.strokes]
        begun = now - mark.goes - (0.06 if mark.ticked else 0)
        if begun <= 0:
            return tuple((0, end) for end in ends)
        cut = 10 ** 9 if self.still else math.ceil(smooth(begun / mark.over) * sum(ends))
        out = []
        for end in ends:
            out.append((min(end, max(0, cut)), end))
            cut -= end
        return tuple(out)

    def _note(self, mark: Mark, now: float) -> NoteNow | None:
        """Out of the pointer: a drop, then its height, then its length, the words behind the edge; done, it folds round a
        tick."""
        words, since, done = mark.words, now - mark.begins - (0 if self.still else mark.gesture.lasts), now - mark.goes
        if words is None or since <= 0 or done >= DONE_S:
            return None
        if self.still:
            return NoteNow(words.wide, words.high, 1, 0, 0, 1) if done < 0 else NoteNow(34, 34, 0, 0, 1, 1) if mark.ticked else None
        long, tall = settled(since, 25), settled(since, 46)
        fold = settled(done, 30) if mark.ticked else 0
        away = clamp((done - 0.36) / 0.13 if mark.ticked else done / 0.16, 0, 1)
        return NoteNow(mix(mix(12, words.wide, long), 34, fold), mix(mix(12, words.high, tall), 34, fold),
                       clamp((long - 0.45) / 0.4, 0, 1) * (1 - clamp(done / 0.09, 0, 1)), (1 - long) * -7,
                       smooth((done - 0.07) / 0.17) if mark.ticked else 0, min(1, since / 0.05) * (1 - away))

    def _leaning(self, place: Point | None, now: float) -> float:
        """The pointer swings after its tip, softly."""
        if place is None or self.still:
            self._was, self._lean, self._swing = None, 0.0, 0.0
            return 0.0
        if self._was is not None and now > self._was[0]:
            since = now - self._was[0]
            goal = clamp((place[0] - self._was[1]) / since * LEAN, -LEAN_MOST, LEAN_MOST)
            for _ in range(max(1, min(48, round(since / SWING_STEP_S)))):
                self._swing += ((goal - self._lean) * LEAN_SPRING ** 2 - 2 * LEAN_DAMPING * LEAN_SPRING * self._swing) * SWING_STEP_S
                self._lean += self._swing * SWING_STEP_S
        self._was = (now, place[0])
        return self._lean

    def wakes(self, now: float) -> float | None:
        """When something here moves by itself next: `now` while it does, None when never."""
        moments = []
        for mark in self.marks:
            if now < mark.drawn_at + (0.35 if mark.words else 0) or now >= mark.goes or mark.shade(now) < 1:
                return now
            if not math.isinf(mark.goes):
                moments.append(mark.goes)
        if self._last is None or now >= self._leaves:
            return min(moments, default=None)
        if abs(self._lean) > 0.05 or abs(self._swing) > 1:
            return now
        if self._homeward:
            moments.append(self._homeward[1])
        if self._last.waits_at is not None and math.isinf(self._last.goes) and not self.still:
            for nudge in NUDGES:
                starts = self.free_at + nudge
                if starts <= now < starts + NUDGE_S:
                    return now
                if now < starts:
                    moments.append(starts)
        return min(moments, default=None)

    def empty(self, now: float) -> bool:
        """Whether nothing shows and nothing is to come."""
        return not self.marks and self._place(now) is None
