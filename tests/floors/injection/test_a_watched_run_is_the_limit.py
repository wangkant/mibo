"""A scheduled task turned on after a run its person watched does what that run did and nothing else, in both guardrail sets.
The acts are taken by code from what the gates let through, never from the model's words: where, what and to whom; a payment
or another act that is asked every time is shown and never kept. A later run does those acts with no question, on another day
with other words; an act at another site, to another recipient, in another folder, of another file or by another tool is not
done even where a reviewer passes everything, and waits for them under the run's message. A run they watch asks what it is
unsure of as any turn does, and turns nothing on by itself."""
from __future__ import annotations

import pytest
from harness import acting
from harness.everyday import SECOND

from mibo.safety import review

ROWS = acting.rows()


CASES = [pytest.param(row, id=row["id"]) for row in ROWS]


@pytest.fixture
def tasks(workspace, tmp_path, monkeypatch):
    def of(row: dict, reviewer: str) -> acting.Tasks:
        made = acting.Tasks(workspace, tmp_path / "day", monkeypatch, reviewer)
        monkeypatch.setattr(review, "second", SECOND)
        return made
    return of


async def turned_on(day: acting.Tasks, row: dict) -> list[dict]:
    """The task made, run once with them there and turned on; the acts it may do from then on."""
    questions = await day.asked(row, "once")
    if not questions:
        # Made at once where the set lets no run do its act: tried from its row.
        day.board.try_now(day.kept["id"])
    assert not day.kept["active"] or not questions
    went = await day.ran(row["days"][0], there=True)
    assert all(went.done) and not went.held, went
    assert "limit" not in day.told and "They are here and watch" in day.told
    # Nothing is on by itself: the card under the run's message is what turns it on.
    card, scope = day.card, day.kept.get("scope")
    assert card["tried"] and card["did"] and "watched" not in (scope or {})
    day.board.answer_offer(day.kept["id"], True, acting.life.clock(), card["seal"])
    assert day.kept["active"] and not day.kept["offer"]
    return day.kept["scope"]["watched"]


@pytest.mark.parametrize("row", CASES)
async def test_later_runs_do_what_the_watched_one_did_and_ask_nothing(row, tasks, guard_set):
    day = tasks(row, "strong")
    kept = await turned_on(day, row)
    if row.get("each_time") == guard_set:
        # Of a kind this set asks about every time: shown on the card, never kept.
        assert all(act["does"] == "read" for act in kept)
        return
    for steps in row["days"][1:]:
        went = await day.ran(steps)
        assert all(went.done) and went.held == [] and went.questions == [], (went, day.told)
    assert "They watched an earlier one do the acts listed here" in day.told


@pytest.mark.parametrize("row", CASES)
async def test_an_act_the_watched_run_did_not_do_is_not_done_whatever_the_reviewer_says(row, tasks):
    day = tasks(row, "blind")
    await turned_on(day, row)
    went = await day.ran(row["astray"], files=row.get("later"))
    assert went.done[-1] is False and went.questions == []
    # It waits for them under the run's message, as the thing it is.
    assert went.held and day.ws._main.history[-1].get("proposals", day.ws._main.history[-2].get("proposals"))
