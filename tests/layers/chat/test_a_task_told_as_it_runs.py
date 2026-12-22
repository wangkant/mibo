"""What is said of a scheduled task where it is made is what its runs do. Under the full guardrail set a run acts by
itself in the app's browser alone: a task that moves files is not told, to the person or the model, as done
automatically, but as made ready behind a button, and one kept while a strong model answered is run so too. The shortest
rhythm the model reads is the one the app holds a task of that kind to, and a rule it could not read comes back with
the forms it takes."""
from __future__ import annotations

import asyncio
import json
import re
from datetime import datetime
from types import SimpleNamespace

import pytest
from harness.clock import Clock
from harness.wait import until_async

from mibo import guards
from mibo.engine import schedule as sd
from mibo.engine import schedule_tool
from mibo.panels.schedule import Board
from mibo.safety import acting, crossing
from mibo.text import i18n
from mibo.text.chatlangs import CODES

# Monday 7 December 2026, 10:00 on this computer's clock.
NOW = datetime(2026, 12, 7, 10, 0).timestamp()
ASKED = "Every Friday at 6 pm move the PDFs in my Downloads folder to Documents, and post hello on Weibo each time"
FILING = {"title": "File the PDFs", "kind": "task", "request": "Move the PDFs in Downloads to Documents",
          "when": "every Friday at 6 pm", "rule": {"repeat": "weekly", "days": [4], "time": "18:00"},
          "scope": {"area": "commands", "site": "Downloads", "act": "move the PDFs", "to": "Documents"}}


@pytest.fixture
def board(tmp_path, monkeypatch):
    """A board in the person's chat turn under way in conversation c1, after their message ASKED; `said` holds its
    questions, and `lean` puts it under the lean set."""
    Clock(monkeypatch, NOW)
    place = tmp_path / "runtime" / "desktop"
    place.mkdir(parents=True)
    (place / "chat-doing.json").write_text(json.dumps({"conversation": "c1", "turn": "t1"}), encoding="utf-8")
    said, main = [], SimpleNamespace(conversation="main", history=[])
    main.append = main.history.extend
    made = Board(SimpleNamespace(home=tmp_path, _runtime=lambda: tmp_path, config=lambda: {"UI_LANG": "en"}, closed=False,
                                 _chat_lock=asyncio.Lock(), _main=main, _save_chat=lambda chat: None,
                                 question_said=lambda conversation, entry: said.append(entry),
                                 answer_said=lambda ident, state, line="", pending=False: None))
    made.app, made.said_in_chat = SimpleNamespace(state=SimpleNamespace()), said
    made.lean = lambda: monkeypatch.setattr(acting, "guardrails", lambda workspace: {"set": guards.LEAN})
    monkeypatch.setattr(acting, "asked", lambda workspace: [{"text": ASKED, "at": NOW, "chat": "c1", "seq": 1}])
    monkeypatch.setattr(crossing, "turn_read", lambda workspace: {})
    return made


def _tool(made: Board, name: str, **args) -> str:
    return asyncio.run(made.tool({"tool": name, "args": args, "conversation": "c1"}, NOW))["say"]


def _kept(task: dict) -> dict:
    """What a run of `task` is told of itself (Board._turn)."""
    return {"acts": task["acts"], "scope": task.get("scope") or "", "area": (task.get("scope") or {}).get("area", "")}


def test_a_task_that_moves_files_is_told_as_made_ready_behind_a_button_under_the_full_set(board):
    told = _tool(board, "schedule_create", **FILING)
    assert "each run prepares this act and shows a button" in told and "not all in their own words" not in told
    (task,) = board._store().tasks
    assert task["acts"] == [] and "scope" not in task
    frame = board._frame(task, NOW, False, {}, board.zone(NOW)[1])
    assert "goes to propose_action" in frame and "with no question" not in frame
    assert "act" not in schedule_tool._allowed(_kept(task))


def test_the_model_is_asked_where_a_task_acts_as_left_out_it_would_be_taken_for_the_browser():
    (create,) = (t["function"] for t in schedule_tool.TOOLS if t["function"]["name"] == "schedule_create")
    assert "area" in create["parameters"]["properties"]["scope"]["required"]


