"""A program's window as the character reads it (mibo/system/uia.py): a native text document (an edit control, with
its scroll bars) is one control holding its text, and a page drawn by Chromium (a document full of controls) is read
by its controls. The two are told apart by what UI Automation says of what the document holds, never by a program's
name. (2026-11-21: classic Notepad's text area read as a heading over a nameless box once its scroll bars' arrow
buttons were taken for a page's controls; writing and reading in Notepad failed.) A window that cannot be read whole,
as a page still drawing itself, is read a level at a time and what went mid-read is marked, as dsh's
AccessibilityTraversal.cs does; its window pictures are capped on the long edge, as dsh caps tall screenshots."""
from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest

if sys.platform != "win32":
    pytest.skip("the app operates other programs on Windows only", allow_module_level=True)

from mibo.desk.view import View
from mibo.system import uia, win32

WINDOW = 7


class Name:
    """A stand-in for a member of System.Windows.Automation: properties and patterns are known by their path."""

    def __init__(self, path: str = "A"):
        self.path = path

    def __getattr__(self, name: str):
        if name == "Equals":
            return lambda other: False
        return Name(f"{self.path}.{name}")

    def __call__(self, *args, **kwargs):
        return Name(f"{self.path}()")


Kids = uia.Kids


class Rect:
    def __init__(self, box):
        self.X, self.Y, self.Width, self.Height = box
        self.IsEmpty = False


class Kind:
    def __init__(self, kind: str):
        self.ProgrammaticName = f"ControlType.{kind}"


class El:
    """One element of the stand-in tree: its control type, name, box, the patterns it has and its text."""
    made = 0

    def __init__(self, kind: str, name: str = "", box=(0, 0, 10, 10), *, patterns=(), text: str = "",
                 focusable: bool = False, children=()):
        El.made += 1
        for child in children:
            child.up = self
        self.text = text
        self.CachedChildren = Kids(children)
        self.props = {"ControlTypeProperty": Kind(kind), "NameProperty": name, "BoundingRectangleProperty": Rect(box),
                      "ProcessIdProperty": 42, "RuntimeIdProperty": [El.made], "IsEnabledProperty": True,
                      "IsKeyboardFocusableProperty": focusable}
        for p in patterns:
            self.props[f"Is{p}PatternAvailableProperty"] = True

    def GetCachedPropertyValue(self, prop, *_):
        return self.props.get(prop.path.rsplit(".", 1)[-1])

    def GetCurrentPropertyValue(self, prop):
        return self.text

    def GetCurrentPattern(self, _pattern):
        text = self.text

        class Range:
            @staticmethod
            def GetText(_n):
                return text
        return type("Pattern", (), {"DocumentRange": Range})()

    def GetUpdatedCache(self, _cache):
        if self.gone:
            raise RuntimeError("ElementNotAvailableException")
        return self

    gone = False


class Walker:
    """ControlViewWalker over the stand-in tree; stepping past an element in `stuck` fails, as past one that went."""

    def __init__(self, stuck=()):
        self.stuck = stuck

    def GetFirstChild(self, el):
        return el.CachedChildren[0] if el.CachedChildren else None

    def GetNextSibling(self, el):
        if el in self.stuck:
            raise RuntimeError("ElementNotAvailableException")
        kids = el.up.CachedChildren
        at = next(i for i, c in enumerate(kids) if c is el)
        return kids[at + 1] if at + 1 < len(kids) else None


@pytest.fixture
def window(monkeypatch):
    """A window of one program, process 42, whose tree the test gives; returns the look's print."""
    monkeypatch.setattr(uia, "_A", Name())
    for name, value in {"dpi_aware": lambda: None, "descendants": lambda pid: {pid}, "alive": lambda h: True,
                        "top_windows": lambda: [WINDOW], "rect": lambda h: (0, 0, 900, 600),
                        "title_of": lambda h: "Untitled - Notepad", "class_of": lambda h: "Notepad",
                        "chromium_pages": lambda h: [], "multiline": lambda h: True}.items():
        monkeypatch.setattr(win32, name, value)

    def look(*children) -> str:
        monkeypatch.setattr(uia, "element", lambda h: El("Window", "Untitled - Notepad", (0, 0, 900, 600),
                                                         children=children))
        return View(WINDOW, 42).look()
    return look


def scroll_bar(name: str) -> El:
    return El("ScrollBar", name, children=[El("Button", "Back by small amount", patterns=["Invoke"]),
                                           El("Button", "Forward by small amount", patterns=["Invoke"])])


def test_an_edit_controls_document_with_scroll_bars_is_one_control_holding_its_text(window):
    shown = window(El("Document", "Text Editor", (0, 40, 900, 520), patterns=["Text", "Value", "Scroll"],
                      text="苹果\n牛奶", focusable=True,
                      children=[scroll_bar("Horizontal Scroll Bar"), scroll_bar("Vertical Scroll Bar")]),
                   El("MenuItem", "File", (0, 0, 40, 20), patterns=["ExpandCollapse"]))
    line = next(line for line in shown.splitlines() if "Text Editor" in line)
    assert line.startswith("[1] document"), shown
    assert "苹果" in line and "## Text Editor" not in shown
    assert "Back by small amount" not in shown


