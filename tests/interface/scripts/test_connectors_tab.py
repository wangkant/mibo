"""Settings › Skills and connectors › Connectors (setup/tools.js) draws its two views in each of the ten languages
with every word from that language's own catalog (the setup_tools namespace); the page's shared helpers join, count,
pick and cut words the language's way (Intl, CLDR, UAX #29); and a search finds entries by the words of what was
typed in any script, every word first, any word when no entry holds them all."""
from __future__ import annotations

import json
import sys
import time

import pytest
from harness.page import measured
from harness.wait import until

from mibo.connectors import mcp_market, mcp_tools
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
    p.locator(".setup-tab[data-value=tools]").click()
    p.locator(f"{TOOLS} :is(.skm-none, .skm-toolbar):visible").wait_for()
    page.settle()


def _market(page) -> None:
    page.page.locator(".setup-tabs-line .setup-segments:visible .setup-segment[data-value=market]").click()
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


def test_allowing_a_start_carries_the_windows_key(app, browser):
    app.post("/api/look/toured")
    measured(app)
    # A local program waits for the person's leave; nothing runs before it.
    app.post("/api/mcp", {"add": json.dumps({"stand": {"command": sys.executable, "args": ["-c", "pass"]}})})
    until(lambda: any(row["name"] == "stand" and row["state"] == "waiting" for row in app.get("/api/mcp").json()["servers"]),
          seconds=30, step=0.2, what="stand waiting")
    page = browser.open(app, lang="en", settle=False, before=PRESSES)
    p = page.page
    p.evaluate("() => sessionStorage.setItem('mibo-frame', 'stand-in')")
    # The press is answered here, so the program is never started.
    p.route("**/api/mcp", lambda route: route.fulfill(status=403, json={"error": "local_only"})
            if route.request.method == "POST" else route.fallback())
    _connectors(page)
    p.locator(f"{TOOLS} [data-server=stand] .setup-button-primary").click()
    p.wait_for_function("() => window.__presses.length > 0")
    token = p.evaluate("() => sessionStorage.getItem('mibo-setup-token')")
    assert token and p.evaluate("() => window.__presses") == [
        f'{{"Content-Type":"application/json","X-Mibo-Setup-Token":"{token}","X-Mibo-Window":"stand-in"}}']


def test_a_key_being_typed_stays_while_the_connectors_are_asked_for_again(app, browser):
    app.post("/api/look/toured")
    measured(app)
    app.post("/api/mcp", {"add": json.dumps({"stand": {"command": sys.executable, "args": ["-c", "pass"]}})})
    until(lambda: any(row["name"] == "stand" for row in app.get("/api/mcp").json()["servers"]),
          seconds=30, step=0.2, what="stand listed")
    view = app.get("/api/mcp").json()
    (stand,) = [row for row in view["servers"] if row["name"] == "stand"]
    slow = {**stand, "name": "slow", "state": "starting"}
    keyed = {**stand, "name": "keyed", "state": "failed", "error": "closed", "detail": "no key", "retry_in": 60,
             "values": [{"kind": "env", "name": "TIDES_KEY", "set": False}, {"kind": "env", "name": "SHORE", "set": True}]}
    view["servers"] = [slow, keyed]
    kept = []

    def answer(route) -> None:
        if route.request.method == "POST":
            kept.append(json.loads(route.request.post_data))
            keyed.update(state="starting", retry_in=0, error="", detail="",
                         values=[{**value, "set": True} for value in keyed["values"]])
        route.fulfill(json=view)

    page = browser.open(app, lang="en", settle=False)
    p = page.page
    p.route("**/api/mcp", answer)
    p.clock.install()
    _connectors(page)
    p.clock.pause_at(p.evaluate("() => Date.now()") + 1000)
    row = p.locator(f"{TOOLS} [data-server=keyed]")
    row.locator("summary").get_by_text(p.evaluate("paI18n.words('setup_tools').values"), exact=True).click()
    field = row.get_by_label("TIDES_KEY")
    field.press_sequentially("sk-1")
    # Asked for again: its countdown goes on, and then the server fails in another way.
    keyed["retry_in"] = 58
    with p.expect_response("**/api/mcp"):
        p.clock.run_for(2000)
    row.get_by_text(p.evaluate("() => paI18n.words('setup_tools').retryIn.replace('{s}', '58')")).wait_for()
    keyed.update(error="closed", detail="another reason", state="starting", retry_in=0)
    with p.expect_response("**/api/mcp"):
        p.clock.run_for(2000)
    row.get_by_text(p.evaluate("paI18n.words('setup_tools').state.starting")).wait_for()
    field.press_sequentially("2345")
    assert field.input_value() == "sk-12345"
    assert field.evaluate("(node) => document.activeElement === node")
    # Kept: the row is drawn as it now stands, the field empty, the keyboard still in the row.
    row.get_by_label("SHORE").fill("half")
    was = row.element_handle()
    field.locator("..").locator("button").click()
    p.wait_for_function("(row) => !row.isConnected", arg=was)
    assert kept == [{"value": {"server": "keyed", "kind": "env", "name": "TIDES_KEY", "value": "sk-12345"}}]
    assert field.input_value() == "" and row.get_by_label("SHORE").input_value() == "half"
    assert row.evaluate("(node) => node.contains(document.activeElement)")
    # A server gone leaves the keyboard in the list.
    view["servers"] = [slow]
    row.get_by_label("SHORE").fill("")
    was = row.element_handle()
    with p.expect_response("**/api/mcp"):
        p.clock.run_for(2000)
    p.wait_for_function("(row) => !row.isConnected", arg=was)
    assert p.evaluate("(tools) => document.querySelector(tools).contains(document.activeElement)", TOOLS)
    assert page.errors == []


