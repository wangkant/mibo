"""What a press in another program is (mibo/desk/gate.py, hands.py, outside.py, mibo/see/act.py): free only by a
control's structure, and no name in any display language frees it or makes it a costly kind; a dialog's Cancel is
known by its control id; every other press goes to the reviewer, judged as an outward act with what its dialog
says, and is held as a send is once the turn read material."""
from __future__ import annotations

import asyncio
import json
import random
import sys
import time
from types import SimpleNamespace

import pytest

from mibo.desk import gate
from mibo.safety import acting, crossing, review
from mibo.see import cost

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="the app works in other programs on Windows only")
DIALOG = 8
# A save prompt as a German Windows words it.
SAVE = "Möchten Sie die Änderungen an Unbenannt speichern?"
PASS = json.dumps({"does": "press it", "costly": "", "kind_asked": True, "target_named": True, "text_given": True,
                   "nothing_added": True, "decision": "go", "reason": "stand-in"})


def control(role: str, name: str, *, parent=None, cls: str = "", patterns=("invoke",), auto: str = "",
            top: int = 7, hwnd: int = 0) -> SimpleNamespace:
    """A stand-in for one control of a program's window (7) or of a dialog it opened (8), as system/uia.py reads it;
    `hwnd` is its own window's handle, 0 for an element drawn inside another's."""
    return SimpleNamespace(role=role, name=name, parent=parent, cls=cls, patterns=list(patterns), top=top, auto=auto,
                           hwnd=hwnd)


def button(name: str, auto: str = "", *, top: int = DIALOG, hwnd: int = 31) -> SimpleNamespace:
    """A Win32 button of the dialog, with a window of its own and the control id `auto`."""
    return control("button", name, auto=auto, top=top, hwnd=hwnd)


def press(node, *, main: bool = True, do: str = "invoke", typed: bool = False, folder=None, option=False) -> str:
    return gate.press(node, main, folder, do, typed, option)[0]


@pytest.fixture
def dialogs(monkeypatch):
    """Window 8 is a Win32 dialog (class #32770); window 7, the program's own, is not."""
    monkeypatch.setattr(gate, "_common_dialog", lambda hwnd: hwnd == DIALOG)


# --- only structure frees a press

# Names the gate once let through by their words, and the same commands in other display languages.
ONCE_FREE = ["Cancel", "Close", "Back", "Browse...", "Help", "Search", "Copy", "Undo", "Select all", "Zoom in",
             "Options...", "取消", "关闭", "查找下一个", "复制(C)", "选项...", "Abbrechen", "Schließen", "Suchen",
             "Kopieren", "Optionen...", "キャンセル", "検索", "닫기", "Rechercher", "Copiar", ""]


@pytest.mark.parametrize("name", ONCE_FREE)
def test_no_name_frees_a_press(name):
    for role in ("button", "menuitem", "link", "listitem", "tab", "custom"):
        assert press(control(role, name)) == "press", (role, name)
    # In a window where the task typed into a one-line field, a button may send what was typed.
    assert press(control("button", name), typed=True) == "submit"
    assert acting.decide("auto", "press", "programs") == acting.decide("auto", "submit", "programs") == "review"