def test_a_page_drawn_by_chromium_is_read_by_its_controls(window):
    page = El("Document", "Lumen", (0, 0, 900, 600), patterns=["Text", "Scroll"], children=[
        El("Group", "", (0, 0, 300, 600), children=[El("ListItem", "Main agent", (10, 10, 200, 30), focusable=True,
                                                       patterns=["SelectionItem"])]),
        El("Edit", "Message", (300, 540, 500, 40), patterns=["Value"], focusable=True),
        El("Button", "Send", (820, 540, 60, 40), patterns=["Invoke"]),
        scroll_bar("Vertical Scroll Bar")])
    shown = window(El("Pane", "", (0, 0, 900, 600), children=[page]))
    assert "## Lumen" in shown and "document" not in shown
    assert 'listitem "Main agent"' in shown and 'textbox "Message"' in shown and 'button "Send"' in shown


def test_a_window_that_changes_while_it_is_read_is_read_in_part_with_what_went_marked(window, monkeypatch):
    went = El("Button", "Loading", (10, 60, 80, 20), patterns=["Invoke"])
    went.gone = True
    stuck = El("ListItem", "Second", (10, 140, 200, 20), patterns=["SelectionItem"])
    page = El("Document", "Inbox", (0, 0, 900, 600), patterns=["Text"], children=[
        El("Button", "Compose", (10, 10, 80, 30), patterns=["Invoke"]), went,
        El("List", "Mail", (0, 100, 900, 400), children=[
            El("ListItem", "First", (10, 110, 200, 20), patterns=["SelectionItem"]), stuck,
            El("ListItem", "Third", (10, 170, 200, 20), patterns=["SelectionItem"])])])
    root = El("Window", "Inbox - Mail", (0, 0, 900, 600), children=[page])
    shown = stepped(monkeypatch, root, Walker(stuck=[stuck]))
    assert any('button "Compose"' in line for line in shown) and any('listitem "Second"' in line for line in shown)
    assert uia.UNREADABLE in shown and uia.INCOMPLETE in shown
    assert not any("Loading" in line or "Third" in line or "draws itself" in line for line in shown)
    assert any("part of the window changed while it was read" in line for line in shown)


def test_a_window_whose_provider_hands_elements_back_again_is_read_once_and_the_read_ends(window, monkeypatch):
    item = El("ListItem", "Again", (10, 110, 200, 20), patterns=["SelectionItem"])
    root = El("Window", "Loop", (0, 0, 900, 600), children=[El("List", "Mail", (0, 100, 900, 400), children=[item])])

    class Circling(Walker):
        """A provider that goes round: an item's first child is the window, and each element is its own next."""

        def GetFirstChild(self, el):
            return root if el is item else super().GetFirstChild(el)

        def GetNextSibling(self, el):
            return el
    shown = stepped(monkeypatch, root, Circling())
    assert sum('listitem "Again"' in line for line in shown) == 1


def test_what_a_look_read_in_part_missed_is_not_new_to_the_look_after_it(window, monkeypatch):
    first = El("ListItem", "First", (10, 110, 200, 20), patterns=["SelectionItem"])
    root = El("Window", "Inbox - Mail", (0, 0, 900, 600), children=[El("List", "Mail", (0, 100, 900, 400), children=[
        first, El("ListItem", "Second", (10, 140, 200, 20), patterns=["SelectionItem"])])])
    view = View(WINDOW, 42)
    monkeypatch.setattr(uia, "element", lambda h: root)
    view.look()
    first.gone = True
    assert uia.UNREADABLE in stepped(monkeypatch, root, Walker(), view)
    first.gone = False
    monkeypatch.delattr(root, "GetUpdatedCache")
    again = view.look().splitlines()
    # dsh never takes a partial tree as the baseline of a later diff: "First" was there before the read in part.
    assert any('listitem "First"' in line and not line.startswith("*") for line in again)


def stepped(monkeypatch, root: El, walker: Walker, view: View | None = None) -> list[str]:
    """The look's lines of `root` when reading it whole fails and the window alone answers."""
    whole = root.GetUpdatedCache

    def read(cache):
        if cache != "alone":
            raise RuntimeError("ElementNotAvailableException")
        return whole(cache)
    monkeypatch.setattr(root, "GetUpdatedCache", read)
    monkeypatch.setattr(uia, "cache_request", lambda alone=False: "alone" if alone else "subtree")
    monkeypatch.setattr(uia, "element", lambda h: root)
    monkeypatch.setattr(uia.automation(), "TreeWalker", SimpleNamespace(ControlViewWalker=walker), raising=False)
    monkeypatch.setattr("mibo.desk.looking.time.sleep", lambda s: None)
    return (view or View(WINDOW, 42)).look().splitlines()


def test_a_window_that_goes_whole_is_not_read(window, monkeypatch):
    root = El("Window", "Gone", (0, 0, 900, 600))
    root.gone = True
    monkeypatch.setattr(uia, "element", lambda h: root)
    monkeypatch.setattr("mibo.desk.looking.time.sleep", lambda s: None)
    shown = View(WINDOW, 42).look()
    assert "draws itself" in shown and uia.INCOMPLETE not in shown


@pytest.mark.parametrize("size, sent", [((1440, 2560), (720, 1280)), ((3840, 1080), (1280, 360)), ((800, 600), (800, 600))])
def test_a_windows_picture_is_capped_on_its_long_edge_and_its_marks_stay_on_the_screen(window, monkeypatch, size, sent):
    import base64
    import io

    from PIL import Image
    monkeypatch.setattr(win32, "capture", lambda h: (Image.new("RGB", size, "white"), (100, 50)))
    view = View(WINDOW, 42)
    view.interactive = 0
    jpeg, marks = view.picture(1280)
    assert Image.open(io.BytesIO(base64.b64decode(jpeg))).size == sent
    # The grid's points are screen points, whatever the picture was scaled to.
    assert marks["g1"] == (100 + int(0.5 * size[0] / 8), 50 + int(0.5 * size[1] / 6))
