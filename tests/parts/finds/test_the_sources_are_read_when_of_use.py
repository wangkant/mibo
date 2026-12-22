"""When the public sources are read (feed/sources/catalog.py, Rounds): by the clock only while finds are of use to the
person (kept for them, a feed of their own, or one asked for lately) and they use the computer; and at once for a find
they ask for with nothing to choose from, which waits for what comes in."""
from __future__ import annotations

import asyncio
import json
import time
from types import SimpleNamespace

import pytest
from harness.model import call, say
from harness.turn import run_turn

from mibo.feed import labels
from mibo.feed.sources import catalog, judge
from mibo.store import situation
from mibo.store.appfiles import app_settings, save_app_settings
from mibo.store.library import Item, Library

HOUR, DAY = 3600, 86400
TITLE = "How tide pools fill"


def _find(library: Library, seen_at: float) -> Item:
    return library.add(Item(url="https://shore.example/article/1", site="shore.example", kind="article", title=TITLE,
                            description="What lives in a pool between two tides.", source="hn", seen_at=int(seen_at)))


@pytest.fixture
def clock(monkeypatch):
    """The rounds' own clock, moved by the test, and how long nobody has touched the computer."""
    one = SimpleNamespace(now=1_800_000_000.0, idle=0.0)
    monkeypatch.setattr(catalog, "time", SimpleNamespace(time=lambda: one.now))
    monkeypatch.setattr(catalog.activity, "idle", lambda: one.idle)
    return one


def _start(rounds) -> asyncio.Task:
    """The loop of `rounds` in the test's own event loop, whose events are its alone."""
    rounds._wake, rounds.landed = asyncio.Event(), asyncio.Event()
    return asyncio.create_task(rounds.loop())


@pytest.fixture
def rounds(tmp_path, monkeypatch, clock):
    """Rounds whose loop does not wait and whose reading keeps one find. `ran` counts the readings; `looks(n)` runs
    the loop until the clock's round came up n times, and says for each whether it was read."""
    async def nothing(*args, **kwargs):
        return None

    monkeypatch.setattr(catalog, "FIRST_ROUND_S", 0)
    monkeypatch.setattr(catalog, "ROUND_EVERY_S", 0)
    for module, name in ((situation, "probe"), (situation, "_metered"), (labels, "label"), (judge, "judge")):
        monkeypatch.setattr(module, name, nothing if name != "_metered" else lambda: False)
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    one = catalog.Rounds(lambda: runtime, lambda: "en")
    # `held`: a reading does not end by itself, as one that still asks pages for their pictures.
    one.ran, one.held = 0, False

    async def reading(runtime_, lang, landed):
        one.ran += 1
        _find(Library(runtime), clock.now)
        catalog.change_choice(runtime, lambda saved: saved["last"].update(
            hn={"at": int(clock.now), "count": 1, "error": ""}))
        landed()
        if one.held:
            await asyncio.Event().wait()
        return 0, ["hn"]

    monkeypatch.setattr(catalog, "run_round", reading)
    spared = one._spared

    def looks(count: int) -> list[bool]:
        read: list[bool] = []

        async def run() -> None:
            enough = asyncio.Event()

            async def look() -> bool:
                if len(read) == count:
                    enough.set()
                    await asyncio.Event().wait()
                read.append(not await spared())
                return not read[-1]

            one._spared = look
            loop = _start(one)
            try:
                await asyncio.wait_for(enough.wait(), 30)
            finally:
                loop.cancel()
        asyncio.run(run())
        return read

    one.looks, one.folder = looks, runtime
    return one


def test_a_new_home_reads_nothing_by_the_clock(rounds):
    assert rounds.looks(3) == [False] * 3 and rounds.ran == 0


def test_finds_kept_for_them_or_a_feed_of_their_own_keep_the_clocks_readings_going(rounds, clock):
    save_app_settings(rounds.folder / "desktop", keep_finds=True)
    assert rounds.looks(1) == [True] and rounds.ran == 1
    save_app_settings(rounds.folder / "desktop", keep_finds=False)
    clock.now += HOUR
    assert rounds.looks(1) == [False]
    catalog.change_choice(rounds.folder, lambda saved: saved["own"].append(
        {"key": "own-1", "url": "https://blog.example/feed", "title": "Blog", "site": "blog.example"}))
    assert rounds.looks(1) == [True]


def test_with_nobody_at_the_computer_the_sources_are_read_a_few_times_a_day(rounds, clock):
    save_app_settings(rounds.folder / "desktop", keep_finds=True)
    assert rounds.looks(1) == [True]
    # They went two hours ago, just after that reading; then they are back; then gone for the night.
    clock.now += 2 * HOUR
    clock.idle = 2 * HOUR
    assert rounds.looks(1) == [False]
    clock.idle = 60
    assert rounds.looks(1) == [True]
    clock.now += 7 * HOUR
    clock.idle = 7 * HOUR + 60
    assert rounds.looks(1) == [True]


