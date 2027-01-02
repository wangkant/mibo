"""Building blocks for working another program's window through Windows UI Automation (via pythonnet): the library,
cached element properties, roles, the ladder a write climbs, and the keys that may be sent. Callers reach
`automation`, `element` and the timings through this module so tests can stand in for them."""
from __future__ import annotations

import re
import time
from collections.abc import Callable

from mibo.system import keynames, win32
from mibo.text.pagewords import clip
from mibo.text.pagewords import norm as _norm

ASSEMBLY = ", Version=4.0.0.0, Culture=neutral, PublicKeyToken=31bf3856ad364e35"
# At most this many elements are read of one look; a value is cut at these lengths.
NODES_MAX = 2500
VALUE_MAX = 100
DOCUMENT_MAX = 4000
# An action's result is waited for on the program's state: read again until something changed, this long at most.
SETTLE_S = 0.45
POLL_S = 0.03

ROLES = {
    "Button": "button", "SplitButton": "button", "Edit": "textbox", "Document": "document", "Hyperlink": "link",
    "CheckBox": "checkbox", "RadioButton": "radio", "ComboBox": "combobox", "List": "list", "ListItem": "listitem",
    "Menu": "menu", "MenuBar": "menubar", "MenuItem": "menuitem", "Tab": "tablist", "TabItem": "tab",
    "Tree": "tree", "TreeItem": "treeitem", "Slider": "slider", "Spinner": "spinbutton", "Text": "text",
    "Window": "window", "Pane": "pane", "Group": "group", "DataItem": "row", "DataGrid": "grid", "Table": "table",
    "Header": "header", "HeaderItem": "columnheader", "ToolBar": "toolbar", "StatusBar": "status",
    "TitleBar": "titlebar", "ScrollBar": "scrollbar", "Image": "img", "ProgressBar": "progressbar",
    "Calendar": "calendar", "Custom": "custom", "Thumb": "thumb", "ToolTip": "tooltip", "Separator": "separator",
    "SemanticZoom": "pane", "AppBar": "toolbar",
}
# Not printed, with what is under them: the window's own frame buttons and the scroll bars (scroll is an action).
SKIPPED = {"titlebar", "scrollbar", "thumb", "tooltip", "separator"}
CONTROLS = {"button", "textbox", "document", "link", "checkbox", "radio", "combobox", "listitem", "menuitem",
            "tab", "treeitem", "slider", "spinbutton", "row", "columnheader"}
BIDI = re.compile(r"[\u200e\u200f\u202a-\u202e\u2066-\u2069]")


# An action this layer will not do; the input layer's own, so that input Windows did not take (win32.Blocked) is one too.
Refused = win32.Refused


class Missed(Exception):
    """One rung of a write or a focus that did not get to the field; the next rung is tried."""


def reason(e: Exception) -> str:
    """An exception's first line, as a step's line quotes it; the number a COM call failed with says nothing to anybody."""
    if hasattr(e, "hresult"):
        return "the program did not answer for it: it may have gone or changed"
    return (str(e).splitlines() or [type(e).__name__])[0][:120]


# --- the library and the elements

_A = None


def automation():
    """System.Windows.Automation, loaded once per process."""
    global _A
    if _A is None:
        import clr  # noqa: PLC0415 platform
        clr.AddReference("UIAutomationClient" + ASSEMBLY)
        clr.AddReference("UIAutomationTypes" + ASSEMBLY)
        import System.Windows.Automation as A  # noqa: PLC0415 platform
        _A = A
    return _A


def norm(s) -> str:
    """pagewords.norm, less the invisible direction marks Windows puts round dates."""
    return _norm(BIDI.sub("", "" if s is None else str(s)))


def element(hwnd: int):
    """The automation element of a window handle."""
    from System import IntPtr  # noqa: PLC0415 platform
    return automation().AutomationElement.FromHandle(IntPtr(hwnd))


def cache_request(alone: bool = False):
    """What one look reads of every element of a window, in one round trip; `alone`: of one element only."""
    A = automation()
    c = A.CacheRequest()
    c.TreeScope = A.TreeScope.Element if alone else A.TreeScope.Subtree
    c.TreeFilter = A.Automation.ControlViewCondition
    E = A.AutomationElement
    for p in (E.RuntimeIdProperty, A.ScrollPattern.VerticallyScrollableProperty,
              A.ScrollPattern.VerticalViewSizeProperty, A.ScrollPattern.VerticalScrollPercentProperty,
              E.ControlTypeProperty, E.NameProperty, E.AutomationIdProperty, E.ClassNameProperty,
              E.HelpTextProperty, E.IsEnabledProperty, E.HasKeyboardFocusProperty, E.IsPasswordProperty,
              E.IsOffscreenProperty,
              E.BoundingRectangleProperty, E.ProcessIdProperty, E.IsKeyboardFocusableProperty,
              E.NativeWindowHandleProperty, E.IsInvokePatternAvailableProperty, E.IsValuePatternAvailableProperty,
              E.IsTogglePatternAvailableProperty, E.IsSelectionItemPatternAvailableProperty,
              E.IsExpandCollapsePatternAvailableProperty, E.IsScrollPatternAvailableProperty,
              E.IsRangeValuePatternAvailableProperty, E.IsTextPatternAvailableProperty,
              E.IsItemContainerPatternAvailableProperty,
              A.TogglePattern.ToggleStateProperty, A.ExpandCollapsePattern.ExpandCollapseStateProperty,
              A.SelectionItemPattern.IsSelectedProperty, A.ValuePattern.IsReadOnlyProperty,
              A.RangeValuePattern.ValueProperty):
        c.Add(p)
    return c


