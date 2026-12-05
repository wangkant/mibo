"""A scheduled task keeps the time the model's rule gives, which code holds to its fields and reckons from now
where the rule counts from now; the person's words never set it, whatever part of them the app can read, and a
change takes a whole new rule. A due time is kept as pending before anything else and recorded as done only
once what it says is in the main chat: one the app closed on before that is said at the next start, once, and
one whose words reached the chat before the app closed is not said or run again."""
from __future__ import annotations

import asyncio
import contextlib
import json
import time
from datetime import datetime
from types import SimpleNamespace

import pytest
from harness.clock import Clock
from harness.model import call, fail, say
from harness.page import measured

from mibo import life, mcp_offer
from mibo import schedule as sd
from mibo.panels.schedule import Board

# Monday 7 December 2026, 10:00 on this computer's clock.
NOW = datetime(2026, 12, 7, 10, 0).timestamp()
DRINK = {"title": "喝水", "kind": "remind", "request": "该喝水了"}  # copy: voice
HALF_PAST_ELEVEN = {"repeat": "once", "at": "2026-12-07 11:30"}


def _tasks(app) -> list[dict]:
    return app.get("/api/schedule").json()["tasks"]


@pytest.mark.parametrize(("said", "when", "rule"), [
    ("1小时30分钟后提醒我喝水", "1小时30分钟后", HALF_PAST_ELEVEN),  # copy: voice
    ("remind me to drink water in 1 hour 30 minutes", "in 1 hour 30 minutes", {"repeat": "once", "in": 90}),
    ("一个半小时后提醒我喝水", "一个半小时后", {"repeat": "once", "in": 90}),  # copy: voice
    ("1時間30分後に水を飲むようにリマインドして", "1時間30分後", {"repeat": "once", "in": 90}),
    ("Erinnere mich in 1 Stunde und 30 Minuten ans Trinken", "in 1 Stunde und 30 Minuten",
     HALF_PAST_ELEVEN),
])
def test_a_reminder_keeps_the_time_of_the_models_rule_whatever_part_of_their_words_the_app_reads(
        app, turn, monkeypatch, said, when, rule):
    Clock(monkeypatch, NOW)
    done = turn(said, [call("schedule_create", **DRINK, when=when, rule=rule)], say("好。"))  # copy: voice
    made = done.result_of(done.calls()[0]["id"])
    (task,) = _tasks(app)
    assert task["next"] == NOW + 90 * 60 and task["rule"] == {"repeat": "once", "at": NOW + 90 * 60}
    # They gave the time, so it is said back as theirs.
    assert made.startswith("(made: 喝水 · Once · Mon 7 Dec 11:30") and "your choice" not in made


def test_words_alone_set_no_time_and_a_change_takes_a_whole_new_rule(app, turn, monkeypatch):
    Clock(monkeypatch, NOW)
    refused = app.post("/api/schedule", {"action": "create", "fields": {**DRINK, "when": "in 1 hour 30 minutes"}})
    assert (refused.status_code, refused.json(), _tasks(app)) == (400, {"error": "schedule_when_unclear"}, [])
    (task,) = app.post("/api/schedule", {"action": "create", "fields": {
        **DRINK, "rule": {"repeat": "daily", "time": "08:00"}}}).json()["tasks"]
    done = turn("把喝水提醒改到九点",  # copy: voice
                [call("schedule_edit", id=task["id"], action="update", rule={"time": "09:00"})],
                [call("schedule_edit", id=task["id"], action="update", rule={"repeat": "daily", "time": "09:00"})],
                say("改好了。"))  # copy: voice
    part, whole = (done.result_of(one["id"]) for one in done.calls())
    assert part.startswith("(not done: `rule` could not be read") and whole.startswith("(changed: 喝水 · Daily 09:00")
    (task,) = _tasks(app)
    assert task["rule"] == {"repeat": "daily", "time": "09:00"} and task["next"] == NOW + 23 * 3600


def board(runtime, saved: list) -> Board:
    """The scheduler of a start of the app on `runtime`: its main chat holds what the last save of the chat kept
    (`saved`), and a save of the chat keeps it there; what was not saved is gone, as when the app closes."""
    main = SimpleNamespace(conversation="main", history=list(saved))
    main.append = main.history.extend

    def save_chat(chat) -> None:
        saved[:] = chat.history
    made = Board(SimpleNamespace(_runtime=lambda: runtime, config=lambda: {"AGENT_LANG": "zh"},
                                 _chat_lock=asyncio.Lock(), _main=main, _save_chat=save_chat))
    made.app = SimpleNamespace(state=SimpleNamespace())
    return made


def stored(runtime) -> dict:
    (task,) = json.loads((runtime / "desktop" / sd.FILE).read_text(encoding="utf-8"))["tasks"]
    return task


async def test_a_reminder_the_app_closed_on_while_the_chat_was_busy_is_said_once_after_the_restart(tmp_path, monkeypatch):
    clock, saved = Clock(monkeypatch, NOW), []
    first = board(tmp_path, saved)
    due = first.make({**DRINK, "rule": HALF_PAST_ELEVEN}, "settings", NOW)["next"]
    clock.move(90 * 60)
    # Their turn holds the chat when it comes due: the line waits for it, and the app closes meanwhile.
    async with first.ws._chat_lock:
        waiting = asyncio.ensure_future(first.run(first._due(clock.now), clock.now))
        await asyncio.sleep(0.1)
        pending = stored(tmp_path)
        assert pending["running"]["due"] == due and pending["runs"] == [] and saved == []
        waiting.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await waiting
    clock.move(600)
    second = board(tmp_path, saved)
    assert second.recover(clock.now) == []
    await second.run(second._due(clock.now), clock.now)
    (said,) = saved
    assert said["text"] == "该喝水了" and (said["task"]["id"], said["task"]["due"], said["task"]["late"]) == (
        pending["id"], int(due), True)
    task = stored(tmp_path)
    assert "running" not in task and [run["state"] for run in task["runs"]] == ["done"]
    # Started again, nothing is said twice.
    third = board(tmp_path, saved)
    assert third.recover(clock.now) == [] and third._due(clock.now) is None and len(saved) == 1


