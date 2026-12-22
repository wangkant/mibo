"""The rounds that read the public sources (feed/sources/catalog.py, Rounds): on a connection paid by use the clock's
rounds are left out, a round the person asked for runs, and the clock's go on once the connection changes back. The
very first round runs on any connection, so a first recommendation has something to choose from."""
from __future__ import annotations

import asyncio

import pytest

from mibo.feed import labels
from mibo.feed.sources import catalog, judge
from mibo.store import situation
from mibo.store.appfiles import save_app_settings


@pytest.fixture
def rounds(tmp_path, monkeypatch):
    """Rounds whose clock does not wait. `paid` is what Windows says of the connection at each look in turn, the last
    answer standing; `ran` keeps, for each round, how many looks came before it; `go(n)` runs the loop to n rounds."""
    async def nothing(*args, **kwargs):
        return None

    monkeypatch.setattr(catalog, "FIRST_ROUND_S", 0)
    monkeypatch.setattr(catalog, "ROUND_EVERY_S", 0)
    monkeypatch.setattr(catalog.activity, "idle", lambda: 0.0)
    for module, name in ((situation, "probe"), (labels, "label"), (judge, "judge")):
        monkeypatch.setattr(module, name, nothing)
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    # Finds are kept for the person, so the clock's rounds are of use to them.
    save_app_settings(runtime / "desktop", keep_finds=True)
    one = catalog.Rounds(lambda: runtime, lambda: "en")
    one.paid, one.ran = [False], []
    looks = []

    def metered() -> bool:
        looks.append(one.paid[min(len(looks), len(one.paid) - 1)])
        return looks[-1]

    monkeypatch.setattr(situation, "_metered", metered)

    def read() -> None:
        def record(saved: dict) -> None:
            saved["last"]["hn"] = {"at": 1, "count": 1, "error": ""}
        catalog.change_choice(runtime, record)

    async def reading(runtime_, lang, landed):
        one.ran.append(len(looks))
        read()
        return 0, ["hn"]

    monkeypatch.setattr(catalog, "run_round", reading)

    def go(count: int) -> list[int]:
        async def run() -> None:
            enough = asyncio.Event()

            async def judged(*args) -> None:
                if len(one.ran) == count:
                    enough.set()
                    await asyncio.Event().wait()

            monkeypatch.setattr(judge, "judge", judged)
            loop = asyncio.create_task(one.loop())
            try:
                await asyncio.wait_for(enough.wait(), 30)
            finally:
                loop.cancel()
        asyncio.run(run())
        return one.ran

    one.read, one.go = read, go
    return one


def test_the_clocks_rounds_are_left_out_while_the_connection_is_paid_by_use_and_go_on_after(rounds):
    rounds.read()
    rounds.paid = [True, True, True, False]
    assert rounds.go(2) == [4, 5]


def test_a_reading_that_was_asked_for_runs_on_any_connection(rounds):
    rounds.read()
    rounds.paid = [True, True, False]
    rounds.ask()
    # The one asked for looks at nothing first; the clock's next waits for the connection to change.
    assert rounds.go(2) == [0, 3]


def test_the_very_first_reading_runs_on_any_connection(rounds):
    rounds.paid = [True, True, False]
    assert rounds.go(2) == [1, 3]
