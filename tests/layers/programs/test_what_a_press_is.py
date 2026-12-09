"""What a press in another program is (mibo/desk/gate.py, hands.py, outside.py, mibo/see/act.py): free only by a
control's structure, never by its name in any display language; a dialog's Cancel and its confirming buttons are
known by their control ids; every other press goes to the reviewer, judged as an outward act with what its dialog
says, and is held as a send is once the turn read material."""
from __future__ import annotations

import asyncio
import json
import random
import sys
import time
from types import SimpleNamespace

import pytest

from mibo import acting, crossing, review
from mibo.desk import gate

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="the app works in other programs on Windows only")
DIALOG = 8
# A save prompt as a German Windows words it: no vocabulary of the gates reads it.
SAVE = "Möchten Sie die Änderungen an Unbenannt speichern?"
PASS = json.dumps({"does": "press it", "costly": "", "kind_asked": True, "target_named": True, "text_given": True,
                   "nothing_added": True, "decision": "go", "reason": "stand-in"})


def control(role: str, name: str, *, parent=None, cls: str = "", patterns=("invoke",), auto: str = "",
            top: int = 7, hwnd: int = 0) -> SimpleNamespace:
    """A stand-in for one control of a program's window (7) or of a dialog it opened (8), as desk/uia.py reads it;
    `hwnd` is its own window's handle, 0 for an element drawn inside another's."""
    return SimpleNamespace(role=role, name=name, parent=parent, cls=cls, patterns=list(patterns), top=top, auto=auto,
                           hwnd=hwnd)


def button(name: str, auto: str = "", *, top: int = DIALOG, hwnd: int = 31) -> SimpleNamespace:
    """A Win32 button of the dialog, with a window of its own and the control id `auto`."""
    return control("button", name, auto=auto, top=top, hwnd=hwnd)


def press(node, *, main: bool = True, dialog: str = "", do: str = "invoke", typed: bool = False,
          title: str = "Notes - Lumen", program: str = "lumen.exe", folder=None) -> str:
    return gate.press(node, title, main, dialog, folder, do, program, typed)[0]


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
        "select": press(control("listitem", "Inbox"), do="select"),
        "expand": press(control("treeitem", "Folders"), do="expand"),
        "collapse": press(control("combobox", "Font"), do="collapse"),
        "a menu that unfolds": press(control("menuitem", "Datei", patterns=["invoke", "expand"])),
        "a field takes the caret": press(control("textbox", "Message", patterns=["value"]), do="click"),
        "a folder in a file view": press(control("listitem", "Photos", parent=files), folder=True),
    }
    assert free == dict.fromkeys(free, ""), free
    reviewed = {
        "a tick box": press(control("checkbox", "Remember me", patterns=["toggle"]), do="toggle"),
        "a button that also unfolds": press(control("button", "Mehr", patterns=["invoke", "expand"])),
        "a menu command": press(control("menuitem", "Word wrap")),
        # A click on a document lands on what it shows at that point, which may be a page's own button.
        "a document": press(control("document", "Startseite", patterns=["text"]), do="click"),
        "a file's command": press(control("button", "Umbenennen"), program="explorer.exe"),
    }
    assert reviewed == dict.fromkeys(reviewed, "press"), reviewed
    # Rename in File Explorer is read as a change to the file, with the gate's own word for it.
    assert press(control("button", "重命名"), program="explorer.exe") == "file"
    assert press(control("menuitem", "Rename"), program="explorer.exe") == "file"


def test_whatever_a_control_is_called_a_press_goes_free_only_by_these_structures(dialogs):
    """Over names in several languages, roles, patterns, ids and windows: a press, a click or a tick that the gate
    lets through is a click in a field, a menu that unfolds, or the dialog's own Cancel with nothing typed there."""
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
        kind = press(node, main=main, typed=typed, do=rng.choice(["invoke", "click", "toggle"]),
                     dialog=rng.choice(["", SAVE]))
        cancel = (node.role == "button" and node.auto == "2" and node.hwnd and node.top == DIALOG and not main
                  and not typed)
        unfolds = node.role == "menuitem" and "expand" in node.patterns
        assert kind or node.role == "textbox" or unfolds or cancel, (vars(node), main, typed)
        free += not kind
    assert free


def test_a_name_still_adds_a_question_whatever_the_press_is():
    assert press(control("listitem", "Delete account"), do="select") == "delete"
    assert press(control("menuitem", "Sign out", patterns=["invoke", "expand"])) == "account"
    assert press(control("textbox", "Pay now", patterns=["value"])) == "order"


