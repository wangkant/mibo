"""How a page in the person's own browser is worked from outside: without the pointer, the keyboard or the front where the
browser lets it, else in one go once the person has been still, the front given back and none of their letters lost.
Every write is read back from the page. What an act may do is decided before it comes here (pagehands.py)."""
from __future__ import annotations

import contextlib
import itertools
import re
import time
from collections.abc import Callable

from mibo.desk import page
from mibo.desk.page import FIELDS, PageView
from mibo.see import drawn
from mibo.system import access, browser, uia, win32
from mibo.system.access import Node
from mibo.system.heldkeys import Held
from mibo.text.money import SUM
from mibo.text.pagewords import clip, quote

user32 = win32.user32
# Real input waits until the person left the keyboard and mouse alone (browser.rests), and so long at most (desk/view.py's).
IDLE_MAX_S = browser.RESTS_MAX_S
# How long an act may take to show, a front taken for it is watched for, and a list or a dialog has to open [own choice].
SHOWS_S, FRONT_S, OPENS_S = 2.0, 0.35, 1.5
# How long a box of the browser's takes to close [own choice].
CLOSES_S = 1.0
# How long a browser takes to draw a window again that comes into sight.
REDRAWN_S = 0.35
LOOKS = 5
FILES_S = 6.0
# Between a key posted and its release, and after it [own choice].
LETTER_S = 0.03
# How long a list may take to show what was chosen, and entries told after a field was written in [own choice].
TAKES_S, SLIDES_S, OFFERS = 0.8, 0.3, 12
# How much of an entry is told as an offer, its name and what is said under it [own choice: "Marie Curie — Polish-French physicist
# and chemist (1867–1934)" whole].
OFFER_CHARS = 90
# Between an entry's name and what is said under it, as it is offered.
UNDER = " — "
ENTRIES = ("listitem", "menuitem", "treeitem")
# How long a page may take to lead the keyboard away as a letter comes [own choice].
LED_S = 0.05
# How a control says that a menu, a list or a dialog of the page's own comes up for it.
POPS = re.compile(r"haspopup=(?!false)")
WM_KEYDOWN, WM_KEYUP, WM_CHAR, BM_CLICK, WM_CLOSE = 0x0100, 0x0101, 0x0102, 0x00F5, 0x0010
# In the state of a key message: a key of the grey block, not of the number pad.
EXTENDED = 1 << 24
NO_KEY = 0xE8
IDOK, FILE_NAME = 1, 1148
FILE_WINDOW = "#32770"
# UIA_E_ELEMENTNOTENABLED, by which Chromium turns down whatever is asked of a page it holds for covered.
NOT_DRAWN = -2147220992
DATE = re.compile(r"(\d{4})\D+(\d{1,2})(?:\D+(\d{1,2}))?(?!\d*:)")
TIME = re.compile(r"(\d{1,2}):(\d{2})\s*([ap])?", re.I)
# What a control shows beside it is looked for this far round it, in pixels at 100 %.
ROUND = (420, 12)
LOOKED = "[behind] its tab stands behind the page the person is looking at, which is not taken from them; nothing was done"


class Looked(uia.Refused):
    """A tab that is not brought in front, as that would take away the page the person looks at."""


class Missed(uia.Refused):
    """A quiet way the browser did not take; it is done with the window in front."""


