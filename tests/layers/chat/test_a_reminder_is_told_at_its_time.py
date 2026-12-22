"""A reminder is told at its time: the pet's line and the system's notification come when it is due, whoever holds
the main chat then (a turn of the person's, an agent's assignment, a run waiting on a question), and its line goes
into the chat once the chat is free, once. A notification that fails keeps no line from the chat; the app closed
while the line waits, the next start says the line and does not notify again. A task's run under way, or another
reminder whose line waits, holds back no reminder."""
from __future__ import annotations

import asyncio
import contextlib
import json
from datetime import datetime
from types import SimpleNamespace

from harness.clock import Clock
from harness.wait import until_async

from mibo.engine import schedule as sd
from mibo.panels.schedule import Board

# Monday 7 December 2026, 10:00 on this computer's clock.
NOW = datetime(2026, 12, 7, 10, 0).timestamp()
DRINK = {"title": "喝水", "kind": "remind", "request": "该喝水了",  # copy: voice
         "rule": {"repeat": "once", "at": "2026-12-07 11:30"}}


def board(runtime, saved: list, told: list, notify=None) -> Board:
    """The scheduler of a start of the app on `runtime`, its main chat kept in `saved`; what it shows on the pet and
    notifies goes to `told`."""
    main = SimpleNamespace(conversation="main", history=list(saved))
    main.append = main.history.extend

    def save_chat(chat) -> None:
        saved[:] = chat.history
    made = Board(SimpleNamespace(home=runtime.parent, _runtime=lambda: runtime, config=lambda: {"AGENT_LANG": "zh"},
                                 _chat_lock=asyncio.Lock(), _main=main, _save_chat=save_chat, closed=False,
                                 chat_entries=lambda items: [{"role": "assistant", "text": i["text"]} for i in items]))
    made.app = SimpleNamespace(state=SimpleNamespace(remarks=SimpleNamespace(pending=None)))
    made.said = lambda: told.append("pet")
    made.notify = notify or told.append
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

    def notify(words: str) -> None:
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
