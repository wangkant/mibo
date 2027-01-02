"""All of a window as Windows 11 File Explorer draws it (mibo/desk/looking.py). Its command bar, address bar, tabs and
navigation pane sit in WinUI/XAML islands, each a window of its own that a cached read of the Explorer window stops
at: what is under them is read again by a walker, which crosses into them. Its right-click menu is drawn in XAML pop-up
windows whose own handles give only key tips: the menu is read from the keyboard focus, which is on its first item. Its
file list makes elements only for the items near the view: the list itself is asked how many items it holds and their
names. File Explorer raises Replace or Skip Files and the Extract All wizard on a worker thread with no owner: they
are read with the window once they come up. A menu that unfolds and an input method's candidate window are not
windows that make the next action stale. (2027-01-01: on windows-2025 the look named 17 controls of Explorer where
UI Automation's walker finds 76; the menu gave no item; a 40-file folder showed 17; the copy conflict dialog was
never read and Escape went to the Explorer window.)"""
from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest

if sys.platform != "win32":
    pytest.skip("the app operates other programs on Windows only", allow_module_level=True)

from mibo.desk import grants as g
from mibo.desk.hands import unhonoured
from mibo.desk.view import View
from mibo.system import uia, win32

EXPLORER, PID = 7, 42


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


class Rect:
    def __init__(self, box):
        self.X, self.Y, self.Width, self.Height = box
        self.IsEmpty = False


class Kind:
    def __init__(self, kind: str):
        self.ProgrammaticName = f"ControlType.{kind}"


class El:
    """One element: `children` are what a cached read gives under it, `live` what a walker finds there besides."""
    made = 0
    realized = False

    def __init__(self, kind: str, name: str = "", box=(0, 0, 10, 10), *, patterns=(), children=(), live=(),
                 hwnd: int = 0, offscreen: bool = False, items=(), pid: int = PID):
        El.made += 1
        self.up = None
        for child in (*children, *live):
            child.up = self
        self.CachedChildren = uia.Kids(children)
        self.walked = list(children) or list(live)
        self.items, self.selected = list(items), False
        self.props = {"ControlTypeProperty": Kind(kind), "NameProperty": name, "BoundingRectangleProperty": Rect(box),
                      "ProcessIdProperty": pid, "RuntimeIdProperty": [El.made], "IsEnabledProperty": True,
                      "NativeWindowHandleProperty": hwnd, "IsOffscreenProperty": offscreen}
        for p in patterns:
            self.props[f"Is{p}PatternAvailableProperty"] = True

    @property
    def Current(self):
        p = self.props
        return SimpleNamespace(Name=p["NameProperty"], ControlType=p["ControlTypeProperty"], ProcessId=PID,
                               NativeWindowHandle=p["NativeWindowHandleProperty"],
                               BoundingRectangle=p["BoundingRectangleProperty"])

    def GetCachedPropertyValue(self, prop, *_):
        return self.props.get(prop.path.rsplit(".", 1)[-1])

    def GetCurrentPropertyValue(self, prop):
        return self.selected if prop.path.endswith("IsSelectedProperty") else ""

    def GetUpdatedCache(self, _cache):
        return self

    def FindAll(self, *_):
        return [c for c in self.CachedChildren if c.props.get("IsSelectionItemPatternAvailableProperty")]

    def GetCurrentPattern(self, pattern):
        me = self

        class Pattern:
            @staticmethod
            def FindItemByProperty(after, prop, value):
                pool = me.items if prop is None else [i for i in me.items if i.props["NameProperty"] == value]
                if prop is not None:
                    return pool[0] if pool else None
                at = 0 if after is None else pool.index(after) + 1
                return pool[at] if at < len(pool) else None

            @staticmethod
            def Realize():
                me.realized = True

            @staticmethod
            def Select():
                me.selected = True
        return Pattern()


class Walker:
    """ControlViewWalker over the stand-in tree: it crosses into what a cached read stopped at."""

    def GetFirstChild(self, el):
        return el.walked[0] if el.walked else None

    def GetNextSibling(self, el):
        kids = el.up.walked
        at = kids.index(el)
        return kids[at + 1] if at + 1 < len(kids) else None

    def GetParent(self, el):
        return el.up


