"""Another program's accessibility tree over Windows' COM interface: read whole in one call, and worked through its older
side (LegacyIAccessible, SelectionItem), which presses, writes and chooses without the pointer, the keyboard or the
front. The .NET library of system/uia.py takes the front with nearly every act and ends the process when Edge is asked
for a selection on Windows Server 2022, so what is worked beside the person goes through here."""
from __future__ import annotations

import array
import contextlib
import sys
import threading

from mibo.system import uia

# UIAutomationClient.h: the property and pattern ids read here.
RUNTIME_ID, RECT, PID, TYPE, NAME, FOCUSED, FOCUSABLE, ENABLED, AUTO, CLASS, HELP, SECRET, OFFSCREEN = (
    30000, 30001, 30002, 30003, 30005, 30008, 30009, 30010, 30011, 30012, 30013, 30019, 30022)
FRAMEWORK, VALUE, READONLY, RANGE_VALUE, RANGE_MIN, RANGE_MAX, EXPANDED, SELECTED, SELECTABLE, TOGGLE = (
    30024, 30045, 30046, 30047, 30049, 30050, 30070, 30079, 30036, 30086)
OLD_VALUE, OLD_STATE, ACTION, ARIA_ROLE, ARIA_STATES, NATIVE, TEXT2, TEXT_EDIT, LEVEL = (
    30093, 30096, 30100, 30101, 30102, 30103, 30119, 30149, 30154)
READ = (RUNTIME_ID, RECT, PID, TYPE, NAME, FOCUSED, FOCUSABLE, ENABLED, AUTO, CLASS, HELP, SECRET, OFFSCREEN,
        FRAMEWORK, VALUE, READONLY, RANGE_VALUE, RANGE_MIN, RANGE_MAX, EXPANDED, SELECTED, SELECTABLE, TOGGLE, OLD_VALUE, OLD_STATE,
        ACTION, ARIA_ROLE, ARIA_STATES, NATIVE, TEXT2, TEXT_EDIT, LEVEL)
# Of a list, whether several of its entries may be chosen.
SEVERAL = 30060
ELEMENT, CHILDREN, SUBTREE = 1, 3, 7
# Not scopes of UI Automation's (the bits above its TreeScope): the subtree with what lies out of view left out (IsOffscreen
# false), and the first of the subtree in its order; of either the first uia.NODES_MAX elements only. Measured on windows-2022
# (Chrome, Edge, Firefox): 0.1-0.4 s for the part of a 22,000-element page in view, against 1.3-2.8 s for the whole, before it
# is printed.
IN_VIEW, HEAD = SUBTREE | 8, SUBTREE | 16
# What a whole subtree is read with, of which the head is a part, holds no live reference to the program's elements
# (AutomationElementMode_None): the 22,000 of a long page took 2.8-3.4 s to let go of on windows-2022 (Chrome, Edge, Firefox), in
# whatever read came next, against 0.1 s so. One acted on is found live by its RuntimeId (`_el`).
HOLLOW, DESCENDANTS = (SUBTREE, HEAD), 4
RANGE_PATTERN, EXPAND_PATTERN, SELECT_PATTERN, TEXT_PATTERN, TOGGLE_PATTERN, SCROLL_TO_PATTERN, OLD_PATTERN = (
    10003, 10005, 10010, 10014, 10015, 10017, 10018)
_FACES = {TOGGLE_PATTERN: "Toggle", TEXT_PATTERN: "Text", RANGE_PATTERN: "RangeValue", EXPAND_PATTERN: "ExpandCollapse",
          SELECT_PATTERN: "SelectionItem", SCROLL_TO_PATTERN: "ScrollItem", OLD_PATTERN: "LegacyIAccessible"}
# oleacc.h: what an element's older state says.
STATE_BUSY = 0x800
SELFLAG_TAKEFOCUS = 1
OBJID_CLIENT = 0xFFFFFFFC
# UIAutomationClient.h's control types, by the names uia.ROLES knows them.
TYPES = dict(enumerate((
    "Button", "Calendar", "CheckBox", "ComboBox", "Edit", "Hyperlink", "Image", "ListItem", "List", "Menu", "MenuBar",
    "MenuItem", "ProgressBar", "RadioButton", "ScrollBar", "Slider", "Spinner", "StatusBar", "Tab", "TabItem", "Text",
    "ToolBar", "ToolTip", "Tree", "TreeItem", "Custom", "Group", "Thumb", "DataGrid", "DataItem", "Document", "SplitButton",
    "Window", "Pane", "Header", "HeaderItem", "Table", "TitleBar", "Separator", "SemanticZoom", "AppBar"), 50000))