def _asked(rounds, times: int = 1) -> None:
    """A find asked for, `times` times, while the loop runs with no round of the clock's own."""
    async def run() -> None:
        loop = _start(rounds)
        # The loop has to be under way before anything can wait on it.
        while rounds.folder.resolve() not in catalog._going:
            await asyncio.sleep(0)
        for _ in range(times):
            await asyncio.wait_for(catalog.fresh(rounds.folder), 30)
        loop.cancel()
    asyncio.run(run())


def test_a_first_find_asked_for_waits_until_something_is_kept_and_no_longer(rounds, monkeypatch, clock):
    monkeypatch.setattr(catalog, "FIRST_ROUND_S", DAY)
    monkeypatch.setattr(catalog, "ROUND_EVERY_S", DAY)
    # The reading goes on for its pages' pictures; the find is there already.
    rounds.held = True
    _asked(rounds, times=2)
    assert rounds.ran == 1 and [item.title for item in Library(rounds.folder).items()] == [TITLE]
    # A day later what was read is old: read again before the next find is chosen.
    clock.now += 2 * DAY
    _asked(rounds)
    assert rounds.ran == 2


def test_a_find_is_there_to_choose_before_pages_are_asked_for_their_pictures(tmp_path, monkeypatch):
    said = []

    async def nothing(*args):
        return None

    async def fetched(http, source, gate):
        return [catalog.Find(Item(url=f"https://shore.example/{source.key}", site="shore.example", kind="article",
                                  title=TITLE), "")], "", {}

    async def filled(http, library, lacking, gate):
        # What waits for a find was told, and the find is in the library.
        assert said == ["kept"] and [item.title for item in library.items()] == [TITLE]
        return 0

    monkeypatch.setattr(situation, "retry_down", nothing)
    monkeypatch.setattr(situation, "infer", lambda *args: None)
    monkeypatch.setattr(catalog, "plan", lambda *args: [SimpleNamespace(key="hn", group="news")])
    monkeypatch.setattr(catalog, "_fetch", fetched)
    monkeypatch.setattr(catalog, "_fill", filled)
    monkeypatch.setattr(catalog.weights, "read", lambda *args: None)
    count, _ = asyncio.run(catalog.run_round(tmp_path, "en", lambda: said.append("kept")))
    assert count == 1 and said == ["kept"]


def test_with_no_network_a_find_asked_for_again_at_once_does_not_wait_again(rounds, monkeypatch, clock):
    monkeypatch.setattr(catalog, "FIRST_ROUND_S", DAY)
    monkeypatch.setattr(catalog, "ROUND_EVERY_S", DAY)

    async def reading(runtime, lang, landed):
        rounds.ran += 1
        catalog.change_choice(runtime, lambda saved: saved["last"].update(
            hn={"at": int(clock.now), "count": 0, "error": "ConnectError"}))
        return 0, ["hn"]

    monkeypatch.setattr(catalog, "run_round", reading)
    _asked(rounds, times=3)
    assert rounds.ran == 1
    clock.now += 5 * 60
    _asked(rounds)
    assert rounds.ran == 2


def test_the_clocks_readings_go_on_for_a_few_days_after_a_find_was_asked_for(rounds, monkeypatch, clock):
    with monkeypatch.context() as slow:
        slow.setattr(catalog, "FIRST_ROUND_S", DAY)
        slow.setattr(catalog, "ROUND_EVERY_S", DAY)
        _asked(rounds)
    assert app_settings(rounds.folder / "desktop") == {catalog.ASKED: int(clock.now)}
    clock.now += 2 * DAY
    assert rounds.looks(1) == [True]
    clock.now += 2 * DAY
    assert rounds.looks(2) == [False, False]


@pytest.fixture
def reading(monkeypatch):
    """The page's sources round, bringing one find; how often it ran."""
    ran = []

    async def bringing(runtime, lang, landed):
        ran.append(runtime)
        _find(Library(runtime), time.time())
        landed()
        return 1, ["hn"]
    monkeypatch.setattr(catalog, "run_round", bringing)
    return ran


def test_a_new_persons_first_recommendation_in_the_chat_has_finds_to_choose_from(app, reading):
    done = run_turn(app, "recommend me something", [call("bring_find")], say("Tide pools, then."))
    (asked,) = [c for c in done.calls() if c["name"] == "bring_find"]
    assert TITLE in done.result_of(asked["id"]) and len(reading) == 1


@pytest.mark.parametrize("way", ["pet", "chat"])
def test_a_new_persons_first_press_brings_a_find(app, reading, way):
    app.model.script(say(json.dumps({"id": "", "line": "", "tie": "", "from": ""})))
    if way == "pet":
        assert app.get("/api/feed/next?now=true").json()["item"]["title"] == TITLE
    else:
        assert app.post("/api/compose/recommend").json()["count"] == 1
    assert len(reading) == 1
