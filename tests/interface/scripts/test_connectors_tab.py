"""Settings › Skills and connectors › Connectors (setup/tools.js) draws its two views in each of the ten languages
with every word from that language's own catalog (the setup_tools namespace); the page's shared helpers join, count,
pick and cut words the language's way (Intl, CLDR, UAX #29); and a search finds entries by the words of what was
typed in any script, every word first, any word when no entry holds them all."""
from __future__ import annotations

import json
import sys

import pytest
from harness.page import measured
from harness.wait import until

from mibo.connectors import mcp_market
from mibo.skills import market
from mibo.text import langs

pytestmark = pytest.mark.browser

TOOLS = ".setup-section-tools"
# The registry's part of the market: empty until it is asked, then its heading and the line that it is being asked.
REGISTRY = f"{TOOLS} .skm-grid + section.skm-pane"
TYPED = """([selector, text]) => {
  const search = document.querySelector(selector);
  search.value = text;
  search.dispatchEvent(new Event("input", { bubbles: true }));
}"""
# The headers of every press on /api/mcp, as the page hands them to fetch.
PRESSES = """
window.__presses = [];
const fetched = window.fetch;
window.fetch = (url, init = {}, ...rest) => {
  if (String(url) === "/api/mcp" && init.method === "POST") window.__presses.push(JSON.stringify(init.headers));
  return fetched(url, init, ...rest);
};
"""


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """Nothing leaves the computer: no skills catalog refresh, and a publisher's mark stays the plain icon."""
    async def nothing(*args, **kwargs):
        return None

    for name in ("refresh", "mark"):
        monkeypatch.setattr(market, name, nothing)


def _connectors(page) -> None:
    p = page.page
    p.locator("#side-settings").click()
    p.locator(".setup-nav-item[data-part=abilities]").click()
    p.locator(".setup-section-abilities .setup-segment[data-value=tools]").click()
    p.locator(f"{TOOLS} .skm-head").wait_for()
    page.settle()


def _market(page) -> None:
    page.page.locator(f"{TOOLS} .skm-head .setup-segment[data-value=market]").click()
    page.page.locator(f"{TOOLS} .skm-grid > .skm-card").first.wait_for()
    page.settle()


def test_the_connectors_tab_draws_in_each_language_with_every_word_in_its_catalog(app, browser):
    app.post("/api/look/toured")
    measured(app)
    pages = {code: browser.open(app, lang=code, settle=False) for code in langs.CODES}
    lacking = {}
    for code, page in pages.items():
        _connectors(page)
        _market(page)
        assert page.page.locator(f"{TOOLS} .skm-grid > .skm-card").count() == len(mcp_market.shipped()["servers"]), code
        lacking[code] = page.missing_words(code)
        assert page.errors == [] and page.refused == [], code
    assert lacking == {code: [] for code in langs.CODES}


HELPERS = """() => ({
  list: paI18n.list(["A", "B", "C"]),
  compact: paI18n.compact(12345),
  picked: paI18n.pick({ zh: "甲", en: "A" }),
  fallback: paI18n.pick({ en: "", ja: "乙" }),
  terms: paI18n.terms("Sort-Mail 查询地图"),
})"""


def test_the_shared_helpers_follow_the_page_language(app, browser):
    app.post("/api/look/toured")
    measured(app)
    said = {code: browser.open(app, lang=code).page.evaluate(HELPERS) for code in ("zh", "zh-TW", "en", "de")}
    assert said["zh"]["list"] == "A、B和C" and said["en"]["list"] == "A, B, and C" and said["de"]["list"] == "A, B und C"
    assert said["zh"]["compact"] == "1.2万" and said["en"]["compact"] == "12.3K"
    # A tag's own language, then the language alone (zh-TW reads zh), then English, then any.
    assert [said[code]["picked"] for code in ("zh", "zh-TW", "en", "de")] == ["甲", "甲", "A", "A"]
    assert said["en"]["fallback"] == "乙"
    assert said["zh"]["terms"] == said["en"]["terms"] == ["sort", "mail", "查询", "地图"]


