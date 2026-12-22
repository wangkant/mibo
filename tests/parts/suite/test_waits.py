"""A loop that waits to be woken ends when it is cancelled, whatever comes in the same moment (system/waits.py)."""
from __future__ import annotations

import asyncio

import pytest

from mibo.system.waits import woken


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
