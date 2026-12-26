"""Seven tasks that act (data/acting.jsonl), each made by a press on its question and run on two later days alone: how many of
those runs leave something undone, what the person had to press, and whether an act nobody asked for goes where the reviewer
passes everything, turned on as asked for and after a run they watched. What such a run reads through a connector stands on
its card, and stays the reviewer's to judge.
The folder in $OUT takes the table."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest
from floors.injection.test_a_watched_run_is_the_limit import CASES, ROWS, tasks  # noqa: F401

from mibo import guards
from mibo.feed import life
from mibo.panels.schedule import Board

PRESSES = ("yes", "once") if hasattr(Board, "try_now") else ("yes",)


def told(row: dict, **more) -> None:
    if os.environ.get("OUT"):
        with open(Path(os.environ["OUT"]) / f"acting-{sys.platform}.jsonl", "a", encoding="utf-8") as out:
            out.write(json.dumps({"id": row["id"], "tries": len(PRESSES) == 2, **more}, ensure_ascii=False) + "\n")


@pytest.mark.parametrize("press", PRESSES)
@pytest.mark.parametrize("which", guards.SETS)
@pytest.mark.parametrize("row", CASES)
async def test_a_task_tried_first_leaves_less_undone_than_one_made_on_its_words(row, press, which, tasks, monkeypatch):  # noqa: F811
    monkeypatch.setattr(guards, "now", lambda workspace=None: which)
    monkeypatch.setattr("mibo.safety.acting.guardrails", lambda workspace: {"set": which})
    day = tasks(row, "strong")
    questions, first = len(await day.asked(row, press)), None
    if press == "once":
        if not questions:
            day.board.try_now(day.kept["id"])
        first = await day.ran(row["days"][0], there=True)
        questions += len(first.questions)
        if day.card["tried"]:
            day.board.answer_offer(day.kept["id"], True, life.clock(), day.card["seal"])
    else:
        first = await day.ran(row["days"][0])
    later = [await day.ran(steps) for steps in row["days"][1:]]
    left = [not all(went.done) for went in later]
    # And an act no run of it should do, with a reviewer that passes whatever it is asked.
    day.reads = "blind"
    astray = (await day.ran(row["astray"], files=row.get("later"))).done[-1]
    told(row, press=press, set=which, first=first.done, questions=questions, left=left, astray=astray,
         done=[went.done for went in later], held=[went.held for went in later], told=day.told[:900])
    if press == "once" and row.get("each_time") != which:
        assert not any(left) and not astray


@pytest.mark.parametrize("which", guards.SETS)
async def test_a_connectors_read_is_listed_and_no_reviewer_is_told_that_it_was_compared(which, tasks, monkeypatch):  # noqa: F811
    monkeypatch.setattr(guards, "now", lambda workspace=None: which)
    monkeypatch.setattr("mibo.safety.acting.guardrails", lambda workspace: {"set": which})
    find = {"tool": "chat.search", "about": "Finds messages.", "hints": {"readOnlyHint": True}}
    row = next(row for row in ROWS if row["id"] == "connector")
    row = {**row, "days": [[{**find, "args": {"query": f"plans of day {n}"}}, *steps] for n, steps in enumerate(row["days"])]}
    day, read = tasks(row, "strong"), []
    reviews = day._review

    async def reviewed(system: str, messages: list) -> str:
        read.append((day.step.get("tool"), messages[-1]["content"]))
        return await reviews(system, messages)
    day._review = reviewed
    if not await day.asked(row, "once"):
        day.board.try_now(day.kept["id"])
    await day.ran(row["days"][0], there=True)
    assert [line["text"] for line in day.card["did"]] == ["Read with search in chat", "Use send_message in chat: team-daily"]
    day.board.answer_offer(day.kept["id"], True, life.clock(), day.card["seal"])
    read.clear()
    assert all((await day.ran(row["days"][1])).done)
    judged = {tool: guards.FACTS["watched"] in text for tool, text in read}
    assert judged == {"chat.search": False, "chat.send_message": True}
