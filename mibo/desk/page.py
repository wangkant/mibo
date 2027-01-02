"""A page in the person's own browser as it is read from outside: the window's tabs, address and dialogs, and the page
as lines in the grammar every look prints (`[id] role "name" = value states`), frames, true link targets and all.

Everything here is what the page says of itself. What a press relies on is held against what is drawn (see/drawn.py)."""
from __future__ import annotations

import contextlib
import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote, urlsplit

from mibo.desk import shape
from mibo.system import access, uia, win32
from mibo.system.access import Node
from mibo.system.browser import PROFILE_BUTTON
from mibo.text.money import SUM
from mibo.text.pagewords import SECRET_LABEL, clip, quote, well_formed
from mibo.text.viewpart import STATE_MAX
from mibo.web import gate, signin

# Frames and pages the person fills in themselves beside gate.secret's sign-in addresses: payment services' card fields and
# checks for people; and what makes a page one whose lines cannot tell what it asks of them (the page judge's to read).
FRAMES = json.loads((Path(__file__).resolve().parents[1] / "data" / "person_frames.json").read_text(encoding="utf-8"))
CHECK_PATH = re.compile("|".join(FRAMES["check"]["paths"]), re.I)
DOUBT_ADDRESS, DOUBT_TEXT = re.compile(FRAMES["doubt"]["address"], re.I), FRAMES["doubt"]["text_max"]
# What stands between the person and a page, the strongest first: "box" is a sign-in box over a page that reads.
WALLS = ("check", "sign in", "payment", "box")
# The page judge's answers (web/pagejudge.py) as walls.
JUDGED = {"readable": "", "account": "sign in", "check": "check", "box": "box"}
# How a frame of the person's is headed; a sign-in's words name their accounts and are not read.
FRAME_SAYS = {"check": "a check for people, theirs to do", "payment": "a payment form, theirs to fill in: its words, none of its controls",
              "sign in": "a sign-in, theirs to do: not read"}
# A page is read again until it stands still, this long at most, between readings this long apart.
SETTLE_S, STILL_S = 8.0, 0.25
# It stands still once its lines stayed the same this long: the idle time of Playwright's networkidle and of browser-use's
# wait_for_network_idle_page_load_time.
QUIET_S = 0.5
# After a page opens or goes elsewhere it is watched this long more for what comes up late, as a notice of cookies [own choice].
BOXES_S = 1.0
# A look is given the last reading unread only this soon after it, as desk/view.py FRESH_S gives a program's last snapshot.
FRESH_S = 1.5
# Firefox's own button while a page loads (browser/base/content/navigator-toolbox.inc.xhtml), the same in every language.
GECKO_STOP = "stop-button"
# What a look says of a page that has not come, in place of its lines.
LOADING = "(still loading: the page has not come yet, or only part of it; look again in a moment)"
UNDRAWN = "(the page has not drawn yet: look again in a moment)"
# How long after a step a tab that comes up is still the step's [own choice].
OWN_S = 3.0
# How long a window's tabs are asked for while its browser answers nothing [own choice].
TABS_S = 2.0
SLOW_STILL_S = 1.2
# The line round what a question is about, in the interface's accent (tokens.css).
ASKED_ABOUT = (31, 111, 209)
# How long a page may take to tell of itself once some of its window is in sight (`Sight`) [own choice].
WAKES_S = 4.0
# How long such a window stays under the others before it comes in sight again: within a moment Chromium goes on holding it for
# covered, and draws nothing new [own choice].
COVERED_S = 0.15
# How long Firefox takes to bring such a page up to date once some of it is in sight [own choice].
TELLS_S = 0.4
# Characters of a name, a value and an address on one line, and nameless controls described in one look.
NAME_MAX, VALUE_MAX, ADDRESS_MAX, UNNAMED_MAX = 150, 400, 100, 16
# Of the name of a card whose words stand under it, and of the words of a cell that has controls among them.
CARD_NAME_MAX, CELL_MAX = 60, 80
# The parts of a browser's own window that hold others.
HOLDERS = {"pane", "group", "toolbar", "tablist", "custom", "window", "titlebar"}
GECKO_WINDOW = "MozillaWindowClass"
# What the browsers call their address field and their Back and Forward buttons, by class or id: neither changes with their
# language. Chromium's two share one class, Back first (chrome/browser/ui/views/toolbar/back_forward_button.h, toolbar_view.cc).
ADDRESS_FIELDS = {"OmniboxViewViews", "urlbar-input"}
BACK_BUTTONS = {"BackForwardButton", "back-button"}
FORWARD_BUTTONS = {"forward-button"}
# How a page's own dialog (alert, confirm, prompt, "leave this page?") is told from what the browser itself asks.
PAGE_DIALOGS = ("JavaScript", "commonDialog")
PRESSED = {"button", "link", "checkbox", "radio", "combobox", "menuitem", "tab", "treeitem", "listitem", "row", "slider",
           "spinbutton", "textbox", "clickable", "editor", "date"}
CONTROLS = ("button", "link", "tab", "menuitem")
LISTS = {"list", "table", "grid", "tree", "menu"}
CELLS = {"cell", "gridcell", "columnheader", "rowheader"}
FIELDS = {"textbox", "editor", "combobox", "spinbutton", "date"}
# Parts of a date or time by the range each takes, which no language changes: month, day, year, hours, minutes.
YEAR_FROM = 1000
# How the look's own lines begin. A page's words that begin so are put in quotes, so that none reads as a control or an edge.
OWN_LINE = re.compile(r"\W*\[\d+\]|\s*(?:---|\[/?page\]|##|\||\.\.\.|\(picture)")
# What a new window shows before the page it was opened for.
FIRST_PAGES = ("about:blank", "about:home", "://newtab", "://new-tab-page", ":newtab")
# A number and the one word of what it counts.
_TALLY = re.compile(r"^\d[\d.,]*(?=\s?[^\W\d_]{1,16}$)")
# What a field holds, among the words an element stands with.
HOLDS = "= "
_CLOCK = re.compile(r"(?<!\d)\d{1,2}(?::\d\d)+(?!\d)")
OWN_REF, _DIGIT = re.compile(r"^\W*\[\d+\] "), re.compile(r"\d")
# A number that counts on by itself while a page stands: a day, a minute, a clock [own choice]; and a line that is a number alone.
_COUNTS, _COUNT = re.compile(r"(?<!\d)\d{1,2}(?::\d\d)*(?!\d)"), re.compile(r"\d[\d.,:\s-]*")
# Firefox tells the parts of a date by their names alone, in its own language, and the halves of a day by what they show: as
# its translations have them (toolkit/locales, datetimebox.ftl) and as Intl.DateTimeFormat writes them.
GECKO_PART = "datetime-edit-field"
PART_WORDS = {
    "year": {"year", "jahr", "ann\u00e9e", "a\u00f1o", "ano", "\u0433\u043e\u0434", "\u5e74", "\u5e74\u4efd", "\ub144", "\uc5f0\ub3c4", "\ub144\ub3c4"},
    "month": {"month", "monat", "mois", "mes", "m\u00eas", "\u043c\u0435\u0441\u044f\u0446", "\u6708", "\u6708\u4efd", "\uc6d4"},
    "day": {"day", "tag", "jour", "d\u00eda", "dia", "\u0434\u0435\u043d\u044c", "\u65e5", "\uc77c"}}
EARLY = {"am", "\u4e0a\u5348", "\u5348\u524d", "\uc624\uc804"}
LATE = {"pm", "\u4e0b\u5348", "\u5348\u5f8c", "\uc624\ud6c4"}


@dataclass
class Shell:
    """A browser window without its page: `doc` the page's own document."""
    doc: Node | None = None
    address: Node | None = None
    back: Node | None = None
    forward: Node | None = None
    tabs: list[Node] = field(default_factory=list)
    dialogs: list[Node] = field(default_factory=list)
    # The name of the button that says whose window it is.
    profile: str = ""
    # Whether the browser is still loading the page, or going to another that has not come yet.
    loading: bool = False


def tabs_of(hwnd: int) -> list[Node]:
    """The window's tabs, read now."""
    return shell_now(hwnd).tabs


def shell_now(hwnd: int) -> Shell:
    """The window's own parts, read now: a browser busy with a page it is drawing, a new tab too, or closing a list of its own,
    answers nothing for a moment."""
    end = time.monotonic() + TABS_S
    while True:
        try:
            return shell(hwnd)
        except Exception:
            if time.monotonic() >= end or not win32.alive(hwnd):
                raise
            time.sleep(0.1)


