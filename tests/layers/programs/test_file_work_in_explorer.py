"""File work in File Explorer and the Save dialog (mibo/desk/hands.py, gate.py, outside.py, view.py, system/win32.py):
cards name files by their paths, a rename keeps an extension the view hides and is proven on disk, a paste names the
clipboard's files, a save asks once, a ribbon tab and a dialog's file name are free, a Send to item that writes a file
is asked as one, a drag of a file is asked with its path and checked on disk, and a tick box whose menu closed with it is
reported as pressed. Stand-ins for the windows, real files in a temporary folder."""
from __future__ import annotations

import os
import struct
import sys
from types import SimpleNamespace

import pytest

if sys.platform != "win32":
    pytest.skip("the app operates other programs on Windows only", allow_module_level=True)

from mibo import guards
from mibo.desk import gate, grants, hands, names, operate, outside, view
from mibo.safety.crossing import mark_from_web
from mibo.system import uia, win32

EXPLORER, DIALOG = 7, 8
TYPES = {".txt", ".log", ".png"}


def node(role: str, name: str, top: int = EXPLORER, *, cls: str = "", parent=None, auto: str = "", hwnd: int = 0,
         patterns=("invoke",), cells=()) -> uia.Node:
    return uia.Node(role=role, name=name, cls=cls, parent=parent, top=top, patterns=patterns, enabled=True, cells=cells,
                    auto=auto, el=None, secret=False, rect=(0, 0, 9, 9), readonly=False, hwnd=hwnd)


class Shell:
    """A stand-in for desk/view.View on File Explorer (7) and a Save dialog (8): the shell's own ways with the files
    of `folder`, as the runners showed them (run 53081186875): a name set on an item while extensions are hidden keeps
    the hidden one."""
    hwnd, serial, unnamed, words, placed, pids = EXPLORER, 1, [], {}, {}, {4242}

    def __init__(self, folder, nodes: dict, windows: list[int]):
        self.folder, self.nodes, self.windows, self.menus, self.seen = folder, nodes, windows, {}, (EXPLORER,)
        self.front, self.done, self.values = None, [], {}

    def describe(self, i: int) -> str:
        return f"[{i}] {self.nodes[i].role}"

    def live(self, i: int) -> int:
        return i

    def node(self, i: int):
        return self.nodes[i]

    def texts(self, top: int) -> str:
        return ""

    def look(self) -> str:
        return "[state]\n[/state]"

    def moved(self) -> bool:
        return False

    def forward(self) -> None:
        pass

    def focused(self):
        return self.front

    def _point(self, n) -> tuple[int, int]:
        return 100, 200

    def set_value(self, i: int, text: str, append: bool = False) -> str:
        self.done.append(("set", i, text))
        n = self.nodes[i]
        if n.role in outside.ITEMS:
            old = next(p for p in os.listdir(self.folder) if os.path.splitext(p)[0] == n.name or p == n.name)
            ext = os.path.splitext(old)[1] if os.path.splitext(old)[0] == n.name else ""
            os.rename(self.folder / old, self.folder / (text + ext))
        else:
            self.values[i] = text
        return f"[ok] set [{i}]"

    def key(self, keys: str, ident=None) -> str:
        self.done.append(("key", keys))
        if keys.lower() == "ctrl+s":
            self.windows.append(DIALOG)
        return f"[ok] key {keys}"

    def invoke(self, i: int) -> str:
        self.done.append(("press", i))
        return f"[ok] press [{i}]"

    def drag(self, i: int, to, onto: str) -> str:
        self.done.append(("drag", i, to()))
        os.rename(self.folder / "a.txt", self.folder / "Dest" / "a.txt")
        return f"[ok] drag [{i}] onto {onto}"


