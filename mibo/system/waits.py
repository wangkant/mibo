"""Waiting that a loop can be ended in."""
from __future__ import annotations

import asyncio
from collections.abc import Awaitable
from typing import TypeVar

T = TypeVar("T")


async def at_once() -> None:
    """Nothing to wait for."""


async def woken(event: asyncio.Event, seconds: float) -> None:
    """Until `event` is set or `seconds` have passed. Not asyncio.wait_for: before Python 3.12 it loses a cancel that
    comes as the event is set, and the loop it should have ended goes on."""
    waiting = asyncio.ensure_future(event.wait())
    try:
        await asyncio.wait({waiting}, timeout=seconds)
    finally:
        waiting.cancel()


async def within(work: Awaitable[T], seconds: float) -> T:
    """What `work` gives, or asyncio.TimeoutError and `work` cancelled once `seconds` have passed. For a task that is ended by a
    cancel, not asyncio.wait_for, as for `woken`."""
    doing = asyncio.ensure_future(work)
    try:
        await asyncio.wait({doing}, timeout=seconds)
        if not doing.done():
            raise asyncio.TimeoutError
        return doing.result()
    finally:
        doing.cancel()
