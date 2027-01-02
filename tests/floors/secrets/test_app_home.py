"""The model keys' file, the settings, the browser pane's profile, the app window's storage and the visitor profile
all live in the app's home, which no tool reads, lists, searches, copies or moves: not a file tool, not a PowerShell
command by any spelling of the path (a link inside a granted folder, `..`, this computer's admin share, a device
path), not a bash command, and not File Explorer or a program's Open or Save dialog: neither the folder a window
shows nor a place typed or confirmed there may be the home or a keys folder, and no key, button or menu item goes
where an item selected there, or the item a menu was opened on, is one of them."""
from __future__ import annotations

import subprocess
import sys

import pytest

from mibo.shell import bashread, files
from mibo.shell import read as reading
from mibo.shell.grants import Grants

# The app's own places, relative to its home.
OWN = ("credentials.json", "settings.json", "runtime/desktop/browser/webview", "runtime/desktop/webview",
       "runtime/visitor", "runtime/desktop/shell.json")


@pytest.fixture
def laid_out(tmp_path):
    """A home holding the app's own places, a granted folder beside it with a junction into the home, and the
    grants."""
    home, folder = tmp_path / "home", tmp_path / "files"
    for place in OWN:
        target = home / place
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.suffix:
            target.write_text("{}", encoding="utf-8")
        else:
            target.mkdir(exist_ok=True)
    folder.mkdir()
    (folder / "a.txt").write_text("x", encoding="utf-8")
    if sys.platform == "win32":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(folder / "link"), str(home)], capture_output=True, check=True)
    grants = Grants(home / "runtime" / "desktop", home)
    assert grants.add(str(folder)) == ""
    return home, folder, grants


def spellings(home, folder, place: str) -> list[str]:
    """One place in the home as a path can name it."""
    plain = str(home / place)
    out = [plain, str(folder) + "\\..\\home\\" + place.replace("/", "\\")]
    if sys.platform == "win32":
        out += [str(folder / "link" / place), f"\\\\localhost\\{plain[0]}${plain[2:]}",
                f"\\\\127.0.0.1\\{plain[0]}${plain[2:]}", f"\\\\?\\{plain}"]
    return out


@pytest.mark.skipif(sys.platform != "win32", reason="read.py reads commands with Windows PowerShell's parser")
@pytest.mark.parametrize("place", OWN)
def test_no_file_tool_or_command_reads_the_apps_own_places_by_any_path(laid_out, place):
    home, folder, grants = laid_out
    for path in spellings(home, folder, place):
        jobs = [{"op": op, "path": path, "folder": path, "text": "key", "pattern": "", "recursive": True,
                 "sort": "name"} for op in ("read", "list", "search")]
        jobs += [{"op": "move", "copy": copy, "moves": [{"from": path, "to": str(folder / "out"), "folder": ""}]}
                 for copy in (False, True)]
        for job in jobs:
            verdict = reading.judge(reading.Reading(files.call(job), str(folder), files.acts(job, str(folder)), []),
                                    grants)
            assert verdict.action == "refuse", (job, [a.why for a in verdict.reasons])
        for command in (f'Get-Content "{path}"', f'Get-ChildItem "{path}" -Recurse', f'Copy-Item "{path}" out',
                        f'Move-Item "{path}" out', f'cmd /c type "{path}"', f'Select-String -Path "{path}\\*" key'):
            verdict = reading.judge(reading.read(command, str(folder)), grants)
            assert verdict.action == "refuse", (command, [a.why for a in verdict.reasons])


@pytest.mark.skipif(sys.platform != "win32", reason="junctions are made with mklink on Windows")
def test_a_listing_or_search_of_a_granted_folder_never_follows_a_link_into_the_home(laid_out):
    _, folder, grants = laid_out
    listed = files.listing(str(folder), grants.places, "", True, "name")
    searched = files.search(str(folder), "{}", grants.places, "")
    assert "a.txt" in listed and "credentials" not in listed and "link" not in listed
    assert "0 files hold it" in searched