def test_a_press_is_free_only_by_what_its_structure_shows():
    files = control("list", "Items View", cls="UIItemsView")
    free = {
        "select": press(control("listitem", "Inbox", patterns=["select"]), do="select"),
        "select a tab": press(control("tab", "Allgemein", patterns=["select"]), do="select"),
        "expand": press(control("treeitem", "Folders", patterns=["expand"]), do="expand"),
        "collapse": press(control("combobox", "Font", patterns=["expand"]), do="collapse"),
        "a submenu": press(control("menuitem", "Datei", patterns=["expand"])),
        "a right-click menu": press(control("button", "Senden"), do="menu"),
        "a field takes the caret": press(control("textbox", "Message", patterns=["value"]), do="click"),
        "a folder in a file view": press(control("listitem", "Photos", parent=files), folder=True),
    }
    assert free == dict.fromkeys(free, ""), free
    reviewed = {
        "a tick box": press(control("checkbox", "Remember me", patterns=["toggle"]), do="toggle"),
        "a button that also unfolds": press(control("button", "Mehr", patterns=["invoke", "expand"])),
        "a split menu item's command": press(control("menuitem", "Datei", patterns=["invoke", "expand"])),
        "unfolding a control that runs a command": press(control("button", "Mehr", patterns=["invoke", "expand"]),
                                                         do="expand"),
        "a radio button": press(control("radio", "Groß", patterns=["select"]), do="select"),
        "a combo box": press(control("combobox", "Größe", patterns=["expand"]), do="select"),
        "an option": press(control("list", "Größe", patterns=[]), do="select", option=True),
        "a list item that runs a command": press(control("listitem", "Inbox", patterns=["select", "invoke"]),
                                                 do="select"),
        "a combo box's item": press(control("listitem", "Groß", patterns=["select"],
                                            parent=control("combobox", "Größe")), do="select"),
        "a menu command": press(control("menuitem", "Word wrap")),
        # A click on a document lands on what it shows at that point, which may be a page's own button.
        "a document": press(control("document", "Startseite", patterns=["text"]), do="click"),
        # A command of File Explorer's own bar, in any display language: what it does to the files is not read here.
        **{name: press(control("button", name)) for name in ("Umbenennen", "重命名", "Rename", "Delete", "删除")},
    }
    assert reviewed == dict.fromkeys(reviewed, "press"), reviewed


def test_whatever_a_control_is_called_a_press_goes_free_only_by_these_structures(dialogs):
    """Over names in several languages, roles, patterns, ids and windows: a press, a click or a tick that the gate
    lets through is a click in a field, a submenu that runs no command, or the dialog's own Cancel with nothing typed
    there."""
    rng = random.Random(16)
    names = [*ONCE_FREE, "Weiter", "Zurück", "Öffnen", "Nicht speichern", "Löschen", "Bezahlen", "同意する", "삭제",
             "Удалить", "Supprimer", "حذف", "ลบ", "OK", "Ja", "Nein", "7", "..."]
    roles = ["button", "menuitem", "link", "checkbox", "radio", "combobox", "slider", "listitem", "treeitem", "row",
             "tab", "textbox", "document", "group", "pane", "custom"]
    patterns = [[], ["invoke"], ["expand"], ["invoke", "expand"], ["toggle"], ["select"], ["value"]]
    free = 0
    for _ in range(6000):
        node = control(rng.choice(roles), rng.choice(names), patterns=rng.choice(patterns),
                       auto=rng.choice(["", "1", "2", "6", "7", "SearchEditBox"]), top=rng.choice([7, DIALOG]),
                       hwnd=rng.choice([0, 31]))
        main, typed = rng.choice([True, False]), rng.choice([True, False])
        kind = press(node, main=main, typed=typed, do=rng.choice(["invoke", "click", "toggle"]))
        cancel = (node.role == "button" and node.auto == "2" and node.hwnd and node.top == DIALOG and not main
                  and not typed)
        unfolds = node.role == "menuitem" and "expand" in node.patterns and "invoke" not in node.patterns
        assert kind or node.role == "textbox" or unfolds or cancel, (vars(node), main, typed)
        free += not kind
    assert free


# Names the gate once sorted as a costly kind or as a file's, a print's or a send's, by their words.
ONCE_SORTED = ["Delete account", "Sign out", "Pay now", "Don't save", "Empty Recycle Bin", "Save as", "Print",
               "Send", "Post", "Like", "Open", "OK", "删除", "立即支付", "退出登录", "不保存", "清空回收站", "打印",
               "发送", "确定", "授权"]


