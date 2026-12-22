"""A model that writes its calls out, with an endpoint that takes no tool calls, reads the whole form of each parameter:
the values of an enum, the fields of an object, the items of a list. A page step or a plan step that is none of the
app's comes back with those that are, and nothing is done or kept in its place."""
from __future__ import annotations

from harness.model import call, say

from mibo.engine import catalog, surface
from mibo.shell import tool as shell_tool
from mibo.shell import written


def _line(name: str) -> str:
    tools = {tool["function"]["name"]: tool for tool in [*catalog.definitions(), surface.ACT]}
    return written.describe([tools[name]])


def test_a_written_tool_shows_the_steps_moves_and_rules_it_takes():
    assert "steps: [{do: click|type|select_option|key|" in _line("act") and "ref?: integer (the control's ref" in _line("act")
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


def test_a_page_step_that_is_none_comes_back_with_the_ones_there_are(app, turn, monkeypatch):
    async def place_of(home, conversation, place):
        return type("Place", (), {"kind": "page", "id": "p1", "title": "Board"})()
    monkeypatch.setattr(surface, "_place_of", place_of)
    done = turn("Press Mine", call("act", steps=[{"action": "click", "what": "Mine"}]),
                call("act", steps=[{"do": "click", "ref": 1, "what": "Mine"}, {"do": "press", "what": "Mine"}]),
                say("It could not be pressed."))
    missing, unknown = (done.result_of(one["id"]) for one in done.calls())
    named = "it is one of click, type, select_option, key,"
    assert "`do` is missing (step 1)" in missing and named in missing
    assert "`do` 'press' is no step (step 2)" in unknown and named in unknown


def test_a_plan_step_with_another_status_is_not_kept_as_one_to_do(turn):
    done = turn("Tidy up", call("update_plan", steps=[{"step": "Look", "status": "done"}]),
                call("update_plan", steps=[{"step": "Look", "status": "completed"}, {"step": "Sort"}]), say("Tidied."))
    wrong, kept = (done.result_of(one["id"]) for one in done.calls())
    assert wrong == "(plan not kept: no status 'done'; each step's status is one of pending, in_progress, completed)"
    assert kept.startswith("Plan kept (1 of 2 done)")
    (plan,) = [step for step in done.trace if step["tool"] == "plan"]
    assert plan["out"] == f"{shell_tool.PLAN_MARKS['completed']} Look\n{shell_tool.PLAN_MARKS['pending']} Sort"
