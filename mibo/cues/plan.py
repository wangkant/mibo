"""What is on screen at each moment: the marks of the character's hands as sprites with a place and an opacity.

A `Scene` takes cues as they happen (`click`, `typing`, `reading`), in px of its stage with the time they came, and
`frame(now)` gives the sprites to show then; nothing here draws or knows a system. Times are in seconds, sizes in
px at 100 % times the scene's `scale`.

Motion follows Material's guidance for small moves on a desktop (150 to 400 ms, an eased curve, nothing that
bounces); the amounts are [own choice], kept low: one hue, thin lines, each mark gone by itself. With `still` (the
system's animations are off, as prefers-reduced-motion tells a page) only the outline shows, with no fade.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

# The README top picture's pointer, and its lighter line for rings, outlines and the band (tools/readme_hero.py).
POINTER = (0x2F, 0x6F, 0xD8)
LINE = (0x4F, 0x8E, 0xF7)
GLOW = (0x9C, 0xC8, 0xFF)

# Seconds. A glide takes longer the farther it goes, between the two.
GLIDE_S = (0.15, 0.38)
GLIDE_FAR = 600.0
RIPPLE_S = 0.42
FADE_IN_S = 0.15
FADE_OUT_S = 0.22
# How long an outline stays after its action, and the pointer after its last move.
HOLD_S = 1.1
LINGER_S = 1.6
INK_S = 0.45
SCAN_S = 0.6
# A second band is not drawn while one crosses.
SCAN_APART_S = 2.0

# Px at 100 %.
POINTER_BOX = 34          # the sprite; its tip is POINTER_TIP in from the top left
POINTER_TIP = 5
REST_IN = 10              # the pointer rests at least this far inside a control's right edge
ENTER_FROM = 36           # where a pointer not yet shown comes in from, down and right of its first point
RIPPLE_R = (5.0, 20.0)
RIPPLE_W = (2.0, 1.2)
RIPPLE_ALPHA = 0.6
OUTLINE_OUT = 3           # the outline stands this far outside the control
OUTLINE_PAD = 4           # room for its halo
OUTLINE_ALPHA = 0.9
OUTLINE_RADIUS = 4       # of a control whose own corners are not known
INK_HIGH = 10
BAND_WIDE = 110
BAND_ALPHA = 0.9


@dataclass(frozen=True)
class Sprite:
    """One mark at one moment: its kind ("pointer", "ripple", "outline", "ink", "band"), its box in stage px, its
    opacity, and `shape`, what its drawing depends on besides its size. `left` and `wide` cut the band where it
    passes the edge of what is read."""
    kind: str
    x: int
    y: int
    w: int
    h: int
    alpha: float
    shape: tuple = ()
    left: int = 0
    wide: int = 0


def ease(t: float) -> float:
    """cubic-bezier(.45, 0, .2, 1), the README picture's curve for the pointer: y at time t."""
    t = min(1.0, max(0.0, t))
    x1, y1, x2, y2 = 0.45, 0.0, 0.2, 1.0
    u = t
    for _ in range(8):
        x = 3 * (1 - u) ** 2 * u * x1 + 3 * (1 - u) * u * u * x2 + u ** 3 - t
        slope = 3 * (1 - u) ** 2 * x1 + 6 * (1 - u) * u * (x2 - x1) + 3 * u * u * (1 - x2)
        if abs(slope) < 1e-6:
            break
        u = min(1.0, max(0.0, u - x / slope))
    return 3 * (1 - u) ** 2 * u * y1 + 3 * (1 - u) * u * u * y2 + u ** 3


def glide_s(dist: float, scale: float = 1.0) -> float:
    short, long = GLIDE_S
    return short + (long - short) * min(1.0, dist / (GLIDE_FAR * scale))


def rest(x: float, y: float, box: tuple, scale: float = 1.0) -> tuple[float, float]:
    """Where the pointer comes to rest for a press at (x, y) on a control: toward the control's right and a little
    low, past its words, as the README picture's pointer lands; never off the control, and never left of the press."""
    bx, by, wide, high = box[:4]
    return max(x, bx + wide - max(REST_IN * scale, min(0.2 * wide, 2.6 * REST_IN * scale))), max(y, by + 0.6 * high)


def within(box: tuple, area: tuple) -> tuple | None:
    """The part of a control's box (x, y, wide, high[, radius]) inside `area`, what the stage shows of it; None when
    all of it is out of view. A field longer than the view is outlined as far as it shows, so no mark's picture
    grows past the screen."""
    x, y, wide, high = box[:4]
    left, top = max(x, area[0]), max(y, area[1])
    right, bottom = min(x + wide, area[0] + area[2]), min(y + high, area[1] + area[3])
    if right <= left or bottom <= top:
        return None
    return (left, top, right - left, bottom - top, *box[4:])


def _envelope(now: float, start: float, end: float) -> float:
    """1 between start and end, eased in after start and out before end; 0 outside."""
    if not start <= now < end:
        return 0.0
    return min(1.0, (now - start) / FADE_IN_S, (end - now) / FADE_OUT_S)


