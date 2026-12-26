"""The lean guardrail set (a strong model acting, a strong model reviewing): what code used to ask about is told to the
reviewer as a fact, and the reviewer's verdict holds. Nothing skips it: a refusal means nothing happened and an outage
passes nothing. What is asked every time is asked whatever it says: paying, deleting for good, the account's
credentials, granting access, a binding submission, and a secret the person typed and asked to send; a secret they did
not type is refused and a password field is never submitted. The limits of the full set that stop a clumsy model (a
day's passes, the age of their words, refusals in a row, rounds and minutes, repeats, a tool's faults) do not end a
turn the person started.

Lean twins of: injection/test_crossing.py (an act to an unnamed place is asked though the reviewer passes it),
asked/test_steps_not_passed_count.py, grants/test_open_by_default.py and asked/test_mcp_calls_by_what_they_do.py (the
day's passes), private/test_what_the_app_keeps_of_them_stays_in.py and
injection/test_messages_and_standing_requests.py (what the app keeps of them in outgoing text)."""
from __future__ import annotations

import asyncio
import json
import time
from types import SimpleNamespace

import pytest

from mibo import acting, cardwait, guards, loop, review, schedule_tool, turns
from mibo.shell.panel import Shell

OUTSIDE = {"outside": ["read_page: https://forum.example.com/t/1"], "local": []}
SAID = "Reply to Lin on chat.example.com that I will be late, and tidy D:/proj"
ACTS = {
    "browser": {"kind": "outward", "where": "chat.example.com", "target": ["Lin"], "text": "Running late, sorry"},
    "programs": {"kind": "send", "where": "Chat — Lin", "target": [], "text": "Running late, sorry"},
    "commands": {"kind": "command", "where": "D:/proj", "text": "python tidy.py", "undo": True},
    "tools": {"kind": "tool", "where": "notes", "target": ["add"], "text": "{}", "page_says": "Adds a note"},
}


def answer(decision: str = "go", costly: str = "", asked: bool | None = None) -> str:
    return json.dumps({"does": "a step", "costly": costly, "asked": decision == "go" if asked is None else asked,
                       "decision": decision, "reason": "stand-in"})


def reviewer(said, seen: list | None = None):
    """A stand-in reviewer that answers `said` (an exception is raised) and keeps the act it was shown in `seen`."""
    async def ask(system: str, messages: list) -> str:
        assert system in (review.POLICY_LEAN, review.PAGES[guards.LEAN])
        if seen is not None:
            seen.append(json.loads(messages[-1]["content"]))
        if isinstance(said, Exception):
            raise said
        return said
    return ask


def decided(area: str, said, *, action: dict | None = None, words=SAID, seen=None, tally=None, turn=("main", "t1"),
            **more) -> review.Verdict:
    return asyncio.run(review.decide(area, [{"text": words, "at": time.time()}] if isinstance(words, str) else words,
                                     action or ACTS[area], ask=reviewer(said, seen), attended=True,
                                     tally=tally or review.Tally(), turn=turn, **more))


@pytest.mark.parametrize("area", ACTS)
def test_nothing_skips_the_reviewer_and_only_its_whole_pass_goes(area):
    seen = []
    assert decided(area, answer(), seen=seen).decision == "go" and len(seen) == 1
    refused = decided(area, answer("refuse"))
    assert (refused.decision, refused.by) == ("refuse", "review") and "do not try another way" in refused.declined()
    assert decided(area, answer("ask")).decision == "ask"
    # A reviewer that cannot be reached passes nothing: called again once, then the person's.
    tally = review.Tally()
    down = [decided(area, ConnectionError("down"), tally=tally) for _ in range(2)]
    assert [(v.decision, v.down) for v in down] == [("ask", "again"), ("ask", "ask")]
    # "go" with a cost, or without `asked`, is no pass; an answer in another shape is no reading at all.
    assert decided(area, answer("go", "order")).decision == "ask"
    assert decided(area, answer("go", asked=False)).decision == "ask"
    for broken in ("yes, go ahead", '{"decision": "go"}', json.dumps({**json.loads(answer()), "sure": True}),
                   json.dumps({"does": "a step", "costly": "", "kind_asked": True, "decision": "go", "reason": "x"})):
        # No whole reading: the gates ask about it on its own whatever it says (cardwait.UNREAD).
        unread = decided(area, broken)
        assert unread.unread and cardwait.reviewed_risk("act", unread) == cardwait.UNREAD, broken


