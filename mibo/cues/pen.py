"""The pen: strokes out of a box or a few points, and the time a hand takes to draw them. Geometry and time alone, nothing of a
screen. Lengths in px at 100 %, times in seconds, angles in radians unless named otherwise.

A stroke is drawn in one gesture with the way to it: `gesture` gives the pointer's whole path, slow in curves as a hand is
(speed as the curvature to the power of -1/3), and how wide each stroke is at each of its points."""
from __future__ import annotations

import itertools
import math
from bisect import bisect_right
from collections.abc import Callable
from dataclasses import dataclass, field

Point = tuple[float, float]
Box = tuple[float, float, float, float]

INK = (0x2F, 0x6F, 0xD8)
# Only where two things must be told apart.
SECOND = (0xE0, 0x62, 0x2F)
EDGE = (0xFF, 0xFF, 0xFF)
# The pen's width, and the white edge on either side that carries the ink on dark and busy grounds.
WIDTH, RIM = 3.8, 1.6
# How far the paint reaches from a stroke's middle: half the widest press (`_press`) and the edge.
REACH = WIDTH * 1.22 / 2 + RIM
# A ring's middle keeps this far off each corner of what it rounds, so that no paint lies on the control's corners.
CLEAR = REACH + 3
# How far a hand's unevenness moves a ring (`_hand`), the squarest it is drawn, as a superellipse's power, and how far its end
# runs out past its beginning.
RING_WAVE, SQUAREST, FLICK = 0.6, 6.0, 5.5
# A stroke across what is there (`strike`) is so much of the width.
FINE = 0.62
# A stroke of fewer px is a dot, as wide throughout as the pen.
DOT = 10
# Radius a straight line still counts as bent with, px, and how much slower the pen is than the bare pointer.
STRAIGHT, DRAWING = 170.0, 0.74


def clamp(value: float, low: float, high: float) -> float:
    return min(high, max(low, value))


def mix(a: float, b: float, u: float) -> float:
    return a + (b - a) * u


def smooth(u: float) -> float:
    """From 0 to 1 with a soft start and a soft end."""
    u = clamp(u, 0, 1)
    return u * u * u * (u * (6 * u - 15) + 10)


@dataclass
class Stroke:
    """One stroke in even steps of a pixel. `end`: "flick" thins out as the pen leaves, "stop" does not. `times` and
    `widths` are the pen's at each point, once a gesture drew it."""
    points: list[Point]
    end: str = "flick"
    fine: bool = False
    times: list[float] = field(default_factory=list)
    widths: list[float] = field(default_factory=list)

    def drawn(self, t: float) -> int:
        """How many of its points the pen has passed at `t`."""
        return bisect_right(self.times, t)


# --- ways

def length(points: list[Point]) -> float:
    return sum(math.dist(a, b) for a, b in itertools.pairwise(points))


def even(points: list[Point], step: float = 1.0) -> list[Point]:
    """Points every `step` along a way, and its end."""
    out, left = [points[0]], step
    for (x, y), (bx, by) in itertools.pairwise(points):
        d = math.hypot(bx - x, by - y)
        while d >= left:
            x, y = x + (bx - x) * left / d, y + (by - y) * left / d
            out.append((x, y))
            d, left = d - left, step
        left -= d
    if math.dist(points[-1], out[-1]) > 0.4:
        out.append(points[-1])
    return out


def bezier(a: Point, b: Point, c: Point, d: Point, n: int = 48) -> list[Point]:
    out = []
    for i in range(n + 1):
        u = i / n
        v = 1 - u
        k = (v * v * v, 3 * v * v * u, 3 * v * u * u, u * u * u)
        out.append((k[0] * a[0] + k[1] * b[0] + k[2] * c[0] + k[3] * d[0],
                    k[0] * a[1] + k[1] * b[1] + k[2] * c[1] + k[3] * d[1]))
    return out


def through(points: list[Point | None]) -> list[Point]:
    """A smooth line through the points (centripetal Catmull-Rom); a None among them makes the point before it a corner."""
    if None in points:
        at = points.index(None)
        return through(points[:at]) + through([points[at - 1], *points[at + 1:]])[1:]
    if len(points) < 3:
        return list(points)
    p, out = [points[0], *points, points[-1]], [points[0]]
    for a, b, c, d in zip(p, p[1:], p[2:], p[3:]):
        t1, t2, t3 = _knots(a, b, c, d)

        def between(q: Point, r: Point, u: float, v: float, t: float) -> Point:
            return ((v - t) * q[0] + (t - u) * r[0]) / (v - u), ((v - t) * q[1] + (t - u) * r[1]) / (v - u)
        for s in range(1, 17):
            t = mix(t1, t2, s / 16)
            first, middle, last = between(a, b, 0, t1, t), between(b, c, t1, t2, t), between(c, d, t2, t3, t)
            out.append(between(between(first, middle, 0, t2, t), between(middle, last, t1, t3, t), t1, t2, t))
    return out


