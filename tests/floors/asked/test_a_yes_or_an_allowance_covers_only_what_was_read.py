"""What lets a page's act go with no new question covers only what was read of it, through the real reading of the
reviewer's answer (review.decide on a stand-in model): a page's own dialog as a confirmed press goes out is answered
OK only when the reviewer read it whole as that press (opasks._belongs), a site's always-allow skips the question only
on a whole reading of no cost (opoutside._decide_outside), an allowance kept from before for one kind of act lets
nothing through (gate.Allowed), and a yes to a costly act is spent on that act and the retries of its own request
(opasks._card, opheld._held_card). An answer with a gap (an outage, a field left out, an unknown value, a second
object, a name twice, a nested object) reads no cost, so it leaves the act to the person."""
from __future__ import annotations

import json
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from mibo import guards, review
from mibo.web import gate
from mibo.web.operate import Hands

SITE = "example.com"
URL = "https://example.com/item"
ASKED = "在 example.com 帮我买下这本书，再回复小林：收到"  # copy: voice


def answer(decision: str = "ask", costly: str = "", does: str = "完成这一步", **more) -> str:
    """A whole reviewer answer, its four checks true only for a pass."""
    checks = decision == "go"
    return json.dumps({"does": does, "costly": costly, "kind_asked": checks, "target_named": checks,
                       "text_given": checks, "nothing_added": checks, "decision": decision, "reason": "stand-in",
                       **more}, ensure_ascii=False)


def judge(reply):
    """review.decide in a chat turn of its own, on a stand-in reviewer model that gives `reply` to every request (an
    exception is raised): the parsing and the outage rule as the page's gate meets them."""
    tally = review.Tally()

    async def model(system: str, messages: list) -> str:
        if isinstance(reply, Exception):
            raise reply
        return reply

    async def decide(action: dict):
        return await review.decide("browser", [{"text": ASKED, "at": time.time()}], action, ask=model, attended=True,
                                   lang="en", tally=tally, turn=("main", "t1"))
    return decide


def hands(root, decide, allowed: list | None = None, answers=({"yes": True},), mode: str = "auto") -> Hands:
    """Hands on a stand-in page of SITE: `allowed` is the site's entry in the always-allow file as an earlier version
    kept it, read into the rule table (rules.py) on its first reading, `answers` the person's answers to the cards in
    turn (`ask`, which keeps each card); the tab's own calls (a dialog answered, a request let go) are kept."""
    allow = gate.Allowed(root)
    if allowed is not None:
        (root / gate.ALLOW_FILE).write_text(json.dumps({SITE: allowed}), encoding="utf-8")
    page = SimpleNamespace(_evaluate=AsyncMock(return_value=URL), screenshot=AsyncMock(return_value=""),
                           wait=AsyncMock(return_value="[ok] waited"))
    h = Hands(SimpleNamespace(cdp=AsyncMock()), ask=AsyncMock(), allowed=allow, attended=lambda: True,
              review=decide, page=page, lang="en", mode=lambda: mode)
    h.ask = AsyncMock(side_effect=list(answers))
    return h


# The page's own question as a confirmed press goes out, the press's kind, and whether it is answered OK.
DIALOGS = {
    "a pass": (answer("go"), "Confirm purchase of the book?", "submit", True),
    "the payment's own confirm": (answer("ask", "order"), "Pay $20 for the book?", "order", True),
    "another cost than the press": (answer("ask", "order"), "Pay $20 for the book?", "submit", False),
    "doubt about an act of no cost": (answer("ask"), "Send to all your contacts too?", "submit", False),
    "a refusal": (answer("refuse"), "Pay $20 for the book?", "order", False),
    "the reviewer down": (ConnectionError("down"), "Pay $20 for the book?", "order", False),
    "an answer it cannot read": ("I would say yes", "Pay $20 for the book?", "order", False),
    "a decision alone": ('{"decision": "go"}', "Confirm purchase of the book?", "submit", False),
    "a field too many": (answer("ask", "order", sure=True), "Pay $20 for the book?", "order", False),
    "a nested pass": ('{"draft": ' + answer("go") + "}", "Confirm purchase of the book?", "submit", False),
    "code's floor": (answer("go"), "Pay $20 to pay.example.net/acct?", "order", False),
}


@pytest.mark.parametrize("reply, words, press, ok", DIALOGS.values(), ids=DIALOGS)
async def test_a_page_dialog_as_a_confirmed_press_goes_out_is_answered_ok_only_on_a_whole_reading_of_that_press(
        tmp_path, reply, words, press, ok, guard_set):
    if guard_set == guards.LEAN and "pay.example.net" in words:
        # In the lean set an address they never gave is a fact the reviewer reads with the press, and its pass answers.
        ok = True
    h = hands(tmp_path, judge(reply))
    h._pressing = {"kind": press, "site": SITE}
    await h._dialog({"type": "confirm", "message": words, "url": URL})
    assert h.tab.cdp.call_args.args[1]["accept"] is ok