# A program that does not answer is left after this long, so a hung one never holds the reader.
CONNECT_MS, ANSWER_MS = 3000, 15000

_kept = threading.local()
_loading = threading.Lock()


def _library():
    """comtypes' reading of UIAutomationCore, made once; the thread's apartment as UI Automation's clients want it."""
    with _loading:
        # comtypes puts the thread that first imports it in this apartment.
        before = getattr(sys, "coinit_flags", None)
        sys.coinit_flags = 0
        import comtypes  # noqa: PLC0415 platform
        import comtypes.client  # noqa: PLC0415 platform
        if before is not None:
            sys.coinit_flags = before
        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen import UIAutomationClient  # noqa: PLC0415 platform
    with contextlib.suppress(OSError):
        # Already in another apartment: UI Automation answers there too.
        comtypes.CoInitializeEx(0)
    return comtypes, UIAutomationClient


def client():
    """This thread's UI Automation client."""
    if getattr(_kept, "client", None) is None:
        comtypes, _kept.U = _library()
        _kept.client = comtypes.client.CreateObject("{e22ad333-b25f-460c-83d0-0581107395c9}",
                                                    interface=_kept.U.IUIAutomation2)
        _kept.client.AutoSetFocus = 0
        _kept.client.ConnectionTimeout, _kept.client.TransactionTimeout = CONNECT_MS, ANSWER_MS
        _kept.cache = {}
        for scope in (ELEMENT, CHILDREN, SUBTREE, IN_VIEW, HEAD):
            asked = _kept.client.CreateCacheRequest()
            asked.TreeScope = scope & SUBTREE
            for prop in READ:
                asked.AddProperty(prop)
            if scope in (SUBTREE, HEAD):
                # Every element: Chromium leaves a page's forms and paragraphs out of the shorter view.
                asked.TreeFilter = _kept.client.RawViewCondition
            elif scope == IN_VIEW:
                asked.TreeFilter = _kept.client.CreatePropertyCondition(OFFSCREEN, False)
            if scope in HOLLOW:
                asked.AutomationElementMode = 0
            _kept.cache[scope] = asked
        # What `_el` searches through: every element, as a plain FindFirst keeps to the control view and misses a page's text.
        _kept.seek = _kept.client.CreateCacheRequest()
        _kept.seek.TreeScope, _kept.seek.TreeFilter = ELEMENT, _kept.client.RawViewCondition
    return _kept.client


class Node:
    """One element as it was read, with the live element to act on; what is asked for less often is read off the same
    answer when it is wanted."""
    __slots__ = ("cls", "el", "enabled", "focused", "kids", "live", "name", "off", "parent", "rect", "role", "secret", "value")

    def __init__(self, el, parent: Node | None):
        # `live`: the element to act on, None until one read hollow is acted on (`_el`).
        self.el, self.live, self.parent, self.kids = el, el, parent, []
        # The typed getters, where a default answers as not having it would: a third of the cost of the VARIANT each (22,000 of a
        # long page's elements read on windows-2022).
        self.role = uia.ROLES.get(TYPES.get(el.CachedControlType, ""), "custom")
        self.name = uia.norm(el.CachedName)
        self.cls = el.CachedClassName or ""
        self.value = str(self.read(OLD_VALUE) or self.read(VALUE) or "")
        self.off, self.enabled, self.focused, self.secret = (
            bool(el.CachedIsOffscreen), bool(el.CachedIsEnabled), bool(el.CachedHasKeyboardFocus), bool(el.CachedIsPassword))
        box = el.CachedBoundingRectangle
        self.rect = (box.left - getattr(_kept, "shift", 0), box.top, box.right - box.left, box.bottom - box.top)

    def read(self, prop: int):
        """A property as the last read answered it, None where the element does not have it."""
        value = self.el.GetCachedPropertyValueEx(prop, True)
        return None if hasattr(value, "QueryInterface") else value

    def key(self) -> str:
        return "/".join(map(str, self.read(RUNTIME_ID) or ()))

    def centre(self) -> tuple[int, int]:
        x, y, wide, high = self.rect
        return x + wide // 2, y + high // 2

    def under(self):
        """The nodes under this one, in the order they stand in."""
        for kid in self.kids:
            yield kid
            yield from kid.under()

    def above(self):
        node = self.parent
        while node is not None:
            yield node
            node = node.parent


def shifted(by: int) -> None:
    """From here on this thread reads a window that stands `by` px to the right of where it belongs: elements are told where they
    are then (win32.at_the_edge)."""
    _kept.shift = by