@pytest.fixture
def desk(monkeypatch):
    """The windows and their trees the test gives (hwnd -> (class, owner, root element)); returns a setter."""
    state = SimpleNamespace(windows={}, front=0, focused=None, pids={}, exes={})
    automation = Name()
    elements = Name("A.AutomationElement")
    monkeypatch.setattr(uia, "_A", automation)
    monkeypatch.setattr(automation, "AutomationElement", elements, raising=False)
    monkeypatch.setattr(automation, "TreeWalker", SimpleNamespace(ControlViewWalker=Walker()), raising=False)
    monkeypatch.setattr(elements, "FocusedElement", None, raising=False)
    for name, value in {
            "dpi_aware": lambda: None, "descendants": lambda pid: {pid}, "alive": lambda h: True,
            "top_windows": lambda: list(state.windows), "shown": lambda h: True,
            "pid_of": lambda h: state.pids.get(h, PID), "exe_of": lambda pid: state.exes.get(pid, r"C:\Windows\explorer.exe"),
            "class_of": lambda h: state.windows[h][0] if h in state.windows else "",
            "owner_of": lambda h: state.windows[h][1] if h in state.windows else 0,
            "root_owner": lambda h: state.windows[h][1] or h if h in state.windows else h,
            "popup": lambda h: h in state.windows and state.windows[h][0] not in ("CabinetWClass",),
            "thread_of": lambda h: 1 if h == EXPLORER else 2, "top_of": lambda h: h,
            "foreground": lambda: state.front, "rect": lambda h: (0, 0, 900, 600), "title_of": lambda h: f"window {h}",
            "chromium_pages": lambda h: [], "multiline": lambda h: False, "own_tree": set}.items():
        monkeypatch.setattr(win32, name, value)
    monkeypatch.setattr(uia, "element", lambda h: state.windows[h][2])

    def focus(el):
        monkeypatch.setattr(elements, "FocusedElement", el, raising=False)
    state.focus = focus
    return state


def test_what_sits_in_a_xaml_island_of_the_window_is_read(desk):
    # The island's input window says it is off the screen (seen on windows-2025); what it holds is on it.
    island = El("Pane", "", (0, 0, 900, 120), hwnd=55, live=[El("Pane", "", (0, 0, 0, 0), hwnd=57, offscreen=True, children=[
        El("TabItem", "Documents", (0, 0, 200, 30), patterns=["SelectionItem"]),
        El("ToolBar", "Command Bar", (0, 60, 900, 40), children=[
            El("Button", "New", (0, 60, 60, 40), patterns=["Invoke"]),
            El("Button", "Sort", (60, 60, 60, 40), patterns=["ExpandCollapse"])]),
        El("Edit", "Address Bar", (0, 30, 900, 30), patterns=["Value"])])])
    nav = El("Pane", "", (0, 120, 200, 480), hwnd=56, live=[
        El("Tree", "Navigation Pane", (0, 120, 200, 480), children=[
            El("TreeItem", "Home", (0, 120, 200, 30), patterns=["SelectionItem"]),
            El("TreeItem", "Gallery", (0, 150, 200, 30), patterns=["SelectionItem"])])])
    desk.windows = {EXPLORER: ("CabinetWClass", 0, El("Window", "Documents", (0, 0, 900, 600), children=[
        island, nav, El("StatusBar", "2 items", (0, 580, 900, 20))]))}
    shown = View(EXPLORER, PID, shared=True).look()
    for line in ('tab "Documents"', 'button "New"', 'button "Sort"', 'textbox "Address Bar"', 'treeitem "Home"',
                 'treeitem "Gallery"'):
        assert line in shown, shown


def test_the_folders_open_under_a_tree_item_scrolled_out_of_view_are_read(desk):
    # The navigation pane scrolled down to the folder shown: This PC's own row is above the view, its folders are not.
    tree = El("Tree", "Namespace Tree Control", (0, 120, 200, 480), children=[
        El("TreeItem", "Quick access", (0, 0, 200, 20), offscreen=True, patterns=["ExpandCollapse"]),
        El("TreeItem", "This PC", (0, 100, 200, 20), offscreen=True, patterns=["ExpandCollapse"], children=[
            El("TreeItem", "Desktop", (0, 130, 200, 20), patterns=["ExpandCollapse"]),
            El("TreeItem", "Far below", (0, 900, 200, 20), offscreen=True)])])
    desk.windows = {EXPLORER: ("CabinetWClass", 0, El("Window", "Folder", (0, 0, 900, 600), children=[tree]))}
    shown = View(EXPLORER, PID, shared=True).look()
    assert 'treeitem "Desktop"' in shown and "Quick access" not in shown and "Far below" not in shown, shown


