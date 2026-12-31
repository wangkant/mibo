"""Where a mark goes: which stroke suits the thing it is for, where the pointer comes to rest and where the words unfold, so
that neither lies over the thing or over anything to be read. Plain geometry, px at 100 %."""
from __future__ import annotations

import math
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from mibo.cues import pen
from mibo.cues.pen import Box, Point, Stroke, clamp

# The words stand so far right of the pointer's tip, their middle so far below it.
WORDS_OFF = (19.0, 9.0)
# The room the pointer and a note's shadow take round the tip and the words.
ROOM = 6.0
# The pointer rests so far from the thing; words further than this from it have an arrow to it instead.
REST, NEAR = 13.0, 250.0
# Between the arrow's tip and the thing.
ARROW_OFF = 9.0
STEP = 6.0
# Where the words of an arrow stand from what it points to, across and down.
FAR = (120.0, 58.0)
# The strokes that go to one thing, each as the model names it.
ROUND_ONE = ("underline", "circle", "arrow", "box", "bracket", "tick", "cross", "strike")
# One of many like it, which a line under its end would not single out.
OF_MANY = {"listitem", "row", "treeitem", "link", "text", "columnheader", "cell", "tab", "menuitem", "radio", "checkbox"}
SMALL = 60.0


@dataclass(frozen=True)
class Spot:
    """Where the pointer rests and the words begin, and from where to where an arrow leads when they stand further off."""
    rest: Point
    words: Point
    arrow: tuple[Point, Point] | None = None


def touch(a: Box, b: Box, room: float = 0.0) -> bool:
    return a[0] < b[0] + b[2] + room and b[0] < a[0] + a[2] + room and a[1] < b[1] + b[3] + room and b[1] < a[1] + a[3] + room


def within(a: Box, b: Box) -> bool:
    """Whether `a` lies in `b`."""
    return a[0] >= b[0] and a[1] >= b[1] and a[0] + a[2] <= b[0] + b[2] and a[1] + a[3] <= b[1] + b[3]


def suited(role: str, box: Box) -> str:
    """The stroke for a thing nobody named one for."""
    return "circle" if role in OF_MANY or box[2] < SMALL else "underline"


def gap(box: Box, others: Iterable[Box]) -> float:
    """How far the nearest of the others is that is neither round the thing nor in it."""
    def off(one: Box) -> float:
        across = max(one[0] - box[0] - box[2], box[0] - one[0] - one[2], 0)
        down = max(one[1] - box[1] - box[3], box[1] - one[1] - one[3], 0)
        return math.hypot(across, down)
    return min((off(one) for one in others if not within(one, box) and not within(box, one)), default=math.inf)


def strokes(shape: str, box: Box, others: list[Box], seed: int, role: str = "") -> list[Stroke]:
    x, y, wide, high = box
    if shape == "circle":
        # Half the way to a neighbour at most, and its paint off them, where a ring can keep off its corners so.
        near = [one for one in others if not within(one, box) and not within(box, one)]
        return pen.circle(box, seed, gap(box, near) / 2 - 0.5, _keeps_off(near))
    if shape == "underline":
        return pen.underline(box, seed, whole=role in ("text", "link", ""))
    if shape == "box":
        return pen.frame((x - 5, y - 5, wide + 10, high + 10), seed)
    if shape == "bracket":
        return pen.bracket(box, seed=seed)
    if shape == "strike":
        return pen.strike(box, seed)
    size = clamp(high, 18, 30)
    at = (x + wide + 8, y + (high - size) / 2)
    return (pen.tick if shape == "tick" else pen.cross)(*at, size, seed)


def _keeps_off(boxes: list[Box]) -> Callable[[list[Point]], bool]:
    """Whether the paint of a way, as a hand may move it, keeps off all of `boxes`."""
    reach = pen.REACH + pen.RING_WAVE

    def fits(way: list[Point]) -> bool:
        xs, ys = [p[0] for p in way], [p[1] for p in way]
        bounds = (min(xs) - reach, min(ys) - reach, max(xs) - min(xs) + 2 * reach, max(ys) - min(ys) + 2 * reach)
        return not any(touch(one, (px - reach, py - reach, 2 * reach, 2 * reach)) for one in boxes if touch(one, bounds) for px, py in way)
    return fits