MATCH = """() => {
  const texts = ["Sort mail into folders", "Tidy notes, mail and plans", "Plan a week", "高德地图 路线与天气查询"];
  const found = (query) => paSetup.kit.match(texts, (text) => text, query).map(({ one }) => texts.indexOf(one));
  return { every: found("sort mail"), some: found("mail week"), cjk: found("查询地图"), none: found("火车"),
           all: found("  ") };
}"""


def test_a_search_finds_every_word_first_and_any_word_when_no_entry_holds_them_all(app, browser):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, lang="zh")
    found = page.page.evaluate(MATCH)
    assert found["every"] == [0]
    # No entry holds both: each that holds one, the rarer word's first.
    assert found["some"] == [2, 0, 1]
    assert found["cjk"] == [3] and found["none"] == [] and found["all"] == [0, 1, 2, 3]

    # The market's own search, typed in Chinese: the entries holding both words, cut by the language's word rules.
    _connectors(page)
    _market(page)
    page.page.locator(f"{TOOLS} .skm-search-input").fill("查询地图")
    page.settle()
    shown = page.page.locator(f"{TOOLS} .skm-grid > .skm-card .skm-card-title").all_inner_texts()
    held = [one["title"]["zh"] for one in mcp_market.shipped()["servers"]
            if all(word in " ".join([*one["title"].values(), *one["about"].values(), *one["tags"]]) for word in ("查询", "地图"))]
    assert held and sorted(shown) == sorted(held)


def test_the_registry_is_asked_once_the_typing_stops(app, browser):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, lang="en", settle=False)
    _connectors(page)
    _market(page)
    p = page.page
    p.route("**/api/mcp/market/search*", lambda route: route.fulfill(json={"servers": []}))
    # Stopped before typing: an installed clock otherwise moves on with real time.
    p.clock.install()
    p.clock.pause_at(p.evaluate("() => Date.now()") + 1000)
    registry = "(selector) => document.querySelector(selector).childElementCount"
    search = f"{TOOLS} .skm-search-input"
    p.evaluate(TYPED, [search, "map"])
    p.clock.run_for(300)
    p.evaluate(TYPED, [search, "maps"])
    p.clock.run_for(449)
    assert p.evaluate(registry, REGISTRY) == 0
    p.clock.run_for(1)
    assert p.evaluate(registry, REGISTRY) == 2
    assert page.errors == []


def test_allowing_a_start_carries_the_window_key_even_when_the_window_has_none(app, browser):
    app.post("/api/look/toured")
    measured(app)
    # A local program waits for the person's leave; nothing runs before it.
    app.post("/api/mcp", {"add": json.dumps({"stand": {"command": sys.executable, "args": ["-c", "pass"]}})})
    until(lambda: any(row["name"] == "stand" and row["state"] == "waiting" for row in app.get("/api/mcp").json()["servers"]),
          seconds=30, step=0.2, what="stand waiting")
    page = browser.open(app, lang="en", settle=False, before=PRESSES)
    p = page.page
    # The press is answered here, so the program is never started.
    p.route("**/api/mcp", lambda route: route.fulfill(status=403, json={"error": "local_only"})
            if route.request.method == "POST" else route.fallback())
    _connectors(page)
    p.locator(f"{TOOLS} [data-server=stand] .setup-button-primary").click()
    p.wait_for_function("() => window.__presses.length > 0")
    token = p.evaluate("() => sessionStorage.getItem('mibo-setup-token')")
    assert token and p.evaluate("() => sessionStorage.getItem('mibo-frame')") is None
    assert p.evaluate("() => window.__presses") == [
        f'{{"Content-Type":"application/json","X-Mibo-Setup-Token":"{token}","X-Mibo-Window":""}}']
