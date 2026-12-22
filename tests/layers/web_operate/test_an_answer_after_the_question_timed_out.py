"""An answer typed after the turn that asked had ended (Operating.keep) reaches the next try of its act alone: a yes
places the order once and only as the question showed it, and anything else ("make it two, then order") is no refusal,
so the act is asked again and never goes on the reviewer's pass. A no given while the turn runs stands for the turn. A
download nobody answered ends the step as waiting, and is not told as refused."""
from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from mibo import guards
from mibo.panels import browser
from mibo.panels.browser import Operating
from mibo.safety import review
from mibo.web import gate, opoutside, opsteps
from mibo.web.operate import Hands

SHOP = "https://shop.example.com"
URL = f"{SHOP}/checkout"
SITE = gate.site_of(URL)
YES, NO, LATE = {"yes": True}, {"yes": False}, {"waiting": "Place order"}


class Shop:
    """The checkout page of a stand-in shop worked over several turns: `facts` is what the button's page says, `reads`
    the reviewer's verdict on any act, `asked` the questions put, `pressed` how often the button went down."""

    def __init__(self, root):
        self.facts = {"text": "Place order", "money": "$20", "fields": [["Quantity", "1"]]}
        self.reads = review.Verdict("ask", "stand-in", "review", costly="order", complete=True)
        self.asked: list[dict] = []
        self.pressed = self.looks = 0
        self.url = URL
        pane = SimpleNamespace(op=None, op_kept=lambda yes: None)
        self.run = Operating(SimpleNamespace(pane=pane, attended=lambda: True), root,
                             SimpleNamespace(home=root, answer_said=lambda ident, state: None))

    def turn(self, *answers: dict, downloads: tuple = ()) -> Hands:
        """A new turn's Hands on the page, with the person's answers to its questions in turn."""
        left = list(answers)

        async def ask(card):
            self.asked.append(card)
            answer = left.pop(0)
            if "waiting" in answer:
                self.run.left = card
            return answer

        async def reviewed(action):
            return self.reads

        async def text():
            self.looks += 1   # the page moves on after each act, so a press again is a second press
            return f"look {self.looks}"

        page = SimpleNamespace(near={}, last={1: ("button", "Place order")}, _evaluate=AsyncMock(return_value=self.url),
                               facts=AsyncMock(side_effect=lambda ident: dict(self.facts)), visible_text=text,
                               secret_unfilled=AsyncMock(return_value=None), alive=AsyncMock(return_value=True),
                               screenshot=AsyncMock(return_value=""), frame_url=lambda ident: None,
                               wait=AsyncMock(return_value="[ok] waited"), goto=AsyncMock(return_value="[ok] opened"))
        return Hands(SimpleNamespace(cdp=AsyncMock()), ask=ask, allowed=self.run.allowed, attended=lambda: True,
                     review=reviewed, page=page, kept=self.run.kept, downloads=lambda: list(downloads))

    async def press(self, hands: Hands) -> dict:
        async def down() -> str:
            self.pressed += 1
            return "[ok] pressed"
        return await hands._outside("submit", "it submits its form (POST)", 1, "Place order", dict(self.facts), self.url,
                                    "", down)

    async def left_waiting(self, yes: bool) -> None:
        """A turn that ended with the question up, answered by the person's next message."""
        assert (await self.press(self.turn(LATE)))["status"] == "waiting"
        assert self.run.keep(yes)
        self.asked.clear()


@pytest.fixture
def shop(tmp_path, monkeypatch) -> Shop:
    monkeypatch.setattr(opoutside, "PRESS_TAIL_S", 0)
    return Shop(tmp_path)


async def test_a_late_yes_places_the_order_once_and_the_next_press_asks(shop):
    await shop.left_waiting(True)
    hands = shop.turn(NO)
    first = await shop.press(hands)
    assert (first["status"], first["kind"], shop.pressed, shop.asked) == ("ok", "order", 1, [])
    assert (await shop.press(hands))["status"] == "declined"
    assert shop.pressed == 1 and [card["kind"] for card in shop.asked] == ["order"]


@pytest.mark.parametrize("change", [{"money": "$40"}, {"fields": [["Quantity", "2"]]}, {"url": f"{SHOP}/gift"},
                                    {"row": "Invoice 1042 Pay"}, {"url": f"{SHOP}/orders/1042/pay"}],
                         ids=("the amount", "a field", "the page", "the item's number", "the order's number"))