def inked(box: Box, ink: Iterable[Stroke]) -> Box:
    """The box with the paint of what is drawn round it."""
    points = [p for one in ink for p in one.points]
    if not points:
        return box
    left, top = min(box[0], *(p[0] - pen.REACH for p in points)), min(box[1], *(p[1] - pen.REACH for p in points))
    right = max(box[0] + box[2], *(p[0] + pen.REACH for p in points))
    bottom = max(box[1] + box[3], *(p[1] + pen.REACH for p in points))
    return left, top, right - left, bottom - top


def spot(box: Box, words: tuple[float, float] | None, taken: list[Box], area: Box, under: bool = False, far: bool = False,
         ink: Iterable[Stroke] = ()) -> Spot:
    """Beside `box` for a note of `words` (its width and height), or for the pointer alone: the first free place to the right,
    below and to the left of it; else further off, with an arrow, as with `far` in any case. `area` is where it may stand, `under` whether the mark is a
    line below the thing. Measured from the paint of the mark drawn round it (`ink`), so the pointer rests off the ink."""
    x, y, wide, high = box
    ix, iy, iwide, ihigh = inked(box, ink)
    long, tall = words or (0.0, 0.0)
    # From the pointer's tip: what it and the words cover.
    left, up, right, down = -2.0, min(-1.0, WORDS_OFF[1] - tall / 2), WORDS_OFF[0] + long if words else 16.0, max(20.0, WORDS_OFF[1] + tall / 2)

    def free(tip: Point) -> bool:
        room = (tip[0] + left, tip[1] + up, right - left, down - up)
        return within(room, area) and not touch(room, (ix, iy, iwide, ihigh), 2) and not any(touch(room, one, ROOM - 2) for one in taken)

    def at(tip: Point, arrow: tuple[Point, Point] | None = None) -> Spot:
        return Spot(tip, (tip[0] + WORDS_OFF[0], tip[1] + WORDS_OFF[1]), arrow)
    beside = y + high + 5 if under else y + high / 2 - 5
    steps = [n * STEP for n in range(int((NEAR - REST) / STEP))]
    ways = ([(ix + iwide + REST + n, beside) for n in steps], [(x + min(8, wide / 4) + n, iy + ihigh + 14 + m) for m in steps[:8] for n in steps[:12]],
            [(ix - REST - right - n, beside) for n in steps])
    found = None if far else next((tip for way in ways for tip in way if free(tip)), None)
    if found:
        return at(found)
    middle = (x + wide / 2, y + high / 2)
    grid = [(area[0] + 24 * i, area[1] + 24 * j) for i in range(int(area[2] / 24)) for j in range(int(area[3] / 24))]
    grid.sort(key=lambda p: math.dist((p[0] + (left + right) / 2, p[1] + (up + down) / 2), middle))
    # Off to the lower right where there is a choice: a short way, and no word on it.
    off = [(ix + iwide + FAR[0], y + high / 2 + FAR[1]), (ix + iwide + FAR[0], y + high / 2 - FAR[1]),
           (ix - FAR[0] - right, y + high / 2 + FAR[1]), (ix - FAR[0] - right, y + high / 2 - FAR[1])]
    tip = next(filter(free, [*off, *grid]), None)
    if tip is None:
        # Nowhere is free: just outside the thing, where it covers least.
        tip = (clamp(ix + iwide + REST, area[0] - left, area[0] + area[2] - right), clamp(beside, area[1] - up, area[1] + area[3] - down))
        return at(tip)
    room = (tip[0] + left, tip[1] + up, right - left, down - up)
    return at(tip, (_edge(room, middle, 3), _edge(box, (room[0] + room[2] / 2, room[1] + room[3] / 2), ARROW_OFF)))


def _edge(box: Box, toward: Point, off: float) -> Point:
    """Where the way from the middle of a box towards a point leaves it, `off` further on."""
    x, y = box[0] + box[2] / 2, box[1] + box[3] / 2
    dx, dy = toward[0] - x, toward[1] - y
    far = math.hypot(dx, dy) or 1
    u = min((box[2] / 2 / abs(dx)) if dx else math.inf, (box[3] / 2 / abs(dy)) if dy else math.inf)
    out = min(1.0, u + off / far)
    return x + dx * out, y + dy * out
