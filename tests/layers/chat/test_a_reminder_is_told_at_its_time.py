"""A reminder is told at its time: the pet's line and the system's notification come when it is due, whoever holds
the main chat then (a turn of the person's, an agent's assignment, a run waiting on a question), and its line goes
into the chat once the chat is free, once. It is notified with the app window in front too, where its line may not be
seen for long. A notification that fails keeps no line from the chat; the app closed while the line waits, the next
start says the line and does not notify again. A task's run under way, or another reminder whose line waits, holds
back no reminder. A task deleted, paused, undone or moved to another time while its run waits for the chat is not run
then."""
from __future__ import annotations

import asyncio
import contextlib
import copy
import json
import threading
from datetime import datetime
from types import SimpleNamespace

import pytest
from harness.clock import Clock
from harness.model import call, held, say
from harness.wait import until, until_async

from mibo.engine import schedule as sd
from mibo.panels.schedule import Board

# Monday 7 December 2026, 10:00 on this computer's clock.
NOW = datetime(2026, 12, 7, 10, 0).timestamp()
DRINK = {"title": "喝水", "kind": "remind", "request": "该喝水了",  # copy: voice
         "rule": {"repeat": "once", "at": "2026-12-07 11:30"}}


def board(runtime, saved: list, told: list, notify=None) -> Board:
    """The scheduler of a start of the app on `runtime`, its main chat kept in `saved`; what it shows on the pet and
    notifies goes to `told`."""
    main = SimpleNamespace(conversation="main", history=list(saved), masked=str)
    main.append = main.history.extend

    def save_chat(chat) -> None:
        saved[:] = chat.history
    made = Board(SimpleNamespace(home=runtime.parent, _runtime=lambda: runtime, config=lambda: {"AGENT_LANG": "zh"},
                                 _chat_lock=asyncio.Lock(), _main=main, _save_chat=save_chat, closed=False,
                                 chat_entries=lambda items: [{"role": "assistant", "text": i["text"]} for i in items]))
    made.app = SimpleNamespace(state=SimpleNamespace(remarks=SimpleNamespace(pending=None)))
    made.said = lambda: told.append("pet")
    made.notify = notify or (lambda words, front=False, title="", chat="": told.append(words))
    return made


def stored(runtime) -> dict:
    (task,) = json.loads((runtime / "desktop" / sd.FILE).read_text(encoding="utf-8"))["tasks"]
    return task


async def test_a_reminder_due_while_the_chat_is_held_is_notified_then_and_said_once_the_chat_is_free(tmp_path,
                                                                                                     monkeypatch):
    clock, saved, told = Clock(monkeypatch, NOW), [], []
    made = board(tmp_path, saved, told)
    made.make(DRINK, "settings", NOW)
    clock.move(90 * 60)
    async with made.ws._chat_lock:
        waiting = asyncio.ensure_future(made.run(made._due(clock.now), clock.now))
        await until_async(lambda: told == ["pet", DRINK["request"]], step=0.01, what="the reminder told")
        assert told == ["pet", DRINK["request"]] and made.app.state.remarks.pending["text"] == DRINK["request"]
        # The pet says it as the reminder it is (card.js).
        assert made.app.state.remarks.pending["kind"] == "remind"
        # The line itself waits for the chat, its due time still pending.
        assert saved == [] and not waiting.done()
        assert "running" in stored(tmp_path) and stored(tmp_path)["runs"] == []
    await waiting
    (line,) = saved
    assert line["text"] == DRINK["request"] and told == ["pet", DRINK["request"]]
    task = stored(tmp_path)
    assert "running" not in task and [run["state"] for run in task["runs"]] == ["done"]


async def test_a_reminder_whose_notification_fails_is_still_said_in_the_chat(tmp_path, monkeypatch):
    clock, saved, told = Clock(monkeypatch, NOW), [], []

    def notify(words: str, front: bool, title: str, chat: str) -> None:
        raise OSError("no notification could be shown")
    made = board(tmp_path, saved, told, notify)
    made.make(DRINK, "settings", NOW)
    clock.move(90 * 60)
    await made.run(made._due(clock.now), clock.now)
    (line,) = saved
    assert line["text"] == DRINK["request"] and told == ["pet"]
    task = stored(tmp_path)
    assert "running" not in task and [run["state"] for run in task["runs"]] == ["done"]