async def test_a_reminder_said_just_before_the_app_closed_is_not_said_again(tmp_path, monkeypatch):
    clock, saved = Clock(monkeypatch, NOW), []
    first = board(tmp_path, saved)
    first.make({**DRINK, "rule": HALF_PAST_ELEVEN}, "settings", NOW)
    clock.move(90 * 60)
    keep = first.store.save

    def closing() -> None:
        # The app closes once the line is in the chat, before the task's record is written.
        if saved:
            raise RuntimeError("the app closed")
        keep()
    first.store.save = closing
    with pytest.raises(RuntimeError):
        await first.run(first._due(clock.now), clock.now)
    assert stored(tmp_path)["running"] and len(saved) == 1
    second = board(tmp_path, saved)
    assert second.recover(clock.now) == [] and second._due(clock.now) is None and len(saved) == 1
    task = stored(tmp_path)
    assert "running" not in task and not task.get("retry") and [run["state"] for run in task["runs"]] == ["done"]


def test_a_runs_reply_in_the_chat_before_the_app_closed_is_neither_run_nor_said_again(app, monkeypatch):
    (task,) = app.post("/api/schedule", {"action": "create", "fields": {
        "title": "Tides", "kind": "task", "request": "Look up today's tides",
        "rule": {"repeat": "daily", "time": "08:00"}}}).json()["tasks"]
    ours = app.workspace.schedule
    keep = ours.store.save

    def replied() -> bool:
        return any((m.get("task") or {}).get("id") == task["id"] for m in app.workspace._main.history)

    def closing() -> None:
        # The app closes once the run's reply is in the chat, before the task's record is written.
        if replied():
            raise RuntimeError("the app closed")
        keep()
    monkeypatch.setattr(ours.store, "save", closing)
    app.model.script(say("High tide at 7."))
    app.post("/api/schedule", {"action": "run", "id": task["id"]})
    waited = time.monotonic() + 30
    while not replied() and time.monotonic() < waited:
        time.sleep(0.05)
    time.sleep(0.2)
    assert json.loads((app.home / "runtime" / "desktop" / sd.FILE).read_text(encoding="utf-8"))["tasks"][0]["running"]
    # The next start reads the same store and chat.
    restarted = Board(app.workspace)
    assert restarted.recover(life.clock()) == [] and restarted._due(life.clock()) is None
    (kept,) = restarted.store.tasks
    assert "running" not in kept and not kept.get("retry") and [run["state"] for run in kept["runs"]] == ["done"]
    assert [m["text"] for m in app.get("/api/chat/history").json()["messages"]] == ["High tide at 7."]


def test_a_reminder_the_smallest_set_up_finds_behind_find_tools_is_made_without_a_question(app, turn, monkeypatch):
    # The smallest window leaves schedule_create behind find_tools; loading the app's own tool reads nothing outside.
    app.model.window = 8192
    measured(app, context=8192)
    app.model.script(fail(500), purpose="fold")
    Clock(monkeypatch, NOW)
    daily = {"repeat": "daily", "time": "08:00"}
    done = turn("每天早上八点提醒我喝水", [call(mcp_offer.FIND, query="schedule_create")],  # copy: voice
                [call("schedule_create", **DRINK, when="每天早上八点", rule=daily)], say("好。"))  # copy: voice
    found, made = (done.result_of(one["id"]) for one in done.calls())
    (task,) = _tasks(app)
    assert "schedule_create" in found and "schedule_create" not in [t["function"]["name"] for t in
                                                                     done.asked()[0]["tools"]]
    assert made.startswith("(made: 喝水 · Daily 08:00") and task["active"] and not task["offer"]
    assert done.questions == []


async def test_a_once_that_came_is_set_again_by_a_new_time_and_one_they_paused_stays_paused(tmp_path, monkeypatch):
    clock, saved = Clock(monkeypatch, NOW), []
    made = board(tmp_path, saved)
    came = made.make({**DRINK, "rule": HALF_PAST_ELEVEN}, "settings", NOW)
    paused = made.make({**DRINK, "title": "吃药", "rule": HALF_PAST_ELEVEN}, "settings", NOW)  # copy: voice
    made.change(paused["id"], "pause", {}, NOW)
    clock.move(90 * 60)
    await made.run(made._due(clock.now), clock.now)
    assert (came["active"], came["next"]) == (False, None) and saved
    three = {"repeat": "once", "at": "2026-12-07 15:00"}
    for task in (came, paused):
        made.change(task["id"], "update", {"rule": three}, clock.now)
    assert (came["active"], came["next"]) == (True, datetime(2026, 12, 7, 15, 0).timestamp())
    assert paused["active"] is False


def test_a_reminder_may_come_every_few_minutes_and_a_task_that_runs_the_model_may_not(app):
    every_five = {"repeat": "every", "minutes": 5}
    (made,) = app.post("/api/schedule", {"action": "create", "fields": {**DRINK, "rule": every_five}}).json()["tasks"]
    assert made["active"] and made["rule"]["minutes"] == 5
    refused = app.post("/api/schedule", {"action": "create", "fields": {
        "title": "Tides", "kind": "task", "request": "Look up today's tides", "rule": every_five}})
    assert (refused.status_code, refused.json()) == (400, {"error": "schedule_too_often"})