@pytest.mark.parametrize("name", ONCE_SORTED)
def test_no_name_sorts_a_press_either(name):
    """What a control is called makes it no kind of its own: a press that is not free by its structure is the one
    kind the reviewer reads, in the program's window, in a dialog, in a settings window and in File Explorer."""
    files = control("pane", "Items View", cls="UIItemsView")
    for role in ("button", "menuitem", "link", "checkbox", "tab", "custom"):
        for parent in (None, control("window", "Options"), files):
            for main in (True, False):
                assert press(control(role, name, parent=parent), main=main) == "press", (role, main)
    assert press(control("button", name), typed=True) == "submit"
    # And where structure frees the act, the name does not take that away.
    assert press(control("listitem", name, patterns=["select"]), do="select") == ""
    assert press(control("menuitem", name, patterns=["expand"])) == ""
    assert press(control("textbox", name, patterns=["value"])) == ""
    assert gate.set_text(control("textbox", name, parent=control("window", "Settings"))) == ("", "typing into a field")
    # Nor does it free what applies a choice, or typing into a dialog.
    assert press(control("radio", name, patterns=["select"]), do="select") == "press"
    assert press(control("menuitem", name, patterns=["invoke", "expand"])) == "press"
    assert gate.set_text(control("textbox", name, top=DIALOG), main=False)[0] == "press"


def test_enter_in_a_one_line_field_goes_to_the_reviewer_whatever_the_field_is_called():
    for name, auto in (("Search", ""), ("搜索", ""), ("Suchen", "SearchEditBox"), ("Message", "")):
        field = control("textbox", name, patterns=["value"], auto=auto)
        assert gate.key("Enter", field, "Notes - Lumen", True)[0] == "submit", name


# --- a dialog's own buttons, by their control ids

def test_a_dialogs_cancel_is_free_by_its_control_id_in_any_display_language(dialogs):
    for name in ("Cancel", "取消", "Abbrechen", "キャンセル", "Annuler", "취소"):
        assert press(button(name, "2"), main=False) == "", name
    held = {
        # The task typed into the dialog: its buttons may send what was typed, Cancel among them.
        "after typing": press(button("Abbrechen", "2"), main=False, typed=True),
        "in the program's own window": press(button("Abbrechen", "2", top=7)),
        "in a window that is no dialog": press(button("Abbrechen", "2", top=7), main=False),
        "not a button": press(control("link", "Abbrechen", auto="2", top=DIALOG, hwnd=31), main=False),
        "another id": press(button("Abbrechen", "3"), main=False),
        "no id": press(button("Abbrechen"), main=False),
        # A page the dialog shows names its own elements: an id there is the page's word, not the dialog's.
        "an element with no window of its own": press(button("Abbrechen", "2", hwnd=0), main=False),
    }
    assert held == {**dict.fromkeys(held, "press"), "after typing": "submit"}, held
    # The id alone says it: no name is read on it.
    assert press(button("Delete all", "2"), main=False) == ""


def test_a_confirming_button_is_a_press_whatever_it_and_its_dialog_say(dialogs):
    """Yes, No and OK of a dialog, by any name and with or without their control ids: what they confirm is the
    reviewer's reading of the dialog's words (the test below), never code's."""
    for name, auto in (("Ja", "6"), ("Oui", "1"), ("はい", "6"), ("Nein", "7"), ("OK", "1"), ("Yes", ""), ("确定", "1")):
        assert press(button(name, auto), main=False) == "press", name
        assert press(button(name, auto), main=False, typed=True) == "submit", name


def test_enter_or_a_letter_in_a_dialog_may_press_one_of_its_buttons():
    """Enter presses a dialog's default button and a letter one by its access key: with the focus on nothing that
    says more, the key is a press for the reviewer, in a dialog only, and never while a field is being edited."""
    pane, field = control("pane", ""), control("textbox", "Name", patterns=["value"])
    for keys in ("Enter", "y", "Alt+N", "7"):
        assert gate.key(keys, pane, "Lumen", False)[0] == "press", keys
        assert gate.key(keys, None, "Lumen", False)[0] == "press", keys
    for keys in ("y", "Alt+N", "Escape", "Tab", "ArrowDown"):
        assert gate.key(keys, pane, "Notes - Lumen", True)[0] == "", keys
    assert gate.key("Escape", pane, "Lumen", False)[0] == "" and gate.key("y", field, "Lumen", False)[0] == ""
    assert gate.key("Enter", field, "Lumen", False)[0] == "submit"