@dataclass
class Scene:
    scale: float = 1.0
    still: bool = False
    # The pointer: where it came from and goes, when it set off and arrives, when it was first shown, until when it
    # stays.
    _from: tuple[float, float] | None = None
    _to: tuple[float, float] | None = None
    _off: float = 0.0
    _arrive: float = 0.0
    _shown: float = 0.0
    _until: float = 0.0
    _ripples: list = field(default_factory=list)
    _outline: tuple | None = None
    _ink: tuple | None = None
    _band: tuple | None = None

    # --- cues

    def click(self, x: float, y: float, box: tuple | None, now: float) -> None:
        """A press at a point, on the control whose box is given when it has one: (x, y, wide, high), and the
        radius of its corners where that is known, which the outline then follows."""
        if self.still:
            # No pointer and no ripple: the control's outline, or a ring that stays where there is none.
            if box is not None:
                self._outline = (self._boxed(box), now, now + HOLD_S)
            else:
                self._ripples = [(x, y, now, now + HOLD_S)]
            return
        if box is not None:
            x, y = rest(x, y, box, self.scale)
        here = self.pointer_at(now)
        if here is None or now >= self._until:
            # Not on screen: it comes in from just beside the point.
            here, self._shown = (x + ENTER_FROM * self.scale, y + ENTER_FROM * self.scale), now
        self._from, self._to, self._off = here, (x, y), now
        self._arrive = now + glide_s(math.dist(here, (x, y)), self.scale)
        self._until = self._arrive + LINGER_S
        self._ripples = [r for r in self._ripples if r[3] > now] + [(x, y, self._arrive, self._arrive + RIPPLE_S)]
        if box is not None:
            self._outline = (self._boxed(box), now, self._arrive + HOLD_S)

    def typing(self, box: tuple, now: float) -> None:
        """Text goes into the field whose box is given: its outline, and a line of ink drawn under it."""
        self._outline = (self._boxed(box), now, now + HOLD_S + (0 if self.still else INK_S))
        if not self.still:
            self._ink = (self._boxed(box), now, now + INK_S + FADE_OUT_S)

    def reading(self, area: tuple, now: float) -> None:
        """What is shown in `area` (x, y, wide, high) is read: a band of light crosses it once."""
        if self.still or (self._band is not None and now - self._band[1] < SCAN_APART_S):
            return
        self._band = (tuple(round(v) for v in area[:4]), now, now + SCAN_S)

    def clear(self) -> None:
        """Everything off at once (the run ended, or the person took the page): the next pointer comes in anew."""
        self._from = self._to = self._outline = self._ink = self._band = None
        self._ripples = []
        self._until = 0.0

    # --- what shows

    def live(self, now: float) -> bool:
        """Whether anything is still to be shown at or after `now`."""
        ends = [self._until if self._to is not None else 0.0, *(r[3] for r in self._ripples),
                *(part[2] for part in (self._outline, self._ink, self._band) if part is not None)]
        return any(end > now for end in ends)

    def pointer_at(self, now: float) -> tuple[float, float] | None:
        if self._to is None:
            return None
        if now >= self._arrive:
            return self._to
        k = ease((now - self._off) / (self._arrive - self._off))
        return (self._from[0] + (self._to[0] - self._from[0]) * k, self._from[1] + (self._to[1] - self._from[1]) * k)

    def frame(self, now: float) -> list[Sprite]:
        """The sprites to show at `now`, lowest first."""
        s, out = self.scale, []
        if self._band is not None and self._band[1] <= now < self._band[2]:
            (ax, ay, aw, ah), start, end = self._band
            wide = round(BAND_WIDE * s)
            x = ax - wide + round((aw + wide) * (now - start) / (end - start))
            left = max(0, ax - x)
            shown = min(x + wide, ax + aw) - (x + left)
            if shown > 0 and ah > 0:
                out.append(Sprite("band", x, ay, wide, ah, BAND_ALPHA * min(1.0, (end - now) / FADE_OUT_S),
                                  left=left, wide=shown))
        if self._outline is not None and self._outline[1] <= now < self._outline[2]:
            (bx, by, bw, bh, r), start, end = self._outline
            pad = round((OUTLINE_OUT + OUTLINE_PAD) * s)
            alpha = OUTLINE_ALPHA * (1.0 if self.still else _envelope(now, start, end))
            out.append(Sprite("outline", bx - pad, by - pad, bw + 2 * pad, bh + 2 * pad, alpha, (round(s * 100), r)))
        if self._ink is not None and self._ink[1] <= now < self._ink[2]:
            (bx, by, bw, bh, inset), start, end = self._ink
            # Along the straight part of the outline's bottom edge, between its round corners.
            drawn = max(1, round((bw - 2 * inset) * ease((now - start) / INK_S)))
            high = round(INK_HIGH * s)
            out.append(Sprite("ink", bx + inset, by + bh + round(OUTLINE_OUT * s) - high, drawn, high,
                              min(1.0, (end - now) / FADE_OUT_S), (round(s * 100),)))
        for x, y, start, end in self._ripples:
            if start <= now < end:
                k = 1.0 if self.still else (now - start) / (end - start)
                grown = 1 - (1 - k) ** 3
                r = (RIPPLE_R[0] + (RIPPLE_R[1] - RIPPLE_R[0]) * (0.4 if self.still else grown)) * s
                width = (RIPPLE_W[0] + (RIPPLE_W[1] - RIPPLE_W[0]) * grown) * s
                half = math.ceil(r + width + 1)
                out.append(Sprite("ripple", round(x) - half, round(y) - half, 2 * half, 2 * half,
                                  RIPPLE_ALPHA * (1.0 if self.still else (1 - k) ** 1.5),
                                  (round(r * 4), round(width * 4))))
        at = self.pointer_at(now)
        if at is not None and now < self._until:
            tip, side = round(POINTER_TIP * s), round(POINTER_BOX * s)
            out.append(Sprite("pointer", round(at[0]) - tip, round(at[1]) - tip, side, side,
                              _envelope(now, self._shown, self._until), (round(s * 100),)))
        return out

    def _boxed(self, box: tuple) -> tuple[int, int, int, int, int]:
        x, y, wide, high = box[:4]
        wide, high = max(1, round(wide)), max(1, round(high))
        r = box[4] if len(box) > 4 else OUTLINE_RADIUS * self.scale
        return round(x), round(y), wide, high, round(min(r, wide / 2, high / 2))
