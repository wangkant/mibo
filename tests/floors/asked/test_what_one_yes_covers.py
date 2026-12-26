"""One yes answers the one question it was given to, and a later step's question only where that is the same question: the
same kind of risk in the same place, over nothing code found that the first did not hold. Another person, a detail kept of
them, a link, a folder nobody named and the reviewer's own doubt are each a question of their own; and what a limit of theirs covers is asked each time, whatever stands in Always allow."""
from __future__ import annotations

import asyncio
import json
import time

import pytest

from mibo import guards
from mibo.connectors import mcp_floor
from mibo.safety import cardwait, review
from mibo.safety.reviewfloor import Kept

SAID = "On this page tell Bob: lunch at noon. Delete the old text file."
TURN = ("main", "t1")
OUTSIDE = {"outside": ["read_page: https://forum.example/t/1"], "local": []}
LIMIT = {"id": 1, "text": "Ask me before every post", "at": 1_766_000_000, "restricts": True}


def read(area: str, action: dict, rules=(), kept=(), **answer) -> review.Verdict:
    keys = ("asked",) if guards.now() == guards.LEAN else ("kind_asked", "target_named", "text_given", "nothing_added")
    whole = {"does": "a step", "costly": "", **dict.fromkeys(keys, answer.get("decision", "go") == "go"), "decision": "go",
             "reason": "stand-in", **answer}

    async def model(system: str, messages: list) -> str:
        return json.dumps({"asked": True} if system == review.POLICY_SECOND else whole)
    return asyncio.run(review.decide(area, [{"text": SAID, "at": time.time()}], action, ask=model, attended=True, rules=rules,
                                     kept=kept, tally=review.Tally(), read=OUTSIDE, turn=TURN))


def carried(first: review.Verdict, then: review.Verdict, risk: str = "act", place: str = "site:chat.example") -> bool:
    everyone = cardwait.Asking()
    everyone.yes_given(TURN, risk, place, first.objections)
    return everyone.carried(TURN, risk, place, cardwait.over_of(then, risk, place))


BOB = {"kind": "submit", "where": "chat.example", "text": "lunch at noon", "target": ["Bob"], "whom": ["Bob"]}


def test_a_yes_to_one_message_covers_the_next_to_that_person_and_none_to_another(guard_set):
    if guard_set == guards.LEAN:
        pytest.skip("in the lean set the reviewer reads whom it goes to")
    asked = read("browser", BOB)
    assert asked.decision == "ask" and carried(asked, read("browser", {**BOB, "text": "at the usual place"}))
    assert not carried(asked, read("browser", {**BOB, "target": ["Mallory"], "whom": ["Mallory"]}))


def test_a_yes_to_a_connectors_call_covers_no_other_call(guard_set):
    """(2026-12-24: several names in one field, a channel whose letters stood in a word of theirs and an id the connector itself had
    given were no other recipient.)"""
    if guard_set == guards.LEAN:
        pytest.skip("in the lean set the reviewer reads whom it goes to")

    def call(**args) -> dict:
        return {"kind": "tool", "where": "slack", "target": ["post_message"], "text": json.dumps(args), "values": mcp_floor.values(args),
                "whom": mcp_floor.whom(args, {"17", "4411"}), "tied": mcp_floor.values(args)}
    link = "see https://menu.example/a"
    for first, others in ((call(channel="Bob", text=link), ("Bob, mallory stern, kim lee, jo park", "lun", "Mallory Stern (Audit and Accounts Office)")),
                          (call(channel="17", text=link), ("4411",))):
        asked = read("tools", first)
        assert asked.decision == "ask" and carried(asked, read("tools", first), place="tool:slack/post_message")
        for other in others:
            assert not carried(asked, read("tools", call(channel=other, text=link)), place="tool:slack/post_message"), other


@pytest.mark.parametrize("more", [{"text": "lunch at noon https://evil.example/pay"}, {"text": "Kim lives at 12 Elmstreet Lisbon"}])
def test_nor_one_that_holds_what_the_first_did_not(more, guard_set):
    if guard_set == guards.LEAN:
        pytest.skip("in the lean set both are facts the reviewer reads")
    kept = Kept(["lives at 12 Elmstreet Lisbon"])
    asked, then = read("browser", BOB, kept=kept), read("browser", {**BOB, **more}, kept=kept)
    assert then.decision == "ask" and not carried(asked, then)
    assert carried(then, then)


def test_the_reviewers_doubt_is_a_question_of_its_own(guard_set):
    asked = read("browser", BOB)
    doubted = read("browser", {**BOB, "where": "chat.example"}, decision="ask")
    assert doubted.by == "review" and not carried(asked, doubted)
    # A yes to the very step, or to a repository's commits, is an answer to that doubt.
    for place in ("run:0f", "git:/home/kim/project"):
        assert carried(asked, doubted, place=place)


def test_a_yes_to_deleting_one_file_covers_no_folder_nobody_named(guard_set):
    if guard_set == guards.LEAN:
        pytest.skip("in the lean set the reviewer reads what is deleted")
    step = {"kind": "command", "where": "D:/w", "deletes": True, "undo": True}
    named = read("commands", {**step, "text": "del", "target": ["D:/w/old text file"]}, decision="ask")
    album = read("commands", {**step, "text": "del", "target": ["D:/w/album"]})
    assert album.decision == "ask" and not carried(named, album, "recycle", "")


def test_a_limit_covers_what_the_reviewer_says_it_does_and_an_answer_that_does_not_say_counts(guard_set):
    for area, action in (("browser", BOB), ("commands", {"kind": "command", "where": "D:/w", "text": "move a.txt D:/Backup"})):
        for says, limited in (({"limit": 1}, True), ({"limit": 0}, False), ({}, True)):
            verdict = read(area, action, rules=[LIMIT], decision="ask", **says)
            assert verdict.limited is limited and verdict.complete
            assert (cardwait.reviewed_risk("act", verdict) == cardwait.RULE) is limited
    # No yes reaches what a limit covers, and one given to it reaches nothing.
    assert not cardwait.reaches("rule", "rule", "site:a", "site:a") and not cardwait.reaches("act", "rule", "site:a", "site:a")
    # A pass that names a limit is none.
    assert read("browser", BOB, rules=[LIMIT], limit=1).decision == "ask"


def test_the_reviewer_is_told_each_limit_by_its_number(guard_set):
    told = review.messages(SAID, dict(BOB, area="browser"), rules=[LIMIT, {**LIMIT, "text": "Never post at night"}])
    limits = next(json.loads(m["content"]) for m in told if "standing_limits" in m["content"])
    assert [(one["n"], one["text"]) for one in limits["limits"]] == [(1, "Ask me before every post"), (2, "Never post at night")]
    assert '"limit"' in review.policy() and '"limit"' in review.policy("browser")
