"""The visitor browser a page read for the chat uses: its keeper closes it once idle, while quiet and when the
agent stops, and starts nothing without a driver, a browser or a model; and the browser itself reaches only
public addresses, each redirect hop and subrequest included, and saves no download."""
from __future__ import annotations

import asyncio
import importlib.util
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest
from roam_standin import Recorder, Site

from mibo.system import quiet
from mibo.web import fetch, pagefacts
from mibo.web import installed_browser as web
from mibo.web import read as reading
from mibo.web.visitor import IDLE_S, NO_MODEL, TICK_S, VisitorKeeper

try:
    import playwright  # noqa: F401
    DRIVER = True
except ImportError:
    DRIVER = False

needs_browser = pytest.mark.skipif(not DRIVER or web.find_browser() is None,
                                   reason="needs Playwright and an installed Chromium-family browser")


class _Browser:
    """The browser process as the visitor stops it."""

    def __init__(self) -> None:
        self.stops = 0

    async def stop(self) -> None:
        self.stops += 1


def _open_keeper(tmp_path: Path, now: list[float]) -> tuple[VisitorKeeper, _Browser]:
    """A keeper whose browser is open, last used at `now[0]`, on the clock `now`."""
    keeper = VisitorKeeper(SimpleNamespace(enabled=True), tmp_path / "home")
    browser = _Browser()
    keeper.visitor.browser, keeper.visitor.clock = browser, lambda: now[0]
    keeper.visitor.context, keeper.visitor.used = object(), now[0]
    return keeper, browser


def test_an_open_visitor_browser_closes_once_idle(tmp_path):
    now = [1000.0]
    keeper, browser = _open_keeper(tmp_path, now)
    assert keeper.nap() == IDLE_S
    now[0] += IDLE_S - 1
    asyncio.run(keeper.tidy())
    assert keeper.visitor.context is not None and browser.stops == 0 and keeper.nap() == TICK_S
    now[0] += 1
    asyncio.run(keeper.tidy())
    assert keeper.visitor.context is None and browser.stops == 1 and keeper.nap() == IDLE_S


def test_the_visitor_browser_closes_while_quiet_and_its_keeper_waits_for_quiet_to_end(tmp_path, monkeypatch):
    keeper, browser = _open_keeper(tmp_path, [1000.0])
    waited = []

    async def wait():
        waited.append(keeper.visitor.context)
    monkeypatch.setattr(quiet, "active", lambda: True)
    monkeypatch.setattr(quiet, "wait", wait)
    asyncio.run(keeper.tidy())
    # Closed before the wait began.
    assert waited == [None] and browser.stops == 1


def test_the_visitor_browser_stops_when_the_agent_stops(tmp_path, monkeypatch):
    keeper, browser = _open_keeper(tmp_path, [1000.0])
    monkeypatch.setattr(keeper, "available", lambda: "")

    async def go():
        task = asyncio.ensure_future(keeper.keep())
        await asyncio.sleep(0)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    asyncio.run(go())
    assert keeper.visitor.context is None and browser.stops == 1


def test_without_a_driver_a_browser_or_a_model_its_keeper_starts_nothing(tmp_path, monkeypatch):
    keeper, browser = _open_keeper(tmp_path, [1000.0])
    find_spec = importlib.util.find_spec
    monkeypatch.setattr(importlib.util, "find_spec", lambda name, *rest: object() if name == "playwright"
                        else find_spec(name, *rest))
    monkeypatch.setattr(web, "find_browser", lambda: Path("browser.exe"))
    keeper.agent.enabled = False
    assert keeper.available() == NO_MODEL
    monkeypatch.setattr(web, "find_browser", lambda: None)
    assert keeper.available() == web.NO_BROWSER
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: None)
    assert keeper.available() == web.NO_DRIVER
    asyncio.run(keeper.keep())
    assert browser.stops == 0


def _local_host(host: str) -> bool:
    # The stand-in's own address counts as public here; every other rule stays.
    return host == "127.0.0.1" or pagefacts.host_ok(host)


