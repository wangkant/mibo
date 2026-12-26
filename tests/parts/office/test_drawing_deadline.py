"""The time a deck's or a document's pictures may take (shell/office/look.py) is a bound on the write that waits
for them: a browser that never starts, or one slow to close after the time ran out, is left behind the reply, which
says the file was not looked at; while that drawing is still closing on the render profile a file made meanwhile
goes without pictures and starts no second browser, until that closing has gone on too long to be waited for; a
drawing done in time leaves the next one free. No browser is started here: installed_browser.Browser is a stand-in."""
from __future__ import annotations

import asyncio
import base64
import time

import pytest

from mibo.shell import office
from mibo.shell.office import look
from mibo.web import installed_browser

# The drawing itself, taken before every test's stand-in draws nothing (conftest.py).
DRAW = look.pictures


class Tab:
    """A page that has one slide and photographs it."""

    async def set_viewport_size(self, size) -> None:
        pass

    async def set_content(self, html, wait_until) -> None:
        pass

    async def evaluate(self, script):
        return {"count": 1} if "drawn" in script else [[16, 16, 380, 214]]

    async def screenshot(self, **how) -> bytes:
        return b"\xff\xd8 a slide"


class Context:
    def __init__(self, stuck: bool) -> None:
        self.stuck = stuck

    async def route(self, pattern, handler) -> None:
        if self.stuck:
            await asyncio.Event().wait()

    async def new_page(self) -> Tab:
        return Tab()


@pytest.fixture
def browser(monkeypatch, tmp_path):
    """A stand-in for the installed browser, and a deck to draw. `how` says what goes wrong: "start" never starts
    and does not end when cut off, "page" starts and then never draws, and its closing takes five seconds."""
    seen = {"how": "", "started": 0, "stopped": 0, "cut": 0, "path": str(tmp_path / "plan.pptx")}

    class Browser:
        def __init__(self, profile, headless=False) -> None:
            pass

        async def start(self) -> Context:
            seen["started"] += 1
            if seen["how"] == "start":
                try:
                    await asyncio.Event().wait()
                except asyncio.CancelledError:
                    # As the real start does when cut off: it waits for the driver, which here never comes.
                    seen["cut"] += 1
                    await asyncio.sleep(5)
                    raise
            return Context(seen["how"] == "page")

        async def stop(self) -> None:
            if seen["how"] == "page":
                await asyncio.sleep(5)
            seen["stopped"] += 1

    monkeypatch.setattr(installed_browser, "Browser", Browser)
    (tmp_path / "plan.pptx").write_bytes(office.make(".pptx", "# A slide"))
    monkeypatch.setattr(look, "page", lambda *of: "<html></html>")
    monkeypatch.setattr(look, "DRAW_S", 0.2)
    monkeypatch.setattr(look, "_drawing", set())
    monkeypatch.setattr(look, "_cut", {})
    return seen


def test_a_browser_that_never_starts_costs_the_write_no_more_than_the_drawing_time(browser, tmp_path):
    browser["how"] = "start"

    async def made():
        began = time.monotonic()
        shots = await DRAW(tmp_path, browser["path"])
        return shots, time.monotonic() - began

    shots, took = asyncio.run(made())
    assert shots == [] and browser["started"] == 1
    # The time itself and the loop's own slack, nowhere near a wait for the start to end. The clock this is
    # measured by steps in sixteen milliseconds on Windows, so the time itself may read a step short.
    assert 0.18 <= took < 2


def test_a_browser_slow_to_close_after_the_time_ran_out_does_not_hold_the_write(browser, tmp_path):
    browser["how"] = "page"

    async def made():
        began = time.monotonic()
        shots = await DRAW(tmp_path, browser["path"])
        took = time.monotonic() - began
        # The drawing left behind is closing its browser: one turn of the loop and it is in its five seconds.
        await asyncio.sleep(0.05)
        return shots, took, len(look._drawing), browser["stopped"]

    shots, took, closing, stopped = asyncio.run(made())
    assert shots == [] and took < 2
    assert closing == 1 and stopped == 0


def test_a_file_made_while_an_earlier_drawing_is_still_closing_goes_without_pictures_and_starts_no_browser(
        browser, tmp_path, monkeypatch):
    browser["how"] = "page"

    async def made():
        first = await DRAW(tmp_path, browser["path"])
        # A second wait of the drawing time would now be five seconds.
        monkeypatch.setattr(look, "DRAW_S", 5)
        began = time.monotonic()
        second = await DRAW(tmp_path, browser["path"])
        return first, second, time.monotonic() - began

    first, second, took = asyncio.run(made())
    assert first == [] and second == []
    # At once, not after a second wait of the drawing time, and the profile in use was not started on again.
    assert took < 1 and browser["started"] == 1


