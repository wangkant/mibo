"""Waiting that a loop can be ended in."""
from __future__ import annotations

import asyncio


async def woken(event: asyncio.Event, seconds: float) -> None:
    """Until `event` is set or `seconds` have passed. Not asyncio.wait_for: before Python 3.12 it loses a cancel that
    comes as the event is set, and the loop it should have ended goes on."""
    waiting = asyncio.ensure_future(event.wait())
    try:
        await asyncio.wait({waiting}, timeout=seconds)
    finally:
        waiting.cancel()