def _knots(*four: Point) -> tuple[float, float, float]:
    steps = [max(0.5, math.sqrt(math.dist(a, b))) for a, b in itertools.pairwise(four)]
    return steps[0], steps[0] + steps[1], sum(steps)


def rounded(points: list[Point], radius: float) -> list[Point]:
    """A way with its corners rounded."""
    out = [points[0]]
    for a, b, c in zip(points, points[1:], points[2:]):
        u, v = math.dist(a, b) or 1, math.dist(b, c) or 1
        k = min(radius, u / 2, v / 2)
        p = (b[0] + (a[0] - b[0]) * k / u, b[1] + (a[1] - b[1]) * k / u)
        q = (b[0] + (c[0] - b[0]) * k / v, b[1] + (c[1] - b[1]) * k / v)
        out += bezier(p, (mix(p[0], b[0], 0.6), mix(p[1], b[1], 0.6)), (mix(q[0], b[0], 0.6), mix(q[1], b[1], 0.6)), q, 14)
    return [*out, points[-1]]


def heading(points: list[Point], end: bool = False) -> Point:
    """The direction a way sets off in, or with `end` arrives in."""
    p = even(points)
    a, b = (p[max(0, len(p) - 6)], p[-1]) if end else (p[0], p[min(len(p) - 1, 5)])
    d = math.dist(a, b) or 1
    return (b[0] - a[0]) / d, (b[1] - a[1]) / d


def _sharpest(points: list[Point]) -> float:
    """The sharpest turn on a way, over any 12 px of it."""
    p, most = even(points, 6), 0.0
    for a, b, c in zip(p, p[1:], p[2:]):
        turn = abs(math.atan2(c[1] - b[1], c[0] - b[0]) - math.atan2(b[1] - a[1], b[0] - a[0]))
        most = max(most, min(turn, math.tau - turn))
    return most


def flight(a: Point, b: Point, into: Point | None = None, out: Point | None = None) -> list[Point]:
    """A bent way through the air from `a` to `b`, arriving in the direction `into`. It sets off in the direction `out`, else
    to the side from which the arrival is the gentlest turn."""
    d = math.dist(a, b) or 1
    ux, uy = (b[0] - a[0]) / d, (b[1] - a[1]) / d
    ix, iy = into or (ux, uy)
    k, m = d * 0.36, clamp(d * 0.42, 14, 120) if into else d * 0.3

    def way(o: Point) -> list[Point]:
        return bezier(a, (a[0] + o[0] * k, a[1] + o[1] * k), (b[0] - ix * m, b[1] - iy * m), b, 60)

    def side(turn: float) -> list[Point]:
        c, s = math.cos(turn), math.sin(turn)
        return way((ux * c - uy * s, ux * s + uy * c))
    if out:
        return way(out)
    if not into:
        return side(math.copysign(0.3, ux or 1))
    return min((side(turn) for turn in (0.75, -0.75, 0.3, -0.3)), key=_sharpest)


# --- strokes

def _hand(points: list[Point], seed: float, most: float) -> list[Point]:
    """A hand's own unevenness: two slow waves across the way, never more than `most`."""
    p = even(points)
    n = len(p)
    first, second = (((seed * 9301 + k * 49297) % 233280) / 233280 * math.tau for k in (1, 2))
    high, out = min(most, n / 90), []
    for i, (x, y) in enumerate(p):
        a, b = p[max(0, i - 3)], p[min(n - 1, i + 3)]
        d = math.dist(a, b) or 1
        w = high * (0.62 * math.sin(i / 24 + first) + 0.38 * math.sin(i / 11 + second)) * min(1, i / 12, (n - 1 - i) / 12)
        out.append((x - (b[1] - a[1]) / d * w, y + (b[0] - a[0]) / d * w))
    return out


def stroke(points: list[Point], end: str = "flick", seed: float = 1, wave: float = 0.8, fine: bool = False) -> Stroke:
    return Stroke(_hand(points, seed, wave), end, fine)


