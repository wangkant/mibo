"""A later turn's request holds the earlier turns' calls and their results, each result cut to the kept size (Codex's
record_items with its truncation policy), before the reply they led to; the history is only appended to, so each
request starts with the one before it; a compaction takes the older rounds out with their turns; a request without
tools, a follow-up's, gets the words alone; forgetting or hiding a thing reaches the kept calls too."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from harness.character import agent_of
from harness.folders import granted
from harness.model import call, fail, say
from harness.page import measured

from mibo.config.settings import AgentSettings
from mibo.engine import dm
from mibo.engine.agent import Agent
from mibo.engine.prompt import _TURN_CONTEXT_OPEN, history_messages
from mibo.model import context
from mibo.model.turns import current_turn
from mibo.safety import crossing
from mibo.text.channels import chat_key

SUMMARY = say("Threads:\n- the notes file\nTheir words:\n- (none)\nMood: calm")


def _setup(app, window: int = 1048576) -> None:
    app.model.window = window
    measured(app, context=window)
    app.model.script(fail(500), purpose="fold")
    app.model.script(*[SUMMARY] * 5, purpose="compact")


def _notes(app, tmp_path, name: str, words: str) -> dict:
    place = tmp_path / "files"
    place.mkdir(exist_ok=True)
    (place / name).write_text(words, encoding="utf-8")
    granted(app, place)
    return call("read_file", path=name, folder=str(place))


def _rounds(body: dict) -> list[tuple[str, str]]:
    """The calls a request holds and the result of each, as (name, result)."""
    names = {c["id"]: c["function"]["name"] for m in body["messages"] for c in m.get("tool_calls") or []}
    return [(names[m["tool_call_id"]], m["content"]) for m in body["messages"] if m.get("role") == "tool"]


def test_a_later_turn_holds_the_earlier_call_and_its_result_cut_to_the_kept_size(app, turn, tmp_path):
    _setup(app)
    words = "".join(f"Row {n} of the tide table: low water at six.\n" for n in range(400))
    first = turn("Read notes.txt", _notes(app, tmp_path, "notes.txt", words), say("It is a tide table."))
    sent = first.result_of(first.calls()[0]["id"])
    # What it read of this computer goes with the reply, for the guards of a later turn that holds the result.
    row = agent_of(app).dm_history[chat_key(app.workspace._main.conversation)[0]][-1]
    ((kind, (line,)),) = row["private"].items()
    assert kind == crossing.LOCAL and "notes.txt" in line
    (body,) = turn("What was in the last row?", say("Row 399.")).asked()
    ((name, result),) = _rounds(body)
    # Its head and its tail as the model read them, what lies between counted.
    assert name == "read_file" and "Row 0 " in result and result.endswith(sent[-200:])
    assert "earlier result left out" in result and len(result) < len(sent) / 2
    # Within the kept size at the lowest ratio of reported to estimated tokens.
    plan = context.budget(1048576)
    assert context.text_tokens(result) <= plan.kept / context.RATIO_LOW + context.text_tokens(context.KEPT_MARK)
    # The calls come before the reply they led to, and the turn context does not repeat them as a step line.
    at = next(n for n, m in enumerate(body["messages"]) if m.get("role") == "tool")
    assert body["messages"][at + 1] == {"role": "assistant", "content": "It is a tide table."}
    last = body["messages"][-1]["content"]
    assert "[Steps behind" not in last[last.index(_TURN_CONTEXT_OPEN):]


def test_each_request_starts_with_the_request_before_it_up_to_that_ones_message(app, turn, tmp_path):
    _setup(app)
    bodies = []
    for n in range(3):
        read = _notes(app, tmp_path, f"day{n}.txt", f"Low tide at {n + 6} in the morning.")
        bodies.append(turn(f"Read day{n}.txt", read, say(f"Low tide at {n + 6}.")).asked())
    first, last = bodies[1][0]["messages"], bodies[1][-1]["messages"]
    later = bodies[2][0]["messages"]
    # Up to the message the turn context went into, then the round as it was sent, whole since it was short.
    assert later[:len(first) - 1] == first[:-1]
    assert later[len(first):len(last)] == last[len(first):]


def test_a_compaction_takes_the_older_rounds_out_with_their_turns(app, turn, tmp_path):
    _setup(app)
    for n in range(3):
        turn(f"Read day{n}.txt", _notes(app, tmp_path, f"day{n}.txt", f"High tide at {n + 14}."), say(f"At {n + 14}."))
    assert app.post("/api/chat/compact").json() == {"compacted": True}
    # The checkpoint was written from the rounds too.
    asked = app.model.asked("compact")[-1]["body"]
    assert [f"High tide at {n + 14}." in result for n, (_, result) in enumerate(_rounds(asked))] == [True, True]
    (body,) = turn("And tomorrow?", say("Later.")).asked()
    ((_, result),) = _rounds(body)
    assert [f"High tide at {n}." in result for n in (14, 15, 16)] == [False, False, True]


def test_a_request_without_tools_gets_the_words_alone():
    rows = [{"role": "user", "content": "Read it"},
            {"role": "assistant", "content": "Done.", "steps": ["read_file notes.txt"], "rounds": [
                {"role": "assistant", "content": "", "tool_calls": [
                    {"id": "c1", "type": "function", "function": {"name": "read_file", "arguments": "{}"}}]},
                {"role": "tool", "tool_call_id": "c1", "content": "the notes"}]}]
    assert [m["role"] for m in history_messages(rows)] == ["user", "assistant", "tool", "assistant"]
    assert history_messages(rows, calls=False) == [history_messages(rows)[0], {"role": "assistant", "content": "Done."}]
    # Stored rows are not changed by what a request does to its copy.
    history_messages(rows)[2]["content"] = "cut"
    assert json.dumps(rows).count("the notes") == 1


def _kept(words: str) -> dict:
    called = {"name": "read_file", "arguments": json.dumps({"path": f"{words}.txt"})}
    return {"role": "assistant", "content": "Done.", "t": 1.0, "seq": 2, "steps": [f"read_file {words}.txt"],
            "read": [crossing.LOCAL], "private": {crossing.LOCAL: [f"read_file: {words}.txt"]}, "rounds_cut": True, "rounds": [
                {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "type": "function", "function": called}]},
                {"role": "tool", "tool_call_id": "c1", "content": f"The {words} of May."}]}


def test_forgetting_or_hiding_a_thing_reaches_the_calls_kept_with_a_reply(tmp_path):
    agent = Agent(AgentSettings(api_key="test-key", persona_name="Mibo", lang="en", persona="A friend.",
                                memory_file=str(tmp_path / "memory.json")))
    agent.dm_history["c1"] = [{"role": "user", "content": "Read both", "t": 1.0, "seq": 1}, _kept("tides"), _kept("wages")]
    agent._purge_lines("private:c1", lambda text: "wages" in text)
    rows = agent.dm_history["c1"]
    # The reply stays with its steps; its calls, their results and the kinds and places they read go.
    gone = ("rounds", "read", "private", "rounds_cut")
    assert rows[2] == {k: v for k, v in _kept("wages").items() if k not in gone} and rows[1] == _kept("tides")
    agent._mask_lines("private:c1", {"tides": "****"})
    assert "tides" not in json.dumps(agent.dm_history["c1"])
    # A window's title it read may hold what its calls and results do not.
    agent.dm_history["c1"].append({**_kept("maps"), "private": {crossing.LOCAL: ["use_program: Outlook — card 4417"]}})
    agent._mask_lines("private:c1", {"4417": "****"})
    assert "4417" not in json.dumps(agent.dm_history["c1"], ensure_ascii=False) and agent.dm_history["c1"][-1]["rounds"]


def test_the_kept_calls_count_toward_the_chats_size_and_its_verbatim_tail():
    rows = [{"role": "user", "content": "Read it"}, _kept("tides"), {"role": "user", "content": "And?"},
            {"role": "assistant", "content": "Low."}]
    bare = [{k: v for k, v in row.items() if k != "rounds"} for row in rows]
    rounds = sum(map(context.message_tokens, rows[1]["rounds"]))
    assert context.rows_tokens(rows) == pytest.approx(context.rows_tokens(bare) + rounds)
    # A tail with room for the turn's words and not its calls leaves that turn to the checkpoint.
    room = context.rows_tokens(bare) + rounds / 2
    assert (context.tail_from(bare, room), context.tail_from(rows, room)) == (0, 2)


def test_a_scheduled_run_keeps_no_calls_and_its_cut_off_line_says_their_results_are_gone():
    asked = {"role": "user", "content": "Check the page"}
    called = {"role": "assistant", "content": "", "tool_calls": [
        {"id": "c1", "type": "function", "function": {"name": "read_page", "arguments": "{}"}}]}
    convo = [asked, called, {"role": "tool", "tool_call_id": "c1", "content": "The page."}]
    requests = SimpleNamespace(anchor=asked, convo=convo, fit=context.Fit(context.budget(131072), None, 1.0, ""))
    lookups = SimpleNamespace(trace=[], activity=[{"line": "read_page", "status": "ok"}], begun="", requests=requests)
    assert dm._kept_rounds(requests) == (convo[1:], False)
    assert "their results are not with you now" not in dm._done_so_far(lookups)
    token = current_turn.set(SimpleNamespace(run={"id": "t1", "kind": "task"}))
    try:
        assert dm._kept_rounds(requests) == ([], False)
        assert "their results are not with you now" in dm._done_so_far(lookups)
    finally:
        current_turn.reset(token)
