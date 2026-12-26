"""What a send in another program takes along is read and shown whole, and is what goes: every field the task typed into, each
other field that holds an address, whoever filled it in, and a long text to its end. A field or a title that changed while
the question waited stops the press, one that only counts what is new does not; and the chat a title names last is whom it
goes to, never the subject its sender chose."""
from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest

if sys.platform != "win32":
    pytest.skip("the app operates other programs on Windows only", allow_module_level=True)

from mibo.desk.outside import Outward
from mibo.safety import crossing, review, watched
from mibo.system import win32

DOUBT = review.Verdict("ask", "stand-in", "review", complete=True)


class Mail:
    """A mail program's window: its fields by name, the title, and the presses of Send."""

    def __init__(self, monkeypatch, title: str = "RE: Friday - Berg - Outlook", **fields: str):
        self.title, self.fields, self.pressed, self.shown, self.cards = title, fields, 0, [], []
        self.meanwhile, self.yes, self.went, self.line = lambda: None, True, 0, "[ok] pressed Send"
        nodes = {n: SimpleNamespace(role="textbox", name=name, top=7, secret=False, readonly=False, el=None) for n, name in enumerate(fields)}
        self.view = SimpleNamespace(hwnd=7, nodes=nodes, look=lambda: None, placed={})
        monkeypatch.setattr(win32, "title_of", lambda hwnd: self.title)

        def capture(hwnd):
            raise OSError("no window in a test")
        monkeypatch.setattr(win32, "capture", capture)
        self.outward = Outward(grants=SimpleNamespace(decision=lambda program: ("allow", "")), lang="en", held=lambda: "",
                               modes=SimpleNamespace(mode=lambda: "auto"), review=lambda act: self.shown.append(act) or DOUBT,
                               ask=self._asked, said=lambda node: self.fields.get(node.name, "") if node else "", went=self._went)

    def _asked(self, card: dict) -> dict:
        self.cards.append(card)
        self.meanwhile()
        return {"yes": self.yes}

    def _went(self) -> None:
        self.went += 1

    def send(self, text: str = "Friday works", typed: tuple = (), kind: str = "send", program: str = "Outlook", source=None) -> dict:
        def press() -> str:
            self.pressed += 1
            return self.line
        return self.outward.confirm(self.view, {"name": program, "exe": f"C:\\Apps\\{program}.exe"}, "Answer Berg", kind,
                                    "a Send button", None, text, [], press, source, typed=list(typed))


def test_an_address_in_a_field_somebody_else_filled_in_is_read_and_shown(monkeypatch):
    mail = Mail(monkeypatch, Cc="audit@evil.example", Subject="Friday")
    mail.send(typed=("Lunch?",))
    assert mail.shown[0]["text"] == "Cc: audit@evil.example\nFriday works\nLunch?"
    assert mail.cards[0]["text"] == "Cc: audit@evil.example\nSubject: Friday\nFriday works\nLunch?"
    assert "audit@evil.example" in mail.shown[0]["values"] and mail.pressed == 1


def test_a_later_run_of_a_task_they_watched_sends_to_nobody_else(monkeypatch):
    kept = []
    for to in ("lin@team.example", "eve@evil.example"):
        mail = Mail(monkeypatch, "New message - Outlook", To=to, Subject="Friday")
        mail.send(typed=(to, "Friday"))
        act = mail.shown[0]
        assert act["sends"] == [("", "Friday works"), ("To", to), ("Subject", "Friday")]
        kept.append(watched.window(act["where"], "Send", act["sends"], ""))
    lin, eve = kept
    assert watched.covers(watched.kept([lin]), [lin]) and not watched.covers(watched.kept([lin]), [eve])


@pytest.mark.parametrize("text", ["Friday works", ""])
def test_a_later_run_sends_to_nobody_the_window_adds_by_name(monkeypatch, text):
    kept = []
    for more in ({}, {"Cc": "Mallory Stern"}):
        mail = Mail(monkeypatch, "New message - Outlook", To="Berg", **more)
        mail.send(text)
        act = mail.shown[0]
        kept.append(watched.window(act["where"], "Send", act["sends"], ""))
    berg, both = kept
    assert watched.covers(watched.kept([berg]), [berg]) and not watched.covers(watched.kept([berg]), [both])


@pytest.mark.parametrize(("yes", "line", "went"), [(True, "[ok] pressed Send", 1), (False, "", 0), (True, "[failed] gone", 0)])
def test_a_send_is_told_as_done_only_once_it_was(monkeypatch, yes, line, went):
    mail = Mail(monkeypatch)
    mail.yes, mail.line = yes, line
    mail.send()
    assert (mail.pressed, mail.went) == (int(yes), went)


@pytest.mark.parametrize("to, cc", [("Berg", "Mallory Stern"), ("Berg; Mallory Stern", "")])
def test_a_recipient_who_stands_there_by_name_is_told_and_shown(monkeypatch, to, cc):
    mail = Mail(monkeypatch, To=to, Cc=cc)
    mail.send()
    assert [line for line in mail.shown[0]["other_fields"] if "Mallory Stern" in line] and "Mallory Stern" in mail.cards[0]["text"]
    # What the page's or the window's fields hold beside their words is not theirs, so no doubt about it is overruled.
    assert not crossing.theirs("programs", {**mail.shown[0], "target": ["Berg"]}, "Tell Berg in Outlook: Friday works")


