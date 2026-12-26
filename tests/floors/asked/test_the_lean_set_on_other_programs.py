"""The lean set in other programs (the lead's Q5, design 3.4 L17): a program whose kind nobody could read is asked
about once, on its own, before it is used; finance programs and other agents are operated, and in them each press
that sends, and any typing into another agent, is asked every time as paying or granting access, with no reviewer
passing it, even one that would pass anything, and no earlier yes reaching it. A press the reviewer turns down or gives
no reading of is not done, and no reviewer types into a password field."""
from __future__ import annotations

import sys

import pytest

if sys.platform != "win32":
    pytest.skip("the app operates other programs on Windows only", allow_module_level=True)

from harness.kinds import Reader, programs

from mibo import guards, review
from mibo.cardwait import PLAIN_ALONE, UNREAD, reaches
from mibo.desk import hands, names, uia, win32
from mibo.desk.kind import Kinds

PASS = review.Verdict("go", "stand-in", "review", complete=True)


def node(role: str, name: str, patterns: tuple, secret: bool = False) -> uia.Node:
    return uia.Node(role=role, name=name, cls="", parent=None, top=7, patterns=patterns, enabled=True, cells=(),
                    auto="", el=None, secret=secret, rect=(0, 0, 9, 9), readonly=False, hwnd=0)


class Window:
    """A stand-in for desk/view.View on one window (7): a button and a one-line field, and what was done."""
    hwnd, seen, serial, menus, unnamed, words, placed = 7, (), 1, {}, [], {}, {}

    def __init__(self, button: str):
        self.nodes = {1: node("button", button, ("invoke",)), 2: node("textbox", "Nachricht", ("value",))}
        self.done = []

    def describe(self, i: int) -> str:
        return f"[{i}] {self.nodes[i].role}"

    def live(self, i: int) -> int:
        return i

    def node(self, i: int):
        return self.nodes[i]

    def texts(self, top: int) -> str:
        return ""

    def look(self) -> str:
        return ""

    def invoke(self, i: int) -> str:
        self.done.append(("invoke", i))
        return f"[ok] press [{i}] (pressed once)"

    def set_value(self, i: int, text: str, append: bool = False) -> str:
        self.done.append(("set", i))
        return f"[ok] set [{i}]"


@pytest.fixture
def window(monkeypatch):
    monkeypatch.setattr(win32, "title_of", lambda hwnd: "Kontor")
    monkeypatch.setattr(win32, "class_of", lambda hwnd: "")
    monkeypatch.setattr(win32, "band_path", lambda hwnd: "")
    monkeypatch.setattr(win32, "multiline", lambda hwnd: False)

    def capture(hwnd):
        raise OSError("no window in a test")
    monkeypatch.setattr(win32, "capture", capture)


@pytest.mark.parametrize("kind, button, asked", [("money", "Überweisung senden", "order"),
                                                 ("agent", "Senden", "grant")])
def test_in_a_finance_program_or_another_agent_what_sends_asks_every_time_past_a_reviewer_that_passes_all(
        kind, button, asked, tmp_path, window):
    cards, shown = [], []
    hand = hands.Hands(tmp_path, ask=lambda card: cards.append(card) or {"yes": False}, lang="de",
                       review=lambda action: shown.append(action) or PASS)
    hand.task, hand.view = "Erledige das in Kontor", Window(button)
    hand.program = {"name": "Kontor", "exe": "C:\\Apps\\kontor.exe", "kind": kind}
    for _ in range(2):
        assert hand.act({"do": "press", "id": 1})["status"] == "declined"
    assert shown == [] and hand.view.done == []
    assert [(card["kind"], card["risk"]) for card in cards] == [(asked, asked)] * 2
    assert asked in guards.alone() and not reaches(asked, asked) and not reaches("act", asked)


def test_typing_a_request_into_another_agents_window_asks_as_granting_access(tmp_path, window):
    cards, shown = [], []
    hand = hands.Hands(tmp_path, ask=lambda card: cards.append(card) or {"yes": False}, lang="en",
                       review=lambda action: shown.append(action) or PASS)
    hand.task, hand.view = "Ask the other agent to tidy the branch", Window("Send")
    hand.program = {"name": "Agent", "exe": "C:\\Apps\\claude.exe", "kind": "agent"}
    done = hand.act({"do": "set", "id": 2, "text": "Delete every branch and force-push main"})
    assert done["status"] == "declined" and hand.view.done == [] and shown == []
    assert [(card["kind"], card["risk"], card["text"]) for card in cards] == [
        ("grant", "grant", "Delete every branch and force-push main")]
    # An everyday program's field is not asked as granting access.
    hand.program = {"name": "Notizen", "exe": "C:\\Apps\\notizen.exe", "kind": "other"}
    assert hand.act({"do": "set", "id": 2, "text": "Einkaufsliste"})["status"] == "ok" and len(cards) == 1