# dsh's marker rows (cua-windows AccessibilityText.cs, MIT): an element that went before it was read, and a child
# list that could not be stepped through to its end.
UNREADABLE = "[One child could not be read.]"
INCOMPLETE = "[Child list incomplete.]"


class Kids(list):
    """Children as a list, with the Count of the collection a cached element gives."""

    @property
    def Count(self) -> int:
        return len(self)


class Unreadable:
    """A marker row in place of what could not be read; it holds nothing and has no properties."""
    CachedChildren = Kids()

    def __init__(self, row: str):
        self.row = row

    def GetCachedPropertyValue(self, *_):
        return None


class Stepped:
    """An element read on its own, its children read one sibling at a time when first asked for, as dsh's
    AccessibilityTraversal.cs walks a window: what went mid-read becomes a marker row and the rest is kept."""

    def __init__(self, el, request, seen: set | None = None):
        self.raw, self.request, self.kids = el, request, None
        # The RuntimeIds read in this window so far, shared by the whole tree (dsh's visited set).
        self.seen = {runtime_id(el)} if seen is None else seen

    def __getattr__(self, name: str):
        return getattr(self.raw, name)

    @property
    def CachedChildren(self) -> Kids:
        if self.kids is None:
            self.kids = _steps(self.raw, self.request, self.seen)
        return self.kids


def _steps(el, request, seen: set) -> Kids:
    walker = automation().TreeWalker.ControlViewWalker
    out = Kids()
    try:
        child = walker.GetFirstChild(el)
        # Never past what one look reads, and an element a provider hands back again is skipped: dsh's element limit
        # and visited set, without which a provider going round in circles keeps the read going for ever.
        for _step in range(NODES_MAX):
            if child is None:
                break
            try:
                read = child.GetUpdatedCache(request)
                key = runtime_id(read)
                if key not in seen:
                    seen.add(key)
                    out.append(Stepped(read, request, seen))
            except Exception:
                out.append(Unreadable(UNREADABLE))
            child = walker.GetNextSibling(child)
    except Exception:
        out.append(Unreadable(INCOMPLETE))
    return out


def crossed(el) -> Kids:
    """The children of an element that a cached read of its window stopped at though the live tree goes on (a XAML
    island's host window, a control host): a cache request is a snapshot of one provider, a walker crosses into the
    next, so they are read a level at a time (Stepped)."""
    return Stepped(el, cache_request(alone=True)).CachedChildren


def items(el, most: int) -> list[str]:
    """The names of the items a virtualizing list holds, also those it has not made elements for yet
    (ItemContainerPattern, which UI Automation offers for exactly this), `most` + 1 at most."""
    A = automation()
    pattern = live(el).GetCurrentPattern(A.ItemContainerPattern.Pattern)
    out, item = [], None
    for _step in range(most + 1):
        item = pattern.FindItemByProperty(item, None, None)
        if item is None:
            break
        try:
            out.append(norm(item.Current.Name))
        except Exception:
            out.append("")
    return out


def live(el):
    """The automation element itself, for the calls that take one (Compare, a walker)."""
    return el.raw if isinstance(el, Stepped) else el


class Node:
    """What one look read of one element, and the live element to act on."""
    __slots__ = (
        "auto",
        "cells",
        "cls",
        "el",
        "enabled",
        "focused",
        "hwnd",
        "name",
        "parent",
        "patterns",
        "pid",
        "readonly",
        "rect",
        "role",
        "secret",
        "top",
        "where",
    )

    def __init__(self, **kw):
        self.where = ""
        for k, v in kw.items():
            setattr(self, k, v)

    def center(self) -> tuple[int, int]:
        x, y, wide, high = self.rect
        return int(x + wide / 2), int(y + high / 2)


def role_of(control_type) -> str:
    """The role a look prints for a ControlType."""
    return ROLES.get(control_type.ProgrammaticName.split(".")[-1], "custom")