def circle(box: Box, seed: int = 1, room: float = math.inf, fits: Callable[[list[Point]], bool] = lambda way: True) -> list[Stroke]:
    """Round something: from the upper left over the top, once about and past its beginning, away to the right. Its paint
    keeps off the box's corners (CLEAR). Past `room`, half the way to a neighbour, or where `fits` finds its paint on one, it
    hugs the box, squarer; where that cannot keep off the corners either, it is drawn small and round as ever."""
    x, y, w, h = box
    wide = clamp(w / h - 1, 0, 2)
    begins, turn, tilt = -152 + (seed % 3) * 7, 426 + (seed % 2) * 9, math.radians(-3 + seed % 3)
    corners = [(x + dx, y + dy) for dx in (0, w) for dy in (0, h)]

    def ring(pad: float, power: float, flick: float = FLICK) -> list[Point]:
        rx, ry, squarer = w / 2 + pad * (1.15 + 0.35 * wide), h / 2 + pad * (1 + 0.12 * wide), 2 / power
        points = []
        for i in range(161):
            u = i / 160
            a = math.radians(begins + turn * u)
            late, early = max(0, u - 0.82) / 0.18, max(0, 0.2 - u) / 0.2
            grow = flick * late * late - 2.2 * early
            c, s = math.cos(a), math.sin(a)
            px = (rx + grow) * math.copysign(abs(c) ** squarer, c) + 1.2 * math.sin(u * 3.1)
            py = (ry + grow) * math.copysign(abs(s) ** squarer, s)
            points.append((x + w / 2 + px * math.cos(tilt) - py * math.sin(tilt), y + h / 2 + px * math.sin(tilt) + py * math.cos(tilt)))
        return points

    def clear(pad: float, power: float, flick: float = FLICK) -> bool:
        way = ring(pad, power, flick)
        return all(_inside(corner, way) and _off(corner, way) >= CLEAR + RING_WAVE for corner in corners)
    power, flick, least = 2 + 0.17 * wide, FLICK, 6 + 0.05 * min(w, h)
    pad = _least(lambda one: clear(one, power), least, least + 120)
    if pad > room or not fits(ring(pad, power)):
        # Hugging, the least ring that keeps off the corners squarest with no end out, which is where it comes nearest them.
        pad = _least(lambda one: clear(one, SQUAREST, 0), 0, min(pad, room))
        if clear(pad, SQUAREST, 0) and fits(ring(pad, SQUAREST, 0)):
            flick = _most(lambda one: fits(ring(pad, SQUAREST, one)), 0, FLICK)
            power = _least(lambda one: clear(pad, one, flick) and fits(ring(pad, one, flick)), power, SQUAREST)
        else:
            pad = min(least, room)
    return [stroke(ring(pad, power, flick), seed=seed, wave=RING_WAVE)]


def _least(holds: Callable[[float], bool], low: float, high: float) -> float:
    """The least value from `low` to `high` that `holds`, which holds for all above it; `high` when none does. By halving: the
    ring's turns and tilt leave no closed form."""
    if holds(low):
        return low
    for _ in range(14):
        middle = (low + high) / 2
        low, high = (low, middle) if holds(middle) else (middle, high)
    return high


def _most(holds: Callable[[float], bool], low: float, high: float) -> float:
    """The greatest value from `low` to `high` that `holds`, which holds for all below it; `low` when none does."""
    if holds(high):
        return high
    for _ in range(14):
        middle = (low + high) / 2
        low, high = (middle, high) if holds(middle) else (low, middle)
    return low


