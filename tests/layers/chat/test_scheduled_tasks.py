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
from harness.model import call, fail, hang, say
from harness.page import measured
from harness.wait import until, until_async

from mibo.engine import mcp_offer
from mibo.engine import schedule as sd
from mibo.feed import life
from mibo.panels.schedule import Board
from mibo.text import clock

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


def test_a_task_made_in_a_reply_that_never_came_has_its_undo_under_what_that_reply_did(app, turn, monkeypatch):
    with monkeypatch.context() as patch:
        # The page gives the reply up while the model is at its last words.
        patch.setattr(app.workspace, "turn_s", lambda: 5.0)
        late = turn("Remind me to drink water in 90 minutes", call("schedule_create", **DRINK, when="in 90 minutes", rule={
            "repeat": "once", "in": 90}), hang())
    assert late.status >= 400
    kept = app.get("/api/chat/history").json()["messages"][-1]
    (row,) = kept["schedule"]
    assert (kept["why"]["code"], row["state"]) == ("timeout", "made")
    after = turn("What is the capital of France?", say("Paris."))
    assert not any(entry.get("schedule") for entry in after.entries)
    assert app.post("/api/schedule/undo", {"id": row["id"], "reply": row["reply"]}).status_code == 200 and _tasks(app) == []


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
    main = SimpleNamespace(conversation="main", history=list(saved), masked=str)
    main.append = main.history.extend

    def save_chat(chat) -> None:
        saved[:] = chat.history
    made = Board(SimpleNamespace(home=runtime.parent, _runtime=lambda: runtime, config=lambda: {"AGENT_LANG": "zh"},
                                 _chat_lock=asyncio.Lock(), _main=main, _save_chat=save_chat))
    made.app = SimpleNamespace(state=SimpleNamespace())
    return made


def stored(runtime) -> dict:
    (task,) = json.loads((runtime / "desktop" / sd.FILE).read_text(encoding="utf-8"))["tasks"]
    return task


def test_the_messages_an_earlier_version_kept_beside_every_task_go_as_the_app_starts(tmp_path, monkeypatch):
    clock = Clock(monkeypatch, NOW)
    task = board(tmp_path, []).make({**DRINK, "rule": HALF_PAST_ELEVEN}, "settings", clock.now)
    assert "words" not in task["made"]
    place = tmp_path / "desktop" / sd.FILE
    for scope in ({}, {"scope": {"site": "weibo.com", "act": "post"}}):
        place.write_text(json.dumps({"tasks": [{**task, **scope, "made": {"at": NOW, "by": "chat", "words": "My test came back"}}]}),
                         encoding="utf-8")
        board(tmp_path, [])._store()
        # Beside one that acts by itself it stays: the review of each act reads it.
        assert ("My test came back" in place.read_text(encoding="utf-8")) is bool(scope)


async def test_a_reminder_the_app_closed_on_while_the_chat_was_busy_is_said_once_after_the_restart(tmp_path, monkeypatch):
    clock, saved = Clock(monkeypatch, NOW), []
    first = board(tmp_path, saved)
    due = first.make({**DRINK, "rule": HALF_PAST_ELEVEN}, "settings", NOW)["next"]
    clock.move(90 * 60)
    # Their turn holds the chat when it comes due: the line waits for it, and the app closes meanwhile.
    async with first.ws._chat_lock:
        waiting = asyncio.ensure_future(first.run(first._due(clock.now), clock.now))
        await until_async(lambda: "running" in stored(tmp_path), step=0.01, what="the pending due time")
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
    until(replied, 30, 0.05, "the run's reply")
    time.sleep(0.2)
    assert json.loads((app.workspace.desktop / sd.FILE).read_text(encoding="utf-8"))["tasks"][0]["running"]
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


def test_with_strong_models_a_task_keeps_the_rhythm_they_ask_for_and_its_runs_a_day_are_not_counted(app, monkeypatch):
    from mibo import guards
    from mibo.safety import acting
    monkeypatch.setattr(acting, "guardrails", lambda workspace: {"set": guards.LEAN})
    tides = {"title": "Tides", "kind": "task", "request": "Look up today's tides", "rule": {"repeat": "every", "minutes": 5}}
    made = app.post("/api/schedule", {"action": "create", "fields": tides})
    # 288 runs a day: past the full set's 48, bounded by the person's spending limit alone (model/spend.py).
    assert made.status_code == 200 and [task["active"] for task in made.json()["tasks"]] == [True]


# -- catching up after the app was closed ---------------------------------------------------------------------

NEW_YORK = clock.zone("America/New_York")


def _chain(rule: dict, due: float, now: float, tz) -> tuple[float, int]:
    """The times from `due` to `now` one next_after at a time: what a catch-up must come to."""
    last, count = due, 1
    while (nxt := sd.next_after(rule, last, tz)) is not None and nxt <= now:
        last, count = nxt, count + 1
    return last, count


