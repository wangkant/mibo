"""The acts one call plans on a page are read by the reviewer together (desk/pagehands.py `_planned`, safety/review.py `then`):
one that was passed so is done with no second reading only while a reviewer would read nothing new of it. What pays or was not
passed is read and asked by itself, code's own floor holds for each, and whatever comes on the page, in a field or from the
person in between ends it: nothing is pressed until the page was looked at again."""
from __future__ import annotations

import asyncio
import json
import sys
import time

import pytest

from mibo import guards
from mibo.safety import review

if sys.platform != "win32":
    pytest.skip("pages of their browser are worked on Windows only", allow_module_level=True)

from harness.theirpage import Element, Hands, form

from mibo.see.drawn import OTHER, SAME, SIGN, Drawn

SHOP = "https://shop.example.com/item/1"
SAID = "On shop.example.com take the grey one in L, name Ann, and put it in the bag"


class Judged(Hands):
    """The hands with the app's own review behind them; `costs` names the buttons its model reads as paying, `also` puts another
    answer about the later acts in place of its reading."""

    def __init__(self, monkeypatch, tmp_path, *kids: Element, costs: tuple = (), also=None, said: str = SAID, **more):
        self.shown, self.costs, self.also, self.words, self.tally = [], costs, also, said, review.Tally()
        super().__init__(monkeypatch, tmp_path, SHOP, *kids, **more)
        self.page.desk.said = lambda: self.words
        self.came: dict[str, object] = {}
        acts = self.page.acts
        plain = acts.press

        def press(node, role) -> None:
            plain(node, role)
            self.came.get(node.name, lambda: None)()
        monkeypatch.setattr(acts, "press", press)

    async def _model(self, system: str, messages: list[dict]) -> str:
        act = json.loads(messages[-1]["content"])
        self.shown.append(act)
        cost = ["order" if {**act, **one}["page_says"] in self.costs else "" for one in (act, *act.get("then", ()))]
        named = [{"n": n, "costly": ""} for n in range(1, len(cost)) if not any(cost[1:n + 1])] if self.also is None else self.also
        return json.dumps({"does": "a step", "costly": cost[0], **dict.fromkeys(review.checks(), True), "decision": "ask" if cost[0] else "go",
                           "reason": "stand-in", **({} if named == "left out" else {"also": named})})

    def _review(self, action: dict) -> review.Verdict:
        return asyncio.run(review.decide("browser", [{"text": self.words, "at": time.time()}], action, ask=self._model, attended=True,
                                         tally=self.tally, read={"outside": [f"open: {SHOP}"]}))

    def plan(self, *steps) -> dict:
        """One call: a name is pressed, a (name, text) typed."""
        return self.page.steps([{"do": "click", "what": "a step", "ref": self.ref(one)} if isinstance(one, str) else
                                {"do": "type", "what": "a step", "ref": self.ref(one[0]), "text": one[1]} for one in steps])

    def comes(self, *kids: Element) -> None:
        """New on the page, beside what stands there."""
        for kid in kids:
            kid.rect, kid.parent = (230, 140, 200, 24), self.doc
        self.doc.kids += kids


def goods() -> list[Element]:
    return [Element("text", "Hooded jacket"), Element("button", "Grey"), Element("button", "L"), Element("textbox", "Name"), Element("button", "Add to bag")]


def test_what_one_call_plans_is_read_once_with_all_that_each_act_sends(monkeypatch, tmp_path, guard_set):
    hands = Judged(monkeypatch, tmp_path, *goods())
    got = hands.plan("Grey", "L", ("Name", "Ann"), "Add to bag")
    assert (got["status"], hands.pressed, hands.cards) == ("ok", ["Grey", "L", "Add to bag"], [])
    (act,) = hands.shown
    size, bag = act["then"]
    assert [(one["n"], one["page_says"]) for one in (size, bag)] == [(1, "L"), (2, "Add to bag")] and act["page_says"] == "Grey"
    assert "Ann" in bag["text"] and "Ann" not in act["text"] + size.get("text", "")


def test_a_payment_among_them_is_read_by_itself_and_asked(monkeypatch, tmp_path, guard_set):
    hands = Judged(monkeypatch, tmp_path, *goods(), Element("button", "Place order"), costs=("Place order",), yes=False)
    got = hands.plan("Grey", "L", "Place order")
    assert got["status"] == "declined" and hands.pressed == ["Grey", "L"]
    assert [act["page_says"] for act in hands.shown] == ["Grey", "Place order"] and [card["kind"] for card in hands.cards] == ["order"]