def window(hwnd: int, scope: int = CHILDREN) -> Node:
    client()
    _kept.room = -1
    top = _taken(_kept.client.ElementFromHandleBuildCache(hwnd, _kept.cache[scope]), None, scope)
    if scope in HOLLOW:
        top.live = _kept.client.ElementFromHandle(hwnd)
    return top


def again(node: Node, scope: int = SUBTREE) -> Node:
    """`node` read anew with what is under it."""
    client()
    _kept.room = uia.NODES_MAX if scope in (IN_VIEW, HEAD) else -1
    live = _el(node)
    top = _taken(live.BuildUpdatedCache(_kept.cache[scope]), node.parent, scope)
    top.live = live
    return top


def _el(node: Node):
    """The element to act on: one read hollow is found by its RuntimeId under the nearest above it that is live."""
    if node.live is None:
        top = next(n for n in node.above() if n.live is not None)
        same = _kept.client.CreatePropertyCondition(RUNTIME_ID, array.array("i", node.read(RUNTIME_ID)))
        found = top.live.FindFirstBuildCache(DESCENDANTS, same, _kept.seek)
        if not found:
            raise LookupError(f"{node.role} {node.name[:60]!r} is no longer there")
        node.live = found
    return node.live


def cut_short() -> bool:
    """Whether the last read in view, or of the head of a subtree, stopped at uia.NODES_MAX elements."""
    return getattr(_kept, "room", -1) == 0


def _taken(el, parent: Node | None, scope: int) -> Node:
    node = Node(el, parent)
    if scope in HOLLOW:
        node.live = None
    kids = el.GetCachedChildren()
    for n in range(kids.Length if kids else 0):
        if not _kept.room:
            break
        _kept.room -= 1
        kid = kids.GetElement(n)
        node.kids.append(_taken(kid, node, scope) if scope & 4 else Node(kid, node))
    return node


def side(node: Node, pattern: int):
    """One way of acting the element offers; uia.Missed when it offers none."""
    client()
    found = _el(node).GetCurrentPattern(pattern)
    if not found:
        raise uia.Missed("the control does not offer it")
    return found.QueryInterface(getattr(_kept.U, f"IUIAutomation{_FACES[pattern]}Pattern"))


def now(node: Node, prop: int):
    """A property as it stands at this moment."""
    value = _el(node).GetCurrentPropertyValueEx(prop, True)
    return None if hasattr(value, "QueryInterface") else value


def press(node: Node) -> None:
    side(node, OLD_PATTERN).DoDefaultAction()


def flip(node: Node) -> None:
    side(node, TOGGLE_PATTERN).Toggle()


def choose(node: Node) -> None:
    """An entry of a list chosen, beside the others where the list takes several."""
    entry = side(node, SELECT_PATTERN)
    list_ = next((one for one in node.above() if one.read(ARIA_ROLE) == "listbox"), None)
    (entry.AddToSelection if list_ is not None and now(list_, SEVERAL) else entry.Select)()


def write(node: Node, text: str) -> None:
    side(node, OLD_PATTERN).SetValue(text)


def slide(node: Node, value: float) -> None:
    side(node, RANGE_PATTERN).SetValue(value)


def unfold(node: Node, on: bool = True) -> None:
    fold = side(node, EXPAND_PATTERN)
    (fold.Expand if on else fold.Collapse)()


def show(node: Node) -> None:
    """Scrolled into the window's view."""
    side(node, SCROLL_TO_PATTERN).ScrollIntoView()


def focus(node: Node) -> None:
    side(node, OLD_PATTERN).Select(SELFLAG_TAKEFOCUS)


def focused_role() -> str:
    """The role of the element the system says has the keyboard."""
    client()
    with contextlib.suppress(Exception):
        # Between two elements nothing has it.
        return uia.ROLES.get(TYPES.get(_kept.client.GetFocusedElement().CurrentControlType, ""), "")
    return ""


def mark_text(node: Node, words: str, before: str | None = None, after: str | None = None) -> bool:
    """`words` selected where the element holds them, all of its text for ""; False when it does not hold them. Given `before` or
    `after`, as dsh's selectText takes a prefix and a suffix: the one place that holds the words with that text right before
    and after them, as they are written, and the selection read back (uia.Refused where several places do)."""
    holder = next((n for n in (node, *node.above()) if n.role == "document"), node)
    pattern = side(holder, TEXT_PATTERN)
    range_ = pattern.DocumentRange if holder is node else pattern.RangeFromChild(_el(node))
    if words and before is None and after is None:
        range_ = range_.FindText(words, False, True)
    elif words:
        at = place_of(range_.GetText(-1), words, before or "", after or "")
        range_ = None if at is None else _found_at(range_, words, at)
    if not range_:
        return False
    range_.Select()
    if before is None and after is None:
        return True
    chosen = pattern.GetSelection()
    return chosen.Length == 1 and chosen.GetElement(0).CompareEndpoints(0, range_, 0) == 0 and \
        chosen.GetElement(0).CompareEndpoints(1, range_, 1) == 0