def test_three_days_of_a_reminder_every_minute_are_counted_whole():
    rule = {"repeat": "every", "minutes": 1, "anchor": NOW}
    assert sd.caught_up(rule, NOW, NOW + 3 * 86400, NEW_YORK) == (NOW + 4320 * 60, 4321, True)
    # Between two of its times, and before its first.
    assert sd.caught_up(rule, NOW, NOW + 3 * 86400 + 59, NEW_YORK) == (NOW + 4320 * 60, 4321, True)
    assert sd.caught_up(rule, NOW - 30, NOW + 90, NEW_YORK) == (NOW + 60, 3, True)
    assert sd.caught_up(rule, NOW, NOW + 30, NEW_YORK) == (NOW, 1, True)
    assert sd.caught_up({"repeat": "once", "at": NOW}, NOW, NOW + 86400, NEW_YORK) == (NOW, 1, True)


@pytest.mark.parametrize(("rule", "start", "days"), [
    # Across the end of daylight saving in New York (1 November 2026).
    ({"repeat": "daily", "time": "01:30"}, datetime(2026, 10, 25, 1, 30), 14),
    ({"repeat": "weekdays", "time": "08:00"}, datetime(2026, 10, 26, 8, 0), 40),
    ({"repeat": "monthly", "day": 31, "time": "09:00"}, datetime(2026, 1, 31, 9, 0), 400),
    # Every quarter hour across the start of daylight saving (8 March 2026), whose 02:00 to 03:00 never comes.
    ({"repeat": "rrule", "rrule": "FREQ=MINUTELY;INTERVAL=15", "time": "00:00", "since": "2026-03-07"},
     datetime(2026, 3, 7, 0, 0), 2),
])
def test_a_catch_up_over_wall_times_comes_to_what_each_next_time_comes_to(rule, start, days):
    due = start.replace(tzinfo=NEW_YORK).timestamp()
    now = due + days * 86400 + 600
    last, count = _chain(rule, due, now, NEW_YORK)
    assert count > 1 and sd.caught_up(rule, due, now, NEW_YORK) == (last, count, True)


def test_past_the_most_it_walks_a_catch_up_says_more_fell_and_still_finds_the_last_time(monkeypatch):
    monkeypatch.setattr(sd, "CATCH_UP_MAX", 50)
    rule = {"repeat": "rrule", "rrule": "FREQ=MINUTELY;INTERVAL=5", "time": "00:00", "since": "2026-12-07"}
    due = datetime(2026, 12, 7, 0, 0, tzinfo=NEW_YORK).timestamp()
    now = due + 86400 + 120
    assert sd.caught_up(rule, due, now, NEW_YORK) == (due + 86400, 51, False)
    # Times that end before now: the last of them.
    ended = {**rule, "rrule": "FREQ=MINUTELY;INTERVAL=5;UNTIL=20261207T080000"}
    assert sd.caught_up(ended, due, now + 30 * 86400, NEW_YORK) == (due + 8 * 3600, 51, False)


async def test_a_reminder_late_by_three_days_says_every_time_it_missed(tmp_path, monkeypatch):
    clock, saved = Clock(monkeypatch, NOW), []
    made = board(tmp_path, saved)
    task = made.make({**DRINK, "rule": {"repeat": "every", "minutes": 1}}, "settings", NOW)
    clock.move(3 * 86400 + 30)
    await made.run(made._due(clock.now), clock.now)
    (said,) = saved
    # Its first time a minute after it was made; the last, half a minute ago, is the one said.
    assert (said["task"]["due"], said["task"]["missed"]) == (int(NOW) + 4320 * 60, 4319)
    assert "missedMore" not in said["task"] and task["next"] == NOW + 4321 * 60
    assert stored(tmp_path)["runs"][-1]["missed"] == 4319


async def test_a_run_past_the_most_a_catch_up_walks_tells_the_page_and_the_model_more_were_missed(
        tmp_path, monkeypatch):
    monkeypatch.setattr(sd, "CATCH_UP_MAX", 50)
    clock, saved = Clock(monkeypatch, NOW), []
    made = board(tmp_path, saved)
    made.make({**DRINK, "rule": {"repeat": "rrule", "rrule": "FREQ=HOURLY", "time": "10:00"}}, "settings", NOW)
    clock.move(4 * 86400 + 30)
    task = made._due(clock.now)
    _name, tz = made.zone(clock.now)
    due, missed = made._due_time(task, None, False, clock.now, tz)
    assert (due, missed) == (NOW + 4 * 86400, {"missed": 50, "missedMore": True})
    assert "and more than 50 earlier times were missed" in made._frame(task, due, True, missed, tz)
    assert made._mark(task, due, True, missed)["missedMore"] is True
