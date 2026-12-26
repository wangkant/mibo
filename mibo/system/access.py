"""Another program's accessibility tree over Windows' COM interface: read whole in one call, and worked through its older
side (LegacyIAccessible, SelectionItem), which presses, writes and chooses without the pointer, the keyboard or the
front. The .NET library of system/uia.py takes the front with nearly every act and ends the process when Edge is asked
for a selection on Windows Server 2022, so what is worked beside the person goes through here."""
from __future__ import annotations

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
CHILDREN, SUBTREE = 3, 7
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
        for scope in (CHILDREN, SUBTREE):
            asked = _kept.client.CreateCacheRequest()
            asked.TreeScope = scope
            for prop in READ:
                asked.AddProperty(prop)
            if scope == SUBTREE:
                # Every element: Chromium leaves a page's forms and paragraphs out of the shorter view.
                asked.TreeFilter = _kept.client.RawViewCondition
            _kept.cache[scope] = asked
    return _kept.client


class Node:
    """One element as it was read, with the live element to act on; what is asked for less often is read off the same
    answer when it is wanted."""
    __slots__ = ("cls", "el", "enabled", "focused", "kids", "name", "off", "parent", "rect", "role", "secret", "value")

    def __init__(self, el, parent: Node | None):
        self.el, self.parent, self.kids = el, parent, []
        self.role = uia.ROLES.get(TYPES.get(self.read(TYPE), ""), "custom")
        self.name = uia.norm(self.read(NAME))
        self.cls = str(self.read(CLASS) or "")
        self.value = str(self.read(OLD_VALUE) or self.read(VALUE) or "")
        self.off, self.enabled, self.focused, self.secret = (bool(self.read(p)) for p in (OFFSCREEN, ENABLED, FOCUSED, SECRET))
        x, y, wide, high = self.read(RECT) or (0, 0, 0, 0)
        self.rect = (round(x) - getattr(_kept, "shift", 0), round(y), round(wide), round(high))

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
    return _taken(_kept.client.ElementFromHandleBuildCache(hwnd, _kept.cache[scope]), None, scope)


def again(node: Node, scope: int = SUBTREE) -> Node:
    """`node` read anew with what is under it."""
    client()
    return _taken(node.el.BuildUpdatedCache(_kept.cache[scope]), node.parent, scope)


def _taken(el, parent: Node | None, scope: int) -> Node:
    node = Node(el, parent)
    kids = el.GetCachedChildren()
    for n in range(kids.Length if kids else 0):
        kid = kids.GetElement(n)
        node.kids.append(_taken(kid, node, scope) if scope == SUBTREE else Node(kid, node))
    return node


def side(node: Node, pattern: int):
    """One way of acting the element offers; uia.Missed when it offers none."""
    client()
    found = node.el.GetCurrentPattern(pattern)
    if not found:
        raise uia.Missed("the control does not offer it")
    return found.QueryInterface(getattr(_kept.U, f"IUIAutomation{_FACES[pattern]}Pattern"))


def now(node: Node, prop: int):
    """A property as it stands at this moment."""
    value = node.el.GetCurrentPropertyValueEx(prop, True)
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


def mark_text(node: Node, words: str) -> bool:
    """`words` selected where the element holds them, all of its text for ""; False when it does not hold them."""
    holder = next((n for n in (node, *node.above()) if n.role == "document"), node)
    pattern = side(holder, TEXT_PATTERN)
    range_ = pattern.DocumentRange if holder is node else pattern.RangeFromChild(node.el)
    if words:
        range_ = range_.FindText(words, False, True)
    if not range_:
        return False
    range_.Select()
    return True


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
