"""Waiting for what another thread or the app's loop does: `check` is asked again every `step` seconds, and the
test fails once `seconds` pass without a truthy answer, naming `what` it waited for."""
from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from typing import TypeVar

T = TypeVar("T")


def _late(check: Callable, seconds: float, what: str) -> AssertionError:
    return AssertionError(f"{what or getattr(check, '__qualname__', check)} was not true within {seconds} s")


def until(check: Callable[[], T], seconds: float = 10.0, step: float = 0.02, what: str = "") -> T:
    """`check()`'s first truthy answer."""
    deadline = time.monotonic() + seconds
    while not (value := check()):
        if time.monotonic() >= deadline:
            raise _late(check, seconds, what)
        time.sleep(step)
    return value


async def until_async(check: Callable[[], T], seconds: float = 10.0, step: float = 0.02, what: str = "") -> T:
    """`until` inside a running event loop, which keeps running while it waits."""
    deadline = time.monotonic() + seconds
    while not (value := check()):
        if time.monotonic() >= deadline:
            raise _late(check, seconds, what)
        await asyncio.sleep(step)
    return value