class Acts:
    def __init__(self, view: PageView, *, halted: Callable[[], str] = lambda: "", busy: Callable[[], None] = lambda: None,
                 cue: Callable[[int, int], None] = lambda x, y: None):
        self.view, self.halted, self.busy, self.cue = view, halted, busy, cue
        # Firefox and its kin take keys sent to the window itself; Chromium only those of the window in front.
        view.pictured = self.pictured
        self.gecko = win32.class_of(view.hwnd) == page.GECKO_WINDOW
        # The list last opened is the page's own drawing, which may take nothing but the pointer (`_entries`).
        self.drawn_list = False
        # The windows there before an act: one that comes with it is Mibo's work too.
        self.known: set[int] = set()
        # The front held on after a hover, and where the pointer was before it, until `let_go`.
        self.stood: tuple[Held, tuple[int, int]] | None = None
        # The words of the page before a list was opened; None where it stood open.
        self.words: set[str] | None = None
        # Whether the list shows what was chosen in it last; the address the page went to for it, "" where it stayed; whether an entry
        # was pressed in the choice under way.
        self.took, self.moved, self.pressed = True, "", False
        # Refuses once what was judged is no longer what stands there: asked again where the person was waited for.
        self.holds: Callable[[], object] = lambda: None
        # Acts begun with the pointer or keys and quiet ones done: a step paused after one is not done again (pagehands._beside_them).
        self.carried = 0
        # What says that the next press did something, and within how many seconds (pagehands._click).
        self.proof: tuple[Callable[[], bool], float] | None = None
        # The line boxes of links that run from one line into the next, by the link and where it stood (`_wrapped`).
        self.lines: dict[tuple, list[tuple]] = {}

    # --- beside the person

    def _mine(self, hwnd: int) -> bool:
        return hwnd == self.view.hwnd or (bool(hwnd) and hwnd not in self.known and (
            win32.pid_of(hwnd) == self.view.pid or win32.exe_of(win32.pid_of(hwnd)) == win32.exe_of(self.view.pid)) and (
            win32.class_of(hwnd) != FILE_WINDOW or self._of_the_window(hwnd)))

    def _of_the_window(self, dialog: int) -> bool:
        """Whether a dialog belongs to the window worked in, and not to another of the same browser, which is the person's."""
        return win32.root_owner(dialog) == win32.root_owner(self.view.hwnd)

    def _on_its_tab(self) -> None:
        """Keys and the pointer go to the tab in front: none goes where another tab came in front of the one worked in, so that an
        act judged on one tab never lands on another. Only where several of Mibo's pages share the window: a page alone there has
        its tab in front."""
        front = self.view.front_tab() if self.view.worked and len(self.view.own) > 1 else ""
        if front and front != self.view.worked:
            raise uia.Refused("[changed] another tab of the window came in front since your look; nothing was done. Look again")

    def quietly(self, act: Callable[[], object], watch: float = FRONT_S) -> None:
        """`act` done without the front, in the tab worked in where the window has others (`on_window`)."""
        self._on_its_tab()
        self.on_window(act, watch)

    def on_window(self, act: Callable[[], object], watch: float = FRONT_S, unseen: bool = False) -> None:
        """`act` done without the front, on an element itself or a part of the window, which no tab in front takes in its place; a
        browser that takes the front all the same (a new tab, a dialog) gives it back at once, and the keys the person pressed meanwhile
        follow it. `unseen`: refused (Looked) where they are in the window, whose page it changes under their hands."""
        if win32.minimized(self.view.hwnd):
            raise uia.Refused("[failed] the window is put away: a browser takes nothing there. Nothing was done; ask them to "
                              "open it again, or open the page anew")
        self.known = set(win32.top_windows())
        front = win32.foreground()
        if self._mine(front):
            if unseen:
                raise Looked(LOOKED)
            # They are in it, or it is alone on the screen: there is no front to keep.
            self._taken(act)
            return
        locked = win32.pid_of(front) in win32.own_tree() and win32.lock_front(True)
        try:
            with Held(self._mine) as held:
                held.patient = True
                self._taken(act)
                held.patient = False
                time.sleep(watch)
        finally:
            if locked:
                win32.lock_front(False)

    def _taken(self, act: Callable[[], object]) -> None:
        """`act`, done again while the browser answers that it does nothing: a page just come into sight takes a moment to be
        drawn, and one it wrongly holds for covered is looked at anew once something moves."""
        end, nudged = time.monotonic() + SHOWS_S, self.view.sight.edge is not None
        while True:
            try:
                act()
                self.carried += 1
                return
            except Exception as e:
                if getattr(e, "hresult", None) != NOT_DRAWN or time.monotonic() >= end:
                    raise
            if not nudged:
                nudged = True
                win32.nudge(self.view.hwnd)
            time.sleep(0.15)

    def in_one_go(self, act: Callable[[], object], stays: bool = False, checked: bool = True) -> None:
        """`act` with real keys or the pointer: once the person is still, the window in front for as long as it takes, their
        keys kept meanwhile, then the front and the pointer put back (`stays`: the pointer stays until `let_go`). `checked`: in
        the tab worked in."""
        if win32.minimized(self.view.hwnd):
            win32.restore(self.view.hwnd)
        if self.stood is not None:
            self.carried += 1
            act()
            return
        with self.view.sight.rests():
            self._in_one_go(act, stays, checked)

    def _in_one_go(self, act: Callable[[], object], stays: bool, checked: bool = True) -> None:
        while self._still():
            self.holds()
        self.known = set(win32.top_windows())
        where = win32.pointer()
        held = Held(self._mine, keep=True)
        held.__enter__()
        try:
            end = time.monotonic() + 1.0
            while win32.foreground() != self.view.hwnd and time.monotonic() < end:
                win32.give_back(self.view.hwnd)
                if win32.foreground() != self.view.hwnd:
                    # Windows lets the program change the front whose input came last: a key that means nothing.
                    win32.chord([NO_KEY])
                    win32.give_back(self.view.hwnd)
                time.sleep(0.05)
            if win32.foreground() != self.view.hwnd:
                raise uia.Refused("[failed] the window could not be brought in front (the computer may be locked, or another "
                                  "program holds the front); nothing was typed or clicked")
            if checked:
                self._on_its_tab()
            self.carried += 1
            act()
            if stays:
                self.stood = (held, where)
            else:
                # The pointer back where they left it is a courtesy: the act itself went through.
                with contextlib.suppress(win32.Blocked):
                    win32.put_pointer(*where)
        finally:
            if self.stood is None:
                held.__exit__()

    def let_go(self) -> None:
        """The pointer and the front back where the person left them, after a hover that stood."""
        if self.stood is not None:
            (held, where), self.stood = self.stood, None
            with contextlib.suppress(win32.Blocked):
                win32.put_pointer(*where)
            held.__exit__()

    def _still(self) -> bool:
        """The person left the keyboard and the mouse alone; whether they had to be waited for."""
        end, waited = time.monotonic() + IDLE_MAX_S, False
        while win32.idle_s() < browser.rests(time.monotonic() + IDLE_MAX_S - end):
            if self.halted():
                raise uia.Refused(f"[{self.halted()}]")
            if time.monotonic() >= end:
                self.busy()
                raise uia.Refused(f"[paused] the person kept using the computer for {IDLE_MAX_S:g}s and this step needs the "
                                  "window in front for a moment; nothing was done")
            waited = True
            time.sleep(0.1)
        return waited

    # --- where a control is, and what is drawn there

    def shown(self, node: Node) -> Node:
        """The control brought into the window's view, read again."""
        box = self.view.shell.doc.rect if self.view.shell.doc is not None else (*win32.rect(self.view.hwnd)[:2], 0, 0)
        x, y, wide, high = node.rect
        if node.off or not box[2] or y < box[1] or y + high > box[1] + box[3] or x < box[0] or x + wide > box[0] + box[2]:
            with contextlib.suppress(Exception):
                access.show(node)
                time.sleep(0.2)
            node = self.view.fresh(node)
        return node

    def point(self, node: Node) -> tuple[int, int]:
        """The middle of the part of a control the page shows; of a link that runs into the next line, of its first line, as its own box
        holds both lines and the words between (Playwright clicks a point of an element's first content box)."""
        x, y, wide, high = self._first_box(node)
        left, top, more, down = self.view.shell.doc.rect if self.view.shell.doc is not None else node.rect
        right, bottom = min(x + wide, left + more), min(y + high, top + down)
        return (max(x, left) + right) // 2, (max(y, top) + bottom) // 2

    def _first_box(self, node: Node) -> tuple:
        return (self._wrapped(node) or [node.rect])[0]

    def _wrapped(self, node: Node) -> list[tuple]:
        """The boxes of a link's lines where it runs from the end of one line into the next, [] for any other control: its second line
        begins left of where its first does, as the lines of a card's words do not."""
        if node.role != "link":
            return []
        key = (node.key(), node.rect)
        if key not in self.lines:
            self.lines[key] = []
            with contextlib.suppress(Exception):
                # A page of no text of its own offers no lines.
                boxes = [box for box in access.lines(node) if box[2] > 0 and box[3] > 0]
                self.lines[key] = boxes if len(boxes) > 1 and boxes[1][0] < boxes[0][0] else []
        return self.lines[key]

    def outside(self, node: Node) -> bool:
        """Whether nothing of a control lies in the part of the page in view: the window finds something else there, as the desktop
        under a link put out of sight (Amazon's, run 53081047203)."""
        if self.view.shell.doc is None:
            return False
        x, y, wide, high = self._first_box(node)
        left, top, more, down = self.view.shell.doc.rect
        return x + wide <= left or y + high <= top or x >= left + more or y >= top + down

    @staticmethod
    def clipped(node: Node) -> Node | None:
        """A box round a control that shows only a part of what it holds, where the control lies outside that part: a calendar's days of
        months it does not show, a list that scrolls by its own buttons (Booking's, run 53083252568)."""
        x, y = node.centre()
        return next((box for box in node.above() if box.role != "document" and box.rect[2] > 0 and box.rect[3] > 0 and not (
            box.rect[0] <= x < box.rect[0] + box.rect[2] and box.rect[1] <= y < box.rect[1] + box.rect[3])), None)

    def covered(self, node: Node) -> str:
        """What else of the page lies over the control, as the window itself finds it there; "" for nothing."""
        pages, box = win32.chromium_pages(self.view.hwnd), node.rect
        # An entry of a list stands in the list.
        holds = [box, *(one.rect for one in node.above() if one.role in page.LISTS and node.role == "listitem")]
        self._closed_over(*self.point(node))
        if node.role in ("group", "custom", "listitem", "row"):
            # A box goes by the words in it, and is asked about where they stand.
            node = next((k for k in node.under() if k.role == "text" and not k.kids and k.name and not k.off and k.rect[2]), node)
        # An element that has no name of its own goes by the words in it: those are held against the picture one by one.
        want, names, round_ = "", [], {above.name for above in node.above() if above.name}
        titles = {win32.title_of(self.view.hwnd), self.view.title} - {""}
        with contextlib.suppress(Exception):
            want = uia.norm(access.now(node, access.NAME))
        for _ask in range(3 if want else 0):
            names = []
            with contextlib.suppress(Exception):
                # An element drawn anew at that moment answers with an error.
                names = access.hit(pages[0] if pages else self.view.hwnd, *self.point(node))
                if self.gecko:
                    # Firefox tells of parts with no name, and goes on past the page to its window and the desktop: only a name says that
                    # something else lies there.
                    names = [name for name in itertools.takewhile(lambda one: one not in titles, names) if name]
                # What the control stands in lies under it, not over it: the window looked no deeper.
                names = names if want in names else [name for name in names if name not in round_]
                if not names or want in names:
                    return ""
            # Chromium answers from what it found before and looks anew meanwhile.
            time.sleep(0.08)
        # What draws a tick box or a switch lies over the box itself.
        drawn_over = node.role in ("checkbox", "radio") or node.read(access.ARIA_ROLE) == "switch"
        said = next(filter(None, names), "")
        if said or not names or drawn_over:
            return said
        # The control itself, or a box in it, may have no name: words that let a press through lie over that. So may what it stands in:
        # the window finds a player where the buttons the browser draws for it are (MDN's <video controls>, run 53082653230), as
        # Playwright takes the target or what holds it across shadow roots.
        found = access.hit_box(pages[0] if pages else self.view.hwnd, *self.point(node))
        left, top, more, down = found
        inside = more and any(left >= x - 2 and top >= y - 2 and left + more <= x + wide + 2 and top + down <= y + high + 2 for x, y, wide, high in holds)
        holder = more and any(max(abs(a - b) for a, b in zip(one.rect, found)) <= 2 for one in node.above() if one.role != "document")
        return "" if inside or holder else "something with no name"

    def _closed_over(self, x: int, y: int) -> None:
        """A box Chromium itself put over that point of the page, as its offer to translate, is closed: presses would end in it."""
        def over() -> list[int]:
            return [one for one in win32.top_windows() if win32.owner_of(one) == self.view.hwnd and win32.shown(one)
                    and win32.class_of(one).startswith("Chrome_WidgetWin") and win32.title_of(one)
                    and (box := win32.rect(one))[0] <= x < box[2] and box[1] <= y < box[3]]
        for one in over() if not self.gecko else ():
            win32.close(one)
            end = time.monotonic() + CLOSES_S
            while one in over() and time.monotonic() < end:
                time.sleep(0.05)

    def pictured(self):
        """The window's picture as it stands now, and where its top left is. A browser stops drawing a window that others cover
        whole: such a one is put with a hair's breadth in sight, at the edge of the screen, for as long as it takes."""
        hwnd, sight = self.view.hwnd, self.view.sight
        if sight.edge is not None or not win32.covered_whole(hwnd):
            time.sleep(max(0.0, sight.since + REDRAWN_S - time.monotonic()))
            return win32.capture(hwnd)
        with win32.at_the_edge(hwnd):
            time.sleep(REDRAWN_S)
            return win32.capture(hwnd)

    def drawn(self, node: Node, role: str, looks: int = LOOKS) -> drawn.Drawn:
        """What the page shows where the control is, held against its name (see/drawn.py); looked at again where that does not fit,
        since a page may move between the two."""
        for n in range(looks):
            if n:
                # One that is covered may be drawn as it was before the last step.
                if not self.view.sight.anew():
                    time.sleep(0.25)
                node = self.view.fresh(node)
            found = self._drawn(node, role)
            if found.found not in (drawn.OTHER, drawn.UNREAD, drawn.COVERED):
                break
        return found

    def _drawn(self, node: Node, role: str) -> drawn.Drawn:
        if self.outside(node):
            return drawn.Drawn(drawn.OUT, "")
        over = self.covered(node)
        if over:
            return drawn.Drawn(drawn.COVERED, over)
        image, (left, top) = self.pictured()
        lines = self._wrapped(node)
        if lines:
            # Its first line holds the beginning of its name.
            x, y, wide, high = lines[0]
            return drawn.compare(_cut(image, (x - left, y - top, wide, high)), node.name)
        x, y, wide, high = node.rect
        x, y = x - left, y - top
        if (role in ("checkbox", "radio") and not page.holds_words(node)) or node.read(access.ARIA_ROLE) == "switch":
            if not node.name:
                return drawn.Drawn(drawn.SIGN, "")
            label = self._label(node)
            if label is not None:
                left, top, wide, high = label[0] - left, label[1] - top, *label[2:]
                return drawn.compare(_cut(image, (left, top, wide, high)), node.name)
            return self._beside(image, node.name, (x, y, wide, high))
        named = node.name if any(c.isalnum() for c in node.name) else ""
        pieces = [k for k in node.under() if k.role == "text" and not k.kids and k.name.strip() and not k.off and min(k.rect[2:]) >= 4]
        if role not in FIELDS and named and pieces and uia.norm(page.words_of(node)) == uia.norm(node.name):
            return self._in_pieces(image, (left, top), node, pieces)
        # A header that opens a part of the page may hold that part, fields and all, in its box: its own words speak for it (National
        # Rail's "Plan Your Journey", run 53081825186).
        own = [k for k in _own(node) if k in pieces]
        if role not in FIELDS and named and own and uia.norm(" ".join(k.name for k in own)) == uia.norm(node.name):
            return self._in_pieces(image, (left, top), node, own)
        if wide < 4 or high < 4 or x + wide <= 0 or y + high <= 0 or x >= image.width or y >= image.height:
            return drawn.Drawn(drawn.UNREAD, "")
        return drawn.compare(_cut(image, (x, y, wide, high)), node.name)

    def shows(self, line: str, found: str, box: tuple) -> bool:
        """Whether a line of the page is drawn with the sum it is said to hold; also where nothing there can be read."""
        cut = self._cut_at(box)
        if cut is None:
            return False
        words = drawn.words_in(cut, line)
        return not words or _digits(found) in map(_digits, re.findall(r"\d[\d.,' ]*", words)) or drawn.compare(cut, line).found == drawn.SAME

    def says(self, line: str, box: tuple) -> bool:
        """Whether a line of the page is drawn with no other words than the page tells; also where nothing there can be read."""
        cut = self._cut_at(box)
        return cut is None or drawn.compare(cut, line).found != drawn.OTHER

    def _cut_at(self, box: tuple):
        """A part of the window's picture by its place on the screen, None where it does not lie in the window whole."""
        image, (left, top) = self.pictured()
        x, y, wide, high = box
        if wide < 4 or high < 4 or x < left or y < top or x + wide > left + image.width or y + high > top + image.height:
            return None
        return _cut(image, (x - left, y - top, wide, high))

    @staticmethod
    def _in_pieces(image, origin: tuple[int, int], node: Node, pieces: list[Node]) -> drawn.Drawn:
        """A card, a row or a link whose name is the words in it: its longest words where each stands, and no sum of money
        drawn there that the words do not say."""
        found = []
        for piece in sorted(pieces, key=lambda k: -len(k.name))[:3]:
            x, y, wide, high = piece.rect
            found.append(drawn.compare(_cut(image, (x - origin[0], y - origin[1], wide, high)), piece.name))
        x, y, wide, high = node.rect
        sum_ = "" if drawn.costs(node.name) else drawn.sum_in(_cut(image, (x - origin[0], y - origin[1], wide, high)))
        if sum_:
            return drawn.Drawn(drawn.OTHER, sum_)
        worst = [drawn.OTHER, drawn.UNREAD, drawn.PART, drawn.SIGN, drawn.SAME]
        least = min(found, key=lambda one: worst.index(one.found))
        # Words of several lines are read badly as one: the longest that can be told speaks for them.
        return next((one for one in found if one.found == drawn.SAME), least) if least.found == drawn.UNREAD else least

    def _label(self, node: Node) -> tuple | None:
        """Where the page's own words in a box's row stand that are its name, wherever in the row and in however many pieces a page
        wrote them side by side."""
        middle, want = node.centre()[1], "".join(node.name.split())
        row = [n for n in self.view.open_parts() if n.role == "text" and not n.kids and not n.off and n.name.strip() and n.rect[2] >= 4
               and abs(n.centre()[1] - middle) <= max(node.rect[3], n.rect[3])]
        found = []
        for n, first in enumerate(row):
            said, box = "", first.rect
            for piece in row[n:]:
                said += "".join(piece.name.split())
                if not want.startswith(said) or abs(piece.centre()[1] - first.centre()[1]) > first.rect[3] / 2:
                    break
                right, foot = max(box[0] + box[2], piece.rect[0] + piece.rect[2]), max(box[1] + box[3], piece.rect[1] + piece.rect[3])
                box = (min(box[0], piece.rect[0]), min(box[1], piece.rect[1]))
                box = (*box, right - box[0], foot - box[1])
                if said == want:
                    found.append(box)
                    break
        return min(found, key=lambda box: abs(box[0] + box[2] // 2 - node.centre()[0]), default=None)

    def cut(self, node: Node):
        """The control's own part of the window's picture."""
        image, (left, top) = self.pictured()
        x, y, wide, high = node.rect
        return _cut(image, (x - left, y - top, wide, high))

    def _beside(self, image, name: str, box: tuple) -> drawn.Drawn:
        """A tick box's words stand beside it: its name is looked for to its right, its left, then in its whole row."""
        x, y, wide, high = box
        reach, slip = (round(v * win32.scale_of(self.view.hwnd)) for v in ROUND)
        read = ""
        for cut in ((x + wide, y - slip, x + wide + reach, y + high + slip), (x - reach, y - slip, x, y + high + slip),
                    (x - reach, y - 3 * slip, x + wide + reach, y + high + 3 * slip)):
            cut = (max(cut[0], 0), max(cut[1], 0), min(cut[2], image.width), min(cut[3], image.height))
            if cut[2] - cut[0] < 8 or cut[3] - cut[1] < 8:
                continue
            words = drawn.words_in(image.crop(cut), name)
            if drawn.holds(words, name):
                return drawn.Drawn(drawn.SAME, name)
            read = read or words
        return drawn.Drawn(drawn.OTHER if read and drawn.readable(name) else drawn.UNREAD, read)

    # --- pressing

    def press(self, node: Node, role: str) -> None:
        """One press: the control's own older action, a list's entry by its selection; a real click where it offers none, or where
        `proof` does not say in time that the quiet way did something (a label round a hidden radio in Chromium, a link its script
        handles in Firefox)."""
        shows, within = self.proof or (None, 0.0)
        node = self.view.fresh(node)
        self.cue(*self.point(node))
        ways = [access.choose, access.press] if role in ("listitem", "row", "radio") and node.read(access.SELECTABLE) else [access.press]
        if node.read(access.ARIA_ROLE) == "switch":
            # Its default action answers and does nothing, in Chromium and in Firefox.
            ways = [access.flip]
        elif node.read(access.EXPANDED) in (0, 1):
            # So does that of a control that opens and closes something; and Firefox's way of opening a list or a menu of the page's own.
            ways = [] if self.gecko and (role == "combobox" or POPS.search(str(node.read(access.ARIA_STATES) or ""))) else [
                lambda one: access.unfold(one, access.now(one, access.EXPANDED) != 1)]
        elif role == "clickable" and node.role == "row":
            # A day of a calendar has a second click for its action in Chromium, and one that does nothing in Firefox: the pointer
            # presses it.
            ways = []
        elif role == "clickable" and (self.gecko or node.role == "listitem"):
            # Firefox tells the press of a part inside as the whole box's, and an entry of a list answers its own in Chromium and does
            # nothing: pressed is the innermost, from where it goes outward.
            node = next((k for k in node.under() if k.role in ("text", "img") and not k.kids and k.name), node)
        elif self.gecko and (node.role == "textbox" or role in ("menuitem", "treeitem")):
            # Of a field that opens a picker Firefox's action only takes the focus, and of an entry of a menu a page made itself it
            # answers and does nothing.
            ways = []
        for way in ways:
            try:
                self.quietly(lambda way=way: way(node))
            except uia.Refused:
                raise
            except Exception:
                # It offers no such way, or answered that it does not take it: nothing was pressed.
                continue
            if shows is None or self._came(shows, within):
                return
            break
        self.click(*self.point(self.shown(node)), place=lambda: self.point(self.shown(self.view.fresh(node))))

    def _came(self, shows: Callable[[], bool], within: float) -> bool:
        end = time.monotonic() + within * self.view.waits
        while not shows():
            if time.monotonic() >= end:
                return False
            time.sleep(0.05)
        return True

    def click(self, x: int, y: int, double: bool = False, right: bool = False, place: Callable[[], tuple[int, int]] | None = None,
              hold: tuple[int, ...] = ()) -> None:
        """`place`: where the point is once the person was waited for, as a page moves meanwhile; `hold`: keys held through it."""
        self.cue(x, y)

        def click() -> None:
            with win32.keys_held(list(hold)):
                win32.click_at(*(place() if place else (x, y)), double, right)
            time.sleep(0.15)
        self.in_one_go(click)

    def hover(self, x: int, y: int) -> None:
        self.cue(x, y)
        self.in_one_go(lambda: (win32.put_pointer(x - 3, y), time.sleep(0.05), win32.put_pointer(x, y), time.sleep(0.4)), stays=True)

    def drag(self, points: Callable[[], list[tuple[int, int]]], hold: tuple[int, ...] = ()) -> None:
        self.in_one_go(lambda: win32.drag(points(), list(hold)))

    def wheel(self, at: Callable[[], tuple[int, int]], notches: int, sideways: bool = False) -> None:
        """The wheel turned over a point one notch at a time, as a hand turns it: a grid or a map takes each."""
        x, y = at()
        self.cue(x, y)

        def turn() -> None:
            here = at()
            for _notch in range(abs(notches)):
                win32.wheel_at(*here, 1 if notches > 0 else -1, sideways)
                time.sleep(win32.pace()["wheel"]["notch_s"])
        self.in_one_go(turn)

    # --- writing

    def focused(self, node: Node) -> None:
        """The page's own focus put in a field, for keys."""
        if not self._has_keys(node):
            access.focus(node)
        end = time.monotonic() + uia.SETTLE_S
        while not self._has_keys(node) and time.monotonic() < end:
            time.sleep(0.02)
        if not self._has_keys(node):
            raise Missed(f"[failed] the field {quote(clip(node.name, 60))} would not take the keyboard; nothing was typed")
        if node.secret:
            raise uia.Refused("[refused] a secret field: it is for the person to fill")

    @staticmethod
    def _has_keys(node: Node) -> bool:
        # A field with a list open tells the marked entry as the one that has the keys, which go to the field.
        return bool(access.now(node, access.FOCUSED)) or (access.now(node, access.EXPANDED) == 1 and access.focused_role() in ENTRIES)

    def _keeps(self, node: Node) -> None:
        """The field still has the keyboard after a key: a page can lead what follows into another field, or another site's frame."""
        time.sleep(LED_S)
        if not self._has_keys(node) and access.focused_role() not in ENTRIES:
            raise uia.Refused(f"[failed] the page took the keyboard away from {quote(clip(node.name, 60))} as the typing began: the rest was "
                              "not typed, and the first letter may stand elsewhere on the page. Look, and tell them")

    def post(self, text: str) -> None:
        """Letters sent to the window itself, which only Firefox's kin takes."""
        for unit in memoryview(text.replace("\r\n", "\n").replace("\n", "\r").encode("utf-16-le")).cast("H"):
            user32.PostMessageW(self.view.hwnd, WM_CHAR, unit, 1)
        time.sleep(0.05)

    def post_key(self, vk: int) -> None:
        # Without its bit an arrow is the one of the number pad to a page.
        scan = user32.MapVirtualKeyW(vk, 0) << 16 | (EXTENDED if vk in win32.EXTENDED_KEYS else 0)
        user32.PostMessageW(self.view.hwnd, WM_KEYDOWN, vk, 1 | scan)
        # Firefox pairs a key with the letter Windows makes of it, which comes behind what is posted already: with the release right
        # after it, it took the two for two, and Enter sent a form twice.
        time.sleep(LETTER_S)
        user32.PostMessageW(self.view.hwnd, WM_KEYUP, vk, 0xC0000001 | scan)
        time.sleep(LETTER_S)

    def write(self, ident: int, node: Node, text: str, add: bool, leave: bool = False) -> str:
        """A field's whole text set, or added to; what it holds after, read back from the page. `leave`: typed as by hand and
        left, for a page that saves a field when it is left."""
        view, role = self.view, self.view.roles[ident]
        text = text.replace("\r\n", "\n")
        self.cue(*self.point(node))
        if role == "date":
            return self._date(ident, node, text)
        was = page.value_of(node, role)
        whole = was + text if add else text
        # Firefox writes a number into a field of HTML's own and tells the page nothing of it, and a part of a date that a page made itself
        # shows the number in Chromium while its script has none: it is typed there.
        typed = role == "spinbutton" and (self.gecko or node.read(access.NATIVE) is None)
        if role in ("slider", "spinbutton") and node.read(access.RANGE_MAX) and not typed:
            with contextlib.suppress(ValueError):
                self.quietly(lambda: access.slide(node, float(text)))
                held = self._holds(ident, whole)
                # A slider stands at the step nearest to it.
                if _same(held, whole) or (role == "slider" and held != was):
                    return held
        if not self.by_keys(node, role) and not typed and not leave:
            try:
                # Some take what stands in them only as they are left, which one that has the page's focus is by the next press.
                self.quietly(lambda: (role == "textbox" and access.focus(node), access.write(node, whole)))
                held = self._holds(ident, whole)
                if _same(held, whole):
                    return held
            except uia.Refused:
                raise
            except Exception:
                held = was
        self._typed(node, text, add, leave)
        held = self._holds(ident, whole)
        if not _same(held, whole):
            raise uia.Refused(f"[failed] {view.describe(ident)} holds {quote(clip(held, 200))} after the text was typed, which is "
                              "not the text given; look before writing again")
        return held

    def by_keys(self, node: Node, role: str) -> bool:
        """Whether a field takes a text by keys alone: Chromium tells the page of a value set in a field of HTML's own, and not of one
        set in a box the page made itself."""
        return role == "editor" or not (self.gecko or node.read(access.NATIVE) is not None)

    def _typed(self, node: Node, text: str, add: bool, leave: bool = False) -> None:
        """Text put in as a person types it, over what stands there or after it."""
        whole = [win32.VK["Ctrl"], win32.VK["End"] if add else ord("A")]
        there = page.value_of(node, "editor")
        if self.gecko and not add and (not there or node.role == "spinbutton"):
            try:
                self.quietly(lambda: (self.focused(node), there and self.post_key(win32.VK["End"]), [self.post_key(win32.VK["Backspace"]) for _one in there],
                                      self.post(text), leave and self.post_key(win32.VK["Tab"])))
                return
            except Missed:
                # A window that others cover whole keeps no focus.
                pass

        def type_() -> None:
            self.focused(node)
            win32.chord(whole)
            if text:
                self._keeps(node)
                win32.type_text(text[0])
                if text[1:]:
                    self._keeps(node)
                    win32.type_text(text[1:])
            elif not add:
                win32.chord([win32.VK["Delete"]])
            time.sleep(0.1)
            if leave:
                win32.chord([win32.VK["Tab"]])
                time.sleep(0.1)
        self.in_one_go(type_)

    def _holds(self, ident: int, want: str) -> str:
        """What the field holds, read until it is what was written, for a moment at most."""
        end = time.monotonic() + SHOWS_S * self.view.waits
        while True:
            self.view.nodes[ident] = fresh = access.again(self.view.nodes[ident])
            held = page.value_of(fresh, self.view.roles[ident])
            if _same(held, want) or time.monotonic() >= end:
                return held
            time.sleep(0.05)

    def _date(self, ident: int, node: Node, text: str) -> str:
        """A date or a time, each part on its own: the browser writes them in the order of its language."""
        parts, day, hour = page.dated(page.parts_of_date(node)), DATE.search(text), TIME.search(text)
        want = dict(zip(("year", "month", "day"), day.groups())) if day else {}
        if hour:
            number = int(hour[1]) % 12 + 12 * (hour[3].lower() == "p") if hour[3] else int(hour[1])
            want.update(hour=str(number), minute=hour[2])
        missing = [kind for kind in parts if kind != "half" and not want.get(kind)]
        if missing or not want:
            raise uia.Refused(f"[failed] {self.view.describe(ident)} takes a date as 2026-12-31 and a time as 14:30; nothing was "
                              "written")
        half = parts.get("half")
        if half:
            late, want["hour"] = int(want["hour"]) >= 12, str(int(want["hour"]) % 12 or 12)

        def keys(part: Node, digits: str) -> None:
            self.focused(part)
            if self.gecko:
                for digit in digits:
                    self.post_key(ord(digit))
            else:
                win32.type_text(digits)
            time.sleep(0.06)

        def fill() -> None:
            for kind, (part, _held) in parts.items():
                if kind != "half":
                    keys(part, want[kind].zfill(4 if kind == "year" else 2))
            if half:
                self.focused(half[0])
                for _press in range(3):
                    # Up and down turn it from one half to the other, whatever the language calls them.
                    if page.late_half(access.again(half[0])) is late:
                        break
                    (self.post_key if self.gecko else lambda vk: win32.chord([vk]))(win32.VK["ArrowUp" if late else "ArrowDown"])
                    time.sleep(0.06)
        try:
            (self.quietly if self.gecko else self.in_one_go)(fill)
        except Missed:
            self.in_one_go(fill)
        whole = " ".join(filter(None, ["-".join(want[k].zfill(4 if k == "year" else 2) for k in ("year", "month", "day") if k in parts), (
            f"{(int(want['hour']) % 12 + 12 * late) if half else int(want['hour']):02}:{want['minute']}" if "hour" in parts else "")]))
        held = self._holds(ident, whole)
        if held != whole:
            raise uia.Refused(f"[failed] {self.view.describe(ident)} holds {quote(held)} after {quote(whole)} was typed; look again")
        return held

    # --- lists, keys, addresses, files

    def choose(self, ident: int, node: Node, wanted: list[str], written: str = "", once: bool = False) -> str:
        """An entry of a list that opens, by its words, or several, each in the list the one before it brings up; the list is closed
        again, and what it shows then says whether it took them. A field that offers what fits is written in first where the
        entry does not stand there yet: `written`, what stood in it as it offered it, else the entry's words. `once`: the page may act on
        the choice, so an entry is pressed one single time, by the pointer in a list the page draws, which every such list takes; "" where
        the list does not show it then."""
        self.cue(*self.point(node))
        self.moved, self.pressed, start = "", False, self._address()
        pointed = once and "haspopup=menu" not in str(node.read(access.ARIA_STATES) or "")
        # What the page tells before the list opens: what is new then is the list. None where it stands open already.
        open_ = self._is_open(node)
        before, self.words = (None, None) if open_ else (self._stood(), self._told())
        try:
            if pointed:
                raise Missed("")
            self.quietly(lambda: self._chosen(ident, node, wanted, written, before, False, once))
        except Missed:
            if self.pressed and self._left(start):
                return wanted[-1]
            # A browser closes a list again that opens in a window behind another of its own; a list a page draws itself may take
            # nothing but the pointer; and letters need the window in front.
            # One that was just closed stands there empty where it is opened again at once (Radix).
            time.sleep(0 if pointed else SLIDES_S * self.view.waits)
            self.in_one_go(lambda: self._chosen(ident, node, wanted, written, before, True, once))
        if not self.moved:
            # An entry that says it is chosen may send the page on as well, or the page leaves as its list is closed (Wikipedia's
            # search in Firefox, 2027-01-02).
            with contextlib.suppress(Exception):
                url = self._address()
                if url and start and url != start:
                    self.moved = url
        if self.moved:
            return wanted[-1]
        self.view.nodes[ident] = fresh = self._box(node) or node
        return page.value_of(fresh, self.view.roles[ident]) or wanted[-1] if self.took else ""

    def _stood(self) -> set[str]:
        """All that the page tells now, by its keys."""
        return {n.key() for n in self._page()}

    def _page(self) -> list[Node]:
        """What the page's own document tells now: the browser's menus and toolbars are no entries of a list of the page's (Firefox
        tells its menu bar and its system menu in the window)."""
        doc = page.shell_now(self.view.hwnd).doc
        return list(access.again(doc).under()) if doc is not None else []

    def _left(self, start: str) -> bool:
        """Whether the page goes on to another address within a moment after an entry was pressed: it is not pressed again (Edge took
        longer than a list takes to show a choice to leave Wikipedia's main page for the article chosen, 2027-01-01)."""
        end = time.monotonic() + SHOWS_S * self.view.waits
        while time.monotonic() < end:
            with contextlib.suppress(Exception):
                url = self._address()
                if url and start and url != start:
                    self.moved = url
                    return True
            time.sleep(0.1)
        return False

    def _replaced(self, start: str) -> bool:
        """Whether the page is being replaced after a press, telling no document or another address, and goes on to another address
        within a moment: what it tells meanwhile is not read (Edge, Wikipedia's search, 2027-01-02)."""
        try:
            now = self._address()
        except Exception:
            now = ""
        return now != start and self._left(start)

    def _address(self) -> str:
        """The page's address now."""
        doc = page.shell_now(self.view.hwnd).doc
        return doc.value if doc is not None else ""

    def _box(self, node: Node) -> Node | None:
        """A list as it stands now: read again, or where the page told it anew after it had hidden it with all else behind what it
        opened, the one of its name or in its place; None for as long as it is hidden."""
        with contextlib.suppress(Exception):
            return access.again(node)
        x, y = node.centre()
        alike = sorted((n for n in self._page() if n.role == node.role),
                       key=lambda n: abs(n.centre()[0] - x) + abs(n.centre()[1] - y))
        return next((n for n in alike if n.name == node.name), None) or next(
            (n for n in alike[:1] if n.rect[0] <= x < n.rect[0] + n.rect[2] and n.rect[1] <= y < n.rect[1] + n.rect[3]), None)

    def _is_open(self, node: Node) -> bool:
        """Whether a list says that it is open; one that hid itself behind what it opened is."""
        try:
            return access.now(node, access.EXPANDED) == 1
        except Exception:
            box = self._box(node)
            return box is None or box.read(access.EXPANDED) == 1

    def _chosen(self, ident: int, node: Node, wanted: list[str], written: str, before: set[str] | None, front: bool, once: bool = False) -> None:
        """`front`: the window is in front, for real keys and the pointer."""
        native = "haspopup=menu" in str(node.read(access.ARIA_STATES) or "")
        if not self._is_open(node):
            # One that stood open was closed again by the first try.
            before = self._stood() if before is None else before
            # A list of HTML's own; one the page made is opened by one press alone where a press costs: the pointer's, as Firefox
            # answers the other ways and does nothing.
            if once and not native:
                win32.click_at(*self.point(self.view.fresh(node)))
                self._opens(node)
            else:
                try:
                    access.unfold(node)
                except Exception:
                    if not self._is_open(node):
                        # It offers no such way.
                        with contextlib.suppress(Exception):
                            access.press(node)
                if front and not once and not self._opens(node):
                    win32.click_at(*self.point(self.view.fresh(node)))
        writes = page.takes_text(node)
        try:
            for n, want in enumerate(wanted):
                # What was pressed already is not pressed again.
                failed = uia.Refused if front or (once and n) else Missed
                entry, offered = self._entry(ident, before, want)
                for words in dict.fromkeys(filter(None, (written, want))) if entry is None and writes else ():
                    if not front:
                        raise failed(f"[failed] {self.view.describe(ident)} offers no {quote(clip(want, 40))}; nothing was chosen")
                    self.focused(node)
                    win32.chord([win32.VK["Ctrl"], ord("A")])
                    win32.type_text(words)
                    entry, offered = self._entry(ident, before, want)
                    if entry is not None:
                        break
                if entry is None and not offered:
                    # A list may open only in a window that is in front.
                    raise failed(f"[failed] {self.view.describe(ident)} opened no list; nothing was chosen")
                if entry is None:
                    # A list of the page's own may not have opened beside the person: what is told then is not its entries.
                    raise (failed if self.drawn_list else uia.Refused)(
                        f"[failed] no one entry of {self.view.describe(ident)} is {quote(clip(want, 40))}; nothing was chosen. It offers: "
                        f"{' | '.join(offered[:40])}")
                there, drawn_there = self._says(node, entry), self._on_its_row(node, entry)
                told, was = self._told(), self._before(node)
                # A press the page answered by leaving may come back as an error of the entry gone: it counts as made.
                self.pressed = True
                self._take(entry, front and self.drawn_list, once)
                self.known = set(win32.top_windows())
            end = time.monotonic() + TAKES_S * self.view.waits
            while not (taken := self._shows(node, entry, there, drawn_there, was)) and time.monotonic() < end:
                time.sleep(0.08)
            self.took = taken
            if not taken and self._replaced(was[0]):
                return
            if once and not taken and (native or not self._is_open(node)):
                return
            # The page says something new for the press, beside the entry's own words: it is not made again. A list that only closed may
            # have taken nothing, and one that stood open may have hidden all else.
            answered = not front and self.words is not None and any(uia.norm(entry.name) not in words for words in self._told() - told - self.words)
            if not taken and answered and not self._is_open(node):
                raise uia.Refused(f"[failed] {quote(clip(wanted[-1], 40))} was pressed once and the page answered, but {self.view.describe(ident)} "
                                  "does not show it: look at what came of it, and never press it again")
            if not taken:
                now = [_offer(n) for n in self._entries(ident, before)][:OFFERS] if front or answered else []
                raise (uia.Refused if front or answered or once else Missed)(
                    f"[failed] {self.view.describe(ident)} does not show {quote(clip(wanted[-1], 40))} after it was chosen" + (
                        f"; it offers now: {' | '.join(dict.fromkeys(now))}: where one opens another list, values "
                        "takes them in their order" if now else "; look again"))
        finally:
            with contextlib.suppress(Exception):
                self._closed(node, front)

    def _closed(self, node: Node, front: bool) -> None:
        """A list left open closed again; not by Escape where the choice brought up the page's own question, as the page stands still
        while it asks, its list saying it is open, and Escape would answer it Cancel before anyone read it."""
        if self._is_open(node):
            with contextlib.suppress(Exception):
                access.unfold(node, False)
            if not self._opens(node, False) and front and not page.shell(self.view.hwnd).dialogs:
                # One that takes several stays open under a press, over what stands below it.
                win32.chord([win32.VK["Escape"]])

    def _told(self) -> set[str]:
        """The words the page tells now."""
        return {uia.norm(n.name) for n in self._page() if n.role == "text" and n.name and not n.kids}

    def _opens(self, node: Node, on: bool = True) -> bool:
        """Whether a control tells within a moment that it is open, or closed; one that never tells is taken to be."""
        end = time.monotonic() + OPENS_S / 3 * self.view.waits
        while node.read(access.EXPANDED) is not None and self._is_open(node) is not on:
            if time.monotonic() >= end:
                return False
            time.sleep(0.05)
        return True

    def _take(self, entry: Node, pointed: bool, once: bool = False) -> None:
        """One press on an entry: by its own way, or by the pointer (`pointed`) where the entry lies where it is told to. `once`:
        an error the page answers it with is no reason to press again, as the page may have gone on to another."""
        if pointed:
            if entry.off:
                access.show(entry)
            # A list slides open, and Firefox tells late where it came to stand.
            time.sleep(SLIDES_S * self.view.waits)
            entry = access.again(entry)
        # A list moved into its place is told and found where it was before in Firefox: there only the picture says what lies there.
        if pointed and not self.covered(entry) and (not self.gecko or self.says(entry.name, entry.rect)):
            win32.click_at(*entry.centre())
        elif once:
            try:
                access.choose(entry)
            except uia.Missed:
                access.press(entry)
            except Exception as e:
                if getattr(e, "hresult", None) == NOT_DRAWN:
                    raise
        else:
            try:
                access.choose(entry)
            except Exception:
                try:
                    access.press(entry)
                except Exception as e:
                    raise Missed(f"[failed] {quote(clip(entry.name, 40))}: {uia.reason(e)}; nothing was chosen") from None
        time.sleep(0.15)

    def _says(self, node: Node, entry: Node) -> bool:
        """The field holds the entry's words."""
        box = self._box(node)
        return box is not None and bool(_worded(entry).search(uia.norm(page.value_of(box, "combobox"))))

    def _on_its_row(self, node: Node, entry: Node) -> dict[str, tuple]:
        """The entry's words where the page draws them on a level with the list's box, each with where."""
        said, now = _worded(entry), self._box(node)
        if now is None:
            return {}
        _x, y, _wide, high = now.rect
        slip = round(10 * win32.scale_of(self.view.hwnd))
        return {n.key(): n.rect for n in self._page() if n.role == "text" and not n.off
                and said.search(uia.norm(n.name)) and y - slip <= n.centre()[1] <= y + high + slip}

    def _before(self, node: Node) -> tuple[str, str, str]:
        """(the page's address, what the list's box holds, the field that has the keyboard), just before an entry is pressed."""
        box = self._box(node)
        return self._address(), page.value_of(box, "combobox") if box is not None else "", self._keys_in()

    def _keys_in(self) -> str:
        """The field of the page that has the keyboard, by its key; "" for none."""
        return next((n.key() for n in self._page() if n.focused and n.role in FIELDS), "")

    def _shows(self, node: Node, entry: Node, there: bool, before: dict[str, tuple], was: tuple[str, str, str]) -> bool:
        """`_stands`, asked again where the page answers nothing for a moment as it is replaced by the one the choice leads to (Edge,
        Wikipedia's search, 2027-01-01)."""
        with contextlib.suppress(Exception):
            return self._stands(node, entry, there, before, was)
        return False

    def _stands(self, node: Node, entry: Node, there: bool, before: dict[str, tuple], was: tuple[str, str, str] | None = None) -> bool:
        """The list shows the entry: as what it holds, or as words drawn in its box, or new on its row (`before`: those there
        already), where a chosen topic pushes the box aside; or the entry says it is chosen. `there`: its words were written in the
        field already, which then tell nothing while the list is still open. `was` (`_before`): the signs pages give beside those
        once the list closed (the WAI-ARIA combobox pattern): the page went to another address, the box holds some of the entry's
        words in place of what it held, or the keyboard went on to the next field."""
        with contextlib.suppress(Exception):
            if access.now(entry, access.SELECTED) and not entry.read(access.SELECTED):
                return True
        if was is not None:
            url = self._address()
            if url and was[0] and url != was[0]:
                self.moved = url
                return True
        if self._says(node, entry):
            return not there or not self._is_open(node)
        now = self._box(node)
        if now is None:
            return False
        if was is not None and not self._is_open(now):
            held = page.value_of(now, "combobox")
            # The keyboard gone on counts only beside a field that came to hold a word of the entry: a press that missed the closed list
            # lands on what lies below, and a field emptied or holding another entry took nothing.
            if held != was[1] and (_within(held, entry) or (_gained(held, was[1], entry) and (keys := self._keys_in())
                                                              and keys not in (was[2], now.key()))):
                return True
        x, _y, wide, _high = now.rect
        slip = round(30 * win32.scale_of(self.view.hwnd))
        return any(key not in before or (not there and x - slip <= rect[0] <= x + wide + slip) for key, rect in self._on_its_row(node, entry).items())

    def _entry(self, ident: int, before: set[str] | None, want: str) -> tuple[Node | None, list[str]]:
        """(the one entry an open list shows for `want`, once it is there; the words of all it shows)."""
        end, entries = time.monotonic() + OPENS_S * self.view.waits, []
        while time.monotonic() < end:
            time.sleep(0.08)
            entries = self._entries(ident, before) or entries
            hits = _matching(entries, want)
            if len(hits) == 1:
                return hits[0], []
        return None, list(dict.fromkeys(_offer(e) for e in entries))

    def offered(self, ident: int) -> list[str]:
        """What a field offers to fill it with after it was written in."""
        node = self.view.nodes[ident]
        if self.view.roles[ident] != "combobox" or not page.takes_text(node):
            return []
        end = time.monotonic() + OPENS_S * self.view.waits
        while time.monotonic() < end:
            if self._is_open(node):
                found = [_offer(n) for n in self._page() if _enters(n) and n.name and n.read(access.ARIA_ROLE) == "option"]
                if found:
                    return list(dict.fromkeys(found))[:OFFERS]
            time.sleep(0.1)
        return []

    @staticmethod
    def _listed(top: Node) -> list[Node]:
        return [n for n in top.under() if _enters(n) and n.name]

    def _entries(self, ident: int, before: set[str] | None) -> list[Node]:
        """The entries an open list shows: under the control itself, in a small window of the browser, or new on the page
        (Chromium puts a list's entries by the page, not under the list). A page that keeps a list for readers beside the one it
        draws has the drawn words told as well: they take the pointer."""
        listed = self._listed
        found = listed(access.again(self.view.nodes[ident]))
        self.drawn_list = False
        for hwnd in set(win32.top_windows()) - self.known if not found else ():
            if win32.shown(hwnd) and win32.pid_of(hwnd) == self.view.pid:
                with contextlib.suppress(Exception):
                    found = found or listed(access.window(hwnd, access.SUBTREE))
        there = [n for n in self._page() if before is None or n.key() not in before]
        if not found:
            found = [n for n in there if _enters(n) and n.name and (before is not None or n.read(access.ARIA_ROLE) in ("option", "treeitem"))]
            self.drawn_list = True
        told = {uia.norm(n.name) for n in found}
        words = [n for n in there if n.role == "text" and n.name.strip() and not n.kids and not n.off and min(n.rect[2:]) >= 6 and not any(
            _enters(a) or a.role in FIELDS for a in n.above()) and (before is not None or uia.norm(n.name) in told)]
        drawn_too = {uia.norm(n.name) for n in words}
        if self.drawn_list or told & drawn_too:
            self.drawn_list = True
            return [n for n in found if uia.norm(n.name) not in drawn_too] + words
        return found

    def key(self, keys: str, node: Node | None) -> None:
        """One keystroke with its modifiers, in the control given or where the page has its focus."""
        vks = uia.parse_key(keys, self.view.hwnd)

        def press() -> None:
            if node is not None:
                self.focused(node)
            else:
                if not self.gecko:
                    self._no_secret_focus()
                self._no_shut_focus()
            (self.post_key(vks[0]) if self.gecko and len(vks) == 1 else win32.chord(vks))
            time.sleep(0.05)
        if self.gecko and len(vks) == 1:
            with contextlib.suppress(Missed):
                self.quietly(press)
                return
        self.in_one_go(press)

    def _no_secret_focus(self) -> None:
        if any(n.focused and self.view.secret(n) for n in self.view.nodes.values()):
            raise uia.Refused("[refused] the focus is in a secret field: that is for the person to type")

    def _no_shut_focus(self) -> None:
        doc = self.view.shell.doc
        if doc is not None and any(one.focused for frame in self.view.open_parts(access.again(doc)) if self.view.shut(frame) for one in (
                frame, *frame.under())):
            raise uia.Refused("[refused] the page's focus is in a frame of a site they closed, or in one that is theirs to fill in: no key "
                              "was sent. Give the ref of a control outside it")

    def go(self, url: str) -> None:
        """The window's own tab sent to an address, by its address field."""
        field = page.shell(self.view.hwnd).address
        if field is None:
            raise uia.Refused("[failed] the window shows no address field; open the page anew")
        # What the browser would complete the address with is taken off before Enter.
        if self.gecko:
            self.quietly(lambda: (access.write(field, url), time.sleep(0.15), self.post_key(win32.VK["Delete"]),
                                  self.post_key(win32.VK["Enter"])))
            return
        self.in_one_go(lambda: self._entered(field, url))

    def _entered(self, field: Node, url: str) -> None:
        """An address typed into the field and gone to, with the window in front; by the system's focus, as a page may keep Ctrl+L
        for itself."""
        self._in_the_address(field)
        access.write(field, url)
        time.sleep(0.12)
        for key in ("Delete", "Enter"):
            self._in_the_address(field)
            win32.chord([win32.VK[key]])
        time.sleep(0.15)

    def new_tab(self, url: str) -> str:
        """A tab of the window opened on `url` by the browser's own key for one, in one go as an address is typed: its key. No
        browser opens a tab in a window it is told of from outside, and its new tab button is called otherwise in each."""
        before = {tab.key() for tab in page.tabs_of(self.view.hwnd)}
        made: list[str] = []

        def open_() -> None:
            win32.chord([win32.VK["Ctrl"], ord("T")])
            end = time.monotonic() + SHOWS_S
            while not made:
                found = page.shell_now(self.view.hwnd)
                made.extend(tab.key() for tab in found.tabs if tab.key() not in before and tab.read(access.SELECTED))
                if not made and time.monotonic() >= end:
                    raise uia.Refused("[failed] the window opened no new tab, so nothing was opened")
                time.sleep(0.05)
            if found.address is None:
                raise uia.Refused("[failed] the new tab shows no address field, so nothing was opened")
            self._entered(found.address, url)
        self.in_one_go(open_, checked=False)
        return made[0]

    def to_tab(self, tab: Node, unseen: bool = False) -> None:
        """A tab of the window brought in front: the one worked in, where another stands there (`unseen`: `on_window`)."""
        self.on_window(lambda: access.press(tab), unseen=unseen)

    def close_tab(self, key: str) -> None:
        """A tab closed by the last button in it, which is its own close button in each browser; the window stays with the others."""
        tab = next((one for one in page.tabs_of(self.view.hwnd) if one.key() == key), None)
        button = next((one for one in reversed(list(access.again(tab).under())) if one.role == "button"), None) if tab is not None else None
        if button is not None:
            self.on_window(lambda: access.press(button))

    @staticmethod
    def _in_the_address(field: Node) -> None:
        """The keyboard in the address field, or nothing is typed: the page would get it."""
        if not access.now(field, access.FOCUSED):
            access.focus(field)
        end = time.monotonic() + uia.SETTLE_S
        while not access.now(field, access.FOCUSED):
            if time.monotonic() >= end:
                raise uia.Refused("[failed] the address field did not take the keyboard, so nothing was opened; open the page anew")
            time.sleep(0.02)

    def back(self, forward: bool = False, went: Callable[[], bool] = lambda: True, within: float = 0.0) -> None:
        """The browser's own Back button pressed, or its Forward button; by the pointer where `went` does not say within `within`
        seconds that the quiet press left the page (Firefox's took it and stayed)."""
        end = time.monotonic() + self.view.waits
        while (button := getattr(page.shell(self.view.hwnd), "forward" if forward else "back")) is None or not button.enabled:
            if time.monotonic() >= end:
                break
            time.sleep(0.2)
        if button is None or not button.enabled:
            raise uia.Refused(f"[failed] there is no page {'after' if forward else 'before'} this one in the window")
        self.quietly(lambda: access.press(button))
        if not self._came(went, within):
            self.click(*button.centre())

    def give(self, node: Node, path: str) -> str:
        """A file given to the page: its control opens the system's file window, which is filled in and confirmed."""
        self.cue(*self.point(node))
        before = {h for h in win32.top_windows() if win32.class_of(h) == FILE_WINDOW}
        given: list[str] = []

        def choose(pointed: bool = False) -> None:
            if pointed:
                win32.click_at(*self.point(self.view.fresh(node)))
            elif self.gecko:
                # Firefox opens it for a key or a click alone.
                self.focused(node)
                self.post_key(win32.VK["Space"])
            else:
                access.press(node)
            end = time.monotonic() + FILES_S
            dialog = 0
            while not dialog and time.monotonic() < end:
                time.sleep(0.05)
                dialog = next((h for h in win32.top_windows() if win32.class_of(h) == FILE_WINDOW and h not in before and win32.shown(h)
                               and self._of_the_window(h)), 0)
            if not dialog:
                raise (uia.Refused if pointed else Missed)("[failed] the control opened no window to choose a file in; nothing was given")
            box = 0
            while not box and time.monotonic() < end + 2:
                time.sleep(0.1)
                # A window to save in has no such box: what is written there would be the place to save at.
                named = user32.GetDlgItem(dialog, FILE_NAME)
                box = next((c for c in win32.child_windows(named) if win32.class_of(c) == "Edit" and win32.shown(c)), 0) if named else 0
            if box:
                win32.edit_replace(box, path)
            if not box or win32.control_text(box) != path:
                user32.PostMessageW(dialog, WM_CLOSE, 0, 0)
                raise uia.Refused("[failed] the file window did not take the file's name; it was closed and nothing was given")
            for _try in range(4):
                # Its button takes nothing while the window is still being filled.
                user32.PostMessageW(user32.GetDlgItem(dialog, IDOK), BM_CLICK, 0, 0)
                end = time.monotonic() + 1.5
                while win32.alive(dialog) and time.monotonic() < end:
                    time.sleep(0.05)
                if not win32.alive(dialog):
                    break
            if win32.alive(dialog):
                user32.PostMessageW(dialog, WM_CLOSE, 0, 0)
                raise uia.Refused("[failed] the file window did not take the file; it was closed and nothing was given")
            given.append(path)
        try:
            self.quietly(choose)
        except Missed:
            self.in_one_go(lambda: choose(pointed=True))
        return given[0]


def _own(node: Node):
    """What stands in a control outside the other controls it holds."""
    for kid in node.kids:
        if kid.role in page.PRESSED or kid.role in FIELDS:
            continue
        yield kid
        yield from _own(kid)


def _cut(image, box: tuple):
    """A part of the window's picture with a little of what is round it."""
    x, y, wide, high = box
    rim = drawn.RIM
    left, top = min(max(x - rim, 0), image.width - 1), min(max(y - rim, 0), image.height - 1)
    return image.crop((left, top, max(left + 1, min(x + wide + rim, image.width)), max(top + 1, min(y + high + rim, image.height))))


def _same(held: str, want: str) -> bool:
    """A field's text is the one written: its spaces aside, which a page may draw as it likes, and a number by its value, also where
    the page writes the sign of its money to it."""
    if " ".join(held.split()) == " ".join(want.split()):
        return True
    if SUM.fullmatch(held.strip()):
        held = re.sub(r"[^\d.,-]", "", held)
    try:
        return float(held.replace(",", "")) == float(want.replace(",", ""))
    except ValueError:
        return False


def _enters(node: Node) -> bool:
    """An entry of a list or a menu; one that can be ticked is told as a tick box."""
    return node.role in ENTRIES or str(node.read(access.ARIA_ROLE) or "").startswith(("menuitem", "option"))


def _digits(text: str) -> str:
    return re.sub(r"\D", "", text)


def _worded(entry: Node) -> re.Pattern:
    return re.compile(rf"(?<!\w){re.escape(_bare(entry))}(?!\w)", re.I)


def _bare(entry: Node) -> str:
    """An entry's words without the name of a sign beside them."""
    words = uia.norm(" ".join(dict.fromkeys(k.name for k in entry.under() if k.role == "text" and k.name)))
    return (words or uia.norm(entry.name)).casefold()


def _named(entry: Node) -> tuple[str, str]:
    """(what names an entry, what is said under it): its first line of words, which a page may write in pieces (Wikipedia marks the
    letters typed), and the rest."""
    pieces = [k for k in entry.under() if k.role == "text" and k.name and not k.kids]
    if not pieces:
        return entry.name, ""
    middle, high = pieces[0].centre()[1], pieces[0].rect[3]
    first = [k for k in pieces if abs(k.centre()[1] - middle) <= high / 2]
    said = "".join("".join(k.name.split()) for k in first).casefold()
    whole = entry.name or uia.norm(" ".join(k.name for k in pieces))
    # The browser spells the name as it is read, with its spaces: the part of it that is the first line.
    label = next((whole[:n] for n in range(1, len(whole) + 1) if "".join(whole[:n].split()).casefold() == said), "")
    if not label:
        label, rest = uia.norm(" ".join(k.name for k in first)), uia.norm(" ".join(k.name for k in pieces if k not in first))
    else:
        rest = uia.norm(whole[len(label):])
    return label, rest


def _offer(entry: Node) -> str:
    """An entry as it is told as an offer: its name, then what is said under it, which select_option takes either way."""
    label, rest = _named(entry)
    return clip(f"{label}{UNDER}{rest}" if rest else label or entry.name, OFFER_CHARS)


def _within(held: str, entry: Node) -> bool:
    """A field holds words of the entry only, as a page writes "London Euston" for "London Euston (EUS)"."""
    words = set(re.findall(r"\w+", held.casefold()))
    # By the name the browser reads out: the pieces a page marks the typed letters with are no words ("Marie Cur" "ie").
    return bool(words) and words <= set(re.findall(r"\w+", (entry.name or _bare(entry)).casefold()))


def _gained(held: str, was: str, entry: Node) -> bool:
    """A field came to hold a word of the entry that it did not hold before, and more than the letters that begin it as they are typed."""
    name = uia.norm(entry.name or _bare(entry)).casefold()
    new = set(re.findall(r"\w+", held.casefold())) - set(re.findall(r"\w+", was.casefold()))
    return not name.startswith(uia.norm(held).casefold()) and bool(new & set(re.findall(r"\w+", name)))


def _matching(entries: list[Node], want: str) -> list[Node]:
    want = uia.norm(want).casefold()
    spelled = "".join(want.split())
    # An entry by its name alone comes before one whose words hold it: "Lisbon" is not "Lisbon Airport".
    for fits in (lambda e: "".join(_named(e)[0].split()).casefold() == spelled, lambda e: _bare(e) == want,
                 lambda e: uia.norm(_offer(e)).casefold() == want):
        hits = [e for e in entries if fits(e)]
        if hits:
            return hits[:1] if len({_bare(e) for e in hits}) == 1 else hits
    for fits in (lambda name: name == want, lambda name: name.startswith(want), lambda name: want in name):
        hits = [e for e in entries if fits(uia.norm(e.name).casefold())]
        if hits:
            return hits[:1] if len({e.name for e in hits}) == 1 else hits
    return []