async def test_a_reminder_told_before_the_app_closed_on_its_waiting_line_is_said_at_the_next_start_and_not_told_again(
        tmp_path, monkeypatch):
    clock, saved, told = Clock(monkeypatch, NOW), [], []
    made = board(tmp_path, saved, told)
    made.make(DRINK, "settings", NOW)
    clock.move(90 * 60)
    async with made.ws._chat_lock:
        waiting = asyncio.ensure_future(made.run(made._due(clock.now), clock.now))
        await until_async(lambda: told == ["pet", DRINK["request"]], step=0.01, what="the reminder told")
        assert told == ["pet", DRINK["request"]] and saved == []
        # The app closes here, the line never in the chat.
        waiting.cancel()
        await asyncio.gather(waiting, return_exceptions=True)
    clock.move(60)
    again, told_again = [], []
    started = board(tmp_path, again, told_again)
    assert started.recover(clock.now) == []
    await started.run(started._due(clock.now), clock.now)
    (line,) = again
    assert line["text"] == DRINK["request"] and told_again == []
    task = stored(tmp_path)
    assert "running" not in task and "retry" not in task and [run["state"] for run in task["runs"]] == ["done"]


PILL = {"title": "Pill", "kind": "remind", "request": "Take the pill", "rule": {"repeat": "once", "at": "2026-12-07 11:35"}}
DIGEST = {"title": "Digest", "kind": "task", "request": "Read the news", "rule": {"repeat": "daily", "time": "11:00"}}


@contextlib.asynccontextmanager
async def looping(made: Board):
    """The scheduler's own loop, as the app runs it."""
    task = asyncio.create_task(made.loop())
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def test_a_reminder_is_told_at_its_time_while_a_tasks_run_is_under_way(tmp_path, monkeypatch):
    clock, saved, told = Clock(monkeypatch, NOW), [], []
    made = board(tmp_path, saved, told)
    let, under_way = asyncio.Event(), []

    async def reply(conversation, parts, run):
        under_way.append(run["id"])
        await let.wait()
        return [{"type": "text", "text": "Nothing new."}]
    made.ws.character = SimpleNamespace(reply=reply)
    digest = made.make(DIGEST, "settings", NOW)
    made.make(DRINK, "settings", NOW)
    async with looping(made):
        clock.move(60 * 60)
        made.wake.set()
        await until_async(lambda: under_way, step=0.01, what="the run")
        clock.move(30 * 60)
        made.wake.set()
        await until_async(lambda: DRINK["request"] in told, step=0.01, what="the reminder told")
        # Told, and its line waits for the run's reply, which holds the chat.
        assert made.running == digest["id"] and saved == []
        let.set()
        await until_async(lambda: len(saved) == 2, step=0.01, what="both lines")
    assert [line["text"] for line in saved] == ["Nothing new.", DRINK["request"]] and under_way == [digest["id"]]
    assert told.count(DRINK["request"]) == 1


async def test_two_reminders_during_one_long_turn_are_both_told_and_both_said_after_it(tmp_path, monkeypatch):
    clock, saved, told = Clock(monkeypatch, NOW), [], []
    made = board(tmp_path, saved, told)
    made.make(DRINK, "settings", NOW)
    made.make(PILL, "settings", NOW)
    async with looping(made):
        async with made.ws._chat_lock:
            for minutes, reminder in ((90, DRINK), (5, PILL)):
                clock.move(minutes * 60)
                made.wake.set()
                await until_async(lambda reminder=reminder: reminder["request"] in told, step=0.01, what="it told")
            assert saved == []
        await until_async(lambda: len(saved) == 2, step=0.01, what="both lines")
    assert [line["text"] for line in saved] == [DRINK["request"], PILL["request"]]
    assert all("running" not in task and len(task["runs"]) == 1 for task in made.store.tasks)


async def test_a_reminder_that_comes_again_while_its_line_waits_stays_pending_until_the_second_is_said(
        tmp_path, monkeypatch):
    clock, saved, told, pending = Clock(monkeypatch, NOW), [], [], []
    made = board(tmp_path, saved, told)
    # What is on disk as each line goes into the chat.
    made.ws._save_chat = lambda chat: pending.append((len(chat.history), stored(tmp_path).get("running", {}).get("due")))
    made.make({**DRINK, "rule": {"repeat": "every", "minutes": 60}}, "settings", NOW)
    async with looping(made):
        async with made.ws._chat_lock:
            for times in (1, 2):
                clock.move(60 * 60)
                made.wake.set()
                await until_async(lambda times=times: told.count(DRINK["request"]) == times, step=0.01, what="it told")
        await until_async(lambda: len(pending) == 2, step=0.01, what="both lines")
    assert pending == [(1, NOW + 2 * 3600), (2, NOW + 2 * 3600)]
    assert "running" not in stored(tmp_path) and [run["due"] for run in stored(tmp_path)["runs"]] == [
        NOW + 3600, NOW + 2 * 3600]