def shell(hwnd: int) -> Shell:
    """The window's own parts, read a level at a time so that no page is read on the way."""
    found, docs = Shell(), []
    # Firefox tells every part of a window that others cover as out of sight, its page too.
    gecko, title = win32.class_of(hwnd) == GECKO_WINDOW, win32.title_of(hwnd)
    todo = [access.window(hwnd)]
    while todo:
        part = todo.pop(0)
        for kid in part.kids:
            auto = str(kid.read(access.AUTO) or "")
            found.loading = found.loading or auto == GECKO_STOP
            known = kid.role in (*HOLDERS, "document", "tab") or {kid.cls, auto} & (ADDRESS_FIELDS | BACK_BUTTONS | FORWARD_BUTTONS)
            if kid.off and kid.role != "window" and not (gecko and known):
                continue
            if kid.role == "document" and (gate.web(kid.value) or access.now(kid, access.ARIA_ROLE) != "dialog"):
                docs.append(kid)
            elif kid.role in ("window", "document") or kid.read(access.ARIA_ROLE) in ("dialog", "alertdialog"):
                found.dialogs.append(kid)
            elif kid.role == "tab":
                found.tabs.append(kid)
            elif {kid.cls, auto} & ADDRESS_FIELDS:
                found.address = kid
            elif {kid.cls, auto} & FORWARD_BUTTONS or (kid.cls in BACK_BUTTONS and found.back is not None):
                found.forward = found.forward or kid
            elif {kid.cls, auto} & BACK_BUTTONS:
                found.back = kid
            elif kid.cls == PROFILE_BUTTON:
                found.profile = kid.name
            elif kid.role in HOLDERS:
                todo.append(access.again(kid, access.CHILDREN))
    # Firefox tells its own dialogs as documents, and a page may call itself one: a dialog stands over a page of the web, and the
    # window does not go by its name.
    called = [one for one in found.dialogs if one.role == "document" and (one.name in title or not any(gate.web(doc.value) for doc in docs))]
    found.dialogs = [one for one in found.dialogs if one not in called]
    if called:
        docs = called
    # A sidebar or the browser's own tools show documents too: the page is the one with the most room. Firefox tells the pages of
    # the tabs behind as well, out of sight like everything where the window is covered: none of those is the page.
    behind = {tab.name for tab in found.tabs if not tab.read(access.SELECTED)} - {tab.name for tab in found.tabs if tab.read(access.SELECTED)}
    found.doc = max(docs, key=lambda d: (not d.off, d.name not in behind, bool(d.name) and d.name in title, d.rect[2] * d.rect[3]), default=None)
    # Chromium's reload button stays as it is while a page loads, but its address field shows where the window goes at once.
    found.loading = found.loading or (found.address is not None and going(found.address.value, found.doc.value if found.doc is not None else ""))
    return found


def going(shown: str, url: str) -> bool:
    """Whether the address field shows an address other than the page's: the window goes there and the page has not come yet. The
    field leaves the scheme and www. out, shows the path unescaped and may leave it out; words that are no address are a search being
    typed."""
    def page_of(address: str) -> tuple[str, str]:
        parts = urlsplit(address if "://" in address or address.startswith("about:") else f"//{address}")
        host = (parts.hostname or "").removeprefix("www.")
        return host.encode().decode("idna") if "xn--" in host else host, unquote(parts.path).rstrip("/")
    shown = shown.strip()
    if "." not in shown or any(c.isspace() for c in shown):
        return False
    (host, path), (page_host, page_path) = page_of(shown), page_of(url)
    return host != page_host or (bool(path) and path != page_path)


class Sight:
    """A context: for as long as it lasts a window that others cover whole has a hair's breadth in sight, at the edge of the
    screen. Chromium tells nothing of a page that nobody can see and takes nothing for it, and a new window of Firefox's loads none.
    What is read meanwhile is told as if the window stood where it belongs."""

    def __init__(self, hwnd: int):
        self.hwnd, self.deep = hwnd, 0
        self.edge = None
        # When it came in sight, for who takes its picture, and when it went back.
        self.since = self.went = 0.0

    def __enter__(self) -> Sight:
        self.deep += 1
        if self.deep == 1:
            self._out()
        return self

    def __exit__(self, *exc) -> None:
        self.deep -= 1
        if not self.deep:
            self._back()

    def anew(self) -> bool:
        """A window others cover whole comes in sight once more, False where it is in sight: Chromium may have held one at the edge for
        covered, and drawn and loaded nothing since; Firefox brings a covered page up to date ever more rarely."""
        if self.edge is not None:
            with self.rests():
                return True
        if win32.class_of(self.hwnd) != GECKO_WINDOW or win32.minimized(self.hwnd) or not win32.covered_whole(self.hwnd):
            return False
        with win32.at_the_edge(self.hwnd):
            time.sleep(TELLS_S)
        return True

    @contextlib.contextmanager
    def rests(self):
        """The window where it belongs meanwhile: for real keys and the pointer, and while the person is asked."""
        deep, self.deep = self.deep, 0
        self._back()
        try:
            yield
        finally:
            self.deep = deep
            if deep:
                self._out()

    def _out(self) -> None:
        # A window the person closed meanwhile (pagehands hand_over) has no edge to go to.
        if not win32.alive(self.hwnd) or win32.minimized(self.hwnd) or not win32.covered_whole(self.hwnd):
            return
        if win32.class_of(self.hwnd) == GECKO_WINDOW:
            # Firefox tells of a covered page, but begins none in a new window before that was drawn for the first time.
            doc = shell(self.hwnd).doc
            if doc is not None and not doc.value.endswith(FIRST_PAGES):
                return
        time.sleep(max(0.0, self.went + COVERED_S - time.monotonic()))
        self.edge = win32.at_the_edge(self.hwnd)
        access.shifted(self.edge.__enter__())
        self.since = time.monotonic()
        while shell(self.hwnd).doc is None and time.monotonic() < self.since + WAKES_S:
            time.sleep(0.1)

    def _back(self) -> None:
        if self.edge is not None:
            edge, self.edge = self.edge, None
            access.shifted(0)
            edge.__exit__(None, None, None)
            self.went = time.monotonic()


def for_person(url: str) -> bool:
    """A frame never read or acted in: payment, sign-in or a bot check."""
    return bool(person_kind(url))


