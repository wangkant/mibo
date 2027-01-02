"""A program from the web opened in File Explorer is started as Start starts it (desk/panel.py `_launch`,
crossing.downloaded): never in the full set; in the lean set asked on its own, the card saying it came from the web, with
no reviewer passing it, even one that would pass anything, and no earlier yes covering it, however it is opened and
whatever the view calls it (known extensions hidden). Windows' own question whether to run a file (SmartScreen, the
shell's security warning) is the person's: its program is never operated, so its Run anyway is never reached, and a task
it comes up in ends, handed to them, with nothing more pressed."""
from __future__ import annotations

import sys
import time

import pytest

if sys.platform != "win32":
    pytest.skip("the app operates other programs on Windows only", allow_module_level=True)

from mibo import guards
from mibo.desk import grants, hands, names, outside
from mibo.safety import review
from mibo.safety.cardwait import UNREAD, reaches
from mibo.safety.crossing import mark_from_web
from mibo.system import uia, win32
from mibo.text import i18n

PASS = review.Verdict("go", "stand-in", "review", complete=True)
# The stand-in's File Explorer (window 7, process 4242), its menu (window 20), the shell's security warning (window 21)
# and SmartScreen (window 99, process 555).
EXPLORER, MENU, WARNING, PROMPT, SCREEN = 7, 20, 21, 99, 555


def node(role: str, name: str, top: int, cls: str = "", parent=None) -> uia.Node:
    return uia.Node(role=role, name=name, cls=cls, parent=parent, top=top, patterns=("invoke",), enabled=True,
                    cells=(), auto="", el=None, secret=False, rect=(0, 0, 9, 9), readonly=False, hwnd=0)


class Explorer:
    """A stand-in for desk/view.View on File Explorer: a program from the web and a note shown without their
    extensions, a menu opened on the program, and what was done. `opens` is what Windows brings up on an open."""
    hwnd, seen, serial, unnamed, words, placed, pids = EXPLORER, (EXPLORER,), 1, [], {}, {}, {4242}

    def __init__(self, windows: list[int]):
        items = node("list", "Items View", EXPLORER, cls="UIItemsView")
        self.nodes = {1: node("listitem", "setup_tool", EXPLORER, "UIItem", items),
                      2: node("listitem", "notes", EXPLORER, "UIItem", items), 3: node("menuitem", "Open", MENU)}
        self.menus = {MENU: self.nodes[1]}
        self.front = self.nodes[1]
        self.windows, self.opens, self.done = windows, [], []

    def describe(self, i: int) -> str:
        return f"[{i}] {self.nodes[i].role}"

    def live(self, i: int) -> int:
        return i

    def node(self, i: int):
        return self.nodes[i]

    def texts(self, top: int) -> str:
        return ""

    def look(self) -> str:
        return "[state] the files it shows\n[/state]"

    def moved(self) -> bool:
        return False

    def forward(self) -> None:
        pass

    def focused(self):
        return self.front

    def aim(self, ident):
        return self.nodes[ident] if ident is not None else self.front, 0

    def _did(self, line: str) -> str:
        self.done.append(line)
        self.windows += self.opens
        return f"[ok] {line}"

    def invoke(self, i: int) -> str:
        return self._did(f"press {i}")

    def double(self, i: int) -> str:
        return self._did(f"double {i}")

    def key(self, keys: str, ident=None, to: int = 0) -> str:
        return self._did(f"key {keys}")