async def test_two_tasks_due_together_run_one_after_the_other(tmp_path, monkeypatch):
    clock, saved = Clock(monkeypatch, NOW), []
    made = board(tmp_path, saved, [])
    under_way = []

    async def reply(conversation, parts, run):
        under_way.append(made.running)
        await asyncio.sleep(0.05)
        assert made.running == run["id"]
        return [{"type": "text", "text": run["id"]}]
    made.ws.character = SimpleNamespace(reply=reply)
    ids = [made.make({**DIGEST, "title": title}, "settings", NOW)["id"] for title in ("Digest", "Weather")]
    async with looping(made):
        clock.move(60 * 60)
        made.wake.set()
        await until_async(lambda: len(saved) == 2, step=0.01, what="both runs")
    assert under_way == ids and [line["text"] for line in saved] == ids


async def test_a_reminder_is_notified_with_the_window_in_front_too_and_a_tasks_result_is_not(tmp_path, monkeypatch):
    clock, notified = Clock(monkeypatch, NOW), []
    made = board(tmp_path, [], [], lambda words, front, title, chat: notified.append((words, front, title)))

    async def reply(conversation, parts, run):
        return [{"type": "text", "text": "Nothing new."}]
    made.ws.character = SimpleNamespace(reply=reply)
    made.make(DRINK, "settings", NOW)
    made.make(DIGEST, "settings", NOW)
    clock.move(90 * 60)
    kinds = set()
    for _ in range(2):
        await made.run(made._due(clock.now), clock.now)
        kinds.add(made.app.state.remarks.pending["kind"])
    assert sorted(notified) == [("Nothing new.", False, DIGEST["title"]), (DRINK["request"], True, DRINK["title"])]
    assert kinds == {"remind", DIGEST["kind"]}


def test_the_page_hands_a_reminder_to_its_window_as_one_to_show_in_front(app):
    told = []
    app.app.state.window = SimpleNamespace(notify=lambda *args: told.append(args), pet_look=lambda: None)
    app.workspace.schedule._tell("Take the pill", {"title": "Pill", "kind": "remind"}, front=True)
    app.workspace.schedule._tell("Nothing new.")
    assert told == [("Take the pill", True, "Pill", "chat"), ("Nothing new.", False, "", "chat")]


async def _changed_while_its_run_waits(made: Board, clock: Clock, fields: dict, change) -> tuple[dict, list]:
    """A task whose time comes while a reply holds the chat, and what that reply does to it (`change`): the task and
    the runs that reached the model once the chat was free."""
    asked = []

    async def reply(conversation, parts, run):
        asked.append(run["id"])
        return [{"type": "text", "text": "Posted."}]
    made.ws.character = SimpleNamespace(reply=reply)
    task = made.make(fields, "settings", NOW)
    clock.move(90 * 60)
    async with made.ws._chat_lock:
        waiting = asyncio.ensure_future(made.run(made._due(clock.now), clock.now))
        await until_async(lambda: "running" in task, step=0.01, what="the run waiting for the chat")
        change(task)
    await waiting
    return task, asked


@pytest.mark.parametrize("action", ["delete", "pause"])
async def test_a_task_deleted_or_paused_while_its_run_waits_for_the_chat_is_not_run(tmp_path, monkeypatch, action):
    clock, saved, told = Clock(monkeypatch, NOW), [], []
    made = board(tmp_path, saved, told)
    task, asked = await _changed_while_its_run_waits(
        made, clock, DIGEST, lambda task: made.change(task["id"], action, {}, clock.now))
    assert (asked, saved, told, task["runs"]) == ([], [], [], []) and made.running is None
    # Nor at the next start, as a time the app closed on.
    started = board(tmp_path, [], [])
    assert started.recover(clock.now) == [] and started._due(clock.now) is None


async def test_a_task_that_acts_and_is_rewritten_while_its_run_waits_is_an_offer_and_not_run(tmp_path, monkeypatch):
    clock, saved = Clock(monkeypatch, NOW), []
    made = board(tmp_path, saved, [])

    def rewritten(task: dict) -> None:
        task["acts"] = ["browser"]
        made.change(task["id"], "update", {"request": "Post the news"}, clock.now)
    task, asked = await _changed_while_its_run_waits(made, clock, DIGEST, rewritten)
    assert task["offer"] and asked == [] and saved == []


async def test_a_run_they_pressed_for_that_is_not_taken_up_yet_goes_with_the_pause(tmp_path, monkeypatch):
    clock = Clock(monkeypatch, NOW)
    made = board(tmp_path, [], [])
    task = made.make(DIGEST, "settings", NOW)
    made.run_now(task["id"])
    made.change(task["id"], "pause", {}, NOW)
    assert made._due(clock.now) is None