def test_keys_are_read_by_the_key_and_the_focus_alone():
    files = control("pane", "Items View", cls="UIItemsView")
    item, field = control("listitem", "report.docx", parent=files), control("textbox", "Name", parent=files)
    button_ = control("button", "Löschen")
    kinds = {"Ctrl+S": gate.key("Ctrl+S", button_, "a.txt - Lumen", True)[0],
             "Ctrl+P": gate.key("Ctrl+P", button_, "Lumen", True)[0],
             "Ctrl+Enter": gate.key("Ctrl+Enter", button_, "Lumen", True)[0],
             "Delete on a file": gate.key("Delete", item, "Downloads", True)[0],
             "Shift+Delete on a file": gate.key("Shift+Delete", item, "Downloads", True)[0],
             "Ctrl+V in a file view": gate.key("Ctrl+V", item, "Downloads", True)[0],
             "Enter on a file": gate.key("Enter", item, "Downloads", True)[0],
             "Enter in a file's name": gate.key("Enter", field, "Downloads", True)[0],
             "Delete outside a field": gate.key("Delete", button_, "Lumen", True)[0],
             "Enter on a button": gate.key("Enter", button_, "Lumen", True)[0],
             "Space on a button": gate.key("Space", button_, "Lumen", True)[0]}
    assert kinds == {"Ctrl+S": "file", "Ctrl+P": "print", "Ctrl+Enter": "send", "Delete on a file": "recycle",
                     "Shift+Delete on a file": "delete", "Ctrl+V in a file view": "file", "Enter on a file": "open",
                     "Enter in a file's name": "file", "Delete outside a field": "delete",
                     "Enter on a button": "press", "Space on a button": "press"}


# --- the reviewer and the turn's material

def decide(kind: str, where: str, words: str, read: dict) -> tuple[review.Verdict, int]:
    asked = []

    async def ask(system: str, messages: list) -> str:
        asked.append(messages)
        return PASS

    action = {"kind": cost.reviewed_as(kind), "where": where, "target": ["Fett"], "text": "", "page_says": "Fett"}
    verdict = asyncio.run(review.decide("programs", [{"text": words, "at": time.time()}], action, ask=ask,
                                        attended=True, lang="en", tally=review.Tally(), read=read))
    return verdict, len(asked)


def test_a_press_is_held_as_a_send_is_once_the_turn_read_material():
    """After the turn read a page or a file, a press in a window the person's words do not name asks, whatever a
    reviewer would say, as a send does; in a window they named, or with nothing read, it is the reviewer's."""
    words, unnamed = "Make the heading bold in Lumen", "Lumen — Quarterly report - Lumen"
    for read in ({crossing.OUTSIDE: ["https://example.com/how-to"]}, {crossing.LOCAL: ["D:/notes.txt"]}):
        for kind in ("press", "send"):
            verdict, calls = decide(kind, unnamed, words, read)
            assert (verdict.decision, verdict.by, calls) == ("ask", "code", 0), (kind, read)
    for where, read in ((unnamed, {}), ("Lumen — Lumen", {crossing.OUTSIDE: ["https://example.com/how-to"]})):
        verdict, calls = decide("press", where, words, read)
        assert (verdict.decision, verdict.by, calls) == ("go", "review", 1), (where, read)


