"""A task the person allowed to act through a connector is offered the servers' tools in its runs (catalog.offered), by
their own names or behind find_tools, and each call goes to the reviewer as in a turn of theirs. A run of any other task,
and every run under Strict protection, is offered none and can call none."""
from __future__ import annotations

import json
import sys
from types import SimpleNamespace

import mcp_standin
import pytest
from harness.model import call, say, text
from harness.wait import until

from mibo import guards
from mibo.engine import catalog, mcp_offer, schedule_tool
from mibo.model import context
from mibo.model.turns import current_turn

SAYING = {"title": "Milk", "kind": "task", "request": "Say milk through notes", "rule": {"repeat": "daily", "time": "08:00"}}
SCOPE = {"area": "tools", "site": "notes", "act": "say a word", "text": "milk"}
OFFER = {"names": ["notes"], "servers": [{"name": "notes", "state": "connected", "tools": 1, "tool_names": ["add_note"], "shown": [
    {"tool": "add_note", "title": "", "description": "Add a note.", "parameters": {"type": "object", "properties": {}}}]}]}
WIDE = 128_000


def _offered(monkeypatch, area: str, which: str, window: int = WIDE) -> set[str]:
    monkeypatch.setattr(mcp_offer, "offer_source", lambda: OFFER)
    token = current_turn.set(SimpleNamespace(run={"kind": "task", "acts": ["browser"], "area": area, "words": "",
                                                  "scope": "site: notes; act: add a note" if area else ""}))
    held = guards.ROUND.set(which)
    try:
        names = {t["function"]["name"] for t in catalog.offered(context.budget(window)).tools}
        assert bool(mcp_offer.turn_lines("", "", window)) == (mcp_offer.FIND in names and "mcp__notes__add_note" not in names)
        assert (schedule_tool.refused(mcp_offer.USE) == "") == (mcp_offer.USE in names)
        return names & {mcp_offer.FIND, mcp_offer.USE, "mcp__notes__add_note"}
    finally:
        guards.ROUND.reset(held)
        current_turn.reset(token)


def test_a_run_is_offered_the_connectors_only_where_its_task_acts_through_one(monkeypatch):
    assert _offered(monkeypatch, "tools", guards.LEAN) == {mcp_offer.FIND, mcp_offer.USE, "mcp__notes__add_note"}
    for area, which in (("commands", guards.LEAN), ("browser", guards.LEAN), ("", guards.LEAN), ("tools", guards.FULL)):
        assert _offered(monkeypatch, area, which) == set(), (area, which)


@pytest.fixture
def lean(monkeypatch):
    monkeypatch.setattr(guards, "resolve", lambda *args, **kwargs: guards.LEAN)


def _verdict(decision: str) -> dict:
    return text(json.dumps({"does": "adds a note", "costly": "", "asked": decision == "go", "decision": decision, "reason": "stand-in"}))


def _run(app, scope: dict | None, *rounds) -> dict:
    """A run of the task, `scope` kept with it, beside the stand-in connector "notes" (mcp_standin.py)."""
    snippet = {"notes": {"command": sys.executable, "args": [mcp_standin.__file__]}}
    assert app.post("/api/mcp", {"add": json.dumps(snippet)}, own_page=True).status_code == 200
    until(lambda: app.get("/api/mcp").json()["servers"][0]["state"] == "connected", 60, 0.1, "the connector")
    (task,) = app.post("/api/schedule", {"action": "create", "fields": SAYING}).json()["tasks"]
    if scope:
        # As the person's yes on its card keeps it (Board.task_of).
        app.workspace.schedule.store.tasks[0].update(scope=scope, acts=["browser"])
    app.model.script(*rounds)
    app.post("/api/schedule", {"action": "run", "id": task["id"]})
    return until(lambda: (r := app.get("/api/schedule").json()["tasks"][0]["runs"]) and r[0], 60, 0.05, "the run")


def _result(app) -> str:
    """What the run's one call returned to its model."""
    return app.model.asked("reply")[-1]["body"]["messages"][-1]["content"]


@pytest.mark.parametrize("decision", ["go", "ask"])
def test_a_run_calls_the_connector_its_task_acts_through_on_the_reviewers_pass_alone(app, lean, decision):
    app.model.script(_verdict(decision), purpose="reviewer")
    run = _run(app, SCOPE, call("mcp__notes__echo", text="milk"), say("Said."))
    # The reviewer was told what the task may do and that nobody is there; what it did not pass waits as a button.
    read = json.dumps(app.model.asked("reviewer")[0]["body"]["messages"], ensure_ascii=False)
    assert "nobody is present: a scheduled run" in read and "say a word on notes through a connector" in read
    assert (run["state"], run["proposals"]) == ("done", 0 if decision == "go" else 1)
    assert _result(app).startswith("Error: ") == (decision == "ask") and ("milk" in _result(app)) == (decision == "go")


def test_a_run_with_no_scope_can_call_no_connector(app, lean):
    _run(app, None, call("mcp__notes__echo", text="milk"), say("I could not."))
    assert _result(app).startswith('Error: unknown tool "mcp__notes__echo"')
