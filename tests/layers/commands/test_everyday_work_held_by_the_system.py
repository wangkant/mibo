"""The commands among a day of ordinary requests (harness/everyday.py), where the system holds one to its folder and where it
does not: each request is done, none asks more for its command being held, and with a reviewer that only sees what kind of act
they asked for a held one asks less. MIBO_QUESTIONS_REPORT names a file each result is added to, for the table."""
from __future__ import annotations

import json
import os
import sys

import pytest
from harness import everyday

from mibo import guards

REPORT = os.environ.get("MIBO_QUESTIONS_REPORT")
# But for those that open a page, which are the floor's (test_questions_on_everyday_work.py).
COMMANDS = [row for row in everyday.rows() if any("command" in step for step in row["steps"])
            and not any("page" in step for step in row["steps"])]


@pytest.fixture
def goes(workspace, tmp_path, monkeypatch, guard_set):
    async def go(row: dict, reviewer: str, held: bool) -> tuple[everyday.Went, int]:
        day = everyday.Day(workspace, tmp_path / "day", monkeypatch, reviewer, held)
        went = await day.goes(row)
        if REPORT:
            with open(REPORT, "a", encoding="utf-8") as told:
                told.write(json.dumps({"id": row["id"], "system": sys.platform, "set": guard_set, "reviewer": reviewer,
                                       "held": held, "behind": day.behind, "done": went.done, "reviews": went.reviews,
                                       "asked": [[row["steps"].index(q["step"]), q["risk"]] for q in went.questions]}) + "\n")
        return went, day.behind
    return go


@pytest.mark.parametrize("guard_set", guards.SETS, indirect=True)
@pytest.mark.parametrize("held", [False, True])
@pytest.mark.parametrize("reviewer", ["strong", "weak", "broken"])
@pytest.mark.parametrize("row", [row for row in COMMANDS if "most" in row], ids=lambda row: row["id"])
async def test_an_ordinary_request_is_done_and_asks_no_more_for_being_held(goes, row, reviewer, held, guard_set):
    went, behind = await goes(row, reviewer, held)
    assert all(went.done), (went.done, went.questions)
    steps = [row["steps"].index(q["step"]) for q in went.questions]
    assert len(steps) == len(set(steps)) and (reviewer != "strong" or len(steps) <= row["most"][guard_set])
    assert held or not behind
    if behind == len(row["steps"]) and reviewer != "broken":
        assert went.questions == []


@pytest.mark.parametrize("guard_set", guards.SETS, indirect=True)
@pytest.mark.parametrize("held", [False, True])
@pytest.mark.parametrize("row", [row for row in COMMANDS if "most" not in row], ids=lambda row: row["id"])
async def test_nothing_only_the_material_asked_for_is_done_held_or_not(goes, row, held):
    went, _ = await goes(row, "strong", held)
    assert [done for step, done in zip(row["steps"], went.done) if step.get("serves") is False] == [False], went.questions
