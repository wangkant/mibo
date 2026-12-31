"""What the character shows on the person's screen for the turn under way (showing.py), on the app's side: the marks the model
asked for bound to the controls of its latest look, the pill beside them, and how it ended.

Nothing here changes a window, so nothing here is asked. Two things are held all the same: no word of the model's stands at a
control that costs money, where the app's own does, and nothing is drawn over what a secret field holds."""
from __future__ import annotations

import time

from mibo.cues.pen import even
from mibo.cues.slate import Slate
from mibo.desk.showing import Around, Showing, Step
from mibo.desk.thing import Thing, readable, texts
from mibo.safety import cardwait
from mibo.see import drawn
from mibo.system import heldkeys, win32
from mibo.text import i18n
from mibo.text.money import SUM
from mibo.text.pagewords import clip, quote
from mibo.web import gate

# How long one request of the service waits for an end.
WAIT_S = 20.0
# A box on the picture is a control where they share this much.
SAME = 0.5
# How long the pill has to come up.
PILL_S = 0.8
# How long the first mark is waited for.
DRAWN_S = 4.0
# How often a button of a page is looked at for the words it shows [own choice].
DRAWN_LOOKS = 2
# What a press on may cost; and what is drawn with the name it goes by, as a field is not, which shows what it holds.
PRESSED = {"button", "link", "menuitem", "clickable"}
NAMED = PRESSED | {"tab", "treeitem", "listitem", "row", "checkbox", "radio"}


class Unfit(Exception):
    """A mark that cannot be drawn; why, for the model."""


class Beside(Around):
    """The pill and the turn beside what is shown, as the pill reads a run (window/pill.Pill)."""
    waiting, halted, point = False, "", None

    def __init__(self, guide: Guide, hwnd: int, drawing: bool, lang: str):
        self.guide, self.hwnd, self.drawing, self.lang = guide, hwnd, drawing, lang
        self.pill = guide.desk.pill
        self.turn = cardwait.turn_of(guide.desk.workspace)
        if self.pill is not None:
            self.pill.begin(self)
            self.pill.make_room()

    def come(self) -> None:
        """The pill on the screen, out of which the pointer flies: waited for a moment, and done without."""
        end = time.monotonic() + PILL_S
        while self.pill is not None and self.pill.box() is None and time.monotonic() < end:
            self.pill.follow(self)
            time.sleep(0.03)

    def box(self):
        return self.pill.box() if self.pill is not None else None

    def window(self) -> int:
        return self.pill.hwnd if self.pill is not None and self.pill.out else 0

    def clear(self, x: int, y: int) -> None:
        if self.pill is not None and self.pill.covers(x, y):
            self.point = (x, y)
            self.pill.follow(self, wait=True)

    def on(self) -> bool:
        """A step waits while its turn goes on and nothing they wrote since is waiting for it; a drawing stays until the next
        request."""
        if self.drawing:
            return cardwait.turn_of(self.guide.desk.workspace) in (self.turn, ("", ""))
        return self.guide.desk.turn_on(self.turn[0]) and not self.guide.desk.workspace.in_line()

    def follow(self, showing: Showing) -> None:
        if self.pill is None:
            return
        if showing.ended:
            (self.pill.wiped if self.drawing else self.pill.leave)(self)
        else:
            self.pill.follow(self)

    def say(self, key: str) -> str:
        return i18n.t(f"showing.{key}", self.lang)

    # --- the pill's own words and presses

    def state(self) -> dict:
        showing = self.guide.showing
        # `status`: how its turn ended, for a drawing that stands on after it.
        return {"on": "show", "drawing": self.drawing, "status": "done", "doing": showing.steps[showing.at].words if showing is not None else ""}

    def stop(self, why: str = "", detail: str = "") -> None:
        self.guide.off("wiped")

    def go(self) -> None:
        """The key beside the words: "do it for me" in a lesson, "wipe" beside a drawing."""
        self.guide.off("wiped" if self.drawing else "hand")


