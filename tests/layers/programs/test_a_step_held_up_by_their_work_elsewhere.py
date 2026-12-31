"""A step on a page held up while the person went on working in another window (desk/pagehands.py `_beside_them`): once they
rest it is done again in place, where nothing of theirs reached its window and the page stands as it stood; otherwise the
call ends and the model plans from the look its result brings (engine/surface.py act)."""
from __future__ import annotations

import sys

import pytest

if sys.platform != "win32":
    pytest.skip("pages of their browser are worked on Windows only", allow_module_level=True)

from harness.theirpage import Element, Hands

from mibo.system import uia

URL = "https://shop.example.com/item/1"
BUSY = "[paused] the person kept using the computer for 10s and this step needs the window in front for a moment; nothing was done"


class Beside(Hands):
    """The hands, whose first press of `held` waits on a person who goes on working (pageacts.Acts._still) and then lets it go on;
    `rested` says whether that pause went on by itself with their window untouched, `meanwhile` what changes on the page then, `came` what
    a press brings on it."""

    def __init__(self, monkeypatch, tmp_path, *kids, held: str = "Add to bag", rested: bool = True, meanwhile=lambda hands: None, came=None, **more):
        super().__init__(monkeypatch, tmp_path, URL, *kids, **more)
        self.waits = 0
        acts, plain = self.page.acts, self.page.acts.press

        def press(node, role) -> None:
            if node.name == held and not self.waits:
                self.waits += 1
                meanwhile(self)
                raise uia.Refused(BUSY)
            plain(node, role)
            (came or {}).get(node.name, lambda hands: None)(self)
        monkeypatch.setattr(acts, "press", press)
        self.page.desk.resumed = lambda: True
        self.page.desk.rested = lambda hwnd: rested and hwnd == self.page.view.hwnd


def goods() -> list[Element]:
    return [Element("text", "Hooded jacket"), Element("button", "Grey"), Element("button", "Add to bag"), Element("button", "Wish list")]


def plan(hands: Hands, *names: str) -> dict:
    return hands.page.steps([{"do": "click", "what": "a step", "ref": hands.ref(name)} for name in names])


def test_a_step_they_only_waited_on_is_done_again_and_the_call_goes_on(monkeypatch, tmp_path):
    hands = Beside(monkeypatch, tmp_path, *goods())
    got = plan(hands, "Grey", "Add to bag", "Wish list")
    assert (got["status"], hands.pressed, hands.waits) == ("ok", ["Grey", "Add to bag", "Wish list"], 1)
    assert len(got["lines"]) == 3 and not any("[paused]" in line or "[look]" in line for line in got["lines"])


def test_what_the_reviewer_passed_along_for_it_stands_for_it_done_again(monkeypatch, tmp_path):
    """The step before it raised a count beside it, so the page changed: only what was passed along lets it be pressed unread."""
    def counted(hands: Hands) -> None:
        count = Element("text", "2", rect=(230, 140, 200, 24))
        count.parent = hands.doc
        hands.doc.kids.append(count)
    hands = Beside(monkeypatch, tmp_path, *goods(), came={"Grey": counted})
    hands.verdict.also = 3
    got = plan(hands, "Grey", "Add to bag")
    assert (got["status"], hands.pressed, hands.waits) == ("ok", ["Grey", "Add to bag"], 1)
    assert [one for one in hands.reviews if "passed" not in one] == hands.reviews[:1]


@pytest.mark.parametrize("how", ["touched", "title", "address"])
def test_a_pause_that_reached_their_window_or_a_page_that_changed_ends_the_call_with_the_look_to_plan_from(monkeypatch, tmp_path, how):
    def meanwhile(hands: Hands) -> None:
        if how == "title":
            hands.doc.name = "Your bag (1)"
        if how == "address":
            hands.doc.value = URL + "?bag=1"
        # The window tells its page anew, as the browser does each time it is read.
        hands.shell.doc = hands.doc
    hands = Beside(monkeypatch, tmp_path, *goods(), rested=how != "touched", meanwhile=meanwhile)
    got = plan(hands, "Grey", "Add to bag", "Wish list")
    assert (got["status"], hands.pressed) == ("failed", ["Grey"])
    assert got["lines"][-1] == "[look] they let you go on: they may have changed something in the window; plan from the look below"
    assert not any("look again" in line.lower() for line in got["lines"])


def test_a_step_held_up_after_a_part_of_it_was_done_is_not_done_again(monkeypatch, tmp_path):
    """Typed, then held up before its Enter: done again, the words added to the field would stand there twice."""
    hands = Beside(monkeypatch, tmp_path, Element("textbox", "Note", value="Hi"), Element("button", "Save"))
    acts, plain = hands.page.acts, hands._write

    def write(*args, **more) -> str:
        got = []
        # Done as the hands do a quiet act, which counts it.
        acts._taken(lambda: got.append(plain(*args, **more)))
        return got[0]

    def key(keys, node) -> None:
        if not hands.waits:
            hands.waits += 1
            raise uia.Refused(BUSY)
        hands.did.append(("key", keys))
    monkeypatch.setattr(acts, "write", write)
    monkeypatch.setattr(acts, "key", key)
    got = hands.page.steps([{"do": "type", "what": "a note", "ref": hands.ref("Note"), "text": " there", "add": True, "submit": True}])
    assert [one for one in hands.did if one[0] in ("write", "key")] == [("write", "Note", " there")]
    assert got["status"] == "failed" and got["lines"][-1] == "[look] they let you go on: they may have changed something in the window; plan from the look below"


def test_the_steps_left_undone_where_the_page_changed_are_counted_for_the_call(monkeypatch, tmp_path):
    """The call ends there with the look its line names, a read after them too (engine/surface.py act)."""
    def counted(hands: Hands) -> None:
        count = Element("text", "2", rect=(230, 140, 200, 24))
        count.parent = hands.doc
        hands.doc.kids.append(count)
    hands = Beside(monkeypatch, tmp_path, *goods(), held="", came={"Grey": counted})
    got = plan(hands, "Grey", "Add to bag", "Wish list")
    assert (got["status"], hands.pressed, got["left"]) == ("ok", ["Grey"], 2)
    assert got["lines"][-1] == "[not done] the 2 step(s) after it: the page changed; plan them from the look below"
    assert plan(hands, "Wish list")["left"] == 0


def test_the_steps_after_one_that_did_not_work_are_planned_from_the_look_below(monkeypatch, tmp_path):
    hands = Hands(monkeypatch, tmp_path, URL, *goods())
    got = hands.page.steps([{"do": "click", "what": "a", "ref": 99}, {"do": "click", "what": "b", "ref": hands.ref("Grey")}])
    assert got["status"] == "failed" and got["lines"][-1] == "[not done] the 1 step(s) after it: it did not work; plan them from the look below"
