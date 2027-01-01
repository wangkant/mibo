"""Settings › Skills and connectors › Connectors (setup/tools.js) draws its list in each of the ten languages
with every word from that language's own catalog (the setup_tools namespace); the page's shared helpers join, count,
pick and cut words the language's way (Intl, CLDR, UAX #29); a search finds entries by the words of what was typed in
any script, every word first, any word when no entry holds them all; and an entry's one button sends what the
press goes on to, a field with a default left blank."""
from __future__ import annotations

import json
import sys
import time

import pytest
from harness.page import measured
from harness.wait import until
from playwright.sync_api import expect

from mibo.connectors import mcp_market, mcp_tools
from mibo.skills import market
from mibo.text import i18n, langs

pytestmark = pytest.mark.browser

TOOLS = ".setup-section-tools"
# The registry's part of the list: empty until it is asked, then its heading and the line that it is being asked.
REGISTRY = f"{TOOLS} .setup-card:has(> .skm-grid) + div"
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
    """Nothing leaves the computer: no skills catalog refresh."""
    async def nothing(*args, **kwargs):
        return None

    monkeypatch.setattr(market, "refresh", nothing)


def _connectors(page) -> None:
    p = page.page
    p.locator("#side-settings").click()
    p.locator(".setup-nav-item[data-part=abilities]").click()
    p.locator(".setup-tab[data-value=tools]").click()
    p.locator(f"{TOOLS} .skm-grid > .skm-entry").first.wait_for()
    page.settle()


def _server(page, name: str):
    """A connector's own page, opened from its row."""
    page.page.locator(f"{TOOLS} .skm-list [data-server={name}] .skm-open").click()
    return page.page.locator(f"{TOOLS} .skm-detail [data-server={name}]")


def test_the_connectors_tab_draws_in_each_language_with_every_word_in_its_catalog(app, browser):
    app.post("/api/look/toured")
    measured(app)
    pages = {code: browser.open(app, lang=code, settle=False) for code in langs.CODES}
    lacking = {}
    for code, page in pages.items():
        _connectors(page)
        assert page.page.locator(f"{TOOLS} .skm-grid > .skm-entry").count() == len(mcp_market.shipped()["servers"]), code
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
    page.page.locator(".skm-search-input:visible").fill("天气地图")
    page.settle()
    shown = page.page.locator(f"{TOOLS} .skm-grid > .skm-entry .skm-open").all_inner_texts()
    held = [one["title"]["zh"] for one in mcp_market.shipped()["servers"]
            if all(word in " ".join([*one["title"].values(), *one["about"].values(), *one["tags"]]) for word in ("天气", "地图"))]
    assert held and sorted(shown) == sorted(held)


def test_the_registry_is_asked_once_the_typing_stops(app, browser):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, lang="en", settle=False)
    _connectors(page)
    p = page.page
    p.route("**/api/mcp/market/search*", lambda route: route.fulfill(json={"servers": []}))
    # Stopped before typing: an installed clock otherwise moves on with real time.
    p.clock.install()
    p.clock.pause_at(p.evaluate("() => Date.now()") + 1000)
    registry = "(selector) => document.querySelector(selector).childElementCount"
    search = ".setup-tabs-line .skm-search:not([hidden]) input"
    p.evaluate(TYPED, [search, "map"])
    p.clock.run_for(300)
    p.evaluate(TYPED, [search, "maps"])
    p.clock.run_for(449)
    assert p.evaluate(registry, REGISTRY) == 0
    p.clock.run_for(1)
    assert p.evaluate(registry, REGISTRY) == 1
    assert page.errors == []


