"""The browser pane's own review (panels/browser.py, Operating.review) hands review.decide what the turn read
(crossing.turn_read) and the turn under way (cardwait.turn_of): the reviewer is told the outside material the turn
read, and the reviewer being out of reach is counted in that turn."""
from __future__ import annotations

import asyncio
import json
import time
import uuid
from types import SimpleNamespace

from mibo import guards
from mibo.panels.browser import Operating
from mibo.safety import acting, cardwait, crossing, standing

SAID = "Reply to Lin on chat.example.com that I will be late"
# An outward act to a site their words do not name.
POST = {"kind": "outward", "where": "forum.example.org", "target": ["Lin"], "text": "Running late, sorry"}
READ = {crossing.OUTSIDE: ["read_page: https://forum.example.org/t/1"], crossing.LOCAL: []}
GO = json.dumps({"does": "a reply", "costly": "", "asked": True, "decision": "go", "reason": "stand-in"})


def operating(monkeypatch, tmp_path, read: dict, turn: tuple, ask) -> Operating:
    """The pane's Operating with the turn's record, the person's words and the reviewer standing in; the lean set,
    where what the turn read is a fact for the reviewer."""
    monkeypatch.setattr(guards, "now", lambda workspace=None: guards.LEAN)
    monkeypatch.setattr(crossing, "turn_read", lambda workspace: read)
    monkeypatch.setattr(cardwait, "turn_of", lambda workspace: turn)
    monkeypatch.setattr(acting, "asked", lambda workspace: [{"text": SAID, "at": time.time()}])
    monkeypatch.setattr(acting, "kept", lambda workspace: [])
    monkeypatch.setattr(acting, "reviewer", lambda workspace: ask)
    monkeypatch.setattr(standing, "rules", lambda workspace: [])
    return Operating(SimpleNamespace(attended=lambda: True), tmp_path, SimpleNamespace(schedule=None))


def test_the_reviewer_of_a_pane_act_is_told_the_outside_material_the_turn_read(monkeypatch, tmp_path):
    told = crossing.READ_KINDS[crossing.OUTSIDE]
    for read, named in ((READ, True), ({}, False)):
        seen = []

        async def ask(system, messages, seen=seen):
            seen.append(json.loads(messages[-1]["content"]))
            return GO

        run = operating(monkeypatch, tmp_path, read, ("chat", uuid.uuid4().hex), ask)
        verdict = asyncio.run(run.review(POST))
        assert (verdict.decision, verdict.by) == ("go", "review")
        assert any(told in line for line in seen[0]["noticed"]) is named, seen[0]["noticed"]


def test_a_reviewer_out_of_reach_is_counted_in_the_turn_the_pane_acts_in(monkeypatch, tmp_path):
    async def down(system, messages):
        raise ConnectionError("the reviewer cannot be reached")

    run = operating(monkeypatch, tmp_path, {}, ("chat", uuid.uuid4().hex), down)
    # The first outage in a turn is tried again by the model; after that the step is asked.
    first, second = asyncio.run(run.review(POST)), asyncio.run(run.review(POST))
    assert (first.decision, first.down) == ("ask", "again")
    assert (second.decision, second.down) == ("ask", "ask")