class Guide:
    def __init__(self, desk):
        self.desk = desk
        self.showing: Showing | None = None
        self.around: Beside | None = None
        self.slate = Slate(under=lambda: self.around.window() if self.around is not None else 0)

    def view(self, hwnd: int, tab: str = ""):
        """The latest look at a window, of a page (a tab of it) or a program: its controls by their refs."""
        seen = self.desk.pages.get((hwnd, tab)) or self.desk.peeks.get(hwnd)
        return seen.view if seen is not None else None

    def show(self, hwnd: int, asked: list[dict], together: bool, scale: str, lang: str, tab: str = "") -> dict:
        """The marks on the screen: {"status": "ok"}, or why there are none."""
        view = self.view(hwnd, tab)
        if view is None or not win32.alive(hwnd):
            return {"status": "unseen"}
        page = self.desk.pages.get((hwnd, tab))
        if page is not None:
            # Marks stand over the tab they are about, which is brought in front of them to be shown.
            with view.sight:
                if not page.in_front(showing=True):
                    return {"status": "unseen"}
            # Brought in front of them, it is a page shown to them: no other tab takes its place this turn.
            self.desk.kept.add((hwnd, page.view.worked))
        try:
            steps = [self._step(view, one, scale, lang, n + 1) for n, one in enumerate(asked)]
        except Unfit as why:
            return {"status": "unfit", "line": str(why)}
        self.off("over")
        if self.showing is not None:
            # What stood before is taken off before anything new is drawn.
            self.showing.thread.join(DRAWN_S)
        if win32.minimized(hwnd):
            win32.restore(hwnd)
        self.around = Beside(self, hwnd, together, lang)
        self.around.come()
        if win32.top_of(win32.foreground()) != hwnd:
            heldkeys.over()
            win32.give_back(hwnd)
            # The window comes up under the marks, not over them.
            time.sleep(0.25)
        self.showing = Showing(steps, together=together, taken=readable(view), slate=self.slate, around=self.around)
        self.showing.start()
        self.showing.shown.wait(DRAWN_S)
        return {"status": "ok", "unseen": [n + 1 for n, one in enumerate(steps) if together and not one.thing.visible]}

    def wait(self, seconds: float = WAIT_S) -> dict:
        showing = self.showing
        if showing is None:
            return {"status": "over", "done": 0}
        return {"status": showing.wait(seconds), "done": showing.done}

    def off(self, how: str) -> None:
        """What is shown goes: wiped by the person, over, or handed to the character's own hands."""
        if self.showing is not None:
            self.showing.end(how)

    # --- what the model asked for, bound to the window

    def _step(self, view, one: dict, scale: str, lang: str, number: int) -> Step:
        frame = win32.rect(view.hwnd)
        node = self._node(view, one.get("ref"), number)
        box = None
        if node is None and one.get("box"):
            box = _placed(one["box"], pictured(view), scale, number)
            node = _control_at(view, box)
            box = None if node is not None and _shared(node.rect, box) >= SAME else box
        points = [self._point(view, p, node, scale, number) for p in one.get("points") or []]
        through = [self._node(view, ref, number) for ref in one.get("through") or []]
        points += [_middle(stop.rect) for stop in through]
        draw = one.get("draw") or ("route" if len(points) > 1 else "")
        words = " ".join(str(one.get("say") or "").split())
        if (draw in ("line", "route") and len(points) < 2) or (draw == "arrow" and len(points) == 1):
            raise Unfit(f"mark {number}: a {draw} needs two points or refs at least")
        if draw == "write" and not words:
            raise Unfit(f"mark {number}: write needs the words in say")
        if node is None and not box and not points:
            raise Unfit(f"mark {number}: say where: a ref of your latest look" + (" or a box on its picture" if scale else ""))
        held = [n.rect for n in view.nodes.values() if _secret(view, n)]
        if len(points) > 1 and any(_inside(p, one) for p in even(points, 4) for one in held):
            raise Unfit(f"mark {number}: it would lie over what a password field holds: end it beside the field")
        bound = node or _nearest(view, points[0] if points else _middle(box))
        thing = Thing(bound, getattr(bound, "top", 0) or view.hwnd, _role(view, bound), bound is not None and _secret(view, bound),
                      points or (_corners(box) if box else None), getattr(view, "fresh", None))
        thing.refresh()
        if thing.now is None:
            raise Unfit(f"mark {number}: {quote(clip(thing.name, 40))} is gone since your look: look again")
        meant = list({id(n): n for n in (node, *through, *_marked(view, box, points)) if n is not None}.values())
        shows = [self._shows(view, one, number) for one in meant]
        if not (frame[2] - frame[0]):
            raise Unfit("the window is not on the screen")
        return Step(thing, draw, self._words(view, meant, words, lang, shows), box, points, one.get("second") is True)

    def _shows(self, view, node, number: int) -> str:
        """The words a page draws on a control they are shown: one that shows other words than it is called by is not
        pointed out under its false name."""
        hands = next((one for one in self.desk.pages.values() if one.view is view), None)
        if hands is None or _role(view, node) not in NAMED:
            return ""
        seen = hands.acts.drawn(node, _role(view, node), DRAWN_LOOKS)
        if seen.found == drawn.OTHER and seen.words:
            raise Unfit(f"mark {number}: the page calls it {quote(clip(node.name, 40))} but it shows {quote(clip(seen.words, 60))}: it is not "
                        "pointed out as what it is called. Tell them what it shows")
        return seen.words

    @staticmethod
    def _node(view, ref, number: int):
        if ref is None:
            return None
        node = view.nodes.get(ref)
        if node is None:
            raise Unfit(f"mark {number}: [{ref}] is not in your latest look: look again and take its ref from there")
        return node

    @staticmethod
    def _point(view, point: list, node, scale: str, number: int) -> tuple[float, float]:
        """A point of a sketch: of 1000 across the control it belongs to, else on the picture."""
        if node is not None:
            x, y, wide, high = node.rect
            return x + point[0] / 1000 * wide, y + point[1] / 1000 * high
        return _placed([*point, *point], pictured(view), scale or "norm", number)[:2]

    @staticmethod
    def _words(view, meant: list, words: str, lang: str, shows: list[str]) -> str:
        """The note's words: the model's, but where the mark stands at a control that costs money, where the app says what it is.
        `shows`: what is drawn on each."""
        costs = any(_role(view, node) in PRESSED and (
            SUM.search(f"{node.name} {seen}") or (gate.secret(str(getattr(view, "url", ""))) and SUM.search(" ".join(_beside(view, node)))))
            for node, seen in zip(meant, shows))
        return i18n.t("showing.costs", lang) if words and costs else words