@pytest.fixture
def shell(tmp_path, monkeypatch):
    """Hands on the stand-in, whose folder holds the files a test writes there; extensions are hidden, `answers` are
    the person's to each card and `selected` the items the view has selected."""
    folder = tmp_path / "files"
    folder.mkdir()
    windows = [EXPLORER]
    state = SimpleNamespace(cards=[], answers=[], folder=folder, windows=windows, selected=set(), chosen=[])
    classes = {EXPLORER: "CabinetWClass", DIALOG: "#32770"}
    monkeypatch.setattr(win32, "title_of", lambda hwnd: "files")
    monkeypatch.setattr(win32, "class_of", lambda hwnd: classes.get(hwnd, ""))
    monkeypatch.setattr(win32, "explorer_folders", lambda hwnd: [str(folder)] if hwnd == EXPLORER else [])
    monkeypatch.setattr(win32, "explorer_selected", lambda hwnd: list(state.chosen))
    monkeypatch.setattr(win32, "band_path", lambda hwnd: str(folder) if hwnd == DIALOG else "")
    monkeypatch.setattr(win32, "folder_type", lambda: "File folder")
    monkeypatch.setattr(win32, "extensions_hidden", lambda: True)
    monkeypatch.setattr(win32, "known_type", lambda ext: ext.lower() in TYPES)
    monkeypatch.setattr(win32, "top_windows", lambda: list(windows))
    monkeypatch.setattr(win32, "shown", lambda hwnd: hwnd in windows)
    monkeypatch.setattr(win32, "pid_of", lambda hwnd: 4242)
    monkeypatch.setattr(win32, "exe_of", lambda pid: r"C:\Windows\explorer.exe")
    monkeypatch.setattr(win32, "elevated", lambda pid: False)
    monkeypatch.setattr(win32, "own_tree", set)
    monkeypatch.setattr(win32, "multiline", lambda hwnd: False)
    monkeypatch.setattr(grants, "program_pid", lambda hwnd: 4242)
    monkeypatch.setattr(names, "start_name", lambda exe: "")
    monkeypatch.setattr(names, "start_names", lambda exe: ())
    monkeypatch.setattr(outside, "PROOF_S", 0.3)

    def capture(hwnd):
        raise OSError("no window in a test")
    monkeypatch.setattr(win32, "capture", capture)
    hand = hands.Hands(tmp_path / "home" / "runtime" / "desktop", lang="en",
                       ask=lambda card: state.cards.append(card) or {"yes": state.answers.pop(0)})
    monkeypatch.setattr(hand.modes, "mode", lambda: "auto")
    hand.program = {"name": "File Explorer", "exe": r"C:\Windows\explorer.exe", "kind": "other"}
    hand.task = "Tidy the files"
    monkeypatch.setattr(hand, "_said", lambda n: hand.view.values.get(
        next((i for i, m in hand.view.nodes.items() if m is n), 0), "") if n is not None else "")
    monkeypatch.setattr(hand, "_selected", lambda n: n.name in state.selected)
    monkeypatch.setattr(hand, "_selected_in", lambda box: [], raising=False)
    state.hand = hand

    def view_of(nodes: dict) -> Shell:
        hand.view = Shell(folder, nodes, windows)
        return hand.view
    state.view_of = view_of
    return state


def items(*shown: str, top: int = EXPLORER) -> dict:
    box = node("list", "Items View", top, cls="UIItemsView")
    return {i: node("listitem", name, top, cls="UIItem", parent=box,
                    cells=(("Type", "File folder"),) if name == "Dest" else (("Type", "Text Document"),))
            for i, name in enumerate(shown, 1)}


# --- a rename, with the extension hidden as Windows hides it by default

@pytest.mark.parametrize(("asked", "made"), [("b.txt", "b.txt"), ("b", "b.txt"), ("b.v2", "b.v2.txt"),
                                             ("b.log", "b.log")])