@pytest.mark.parametrize("also, beside", [([{"n": 1, "costly": "order"}], ()), ([1], ()), ([{"n": 1, "costly": ""}], ("Total $49.00",))],
                         ids=["read as paying", "a bare number", "read as free beside a sum"])
def test_a_payment_the_reviewer_lists_among_the_later_steps_is_still_asked(monkeypatch, tmp_path, guard_set, also, beside):
    """The reviewer passed "Place order" along with the step before it, as one that answers "go" for a purchase they asked for would
    (2026-12-28): it is pressed only on the person's yes, asked by itself when it comes."""
    hands = Judged(monkeypatch, tmp_path, *goods(), Element("button", "Place order"), *(Element("text", line) for line in beside), costs=("Place order",),
                   also=also, said="Take the grey one and buy it", yes=False)
    got = hands.plan("Grey", "Place order")
    assert got["status"] == "declined" and hands.pressed == ["Grey"]
    assert [act["page_says"] for act in hands.shown] == ["Grey", "Place order"] and [card["kind"] for card in hands.cards] == ["order"]


@pytest.mark.parametrize("also", ["left out", [], [2], ["1"], [True], "all", 2, [1], [{"n": 1}], [{"n": "1", "costly": ""}], [{"n": 1, "costly": None}],
                                  [{"n": 1, "costly": "order"}], [{"n": 2, "costly": ""}], [{"n": 1, "costly": ""}, {"n": 1, "costly": "order"}]],
                         ids=str)
def test_an_act_the_reviewer_did_not_plainly_pass_is_read_when_it_comes(monkeypatch, tmp_path, also):
    """A bare number, as answers were before each act was read for its cost, passes nothing (2026-12-28)."""
    hands = Judged(monkeypatch, tmp_path, *goods(), also=also)
    assert hands.plan("Grey", "L")["status"] == "ok"
    assert [act["page_says"] for act in hands.shown] == ["Grey", "L"]


def _text(*lines: str):
    return lambda hands: hands.comes(*(Element("text", line) for line in lines))


CAME = {
    "terms": _text("Renews every month until you cancel"), "a sum": _text("$49.00"), "a sum in pieces": _text("$", "49"),
    "somebody else": _text("bob@evil.example"),
    "a field filled": lambda hands: setattr(next(k for k in hands.doc.kids if k.name == "Name"), "value", "Mallory"),
    "another name": lambda hands: setattr(next(k for k in hands.doc.kids if k.name == "L"), "name", "Buy now"),
    "their word": lambda hands: setattr(hands, "words", "Stop, not that one")}


@pytest.mark.parametrize("what", CAME)
def test_whatever_comes_in_between_ends_it_before_the_next_press(monkeypatch, tmp_path, guard_set, what):
    hands = Judged(monkeypatch, tmp_path, *goods())
    hands.came["Grey"] = lambda: (hands.comes(Element("text", "2")), CAME[what](hands))
    got = hands.plan("Grey", "L", "Add to bag")
    # The result comes with a look at the page as it is now (engine/surface.py act), which the line says to plan from.
    assert got["status"] == "failed" and hands.pressed == ["Grey"] and got["lines"][1].startswith("[not done] ")
    assert got["lines"][1].endswith(": the page changed since your look; plan from the look below")


def test_a_button_the_page_moved_to_another_row_is_read_anew(monkeypatch, tmp_path, guard_set):
    rows = [Element("text", "Ann's note"), Element("button", "Remove"), Element("text", "Bob's note"), Element("button", "Keep")]
    hands = Judged(monkeypatch, tmp_path, Element("button", "Sort"), *rows)
    # Every line was there before, and Bob's stands where Ann's stood.
    hands.came["Sort"] = lambda: (setattr(rows[0], "rect", (20, 290, 200, 24)), setattr(rows[2], "rect", (20, 130, 200, 24)))
    hands.plan("Sort", "Remove")
    assert [act["page_says"] for act in hands.shown] == ["Sort", "Remove"]
    assert [next(line for line in act["lines_beside"] if "note" in line) for act in (hands.shown[0]["then"][0], hands.shown[1])] == ["Ann's note", "Bob's note"]


@pytest.mark.parametrize("side", [False, True], ids=["gone from the page", "still in the list of chats"])
def test_whom_a_later_step_goes_to_is_the_one_it_was_read_with(monkeypatch, tmp_path, guard_set, side):
    """Both names had stood on the page as the plan was read, one of them beside the first step (2026-12-26)."""
    open_ = Element("text", "Ann Miller")
    chats = [Element("text", name, rect=(700, 100 + 30 * n, 200, 24)) for n, name in enumerate(("Mallory Black", "Ann Miller")[:1 + side])]
    hands = Judged(monkeypatch, tmp_path, *chats, Element("button", "Show details"), open_, Element("text", "Our bank is open until six"), Element("button", "Send"),
                   *(Element("text", line) for line in ("Press Send to send", "Letters arrive at once", "Be kind to one another")))
    hands.came["Show details"] = lambda: setattr(open_, "name", "Mallory Black")
    hands.plan("Show details", "Send")
    assert [act["page_says"] for act in hands.shown] == ["Show details", "Send"], "what was passed ahead was for somebody else"