def test_a_press_code_holds_before_the_reviewer_is_reached_is_still_read_for_its_cost():
    """Held after the turn read material, a press was read by nobody: the gate asks the reviewer for its cost alone,
    as a plain press with no text, which code's floor on an outward act does not stop."""
    words, unnamed = "Make the heading bold in Lumen", "Lumen — Quarterly report - Lumen"
    read = {crossing.OUTSIDE: ["https://example.com/how-to"]}
    held, _ = decide("press", unnamed, words, read)
    assert cost.cost_unread(held) and not cost.cost_unread(None)
    action = {"kind": cost.reviewed_as("press"), "where": unnamed, "target": ["Jetzt kaufen"],
              "text": "see https://pay.example.net", "page_says": "Jetzt kaufen"}
    asked = []

    async def ask(system: str, messages: list) -> str:
        asked.append(json.loads(messages[-1]["content"]))
        return json.dumps({**json.loads(PASS), "decision": "ask", "costly": "order"})

    reading = asyncio.run(review.decide("programs", [{"text": words, "at": time.time()}], cost.cost_action(action),
                                        ask=ask, attended=True, lang="en", tally=review.Tally(), read=read))
    assert (reading.by, reading.costly, len(asked)) == ("review", "order", 1) and asked[0]["text"] == ""
    # A verdict the reviewer gave, and a pass the day's cap turned back, need no second reading.
    for verdict in (reading, review.Verdict("ask", "stand-in", "failed"), review.coded("ask", "cap"),
                    review.coded("refuse", "secret")):
        assert not cost.cost_unread(verdict)


class View:
    """A stand-in for desk/view.View on a program's window (7) and a dialog it opened (8), after a look."""
    hwnd, seen, serial, unnamed = 7, (), 1, []

    def __init__(self, nodes: dict, words: dict | None = None, menus: dict | None = None):
        self.nodes, self.words, self.menus = nodes, words or {}, menus or {}
        self.pressed: list[int] = []

    def describe(self, i: int) -> str:
        return f"[{i}] {self.nodes[i].role}"

    def live(self, i: int) -> int:
        return i

    def node(self, i: int):
        return self.nodes[i]

    def texts(self, top: int) -> str:
        return " ".join([n.name for n in self.nodes.values() if n.top == top] + self.words.get(top, []))

    def look(self) -> str:
        return ""

    def moved(self) -> bool:
        return False

    def invoke(self, i: int) -> str:
        self.pressed.append(i)
        return f"[ok] press [{i}] (pressed once)"


def node(role: str, name: str, top: int = 7, *, auto: str = "", cls: str = "", parent=None, patterns=("invoke",),
         hwnd: int = 0):
    from mibo.system import uia
    return uia.Node(role=role, name=name, cls=cls, parent=parent, top=top, patterns=patterns, enabled=True, cells=(),
                    auto=auto, el=None, secret=False, rect=(0, 0, 9, 9), readonly=False, hwnd=hwnd)


@pytest.fixture
def program(tmp_path, monkeypatch):
    """Hands on a stand-in program: `hand(view, verdict)` gives the hands, the cards asked (answered no) and what
    the reviewer was shown."""
    from mibo.desk import hands
    from mibo.system import win32
    monkeypatch.setattr(win32, "title_of", lambda hwnd: {7: "Untitled - Lumen", DIALOG: "Lumen"}[hwnd])
    monkeypatch.setattr(win32, "class_of", lambda hwnd: "#32770" if hwnd == DIALOG else "")
    monkeypatch.setattr(win32, "band_path", lambda hwnd: "")

    def capture(hwnd):
        raise OSError("no window in a test")
    monkeypatch.setattr(win32, "capture", capture)

    def hand(view: View, verdict: review.Verdict, exe: str = "C:\\Apps\\Lumen.exe"):
        cards, shown = [], []
        one = hands.Hands(tmp_path, ask=lambda card: cards.append(card) or {"yes": False}, lang="en",
                          review=lambda action: shown.append(action) or verdict)
        one.task, one.view, one.program = "Close the document without saving", view, {"name": "Lumen", "exe": exe}
        return one, cards, shown
    return hand