async def test_a_task_undone_while_its_run_waits_is_not_run_and_a_deletion_undone_brings_no_run_back(tmp_path, monkeypatch):
    clock, saved = Clock(monkeypatch, NOW), []
    made = board(tmp_path, saved, [])

    def undone(task: dict) -> None:
        # As a task a reply made: its Undo takes it away.
        made._changing(task["id"], None)
        made.take_back(task["id"])
    _task, asked = await _changed_while_its_run_waits(made, clock, DIGEST, undone)
    assert asked == [] and made.store.tasks == []

    def deleted_and_undone(task: dict) -> None:
        made._changing(task["id"], copy.deepcopy(task))
        made.change(task["id"], "delete", {}, clock.now)
        made.take_back(task["id"])
    clock.move(-90 * 60)
    _task, asked = await _changed_while_its_run_waits(made, clock, DIGEST, deleted_and_undone)
    assert asked == [] and saved == []
    started = board(tmp_path, [], [])
    assert started.recover(clock.now) == [] and started._due(clock.now) is None
    (back,) = started.store.tasks
    assert back["active"] and back["next"] > clock.now and "running" not in back


async def test_a_one_time_task_renamed_while_its_run_waits_is_run(tmp_path, monkeypatch):
    clock, saved = Clock(monkeypatch, NOW), []
    made = board(tmp_path, saved, [])
    task, asked = await _changed_while_its_run_waits(
        made, clock, {**DIGEST, "rule": DRINK["rule"]},
        lambda task: made.change(task["id"], "update", {"title": "Morning news"}, clock.now))
    assert asked == [task["id"]] and [line["text"] for line in saved] == ["Posted."]
    assert not task["active"] and [run["state"] for run in task["runs"]] == ["done"]


@pytest.mark.parametrize("rule", [DIGEST["rule"], DRINK["rule"]])
async def test_a_task_moved_to_another_time_while_its_run_waits_runs_at_the_new_time_alone(tmp_path, monkeypatch, rule):
    clock, saved = Clock(monkeypatch, NOW), []
    made = board(tmp_path, saved, [])
    later = {"repeat": rule["repeat"], "time": "12:00"} if rule["repeat"] != "once" else {"repeat": "once", "in": 60}
    task, asked = await _changed_while_its_run_waits(
        made, clock, {**DIGEST, "rule": rule}, lambda task: made.change(task["id"], "update", {"rule": later}, clock.now))
    assert asked == [] and saved == [] and task["active"] and made._due(clock.now) is None
    clock.move(task["next"] - clock.now)
    await made.run(made._due(clock.now), clock.now)
    assert asked == [task["id"]] and len(saved) == 1


async def test_a_run_they_pressed_for_goes_ahead_when_the_task_is_moved_to_another_time(tmp_path, monkeypatch):
    clock = Clock(monkeypatch, NOW)
    made = board(tmp_path, [], [])

    def pressed(task: dict) -> None:
        task["running"]["by"] = "hand"
        made.change(task["id"], "update", {"rule": {"repeat": "daily", "time": "23:00"}}, clock.now)
    task, asked = await _changed_while_its_run_waits(made, clock, DIGEST, pressed)
    assert asked == [task["id"]]


def test_a_task_that_is_set_has_the_window_expect_its_notifications(app, monkeypatch):
    """macOS asks the person whether the app may notify: while they are here, not at the reminder's time."""
    seen = []
    monkeypatch.setattr(app.app.state, "window", SimpleNamespace(expect_notices=lambda: seen.append("asked")), raising=False)
    assert app.post("/api/schedule", {"action": "create", "fields": DIGEST}).status_code == 200
    assert seen == ["asked"]


def test_a_task_the_chat_deletes_as_its_time_comes_is_deleted_and_not_run(app):
    (task,) = app.post("/api/schedule", {"action": "create", "fields": DIGEST}).json()["tasks"]
    board, gate, answered = app.workspace.schedule, threading.Event(), []
    app.model.script(held(gate, call("schedule_edit", id=task["id"], action="delete")), say("It is deleted."))
    sent = threading.Thread(target=lambda: answered.append(app.post("/api/chat", {
        "text": "No news in the morning any more", "chat": "main", "attachments": []}).json()))
    sent.start()
    try:
        until(lambda: app.model.asked(), 10, 0.02, "the reply under way")
        app.post("/api/schedule", {"action": "run", "id": task["id"]})
        until(lambda: "running" in board.store.tasks[0], 10, 0.02, "the run waiting for the chat")
    finally:
        gate.set()
        sent.join(30)
    until(lambda: board.work is None, 10, 0.02, "the run let go")
    assert answered[0]["reply"] == "It is deleted." and app.get("/api/schedule").json()["tasks"] == []
    # The reply's two rounds and no run's; its deletion undone brings back the task, not the run.
    assert len(app.model.asked()) == 2
    row = next(m["schedule"][0] for m in answered[0]["messages"] if m.get("schedule"))
    app.post("/api/schedule/undo", {"id": task["id"], "reply": row["reply"]})
    (back,) = board.store.tasks
    assert back["active"] and "running" not in back and back["runs"] == []