def test_a_windows_11_menu_is_read_from_the_focus_on_its_first_item(desk):
    cut = El("MenuItem", "Cut", (300, 300, 40, 40), patterns=["Invoke"])
    menu = El("Menu", "Context", (300, 300, 260, 300), children=[
        cut, El("MenuItem", "Copy", (340, 300, 40, 40), patterns=["Invoke"]),
        El("MenuItem", "Open with", (300, 350, 260, 30), patterns=["ExpandCollapse"]),
        El("MenuItem", "Show more options", (300, 560, 260, 30), patterns=["Invoke"])])
    El("Pane", "", (300, 300, 260, 300), hwnd=61, children=[menu])
    tip = El("Window", "PopupHost", (300, 300, 20, 20), children=[El("Text", "X", (300, 300, 20, 20))])
    desk.windows = {EXPLORER: ("CabinetWClass", 0, El("Window", "Documents", (0, 0, 900, 600), children=[
        El("List", "Items View", (200, 120, 700, 460), children=[
            El("ListItem", "a.txt", (200, 120, 700, 20), patterns=["SelectionItem", "Invoke"])])])),
        60: ("Microsoft.UI.Content.PopupWindowSiteBridge", EXPLORER, tip),
        61: ("Microsoft.UI.Content.PopupWindowSiteBridge", EXPLORER, El("Window", "PopupHost", (300, 300, 260, 300)))}
    desk.focus(cut)
    view = View(EXPLORER, PID, shared=True)
    # The pop-up `menu` opened on a file.
    view.menus[61] = object()
    lines = view.look().splitlines()
    assert sum("(menu)" in line for line in lines) == 1, lines
    for name in ("Cut", "Copy", "Open with", "Show more options"):
        assert any(f'menuitem "{name}"' in line for line in lines), lines
    assert "X" not in lines
    # Read as the pop-up `menu` opened, so its items are judged as items of a menu on a file (hands._press_kind).
    assert {n.top for n in view.nodes.values() if n.role == "menuitem"} == {61}


def test_a_menu_of_a_window_the_look_does_not_read_is_not_read_from_the_focus(desk):
    # The desktop's menu, drawn by the same explorer.exe in a pop-up of its own, while the folder's key tips are up.
    empty = El("MenuItem", "Empty Recycle Bin", (300, 300, 200, 30), patterns=["Invoke"])
    El("Pane", "", (300, 300, 260, 300), hwnd=70, children=[El("Menu", "Context", (300, 300, 260, 300), children=[empty])])
    desk.windows = {EXPLORER: ("CabinetWClass", 0, El("Window", "Documents", (0, 0, 900, 600))),
                    60: ("Microsoft.UI.Content.PopupWindowSiteBridge", EXPLORER, El("Window", "PopupHost")),
                    70: ("Microsoft.UI.Content.PopupWindowSiteBridge", 0, El("Window", "PopupHost"))}
    desk.focus(empty)
    view = View(EXPLORER, PID, shared=True)
    assert view.windows() == [EXPLORER, 60]
    assert "Empty Recycle Bin" not in view.look()


def test_a_virtualizing_list_says_how_many_items_it_holds_and_names_the_others(desk):
    names = [f"file{i:02}.txt" for i in range(40)]
    made = [El("ListItem", n, (200, 120 + 20 * i, 700, 20), patterns=["SelectionItem"]) for i, n in enumerate(names[:17])]
    items = [*made, *(El("ListItem", n) for n in names[17:])]
    listing = El("List", "Items View", (200, 120, 700, 460), patterns=["ItemContainer", "Scroll"],
                 children=[El("Header", "", (200, 100, 700, 20)), *made], items=items)
    desk.windows = {EXPLORER: ("CabinetWClass", 0, El("Window", "Forty", (0, 0, 900, 600), children=[listing]))}
    view = View(EXPLORER, PID, shared=True)
    shown = view.look()
    line = next(line for line in shown.splitlines() if "holds" in line)
    assert '"Items View" holds 40 items, 17 of them printed above' in line, line
    assert "file39.txt" in line and "file05.txt" not in line
    # One not made yet is selected by its name: the list makes it, then it is selected and read back.
    ident = next(i for i, n in view.nodes.items() if n.role == "list")
    said = view.select(ident, "file33.txt")
    assert "file33.txt" in said and "read back and it is selected" in said, said
    assert items[33].realized and items[33].selected