async def test_a_late_yes_covers_only_what_its_question_showed(shop, change):
    shop.facts["row"], shop.url = "Invoice 1041 Pay", f"{SHOP}/orders/1041/pay"
    await shop.left_waiting(True)
    shop.url = change.get("url", shop.url)
    shop.facts.update(change)
    # Not even on the reviewer's pass.
    shop.reads = review.Verdict("go", "stand-in", "review", complete=True)
    assert (await shop.press(shop.turn(NO)))["status"] == "declined"
    assert shop.pressed == 0 and len(shop.asked) == 1


@pytest.mark.parametrize("row, status", [("ask", "ok"), ("deny", "declined")])
async def test_a_late_yes_is_spent_on_a_site_asked_every_time_and_never_on_one_never_allowed(shop, row, status):
    await shop.left_waiting(True)
    shop.run.allowed.table.put({"kind": "site", "key": SITE, "decision": row, "by": "settings"})
    assert (await shop.press(shop.turn()))["status"] == status
    assert shop.pressed == (status == "ok") and shop.asked == []


@pytest.mark.parametrize("decision", ["ask", "go"])
async def test_a_correction_typed_for_a_waiting_question_is_asked_again_as_it_now_is(shop, decision):
    await shop.left_waiting(False)
    shop.facts["fields"] = [["Quantity", "2"]]
    shop.reads = review.Verdict(decision, "stand-in", "review", costly="order" if decision == "ask" else "",
                                complete=True)
    assert (await shop.press(shop.turn(YES)))["status"] == "ok"
    ((card,),) = [shop.asked]
    assert shop.pressed == 1 and "2" in card["text"]


async def test_a_late_yes_does_not_carry_what_was_typed_beside_the_form_since(shop):
    await shop.left_waiting(True)
    hands = shop.turn(NO)
    hands.typed.append({"text": "ring the bell", "field": "Note", "site": SITE, "node": 9, "before": "", "out": False})
    assert (await shop.press(hands))["status"] == "declined"
    assert shop.pressed == 0 and len(shop.asked) == 1


async def test_a_change_is_still_asked_after_the_reviewer_could_not_be_reached(shop):
    await shop.left_waiting(False)
    hands = shop.turn(NO)
    shop.reads = SimpleNamespace(down="again")
    assert (await shop.press(hands))["status"] == "review_down"
    shop.reads = review.Verdict("go", "stand-in", "review", complete=True)
    assert (await shop.press(hands))["status"] == "declined"
    assert shop.pressed == 0 and len(shop.asked) == 1


@pytest.mark.parametrize("turn, spent", [("their yes", True), ("a later one", False)])
async def test_a_late_yes_is_gone_with_the_turn_it_was_typed_for(shop, tmp_path, monkeypatch, turn, spent):
    monkeypatch.setattr(browser.acting, "asked", lambda workspace: [])
    doing = tmp_path / "runtime" / "desktop" / "chat-doing.json"
    doing.parent.mkdir(parents=True)
    doing.write_text(json.dumps({"conversation": "main", "turn": "their yes"}), encoding="utf-8")
    await shop.left_waiting(True)
    # That turn may do nothing in the browser, so nothing there ends with it.
    doing.write_text(json.dumps({"conversation": "main", "turn": turn}), encoding="utf-8")
    hands = shop.turn(NO)
    hands.steps = AsyncMock(return_value={"status": "ok"})
    shop.run.places[1] = hands
    await shop.run.place_act({"id": 1, "url": URL}, [], "en", "")
    assert (await shop.press(hands))["status"] == ("ok" if spent else "declined")
    assert shop.pressed == spent


async def test_a_no_while_the_turn_runs_stands_for_the_turn(shop):
    hands = shop.turn(NO)
    assert [(await shop.press(hands))["status"] for _ in range(2)] == ["declined", "declined"]
    assert len(shop.asked) == 1 and shop.pressed == 0


def held(n: int) -> tuple[dict, list[dict]]:
    """The request a press of Pay sends to the shop, held."""
    return ({"requestId": f"r{n}", "resourceType": "XHR", "frameId": "f",
             "request": {"url": f"{SHOP}/api/pay", "method": "POST", "hasPostData": True,
                         "postData": json.dumps({"amount": 20})}},
            [{"watch": True, "button": "Pay", "field": "", "out": False, "text": "", "sites": {SITE}}])