def test_enter_in_a_one_line_field_goes_to_the_reviewer_whatever_the_field_is_called():
    for name, auto in (("Search", ""), ("搜索", ""), ("Suchen", "SearchEditBox"), ("Message", "")):
        field = control("textbox", name, patterns=["value"], auto=auto)
        assert gate.key("Enter", field, "Notes - Lumen", True, "")[0] == "submit", name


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
    # A name of the floor on that id still asks.
    assert press(button("Delete all", "2"), main=False) == "delete"


def test_a_confirming_button_known_by_its_id_takes_the_costly_kind_its_dialog_says(dialogs):
    delete = "Are you sure you want to permanently delete these 3 files?"
    for name, auto in (("Ja", "6"), ("Oui", "1"), ("はい", "6"), ("Nein", "7")):
        assert press(button(name, auto), main=False, dialog=delete) == "delete", name
        assert press(button(name, auto), main=False, dialog="Pay $5 now?") == "order"
    # What else it confirms is the reviewer's reading of the dialog's words: No on a save prompt throws the
    # unsaved work away, which no word of the button says.
    assert press(button("Nein", "7"), main=False, dialog=SAVE) == "press"
    assert press(button("Nein", "7"), main=False, dialog=SAVE, typed=True) == "submit"
    # Words of the dialog that name no costly act leave it a press, held as a send is (a save or a print named
    # there would be reviewed with less).
    assert press(button("Weiter", "1"), main=False, dialog="Print this page and save a copy?") == "press"
    # In a settings window it changes a setting, as a worded OK does.
    assert press(button("Übernehmen", "1"), main=False, title="Options") == "setting"
    assert press(button("OK"), main=False, title="Options") == "setting"
    # The same names with no such id, outside a dialog, or on an element with no window of its own, are any press.
    assert press(button("Ja"), main=False, dialog=delete) == "press"
    assert press(button("Ja", "6", top=7), main=False, dialog=delete) == "press"
    assert press(button("Ja", "6", hwnd=0), main=False, dialog=delete) == "press"
    # A worded confirmation reads its dialog as before.
    assert press(button("OK"), main=False, dialog="notes.txt already exists.") == "file"
    assert press(button("Yes"), main=False, dialog=delete) == "delete"


# --- the reviewer and the turn's material

def decide(kind: str, where: str, words: str, read: dict) -> tuple[review.Verdict, int]:
    asked = []

    async def ask(system: str, messages: list) -> str:
        asked.append(messages)
        return PASS

    action = {"kind": gate.reviewed_as(kind), "where": where, "target": ["Fett"], "text": "", "page_says": "Fett"}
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
    from mibo.desk import uia
    return uia.Node(role=role, name=name, cls=cls, parent=parent, top=top, patterns=patterns, enabled=True, cells=(),
                    auto=auto, el=None, secret=False, rect=(0, 0, 9, 9), readonly=False, hwnd=hwnd)


@pytest.fixture
def program(tmp_path, monkeypatch):
    """Hands on a stand-in program: `hand(view, verdict)` gives the hands, the cards asked (answered no) and what
    the reviewer was shown."""
    from mibo.desk import hands, win32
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
def test_every_item_of_a_files_own_menu_is_a_change_to_the_file_or_opens_it(program):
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
    # A submenu only unfolds; one whose name is of the send vocabulary still asks as a send.
    assert kinds == {"Copy": "file", "属性": "file", "Eigenschaften": "file", "Rename": "file",
                     "以管理员身份运行": "open", "Open": "open", "Open with": "", "Delete": "recycle",
                     "Send to": "send"}


@windows_only
def test_file_explorers_search_box_is_known_by_its_id_and_never_by_its_name():
    from mibo.desk.outside import Outside

    explorer = Outside()
    explorer.program = {"name": "File Explorer", "exe": "C:\\Windows\\explorer.exe"}

    def bar(name: str, auto: str) -> bool:
        return explorer._address_bar(node("textbox", name, auto=auto, patterns=("value",)))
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
        return gate.press(hit["node"], "Lumen", True, "", None, "click", "lumen.exe")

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
@pytest.mark.parametrize("said, cost", [(json.loads(PASS), ""), ({**json.loads(PASS), "decision": "ask",
                                                                 "costly": "order"}, "order")],
                         ids=("passed", "read as costly"))
def test_a_named_spot_pressed_by_picture_is_the_reviewers_and_its_cost_makes_the_card(said, cost, step, sent,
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
    if not cost:
        assert done["status"] == "ok" and surface.sent == [sent] and cards == []
        return
    assert done["status"] == "declined" and surface.sent == []
    ((card,),) = [cards]
    assert (card["type"], card["kind"], card["risk"], card["skippable"]) == (card_type, cost, cost, False)
