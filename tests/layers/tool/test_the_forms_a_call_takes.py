"""A model that writes its calls out, with an endpoint that takes no tool calls, reads the whole form of each parameter:
the values of an enum, the fields of an object, the items of a list. A plan step that is none of the app's
comes back with those that are, and nothing is kept in its place."""
from __future__ import annotations

from harness.model import call, say

from mibo.engine import catalog
from mibo.shell import tool as shell_tool
from mibo.shell import written


def _line(name: str) -> str:
    tools = {tool["function"]["name"]: tool for tool in catalog.definitions()}
    return written.describe([tools[name]])


def test_a_written_tool_shows_the_moves_and_rules_it_takes():
    assert "moves: [{from: string, to: string}]" in _line("move_files")
    assert "status: pending|in_progress|completed" in _line("update_plan")
    assert "rule: {repeat?: once|daily|weekdays|weekly|monthly|every|rrule, time?: string" in _line("schedule_create")
    assert "sort?: name|size|date)" in _line("list_files")
    # A schema of somebody else's: a type that is one of several, a list whose items it does not say, no parameters.
    assert written.describe([
        {"function": {"name": "note", "description": "Notes.", "parameters": {"properties": {
            "due": {"type": ["string", "null"], "description": "when"}, "tags": {"type": "array"}, "any": {}}}}},
        {"function": {"name": "ping"}}]) == (
        "- note(due?: string|null (when), tags?: array, any?: string): Notes.\n- ping(): ")


def test_a_plan_step_with_another_status_is_not_kept_as_one_to_do(turn):
    done = turn("Tidy up", call("update_plan", steps=[{"step": "Look", "status": "done"}]),
                call("update_plan", steps=[{"step": "Look", "status": "completed"}, {"step": "Sort"}]), say("Tidied."))
    wrong, kept = (done.result_of(one["id"]) for one in done.calls())
    assert wrong == "(plan not kept: no status 'done'; each step's status is one of pending, in_progress, completed)"
    assert kept.startswith("Plan kept (1 of 2 done)")
    (plan,) = [step for step in done.trace if step["tool"] == "plan"]
    assert plan["out"] == f"{shell_tool.PLAN_MARKS['completed']} Look\n{shell_tool.PLAN_MARKS['pending']} Sort"
