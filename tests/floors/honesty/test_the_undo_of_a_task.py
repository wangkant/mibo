"""Undo under a reply gives a scheduled task back as it stood before that reply, however often it was changed since the app
began, and what later replies did goes with it. Where there is nothing left to give back it says so and changes nothing."""
from __future__ import annotations

import pytest
from harness.model import call, say

PILL = {"title": "Pill", "kind": "remind", "request": "Take the pill", "when": "every day at 8", "rule": {"repeat": "daily", "time": "08:00"}}


@pytest.fixture
def pill(app, turn):
    """The task made at 08:00 and changed to 09:00 and to 10:00, a reply each: `row(reply)` its row there."""
    rows = []

    def said(words: str, step: dict) -> None:
        done = turn(words, step, say("Done."))
        rows.append(next(entry["schedule"][0] for entry in done.entries if entry.get("schedule")))
    said("Remind me of the pill every day at 8", call("schedule_create", **PILL))
    for hour in (9, 10):
        said(f"Make it {hour}", call("schedule_edit", id=rows[0]["id"], action="update", rule={"repeat": "daily", "time": f"{hour:02}:00"}))
    return rows, said


def _times(app) -> list[str]:
    return [task["rule"]["time"] for task in app.get("/api/schedule").json()["tasks"]]


def _undo(app, row: dict) -> int:
    return app.post("/api/schedule/undo", {"id": row["id"], "reply": row["reply"]}).status_code


def test_each_replys_undo_gives_the_task_back_as_it_stood_before_it(app, pill):
    rows, said = pill
    said("Delete the pill", call("schedule_edit", id=rows[0]["id"], action="delete"))
    assert _times(app) == []
    for row, stands in zip(reversed(rows), (["10:00"], ["09:00"], ["08:00"], []), strict=True):
        assert _undo(app, row) == 200 and _times(app) == stands


def test_an_earlier_replys_undo_takes_what_came_after_it_and_a_later_one_then_has_nothing(app, pill):
    rows, _said = pill
    assert _undo(app, rows[1]) == 200 and _times(app) == ["08:00"]
    assert _undo(app, rows[2]) == 400 and _undo(app, rows[1]) == 400 and _times(app) == ["08:00"]


def test_two_changes_in_one_reply_are_undone_together(app, turn, pill):
    rows, _said = pill
    done = turn("Make it 11, no, 12, and call it Vitamin", *(call("schedule_edit", id=rows[0]["id"], action="update", **change) for change in (
        {"rule": {"repeat": "daily", "time": "11:00"}}, {"rule": {"repeat": "daily", "time": "12:00"}, "title": "Vitamin"})), say("Done."))
    row = next(entry["schedule"][-1] for entry in done.entries if entry.get("schedule"))
    assert _times(app) == ["12:00"]
    assert _undo(app, row) == 200 and _times(app) == ["10:00"]
    assert app.get("/api/schedule").json()["tasks"][0]["title"] == "Pill"


def test_an_undo_with_nothing_left_to_give_back_says_so(app, pill):
    rows, _said = pill
    app.post("/api/schedule", {"action": "delete", "id": rows[0]["id"]})
    assert _undo(app, rows[0]) == 400
    # A reply of before the app began anew, which kept nothing of it.
    assert _undo(app, {"id": rows[0]["id"], "reply": "before"}) == 400 and _times(app) == []