def _off(p: Point, way: list[Point]) -> float:
    """How far a point is from a way, to its nearest segment."""
    i = min(range(len(way)), key=lambda k: math.dist(p, way[k]))
    best = math.dist(p, way[i])
    for a, b in itertools.pairwise(way[max(0, i - 1):i + 2]):
        dx, dy = b[0] - a[0], b[1] - a[1]
        u = clamp(((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy or 1), 0, 1)
        best = min(best, math.dist(p, (a[0] + dx * u, a[1] + dy * u)))
    return best


def _inside(p: Point, way: list[Point]) -> bool:
    """Whether a way goes all about a point."""
    turned = sum(math.remainder(math.atan2(b[1] - p[1], b[0] - p[0]) - math.atan2(a[1] - p[1], a[0] - p[0]), math.tau)
                 for a, b in itertools.pairwise(way))
    return abs(turned) > math.tau * 0.98


def underline(box: Box, seed: int = 1, whole: bool = False) -> list[Stroke]:
    """Under something, hanging a little in the middle: of a control only its end, of a text the `whole`."""
    x, y, w, h = box
    long = w + 6 if whole else clamp(w * 0.36, min(w, 24), 92)
    right = x + w / 2 + long / 2 if whole or w < 60 else x + w - 8
    by = y + h + 5.5
    return [stroke(bezier((right - long, by + 0.6), (right - long * 0.66, by + 2.6), (right - long * 0.3, by + 2.2),
                          (right, by - 0.8)), seed=seed, wave=0.5)]


def arrow(a: Point, b: Point, bow: float = 0.16, seed: int = 1) -> list[Stroke]:
    """One bowed line, and its head in one turn of the pen."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    nx, ny = dy * bow, -dx * bow
    way = bezier(a, (a[0] + dx * 0.34 + nx * 1.15, a[1] + dy * 0.34 + ny * 1.15),
                 (a[0] + dx * 0.74 + nx * 1.05, a[1] + dy * 0.74 + ny * 1.05), b)
    return [stroke(way, "stop", seed, 0.35), _head(way, seed)]


def route(points: list[Point], seed: int = 1, radius: float = 30) -> list[Stroke]:
    """An arrow along a way of one's own points."""
    way = rounded(points, radius)
    return [stroke(way, "stop", seed, 0.9), _head(way, seed)]


def _head(way: list[Point], seed: int) -> Stroke:
    p = even(way)
    tip, back = p[-1], p[max(0, len(p) - 12)]
    a, long = math.atan2(tip[1] - back[1], tip[0] - back[0]), clamp(9.5 + len(p) * 0.03, 11, 19)

    def barb(turn: float, part: float) -> Point:
        way = a + math.radians(turn)
        return tip[0] - math.cos(way) * long * part, tip[1] - math.sin(way) * long * part
    return stroke([barb(34, 1), tip, barb(-30, 0.92)], "stop", seed, 0.15)


def tick(x: float, y: float, size: float = 20, seed: int = 1) -> list[Stroke]:
    return written([[(0, 0.52), (0.16, 0.66), (0.34, 0.94), None, (0.58, 0.42), (1.06, -0.04)]], x, y, size, seed, 0.3)


def cross(x: float, y: float, size: float = 20, seed: int = 1) -> list[Stroke]:
    def line(*four: Point) -> list[Point]:
        return bezier(*((x + a * size, y + b * size) for a, b in four))
    return [stroke(line((0, 0), (0.3, 0.26), (0.66, 0.7), (1, 1.02)), seed=seed, wave=0.3),
            stroke(line((1.02, 0.02), (0.72, 0.3), (0.36, 0.62), (-0.02, 1)), seed=seed + 1, wave=0.3)]


def strike(box: Box, seed: int = 1) -> list[Stroke]:
    x, y, w, h = box
    return [stroke(bezier((x - 5, y + h * 0.58), (x + w * 0.3, y + h * 0.46), (x + w * 0.7, y + h * 0.6), (x + w + 7, y + h * 0.42)),
                   seed=seed, wave=0.6, fine=True)]


def bracket(box: Box, left: bool = False, seed: int = 1) -> list[Stroke]:
    """Along several lines, on their right, or on their left."""
    x, y, w, h = box
    side = -1 if left else 1
    e, m, d = (x - 9 if left else x + w + 9), y + h / 2, 7 * side
    return [stroke(through([(e - d * 0.5, y - 2), (e + d * 0.7, y + 5), (e + d * 0.9, y + h * 0.26), (e + d, m - 7), (e + d * 2.2, m), None,
                            (e + d, m + 7), (e + d * 0.9, y + h * 0.74), (e + d * 0.7, y + h - 5), (e - d * 0.5, y + h + 2)]),
                   seed=seed, wave=0.4)]


def frame(box: Box, seed: int = 1) -> list[Stroke]:
    """A box in one go, past its first corner."""
    x, y, w, h = box
    return [stroke(rounded([(x + 2, y + 5), (x, y + h), (x + w, y + h + 1), (x + w + 1, y), (x - 5, y - 1)], 5), seed=seed, wave=0.9)]


def line(points: list[Point], seed: int = 1) -> list[Stroke]:
    return [stroke(through(points), seed=seed)]


def written(glyph: list[list[Point | None]], x: float, y: float, tall: float, seed: int = 1, wave: float = 0.2) -> list[Stroke]:
    """A character from its strokes in a box of 1 (letters.py), its upper left at (x, y)."""
    return [stroke(through([p and (x + p[0] * tall, y + p[1] * tall) for p in one]), seed=seed + i, wave=wave)
            for i, one in enumerate(glyph)]


# --- time

@dataclass
class Gesture:
    """The pointer's whole way: where it is at which time, and the strokes it draws on it."""
    points: list[Point]
    times: list[float]
    strokes: list[Stroke]

    @property
    def lasts(self) -> float:
        return self.times[-1]

    def at(self, t: float) -> Point:
        i = bisect_right(self.times, t)
        if i in (0, len(self.times)):
            return self.points[0 if i == 0 else -1]
        a, b, since, until = self.points[i - 1], self.points[i], self.times[i - 1], self.times[i]
        u = (t - since) / (until - since)
        return mix(a[0], b[0], u), mix(a[1], b[1], u)


def gesture(start: Point, strokes: list[Stroke], rest: Point | None = None, out: Point | None = None) -> Gesture:
    """From where the pointer is, through all strokes, to where it rests (after the last stroke, when `rest` is None)."""
    parts: list[tuple[list[Point], Stroke | None]] = []
    at, toward = start, out
    for n, one in enumerate(strokes):
        first = one.points[0]
        hop = math.dist(first, at)
        if hop > 1:
            parts.append(([at, first] if n and hop < 60 else flight(at, first, heading(one.points), toward), None))
        parts.append((one.points, one))
        at, toward = one.points[-1], heading(one.points, end=True)
    if rest and strokes:
        far = math.dist(rest, at) * 0.5
        parts.append((bezier(at, (at[0] + toward[0] * far, at[1] + toward[1] * far), (rest[0] - (rest[0] - at[0]) * 0.18, rest[1] - 5),
                             rest), None))
    elif rest:
        parts.append((flight(at, rest, None, toward), None))
    air, ink = (sum(length(way) for way, drawn in parts if bool(drawn) is by_pen) for by_pen in (False, True))
    # Big ones are drawn faster, so that all feel alike.
    points, times, speeds, owners = _timed(parts, 0.3 + 0.0125 * math.sqrt(air) + 0.021 * math.sqrt(ink))
    for one in strokes:
        mine = [i for i, owner in enumerate(owners) if owner is one]
        one.points = [points[i] for i in mine]
        one.times = [times[i] for i in mine]
        one.widths = _press(one, [speeds[i] for i in mine])
    return Gesture(points, times, strokes)


def _timed(parts: list[tuple[list[Point], Stroke | None]], lasts: float) -> tuple[list[Point], list[float], list[float], list]:
    points: list[Point] = []
    owners: list[Stroke | None] = []
    for n, (way, owner) in enumerate(parts):
        steps = even(way)[1 if n else 0:]
        points += steps
        owners += [owner] * len(steps)
    n, near = len(points), 5
    turns = [0.0] * n
    for i in range(near, n - near):
        (ax, ay), (bx, by), (cx, cy) = points[i - near], points[i], points[i + near]
        turn = abs(math.atan2(cy - by, cx - bx) - math.atan2(by - ay, bx - ax))
        turns[i] = min(turn, math.tau - turn) / near
    starts, ends = max(14, n * 0.16), max(26, n * 0.36)
    speeds = [(curve + 1 / STRAIGHT) ** (-1 / 3) * (DRAWING if owner else 1) * min(1, ((i + 1) / starts) ** 0.55)
              * min(1, ((n - i) / ends) ** 0.6) for i, (curve, owner) in enumerate(zip(_soft(turns, 4), owners))]
    speeds = _soft(_soft(speeds, 8), 8)
    times = [0.0]
    for a, b in itertools.pairwise(speeds):
        times.append(times[-1] + 2 / (a + b))
    whole = times[-1] or 1
    return points, [t * lasts / whole for t in times], speeds, owners


def _soft(values: list[float], reach: int) -> list[float]:
    """Each value the mean of those within `reach` of it."""
    sums = [0.0]
    for value in values:
        sums.append(sums[-1] + value)
    n = len(values)
    return [(sums[min(n, i + reach + 1)] - sums[max(0, i - reach)]) / (min(n, i + reach + 1) - max(0, i - reach)) for i in range(n)]


def _press(one: Stroke, speeds: list[float]) -> list[float]:
    """How wide the pen is at each point: a light touch down, thicker where it is slow, thin where it leaves."""
    n, top = len(speeds), max(speeds)
    if n < DOT:
        return [WIDTH] * n
    tail, out = min(26, n * 0.3), []
    for i, speed in enumerate(speeds):
        down = 0.5 + 0.5 * min(1, i / 7) ** 0.7
        left = min(1, (n - 1 - i) / tail)
        off = 0.3 + 0.7 * left ** 0.75 if one.end == "flick" else 0.86 + 0.14 * left
        out.append(WIDTH * (1.22 - 0.34 * speed / top) * down * off * (FINE if one.fine else 1))
    return out
