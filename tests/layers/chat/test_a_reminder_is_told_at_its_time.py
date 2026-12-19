"""A reminder is told at its time: the pet's line and the system's notification come when it is due, whoever holds
the main chat then (a turn of the person's, an agent's assignment, a run waiting on a question), and its line goes
into the chat once the chat is free, once. A notification that fails keeps no line from the chat; the app closed
while the line waits, the next start says the line and does not notify again."""
from __future__ import annotations

import asyncio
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
                                 _chat_lock=asyncio.Lock(), _main=main, _save_chat=save_chat))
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