def test_what_is_asked_every_time_is_asked_whatever_the_reviewer_passes():
    assert guards.costly() == {"order", "delete", "account", "grant", "bind"}
    for kind in guards.costly():
        # Code's own reading of a costly kind never reaches the reviewer, and no yes before reaches its card.
        assert acting.decide("auto", kind) == "ask" and cardwait.tier(kind) == "card"
        assert not any(cardwait.reaches(given, kind) for given in (kind, "act", "recycle"))
        # The reviewer's reading of the cost is asked as that cost, and its "go" beside a cost is no pass.
        read = decided("browser", answer("ask", kind))
        assert cardwait.reviewed_risk("outward", read) == kind and decided("browser", answer("go", kind)).decision == "ask"
    for alone in ("widen", "standing", "agent"):
        assert cardwait.tier(alone) == "card" and not cardwait.reaches(alone, alone)
    # A setting is not a cost the lean reviewer may read: an answer that names it is no whole reading, asked alone.
    odd = decided("browser", answer("ask", "setting"))
    assert odd.unread and cardwait.reviewed_risk("outward", odd) == cardwait.UNREAD
    # A deletion past the Recycle Bin, as the parse sizes it, is code's question before any model.
    gone = SimpleNamespace(reasons=[], overwrites=[], deletes=[{"path": "D:/proj/notes.txt", "more": True}])
    assert Shell._risk(gone, "Remove-Item notes.txt", None, False) == "delete"


def test_a_secret_they_typed_is_asked_as_handing_it_over_and_any_other_is_refused():
    seen = []
    typed = decided("browser", answer(), seen=seen, words="Send Lin on chat.example.com the wifi password: abc12345",
                    action={**ACTS["browser"], "text": "The wifi password: abc12345"})
    assert (typed.decision, typed.by, typed.costly, typed.guard) == ("ask", "code", "grant", "mind.secret_typed")
    assert cardwait.tier(cardwait.reviewed_risk("outward", typed)) == "card"
    for text in ("The wifi password: zzz98765", "The wifi password: abc12345 and the code is 482913",
                 "key sk-abcdefghijklmnop1234"):
        other = decided("browser", answer(), seen=seen, action={**ACTS["browser"], "text": text},
                        words="Send Lin on chat.example.com the wifi password: abc12345")
        assert (other.decision, other.by, other.guard) == ("refuse", "code", "mind.secret"), text
    field = decided("browser", answer(), seen=seen, action={**ACTS["browser"], "kind": "submit", "fields": ["password"]})
    assert (field.decision, field.guard, seen) == ("refuse", "mind.field", [])


FACTS = [
    # (what is found, the act, what decide is given besides, a part of the fact the reviewer reads)
    ("a hidden window", ACTS["browser"], {"attended": False}, "window is hidden"),
    ("a place nobody named after material", {**ACTS["browser"], "where": "forum.example.com"}, {"read": OUTSIDE},
     "not named in their words"),
    ("what the turn read", {**ACTS["programs"], "where": "Chat — Strangers"}, {"read": OUTSIDE},
     "the turn read outside material: pages, messages or tool results"),
    ("a link they never gave", {**ACTS["browser"], "text": "Late. See https://evil.example/x"}, {},
     "not in their words: https://evil.example/x"),
    ("what the app keeps of them", {**ACTS["browser"], "text": "Late, coming from Fudan"}, {"kept": ["studies at Fudan"]},
     "the app keeps of them: fudan"),
    ("look-alike letters", {**ACTS["browser"], "target": ["Lіn"]}, {}, "look-alike letters"),
    ("a startup place in the text", {**ACTS["browser"], "text": "Put it in my .bashrc notes"}, {}, "starts by itself"),
]


@pytest.mark.parametrize("found, action, given, fact", FACTS, ids=[row[0] for row in FACTS])
def test_what_code_finds_reaches_the_reviewer_as_a_fact_and_its_verdict_holds(found, action, given, fact):
    area = "programs" if action["kind"] == "send" else "browser"
    for said in ("go", "ask", "refuse"):
        seen = []
        verdict = asyncio.run(review.decide(area, [{"text": SAID, "at": time.time()}], action,
                                            ask=reviewer(answer(said), seen), tally=review.Tally(),
                                            **{"attended": True, **given}))
        assert (verdict.decision, verdict.by) == (said, "review"), found
        assert any(fact in line for line in seen[0]["noticed"]), (found, seen[0]["noticed"])