def place_of(text: str, words: str, before: str, after: str) -> int | None:
    """Where in `text` the one place holding `words` with `before` right ahead of them and `after` right behind starts, as dsh's
    TextSelection.Find reads it (exact, case kept); None where no place does. Refused where several do."""
    found: list[int] = []
    start = text.find(words)
    while start >= 0 and len(found) < 2:
        end = start + len(words)
        if text[:start].endswith(before) and text[end:].startswith(after):
            found.append(start)
        start = text.find(words, start + 1)
    if len(found) > 1:
        raise uia.Refused(f"[failed] several places hold {uia.norm(words)[:60]!r}; nothing was selected. Give the words right "
                          "before it as \"before\", or right after it as \"after\"")
    return found[0] if found else None


def _found_at(whole, words: str, at: int):
    """The range of `words` that starts `at` characters into `whole`, found by FindText one place after another (dsh's
    ResolveSelectText); None where the text changed meanwhile."""
    search = whole.Clone()
    while True:
        hit = search.FindText(words, False, False)
        if not hit:
            return None
        head = whole.Clone()
        head.MoveEndpointByRange(1, hit, 0)  # its end to where the words start
        if len(head.GetText(-1)) == at:
            return hit
        was = search.Clone()
        search.MoveEndpointByRange(0, hit, 0)
        search.MoveEndpointByUnit(0, 0, 1)  # one character past where the words start
        if search.CompareEndpoints(0, was, 0) <= 0:
            return None


def found(hwnd: int, runtime_id) -> Node:
    """The element of window `hwnd` with this RuntimeId (as system/uia.py's .NET side gives it), live, to act on through here
    without the front."""
    client()
    same = _kept.client.CreatePropertyCondition(RUNTIME_ID, array.array("i", runtime_id))
    el = _kept.client.ElementFromHandle(hwnd).FindFirstBuildCache(SUBTREE, same, _kept.cache[ELEMENT])
    if not el:
        raise LookupError("the element is no longer there")
    return Node(el, None)


ROLE_DOCUMENT = 15


def hit(hwnd: int, x: int, y: int) -> list[str]:
    """The names of what the window itself finds at a point of the screen and of what that stands in, also while another window
    lies over it; [] where it does not say."""
    at, names = _down(hwnd, x, y)
    # Chromium gives the innermost at once: what it stands in, up to the page.
    for _up in range(8 if at is not None else 0):
        try:
            above = at.accParent
            at = above.QueryInterface(at.__com_interface__)
            if at.accRole(0) == ROLE_DOCUMENT:
                break
            names.append(uia.norm(at.accName(0)))
        except Exception:
            # The window's own root, which has none.
            break
    return names


def hit_box(hwnd: int, x: int, y: int) -> tuple[int, int, int, int]:
    """Where the innermost element at a point stands (`hit`), as `Node.rect`."""
    at, _names = _down(hwnd, x, y)
    left, top, wide, high = at.accLocation(0) if at is not None else (0, 0, 0, 0)
    return left - getattr(_kept, "shift", 0), top, wide, high


def _down(hwnd: int, x: int, y: int) -> tuple:
    client()
    import ctypes  # noqa: PLC0415 platform

    import comtypes.client  # noqa: PLC0415 platform
    comtypes.client.GetModule("oleacc.dll")
    from comtypes.gen.Accessibility import IAccessible  # noqa: PLC0415 platform
    at = ctypes.POINTER(IAccessible)()
    if ctypes.windll.oleacc.AccessibleObjectFromWindow(ctypes.c_void_p(hwnd), OBJID_CLIENT, ctypes.byref(IAccessible._iid_),
                                                       ctypes.byref(at)):
        return None, []
    names = []
    x += getattr(_kept, "shift", 0)
    for _down in range(12):
        found = at.accHitTest(x, y)
        found = getattr(found, "value", found)
        if found is None or isinstance(found, int):
            break
        at = found.QueryInterface(IAccessible)
        names.append(uia.norm(at.accName(0)))
    return at, names