@pytest.mark.parametrize("guard_set", guards.SETS, indirect=True)
async def test_a_request_held_for_a_question_answered_late_with_a_change_is_asked_again(shop, guard_set):
    hands = shop.turn(LATE)
    hands._holding = [held(1)]
    assert (await hands.act({"do": "wait"}))["status"] == "waiting"
    shop.run.keep(False)
    shop.asked.clear()
    shop.reads = review.Verdict("go", "stand-in", "review", complete=True)
    hands = shop.turn(NO)
    for n in (2, 3):
        hands._holding = [held(n)]
        assert (await hands.act({"do": "wait"}))["status"] == "declined"
    # The change was asked; the no given to that while the turn runs is not asked again.
    assert len(shop.asked) == 1
    assert {call.args[0] for call in hands.tab.cdp.call_args_list} == {"Fetch.failRequest"}


async def test_a_pages_own_question_answered_late_with_a_change_is_asked_again(shop):
    async def confirm(hands):
        return await hands._card("dialog", "", "", "Order 1 book?", "the page's own confirm",
                                 review={"text": "Order 1 book?", "page_says": "Order 1 book?"})
    assert "waiting" in await confirm(shop.turn(LATE))
    shop.run.keep(False)
    shop.asked.clear()
    shop.reads = review.Verdict("go", "stand-in", "review", complete=True)
    hands = shop.turn(NO)
    assert [(await confirm(hands))["yes"] for _ in range(2)] == [False, False] and len(shop.asked) == 1


async def test_a_late_yes_to_are_you_sure_covers_the_row_it_was_asked_of(shop):
    shop.facts, shop.url = {"row": "Invoice 1041"}, f"{SHOP}/invoices"
    shop.reads = review.Verdict("ask", "stand-in", "review", costly="delete", complete=True)

    async def confirm(hands):
        hands._asked = {"type": "confirm", "words": "Are you sure?", "kind": "dialog"}
        return (await hands._answered({"do": "wait", "id": 1}, {"line": ""}))["status"]
    for row, answers, ended, asked in (("Invoice 1041", (), "ok", 0), ("Invoice 1042", (NO,), "declined", 1)):
        shop.facts["row"] = "Invoice 1041"
        assert await confirm(shop.turn(LATE)) == "waiting"
        shop.run.keep(True)
        shop.asked.clear()
        shop.facts["row"] = row
        assert await confirm(shop.turn(*answers)) == ended and len(shop.asked) == asked


async def test_going_to_a_site_asked_about_takes_the_late_answer_the_same_way(shop, monkeypatch):
    monkeypatch.setattr(opsteps.guards, "older", lambda name: SimpleNamespace(
        new_site=lambda hands, site, url: hands._go_read(site, url)))
    shop.run.allowed.table.put({"kind": "site", "key": gate.site_of("https://maps.example.org"), "decision": "ask", "by": "settings"})
    there, elsewhere = "https://maps.example.org/a", "https://maps.example.org/b"

    async def go(hands, url):
        return (await hands._navigate({"do": "go", "url": url}))["status"]
    assert await go(shop.turn(LATE), there) == "waiting"
    shop.run.keep(True)
    # Another address of the site is another question; the one asked about opens once.
    hands = shop.turn(NO)
    assert await go(hands, elsewhere) == "declined"
    await shop.run.place_done(False)
    assert await go(shop.turn(LATE), there) == "waiting"
    shop.run.keep(True)
    shop.asked.clear()
    assert await go(shop.turn(), there) == "ok" and shop.asked == []
    assert await go(shop.turn(LATE), there) == "waiting"
    shop.run.keep(False)
    assert await go(shop.turn(YES), there) == "ok"


async def test_a_download_nobody_answered_is_waiting_and_saved_when_started_again_on_their_yes(shop, tmp_path):
    answered: list[bool] = []
    want = {"path": str(tmp_path / "report.pdf"), "bytes": 2048, "answer": answered.append}
    ended = await shop.turn(LATE, downloads=(want,)).act({"do": "wait"})
    assert (ended["status"], ended["kind"], answered) == ("waiting", "download", [False])
    assert "[waiting]" in ended["line"] and "said no" not in ended["line"]
    shop.run.keep(True)
    done = await shop.turn(downloads=(want,)).act({"do": "wait"})
    assert done["status"] == "ok" and answered == [False, True]