def person_kind(url: str, top: bool = False) -> str:
    """What a frame (or with `top`, a page) the person fills in themselves is: "check", "payment" or "sign in"; "" for any
    other. A page is told by its address as a check or a sign-in alone: at an account's own they are in already, and a shop's
    checkout address names no form of the person's until a payment frame stands on it."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()

    def hosted(kind: str) -> bool:
        return any(host == known or host.endswith("." + known) for known in FRAMES[kind]["hosts"])
    if hosted("check") or CHECK_PATH.search(parts.path):
        return "check"
    if hosted("payment"):
        return "payment"
    kind = gate.secret_kind(url)
    if top:
        return "sign in" if kind == "sign in" else ""
    return "sign in" if kind == "account" else kind


def stronger(*walls: str) -> str:
    return min(filter(None, walls), key=WALLS.index, default="")


def frame_host(node: Node) -> bool:
    """A frame's own element: Chromium tells some as a group whose value is the frame's address (reCAPTCHA's anchor)."""
    return node.role == "document" or (node.role in ("group", "custom", "pane") and gate.web(node.value))


class PageView:
    """One browser window's page as the last look read it; acts go by the ids that look printed."""

    def __init__(self, hwnd: int, *, halted: Callable[[], str] = lambda: "", mine: bool = True, own: set[str] | None = None):
        win32.dpi_aware()
        self.hwnd, self.halted = hwnd, halted
        # Whether the window is Mibo's own. The tabs worked in, by their keys: the one the work began in and those its own steps
        # opened (until `own_until`, the last such step having begun at `began`); the others, which are the person's and are not
        # told; the one worked in last; and whether one of theirs is in front now.
        self.mine = mine
        self.known: set[str] = set()
        self.theirs: set[str] = set()
        self.worked = ""
        self.began, self.own_until, self.taken_over = 0.0, 0.0, False
        # The tabs of every page of Mibo's in this window, shared by their views (desk/panel.py), and whether one of the others is in
        # front of this one's: neither theirs nor read as this page.
        self.own = own if own is not None else set()
        self.aside = False
        self.pid = win32.pid_of(hwnd)
        # When they last pressed something outside the work's windows, which may open a page of theirs here.
        self.elsewhere: Callable[[], float] = lambda: 0.0
        # Whether an address is of a site they closed: a frame of one is not read either.
        self.closed: Callable[[str], object] = lambda url: ""
        self.sight = Sight(hwnd)
        self.shell = Shell()
        self.url = self.title = ""
        self.ids: dict[str, int] = {}
        self.nodes: dict[int, Node] = {}
        # Each id's role as the lines say it, the address of the frame it is in, and the texts with where they stand.
        self.roles: dict[int, str] = {}
        self.where: dict[int, str] = {}
        self.texts: list[tuple[str, tuple]] = []
        # All the page says, line by line, what is scrolled out of sight too; and the fields Mibo wrote in since the look, by their keys.
        self.whole: list[str] = []
        self.wrote: set[str] = set()
        self.lines: list[str] = []
        self.spans: dict[int, tuple[int, int]] = {}
        # The controls as the last look printed them, which its reader's steps are planned on.
        self.looked: dict[int, Node] = {}
        # The controls of the page's own dialog, each with what that says, and the window's tabs; what stands by a nameless control.
        self.dialogs: dict[int, str] = {}
        self.tabs: set[int] = set()
        self.beside: dict[int, str] = {}
        self.cut: list[tuple[int, int]] = []
        self.looks = 0
        # Firefox tells what changed in a window that others cover about once a second.
        self.waits = 2.5 if win32.class_of(hwnd) == GECKO_WINDOW else 1
        self.wall = self.asks = ""
        # The wall the page's frames and fields make, and the page's own where it is one ("check" or "sign in"); what the page
        # judge answered, by address and title.
        self.framed = self.walled = ""
        self.judged: dict[tuple[str, str], str] = {}
        self.left = 0
        # Where the last picture was taken from, and how much it was made smaller.
        self.taken = (0, 0, 1.0)
        # Whether the last reading holds only what is in view, and so did the one the look printed; whether the page was still loading
        # when it was read; a frame of it that is; where the page goes on past what is in view (_beyond).
        self.bounded = self.looked_bounded = False
        self.loading = self.busy = False
        self.beyond = ""
        # The document that showed lines and since when.
        self.came: tuple[str, float] = ("", 0.0)
        # When the page was last read standing still and what it was then (its document, address, title, loading), and whether a step
        # began since.
        self.settled = 0.0
        self.marks: tuple = ()
        self.stepped = False

    # --- reading

    def read(self, whole: bool = True) -> str:
        """The page read once, as it stands; its address. Not `whole`: only what is in view; of a page the browser tells as out of view
        whole, as Firefox does one that is covered or not drawn yet, the head of it."""
        self.shell = shell(self.hwnd)
        told = self._tabs_told()
        others = {tab.key() for tab in self.shell.tabs} & (self.own - self.known)
        self.left = max(0, len(self.shell.tabs) - max(1, len(told)) - len(others))
        self.bounded, self.beyond = False, ""
        if self.taken_over or self.aside:
            self.nodes, self.roles, self.where, self.texts, self.whole, self.lines, self.spans, self.dialogs, self.tabs = {}, {}, {}, [], [], [], {}, {}, set()
            return self.url
        doc = self.shell.doc
        self.title = doc.name if doc is not None else win32.title_of(self.hwnd)
        self.url = doc.value if doc is not None else ""
        one = _Print(self)
        for dialog in self.shell.dialogs:
            one.dialog(access.again(dialog))
        self.asks = one.asks
        if len(told) > 1:
            one.tabs(told)
        if doc is not None and gate.web(self.url):
            seen = None if whole else access.again(doc, access.HEAD if doc.off else access.IN_VIEW)
            if seen is not None and not seen.kids and not doc.off:
                # Firefox tells a page it has not drawn yet as out of view.
                seen = access.again(doc, access.HEAD)
            self.bounded = seen is not None and bool(seen.kids)
            doc = seen if self.bounded else access.again(doc)
            if doc.off:
                for node in doc.under():
                    node.off = False
            if self.bounded:
                self.beyond = _beyond(doc, access.cut_short())
            one.page(doc)
        self.nodes, self.roles, self.where, self.texts, self.whole = one.nodes, one.roles, one.where, one.texts, one.whole
        self.lines, self.spans, self.framed, self.dialogs, self.tabs = one.lines, one.spans, one.wall, one.dialogs, one.tabbed
        self.busy = self.shell.loading or one.busy
        self.walls()
        return self.url

    def key(self) -> str:
        """The key of the page's document, which a page that only rewrites its address or a part of itself keeps."""
        return self.shell.doc.key() if self.shell.doc is not None else ""

    def walls(self) -> None:
        """What stands between the person and the page: its frames and fields, its own address and the page judge's answer."""
        top = person_kind(self.url, top=True) if gate.web(self.url) else ""
        # A consent page at an authorization request is the grant's, asked every time (gate.authorizes), no sign-in.
        top = "" if top == "sign in" and gate.authorizes(self.url) else top
        judged = JUDGED[self.judged.get((self.url, self.title), "readable")]
        self.wall = stronger(self.framed, top, judged)
        self.walled = "check" if "check" in (top, judged) else "sign in" if top == "sign in" else ""

    def doubt(self) -> dict:
        """What the page judge is asked about a page whose lines cannot tell what it asks of the person, as reader.js marks one
        `suspect`: an address that may be a check's, a sign-in frame over it, or little text with no field to fill or with a way
        into a sign-in. {} for a page told already."""
        if self.walled or self.wall in ("sign in", "payment") or not gate.web(self.url) or (self.url, self.title) in self.judged:
            return {}
        signs_in = any(self.roles[i] == "link" and signin.in_flow(n.value) for i, n in self.nodes.items())
        short = len(" ".join(self.whole)) < DOUBT_TEXT and (signs_in or not any(role in FIELDS for role in self.roles.values()))
        if not (short or self.wall == "box" or DOUBT_ADDRESS.search(urlsplit(self.url).path)):
            return {}
        check = self.wall == "check"
        hints = {"kind": "verification" if check else "", "evidence": "a frame of a check for people" if check else "",
                 "prompt": "a sign-in frame" if self.wall == "box" else "", "account": "out" if signs_in else "", "flow": signin.in_flow(self.url)}
        return {"url": self.url, "title": self.title, "text": "\n".join(self.lines), "hints": hints}

    def _tabs_told(self) -> list[Node]:
        """The tabs the character may know of. A browser that brought back the person's last session has the page in their window,
        and a link they press elsewhere opens in the window used last."""
        tabs = self.shell.tabs
        keys = {tab.key() for tab in tabs}
        # A tab that came up before another page of Mibo's in the window told it as one its step opened is not theirs.
        self.theirs -= self.own
        front = next((tab.key() for tab in tabs if tab.read(access.SELECTED)), "")
        if not self.known and front:
            self.mine = self.mine and keys - {front} <= self.own
            self.known, self.theirs = {front}, keys - {front} - self.own
        if self.known:
            own = time.monotonic() < self.own_until and self.elsewhere() < self.began
            (self.known if own else self.theirs).update(keys - self.known - self.theirs - self.own)
            if self.mine:
                self.own |= self.known
        self.taken_over = front in self.theirs
        self.aside = bool(front) and bool(self.known) and front not in self.known | self.theirs
        self.worked = front if front in self.known else self.worked
        return [tab for tab in tabs if tab.key() in self.known]

    def take(self, tab: str) -> None:
        """The tab of this page, before it is first read: another may be in front of it."""
        self.known, self.worked = {tab}, tab

    def front_tab(self) -> str:
        """The key of the tab in front of the window, read now."""
        return next((tab.key() for tab in tabs_of(self.hwnd) if tab.read(access.SELECTED)), "")

    def own_tab(self) -> Node | None:
        """The tab worked in, while one of theirs is in front of it."""
        return next((tab for tab in self.shell.tabs if tab.key() == self.worked), None) if self.taken_over else None

    @contextlib.contextmanager
    def stepping(self, opens: bool = True):
        """A step of the character's. A tab that comes up during one that can open one (`opens`), or a little after it, is its own,
        unless they pressed something elsewhere meanwhile."""
        self.shell.tabs = shell_now(self.hwnd).tabs
        self._tabs_told()
        opens = opens and not self.taken_over
        self.stepped = True
        if opens:
            self.began, self.own_until = time.monotonic(), float("inf")
        try:
            yield
        finally:
            if opens:
                self.own_until = time.monotonic() + OWN_S

    def settle(self, most: float = SETTLE_S, *, whole: bool = False, boxes: bool = False) -> None:
        """The page read until its lines and whether it loads stayed the same for QUIET_S over two readings or more (a clock, a count
        and what it is scrolled to aside), `most` seconds at most; `boxes`: and BOXES_S at least from when it first showed, for what
        comes up late. A page that never ends loading, or has not come yet, is told as still loading."""
        end = time.monotonic() + most
        before, since, shown, nudged, busy = None, 0.0, 0.0, False, False
        while True:
            if self.shell.doc is None and not nudged and self.waits == 1 and time.monotonic() > end - most / 2:
                nudged = True
                win32.nudge(self.hwnd)
            began = time.monotonic()
            try:
                self.read(whole)
                busy = self.busy
                # A window of Mibo's own stands on the browser's first page until the address is there.
                early = self.mine and not self.looks and (not self.url or self.url.rstrip("/").endswith(FIRST_PAGES))
                # A page of the browser's own is told and not read: it has no lines to wait for.
                told = self.lines or self.taken_over or (self.url and not gate.web(self.url))
                state = None if early or not told else (bool(busy), self.key(), _page(self.url), tuple(map(steady, self.lines)))
            except Exception:
                # A page being replaced goes away under the read.
                state = busy = None
            now = time.monotonic()
            # A state stands from the start of the first reading that found it.
            if state is None or state != before:
                since = began
            elif now - since >= QUIET_S and (not boxes or now - shown >= BOXES_S):
                break
            shown = shown or (began if state is not None else 0.0)
            if now >= end or self.halted():
                break
            before = state
            time.sleep(STILL_S if self.waits == 1 else SLOW_STILL_S)
        if state is None and busy is None:
            self.read(whole)
        now, key = time.monotonic(), self.key()
        if self.lines and self.came[0] != key:
            self.came = (key, now)
        # One that showed its lines a whole wait ago is taken as come though it still loads something: Firefox's stop button stays on
        # time.is.
        self.loading = bool(self.busy) and (not self.lines or self.came[0] != key or now - self.came[1] < SETTLE_S)
        self.stepped, self.settled = False, now
        self.marks = self._marks(self.shell)

    def _marks(self, parts: Shell) -> tuple:
        doc = parts.doc
        return (doc.key(), doc.value, doc.name, parts.loading) if doc is not None else ()

    def unmoved(self) -> bool:
        """Whether the page stands as it was last read standing still: no step began since, and its document, address, title and
        loading are the same."""
        return bool(self.settled) and not self.stepped and bool(self.marks) and self._marks(shell(self.hwnd)) == self.marks

    def look(self, most: int = STATE_MAX, settle: float = SETTLE_S, *, again: bool = True, whole: bool = False) -> str:
        """The page printed, at most `most` characters; read standing still once more unless not `again`, it is `unmoved` and was read
        within FRESH_S; `whole`: not only what is in view."""
        if not win32.alive(self.hwnd):
            raise uia.Refused("[gone] the window is closed")
        with self.sight:
            # The first look is watched for what comes up late (settle's boxes).
            still = bool(self.looks) and self.unmoved() and not self.loading
            # A page changes in place with nothing to tell it (a clock, a chat, their own hand): an older reading is read anew.
            again = again or time.monotonic() - self.settled >= FRESH_S
            read = again or not still
            if not still:
                self.settle(settle, boxes=not self.looks)
                # A window others cover whole may have drawn nothing yet when it came in sight: once more.
                if self.blank() and self.sight.anew():
                    self.settle(settle)
            elif again and not whole:
                # Stood still when last read and no step since: read once as it stands, for a clock, a feed or a player never
                # stands still (time.is waited the whole cap at every look).
                self.read(False)
            if whole and (self.bounded or (again and still)):
                self.read()
                read = True
            self.looks += 1
            self.looked, self.looked_bounded, self.wrote = dict(self.nodes), self.bounded, set()
            if read:
                self._nameless()
        return self.printed(most)

    def blank(self) -> bool:
        """Whether nothing of the page has come: no document, or one with no address and nothing in it."""
        return not (self.taken_over or self.aside or self.lines) and (self.shell.doc is None or not self.url)

    def printed(self, most: int = STATE_MAX) -> str:
        """The page as the last look read it, at most `most` characters."""
        body = self.lines or [LOADING if self.loading else UNDRAWN if self.blank() else "(the page says nothing of itself: a picture shows it)"]
        head = _fit(body, most * 0.8) if _fit(body, most) < len(body) else len(body)
        self.cut = []
        if head < len(body):
            tail = _fit(body[::-1], most * 0.2)
            self.cut = [(head, len(body) - tail)]
            body = [*body[:head], f"... {len(body) - head - tail} lines cut here", *body[len(body) - tail:]]
        return well_formed("\n".join([f"[page] {quote(clip(self.title, 80))} {self.url}", *body, "[/page]"]))

    # Takes the window's picture; pageacts gives one that also draws what others cover.
    pictured = None

    def _nameless(self) -> None:
        """Controls with no name said by how they look and what stands by them, as in any other window."""
        bare = [i for i, n in self.nodes.items() if not n.name and self.roles[i] != "tab" and n.rect[2] and not n.off]
        if not bare:
            return
        image, origin = (self.pictured or (lambda: win32.capture(self.hwnd)))()
        for i in bare[:UNNAMED_MAX]:
            at, near = self.spans[i][0], shape.label(self.nodes[i].rect, self.texts)
            self.beside[i] = near
            said = shape.looks(image, self.nodes[i].rect, origin) + (f"; {near}" if near else "")
            head = f"[{i}] {called(self.nodes[i], self.roles[i])}"
            self.lines[at] = self.lines[at].replace(head, f"{head} (no name: {said})", 1)

    # --- one control

    def node(self, ident) -> Node:
        found = self.nodes.get(ident)
        if found is None and self.bounded:
            # Out of view since, or given by a look that read the whole page.
            self.read()
            found = self.nodes.get(ident)
        if found is None:
            raise uia.Refused(f"[failed] [{ident}] is not on the latest page; look again")
        return found

    def describe(self, ident) -> str:
        n = self.nodes.get(ident)
        return f"[{ident}]" if n is None else f"[{ident}] {called(n, self.roles[ident])}" + (f" {quote(clip(n.name, 60))}" if n.name else "")

    def live(self, ident: int) -> Node:
        """The control read again: still the kind and name the look printed, and where others are called the same, still beside the
        words it stood with; else refused."""
        was = self.node(ident)
        try:
            fresh = self.fresh(was)
        except Exception:
            raise uia.Refused(f"[stale] {self.describe(ident)} is gone since your look; nothing was done. Look again") from None
        if fresh.role != was.role or (fresh.name != was.name and self.roles[ident] not in FIELDS):
            raise uia.Refused(f"[stale] {self.describe(ident)} is now {quote(clip(fresh.name, 60))} since your look; "
                              "nothing was done. Look again")
        if self._alike(ident):
            # Read as the words it stood with were: what is in view alone, or the whole page.
            seen = self.looked_bounded if ident in self.looked else self.bounded
            scopes = (access.IN_VIEW, access.SUBTREE) if seen else (access.SUBTREE,)
            here = next((n for scope in scopes for n in access.again(self.shell.doc, scope).under() if n.key() == fresh.key()), None)
            if here is not None:
                here = named(boxed(here)) if was.name else boxed(here)
                # A page may write other words into its rows and leave their buttons where they are.
                if not self.still(ident, here, self.company(self.looked.get(ident, was))):
                    raise uia.Refused(f"[stale] {self.describe(ident)} stands beside other words since your look; nothing was done. Look again")
                return here
        return fresh

    def _alike(self, ident: int) -> bool:
        """Whether other controls of the page are called the same."""
        return self.shell.doc is not None and ident not in self.dialogs and ident not in self.tabs and sum(
            (self.roles[i], n.name) == (self.roles[ident], self.nodes[ident].name) for i, n in self.nodes.items()) > 1

    def company(self, node: Node) -> set[str]:
        """`company`, without the fields Mibo wrote in since the look: what stands there now is its own doing."""
        return company(node, self.wrote)

    def still(self, ident: int, now: Node, was: set[str]) -> bool:
        """Whether a control stands with the words it did (`company`). A count or a clock among them may have gone on, where a word that
        stayed is of its own row and of no other."""
        words = self.company(now)
        if words == was or _tallied(words) != _tallied(was):
            return words == was
        others = [self.company(n) for i, n in self.nodes.items() if i != ident and (self.roles[i], n.name) == (self.roles[ident], now.name)]
        return not others or bool((words & was) - set().union(*others))

    def fresh(self, was: Node) -> Node:
        """An element read again. Where the page drew it anew in the meantime, as one that refreshes itself does, the one of the
        same name that stands with the same words."""
        try:
            # A control with nothing in it is read alone (TreeScope_Element).
            now = boxed(access.again(was, access.SUBTREE if was.kids else access.ELEMENT))
            if now.rect[2] or not was.rect[2]:
                return named(now) if was.name else now
        except Exception:
            now = None
        beside, end, anew = company(was), time.monotonic() + self.waits, False
        while True:
            doc = shell(self.hwnd).doc
            there = [] if doc is None else [n for n in access.again(doc).under() if n.role == was.role and (n.name or words_of(n)) == was.name]
            shared = sorted(((sum(len(word) for word in company(n) & beside if not word.isdecimal()), at) for at, n in enumerate(there)),
                            reverse=True)
            if shared and shared[0][0] and (not shared[1:] or shared[0][0] > shared[1][0]):
                return named(there[shared[0][1]])
            if time.monotonic() >= end:
                if anew or not self.sight.anew():
                    raise uia.Refused(f"[stale] {quote(clip(was.name, 60))} is gone since your look; nothing was done. Look again")
                end, anew = time.monotonic() + self.waits, True
            time.sleep(0.2)

    def held(self, ident: int) -> str:
        """What a field holds now, "" for a secret one."""
        fresh = access.again(self.node(ident))
        return "" if self.secret(fresh) else value_of(fresh, self.roles[ident])

    @staticmethod
    def secret(node: Node) -> bool:
        return node.secret or (node.role in ("textbox", "spinbutton") and bool(SECRET_LABEL.search(node.name)))

    # --- the picture

    def picture(self, long_edge: int = 0, ring: tuple | None = None) -> str:
        """The page as the window draws it, secret fields and the person's own frames painted over, as a JPEG in base64: for the
        model with each id of the last look at its control, for the person with a line round `ring` alone, what they are asked about."""
        from PIL import ImageDraw  # noqa: PLC0415 heavy

        from mibo.see.frame import LONG_EDGE, fit  # noqa: PLC0415 start
        image, (left, top) = (self.pictured or (lambda: win32.capture(self.hwnd)))()
        x, y, wide, high = self.shell.doc.rect if self.shell.doc is not None else (left, top, *image.size)
        draw = ImageDraw.Draw(image)
        for i, n in self.nodes.items():
            bx, by, bw, bh = n.rect
            box = (bx - left, by - top, bx - left + bw, by - top + bh)
            if self.secret(n):
                draw.rectangle(box, fill=(48, 48, 48))
            elif ring is None and not n.off and bw >= 4 and bh >= 4:
                draw.rectangle(box, outline=(255, 90, 0), width=2)
                draw.rectangle((box[0], box[1] - 13, box[0] + 8 + 7 * len(str(i)), box[1]), fill=(255, 90, 0))
                draw.text((box[0] + 3, box[1] - 13), str(i), fill=(255, 255, 255))
        for bx, by, bw, bh in self.private:
            draw.rectangle((bx - left, by - top, bx - left + bw, by - top + bh), fill=(48, 48, 48))
        if ring and ring[2]:
            rx, ry, rw, rh = ring
            draw.rectangle((rx - left - 5, ry - top - 5, rx - left + rw + 5, ry - top + rh + 5), outline=ASKED_ABOUT, width=4)
        image = image.crop((max(0, x - left), max(0, y - top), min(image.width, x - left + wide), min(image.height, y - top + high)))
        # The long edge, not the width: a tall page's picture is refused by some services (dsh 3a35a9249d).
        image, k = fit(image, long_edge or LONG_EDGE)
        if ring is None:
            self.taken = (max(x, left), max(y, top), 1 / k)
        return win32.jpeg64(image, 80)

    def on_screen(self, x: float, y: float) -> tuple[int, int]:
        """The screen's point of a point on the last picture."""
        left, top, less = self.taken
        return round(left + x * less), round(top + y * less)

    def shut(self, node: Node) -> bool:
        """A frame that is neither read nor worked: the person's own to fill in, or of a site they closed."""
        return frame_host(node) and gate.web(node.value) and bool(for_person(node.value) or self.closed(node.value))

    def open_parts(self, top: Node | None = None):
        """The elements of the page in their order, a frame that is shut without what is in it."""
        top = top or self.shell.doc
        for kid in top.kids if top is not None else ():
            yield kid
            if not self.shut(kid):
                yield from self.open_parts(kid)

    @property
    def private(self) -> list[tuple]:
        return [n.rect for n in self.open_parts() if self.shut(n)]


class _Print:
    """One pass over what was read: the lines it prints and what it finds."""

    def __init__(self, view: PageView):
        self.view = view
        self.nodes: dict[int, Node] = {}
        self.roles: dict[int, str] = {}
        self.where: dict[int, str] = {}
        self.texts: list[tuple[str, tuple]] = []
        self.whole: list[str] = []
        self.lines: list[str] = []
        self.spans: dict[int, tuple[int, int]] = {}
        self.run: list[Node] = []
        self.dialogs: dict[int, str] = {}
        self.tabbed: set[int] = set()
        self.wall = self.asks = ""
        self.frame = ""
        # How the browser words a press that is an element's own (`own_press`), read as they come up.
        self.verbs: set[str] = set()
        self.shares, self.leaves = False, 1
        self.kinds: dict[int, str] = {}
        # Whether the page or a frame of it in view says it is busy loading.
        self.busy = False

    def ident(self, node: Node, role: str) -> int:
        boxed(node)
        i = self.view.ids.setdefault(node.key(), len(self.view.ids) + 1)
        self.nodes[i], self.roles[i], self.where[i] = node, role, self.frame
        return i

    # --- round the page

    def dialog(self, node: Node) -> None:
        """A dialog over the page: the page's own is read with its buttons, what the browser itself asks is only told."""
        parts = list(_browsers(node))
        said = " ".join(dict.fromkeys(filter(None, (p.name for p in parts if p.role in ("text", "document") or p is node))))
        buttons = [p for p in parts if p.role == "button" and p.name]
        if not said and not buttons:
            return
        if not any(mark in f"{p.cls} {p.read(access.AUTO) or ''} {p.value}" for p in parts for mark in PAGE_DIALOGS):
            self.asks = self.asks or clip(said, 160)
            return
        head = f"--- the page's own dialog: {quote(clip(said, 400))} ---"
        self.lines.append(head)
        for p in parts:
            if p.role in ("button", "textbox") and (p.name or p.role == "textbox"):
                i = self.ident(p, "button" if p.role == "button" else "textbox")
                self.dialogs[i] = head
                self.line(i, p)

    def tabs(self, tabs: list[Node]) -> None:
        self.lines.append("--- the window's tabs ---")
        for tab in tabs:
            i = self.ident(tab, "tab")
            self.tabbed.add(i)
            self.spans[i] = (len(self.lines), len(self.lines) + 1)
            self.lines.append(f"[{i}] tab {quote(clip(tab.name, 80))}" + (" selected" if tab.read(access.SELECTED) else ""))
        self.lines.append("--- the page ---")

    # --- the page

    def page(self, doc: Node) -> None:
        self.view.shell.doc = doc
        self.busy = _busy(doc)
        self.shares = any(k.role == "text" and not k.kids and k.read(access.ACTION) and k.parent.read(access.ACTION) for k in doc.under())
        self.leaves = _leaves(doc)
        self.frame = doc.value
        for kid in doc.kids:
            self.walk(kid)
        self.flush()
        # A field's label answers a press too, by handing it to the field: it is that field's words, no control of its own.
        named = {n.name for i, n in self.nodes.items() if self.roles[i] in FIELDS or self.roles[i] in ("checkbox", "radio")}
        for i in [i for i, role in self.roles.items() if role == "clickable" and self.nodes[i].name in named]:
            self.lines[self.spans[i][0]] = theirs(self.nodes[i].name)
            del self.nodes[i], self.roles[i], self.where[i], self.spans[i]

    def flush(self) -> None:
        """The run of words gathered so far, one line for each line the page draws them on: a price in three pieces is one."""
        drawn: list[list[Node]] = []
        for node in self.run:
            if not drawn or node.rect[1] >= drawn[-1][-1].rect[1] + drawn[-1][-1].rect[3] - 3:
                drawn.append([])
            drawn[-1].append(node)
        for line in drawn:
            self.lines.append(theirs(" ".join(node.name for node in line)))
            left, top = (min(node.rect[at] for node in line) for at in (0, 1))
            right, foot = (max(node.rect[at] + node.rect[at + 2] for node in line) for at in (0, 1))
            self.tell(" ".join(node.name for node in line), (left, top, right - left, foot - top), all(node.off for node in line))
        self.run = []

    def tell(self, words: str, box: tuple, off: bool) -> None:
        self.whole.append(words)
        if not off:
            self.texts.append((words, box))

    def words(self, node: Node) -> None:
        # Not a sign of no width alone.
        if any(c.isprintable() and not c.isspace() for c in node.name):
            self.run.append(node)

    def walk(self, node: Node) -> None:
        role = self.kind(node)
        if role == "document":
            self.framed(node)
        elif role in PRESSED:
            self.control(node, role)
        elif node.role == "row" and node.read(access.ARIA_ROLE) not in CELLS:
            # Firefox tells a cell by the same role.
            self.row(node)
        elif node.role == "row" and node.name and node.read(access.FOCUSABLE) and self.own_press(node) and not any(self.kind(k) in PRESSED for k in node.under()):
            self.control(node, "clickable")
        elif node.read(access.LEVEL) and node.role == "text" and node.read(access.ARIA_ROLE) == "heading":
            self.heading(node)
        elif node.role == "img":
            if node.name:
                self.flush()
                self.lines.append(f"(picture {quote(clip(node.name, 80))})")
                self.tell(self.lines[-1], node.rect, node.off)
            for kid in node.kids:
                self.walk(kid)
        elif node.role == "text" and node.name and not any(self.kind(k) for k in node.under()):
            self.words(node)
        else:
            # Everything but running text stands on lines of its own.
            block = node.role != "text"
            if block:
                self.flush()
            for kid in node.kids:
                self.walk(kid)
            if block:
                self.flush()

    def kind(self, node: Node) -> str:
        """The role the lines give an element: a control's, "clickable" for what only answers a press, "" for the rest."""
        if id(node) not in self.kinds:
            self.kinds[id(node)] = self._kind(node)
        return self.kinds[id(node)]

    def _kind(self, node: Node) -> str:
        role = node.role
        if role in ("button", "link", "checkbox", "radio", "combobox", "menuitem", "tab", "treeitem", "slider"):
            return role
        if frame_host(node):
            return "document"
        if parts_of_date(node):
            return "date"
        if role in ("textbox", "spinbutton"):
            return role
        if role in ("listitem", "row") and node.read(access.SELECTABLE) and node.read(access.ARIA_ROLE) not in ("listitem", "row"):
            return role
        if role in ("group", "custom", "text") and node.read(access.FOCUSABLE) and (
                node.read(access.TEXT_EDIT) or node.read(access.TEXT2)):
            return "editor"
        if role == "text" and node.name and all(0xE000 <= ord(c) <= 0xF8FF for c in node.name.strip()) and node.name.strip():
            # A sign drawn by a letter of an icon font: the pointer presses it where the page tells of no press.
            return "clickable"
        if role in ("group", "custom", "text", "img", "listitem") and self.own_press(node) and not any(
                k.role in ("textbox", "combobox", "checkbox", "radio", "spinbutton", "slider") for k in node.under()):
            return "clickable"
        return ""

    def own_press(self, node: Node) -> bool:
        """Whether a press is the element's own, and not that of a box it lies in: what is as large as the page or has nearly all its
        words, and holds its controls, is where a site's library listens, no control; a list that listens does so for its entries; and where the
        browser tells everything in such a box the same (`shares`, Firefox), it is the outermost part with no control in it."""
        verb, doc = node.read(access.ACTION), self.view.shell.doc
        if not verb:
            return False
        round_ = []
        for above in node.above():
            if above is doc or above.role == "document":
                break
            if above.read(access.ACTION):
                round_.append(above)
        if not round_:
            self.verbs.add(verb)
        elif node.role == "listitem" and self.entry(node, round_):
            return True
        elif verb not in self.verbs:
            # A cell that takes the keyboard's focus is one to press; browsers tell the same press of every cell there is.
            return node.role in ("listitem", "row") and (round_[0].role in LISTS or (
                node.read(access.ARIA_ROLE) in CELLS and bool(node.read(access.FOCUSABLE))))
        elif (self.kind(round_[0]) == "clickable" and _said(round_[0]) == _said(node)) or (self.shares and (node.role == "text" or any(self.kind(one) in PRESSED for one in round_) or any(
                k.role in CONTROLS for k in node.under()))):
            return False
        whole = doc.rect if doc is not None else node.rect
        large = whole[2] and node.rect[2] >= 0.9 * whole[2] and node.rect[3] >= 0.5 * whole[3]
        return not ((large or (not round_ and _leaves(node) >= 0.8 * self.leaves)) and any(
            k.role in CONTROLS or k.read(access.ACTION) in self.verbs for k in node.under()))

    def entry(self, node: Node, round_: list[Node]) -> bool:
        """Whether a list's item is an entry to press in a box that listens for all of it and holds nothing else."""
        list_ = next((one for one in node.above() if one.role in LISTS), None)
        box = next((one for one in round_ if one.role not in LISTS and self.kind(one) == "clickable"), None)
        return None not in (list_, box) and words_of(box) == words_of(list_)

    def heading(self, node: Node) -> None:
        self.flush()
        inside = [k for k in node.under() if self.kind(k) in PRESSED]
        if not (len(inside) == 1 and inside[0].name == node.name):
            self.lines.append(f"## {node.name}")
            self.tell(node.name, node.rect, False)
        for kid in inside:
            self.control(kid, self.kind(kid))

    def row(self, node: Node) -> None:
        """A row on one line, its cells side by side and whole; one that has more in a cell than words and controls, or serves to
        lay a page out, is read as any other part of the page."""
        self.flush()
        cells = node.kids or [node]
        said = [_said(c) for c in cells]
        laid = node.kids and any(self.laid_out(c) for c in cells)
        if not laid:
            self.lines.append("| " + " | ".join(said) + " |")
            for words, cell in zip(said, cells):
                if words:
                    self.tell(words, cell.rect, cell.off)
        if not laid and _days(node):
            for cell in cells:
                self.line(self.ident(named(cell), "clickable"), cell)
            return
        if self.own_press(node):
            node.name = node.name or " ".join(filter(None, said))
            self.line(self.ident(node, "clickable"), node, CARD_NAME_MAX)
        for cell in cells if laid else ():
            self.walk(cell)
            self.flush()
        for cell in cells if not laid else ():
            if cell is not node and self.own_press(cell) and cell.read(access.ARIA_ROLE) in CELLS and not cell.kids[1:] and cell.name:
                self.line(self.ident(cell, "clickable"), cell)
            for kid in cell.under():
                if self.kind(kid) in PRESSED and not any(self.kind(a) in PRESSED for a in _between(kid, cell)):
                    self.control(kid, self.kind(kid))

    def laid_out(self, cell: Node) -> bool:
        """Whether a cell holds what one line of its row does not say: a frame, a table, a list or a heading, a field with words
        round it, or a text with controls in it."""
        kinds = {k.role for k in cell.under()} | {str(k.read(access.ARIA_ROLE) or "") for k in cell.under()}
        if kinds & {*LISTS, "document", "heading", "form"}:
            return True
        inside = [k for k in cell.under() if self.kind(k) in PRESSED]
        held = {id(one) for k in inside for one in (k, *k.under())}
        words = " ".join(k.name for k in cell.under() if k.role == "text" and k.name and not k.kids and id(k) not in held)
        return bool(words) and ((len(words) > CELL_MAX and bool(inside)) or any(self.kind(k) in FIELDS for k in inside))

    def framed(self, node: Node) -> None:
        self.flush()
        inner = node
        if not gate.web(node.value):
            # Chromium puts the frame round its document.
            inner = next((k for k in node.kids if k.role == "document"), node)
        host, kind = urlsplit(inner.value).hostname or "", person_kind(inner.value)
        if kind:
            # A sign-in frame is a box over the page until the page judge says the page is a wall.
            self.wall = stronger(self.wall, "box" if kind == "sign in" else kind)
            self.lines.append(f"--- frame of {host}: {FRAME_SAYS[kind]} ---")
            if kind != "sign in":
                self.words_in(inner)
                self.flush()
            self.lines.append("--- end of frame ---")
            return
        if self.view.shut(inner):
            self.lines.append(f"--- frame of {host}: a site they closed, neither read nor worked ---")
            return
        self.busy = self.busy or (not inner.off and _busy(inner))
        other = host and gate.site_of(inner.value) != gate.site_of(self.frame)
        self.lines.append(f"--- frame {quote(clip(node.name, 60))}" + (f" of {host}" if other else "") + " ---")
        outer, self.frame = self.frame, inner.value or self.frame
        if inner is node and inner.role == "document" and inner.read(access.READONLY) is False and inner.read(access.FOCUSABLE):
            # Firefox tells a frame that is an editor as a document that can be written in.
            self.control(inner, "editor")
        else:
            for kid in inner.kids:
                self.walk(kid)
        self.flush()
        self.frame = outer
        self.lines.append("--- end of frame ---")

    def words_in(self, node: Node) -> None:
        """The words of a frame of the person's, with no control of it: what a field holds and a secret are left out."""
        for kid in node.kids:
            if kid.role in FIELDS or kid.secret:
                continue
            if kid.role == "text" and kid.name and not kid.kids:
                self.words(kid)
            else:
                self.words_in(kid)

    def control(self, node: Node, role: str) -> None:
        self.flush()
        if not node.name and role in ("clickable", "button", "link", "listitem", "menuitem"):
            named(node)
        i = self.ident(node, role)
        if self.view.secret(node) and node.secret and node.enabled:
            self.wall = stronger(self.wall, "sign in")
        if role == "clickable" and self.holds_more(node):
            # A card or a panel: what is in it stands under it as everywhere, whole and in its order.
            self.line(i, node, CARD_NAME_MAX)
            start = self.spans[i][0]
            for kid in node.kids:
                self.walk(kid)
            self.flush()
            self.spans[i] = (start, len(self.lines))
            return
        self.line(i, node)
        if role in FIELDS or role == "slider":
            return
        # What else can be pressed inside a card or a list's item.
        start = self.spans[i][0]
        for kid in node.under():
            inside = self.kind(kid)
            if inside in PRESSED and inside != "clickable":
                self.line(self.ident(kid, inside), kid)
            elif inside == "" and kid.role == "text" and (not node.name or (len(node.name) > NAME_MAX and not kid.kids)):
                self.words(kid)
                self.flush()
        self.spans[i] = (start, len(self.lines))

    def holds_more(self, node: Node) -> bool:
        """Whether an element that answers a press holds controls of its own, a table, or more words than its line would say."""
        return len(node.name) > CARD_NAME_MAX or any(self.kind(kid) in PRESSED or kid.role == "row" for kid in node.under())

    def line(self, i: int, node: Node, most: int = NAME_MAX) -> None:
        role = self.roles[i]
        secret = self.view.secret(node)
        value = "" if secret else value_of(node, role)
        said = f"[{i}] {called(node, role)}" + (" [secret]" if secret else "")
        if node.name:
            said += f" {quote(clip(node.name, most))}"
        if role == "link":
            said += f" -> {_aim(node.value, self.frame)}" if node.value else ""
        elif value and value != node.name:
            said += f" = {quote(clip(value, VALUE_MAX))}"
        tip = uia.norm(node.read(access.HELP))
        if tip and tip != node.name and role in FIELDS and not value and role != "date":
            said += f" hint {quote(clip(tip, 80))}"
        self.spans[i] = (len(self.lines), len(self.lines) + 1)
        self.lines.append(" ".join([said, *states_of(node, role)]))
        if node.name and role not in FIELDS and most == NAME_MAX:
            self.tell(node.name, node.rect, node.off)


def theirs(line: str) -> str:
    """A line of the page's own words."""
    return quote(line) if OWN_LINE.match(line) else line


def called(node: Node, role: str) -> str:
    """The word the lines have for a control: a switch is told as one, though the system knows it as a button."""
    return "switch" if role == "button" and node.read(access.ARIA_ROLE) == "switch" else role


def holds_words(node: Node) -> bool:
    """A tick box with its words in it, drawn as wide as they are: a chip or a button that calls itself one."""
    return bool(words_of(node)) or node.rect[2] > 2 * max(node.rect[3], 1)


def takes_text(node: Node) -> bool:
    """Whether a list is a field too, where what fits the letters written in it is offered: Chromium and Firefox tell it by a pattern each."""
    return not node.read(access.READONLY) and bool(node.read(access.TEXT_EDIT) or node.read(access.TEXT2))


def words_of(node: Node) -> str:
    """The words in an element in their order, those that stand twice twice; what Firefox tells again within a text, and a picture
    named as a text beside it, once."""
    said, within = [], set()
    for k in node.under():
        if k.role in ("text", "img") and k.name and id(k) not in within:
            said.append(k)
            within |= {id(one) for one in k.under()}
    texts = {k.name for k in said if k.role == "text"}
    return uia.norm(" ".join(k.name for k in said if k.role == "text" or k.name not in texts))


def _days(row: Node) -> bool:
    """Whether a row is a week of a calendar: seven days, in a table that has at least four such."""
    def week(one: Node) -> bool:
        return len(one.kids) == 7 and all((said := _said(cell).strip()).isdecimal() and 1 <= int(said) <= 31 for cell in one.kids)
    table = next((one for one in row.above() if one.role in ("table", "grid")), None)
    return week(row) and table is not None and sum(one.role == "row" and week(one) for one in table.under()) >= 4


def _beyond(doc: Node, cut: bool) -> str:
    """Where a page read for what is in view goes on past it: "above", "below", "both" or "". An element in view that reaches past the
    top or the bottom of the document's window says so (browsers tell the whole box of one partly in view; the document does not
    tell where it is scrolled to), and so does a reading cut at uia.NODES_MAX."""
    top, high = doc.rect[1], doc.rect[3]
    boxes = [(y, y + h) for _x, y, _w, h in (node.rect for node in doc.under()) if h]
    above = bool(high) and any(y < top - 1 for y, _ in boxes)
    below = cut or (any(end > top + high + 1 for _, end in boxes) if high else bool(boxes))
    return "both" if above and below else "above" if above else "below" if below else ""


def _busy(doc: Node) -> bool:
    return bool(int(doc.read(access.OLD_STATE) or 0) & access.STATE_BUSY)


def _leaves(node: Node) -> int:
    return sum(k.role == "text" and not k.kids for k in node.under())


def _said(node: Node) -> str:
    return node.name or words_of(node)


def states_of(node: Node, role: str) -> list[str]:
    toggle, chosen, open_ = node.read(access.TOGGLE), node.read(access.SELECTED), node.read(access.EXPANDED)
    asked = str(node.read(access.ARIA_STATES) or "")
    out = []
    if role in ("checkbox", "button", "menuitem") and toggle is not None:
        out.append({0: "unchecked", 1: "checked"}.get(toggle, "mixed"))
    if role == "radio":
        out.append("checked" if chosen or toggle == 1 else "unchecked")
    elif role in ("tab", "listitem", "row", "treeitem") and chosen:
        out.append("selected")
    if role != "textbox" and open_ in (0, 1):
        out.append("expanded" if open_ else "collapsed")
    if "required=true" in asked:
        out.append("required")
    if role == "textbox" and node.read(access.READONLY):
        out.append("readonly")
    if not node.enabled:
        out.append("disabled")
    if node.focused:
        out.append("focused")
    return out


def parts_of_date(node: Node) -> list[Node]:
    """The parts of a date or time field, in the order it draws them; [] for any other element."""
    if node.role not in ("textbox", "group") or not node.kids or not (node.read(access.ACTION) or node.name):
        return []
    under = list(node.under())
    parts = [k for k in under if GECKO_PART in k.cls]
    if parts:
        # Firefox tells no ranges, and the label round the field as a group of the same name.
        inner = any(k.role == "group" and k.name and any(GECKO_PART in n.cls for n in k.under()) for k in under)
        numbers = [k for k in parts if k.role == "spinbutton"]
        named = [k for k in numbers if _date_word(k)]
        return parts if not inner and len(numbers) > 1 and len(named) in (0, 3) and len(numbers) - len(named) in (0, 2) else []
    if not node.read(access.ACTION) or node.read(access.NATIVE) is None:
        # The numbers of a form, such as rooms and guests, stand in a box that listens too, which is no field of HTML's own.
        return []
    parts = [k for k in under if (k.role == "spinbutton" and k.read(access.RANGE_MAX)) or k.role == "textbox"]
    return parts if sum(k.role == "spinbutton" for k in parts) > 1 else []


def _date_word(part: Node) -> str:
    return next((kind for kind, words in PART_WORDS.items() if part.name.casefold() in words), "")


def part_kind(part: Node) -> str:
    """year, month, day, hour, minute or half (a.m. or p.m.), by the range the part takes; "" for one that is told by its place."""
    if GECKO_PART in part.cls:
        return "half" if part.role != "spinbutton" else _date_word(part)
    low, high = part.read(access.RANGE_MIN), part.read(access.RANGE_MAX)
    if low is None or high is None or high == 2:
        return "half"
    return "year" if high >= YEAR_FROM else "month" if (low, high) == (1, 12) else "day" if high == 31 else (
        "minute" if high == 59 else "hour")


def _of_the_day(parts: list[Node]) -> dict[int, str]:
    """Which parts of Chromium's are a year, a month and a day, by their ids: beside a year the two next to it, whose ranges shrink with
    the first and the last day the field takes. Months end at 12, and only a field for days of one month tells no others."""
    first = [p for p in parts if GECKO_PART not in p.cls and p.read(access.RANGE_MAX) is not None and p.read(access.RANGE_MAX) != 2][:3]
    year = next((p for p in first if p.read(access.RANGE_MAX) >= YEAR_FROM), None)
    if year is None:
        return {}
    others = [p for p in first if p is not year]
    month = next((p for p in others if p.read(access.RANGE_MAX) <= 12 and p.read(access.RANGE_MIN) == p.read(access.RANGE_MAX)), None) or next(
        (p for p in others if p.read(access.RANGE_MAX) <= 12), None)
    return {id(p): "year" if p is year else "month" if p is month else "day" for p in first}


def late_half(part: Node) -> bool | None:
    """Whether the half of the day a part shows is the later one; None while it shows neither."""
    if GECKO_PART not in part.cls:
        held = part.read(access.RANGE_VALUE)
        return None if not held else int(held) == 2
    said = "".join(c for c in part.value.casefold() if c.isalnum())
    return True if said in LATE else False if said in EARLY else None


def dated(parts: list[Node]) -> dict:
    """{kind: (part, its number or None)}. Hours run 1 to 12 as months do: the second such part is the hours."""
    out: dict = {}
    days = _of_the_day(parts)
    for part in parts:
        kind = days.get(id(part)) or part_kind(part) or ("minute" if "hour" in out else "hour")
        if kind == "month" and GECKO_PART not in part.cls and not days:
            kind = "hour"
        held = part.read(access.RANGE_VALUE)
        if GECKO_PART in part.cls:
            held = int(part.value) if part.value.isdecimal() else None
        out[kind] = (part, int(held) if held is not None and held == held else None)
    return out


def value_of(node: Node, role: str) -> str:
    """What a field holds, as a person writes it down: a date as 2026-12-31, a time as 14:30."""
    if role == "date":
        held = {kind: number for kind, (_part, number) in dated(parts_of_date(node)).items()}
        day = "-".join(f"{held[k]:0{4 if k == 'year' else 2}}" for k in ("year", "month", "day") if held.get(k))
        hour = held.get("hour")
        if hour is None or held.get("minute") is None:
            return day
        half = next((p for p in parts_of_date(node) if part_kind(p) == "half"), None)
        if half is not None and late_half(half) is not None:
            hour = hour % 12 + 12 * late_half(half)
        return " ".join(filter(None, [day, f"{hour:02}:{held['minute']:02}"])) if hour or held["minute"] else day
    if role == "editor":
        return "\n".join(k.name for k in node.under() if k.role == "text" and k.name and not k.kids) or (
            # A document's own value is its address.
            "" if node.role == "document" else node.value)
    if role in ("button", "link", "checkbox", "radio", "tab", "listitem", "row", "menuitem", "treeitem", "clickable"):
        return ""
    if role == "spinbutton":
        # Where a script says the number itself Firefox goes on telling the old one, and tells what stands in the field as words in it.
        shown = "".join(k.name for k in node.under() if k.role == "text" and not k.kids)
        return shown if any(c.isdigit() for c in shown) else node.value
    return node.value


def company(node: Node, wrote=frozenset()) -> set[str]:
    """The words an element stands with, the names of pictures and what fields hold among them (but for those in `wrote`): all of the
    largest part of the page that holds it and no other one of its name, and of the nearest that has any besides its own those on its
    line, since a browser leaves the rows of a list out where they only lay it out; with none on its line, the one right over it."""
    middle, own, line = node.centre()[1], set(), None
    itself = {n.key() for n in (node, *node.under())}
    for above in node.above():
        words = [(n, said) for n in _outside_fields(above) if (said := _says(n)) and (n.role == "text" or n.key() not in itself | wrote) and n.name != node.name]
        alone = sum(n.role == node.role and (n.name or words_of(n)) == node.name for n in above.under()) < 2
        if words and line is None:
            line = {said for n, said in words if abs(n.centre()[1] - middle) <= max(node.rect[3], n.rect[3]) / 2}
            over = [(n.centre()[1], said) for n, said in words if n.centre()[1] < middle]
            line = line or {max(over, key=lambda one: one[0])[1] if over else words[0][1]}
        if not alone:
            return own | (line or set())
        own = {said for _n, said in words}
        if above.role == "document":
            break
    # The only one of its name: the whole page stands with it, and only its line says something of it.
    return line or set()


def _says(node: Node) -> str:
    """What an element adds to the words round another: its text, a picture's name, what a field holds."""
    if node.role in ("text", "img"):
        return node.name
    return f"{HOLDS}{node.value}" if node.role in ("textbox", "combobox", "spinbutton") and node.value and not PageView.secret(node) else ""


def _outside_fields(node: Node):
    """What is under an element but for what a field holds, which Firefox tells as words of the page too."""
    for kid in node.kids:
        yield kid
        if kid.role not in ("textbox", "combobox", "spinbutton"):
            yield from _outside_fields(kid)


def steady(line: str) -> str:
    """A line as it stays while a page stands: without its ref, which a page drawing a part anew changes, and with "#" for each digit,
    as a clock, a count or a player's place goes on by itself."""
    return _DIGIT.sub("#", OWN_REF.sub("", line, count=1))


def _page(url: str) -> str:
    """An address without its query and its fragment: a page that rewrites those stays where it is."""
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}{parts.path}"


