"""A scheduled task that works in the browser or a program waits while something of the person's fills the screen or it is locked,
and runs once it is free (panels/schedule.py); a task that only reads files or the web does not wait."""
from __future__ import annotations

import pytest

from mibo.panels import schedule


def _task(ident: str, **more) -> dict:
    return {"id": ident, "kind": "task", "active": True, "next": 10.0, "acts": [], **more}


@pytest.mark.parametrize("task, waits", [
    (_task("a", acts=["browser"]), True), (_task("b", acts=["programs"]), True), (_task("c", screen=True), True), (_task("d"), False),
    (_task("e", acts=["commands"]), False), (_task("f", acts=["browser"], now="trial"), False)],
    ids=["browser", "program", "opened a page before", "reads", "commands", "the run they watch"])
def test_it_waits_while_the_screen_is_taken_and_no_other_does(monkeypatch, task, waits):
    board = schedule.Board.__new__(schedule.Board)
    monkeypatch.setattr(board, "_open", lambda: [task], raising=False)
    taken = [True]
    monkeypatch.setattr(schedule.quiet, "taken", lambda: taken[0])
    assert (board._due(20.0) is None) is waits
    # The loop does not spin on what it holds.
    assert not waits or board._wait(20.0) == schedule.TICK_S
    taken[0] = False
    assert board._due(20.0) is task