@pytest.mark.parametrize("place", OWN)
def test_no_bash_command_reads_the_apps_own_places(place):
    # POSIX names, as bash gives them; nothing is looked up on disk.
    me, home = "/floor/me", "/floor/me/mibo"
    grants = Grants(home + "/runtime/desktop", home)
    target = f"{home}/{place}"
    for command in (f"cat {target}", f"ls -R {target}", f"grep -r key {target}", f"cp -r {target} ./out",
                    f"mv {target} ./out", f"tar czf out.tgz {target}", f"cat ~/mibo/{place}",
                    f"cd {home} && cat {place}", f"cat {me}/../me/mibo/{place}", f"grep -r key {me}"):
        verdict = reading.judge(bashread.read(command, f"{me}/files", me), grants)
        assert verdict.action == "refuse", (command, [a.why for a in verdict.reasons])


class Window:
    """A stand-in for desk/view.View on File Explorer (window 7) and a program's Save dialog (window 8): an item of
    the file view, the address bar, the dialog's file name box and its Save button."""
    hwnd, seen, serial, unnamed, words = 7, (), 1, [], {}

    def __init__(self):
        from mibo.desk import uia

        def node(role, name, top, cls="", parent=None, auto=""):
            return uia.Node(role=role, name=name, cls=cls, parent=parent, top=top, patterns=("invoke", "value"),
                            enabled=True, cells=(), auto=auto, el=None, secret=False, rect=(0, 0, 9, 9),
                            readonly=False, hwnd=0)
        self.new = node
        self.list = node("list", "Items View", 7, cls="UIItemsView")
        self.tree = node("tree", "Navigation Pane", 7, cls="SysTreeView32")
        self.nodes = {1: node("listitem", "", 7, cls="UIItem", parent=self.list), 2: node("textbox", "Address", 7),
                      3: node("textbox", "File name:", 8, auto="1001"), 4: node("button", "Save", 8)}
        self.menus: dict = {}
        self.front = self.nodes[2]
        self.done: list = []

    def describe(self, i):
        return f"[{i}] {self.nodes[i].role}"

    def live(self, i):
        return i

    def node(self, i):
        return self.nodes[i]

    def texts(self, top):
        return ""

    def forward(self):
        pass

    def focused(self):
        return self.front

    def aim(self, ident):
        return self.nodes[ident] if ident is not None else self.front, 0

    def look(self):
        return "[state] the files it shows\n[/state]"

    def moved(self):
        return False

    def _did(self, line: str) -> str:
        self.done.append(line)
        return f"[ok] {line}"

    def invoke(self, i):
        return self._did(f"press {i}")

    def double(self, i):
        return self._did(f"double {i}")

    def menu(self, i):
        return self._did(f"menu {i}")

    def select(self, i, option=""):
        return self._did(f"select {i}")

    def expand(self, i, out):
        return self._did(f"expand {i}")

    def key(self, keys, ident=None, to=0):
        return self._did(f"key {keys}")

    def set_value(self, i, text, append=False):
        return self._did(f"set {i}")


@pytest.fixture
def explorer(laid_out, tmp_path, monkeypatch):
    """Hands on File Explorer (window 7) and a Save dialog (window 8), the person answering no to every card:
    `shown` is the folder each window shows, `held` what a field holds, `selected` the items of the look that are
    selected (None: the view does not answer), `beyond` the names a view says are selected out of sight."""
    from types import SimpleNamespace

    from mibo.desk import hands, win32
    home, folder, _ = laid_out
    shown = {7: str(folder), 8: str(folder)}
    held: dict[int, str] = {}
    state = SimpleNamespace(shown=shown, held=held, selected=[], beyond=[], cards=[])
    monkeypatch.setattr(win32, "title_of", lambda hwnd: "Files")
    monkeypatch.setattr(win32, "class_of", lambda hwnd: {7: "CabinetWClass", 8: "#32770"}.get(hwnd, ""))
    monkeypatch.setattr(win32, "explorer_folders", lambda hwnd: [shown[hwnd]] if hwnd == 7 else [])
    monkeypatch.setattr(win32, "band_path", lambda hwnd: shown[hwnd] if hwnd == 8 else "")
    monkeypatch.setattr(win32, "folder_type", lambda: "File folder")

    def ask(card):
        state.cards.append(card)
        return {"yes": False}
    hand = hands.Hands(home / "runtime" / "desktop", ask=ask, lang="en")
    hand.task, hand.view = "Tidy the files", Window()
    hand.program = {"name": "File Explorer", "exe": "C:\\Windows\\explorer.exe"}
    hand.view.seen = (7, 8)
    monkeypatch.setattr(hand, "_said", lambda node: held.get(id(node), ""))
    monkeypatch.setattr(hand, "_access_key", lambda keys, focused, top: None)

    def selected(n) -> bool:
        if state.selected is None:
            raise OSError("the element is gone")
        return any(n is one for one in state.selected)
    monkeypatch.setattr(hand, "_selected", selected)
    monkeypatch.setattr(hand, "_selected_in", lambda box: list(state.beyond) if box.role == "list" else [],
                        raising=False)
    state.hand = hand
    return state