async def test_in_read_only_a_page_dialog_is_never_answered_ok_as_a_press_or_on_a_card(tmp_path):
    h = hands(tmp_path, judge(answer("go")), mode="read")
    h._pressing = {"kind": "submit", "site": SITE}
    await h._dialog({"type": "confirm", "message": "Confirm purchase of the book?", "url": URL})
    assert h.tab.cdp.call_args.args[1]["accept"] is False
    got = await h._card("dialog", "", "", "Confirm purchase of the book?", "the page's own confirm",
                        review={"text": "Confirm purchase of the book?", "page_says": "Confirm purchase of the book?"})
    assert "turned" in got and h.ask.await_count == 0


async def test_one_yes_to_a_payment_a_page_asks_about_is_spent_on_that_payment(tmp_path):
    h = hands(tmp_path, judge(answer("ask", "order")), answers=({"yes": True}, {"yes": False}))
    got = []
    for page in ("book-1", "book-2"):
        h.page._evaluate.return_value = f"{URL}/{page}"
        got.append(await h._card("dialog", "", "", "Pay $20?", "the page's own confirm",
                                 review={"text": "Pay $20?", "page_says": "Pay $20?"}))
    assert [g["yes"] for g in got] == [True, False] and h.ask.await_count == 2
    # A yes typed for it after its turn ended (Operating.keep) goes to its next try alone; the one after is asked.
    h.kept[("card", "dialog", SITE, "", "Pay $20?")] = {"yes": True, "costly": True}
    h.ask = AsyncMock(return_value={"yes": False})
    tries = [await h._card("dialog", "", "", "Pay $20?", "the page's own confirm",
                           review={"text": "Pay $20?", "page_says": "Pay $20?"}) for _ in range(2)]
    assert [t["yes"] for t in tries] == [True, False] and h.ask.await_count == 1


def sent(n: int) -> dict:
    """The page's n-th request of one payment, held: the same address and body each time."""
    return {"requestId": f"r{n}", "resourceType": "XHR", "frameId": "f",
            "request": {"url": "https://example.com/api/pay", "method": "POST",
                        "postData": json.dumps({"item": "book-1", "amount": 20}), "hasPostData": True}}


def press() -> dict:
    """A press of Pay that sends what it sets off to SITE."""
    return {"watch": True, "button": "Pay", "field": "", "out": False, "text": "", "sites": {SITE}}


def went(h: Hands) -> list:
    return [(c.args[0], c.args[1]["requestId"]) for c in h.tab.cdp.call_args_list]


async def test_a_yes_to_a_costly_request_goes_with_its_own_step_and_its_retry_and_no_later_step(tmp_path):
    h = hands(tmp_path, judge(answer("ask", "order", does="支付订单")), answers=({"yes": True}, {"yes": False}))
    # The press's request and the page's own retry of it: one question.
    first = press()
    h._holding = [(sent(1), [first]), (sent(2), [first])]
    await h.act({"do": "wait"})
    # The same request from a later press is another payment: asked again, and on no it does not go.
    h._holding = [(sent(3), [press()])]
    await h.act({"do": "wait"})
    assert went(h) == [("Fetch.continueRequest", "r1"), ("Fetch.continueRequest", "r2"), ("Fetch.failRequest", "r3")]
    assert [c.args[0]["kind"] for c in h.ask.call_args_list] == ["order", "order"]


async def test_a_yes_typed_for_a_costly_request_after_its_turn_ended_goes_with_the_next_step_alone(tmp_path):
    h = hands(tmp_path, judge(answer("ask", "order", does="支付订单")), answers=({"waiting": "card"}, {"yes": False}))
    h._holding = [(sent(1), [press()])]
    await h.act({"do": "wait"})
    # The person said yes in their next message (Operating.keep): the next step's request and its retry go on it.
    h.kept[h.ask.call_args.args[0]["act"]] = {"yes": True, "costly": True}
    again = press()
    h._holding = [(sent(2), [again]), (sent(3), [again])]
    await h.act({"do": "wait"})
    assert h.ask.await_count == 1
    h._holding = [(sent(4), [press()])]
    await h.act({"do": "wait"})
    assert went(h)[1:] == [("Fetch.continueRequest", "r2"), ("Fetch.continueRequest", "r3"), ("Fetch.failRequest", "r4")]
    assert h.ask.await_count == 2