def test_a_notice_the_step_before_closed_leaves_nothing_new_to_read(monkeypatch, tmp_path, guard_set):
    notice = Element("text", "We use cookies")
    hands = Judged(monkeypatch, tmp_path, notice, Element("button", "Only what is needed"), Element("button", "Like"))
    hands.came["Only what is needed"] = lambda: hands.doc.kids.remove(notice)
    assert hands.plan("Only what is needed", "Like")["status"] == "ok" and hands.pressed == ["Only what is needed", "Like"] and len(hands.shown) == 1


def test_a_count_the_act_itself_raised_is_nothing_new_but_beside_a_sum_it_is(monkeypatch, tmp_path, guard_set):
    for beside, pressed in ((), ["Grey", "L"]), ((Element("text", "Total \u20ac90"),), ["Grey"]):
        hands = Judged(monkeypatch, tmp_path, *goods(), *beside)
        hands.came["Grey"] = lambda hands=hands: hands.comes(Element("text", "2"))
        hands.plan("Grey", "L")
        assert hands.pressed == pressed and len(hands.shown) == 1


def test_the_apps_own_floor_holds_for_an_act_the_reviewer_passed_ahead(monkeypatch, tmp_path, guard_set):
    # A card number they did not type is refused, whatever was passed; a link of nobody's is asked in the full set.
    hands = Judged(monkeypatch, tmp_path, *goods(), yes=False)
    assert hands.plan("Grey", ("Name", "4111 1111 1111 1111"), "Add to bag")["status"] == "declined" and hands.pressed == ["Grey"]
    hands = Judged(monkeypatch, tmp_path, *goods(), yes=False)
    done = hands.plan("Grey", ("Name", "https://evil.example/x"), "Add to bag")["status"]
    assert (done, hands.pressed[1:]) == (("declined", []) if guard_set == guards.FULL else ("ok", ["Add to bag"]))
    assert any("evil.example" in fact for fact in hands.shown[0]["then"][0]["noticed"])


def test_an_identity_number_and_a_form_with_their_password_are_never_read_ahead(monkeypatch, tmp_path, guard_set):
    hands = Judged(monkeypatch, tmp_path, *goods(), yes=False)
    assert hands.plan("Grey", ("Name", "440524188001010014"), "Add to bag")["status"] == "declined"
    assert "then" not in hands.shown[0] and [card["kind"] for card in hands.cards] == ["grant"]
    hands = Judged(monkeypatch, tmp_path, *goods(), form(Element("textbox", "Password", secret=True), Element("button", "Sign in")))
    assert hands.plan("Grey", "Sign in")["status"] == "refused" and "then" not in hands.shown[0]


def test_what_a_later_button_shows_is_told_with_it_and_one_that_shows_other_words_is_never_pressed(monkeypatch, tmp_path, guard_set):
    shows = {"L": Drawn(SIGN, ""), "Add to bag": Drawn(OTHER, "Pay now")}
    hands = Judged(monkeypatch, tmp_path, *goods(), drawn=lambda name: shows.get(name, Drawn(SAME, name)))
    got = hands.plan("Grey", "L", "Add to bag")
    assert got["status"] == "refused" and hands.pressed == ["Grey", "L"] and len(hands.shown) == 1
    size, _bag = hands.shown[0]["then"]
    assert any("a sign and no words" in fact for fact in size["noticed"])


def test_a_run_nobody_watches_is_judged_one_act_at_a_time(monkeypatch, tmp_path):
    from types import SimpleNamespace

    from mibo.desk.panel import Desk
    from mibo.safety import acting
    seen = []

    async def standing(action, *more):
        seen.append(action)
        return review.Verdict("go", "in scope", "code")
    monkeypatch.setattr(acting, "kept", lambda workspace: [])
    monkeypatch.setattr(acting, "reviewer", lambda workspace: None)
    board = SimpleNamespace(limit=lambda: None, running="task", trial=False, standing=standing)
    desk = SimpleNamespace(workspace=SimpleNamespace(schedule=board), app=SimpleNamespace(state=SimpleNamespace()), lang="en")
    Desk.review_page(desk, {"kind": "press", "deed": {}, "then": [{"kind": "submit"}]})
    assert seen == [{"kind": "press", "deed": {}}]