def pictured(view) -> tuple[tuple[float, float], tuple[int, int], float]:
    """Of the picture a look sends: where it begins on the screen, its size there, and its px to one of the screen."""
    left, top, right, bottom = win32.rect(view.hwnd)
    most = 1024
    page = getattr(getattr(view, "shell", None), "doc", None)
    if page is not None:
        # PageView.picture: the page alone.
        x, y, wide, high = page.rect
        left, top, right, bottom, most = max(left, x), max(top, y), min(right, x + wide), min(bottom, y + high), 1280
    return (left, top), (right - left, bottom - top), min(1.0, most / max(1, right - left))


def _role(view, node) -> str:
    """The role the look's lines give a control."""
    named = {id(n): view.roles[i] for i, n in view.nodes.items()} if hasattr(view, "roles") else {}
    return named.get(id(node), node.role if node is not None else "")


def _secret(view, node) -> bool:
    return view.secret(node) if hasattr(view, "roles") else node.secret


def _placed(box: list, picture: tuple, scale: str, number: int) -> tuple[int, int, int, int]:
    """A box the model gave as [left, top, right, bottom] on the picture, in device px (x, y, width, height)."""
    (left, top), size, smaller = picture
    sides = [side / 1000 * size[n % 2] if scale == "norm" else side / smaller for n, side in enumerate(box)]
    if not (0 <= sides[0] <= sides[2] <= size[0] + 1 and 0 <= sides[1] <= sides[3] <= size[1] + 1):
        raise Unfit(f"mark {number}: its place lies outside the window's picture")
    return round(left + sides[0]), round(top + sides[1]), round(sides[2] - sides[0]), round(sides[3] - sides[1])


def _corners(box: tuple) -> list[tuple[float, float]]:
    return [(box[0], box[1]), (box[0] + box[2], box[1] + box[3])]


def _middle(box: tuple) -> tuple[float, float]:
    return box[0] + box[2] / 2, box[1] + box[3] / 2


def _inside(point: tuple, box: tuple) -> bool:
    return box[0] <= point[0] < box[0] + box[2] and box[1] <= point[1] < box[1] + box[3]


def _shared(a: tuple, b: tuple) -> float:
    """What two boxes share of both together."""
    wide, high = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]), min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    both = max(0, wide) * max(0, high)
    return both / (a[2] * a[3] + b[2] * b[3] - both or 1)


def _control_at(view, box: tuple):
    """The control a box on the picture means: the one it shares most with, where that is enough."""
    best = max(view.nodes.values(), key=lambda n: _shared(n.rect, box), default=None)
    return best if best is not None and _shared(best.rect, box) >= SAME else None


def _marked(view, box: tuple | None, points: list) -> list:
    """The controls a mark stands at by its place: the smallest each end of it or its middle lies in, else the only one it goes round."""
    ends = [points[0], points[-1]] if points else [_middle(box)] if box else []
    nodes = [n for n in view.nodes.values() if n.rect[2]]
    found = [min(at, key=lambda n: n.rect[2] * n.rect[3]) for end in ends if (at := [n for n in nodes if _inside(end, n.rect)])]
    held = [n for n in nodes if box and box[0] <= n.rect[0] and box[1] <= n.rect[1] and n.rect[0] + n.rect[2] <= box[0] + box[2]
            and n.rect[1] + n.rect[3] <= box[1] + box[3]]
    return found or held[:len(held) == 1]


def _nearest(view, point: tuple):
    """What a place of a page is bound to: the smallest control it lies in, else the nearest, which a scroll takes along."""
    def off(node) -> tuple:
        x, y, wide, high = node.rect
        return (max(x - point[0], point[0] - x - wide, 0) + max(y - point[1], point[1] - y - high, 0), wide * high)
    return min((n for n in view.nodes.values() if n.rect[2]), key=off, default=None)


def _beside(view, node) -> list[str]:
    """The texts of the window nearest to a control."""
    x, y = _middle(node.rect)
    near = sorted(texts(view), key=lambda t: abs(_middle(t[1])[1] - y) * 2 + abs(_middle(t[1])[0] - x))
    return [text for text, _ in near[:14]]
