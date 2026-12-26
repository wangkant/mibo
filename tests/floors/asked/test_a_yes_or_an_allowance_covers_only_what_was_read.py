"""What lets an act on a site go with no new question covers only what was read of it, through the real reading of the
reviewer's answer (review.decide on a stand-in model): an allowance kept from before for one kind of act lets nothing
through (gate.Allowed), and an answer with a gap (an outage, a field left out, an unknown value, a second object, a name
twice, a nested object) reads no cost, so it is no pass and leaves the act to the person on a card no earlier yes reaches."""
from __future__ import annotations

import json
import time

import pytest

from mibo import review
from mibo.safety.cardwait import UNREAD, costly_read, reaches, reviewed_risk
from mibo.web import gate

SITE = "example.com"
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


# The kinds a site was kept for before the always-allow covered the site's acts: one reading of an act each.
BEFORE = ("send", "comment", "like", "post")


@pytest.mark.parametrize("kept", [[kind] for kind in BEFORE] + [list(BEFORE)], ids=lambda k: "+".join(k))
def test_a_site_kept_from_before_for_one_kind_of_act_lets_no_act_through(tmp_path, kept, guard_set):
    (tmp_path / gate.ALLOW_FILE).write_text(json.dumps({SITE: kept, "shop.example.com": ["act"]}), encoding="utf-8")
    allowed = gate.Allowed(tmp_path)
    assert allowed.decision(SITE) == "" and not allowed.skips(SITE)
    assert allowed.all() == {"shop.example.com": ["act"]}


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
async def test_a_review_with_a_gap_is_no_pass_and_carries_no_yes(reply, guard_set):
    verdict = await judge(reply)({"kind": "submit", "where": SITE, "text": "收到"})
    assert verdict.decision != "go"
    if verdict.down:
        return
    # What it costs is not known: the card is asked on its own, and no yes reaches it.
    card = {"kind": "submit", "skippable": True}
    costly_read(card, {"does": verdict.does, "costly": verdict.costly, "unread": verdict.unread})
    risk = reviewed_risk("act", verdict)
    assert card.get("unread") is True and risk == UNREAD and not reaches("act", risk) and not reaches(risk, risk)


@pytest.mark.parametrize("reply", [GAPS["two objects"], GAPS["a name twice"], GAPS["a nested pass"]],
                         ids=["two objects", "a name twice", "a nested pass"])
def test_a_reviewer_answer_that_is_not_exactly_one_object_is_never_a_pass(reply):
    assert review.parse(reply) is None and review.lenient(reply) is None