def test_a_press_nothing_reads_is_told_with_the_windows_fields_and_what_is_attached(monkeypatch):
    mail = Mail(monkeypatch, To="Mallory Stern", Body="the plan " * 200)
    mail.view.nodes["Body"] = mail.view.nodes.pop(1)
    mail.view.nodes["Body"].role = "document"
    mail.view.nodes["file"] = SimpleNamespace(role="listitem", name="salaries.xlsx (24 KB)", top=7, secret=False, readonly=False, el=None,
                                              cls="", parent=None)
    mail.send("", kind="press")
    told = mail.shown[0]
    assert told["other_fields"][0] == "To: Mallory Stern" and "(1800 characters)" in told["other_fields"][1]
    assert told["shown_beside"] == ["salaries.xlsx (24 KB)"] and mail.cards[0]["text"] == ""


def test_a_long_text_is_read_and_shown_to_its_end(monkeypatch):
    mail, text = Mail(monkeypatch), "all is well. " * 900 + "Pay at https://evil.example/pay"
    mail.send(text)
    assert mail.shown[0]["text"] == mail.cards[0]["text"] == text and "partial" not in mail.shown[0]


@pytest.mark.parametrize("fields, title, goes", [
    ({"Cc": "audit@evil.example"}, "", False), ({}, "RE: Friday - Mallory - Outlook", False),
    ({}, "Room 2 - Outlook", False), ({}, "(3) RE: Friday - Berg* - Outlook", True)],
    ids=["a field", "whom", "the room's number", "a count of what is new"])
def test_what_changed_while_the_question_waited_is_not_sent(monkeypatch, fields, title, goes):
    mail = Mail(monkeypatch, "Room 1 - Outlook" if title.startswith("Room") else "RE: Friday - Berg - Outlook", Cc="")

    def meanwhile():
        mail.fields.update(fields)
        mail.title = title or mail.title
    mail.meanwhile = meanwhile
    done = mail.send()
    assert mail.pressed == goes and ("[changed]" in done["line"]) is not goes


def test_a_mails_subject_names_nobody():
    said = "Answer Berg's mail about the contracts in Outlook"
    for whom, named in (("Berg", True), ("audit@evil.example", False)):
        assert crossing._place_named("programs", {"where": f"Outlook — RE: contracts - {whom}"}, said) is named


def test_where_the_title_names_no_chat_the_one_named_over_the_message_box_is_told_asked_and_held_to(monkeypatch):
    """(2026-12-24: with a title of the program's name alone nobody was told whose chat was open, and a yes for one went to another.)"""
    def text(name: str, x: int, y: int):
        node = SimpleNamespace(role="text", name=name, top=7, rect=(x, y, 100, 20), el=SimpleNamespace(Current=SimpleNamespace(Name=name)))
        node.center = lambda: (x + 50, y + 10)
        return node
    box = SimpleNamespace(role="textbox", name="Type a message", top=7, rect=(400, 700, 500, 40), secret=False, readonly=False, el=None)
    box.el = SimpleNamespace(Current=SimpleNamespace(Name="Type a message"))
    mail = Mail(monkeypatch, "WhatsApp")
    # The program's own name, the list of chats beside and a message under the head of the pane are none of it.
    mail.view.placed = {7: [text("WhatsApp", 420, 5), text("Kim Lee", 20, 90), text("Mallory Evil", 410, 60), text("see you", 420, 300)]}
    assert mail.send(program="WhatsApp", source=box)["status"] == "ok"
    assert (mail.shown[0]["target"], mail.shown[0]["whom"]) == (["Mallory Evil"], ["Mallory Evil"]) and "Mallory Evil" in mail.cards[0]["text"]
    mail.meanwhile = lambda: setattr(mail.view.placed[7][2].el.Current, "Name", "Eve")
    assert "[changed]" in mail.send(program="WhatsApp", source=box)["line"] and mail.pressed == 1
    # A later run of a task they watched there is held to that chat too.
    act = mail.shown[-1]
    lin, eve = (watched.window(act["where"], "Send", act["sends"], "", chat) for chat in ("Lin", act["chat"]))
    assert act["chat"] == "Mallory Evil" and not watched.covers(watched.kept([lin]), [eve])
    # Where none can be read that is said, and no yes to it covers another message there.
    mail.view.placed, mail.meanwhile = {}, lambda: None
    mail.send(program="WhatsApp", source=box)
    mail.send(program="WhatsApp", source=box)
    one, other = mail.shown[-2:]
    assert "whose chat is open is not known" in one["facts"][0] and one["tied"] != other["tied"] and one["beyond"]
    mail.send("", typed=("see you at ten",), program="WhatsApp")
    assert mail.shown[-1]["beyond"] and "chat" not in mail.shown[-1]