def timeless(line: str) -> str:
    """A line without the time a clock in it shows."""
    return _CLOCK.sub("#", line)


def uncounted(line: str) -> str:
    """A line as it stays while a count or a clock in it goes on, "#" for a number alone; a sum of money, a longer number and what a field
    holds stay as they are."""
    return "#" if _COUNT.fullmatch(line) else line if SUM.search(line) or line.startswith(HOLDS) else _COUNTS.sub("#", line)


def _tallied(words) -> set[str]:
    """`uncounted`, with a number of any length for a count where one word follows it and nothing else: "6936 likes", and no "Order 6936"."""
    return {uncounted(word if SUM.search(word) else _TALLY.sub("#", word)) for word in words} - {"#"}


def boxed(node: Node) -> Node:
    """A box, a choice or a switch of HTML's own that the page hides under what it draws in its place, which Firefox tells with no
    size: it stands where the part that holds it alone does, else where the words that are its name do."""
    if node.rect[2] or not (node.role in ("checkbox", "radio") or node.read(access.ARIA_ROLE) == "switch"):
        return node
    for above in node.above():
        inside = list(above.under())
        if above.role == "document" or sum(n.role in ("checkbox", "radio", "button", "textbox", "combobox") for n in inside) > 1:
            node.rect = next((n.rect for n in inside if n.role == "text" and n.rect[2] and uia.norm(n.name) == node.name), node.rect) if node.name else node.rect
            break
        if above.rect[2]:
            node.rect = access.again(above, access.CHILDREN).rect
            break
    return node


def named(node: Node) -> Node:
    """An element that has no name of its own goes by the words in it."""
    node.name = node.name or words_of(node)
    return node


def _browsers(node: Node):
    """The parts of a dialog that are the browser's own: nothing of a page that stands in it."""
    yield node
    for kid in node.kids:
        if not (kid.role == "document" and gate.web(kid.value)):
            yield from _browsers(kid)


def _between(node: Node, top: Node):
    for above in node.above():
        if above is top:
            return
        yield above


def _aim(target: str, page: str) -> str:
    """Where a link goes: the path on the page's own site, the whole address elsewhere."""
    there, here = urlsplit(target), urlsplit(page)
    if there.netloc == here.netloc and there.scheme == here.scheme:
        target = there.path + (f"?{there.query}" if there.query else "") + (f"#{there.fragment}" if there.fragment else "")
    return clip(target, ADDRESS_MAX)


def _fit(lines: list[str], budget: float) -> int:
    size = 0
    for i, line in enumerate(lines):
        size += len(line) + 1
        if size > budget:
            return i
    return len(lines)
