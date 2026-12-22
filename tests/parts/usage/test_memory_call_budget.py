"""The memory helpers: the call budget.

    python -m pytest tests/parts/usage/test_memory_call_budget.py
"""
from __future__ import annotations

from pathlib import Path


def test_the_call_budget(tmp_path: Path) -> None:
    from mibo.recall import memstate

    state = memstate.MemoryState(tmp_path / "memory_state.json")
    budget = memstate.CallBudget(state)
    now = 1_800_000_000.0
    assert budget.allowed("g", now, 0) == "off", "off at zero"
    assert budget.allowed("g", now, 40) is None, "a first call may go"
    budget.record_call("g", now)
    assert budget.allowed("g", now + 600, 40) == "gap" and budget.allowed("g", now + 1200, 40) is None, "twenty minutes apart"
    assert budget.allowed("g", now + 60, 40, min_gap_s=0.0) is None, "no gap asked, none kept"
    assert budget.allowed("h", now + 60, 1) == "day_cap", "the total for all chats"
    for i in range(15):
        budget.record_call("g", now + (i + 1) * 1200)
    assert budget.allowed("g", now + 17 * 1200, 40) == "chat_cap", "sixteen a day per chat"
    nexts = [budget.failed("k", now, TimeoutError()) - now for _ in range(7)]
    assert nexts == [600.0, 1200.0, 2400.0, 4800.0, 9600.0, 19200.0, 21600.0], f"backoff doubles from ten minutes to six hours - {nexts!r}"
    assert budget.allowed("other", now + 60, 40) == "paused", "three failures in a row pause every chat"
    assert state.data["per_conv"]["k"]["last_error"] == "TimeoutError", "the error class is kept"
    budget.succeeded("k")
    assert state.data["fails_in_row"] == 0 and state.data["per_conv"]["k"]["fails"] == 0, "success resets"
    assert budget.status(now + 16 * 1200, 40)["calls_today"] == 16, "the day's calls"
    status = budget.status(now + 60, 40, "k")
    assert status["cap"] == 40 and status["paused_until"] > 0, f"the status the page shows - {status!r}"
    state.save(force=True)
    assert memstate.MemoryState(tmp_path / "memory_state.json").data["per_conv"]["g"]["count"] == 16, "saved and loaded"


def test_a_clock_that_once_ran_ahead_holds_no_call_back(tmp_path: Path) -> None:
    from mibo.recall import memstate

    budget = memstate.CallBudget(memstate.MemoryState(tmp_path / "memory_state.json"))
    now = 1_800_000_000.0
    ahead = now + 2 * 365 * memstate.DAY_S
    for _ in range(3):
        budget.record_call("g", ahead)
        budget.failed("g", ahead, TimeoutError())
    assert budget.allowed("g", now, 1) is None
    status = budget.status(now, 1, "g")
    assert (status["calls_today"], status["paused_until"], status["next_at"]) == (0, 0.0, 0.0)
    # The right clock's own waits hold as before.
    budget.record_call("g", now)
    assert budget.allowed("g", now + 60, 40) == "gap" and budget.allowed("h", now + 60, 1) == "day_cap"