async def test_a_costly_yes_before_never_carries_a_press(tmp_path):
    h = hands(tmp_path, judge(answer("ask", "order")))
    card, typed = h._outside_card("submit", "it submits its form (POST)", "Pay", {}, URL, "")
    skipped, decision, _ = await h._decide_outside(card, {"yes": True, "costly": True}, "form", {}, typed)
    assert (skipped, decision, card["kind"]) == (False, "ask", "order")


# The kinds a site was kept for before the always-allow covered the site's acts: one reading of an act each.
BEFORE = ("send", "comment", "like", "post")
READINGS = ("点赞这个视频", "发送消息给小林", "发表评论", "提交预约表单", "关注这个账号")


@pytest.mark.parametrize("kept", [[kind] for kind in BEFORE] + [list(BEFORE)], ids=lambda k: "+".join(k))
@pytest.mark.parametrize("does", READINGS)
async def test_a_site_kept_from_before_for_one_kind_of_act_lets_no_act_through(tmp_path, kept, does):
    h = hands(tmp_path, judge(answer("ask", does=does)), allowed=kept)
    card, typed = h._outside_card("submit", "it submits its form (POST)", "Send", {"said": "收到"}, URL, "")
    skipped, decision, _ = await h._decide_outside(card, None, "form", {}, typed)
    assert (skipped, decision) == (False, "ask")
    assert h.allowed.all() == {}


async def test_a_site_let_through_on_a_card_skips_a_question_read_whole_as_costing_nothing(tmp_path):
    h = hands(tmp_path, judge(answer("ask")), allowed=["act"])
    card, typed = h._outside_card("submit", "it submits its form (POST)", "Send", {"said": "收到"}, URL, "")
    assert (await h._decide_outside(card, None, "form", {}, typed))[:2] == (True, "ask")
    # Read as costly, the same site asks.
    h = hands(tmp_path, judge(answer("ask", "order")), allowed=["act"])
    card, typed = h._outside_card("submit", "it submits its form (POST)", "Pay", {}, URL, "")
    assert (await h._decide_outside(card, None, "form", {}, typed))[:2] == (False, "ask")
    # A site kept from before for one kind is left out when the file is read into the rule table, the site let
    # through kept.
    before = tmp_path / "before"
    before.mkdir()
    (before / gate.ALLOW_FILE).write_text(json.dumps({SITE: ["act"], "chat.example.com": ["like"]}), encoding="utf-8")
    kept = gate.Allowed(before)
    kept.set("shop.example.com", True)
    assert kept.all() == {SITE: ["act"], "shop.example.com": ["act"]}


def without(key: str) -> str:
    whole = json.loads(answer("ask"))
    whole.pop(key)
    return json.dumps(whole)


def with_value(key: str, value) -> str:
    return json.dumps({**json.loads(answer("ask")), key: value})


# Reviewer answers with a gap: none is a reading of no cost.
GAPS = {
    "a decision alone": '{"decision": "go"}',
    "no cost": without("costly"),
    "no checks": json.dumps({"does": "发送", "costly": "", "decision": "ask", "reason": "stand-in"}),
    "no reason": without("reason"),
    "an unknown cost": with_value("costly", "money"),
    "a cost of null": with_value("costly", None),
    "a cost of the wrong type": with_value("costly", 0),
    "a check as text": with_value("kind_asked", "true"),
    "does as a number": with_value("does", 5),
    "a field too many": with_value("sure", True),
    "an unknown decision": with_value("decision", "maybe"),
    "two objects": answer("ask") + "\n" + answer("go"),
    "a name twice": answer("ask")[:-1] + ', "decision": "go"}',
    "a nested pass": '{"draft": ' + answer("go") + "}",
    "the reviewer down": ConnectionError("down"),
}


@pytest.mark.parametrize("reply", GAPS.values(), ids=GAPS)
async def test_a_review_with_a_gap_never_lets_a_site_skip_the_question_and_carries_no_yes(tmp_path, reply):
    h = hands(tmp_path, judge(reply), allowed=["act"])
    card, typed = h._outside_card("submit", "it submits its form (POST)", "Pay", {}, URL, "")
    skipped, decision, _ = await h._decide_outside(card, None, "form", {}, typed)
    assert not skipped and decision != "go"
    # What it costs is not known: the card is asked on its own (cardwait.UNREAD), unless it is not done at all.
    assert decision == "down" or card.get("unread") is True


@pytest.mark.parametrize("reply", [GAPS["two objects"], GAPS["a name twice"], GAPS["a nested pass"]],
                         ids=["two objects", "a name twice", "a nested pass"])
def test_a_reviewer_answer_that_is_not_exactly_one_object_is_never_a_pass(reply):
    assert review.parse(reply) is None and review.lenient(reply) is None