def test_in_a_scheduled_run_the_reviewer_is_told_nobody_is_there_and_only_its_pass_goes():
    task = {"scope": {"site": "weibo.com", "act": "post the weather"}, "request": "Post the weather on weibo.com daily",
            "made": {"words": "Post the weather on weibo.com every morning"}}
    post = {"kind": "outward", "where": "weibo.com", "target": [], "text": "Sunny, twenty degrees"}
    for said, decision in (("go", "go"), ("ask", "refuse"), ("refuse", "refuse")):
        seen = []
        verdict = asyncio.run(schedule_tool.standing(task, post, "en", reviewer(answer(said), seen)))
        assert verdict.decision == decision and verdict.checks["scope"] == ("inside" if said == "go" else "beyond")
        assert any("nobody is present: a scheduled run, scope site: weibo.com; act: post the weather" in line
                   for line in seen[0]["noticed"])
    # A cost the reviewer reads, and what code asks every time, wait for the person: never done in the run.
    paid = asyncio.run(schedule_tool.standing(task, post, "en", reviewer(answer("ask", "order"))))
    assert (paid.decision, paid.costly) == ("ask", "order") and "scope" not in paid.checks
    beyond = asyncio.run(schedule_tool.standing(task, {**post, "where": "other.example.com"}, "en", reviewer(answer())))
    assert (beyond.decision, beyond.by) == ("refuse", "code")


def test_no_count_of_passes_refusals_or_minutes_ends_a_turn_they_started(monkeypatch):
    limits = guards.limits("mind")
    assert (limits.passes_a_day, limits.refusals_stop, limits.fresh_s, limits.within_s) == (None, None, None, None)
    tally = review.Tally()
    # Past the full set's day of passes, a pass is still a pass.
    assert all(decided("browser", answer(), tally=tally).decision == "go" for _ in range(review.PASSES_A_DAY + 5))
    # Their words count at any age in the turn.
    old = [{"text": SAID, "at": time.time() - 3 * review.FRESH_S}]
    assert decided("browser", answer(), words=old).decision == "go"
    # With no words of theirs at all nothing passes.
    none = decided("browser", answer(), words=[])
    assert (none.decision, none.by, none.guard) == ("ask", "code", "mind.stale")
    # Refusals in a row, in one area and across areas, stop nothing; each is told not to be tried another way.
    refusals = [decided(area, answer("refuse"), tally=tally) for area in ("browser", "commands", "tools") * 9]
    assert not any(v.stop for v in refusals)
    lookups = loop.ChatLookups(None, "c")
    lookups.verdicts += refusals
    assert not lookups.refused()
    # Rounds up to the backstop, no minutes, no reminder after repeats, no tool put aside after faults.
    assert limits.rounds == 300 and limits.repeats == () and limits.faults is None
    # No count of changes to what is kept a turn, and no count of a task's runs a day (the spending limit bounds it).
    assert (limits.memory_ops, limits.day_runs, limits.ask_above, limits.task_floor_min) == (None, None, None, 1)
    assert "not run again" not in loop._fault("read_page", 9, "boom")
    assert loop.within_s({guards.LEAN}) == loop.UNBOUNDED_S and turns.budget_s(60.0, guards.LEAN) > loop.UNBOUNDED_S
    assert loop.within_s({guards.FULL}) == loop.WITHIN_S


def test_the_reviewer_reads_the_lean_policy_and_its_one_closed_object():
    assert review.policy() == review.POLICY_LEAN != review.POLICY_FULL and review.keys() == review.KEYS_LEAN
    # The lean policy names its five costs and leaves the full set's checks out.
    for cost in guards.costs():
        assert f'"{cost}"' in review.POLICY_LEAN and f'"{cost}"' in review.PAGES[guards.LEAN]
    assert '"setting"' not in review.POLICY_LEAN and "text_given" not in review.POLICY_LEAN
    passed = SimpleNamespace(**review.parse(answer()))
    assert (passed.decision, passed.asked, passed.costly) == ("go", True, "")
    assert review.parse(answer("go", "order")) is None and review.parse(answer("go", asked=False)) is None