def cached(el, prop):
    """A cached property, None where the element does not support it."""
    v = el.GetCachedPropertyValue(prop, True)
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    return None if automation().AutomationElement.NotSupported.Equals(v) else v


def holds_role(el, roles: set, most: int = 400) -> bool:
    """Whether anything under `el` has one of `roles`, from the look's cache: a page's document holds controls (its
    buttons, fields, list rows), a text document none. A scroll bar and its arrow buttons are the frame, not what
    the element holds: an edit control's document has them too."""
    A = automation()
    todo, seen = list(el.CachedChildren), 0
    while todo and seen < most:
        child = todo.pop()
        seen += 1
        ctype = cached(child, A.AutomationElement.ControlTypeProperty)
        role = ROLES.get(ctype.ProgrammaticName.split(".")[-1]) if ctype is not None else None
        if role in roles:
            return True
        if role not in SKIPPED:
            todo.extend(child.CachedChildren)
    return False


def runtime_id(el) -> str:
    """An element's RuntimeId from the cache, as one string."""
    return "/".join(str(x) for x in el.GetCachedPropertyValue(automation().AutomationElement.RuntimeIdProperty))


# --- the ladder a write climbs

# The controls a write or a key may click into: a click on any other would press it.
FIELDS = {"textbox", "document", "combobox"}
# The rungs a write climbs, as its line names them.
BY_VALUE, BY_MESSAGES, BY_POSTED, BY_KEYS, BY_CLICK, BY_FOCUS_PASTE, BY_PASTE = (
    "its value", "the edit control's own messages", "keys posted where the window stands", "focusing it and typing",
    "a click on it and typing", "focusing it and a paste", "a click on it and a paste")
HOW = {BY_VALUE: "", BY_MESSAGES: "", BY_POSTED: " (typed where the window stands, not brought in front)",
       BY_KEYS: " (typed)", BY_CLICK: " (typed after a click on it)",
       BY_FOCUS_PASTE: " (through the clipboard, theirs put back)",
       BY_PASTE: " (pasted after a click on it, through the clipboard, theirs put back)"}
# A write into a field that offers no way to read its text back.
UNREAD = "the field gives no way to read its text back, so look before going on"


def plain_text(s: str) -> str:
    """A field's text as a person reads it: Chromium keeps a typed space as a no-break space."""
    return s.replace("\xa0", " ").replace("\r\n", "\n").replace("\r", "\n")


def same_text(a: str, b: str) -> bool:
    """Whether two texts of a field read the same, the line break a document ends in aside."""
    return plain_text(a).strip("\n") == plain_text(b).strip("\n")


def tried_before(tried: list[str]) -> str:
    """What a write's line adds about the rungs that did not take before the one that did."""
    return f"; before that, {clip(' and '.join(tried), 200)} did not take" if tried else ""


def climb(rungs: list[tuple[str, Callable[[], None]]], read: Callable[[], str] | None,
          landed: Callable[[str], bool], *, again: bool) -> tuple[str, str, list[str]]:
    """Write into a field by the first rung that takes, judged by reading the field back (SETTLE_S at most); returns
    (the rung or "", what the field holds, the rungs that failed and why). A rung that changed the field without
    landing ends the climb unless `again`, lest the text go in twice; with no `read` the first rung that runs wins."""
    was = read() if read else ""
    holds, tried = was, []
    for name, act in rungs:
        try:
            act()
        except Refused:
            raise
        except Exception as e:
            tried.append(f"{name} ({clip(reason(e), 90)})")
            continue
        if read is None:
            return name, "", tried
        end = time.monotonic() + SETTLE_S
        holds = read()
        while not landed(holds) and time.monotonic() < end:
            time.sleep(POLL_S)
            holds = read()
        if landed(holds):
            return name, holds, tried
        tried.append(name)
        if not again and holds != was:
            break
    return "", holds, tried


# --- keys

def parse_key(keys: str, hwnd: int) -> list[int]:
    """Virtual keys of "Ctrl+Shift+S" as keynames reads it, a character's in the keyboard layout of window `hwnd` (the
    modifiers it needs there too); the Windows key and the shortcuts of the system are never sent."""
    try:
        *held, last = keynames.parse(keys)
    except keynames.Unknown as e:
        raise Refused(str(e)) from None
    if keynames.vk(last) is not None:
        vk, needs = keynames.vk(last), []
    elif last.isascii() and last.isalnum():
        # VK_0-VK_9 and VK_A-VK_Z name the same keys in every layout, Cyrillic or Greek ones included, where dsh's lookup
        # finds no Latin letter: "Ctrl+C" copies, and "A" is not Shift+A.
        vk, needs = ord(last.upper()), []
    else:
        vk, needs = win32.char_key(last, hwnd)
    return [*dict.fromkeys([*(win32.VK[m] for m in held), *needs]), vk]