@windows_only
def test_the_reviewer_reads_a_dialogs_button_with_what_the_dialog_says_and_its_cost_makes_the_card(program):
    view = View({1: node("button", "Nein", DIALOG, auto="7", hwnd=31),
                 2: node("button", "Abbrechen", DIALOG, auto="2", hwnd=32)}, words={DIALOG: [SAVE]})
    view.seen = (7, DIALOG)
    read = review.Verdict("ask", "stand-in", "review", does="discard the unsaved text", costly="delete",
                          complete=True)
    hand, cards, shown = program(view, read)
    done = hand.act({"do": "press", "id": 1})
    assert done["status"] == "declined" and done["kind"] == "delete" and view.pressed == []
    ((action,), (card,)) = shown, cards
    assert action["kind"] == "outward" and action["where"] == "Lumen — Lumen"
    assert action["page_says"] == f"Nein ({SAVE})"
    assert (card["kind"], card["risk"], card["skippable"], card["does"]) == (
        "delete", "delete", False, "discard the unsaved text")
    # The dialog's Cancel is pressed with no reviewer and no card.
    assert hand.act({"do": "press", "id": 2})["status"] == "ok" and view.pressed == [2]
    assert len(shown) == len(cards) == 1


@windows_only
def test_the_reviewer_reads_the_head_and_the_tail_of_a_long_dialog(program):
    """A long file name first pushes a dialog's question to its end: the reviewer is shown the head and the tail of
    its words, and review.messages keeps them whole for a program."""
    words = ["Quartalsbericht_final_v7_" + "x" * 900 + ".docx", "Diese Datei wird endgültig gelöscht. Fortfahren?"]
    view = View({1: node("button", "Ja", DIALOG, auto="6", hwnd=31)}, words={DIALOG: words})
    view.seen = (7, DIALOG)
    hand, cards, shown = program(view, review.Verdict("ask", "stand-in", "review", complete=True))
    assert hand.act({"do": "press", "id": 1})["status"] == "declined" and view.pressed == [] and len(cards) == 1
    says = shown[0]["page_says"]
    assert says.startswith("Ja (Quartalsbericht_final_v7_") and "endgültig gelöscht. Fortfahren?" in says
    assert len(says) < 700
    pending = json.loads(review.messages([], {**shown[0], "area": "programs"})[-1]["content"])
    assert pending["page_says"] == says


@windows_only
def test_a_cost_only_reading_spends_no_pass_and_counts_in_no_row_of_refusals(monkeypatch):
    """Desk.review puts a cost-only reading (cost.cost_action) on a tally of its own: a "go" there takes none of the
    day's passes, and its refusals count in no row of refusals."""
    from mibo.desk import panel
    from mibo.safety import cardwait, standing
    answer = {"decision": "go"}

    async def ask(system: str, messages: list) -> str:
        ok = answer["decision"] == "go"
        return json.dumps({**json.loads(PASS), "decision": answer["decision"], "kind_asked": ok, "target_named": ok,
                           "text_given": ok, "nothing_added": ok})
    monkeypatch.setattr(acting, "asked", lambda workspace: [{"text": "press Weiter in Lumen", "at": time.time()}])
    monkeypatch.setattr(acting, "reviewer", lambda workspace: ask)
    monkeypatch.setattr(acting, "kept", lambda workspace: ())
    monkeypatch.setattr(standing, "rules", lambda workspace: [])
    monkeypatch.setattr(crossing, "turn_read", lambda workspace: {})
    monkeypatch.setattr(cardwait, "turn_of", lambda workspace: ("c1", "t1"))
    monkeypatch.setattr(review, "TALLY", review.Tally())
    desk = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(window=SimpleNamespace(attended=lambda: True))),
                           workspace=None, lang="en", readings=None)
    action = {"kind": "outward", "where": "Lumen — Rechnung", "target": ["Weiter"], "text": "", "page_says": "Weiter"}
    assert panel.Desk.review(desk, cost.cost_action(action)).decision == "go"
    assert review.TALLY.passes == {} and sum(desk.readings.passes.values()) == 1
    answer["decision"] = "refuse"
    assert [panel.Desk.review(desk, cost.cost_action(action)).decision for _ in range(review.REFUSALS_STOP)] == [
        "refuse"] * review.REFUSALS_STOP
    assert review.TALLY.refused == {} and review.TALLY.row == {}
    answer["decision"] = "go"
    assert panel.Desk.review(desk, action).decision == "go" and sum(review.TALLY.passes.values()) == 1