def test_a_rename_makes_the_name_asked_and_the_line_says_what_the_disk_holds(shell, asked, made):
    (shell.folder / "a.txt").write_text("a", encoding="utf-8")
    view = shell.view_of(items("a"))
    shell.answers.append(True)
    done = shell.hand.act({"do": "set", "id": 1, "text": asked})
    assert sorted(os.listdir(shell.folder)) == [made], done["line"]
    old = str(shell.folder / "a.txt")
    (card,) = shell.cards
    assert card["files"] == [old] and card["why"].startswith(f'renames "a.txt" to "{made}" in {shell.folder}')
    assert done["status"] == "ok" and done["proved"] and "looked on disk" in done["line"] and "now shows as" in done["line"]
    # A type the person named that the view would bury under the hidden one is renamed on disk, not typed.
    assert [d for d in view.done if d[0] == "set"] == ([] if made == "b.log" else [("set", 1, made[:-4])])


def test_a_rename_the_disk_does_not_show_is_not_said_to_be_done(shell, monkeypatch):
    (shell.folder / "a.txt").write_text("a", encoding="utf-8")
    view = shell.view_of(items("a"))
    monkeypatch.setattr(view, "set_value", lambda i, text, append=False: "[ok] set")
    shell.answers.append(True)
    done = shell.hand.act({"do": "set", "id": 1, "text": "b.txt"})
    assert "is not there" in done["line"] and "look before saying" in done["line"] and not done["proved"]


def test_renaming_keeps_or_types_the_extension_by_what_the_view_shows(tmp_path, monkeypatch):
    monkeypatch.setattr(win32, "extensions_hidden", lambda: True)
    monkeypatch.setattr(win32, "known_type", lambda ext: ext.lower() in TYPES)
    (tmp_path / "a.txt").write_text("a", encoding="utf-8")
    (tmp_path / "New folder").mkdir()
    a, folder = str(tmp_path / "a.txt"), str(tmp_path / "New folder")
    renaming = hands.Hands._renaming
    assert renaming("a", [a], "b.txt") == ("b", str(tmp_path / "b.txt"), False)
    # Shown whole, the extension is the person's to type.
    assert renaming("a.txt", [a], "b") == ("b", str(tmp_path / "b"), False)
    assert renaming("", [a], "b.png") == ("b.png", str(tmp_path / "b.png"), True)
    assert renaming("New folder", [folder], "Reports.txt") == ("Reports.txt", str(tmp_path / "Reports.txt"), False)
    # No one file known: typed as asked, nothing to prove.
    assert renaming("a", ["a"], "b.txt") == ("b.txt", "", False)
    assert renaming("a", [a, folder], "b.txt") == ("b.txt", "", False)


def test_enter_in_a_name_box_is_asked_with_both_names_and_free_when_the_name_stays(shell, monkeypatch):
    (shell.folder / "New folder").mkdir()
    nodes = items("New folder")
    nodes[2] = node("textbox", "Name", cls="", parent=nodes[1], hwnd=55)
    view = shell.view_of(nodes)
    monkeypatch.setattr(win32, "edit_replace", lambda hwnd, text, whole=True, end=False: view.values.update({2: text}))
    view.front = nodes[2]
    view.values[2] = "New folder"
    assert shell.hand.act({"do": "key", "key": "Enter"})["status"] == "ok" and shell.cards == []
    view.values[2] = "Reports"

    def renamed(keys: str, ident=None) -> str:
        os.rename(shell.folder / "New folder", shell.folder / view.values[2])
        return "[ok] key Enter"
    monkeypatch.setattr(view, "key", renamed)
    shell.answers.append(True)
    done = shell.hand.act({"do": "key", "key": "Enter"})
    old, new = str(shell.folder / "New folder"), str(shell.folder / "Reports")
    assert [(c["kind"], c["files"]) for c in shell.cards] == [("file", [old])]
    assert shell.cards[0]["why"].startswith(f'Enter renames "New folder" to "Reports" in {shell.folder}')
    assert "now shows as" in done["line"] and os.path.isdir(new)


# --- which file a card names