def test_a_drawing_cut_off_that_never_ends_stops_standing_in_the_way_after_its_closing_time(browser, tmp_path,
                                                                                           monkeypatch, caplog):
    browser["how"] = "start"
    monkeypatch.setattr(look, "CLOSING_S", 0.3)

    async def made():
        first = await DRAW(tmp_path, browser["path"])
        browser["how"] = ""
        # Still within its closing time: the profile is its own.
        second = await DRAW(tmp_path, browser["path"])
        started = browser["started"]
        await asyncio.sleep(0.4)
        third = await DRAW(tmp_path, browser["path"])
        fourth = await DRAW(tmp_path, browser["path"])
        return first, second, started, third, fourth

    with caplog.at_level("WARNING", logger="mibo.shell"):
        first, second, started, third, fourth = asyncio.run(made())
    assert first == [] and second == [] and started == 1
    assert len(third) == 1 and len(fourth) == 1 and browser["started"] == 3
    # Given up on once, not at every file made after it.
    assert sum("no longer waited for" in record.getMessage() for record in caplog.records) == 1
    assert look._cut == {}


def test_a_drawing_done_in_time_gives_its_pictures_and_leaves_the_next_one_free(browser, tmp_path):
    async def made():
        return [await DRAW(tmp_path, browser["path"]) for _ in range(2)], len(look._drawing)

    (first, second), left = asyncio.run(made())
    assert first == second == [base64.b64encode(b"\xff\xd8 a slide").decode("ascii")]
    assert browser["started"] == 2 and browser["stopped"] == 2 and left == 0


def test_a_drawing_left_on_a_loop_that_ended_does_not_stand_in_the_way_of_one_on_the_next(browser, tmp_path):
    browser["how"] = "page"
    assert asyncio.run(DRAW(tmp_path, browser["path"])) == []
    browser["how"] = ""
    assert len(asyncio.run(DRAW(tmp_path, browser["path"]))) == 1


def test_a_drawing_still_closing_on_another_loop_does_not_stand_in_the_way_of_one_on_this(browser, tmp_path):
    # As the app's loop and a test's own asyncio.run are two loops in one process: the other loop is stopped here
    # with its drawing neither done nor cancelled.
    browser["how"] = "page"
    other = asyncio.new_event_loop()
    try:
        assert other.run_until_complete(DRAW(tmp_path, browser["path"])) == []
        left = list(look._drawing)
        assert len(left) == 1 and not left[0].done()
        browser["how"] = ""
        assert len(asyncio.run(DRAW(tmp_path, browser["path"]))) == 1
    finally:
        for task in asyncio.all_tasks(other):
            task.cancel()
        other.run_until_complete(asyncio.sleep(0))
        other.close()


def test_a_browser_that_fails_leaves_no_picture_and_the_next_drawing_free(browser, tmp_path, monkeypatch):
    class Broken:
        def __init__(self, profile, headless=False) -> None:
            pass

        async def start(self):
            raise RuntimeError("no driver")

    monkeypatch.setattr(installed_browser, "Browser", Broken)

    async def made():
        return await DRAW(tmp_path, browser["path"]), len(look._drawing)

    assert asyncio.run(made()) == ([], 0)


def test_two_files_made_at_once_start_one_browser_between_them(browser, tmp_path):
    browser["how"] = "page"

    async def made():
        return await asyncio.gather(DRAW(tmp_path, browser["path"]), DRAW(tmp_path, browser["path"]))

    assert asyncio.run(made()) == [[], []]
    assert browser["started"] == 1


def test_a_drawing_cut_off_from_inside_leaves_no_picture_and_does_not_cancel_the_write(browser, tmp_path, monkeypatch):
    class CutOff:
        def __init__(self, profile, headless=False) -> None:
            pass

        async def start(self):
            raise asyncio.CancelledError

    monkeypatch.setattr(installed_browser, "Browser", CutOff)

    async def made():
        return await DRAW(tmp_path, browser["path"]), len(look._drawing)

    assert asyncio.run(made()) == ([], 0)


def test_a_write_cancelled_while_its_pictures_are_drawn_takes_the_drawing_with_it(browser, tmp_path):
    browser["how"] = "start"

    async def made():
        write = asyncio.ensure_future(DRAW(tmp_path, browser["path"]))
        await asyncio.sleep(0.05)
        write.cancel()
        with pytest.raises(asyncio.CancelledError):
            await write
        await asyncio.sleep(0.05)
        return browser["cut"]

    assert asyncio.run(made()) == 1
