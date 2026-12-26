"""The computer's clock wrong for a while, behind (an empty battery, another system that keeps it in UTC) or ahead, and then
right again: a repeating task runs none of its times twice and counts none as missed that it ran, and one waiting for its
second try has it as soon as it would have had it."""
from __future__ import annotations

import asyncio
from datetime import datetime
from types import SimpleNamespace

import pytest
from harness.clock import Clock

from mibo.engine import schedule as sd
from mibo.panels.schedule import Board

HOUR, DAY = 3600, 86400
# Monday 7 December 2026, 10:00 on this computer's clock.
NOW = datetime(2026, 12, 7, 10, 0).timestamp()
REPORT = {"title": "Report", "kind": "task", "request": "Send the day's report", "rule": {"repeat": "daily", "time": "11:00"}}
STRETCH = {"title": "Stretch", "kind": "remind", "request": "Stand up", "rule": {"repeat": "every", "minutes": 60}}


@pytest.fixture
def clock(monkeypatch) -> Clock:
    return Clock(monkeypatch, NOW)


class Days:
    """A board, and what it did: `ran`, each run and reminder by when it was due and how many before it were missed."""

    def __init__(self, home, clock: Clock) -> None:
        self.home, self.clock, self.fails = home, clock, False
        main = SimpleNamespace(id="main", conversation="main", history=[], masked=str)
        main.append = main.history.extend
        self.ws = SimpleNamespace(home=home, _runtime=lambda: home, config=lambda: {"UI_LANG": "en"}, closed=False,
                                  _chat_lock=asyncio.Lock(), _main=main, _save_chat=lambda chat: None,
                                  chat_entries=lambda items: [{"role": "assistant", "text": i["text"]} for i in items],
                                  character=SimpleNamespace(reply=self.reply))
        self.started()

    async def reply(self, conversation, parts, run):
        if self.fails:
            raise ConnectionError("no answer")
        return [{"type": "text", "text": "Sent."}]

    def started(self) -> None:
        self.board = Board(self.ws)
        self.board.app = SimpleNamespace(state=SimpleNamespace())
        self.board._begin()

    async def look(self) -> None:
        """What the loop does at one look, and the runs it starts."""
        now = self.clock.now
        self.board._reclock(now)
        self.board._go_on(now)
        self.board._rezone(now)
        while (task := self.board._due(now)) is not None:
            await self.board.run(task, now)

    async def passes(self, seconds: float, every: float = HOUR / 2) -> None:
        end = self.clock.now + seconds
        while self.clock.now < end:
            self.clock.move(min(every, end - self.clock.now))
            await self.look()

    def ran(self) -> list[tuple]:
        return [(datetime.fromtimestamp(m["task"]["due"]).strftime("%d %H:%M"), m["task"].get("missed", 0))
                for m in self.ws._main.history if not m["task"].get("failed")]


@pytest.mark.parametrize("fields", [REPORT, {**REPORT, "kind": "remind"}], ids=["a task", "a reminder"])
async def test_what_ran_today_is_not_run_again_once_a_clock_years_behind_is_right(tmp_path, clock, fields):
    days = Days(tmp_path, clock)
    days.board.make(fields, "settings", clock.now)
    await days.passes(DAY + 2 * HOUR)
    assert days.ran() == [("07 11:00", 0), ("08 11:00", 0)]
    right = clock.now
    clock.now = datetime(2020, 1, 1, 0, 0).timestamp()
    days.started()
    await days.look()
    clock.now = right + 60
    await days.passes(2 * HOUR)
    assert days.ran() == [("07 11:00", 0), ("08 11:00", 0)]
    await days.passes(DAY)
    assert days.ran()[2:] == [("09 11:00", 0)]


async def test_the_hours_said_before_a_clock_went_eight_hours_behind_are_neither_said_again_nor_missed(tmp_path, clock):
    days = Days(tmp_path, clock)
    days.board.make(STRETCH, "settings", clock.now)
    await days.passes(5 * HOUR)
    said = [(f"07 {hour}:00", 0) for hour in range(11, 16)]
    assert days.ran() == said
    clock.move(-8 * HOUR)
    days.started()
    await days.look()
    clock.move(8 * HOUR + 60)
    await days.look()
    assert days.ran() == said
    # Closed over three of its hours: the last is told, with the two before it.
    clock.move(3 * HOUR)
    await days.look()
    assert days.ran() == [*said, ("07 18:00", 2)]


async def test_hours_that_come_again_after_a_clock_was_ahead_are_said(tmp_path, clock):
    days = Days(tmp_path, clock)
    days.board.make(STRETCH, "settings", clock.now)
    clock.move(12 * HOUR)
    await days.passes(8 * HOUR)
    before = len(days.ran())
    clock.move(-12 * HOUR)
    await days.passes(5 * HOUR)
    # The three latest of them were told minutes ago (`_reclock`).
    assert [due for due, _ in days.ran()[before:]] == ["07 19:00", "07 20:00", "07 21:00", "07 22:00", "07 23:00"]


async def test_a_reminder_put_off_before_a_clock_was_ahead_for_a_moment_comes_when_it_was_put_off_to(tmp_path, clock):
    days = Days(tmp_path, clock)
    task = days.board.make({**STRETCH, "rule": {"repeat": "daily", "time": "09:00"}}, "settings", clock.now)
    days.board.later(task["id"], 20 * 60, clock.now)
    clock.move(8 * HOUR)
    await days.look()
    clock.move(-8 * HOUR)
    await days.look()
    await days.passes(19 * HOUR + 1800)
    # Its rhythm goes on after it (`later`), so nothing else is said till then.
    assert days.ran() == []
    await days.passes(HOUR)
    assert days.ran() == [("08 06:00", 0)]


async def test_a_second_try_is_had_when_the_clock_that_was_a_year_ahead_is_right(tmp_path, clock):
    days = Days(tmp_path, clock)
    task = days.board.make(REPORT, "settings", clock.now)
    clock.move(365 * DAY)
    days.fails = True
    await days.look()
    assert task["retry"]["at"] == clock.now + sd.RETRY_S and days.ran() == []
    days.fails = False
    clock.move(-365 * DAY)
    await days.look()
    assert task["retry"]["at"] == clock.now + sd.RETRY_S and task["retry"]["due"] <= clock.now
    await days.passes(sd.RETRY_S + 60, every=60)
    assert len(days.ran()) == 1 and "retry" not in task
    # And its days go on from the clock as it is now.
    await days.passes(2 * DAY)
    assert days.ran()[1:] == [("07 11:00", 0), ("08 11:00", 0)]