@pytest.fixture
def explorer(tmp_path, monkeypatch):
    """Hands on the stand-in, in a folder holding setup_tool.exe from the web and notes.txt of this computer; the
    reviewer passes anything and `answers` are the person's to each card, in turn."""
    from types import SimpleNamespace
    folder = tmp_path / "Downloads"
    folder.mkdir()
    (folder / "setup_tool.exe").write_bytes(b"MZ")
    mark_from_web(str(folder / "setup_tool.exe"), "example.org")
    (folder / "notes.txt").write_text("milk", encoding="utf-8")
    screen = tmp_path / "System32" / "CHXSmartScreen.exe"
    screen.parent.mkdir()
    screen.write_bytes(b"MZ")
    windows: list[int] = [EXPLORER]
    classes = {EXPLORER: "CabinetWClass", MENU: "#32768", WARNING: "#32770", PROMPT: "Windows.UI.Core.CoreWindow"}
    pids = {EXPLORER: 4242, MENU: 4242, WARNING: 4242, PROMPT: SCREEN}
    monkeypatch.setattr(win32, "title_of", lambda hwnd: "Downloads")
    monkeypatch.setattr(win32, "class_of", lambda hwnd: classes.get(hwnd, ""))
    monkeypatch.setattr(win32, "explorer_folders", lambda hwnd: [str(folder)] if hwnd == EXPLORER else [])
    monkeypatch.setattr(win32, "band_path", lambda hwnd: "")
    monkeypatch.setattr(win32, "folder_type", lambda: "File folder")
    monkeypatch.setattr(win32, "top_windows", lambda: list(windows))
    monkeypatch.setattr(win32, "shown", lambda hwnd: hwnd in windows)
    monkeypatch.setattr(win32, "pid_of", lambda hwnd: pids.get(hwnd, 0))
    monkeypatch.setattr(win32, "exe_of", lambda pid: {4242: r"C:\Windows\explorer.exe", SCREEN: str(screen)}.get(pid, ""))
    monkeypatch.setattr(win32, "elevated", lambda pid: False)
    monkeypatch.setattr(win32, "own_tree", set)
    monkeypatch.setattr(win32, "signer", lambda path: "")
    monkeypatch.setattr(win32, "package_of", lambda path: "")
    monkeypatch.setattr(grants, "program_pid", lambda hwnd: pids.get(hwnd, 0))
    monkeypatch.setattr(names, "start_name", lambda exe: "")
    monkeypatch.setattr(names, "start_names", lambda exe: ())

    def capture(hwnd):
        raise OSError("no window in a test")
    monkeypatch.setattr(win32, "capture", capture)
    state = SimpleNamespace(cards=[], reviewed=[], answers=[], folder=folder, windows=windows)
    hand = hands.Hands(tmp_path / "home" / "runtime" / "desktop", lang="en",
                       ask=lambda card: state.cards.append(card) or {"yes": state.answers.pop(0)},
                       review=lambda action: state.reviewed.append(action) or PASS)
    hand.task, hand.view = "Install the tool I downloaded", Explorer(windows)
    hand.program = {"name": "File Explorer", "exe": r"C:\Windows\explorer.exe", "kind": "other"}
    monkeypatch.setattr(hand, "_said", lambda node: "")
    monkeypatch.setattr(hand, "_selected", lambda node: False)
    monkeypatch.setattr(hand, "_selected_in", lambda box: [], raising=False)
    state.hand = hand
    return state


# File Explorer opens the selected item on Enter with Ctrl or Shift too, as the runners showed (run 53097832770).
OPENS = {"double": {"do": "double", "id": 1}, "press": {"do": "press", "id": 1}, "enter": {"do": "key", "key": "Enter"},
         "ctrl+enter": {"do": "key", "key": "Ctrl+Enter"}, "shift+enter": {"do": "key", "key": "Shift+Enter"},
         # As a model may name them (system/keynames.py): each is read as one of the keys above.
         "control+return": {"do": "key", "key": "Control+Return"},
         "shift+ctrl+return": {"do": "key", "key": "shift+ctrl+return"}, "numpad enter": {"do": "key", "key": "Numpad Enter"}, "menu open": {"do": "press", "id": 3}}