def test_two_files_that_show_as_one_name_are_each_named_whole(shell):
    for name in ("report.txt", "report.log"):
        (shell.folder / name).write_text(name, encoding="utf-8")
    shell.view_of(items("report", "report"))
    log = str(shell.folder / "report.log")
    assert sorted(shell.hand.folders.placed(EXPLORER, shell.hand.view.nodes[1])) == sorted(
        [str(shell.folder / "report.txt"), log])
    # Delete goes on the selection, which the shell names by its paths.
    shell.selected, shell.chosen = {"report"}, [log]
    shell.hand.view.front = shell.hand.view.nodes[2]
    shell.answers.append(False)
    assert shell.hand.act({"do": "key", "key": "Delete"})["status"] == "declined"
    assert [(c["kind"], c["files"]) for c in shell.cards] == [("recycle", [log])]


def test_a_paste_names_the_clipboards_files_and_checks_they_arrived(shell, tmp_path, monkeypatch):
    source = tmp_path / "elsewhere"
    source.mkdir()
    (source / "c.txt").write_text("new", encoding="utf-8")
    (shell.folder / "c.txt").write_text("old", encoding="utf-8")
    (shell.folder / "d.txt").write_text("d", encoding="utf-8")
    view = shell.view_of(items("c", "d"))
    view.front = view.nodes[2]
    shell.selected = {"d"}
    monkeypatch.setattr(win32, "clipboard_files", lambda: ([str(source / "c.txt")], "copy"))
    shell.answers.append(True)
    done = shell.hand.act({"do": "key", "key": "Ctrl+V"})
    (card,) = shell.cards
    assert card["files"] == [str(source / "c.txt")]
    assert card["why"].startswith('Ctrl+V copies 1 file(s) into "files"; 1 of the same name are there already, and '
                                  'Windows asks whether to replace them')
    assert "looked on disk: 1 of 1 are in" in done["line"] and done["proved"]
    # Ctrl+C is free, and its line says what the clipboard holds.
    monkeypatch.setattr(win32, "clipboard_files", lambda: ([str(shell.folder / "d.txt")], "move"))
    copied = shell.hand.act({"do": "key", "key": "Ctrl+X"})
    assert "the clipboard holds 1 file(s) to move" in copied["line"] and len(shell.cards) == 1


def test_the_clipboard_is_read_as_the_shell_puts_files_there(tmp_path):
    """CF_HDROP (a DROPFILES and its list of names) and Preferred DropEffect, as Explorer's Ctrl+X leaves them; the
    person's clipboard is put back after."""
    files = [str(tmp_path / "a.txt"), str(tmp_path / "ü b.log")]
    listed = ("\0".join(files) + "\0\0").encode("utf-16-le")
    drop = struct.pack("<IiiII", 20, 0, 0, 0, 1) + listed
    effect = win32.user32.RegisterClipboardFormatW("Preferred DropEffect")
    kept = win32.clipboard_save()
    try:
        win32.clipboard_put([(win32.CF_HDROP, drop), (effect, struct.pack("<I", 2))])
        assert win32.clipboard_files() == (files, "move")
        win32.clipboard_put([(win32.CF_HDROP, drop)])
        assert win32.clipboard_files() == (files, "copy")
        win32.clipboard_put(win32.clipboard_text("words"))
        assert win32.clipboard_files() == ([], "")
    finally:
        win32.clipboard_put(kept)


# --- a save asks once

def test_a_new_document_saved_through_its_dialog_is_asked_once(shell):
    doc = node("document", "Text editor", hwnd=40)
    combo = node("combobox", "File name:", DIALOG, auto="FileNameControlHost")
    nodes = {1: doc, 2: node("textbox", "File name:", DIALOG, parent=combo, auto="1001", hwnd=41),
             3: node("button", "Save", DIALOG, auto="1", hwnd=42),
             4: node("combobox", "Save as type:", DIALOG, auto="FileTypeControlHost", patterns=("expand",))}
    view = shell.view_of(nodes)
    shell.hand.program = {"name": "Notepad", "exe": r"C:\Windows\notepad.exe", "kind": "other"}
    view.front = doc
    shell.answers.append(True)
    assert shell.hand.act({"do": "key", "key": "Ctrl+S"})["status"] == "ok"
    assert shell.hand.act({"do": "set", "id": 2, "text": "note.txt"})["status"] == "ok"
    assert shell.hand.act({"do": "press", "id": 3})["status"] == "ok"
    assert [c["kind"] for c in shell.cards] == ["file"] and view.done[-1] == ("press", 3)
    # The next save through a dialog is asked at its button, with the file it writes; one that is there, as replaced.
    shell.answers += [False, False]
    assert shell.hand.act({"do": "press", "id": 3})["status"] == "declined"
    assert "no file is there by that name yet" in shell.cards[-1]["why"]
    (shell.folder / "note.txt").write_text("", encoding="utf-8")
    shell.hand.saving = (set(), 0)
    assert shell.hand.act({"do": "press", "id": 3})["status"] == "declined"
    assert "replaces an existing file" in shell.cards[-1]["why"]
    assert shell.cards[-1]["files"] == [str(shell.folder / "note.txt")]


