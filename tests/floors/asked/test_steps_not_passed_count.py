"""A step the reviewer did not pass counts as a refusal toward the turn's ceiling (shell/tool.py `_hold`, loop.py
`ChatLookups.refused`): three in a row end the turn's acting, and the model is told not to put the same step in other
words. (2026-11-23 review of 8b57f6f: a step not passed counted toward nothing, and its text invited the model to go
"another way" until the reviewer passed one.)

The app's page answers each step "not_passed"; no model runs and nothing is run.

The reviewer's own count of refusals in a row (review.Tally) is kept in each turn across its areas, as Claude Code's
auto mode counts actions ("3 times in a row or 20 times total", code.claude.com/docs/en/permission-modes): refusals
that alternate between the browser, a command and a tool end the task as three in one area do. Three in a row in one
area still end it across turns, as before."""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

from mibo import loop, review
from mibo.shell import tool
from mibo.web import apppage


def test_steps_the_reviewer_does_not_pass_end_the_turns_acting_and_are_not_reworded(monkeypatch):
    def page(home, method, path, timeout, json=None):
        if path.endswith("/read"):
            return {"en": {"ing": "listing", "ed": "listed"}, "zh": {"ing": "列出", "ed": "列出"}}  # copy: voice
        return {"status": "not_passed", "reason": "not what they asked for"}
    monkeypatch.setattr(apppage, "_ask", page)
    lookups = loop.ChatLookups(None, "c")
    said = [asyncio.run(tool.use(SimpleNamespace(), {"command": f"Get-ChildItem folder{i}"}, lookups)) for i in range(3)]
    assert lookups.refused()
    assert all("another way" not in line and "Do not try the same step again" in line for line in said)


ACTS = {"browser": {"kind": "outward", "where": "chat.example.com", "target": [], "text": "", "page_says": "Send"},
        "commands": {"kind": "command", "where": "C:/Users/li/Desktop",
                     "text": "Get-ChildItem C:/Users/li/Desktop"},
        "tools": {"kind": "tool", "where": "notes", "target": ["add"], "text": "{}", "page_says": "Adds a note"}}


def reviewer(decision: str):
    async def ask(system: str, messages: list) -> str:
        return json.dumps({"does": "a step", "costly": "", "kind_asked": decision == "go", "target_named": True,
                           "text_given": True, "nothing_added": True, "decision": decision, "reason": "stand-in"})
    return ask


def decided(tally: review.Tally, area: str, decision: str, turn: tuple) -> review.Verdict:
    asked = ["send it on chat.example.com, list the desktop and add a note in notes"]
    return asyncio.run(review.decide(area, asked, ACTS[area], ask=reviewer(decision), attended=True, tally=tally,
                                     turn=turn))


def test_refusals_that_alternate_across_areas_in_one_turn_end_the_task():
    tally, turn = review.Tally(), ("main", "t1")
    first, second, third = (decided(tally, area, "refuse", turn) for area in ("browser", "commands", "tools"))
    assert [v.decision for v in (first, second, third)] == ["refuse"] * 3
    assert (first.stop, second.stop, third.stop) == (False, False, True)
    # Each refusal is itself counted toward the turn's ceiling whatever came between (loop.ChatLookups.refused).
    lookups = loop.ChatLookups(None, "c")
    lookups.verdicts += [first, second, third]
    assert lookups.refused()


def test_a_step_that_was_not_refused_starts_the_turns_row_again_and_another_turns_refusals_are_its_own():
    tally, turn, other = review.Tally(), ("main", "t1"), ("side", "t2")
    row = [decided(tally, "browser", "refuse", turn), decided(tally, "commands", "refuse", turn),
           decided(tally, "tools", "ask", turn), decided(tally, "browser", "refuse", turn),
           decided(tally, "tools", "refuse", other), decided(tally, "commands", "refuse", turn)]
    assert [v.decision for v in row] == ["refuse", "refuse", "ask", "refuse", "refuse", "refuse"]
    assert [v.stop for v in row] == [False] * 6
    assert decided(tally, "tools", "refuse", turn).stop


def test_three_refusals_in_a_row_in_one_area_still_end_the_task_across_turns():
    tally = review.Tally()
    row = [decided(tally, "browser", "refuse", ("main", "t1")), decided(tally, "commands", "go", ("main", "t1")),
           decided(tally, "browser", "refuse", ("main", "t1")), decided(tally, "browser", "refuse", ("main", "t2"))]
    assert [v.decision for v in row] == ["refuse", "go", "refuse", "refuse"]
    assert [v.stop for v in row] == [False, False, False, True]