def test_an_entrys_one_press_goes_on_to_the_sign_in_and_a_field_with_a_default_may_stay_blank(app, browser):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, lang="en", settle=False)
    _connectors(page)
    p, sent = page.page, []

    def refuse(route) -> None:
        if route.request.method == "POST":
            sent.append(json.loads(route.request.post_data))
            route.fulfill(status=400, json={"error": "tools_write_failed"})
        else:
            route.fallback()
    p.route("**/api/mcp/market", refuse)

    def install(ident: str, *typed: str) -> dict:
        p.locator(f'{TOOLS} [data-entry="{ident}"] .skm-open').click()
        for n, text in enumerate(typed):
            p.locator(f"{TOOLS} .skm-detail .setup-field input").nth(n).fill(text)
        button = p.locator(f"{TOOLS} .skm-detail .setup-button-primary")
        said = button.inner_text()
        button.click()
        p.locator(f"{TOOLS} .skm-detail .setup-error:visible").wait_for()
        p.locator(f"{TOOLS} .skm-back").click()
        return {"said": said, **sent.pop()}
    notion = install("com.notion/mcp")
    assert (notion["said"], notion["signin"], notion["lang"]) == ("Install", True, "en")
    mail = install("io.github.Wh1isper/mcp-email-server", "me@example.com", "app-password")
    assert (mail["said"], mail["signin"]) == ("Install", False)
    assert {name: value for name, value in mail["values"].items() if value} == {
        "env:MCP_EMAIL_SERVER_EMAIL_ADDRESS": "me@example.com", "env:MCP_EMAIL_SERVER_PASSWORD": "app-password"}


def test_a_row_installs_what_needs_nothing_and_opens_what_is_to_be_filled_in_or_started_here(app, browser):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, lang="en", settle=False)
    _connectors(page)
    p, sent = page.page, []

    def refuse(route) -> None:
        if route.request.method == "POST":
            sent.append(json.loads(route.request.post_data))
            route.fulfill(status=400, json={"error": "tools_write_failed"})
        else:
            route.fallback()
    p.route("**/api/mcp/market", refuse)
    row = p.locator(f'{TOOLS} [data-entry="com.notion/mcp"]')
    # The mark, the name, one line and the press: no tags, no count.
    assert len([line for line in row.inner_text().split("\n") if line]) == 3
    assert row.bounding_box()["height"] == 60
    row.locator(".setup-button").click()
    p.locator(f"{TOOLS} .setup-error:visible").wait_for()
    assert [(one["install"], one["signin"]) for one in sent] == [("com.notion/mcp", True)]
    assert row.locator(".setup-button").inner_text() == "Install"
    # A program of this computer: its command and that it will start are read first.
    p.locator(f'{TOOLS} [data-entry="io.github.Wh1isper/mcp-email-server"] .setup-button').click()
    detail = p.locator(f"{TOOLS} .skm-detail")
    assert i18n.t("setup_tools.localNote", "en") in detail.inner_text() and len(sent) == 1
    # None is added, so no list of them stands there; nothing was called yet, so nothing is kept of it.
    detail.locator(".skm-back").click()
    assert p.locator(f"{TOOLS} .skm-list").is_hidden() and p.locator(f"{TOOLS} details:visible").count() == 1
    assert page.errors == []


def test_allowing_a_start_carries_the_windows_key(app, browser):
    app.post("/api/look/toured")
    measured(app)
    # A local program that did not come by their press waits for their leave; nothing runs before it.
    mcp_tools.write_servers(app.home, {"stand": {"command": sys.executable, "args": ["-c", "pass"]}}, lambda values: None)
    until(lambda: any(row["name"] == "stand" and row["state"] == "waiting" for row in app.get("/api/mcp").json()["servers"]),
          seconds=30, step=0.2, what="stand waiting")
    page = browser.open(app, lang="en", settle=False, before=PRESSES)
    p = page.page
    p.evaluate("() => sessionStorage.setItem('mibo-frame', 'stand-in')")
    # The press is answered here, so the program is never started.
    p.route("**/api/mcp", lambda route: route.fulfill(status=403, json={"error": "local_only"})
            if route.request.method == "POST" else route.fallback())
    _connectors(page)
    # What it runs is read whole on its page before it is allowed.
    stand = _server(page, "stand")
    assert sys.executable in stand.locator(".setup-command").inner_text()
    stand.locator(".setup-button-primary").click()
    p.wait_for_function("() => window.__presses.length > 0")
    token = p.evaluate("() => sessionStorage.getItem('mibo-setup-token')")
    assert token and p.evaluate("() => window.__presses") == [
        f'{{"Content-Type":"application/json","X-Mibo-Setup-Token":"{token}","X-Mibo-Window":"stand-in"}}']