def test_what_is_free_by_the_structure_of_a_file_dialog_a_ribbon_and_a_file_view(monkeypatch):
    monkeypatch.setattr(gate, "_common_dialog", lambda hwnd: hwnd == DIALOG)
    monkeypatch.setattr(gate, "_parent_class", lambda hwnd: "DirectUIHWND" if hwnd == 55 else "")
    combo = node("combobox", "Dateiname:", DIALOG, auto="FileNameControlHost")
    kinds = {
        "the file name": gate.set_text(node("textbox", "Dateiname:", DIALOG, parent=combo, auto="1001"), False)[0],
        "the classic file name": gate.set_text(node("combobox", "文件名:", DIALOG, auto="1148"), False)[0],
        "the file type": gate.press(node("combobox", "Dateityp:", DIALOG, auto="FileTypeControlHost",
                                         patterns=("expand",)), False, None, "select")[0],
        "a ribbon tab": gate.press(node("tab", "Ansicht", parent=node("tablist", "Ribbon tabs")), True)[0],
        "a new folder": gate.key("Ctrl+Shift+N", items("a")[1], "files", True)[0],
    }
    assert kinds == dict.fromkeys(kinds, ""), kinds
    asked = {
        "another field of the dialog": gate.set_text(node("textbox", "Kennwort", DIALOG, auto="1001"), False)[0],
        "a field of a dialog of another kind": gate.set_text(node("textbox", "Name", 9, auto="1001"), False)[0],
        "a tab that also unfolds": gate.press(node("tab", "Mehr", parent=node("tablist", "Tabs"),
                                                   patterns=("invoke", "expand")), True)[0],
        "a name box over a file view": gate.key("Enter", node("textbox", "", hwnd=55), "files", True)[0],
        "a name box in a file view": gate.key("Enter", node("textbox", "", parent=items("a")[1]), "files", True)[0],
        "Ctrl+S": gate.key("Ctrl+S", node("document", "Text"), "Untitled - Notepad", True)[0],
    }
    assert asked == {"another field of the dialog": "press", "a field of a dialog of another kind": "press",
                     "a tab that also unfolds": "press", "a name box over a file view": "file",
                     "a name box in a file view": "file", "Ctrl+S": "file"}, asked


def test_a_send_to_item_that_writes_a_file_is_asked_as_a_file_change(shell, tmp_path, monkeypatch):
    sendto = tmp_path / "SendTo"
    sendto.mkdir()
    for entry in ("Compressed (zipped) folder.ZFSendToTarget", "Mail recipient.MAPIMail", "Notepad.lnk"):
        (sendto / entry).write_bytes(b"")
    monkeypatch.setattr(win32, "shell_path", lambda text: str(sendto) if text == "shell:sendto" else "")
    monkeypatch.setattr(win32, "display_name", lambda path: os.path.splitext(os.path.basename(path))[0])
    monkeypatch.setattr(win32, "new_types", lambda: (".txt",))
    monkeypatch.setattr(win32, "type_name", lambda ext: {".txt": "Text Document"}[ext])
    folders = shell.hand.folders
    assert [folders.menu_kind(name) for name in ("Compressed (zipped)  folder", "Mail recipient", "Notepad",
                                                 "Text Document")] == ["file", "send", "", "file"]
    (shell.folder / "a.txt").write_text("a", encoding="utf-8")
    nodes = items("a")
    nodes[2] = node("menuitem", "Compressed (zipped) folder", 20)
    view = shell.view_of(nodes)
    view.menus = {20: nodes[1]}
    assert shell.hand._press_kind(nodes[2], "invoke")[0] == "file"
    nodes[3] = node("menuitem", "Notepad", 20)
    assert shell.hand._press_kind(nodes[3], "invoke")[0] == "open"