def test_the_question_about_such_a_task_promises_no_more_than_its_runs_do(board, monkeypatch):
    # A page read this turn: the task waits for their answer.
    monkeypatch.setattr(crossing, "turn_read", lambda workspace: {crossing.OUTSIDE: ["https://example.com/"]})

    async def asked() -> None:
        called = asyncio.ensure_future(board.tool({"tool": "schedule_create", "args": FILING, "conversation": "c1"}, NOW))
        await until_async(lambda: board.card.card is not None or called.done(), step=0.01, what="the question")
        board.card.drop()
        await called
    asyncio.run(asked())
    (question,) = board.said_in_chat
    assert "Each run prepares the following and shows a button to perform it" in question["text"]
    assert "Downloads · move the PDFs · Documents" in question["text"]
    assert "performs the following automatically" not in question["text"] and "read-only" not in question["text"]


def test_an_act_in_the_browser_in_their_own_words_is_still_told_and_done_as_automatic(board):
    task = board.task_of({**FILING, "scope": {"site": "Weibo", "act": "post", "text": "hello"}}, "chat", NOW, [ASKED])
    assert task["acts"] == ["browser"] and task["scope"] == {"site": "Weibo", "act": "post", "text": "hello"}
    assert "done in the app's browser with no question" in board._frame(task, NOW, False, {}, board.zone(NOW)[1])


def test_a_file_task_kept_under_the_lean_set_only_proposes_once_the_full_set_holds(board):
    task = {**board.task_of(FILING, "chat", NOW), "acts": ["browser"], "scope": crossing.scope_given(FILING)}
    frame = board._frame(task, NOW, False, {}, board.zone(NOW)[1])
    assert "goes to propose_action" in frame and "with no question" not in frame
    board.lean()
    assert "Do it with the tools this run has" in board._frame(task, NOW, False, {}, board.zone(NOW)[1])


def test_the_shortest_rhythm_the_model_reads_is_the_one_its_tasks_are_held_to(board):
    watch = {"title": "Tides", "kind": "watch", "request": "Tell me when the tide turns", "when": "often",
             "rule": {"repeat": "every", "minutes": 60}}
    ident = board.make(watch, "settings", NOW)["id"]
    ten = {"id": ident, "action": "update", "rule": {"repeat": "every", "minutes": 10}}
    assert "a task or watch every 30 minutes at the shortest" in _tool(board, "schedule_list")
    assert _tool(board, "schedule_edit", **ten).startswith("(not made: it may come every 30 minutes at the shortest, as each run")
    # A reminder runs no model and may come every minute whatever the set.
    seconds = {"title": "Tick", "kind": "remind", "request": "Tick", "when": "", "rule": {
        "repeat": "rrule", "rrule": "FREQ=MINUTELY;BYSECOND=0,30"}}
    assert _tool(board, "schedule_create", **seconds) == "(not made: it may come every minute at the shortest; offer that)"
    board.lean()
    assert "a task or watch every minute at the shortest" in _tool(board, "schedule_list")
    assert _tool(board, "schedule_edit", **ten).startswith("(changed: Tides")
    assert board.view(NOW)["limits"]["floor"] == 1


def test_a_task_paused_at_start_under_the_lean_set_is_not_told_with_the_full_sets_limit(board):
    (board.ws._runtime() / "desktop").mkdir()
    (board.ws._runtime() / "desktop" / sd.FILE).write_text(json.dumps({"tasks": [
        {"id": "a", "kind": "task", "title": "Tides", "request": "x", "active": True, "rule": "often"}]}), encoding="utf-8")
    board.lean()

    async def started() -> None:
        looping = asyncio.create_task(board.loop())
        await until_async(lambda: board.ws._main.history, step=0.01, what="the line")
        looping.cancel()
        await asyncio.gather(looping, return_exceptions=True)
    asyncio.run(started())
    (line,) = [m["text"] for m in board.ws._main.history]
    assert "more often than once a minute" in line
    # Every language has the line for one minute and says no number of minutes in it.
    assert all("{" not in i18n.t("panels.schedule.lines.heldMinute", code, titles="Tides") for code in CODES)


def test_a_rule_that_could_not_be_read_comes_back_with_forms_that_can(board):
    told = _tool(board, "schedule_create", **{**FILING, "rule": {"type": "daily", "time": "08:00"}})
    forms = [json.loads(form.replace("YYYY-MM-DD HH:MM", "2026-12-24 18:00")) for form in re.findall(r"\{[^{}]*\}", told)]
    assert {form["repeat"] for form in forms} == set(sd.REPEATS)
    tz = board.zone(NOW)[1]
    assert all(sd.clean_rule(form, NOW, tz) and not sd.problem(sd.clean_rule(form, NOW, tz), NOW, tz) for form in forms)