def test_a_missing_value_is_named_as_its_field_is(app, browser):
    app.post("/api/look/toured")
    measured(app)
    app.post("/api/mcp", {"add": json.dumps({"mcpServers": {
        "maps": {"url": "https://maps.example/mcp?key=${KEY}", "disabled": True},
        "mail": {"command": "npx", "args": ["mail-mcp", "--key", "${MAIL_KEY}"], "env": {"BOX": "in"}, "disabled": True}}})})
    view = app.get("/api/mcp").json()
    for row in view["servers"]:
        row.update(state="failed", error="missing_value", detail="as the credential store calls it", disabled=False)
    page = browser.open(app, lang="en", settle=False)
    page.page.route("**/api/mcp", lambda route: route.fulfill(json=view))
    _connectors(page)
    for name, field in (("maps", i18n.t("setup_tools.addressKey", "en")), ("mail", "MAIL_KEY")):
        row = _server(page, name)
        assert row.locator(".setup-option-text").first.inner_text() == i18n.t(
            "setup_tools.errors_state.missing_value", "en", what=field)
        assert row.get_by_label(field, exact=True).is_visible()
        page.page.locator(f"{TOOLS} .skm-back").click()


@pytest.mark.parametrize(("error", "detail", "said"), [("http", "401", "key"), ("protocol", "", "protocolAddress"),
                                                        ("http", "404", "http")])
def test_a_key_the_server_did_not_take_is_said_and_its_field_opened(app, browser, error, detail, said):
    app.post("/api/look/toured")
    measured(app)
    app.post("/api/mcp", {"add": json.dumps({"maps": {"url": "https://maps.example/mcp?key=${MIBO_MCP_MAPS_KEY}", "disabled": True}})})
    view = app.get("/api/mcp").json()
    view["servers"][0].update(state="failed", error=error, detail=detail, disabled=False)
    page = browser.open(app, lang="en", settle=False)
    page.page.route("**/api/mcp", lambda route: route.fulfill(json=view))
    _connectors(page)
    row = _server(page, "maps")
    assert row.locator(".setup-option-text").first.inner_text() == i18n.t(f"setup_tools.errors_state.{said}", "en")
    # The saved value's own field, beside the registered app's secret.
    assert row.get_by_label(i18n.t("setup_tools.addressKey", "en"), exact=True).is_visible() is (said != "http")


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
    row = _server(page, "keyed")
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
    row.get_by_text(p.evaluate("paI18n.words('setup_tools').pill.starting")).wait_for()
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
    # A server gone leads to the list, the keys with it.
    view["servers"] = [slow]
    row.get_by_label("SHORE").fill("")
    with p.expect_response("**/api/mcp"):
        p.clock.run_for(2000)
    expect(p.locator(f"{TOOLS} .skm-list")).to_be_visible()
    expect(p.locator(".skm-search-input:visible")).to_be_focused()
    assert page.errors == []


def test_updating_every_connector_goes_on_past_one_that_fails_and_names_it(app, browser, monkeypatch):
    # Off, so nothing is fetched.
    kinds = {name: {"command": "npx", "args": ["-y", f"{name}-mcp@1.0.0"], "disabled": True} for name in ("tide", "shore")}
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
    # The one left says so in its row.
    p.locator(f"{TOOLS} [data-server=tide] .setup-option-text", has_text="2.0.0").wait_for()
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
    stand.update(state="connected", version="1.0.0", latest="9.9.9", retry_in=0)
    view["servers"] = [stand]
    page = browser.open(app, lang="en", settle=False)
    p = page.page
    p.route("**/api/mcp", lambda route: route.fulfill(status=400, json={"error": "generic"})
            if route.request.method == "POST" else route.fulfill(json=view))
    p.route("**/api/mcp/market", lambda route: route.fulfill(json={"view": view, "market": None})
            if route.request.method == "POST" else route.fallback())
    _connectors(page)
    row = p.locator(f"{TOOLS} .skm-list [data-server=stand]")
    # Turned off, and refused: the switch stands as the connector does.
    switch = row.get_by_role("switch")
    with p.expect_response("**/api/mcp"):
        switch.click()
    p.wait_for_function("(tools) => document.querySelector(`${tools} .skm-list [data-server=stand] [role=switch]`)?.checked", arg=TOOLS)
    # An update that left the row as it was: its button can be pressed again.
    update = _server(page, "stand").get_by_text(p.evaluate("paI18n.words('setup_tools').update"), exact=True)
    with p.expect_response("**/api/mcp/market"):
        update.click()
    page.settle()
    assert update.is_enabled() and page.errors == []