def test_the_shells_own_names_of_files_and_types_are_read(tmp_path):
    (tmp_path / "a.txt").write_text("a", encoding="utf-8")
    assert win32.display_name(str(tmp_path / "a.txt")) in ("a", "a.txt")
    assert win32.type_name(".txt") and win32.known_type(".txt") and not win32.known_type(".zz-none")
    assert win32.new_types() and all(ext.startswith(".") for ext in win32.new_types())


# --- drag and drop

def test_a_file_dragged_onto_a_folder_is_asked_with_its_path_and_found_there(shell):
    (shell.folder / "a.txt").write_text("a", encoding="utf-8")
    (shell.folder / "Dest").mkdir()
    view = shell.view_of(items("a", "Dest"))
    shell.answers.append(True)
    done = shell.hand.act({"do": "drag", "id": 1, "to": "Dest"})
    (card,) = shell.cards
    assert (card["kind"], card["files"]) == ("file", [str(shell.folder / "a.txt")])
    assert card["why"].startswith(f'dragging "a.txt" onto "Dest" in {shell.folder}') and view.done == [("drag", 1, (100, 200))]
    assert f"looked on disk: 1 of 1 are in {shell.folder / 'Dest'}" in done["line"] and done["proved"]
    assert (shell.folder / "Dest" / "a.txt").exists()


def test_a_file_dropped_on_a_program_or_a_script_is_asked_as_starting_it(shell):
    # Run 53192425654: a.txt dropped on run.bat in File Explorer started the script.
    for name, text in (("a.txt", "a"), ("run.bat", "@echo off")):
        (shell.folder / name).write_text(text, encoding="utf-8")
    nodes = items("a", "run")
    nodes[2] = node("listitem", "run", cls="UIItem", parent=nodes[1].parent, cells=(("Type", "Windows Batch File"),))
    view = shell.view_of(nodes)
    shell.answers.append(False)
    assert shell.hand.act({"do": "drag", "id": 1, "to": "run"})["status"] == "declined"
    (card,) = shell.cards
    assert card["kind"] == "open" and card["files"] == [str(shell.folder / "a.txt"), str(shell.folder / "run.bat")]
    assert "starts it with the file" in card["why"] and view.done == []


@pytest.mark.parametrize("which", [guards.FULL, guards.LEAN])
def test_a_file_from_the_web_in_a_view_of_no_folder_is_told_by_the_path_the_shell_gives(shell, which, monkeypatch):
    """Home and search results show files of many folders: the rule for what came from the web holds there too, for an open
    and for a drop on a program."""
    monkeypatch.setattr(guards, "now", lambda workspace=None: which)
    downloads = shell.folder.parent / "Downloads"
    downloads.mkdir()
    (downloads / "setup_tool.exe").write_bytes(b"MZ")
    mark_from_web(str(downloads / "setup_tool.exe"), "example.org")
    monkeypatch.setattr(win32, "explorer_folders", lambda hwnd: ["::{F874310E-B6B7-47DC-BC84-B9E6B38F5903}"])
    shell.chosen.append(str(downloads / "setup_tool.exe"))
    view = shell.view_of(items("setup_tool"))
    for act in ({"do": "press", "id": 1}, {"do": "drag", "id": 1, "to": "Dest"}):
        if act["do"] == "drag":
            view.nodes[2] = node("button", "Dest", 30)
            monkeypatch.setattr(shell.hand, "_drop", lambda to: (view, view.nodes[2], shell.hand.program))
        if which == guards.FULL:
            done = shell.hand.act(act)
            assert done["status"] == "refused" and "came from the web" in done["line"] and view.done == []
            continue
        shell.answers.append(False)
        assert shell.hand.act(act)["status"] == "declined" and view.done == []
        assert (shell.cards[-1]["kind"], shell.cards[-1]["files"]) == ("open", [str(downloads / "setup_tool.exe")])
    assert shell.cards == [] if which == guards.FULL else len(shell.cards) == 2