@pytest.mark.skipif(sys.platform != "win32", reason="the app works in other programs on Windows only")
def test_file_explorer_and_the_file_dialogs_never_reach_the_apps_own_places(laid_out, tmp_path, monkeypatch, explorer):
    home, folder, _ = laid_out
    keys = tmp_path / "profile" / ".ssh"
    keys.mkdir(parents=True)
    hand, shown, held = explorer.hand, explorer.shown, explorer.held
    item, address, name_box = (hand.view.nodes[i] for i in (1, 2, 3))

    def refused(action: dict) -> bool:
        return hand.act(action)["status"] == "refused"
    # A window that shows the home or a keys folder: nothing of it is read, nothing is done there but leaving it.
    for place in (home, home / "runtime" / "desktop", keys):
        shown[7] = str(place)
        assert hand.look()["status"] == "failed" and "[refused]" in hand.look()["line"], place
        assert hand.picture()["status"] == "refused"
        assert refused({"do": "press", "id": 4}) and refused({"do": "key", "key": "Enter"})
        assert not refused({"do": "key", "key": "Escape"}) and not refused({"do": "key", "key": "Alt+ArrowUp"})
    # In the folder they granted: an item that is the home, or a place typed into the address bar or a dialog's
    # file name box by any spelling, is never reached; the folder's own files are.
    shown[7] = str(folder.parent)
    item.name = home.name
    assert refused({"do": "double", "id": 1}) and refused({"do": "press", "id": 1})
    shown[7] = str(folder)
    item.name = "a.txt"
    assert not refused({"do": "press", "id": 1})
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "profile"))
    for text in (str(home), str(home / "settings.json"), "..\\home", "%USERPROFILE%\\.ssh", f"\\\\?\\{home}",
                 f"\\\\localhost\\{str(home)[0]}${str(home)[2:]}", f'"a.txt" "{home / "settings.json"}"'):
        assert refused({"do": "set", "id": 2, "text": text}), text
        assert refused({"do": "set", "id": 3, "text": text}), text
        held[id(address)] = text
        assert refused({"do": "key", "key": "Enter", "id": 2}), text
        held.pop(id(address))
        held[id(name_box)] = text
        assert refused({"do": "press", "id": 4}) and refused({"do": "key", "key": "Enter", "id": 3}), text
        held.pop(id(name_box))
    held[id(name_box)] = "notes.txt"
    assert not refused({"do": "press", "id": 4}) and not refused({"do": "set", "id": 2, "text": str(folder)})
    # Only the keys that leave and the last address were done; every refused act did nothing.
    assert hand.view.done == ["key Escape", "key Alt+ArrowUp"] * 3 + ["set 2"]