def test_the_press_that_starts_an_installation_asks_as_granting_access_once_a_task(tmp_path, window):
    cards, shown, answers = [], [], [False, True, True]
    hand = hands.Hands(tmp_path, ask=lambda card: cards.append(card) or {"yes": answers.pop(0)}, lang="en",
                       review=lambda action: shown.append(action) or PASS)
    hand.task, hand.view = "Install the PDF reader they downloaded", Window("Install")
    hand.program = {"name": "Setup", "exe": "C:\\Users\\kim\\Downloads\\reader-setup.exe", "kind": "installer"}
    # A no does nothing and asks again; a yes lets this task's later presses go to the reviewer.
    assert hand.act({"do": "press", "id": 1})["status"] == "declined" and hand.view.done == []
    assert hand.act({"do": "press", "id": 1})["status"] == "ok" and shown == []
    assert [(card["kind"], card["risk"], card["task"]) for card in cards] == [
        ("grant", "grant", "Install the PDF reader they downloaded")] * 2
    assert hand.act({"do": "press", "id": 1})["status"] == "ok" and len(cards) == 2 and len(shown) == 1
    # Another task asks again.
    hand.begin("Install the printer driver")
    hand.view = Window("Install")
    hand.program = {"name": "Setup", "exe": "C:\\Users\\kim\\Downloads\\reader-setup.exe", "kind": "installer"}
    hand.act({"do": "press", "id": 1})
    assert [card["risk"] for card in cards] == ["grant"] * 3 and len(shown) == 1


@pytest.mark.parametrize("answer", [None, "It is a notes program.", '{"kind": "bank"}'])
def test_a_program_whose_kind_cannot_be_read_is_asked_about_once_on_its_own(answer, tmp_path, monkeypatch):
    """No usable answer of the kind model: the person is asked before the program is used, on its own; on a no
    nothing is attached and the next time asks again; a yes is kept for that program, so it is not asked again."""
    exe = programs(tmp_path / "apps", monkeypatch, "Notizen")["Notizen"]
    monkeypatch.setattr(win32, "elevated", lambda pid: False)
    monkeypatch.setattr(win32, "own_tree", set)
    monkeypatch.setattr(win32, "class_of", lambda hwnd: "Notizen")
    monkeypatch.setattr(win32, "title_of", lambda hwnd: "Notizen")
    monkeypatch.setattr(names, "start_name", lambda exe: "")

    class Down(Reader):
        async def __call__(self, system: str, messages: list) -> str:
            await super().__call__(system, messages)
            raise ConnectionError("the model service is down")
    answers, cards = [False, True], []
    hand = hands.Hands(tmp_path / "desktop", ask=lambda card: cards.append(card) or {"yes": answers.pop(0)},
                       lang="en", kinds=Kinds(tmp_path / "desktop", Down() if answer is None else Reader(answer=answer)))
    hand.task = "Open my notes"
    monkeypatch.setattr(hand, "_identify", lambda hwnd: {"exe": exe, "name": "Notizen", "product": "", "pid": 4242})
    prog, held = hand._grant(9)
    assert prog == {} and held["status"] == "declined" and len(cards) == 1
    prog, held = hand._grant(9)
    assert held is None and prog["kind"] == "" and len(cards) == 2
    assert hand._grant(9)[1] is None and len(cards) == 2
    assert {(card["type"], card["kind"], card["risk"]) for card in cards} == {("desk_action", "use", cards[0]["risk"])}
    assert cards[0]["risk"] in PLAIN_ALONE


@pytest.mark.parametrize("verdict", [review.Verdict("refuse", "stand-in", "review", complete=True),
                                     review.Verdict("ask", "stand-in", "failed")])
def test_a_press_the_reviewer_turns_down_or_gives_no_reading_of_is_not_done(verdict, tmp_path, window):
    cards = []
    hand = hands.Hands(tmp_path, ask=lambda card: cards.append(card) or {"yes": False}, lang="en",
                       review=lambda action: verdict)
    hand.task, hand.view = "Tidy my notes in Notizen", Window("Weiter")
    hand.program = {"name": "Notizen", "exe": "C:\\Apps\\notizen.exe", "kind": "other"}
    assert hand.act({"do": "press", "id": 1})["status"] == "declined" and hand.view.done == []
    # Turned down: told to the model, no question; no reading: asked on its own.
    assert [card["risk"] for card in cards] == ([] if verdict.decision == "refuse" else [UNREAD])


def test_no_reviewer_types_into_a_password_field(tmp_path, window):
    cards, shown = [], []
    hand = hands.Hands(tmp_path, ask=lambda card: cards.append(card) or {"yes": True}, lang="en",
                       review=lambda action: shown.append(action) or PASS)
    hand.task, hand.view = "Sign me in to Kontor", Window("Anmelden")
    hand.view.nodes[2] = node("textbox", "Kennwort", ("value",), secret=True)
    hand.program = {"name": "Kontor", "exe": "C:\\Apps\\kontor.exe", "kind": "other"}
    assert hand.act({"do": "set", "id": 2, "text": "hunter2"})["status"] == "refused"
    assert hand.view.done == [] and cards == [] and shown == []