async def _local_public(url: str) -> bool:
    host = urlsplit(url).hostname or ""
    return host == "127.0.0.1" or (pagefacts.host_ok(host) and await pagefacts.public_address(url))


@pytest.mark.browser
@pytest.mark.slow
@needs_browser
def test_internal_addresses_redirects_and_subrequests_are_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(reading, "POLL_S", 0.1)
    inside = Recorder()
    site = Site(inside=inside.url)
    keeper = VisitorKeeper(SimpleNamespace(enabled=True), tmp_path / "home", executable=web.find_browser(), public=_local_public,
                           host_check=_local_host)

    async def go():
        # Straight through the browser: no address check before it, so its own guards are what refuse.
        read = []
        try:
            for url in (inside.url + "/direct", f"{site.url}/redirect", f"{site.url}/sub",
                        "file:///C:/Windows/win.ini", f"{site.url}/hop"):
                async with keeper.visitor.tab() as tab:
                    page = await reading.read(tab, url)
                read.append((page.wall, page.url, pagefacts.facts_from(page.data, page.url)["title"]))
        finally:
            await keeper.visitor.stop()
        return read
    try:
        direct, redirected, sub, local_file, hop = asyncio.run(go())
    finally:
        site.close()
        inside.close()
    assert direct[0] == redirected[0] == local_file[0] == "error"
    # A redirect to a public address is followed, and a page whose subrequest is refused is still read.
    assert hop == ("", f"{site.url}/og", "Tide pools at dawn")
    assert sub[0] != "error" and sub[2] == "With a picture"
    assert inside.hits == []
    # The real rule, with no stand-in exception, refuses the stand-in itself before the browser starts.
    plain = VisitorKeeper(SimpleNamespace(enabled=True), tmp_path / "plain", executable=web.find_browser())
    assert asyncio.run(fetch.rendered(plain, "http://127.0.0.1:9/", False)) is None
    assert plain.visitor.context is None


@pytest.mark.browser
@pytest.mark.slow
@needs_browser
def test_a_download_the_visitor_browser_meets_is_refused_and_nothing_is_saved(tmp_path, monkeypatch):
    monkeypatch.setattr(reading, "POLL_S", 0.1)
    site = Site()
    keeper = VisitorKeeper(SimpleNamespace(enabled=True), tmp_path / "home", executable=web.find_browser(),
                           public=_local_public, host_check=_local_host)

    async def go():
        try:
            async with keeper.visitor.tab() as tab:
                return await reading.read(tab, f"{site.url}/file")
        finally:
            await keeper.visitor.stop()
    try:
        page = asyncio.run(go())
    finally:
        site.close()
    assert page.wall == "error"
    assert not list(tmp_path.rglob("a.zip"))


@pytest.mark.browser
@pytest.mark.slow
@needs_browser
def test_a_sites_own_list_is_read_signed_out_and_a_place_of_the_network_is_not(tmp_path, monkeypatch):
    monkeypatch.setattr(reading, "POLL_S", 0.1)
    site = Site()
    keeper = VisitorKeeper(SimpleNamespace(enabled=True), tmp_path / "home", executable=web.find_browser(), public=_local_public,
                           host_check=_local_host)
    agent = SimpleNamespace(visitor_keeper=keeper)

    async def go():
        try:
            return await fetch.listed(agent, f"{site.url}/find?q=tides", tmp_path), await fetch.listed(agent, "http://192.168.1.1/", tmp_path)
        finally:
            await keeper.visitor.stop()
    try:
        (rows, why), refused = asyncio.run(go())
    finally:
        site.close()
    assert why == "" and [r["title"] for r in rows][:2] == [f"tides Stand-in video {n}" for n in range(2)]
    assert refused == ([], "error")
    assert asyncio.run(fetch.listed(SimpleNamespace(visitor_keeper=None), "https://walks.example/", tmp_path)) == ([], "error")