def test_a_list_that_holds_no_more_than_it_shows_adds_no_line(desk):
    made = [El("ListItem", n, (200, 120 + 20 * i, 700, 20), patterns=["SelectionItem"]) for i, n in enumerate("abc")]
    listing = El("List", "Items View", (200, 120, 700, 460), patterns=["ItemContainer"], children=made, items=made)
    desk.windows = {EXPLORER: ("CabinetWClass", 0, El("Window", "Three", (0, 0, 900, 600), children=[listing]))}
    assert "holds" not in View(EXPLORER, PID, shared=True).look()


def test_dialogs_explorer_raises_on_a_worker_thread_are_read_but_not_its_other_windows(desk):
    root = El("Window", "Inbox", (0, 0, 900, 600), children=[El("Button", "Copy", (0, 0, 60, 30), patterns=["Invoke"])])
    desk.windows = {EXPLORER: ("CabinetWClass", 0, root),
                    50: ("CabinetWClass", 0, El("Window", "Their other folder"))}
    view = View(EXPLORER, PID, shared=True, never=lambda h: g.window_never("explorer.exe", h))
    view.look()
    replace = El("Window", "Replace or Skip Files", children=[
        El("Button", "Skip this file", (400, 300, 200, 40), patterns=["Invoke"])])
    desk.windows.update({
        80: ("OperationStatusWindow", 0, replace),
        81: ("NativeHWNDHost", 0, El("Window", "Extract Compressed (Zipped) Folders")),
        # The Run dialog is an unowned message box of explorer.exe too: never read.
        82: ("#32770", 0, El("Window", "Run", children=[El("Edit", "Open", patterns=["Value"])])),
        # The taskbar.
        83: ("Shell_TrayWnd", 0, El("Window", ""))})
    assert view.moved()
    assert view.windows() == [EXPLORER, 80, 81]
    shown = view.look()
    assert '--- window "window 80" (dialog) ---' in shown and 'button "Skip this file"' in shown
    assert "Their other folder" not in shown and '"Open"' not in shown
    # Raised by a second explorer.exe, as on the hosted runners: read with what it holds. Another program's is not.
    del desk.windows[80]
    desk.windows[84] = ("OperationStatusWindow", 0, El("Window", "Replace or Skip Files", children=[
        El("Button", "Skip this file", (400, 300, 200, 40), patterns=["Invoke"], pid=43)]))
    desk.windows[85] = ("OperationStatusWindow", 0, El("Window", "Other", children=[
        El("Button", "Skip all", patterns=["Invoke"], pid=44)]))
    desk.pids.update({84: 43, 85: 44})
    desk.exes[44] = r"C:\Tools\other.exe"
    shown = view.look()
    assert view.windows() == [EXPLORER, 81, 84] and 'button "Skip this file"' in shown and "Skip all" not in shown
    del desk.windows[84], desk.windows[85]
    # A new folder window that came to the front after an action of the task is read with it; one there before is not.
    desk.windows[90] = ("CabinetWClass", 0, El("Window", "New window"))
    desk.front = 90
    view.noticed()
    desk.front = 50
    view.noticed()
    assert view.windows() == [EXPLORER, 81, 90]


def test_a_menu_that_unfolds_or_an_input_methods_windows_do_not_make_the_next_action_stale(desk):
    desk.windows = {EXPLORER: ("Notepad", 0, El("Window", "Notes"))}
    view = View(EXPLORER, PID)
    view.look()
    desk.windows.update({60: ("#32768", 0, El("Menu", "File")),
                         61: ("MSCTFIME Composition", EXPLORER, El("Window", "")),
                         62: ("Microsoft.IME.UIManager.CandidateWindow.Host", 0, El("Window", "CandidateWindow"))})
    assert view.windows() == [EXPLORER, 60]
    assert not view.moved() and view.unfolded()
    desk.windows[63] = ("#32770", EXPLORER, El("Window", "Save changes?"))
    assert view.moved()


def test_scroll_to_words_is_not_told_the_look_holds_what_is_out_of_sight():
    line = unhonoured({"do": "scroll_to", "text": "report.txt"})
    assert "already holds" not in line and '"option"' in line