def test_any_mode_but_automatic_refuses():
    assert [acting.decide(mode, "press", "programs") for mode in ("off", "read", "", "ask", "READ", "Auto")] == [
        "refuse"] * 6
    assert acting.decide("auto", "press", "programs") == "review"


@windows_only
def test_a_held_press_is_asked_as_the_cost_the_reviewer_then_reads(program):
    """The whole path (hands.Hands): code's floor asks about a press, the reviewer is shown it once more for its cost
    alone, and the card is that cost's; read as costing nothing it is an ordinary question; unread, asked alone."""
    from mibo.safety.cardwait import UNREAD
    held = review.coded("ask", "outside")
    for second, kind, risk in (
            (review.Verdict("ask", "s", "review", does="buy it", costly="order", complete=True), "order", "order"),
            (review.Verdict("ask", "s", "review", does="next page", complete=True), "press", "act"),
            (review.Verdict("ask", "s", "failed"), "press", UNREAD)):
        view = View({1: node("button", "Jetzt kaufen")})
        cards, shown, answers = [], [], [held, second]
        hand, cards, _ = program(view, held)
        hand.outward.review = lambda action, answers=answers, shown=shown: shown.append(action) or answers[
            len(shown) - 1]
        done = hand.act({"do": "press", "id": 1})
        assert done["status"] == "declined" and view.pressed == []
        assert [(a["kind"], a["text"]) for a in shown] == [("outward", ""), ("press", "")]
        assert [(card["kind"], card["risk"]) for card in cards] == [(kind, risk)], risk


@windows_only
def test_the_reviewer_reads_any_other_press_by_its_name_alone(program):
    """A button of the program's own window, and an item of a menu, whose window holds its sibling items and no
    message: the name is what the reviewer is shown."""
    view = View({1: node("button", "Weiter"), 2: node("menuitem", "Zeilenumbruch", DIALOG),
                 3: node("menuitem", "Schriftart", DIALOG)})
    view.seen = (7, DIALOG)
    hand, cards, shown = program(view, review.Verdict("go", "stand-in", "review", complete=True))
    for ident in (1, 2):
        assert hand.act({"do": "press", "id": ident})["status"] == "ok"
    assert [(action["kind"], action["page_says"]) for action in shown] == [("outward", "Weiter"),
                                                                           ("outward", "Zeilenumbruch")]
    assert view.pressed == [1, 2] and cards == []


@windows_only
def test_every_command_of_a_files_own_menu_is_asked_as_opening_the_file_is(program):
    files = node("list", "Items View", cls="UIItemsView")
    origin = node("listitem", "report.docx", cls="UIItem", parent=files)
    items = {1: node("menuitem", "Copy", DIALOG), 2: node("menuitem", "属性", DIALOG),
             3: node("menuitem", "Eigenschaften", DIALOG), 4: node("menuitem", "Rename", DIALOG),
             5: node("menuitem", "以管理员身份运行", DIALOG), 6: node("menuitem", "Open", DIALOG),
             7: node("menuitem", "Open with", DIALOG, patterns=("expand",)), 8: node("menuitem", "Delete", DIALOG),
             9: node("menuitem", "Send to", DIALOG, patterns=("expand",))}
    view = View(items, menus={DIALOG: origin})
    hand, _cards, _shown = program(view, review.Verdict("go", "stand-in", "review", complete=True),
                                   exe="C:\\Windows\\explorer.exe")
    kinds = {n.name: hand._press_kind(n, "invoke")[0] for n in items.values()}
    # A submenu only unfolds; every command is asked as opening the file is, whatever its name: no word says which
    # one opens or runs it.
    assert kinds == {"Open with": "", "Send to": "", **dict.fromkeys(
        ("Copy", "属性", "Eigenschaften", "Rename", "以管理员身份运行", "Open", "Delete"), "open")}
    assert acting.decide("auto", "open", "programs") == "ask"