def test_updating_every_connector_goes_on_past_one_that_fails_and_names_it(app, browser, monkeypatch):
    kinds = {name: {"command": "npx", "args": ["-y", f"{name}-mcp@1.0.0"]} for name in ("tide", "shore")}
    app.post("/api/mcp", {"add": json.dumps(kinds)})
    latest = mcp_market._latest_path(app.home)
    latest.parent.mkdir(parents=True, exist_ok=True)
    latest.write_text(json.dumps({f"npm:{name}-mcp": {"version": "2.0.0", "at": time.time()} for name in kinds}),
                      encoding="utf-8")
    writes = mcp_tools.write_servers

    def written(home, servers, *rest, **named):
        if "tide" in servers:
            raise mcp_tools.ToolsError("tools_unknown_server")
        return writes(home, servers, *rest, **named)

    monkeypatch.setattr(mcp_tools, "write_servers", written)
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, lang="en", settle=False)
    _connectors(page)
    p = page.page
    p.locator(TOOLS).get_by_role("button", name="Update all (2)").click()
    p.locator(TOOLS).get_by_text("Not updated: tide", exact=True).wait_for()
    p.locator(TOOLS).get_by_role("button", name="Update all (1)").wait_for()
    pins = {name: spec["args"][-1] for name, spec in mcp_tools.load_config(app.home)["mcpServers"].items()}
    assert pins == {"tide": "tide-mcp@1.0.0", "shore": "shore-mcp@2.0.0"}
    assert page.errors == []


def test_a_connectors_row_shows_what_the_app_did_with_a_press(app, browser):
    app.post("/api/look/toured")
    measured(app)
    app.post("/api/mcp", {"add": json.dumps({"stand": {"command": sys.executable, "args": ["-c", "pass"]}})})
    until(lambda: any(row["name"] == "stand" for row in app.get("/api/mcp").json()["servers"]),
          seconds=30, step=0.2, what="stand listed")
    view = app.get("/api/mcp").json()
    (stand,) = [row for row in view["servers"] if row["name"] == "stand"]
    stand.update(state="failed", error="closed", detail="gone", retry_in=0, latest="9.9.9")
    view["servers"] = [stand]
    page = browser.open(app, lang="en", settle=False)
    p = page.page
    p.route("**/api/mcp", lambda route: route.fulfill(status=400, json={"error": "generic"})
            if route.request.method == "POST" else route.fulfill(json=view))
    p.route("**/api/mcp/market", lambda route: route.fulfill(json={"view": view, "market": None})
            if route.request.method == "POST" else route.fallback())
    _connectors(page)
    row = p.locator(f"{TOOLS} [data-server=stand]")
    # Turned off, and refused: the switch stands as the connector does.
    switch = row.get_by_role("switch")
    with p.expect_response("**/api/mcp"):
        switch.click()
    p.wait_for_function("(tools) => document.querySelector(`${tools} [data-server=stand] [role=switch]`)?.checked", arg=TOOLS)
    # An update that left the row as it was: its button can be pressed again.
    update = row.get_by_text(p.evaluate("paI18n.words('setup_tools').update"), exact=True)
    with p.expect_response("**/api/mcp/market"):
        update.click()
    page.settle()
    assert update.is_enabled() and page.errors == []