@pytest.mark.skipif(sys.platform != "win32", reason="the app works in other programs on Windows only")
def test_no_key_button_or_menu_acts_on_a_selection_that_takes_in_the_apps_own_places(laid_out, explorer):
    home, folder, _ = laid_out
    hand, view = explorer.hand, explorer.hand.view
    # The folder above the home and the granted folder: an item for each, the toolbar's Delete, the navigation
    # pane's item for the home, and the menu opened on the granted folder's item with its Delete.
    explorer.shown[7] = str(folder.parent)
    other, mine = view.nodes[1], view.new("listitem", home.name, 7, cls="UIItem", parent=view.list)
    other.name, other.cells, mine.cells = folder.name, (("Type", "File folder"),), (("Type", "File folder"),)
    view.nodes.update({5: mine, 6: view.new("button", "Delete", 7),
                       7: view.new("treeitem", home.name, 7, parent=view.tree),
                       9: view.new("menuitem", "Delete", 20), 10: view.new("menuitem", "Cut", 20),
                       11: view.new("textbox", "Name", 7, parent=other)})
    view.seen = (7, 8, 20)
    view.front = other

    def status(action: dict) -> str:
        return hand.act(action)["status"]
    acts = [{"do": "key", "key": "Delete", "id": 1}, {"do": "key", "key": "Shift+Delete", "id": 1},
            {"do": "key", "key": "Ctrl+X", "id": 1}, {"do": "key", "key": "Ctrl+V", "id": 1},
            {"do": "key", "key": "Enter"}, {"do": "press", "id": 6}, {"do": "press", "id": 9},
            {"do": "press", "id": 10}, {"do": "key", "key": "Enter", "id": 9}, {"do": "double", "id": 1},
            {"do": "menu", "id": 1}, {"do": "set", "id": 11, "text": "renamed"}]
    view.menus = {20: other}
    # Nothing of the home selected: each goes to the gate as before (a card the person answers no to, or done).
    explorer.selected = [other]
    assert [status(a) for a in acts if status(a) == "refused"] == []
    cards = list(explorer.cards)
    # The home among the selected items, in sight or scrolled out of it, or a view that does not answer: refused.
    for selected, beyond in (([other, mine], []), ([other], [home.name]), ([view.nodes[7]], []), (None, [])):
        explorer.selected, explorer.beyond = selected, beyond
        view.done.clear()
        explorer.cards.clear()
        for action in acts:
            result = hand.act(action)
            assert result["status"] == "refused", (action, result["line"])
        # With the program not in front there is no focus to read: its window's selection still holds the key.
        view.front = None
        assert status({"do": "key", "key": "Delete"}) == "refused"
        view.front = other
        # Selecting another item, unfolding one, and the keys that leave still go: the way out of the selection.
        assert status({"do": "select", "id": 1}) == "ok" and status({"do": "key", "key": "Escape"}) == "ok"
        assert view.done == ["select 1", "key Escape"] and explorer.cards == []
    assert "could not be read" in hand.act(acts[0])["line"]
    # The card for the Recycle Bin names what is selected.
    assert next(card for card in cards if card["kind"] == "recycle")["files"] == [folder.name]
    explorer.selected, explorer.beyond = [other], []
    # A menu opened on the home's item: none of its items is pressed, by a press or by Enter.
    view.menus = {20: mine}
    assert all(status(a) == "refused" for a in ({"do": "press", "id": 9}, {"do": "press", "id": 10},
                                                {"do": "key", "key": "Enter", "id": 9}))
    view.menus = {}
    # The navigation pane's item for the home, in the folder shown or above it: never opened, unfolded or selected.
    for place in (folder.parent, folder):
        explorer.shown[7] = str(place)
        assert all(status({"do": do, "id": 7}) == "refused" for do in ("press", "expand", "select", "menu")), place


@pytest.mark.skipif(sys.platform != "win32", reason="the app works in other programs on Windows only")
def test_a_dialogs_file_name_box_is_found_by_its_control_id_in_any_language(laid_out, explorer):
    _, folder, _ = laid_out
    hand, view = explorer.hand, explorer.hand.view
    combo = view.new("combobox", "Dateiname:", 8, auto="1148")
    boxes = {"the item dialog's edit": view.new("textbox", "Dateiname:", 8, auto="1001"),
             "the edit of combo box 1148": view.new("textbox", "", 8, parent=combo)}
    for what, box in boxes.items():
        view.nodes = {3: box, 4: view.new("button", "Speichern", 8),
                      5: view.new("textbox", "File name:", 8, auto="44")}
        explorer.held.update({id(box): "notes.txt", id(view.nodes[5]): "other.txt"})
        assert hand._dialog_file(8) == str(folder / "notes.txt"), what