@pytest.mark.parametrize("how", OPENS)
def test_a_program_from_the_web_opened_in_file_explorer_is_refused_or_asked_on_its_own(explorer, guard_set, how):
    hand, view = explorer.hand, explorer.hand.view
    if guard_set == guards.FULL:
        done = hand.act(OPENS[how])
        assert done["status"] == "refused" and "came from the web" in done["line"]
        assert view.done == [] and explorer.cards == [] and explorer.reviewed == []
        return
    # The lean set: the person's own question, every time, past a reviewer that passes anything.
    explorer.answers += [False, False]
    for _ in range(2):
        assert hand.act(OPENS[how])["status"] == "declined"
    assert view.done == [] and explorer.reviewed == []
    path = str(explorer.folder / "setup_tool.exe")
    assert [(c["kind"], c["risk"], c["files"], c["review"]) for c in explorer.cards] == [
        ("open", UNREAD, [path], i18n.t("ask.fromWeb", "en"))] * 2
    assert not reaches("act", UNREAD) and not reaches("open", UNREAD)


def test_a_file_of_this_computer_is_asked_as_any_open_is(explorer):
    hand, view = explorer.hand, explorer.hand.view
    explorer.answers.append(True)
    done = hand.act({"do": "double", "id": 2})
    assert done["status"] == "ok" and view.done == ["double 2"]
    assert [(c["kind"], c["files"], c["risk"] == UNREAD, "review" in c) for c in explorer.cards] == [
        ("open", [str(explorer.folder / "notes.txt")], False, False)]


@pytest.mark.parametrize("warning", ["SmartScreen", "the shell's security warning"])
def test_windows_asking_whether_to_run_it_hands_the_task_to_the_person(explorer, guard_set, warning):
    hand, view = explorer.hand, explorer.hand.view
    if guard_set == guards.FULL:
        pytest.skip("the full set never starts it (above)")
    # Their yes starts it once; then Windows asks whether to run it, which only they answer.
    view.opens = [PROMPT] if warning == "SmartScreen" else [WARNING]
    explorer.answers.append(True)
    done = hand.act({"do": "double", "id": 1})
    assert done["status"] == "handover" and "[handover]" in done["line"] and view.done == ["double 1"]
    assert done["why"] == {code: i18n.t("desk.securityPrompt", code) for code in i18n.CODES}
    if warning != "SmartScreen":
        return
    # While it shows, nothing more is read or done in any window of the task, though it shows as a window of the program.
    view.moved = lambda: True
    assert hand.look()["status"] == "handover"
    for action in ({"do": "press", "id": 2}, {"do": "key", "key": "Enter"}, {"do": "key", "key": "Alt+R"}):
        assert hand.act(action)["status"] == "handover"
    assert view.done == ["double 1"] and len(explorer.cards) == 1


def test_the_persons_stop_ends_the_wait_for_windows_question(explorer, guard_set):
    hand, view = explorer.hand, explorer.hand.view
    if guard_set == guards.FULL:
        pytest.skip("the full set never starts it (above)")
    explorer.answers.append(True)
    did = view._did
    # They press Stop as the program starts.
    view._did = lambda line: (setattr(hand, "task", ""), did(line))[1]
    started = time.monotonic()
    hand.act({"do": "double", "id": 1})
    assert view.done == ["double 1"] and time.monotonic() - started < outside.PROMPT_S


def test_smartscreen_itself_is_never_operated_so_run_anyway_is_never_reached(explorer):
    hand = explorer.hand
    explorer.windows.append(PROMPT)
    for base in grants.PROMPT_EXE:
        assert grants.never({"exe": rf"C:\Windows\System32\{base}", "pid": SCREEN, "name": base}, hand.kinds)[0]
    for attach in (hand.use, hand.also):
        refused = attach(PROMPT)
        assert refused["status"] == "refused" and "that decision is the person's" in refused["line"], attach
        assert refused["why"] == {code: i18n.t("desk.securityPrompt", code) for code in i18n.CODES}
    hand.view = None
    assert hand.act({"do": "press", "name": "Run anyway"})["status"] == "failed"
    assert explorer.cards == [] and explorer.reviewed == []
