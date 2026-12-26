"""A task that waits ends when it is cancelled, whatever comes in the same moment (system/waits.py)."""
from __future__ import annotations

import asyncio

import pytest

from mibo.system.waits import within, woken


async def test_a_cancel_that_comes_as_the_event_is_set_is_not_lost():
    event = asyncio.Event()
    waiting = asyncio.ensure_future(woken(event, 60))
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    event.set()
    # The wait inside has its answer now; the one around it has not looked yet.
    await asyncio.sleep(0)
    waiting.cancel()
    with pytest.raises(asyncio.CancelledError):
        await waiting


async def test_it_ends_at_the_event_or_when_the_time_is_up():
    event = asyncio.Event()
    await woken(event, 0)
    assert not event.is_set()
    event.set()
    await asyncio.wait_for(woken(event, 60), 10)


async def test_a_cancel_that_comes_as_the_answer_does_is_not_lost():
    answer = asyncio.get_running_loop().create_future()
    waiting = asyncio.ensure_future(within(answer, 60))
    await asyncio.sleep(0)
    answer.set_result("there")
    waiting.cancel()
    with pytest.raises(asyncio.CancelledError):
        await waiting


async def test_it_gives_what_the_work_gives_and_ends_work_that_takes_too_long():
    async def work(seconds: float) -> str:
        await asyncio.sleep(seconds)
        return "done"
    assert await within(work(0), 10) == "done"
    slow = asyncio.ensure_future(work(60))
    with pytest.raises(asyncio.TimeoutError):
        await within(slow, 0)
    with pytest.raises(asyncio.CancelledError):
        await slow
