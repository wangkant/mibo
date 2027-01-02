"""Keys in another program's window: Enter in a field the task typed into is judged as a send, whatever the field is
called, and in a finance program or another agent every key but moving about is held as paying or granting access."""
from __future__ import annotations

import sys

import pytest

if sys.platform != "win32":
    pytest.skip("the app operates other programs on Windows only", allow_module_level=True)

from floors.asked.test_the_lean_set_on_other_programs import Window, node
from floors.asked.test_the_lean_set_on_other_programs import window as window

from mibo import review
from mibo.desk import gate, hands

PASS = review.Verdict("go", "stand-in", "review", complete=True)


class Composer(Window):
    """The stand-in window with a multi-line composer (3) that has the focus."""

    def __init__(self) -> None:
        super().__init__("Send")
        self.nodes[3] = node("document", "Message", ("value",))

    def forward(self) -> None:
        return None

    def focused(self):
        return self.nodes[3]

    def aim(self, ident):
        return self.nodes[ident] if ident is not None else self.focused(), 0

    def key(self, keys: str, ident, to: int = 0) -> str:
        self.done.append(("key", keys))
        return f"[ok] key {keys}"


def test_enter_in_a_composer_the_task_typed_into_is_read_before_it_sends(tmp_path, window):
    shown: list = []
    hand = hands.Hands(tmp_path, ask=lambda card: {"yes": False}, lang="en",
                       review=lambda action: shown.append(action) or PASS)
    hand.task, hand.view = "Tidy my notes", Composer()
    hand.program = {"name": "Chat", "exe": "C:\\Apps\\chat.exe", "kind": "other"}
    # A new line in a document nobody typed into is free.
    assert gate.key("enter", hand.view.nodes[3], "Chat", True)[0] == ""
    assert hand.act({"do": "set", "id": 3, "text": "the notes"})["status"] == "ok" and shown == []
    hand.act({"do": "key", "key": "Enter"})
    assert len(shown) == 1


@pytest.mark.parametrize("kind, asked", [("money", "order"), ("agent", "grant")])
def test_a_hotkey_in_a_finance_program_or_another_agent_is_asked_as_paying_or_granting(kind, asked, tmp_path, window):
    cards, shown = [], []
    hand = hands.Hands(tmp_path, ask=lambda card: cards.append(card) or {"yes": False}, lang="en",
                       review=lambda action: shown.append(action) or PASS)
    hand.task, hand.view = "Look at my account", Composer()
    hand.view.nodes[3] = node("pane", "Orders", ())
    hand.program = {"name": "Kontor", "exe": "C:\\Apps\\kontor.exe", "kind": kind}
    done = hand.act({"do": "key", "key": "B"})
    assert done["status"] == "declined", done
    assert [card["kind"] for card in cards] == [asked] and shown == [] and hand.view.done == []
    # Moving about is free.
    assert hand.act({"do": "key", "key": "ArrowDown"})["status"] == "ok" and len(cards) == 1