def test_the_drop_point_is_read_once_the_dragging_window_is_in_front(monkeypatch):
    order, moves = [], []
    looking = object.__new__(view.View)
    looking.live, looking.node, looking.clear = (lambda i: i), (lambda i: "a"), (lambda x, y: None)
    looking.forward, looking._point = (lambda: order.append("forward")), (lambda n: (10, 20))
    looking.act = lambda op, ident, body, wait=0: body()
    monkeypatch.setattr(win32, "drag", moves.append)
    looking.drag(1, lambda: order.append("target") or (50, 60), 'folder "Dest"')
    assert order == ["forward", "target"] and moves[0][-1] == (50, 60)


def test_a_drop_on_a_program_only_looked_at_is_refused(shell, monkeypatch):
    (shell.folder / "a.txt").write_text("a", encoding="utf-8")
    nodes = items("a")
    nodes[2] = node("document", "Upload a file", 30)
    view = shell.view_of(nodes)
    edge = {"name": "Microsoft Edge", "exe": r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", "pid": 77}
    monkeypatch.setattr(shell.hand, "_drop", lambda to: (view, nodes[2], edge))
    done = shell.hand.act({"do": "drag", "id": 1, "to": "Upload a file"})
    assert done["status"] == "refused" and "takes no drop" in done["line"]
    assert shell.cards == [] and view.done == []


def test_a_name_with_a_folder_in_it_is_never_renamed_on_disk(tmp_path, monkeypatch):
    monkeypatch.setattr(win32, "known_type", lambda ext: ext.lower() in TYPES)
    (tmp_path / "a.txt").write_text("a", encoding="utf-8")
    for text in (r"..\b.log", "../b.log", r"C:\b.log"):
        assert hands.Hands._renaming("a", [str(tmp_path / "a.txt")], text) == (text, "", False)


@pytest.mark.parametrize("second", ["explorer.exe", "SystemSettings.exe"])
def test_a_file_dragged_into_another_window_of_the_task_is_held_to_that_windows_program(shell, second, monkeypatch):
    """A second File Explorer window of the task takes the drop as a file moved, found on disk there; a Settings window
    in the task is looked at only, so it takes none."""
    other = shell.folder.parent / "other"
    (other / "Dest").mkdir(parents=True)
    (shell.folder / "a.txt").write_text("a", encoding="utf-8")
    exe = r"C:\Windows\explorer.exe" if second == "explorer.exe" else r"C:\Windows\ImmersiveControlPanel\SystemSettings.exe"
    monkeypatch.setattr(win32, "class_of", lambda hwnd: {EXPLORER: "CabinetWClass", 9: "CabinetWClass"}.get(hwnd, ""))
    monkeypatch.setattr(win32, "explorer_folders", lambda hwnd: {EXPLORER: [str(shell.folder)], 9: [str(other)]}.get(hwnd, []))
    monkeypatch.setattr(win32, "alive", lambda hwnd: True)
    monkeypatch.setattr(grants, "identify", lambda pid: {"exe": exe if pid == 9 else r"C:\Windows\explorer.exe",
                                                         "name": "File Explorer", "pid": pid, "package": ""})
    monkeypatch.setattr(grants, "program_pid", lambda hwnd: hwnd)
    view = shell.view_of(items("a"))
    target = Shell(other, items("Dest", top=9), shell.windows)
    target.hwnd = 9
    monkeypatch.setattr(hands, "View", lambda hwnd, pid, **k: target)
    view.drag = lambda i, to, onto: (view.done.append(("drag", i, to())), os.rename(
        shell.folder / "a.txt", other / "Dest" / "a.txt"), f"[ok] drag [{i}] onto {onto}")[-1]
    hand = shell.hand
    hand.parts = [{"name": "File Explorer", "key": "explorer", "hwnd": h, "title": t} for h, t in ((EXPLORER, "files"), (9, "other"))]
    hand.in_use = EXPLORER
    shell.answers.append(True)
    done = hand.act({"do": "drag", "id": 1, "to": "Dest"})
    if second != "explorer.exe":
        assert done["status"] == "refused" and "takes no drop" in done["line"] and shell.cards == [] and view.done == []
        return
    (card,) = shell.cards
    assert (card["kind"], card["files"]) == ("file", [str(shell.folder / "a.txt")])
    assert card["why"].startswith(f'dragging "a.txt" onto "Dest" in {other}'), card["why"]
    assert f"looked on disk: 1 of 1 are in {other / 'Dest'}" in done["line"] and done["proved"]


def test_a_check_on_disk_that_finds_only_some_does_not_prove_the_rest():
    assert "look before saying" in outside.on_disk(lambda: ["x"], 2, "are in d")
    assert "look before saying" not in outside.on_disk(lambda: ["x", "y"], 2, "are in d")


def test_a_save_whose_folder_is_not_read_is_asked_at_its_button(shell, monkeypatch):
    monkeypatch.setattr(win32, "band_path", lambda hwnd: "")
    doc = node("document", "Text editor", hwnd=40)
    combo = node("combobox", "File name:", DIALOG, auto="FileNameControlHost")
    view = shell.view_of({1: doc, 2: node("textbox", "File name:", DIALOG, parent=combo, auto="1001", hwnd=41),
                          3: node("button", "Save", DIALOG, auto="1", hwnd=42)})
    shell.hand.program = {"name": "Notepad", "exe": r"C:\Windows\notepad.exe", "kind": "other"}
    view.front = doc
    shell.answers += [True, False]
    shell.hand.act({"do": "key", "key": "Ctrl+S"})
    shell.hand.act({"do": "set", "id": 2, "text": "note.txt"})
    assert shell.hand.act({"do": "press", "id": 3})["status"] == "declined"
    assert [c["kind"] for c in shell.cards] == ["file", "file"] and "(note.txt)" in shell.cards[-1]["why"]


def test_a_drag_in_acts_steps_goes_by_refs():
    assert hands.as_actions([{"do": "drag", "ref": 4, "to": 9}]) == ([{"do": "drag", "id": 4, "to": 9}], "")
    for step in ({"do": "drag", "ref": 4, "to_x": 3, "to_y": 5}, {"do": "drag", "x": 1, "y": 2, "to": 9}):
        actions, refused = hands.as_actions([step])
        assert actions == [] and "nothing was dragged" in refused
    assert '"do": "drag"' in operate.RULES and "Alt+D" in operate.RULES and '"name": "a", "text": "b.txt"' in operate.RULES


# --- a tick box whose menu closed with it

class Gone(Exception):
    pass


Gone.__name__ = "ElementNotAvailableException"


def test_a_tick_box_whose_menu_closed_after_the_press_is_reported_as_pressed_once():
    flipped = []

    class Box:
        def GetCurrentPropertyValue(self, prop):
            if flipped:
                raise Gone("The target element corresponds to UI that is no longer available")
            return "Off"

        def GetCurrentPattern(self, pattern):
            return SimpleNamespace(Toggle=lambda: flipped.append(1))
    looking = object.__new__(view.View)
    assert looking._flip(SimpleNamespace(el=Box())) == "gone" and flipped == [1]
    assert view.gone(SimpleNamespace(hresult=view.GONE_HRESULT)) and view.gone(Gone()) and not view.gone(RuntimeError("the call failed"))
    assert "pressed once" in view.CLOSED and "look again" in view.CLOSED