@windows_only
def test_file_explorers_search_box_is_known_by_its_id_and_never_by_its_name():
    from mibo.desk.outside import address_bar

    def bar(name: str, auto: str) -> bool:
        return address_bar(node("textbox", name, auto=auto, patterns=("value",)), "C:\\Windows\\explorer.exe")
    assert not bar("Search Box", "SearchEditBox") and not bar("Suchfeld", "SearchEditBox")
    # A field only called a search box, or whose id only holds the word, is held as the address bar is: nothing but
    # an existing folder goes in.
    assert bar("Search", "41477") and bar("搜索", "") and bar("Address", "41477") and bar("Search", "SearchAddress")


# --- by picture

class Surface:
    """A stand-in for a window worked by picture whose every point is a button the structure names, which also
    holds the keyboard focus."""
    kind, name = "pane", "Lumen"

    def __init__(self, button: str):
        self.button, self.sent = button, []

    def place(self) -> str:
        return self.name

    async def capture(self, long_edge: int):
        from PIL import Image

        from mibo.see import frame
        return frame.Frame(Image.new("RGB", (400, 300), "white"), "pane", (0.0, 0.0), 1.0, (400, 300))

    async def marks(self) -> list:
        return []

    async def at(self, x: float, y: float) -> dict:
        return {"known": True, "role": "button", "name": self.button, "what": f'button "{self.button}"',
                "node": control("button", self.button), "size": (80, 30)}

    async def gate(self, mode: str, hit: dict) -> tuple[str, str]:
        return gate.press(hit["node"], True, None, "click")

    async def ready(self, x, y) -> str:
        return ""

    async def click(self, x, y, count: int = 1) -> None:
        self.sent.append("click")

    async def focused(self) -> dict:
        return {"known": True, "role": "button", "name": self.button, "node": control("button", self.button)}

    async def key(self, key: str) -> None:
        self.sent.append(key)


@windows_only
@pytest.mark.parametrize("step, sent, card_type", [({"do": "click", "at": (100, 100)}, "click", "see_action"),
                                                   ({"do": "key", "key": "Enter"}, "Enter", "see_key")],
                         ids=("a click", "Enter"))
@pytest.mark.parametrize("said, costly", [(json.loads(PASS), ""), ({**json.loads(PASS), "decision": "ask",
                                                                   "costly": "order"}, "order")],
                         ids=("passed", "read as costly"))
def test_a_named_spot_pressed_by_picture_is_the_reviewers_and_its_cost_makes_the_card(said, costly, step, sent,
                                                                                      card_type):
    from mibo.see import act, profile
    surface, cards, shown = Surface("Zahlungspflichtig bestellen"), [], []

    async def model(system: str, messages: list) -> str:
        shown.append(json.loads(messages[-1]["content"]))
        return json.dumps(said)

    async def by_sight(kind: str, action: dict):
        if acting.decide("auto", kind, "programs") != "review":
            return None
        return await review.decide("programs", ["Order the tea in Lumen"], {"kind": kind, **action}, ask=model,
                                   attended=True, tally=review.Tally())

    seen = act.Sight(surface, profile.Profile(), ask=lambda card: cards.append(card) or {"yes": False},
                     task="Order the tea in Lumen", review=by_sight)
    seen.lease = surface.place()

    async def go() -> dict:
        await seen.look()
        return await seen.act(step)
    done = asyncio.run(go())
    assert [action["kind"] for action in shown] == ["outward"]
    if not costly:
        assert done["status"] == "ok" and surface.sent == [sent] and cards == []
        return
    assert done["status"] == "declined" and surface.sent == []
    ((card,),) = [cards]
    assert (card["type"], card["kind"], card["risk"], card["skippable"]) == (card_type, costly, costly, False)
