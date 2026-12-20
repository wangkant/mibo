"""A list row's time and counts. reader.js reads a row's time in the forms of the page's own language (CLDR through
the browser's Intl) and gives the moment it names as `at`, and the site's own navigation links. A count with its
unit is told by its shape in any language (pageprint)."""
from __future__ import annotations

import asyncio
import time
from datetime import datetime

import pytest

from mibo.web import installed_browser as web
from mibo.web import pageprint
from mibo.web.read import reader


@pytest.mark.parametrize(("name", "count"), [
    ("11.8K", True), ("1.2万", True), ("1,2 Mio.", True), ("5 тыс.", True), ("99+", True), ("1.2w", True),
    ("12 replies", False), ("Reply", False), ("v2", False)])
def test_a_count_with_its_unit_is_told_by_its_shape_in_any_language(name, count):
    assert bool(pageprint.COUNT.match(name)) is count


try:
    import playwright  # noqa: F401
    DRIVER = True
except ImportError:
    DRIVER = False
FEED = "https://videos.example/feed"
# How each language writes "n hours ago" and a count, as its pages show them.
SHOWN = {"zh-CN": ("{n} 小时前", "{n}.2万"), "en": ("{n} hours ago", "{n}.2K"), "de": ("vor {n} Stunden", "{n},2 Mio.")}


def feed(lang: str) -> str:
    ago, views = SHOWN[lang]
    cards = "".join(
        f'<li class="card"><a class="cover" href="/v/{n}"><img src="/c/{n}.jpg" alt="" '
        'style="display:block;width:240px;height:135px"></a>'
        f'<h3 class="title"><a href="/v/{n}">The {n}th video of a list read in its own language</a></h3>'
        f'<a class="author" href="/user/{n}">Maker {n}</a><span class="when">{ago.format(n=n)}</span>'
        f'<span class="views">{views.format(n=n)}</span></li>' for n in range(2, 8))
    return (f'<!doctype html><html lang="{lang}"><head><meta charset="utf-8"><title>Feed</title></head><body>'
            '<header><a href="/" aria-label="Home"></a><nav><a href="/hot">1</a><a href="https://elsewhere.example/x">2'
            '</a></nav></header><a href="/inbox" title="Messages"><svg width="20" height="20"></svg></a>'
            f'<main><ul class="feed">{cards}</ul></main>'
            '<aside><header><a href="/about">About this list</a></header></aside></body></html>')


@pytest.fixture(scope="module")
def shown():
    """`shown(lang)`: reader.js's answer at FEED, served as `feed(lang)` in one headless browser that reaches
    nothing else."""
    from playwright.async_api import async_playwright
    loop = asyncio.new_event_loop()
    driver = loop.run_until_complete(async_playwright().start())
    browser = loop.run_until_complete(driver.chromium.launch(executable_path=str(web.find_browser()), headless=True))

    async def read(lang: str) -> dict:
        page = await browser.new_page(viewport={"width": 1280, "height": 900})
        try:
            await page.route("**/*", lambda route: route.fulfill(body=feed(lang), content_type="text/html")
                             if route.request.url == FEED else route.abort())
            await page.goto(FEED)
            return await page.evaluate(reader(), {})
        finally:
            await page.close()
    yield lambda lang: loop.run_until_complete(read(lang))
    loop.run_until_complete(browser.close())
    loop.run_until_complete(driver.stop())
    loop.close()


@pytest.mark.browser
@pytest.mark.skipif(not DRIVER or web.find_browser() is None,
                    reason="needs Playwright and an installed Chromium-family browser")
@pytest.mark.parametrize("lang", list(SHOWN))
def test_a_lists_times_and_counts_are_read_in_its_own_language(shown, lang):
    data = shown(lang)
    ago, views = SHOWN[lang]
    assert data["kind"] == "list" and len(data["rows"]) == 6, data["rows"]
    for n, row in enumerate(data["rows"], 2):
        assert row["time"] == ago.format(n=n) and row["author"] == f"Maker {n}"
        # The moment it names, give or take the read's own minutes.
        at = datetime.fromisoformat(row["at"].replace("Z", "+00:00")).timestamp()
        assert abs(at - (time.time() - n * 3600)) < 600, row
        assert row["counts"] == {"view": views.format(n=n).replace(" ", "")}
    # Where the site lets a visitor go: its own links in the navigation, and an icon link named by its title; an
    # aside's own header is no banner.
    assert [link["href"] for link in data["discovery"]["nav"]] == [
        "https://videos.example/", "https://videos.example/hot", "https://videos.example/inbox"]
    assert data["discovery"]["nav"][2]["text"] == "Messages"
