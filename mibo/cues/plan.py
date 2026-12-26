"""Where the pointer is at each moment: a `Scene` takes cues (`point`, `left`) and `frame(now)` gives the pointer to
show. Times in seconds, sizes in px at 100 % times `scale`. Motion follows Material's small desktop moves (150 to 400 ms,
eased, no bounce); with `still` (system animations off) the pointer stands at the point, with no glide and no fade."""
from __future__ import annotations

import math
from dataclasses import dataclass

POINTER = (0x2F, 0x6F, 0xD8)

# Seconds. A glide takes longer the farther it goes, between the two.
GLIDE_S = (0.15, 0.38)
GLIDE_FAR = 600.0
FADE_IN_S = 0.15
FADE_OUT_S = 0.22
# What was pressed has left its place: the pointer over it goes almost at once.
LEAVE_S = 0.1
# How long the pointer stays after its last move.
LINGER_S = 1.6

# Px at 100 %.
POINTER_BOX = 34          # its picture; its tip is POINTER_TIP in from the top left
POINTER_TIP = 5
ENTER_FROM = 36           # where a pointer not yet shown comes in from, down and right of its first point


@dataclass(frozen=True)
class Sprite:
    """The pointer at one moment: the top left and the side of its picture in stage px, its opacity, and the scale it is
    drawn at."""
    x: int
    y: int
    side: int
    alpha: float
    scale: float


def ease(t: float) -> float:
    """cubic-bezier(.45, 0, .2, 1), the pointer's curve: y at time t."""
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


@dataclass
class Scene:
    scale: float = 1.0
    still: bool = False
    # Where the pointer came from and goes, when it set off and arrives, when it was first shown, until when it stays.
    _from: tuple[float, float] | None = None
    _to: tuple[float, float] | None = None
    _off: float = 0.0
    _arrive: float = 0.0
    _shown: float = 0.0
    _until: float = 0.0

    # --- cues

    def point(self, x: float, y: float, now: float) -> None:
        """The pointer glides to a point, where something is pressed or written, and rests there."""
        here = self.pointer_at(now)
        if here is None or now >= self._until:
            # Not on screen: it comes in from just beside the point.
            here, self._shown = (x + ENTER_FROM * self.scale, y + ENTER_FROM * self.scale), now
        self._from, self._to, self._off = here, (x, y), now
        self._arrive = now if self.still else now + glide_s(math.dist(here, (x, y)), self.scale)
        self._until = self._arrive + LINGER_S

    def left(self, now: float) -> None:
        """What was pressed is no longer at its point (the page moved, or another came): the pointer does not stay."""
        self._until = min(self._until, now + LEAVE_S)

    def clear(self) -> None:
        """Off at once (the run ended, or the person took the page): the next pointer comes in anew."""
        self._from = self._to = None
        self._until = 0.0

    # --- what shows

    def live(self, now: float) -> bool:
        """Whether the pointer is still to be shown at or after `now`."""
        return self._until > now

    def pointer_at(self, now: float) -> tuple[float, float] | None:
        if self._to is None or now >= self._arrive:
            return self._to
        k = ease((now - self._off) / (self._arrive - self._off))
        return (self._from[0] + (self._to[0] - self._from[0]) * k, self._from[1] + (self._to[1] - self._from[1]) * k)

    def frame(self, now: float) -> Sprite | None:
        at = self.pointer_at(now)
        if at is None or not self.live(now):
            return None
        tip = round(POINTER_TIP * self.scale)
        alpha = 1.0 if self.still else min(1.0, (now - self._shown) / FADE_IN_S, (self._until - now) / FADE_OUT_S)
        return Sprite(round(at[0]) - tip, round(at[1]) - tip, round(POINTER_BOX * self.scale), alpha, self.scale)
