"""Settings' forms and rows (setup.js and its sections, sites.js, characters.js): a press with something still to fill in
goes to the field that lacks it, says so in words where the field alone does not, and sends nothing; a text button at a
line's end stands on the line's edge; headings step down in size; the list of sections stays where it is; and every dialog and
list has a name."""
from __future__ import annotations

import json
import re

import pytest
from harness.page import measured
from playwright.sync_api import expect

from mibo.connectors import mcp_market
from mibo.skills import market
from mibo.store.appfiles import ASSETS
from mibo.text import i18n

pytestmark = pytest.mark.browser

TOOLS = ".setup-section-tools"
# How far a text button's words stand from the right edge of the line it ends.
SHORT_OF_THE_EDGE = """(line) => {
  const words = document.createRange();
  words.selectNodeContents([...[...line.querySelectorAll("button")].at(-1).querySelectorAll("span")].at(-1));
  return Math.abs(line.getBoundingClientRect().right - words.getBoundingClientRect().right);
}"""
SITES = [{"site": "tides.example", "name": "Tides", "state": "in", "home": "https://tides.example/", "at": 0, "used": 0,
          "saved": False, "auto": "never", "here": False, "task": True, "background": False, "own": [], "guarded": False,
          "stopped": "", "fresh": False, "allowed": [], "icon": "", "example": ""}]


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    async def nothing(*args, **kwargs):
        return None

    for name in ("refresh", "mark"):
        monkeypatch.setattr(market, name, nothing)


def settings(app, browser, part: str, routes=lambda page: None, **opened):
    """The section open, and the paths of what is sent from then on."""
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, lang="en", settle=False, **opened)
    page.page.route("**/api/mcp/market/search*", lambda route: route.fulfill(json={"servers": []}))
    routes(page.page)
    page.page.locator("#side-settings").click()
    page.page.locator(f".setup-nav-item[data-part={part}]").click()
    page.settle()
    sent = []
    page.page.on("request", lambda request: request.method == "POST" and sent.append(request.url.split("/api/")[1]))
    return page, page.page, sent


def with_sites(p) -> None:
    def listed(route):
        if route.request.method == "GET":
            route.fulfill(json={**route.fetch().json(), "sites": SITES})
        else:
            route.fallback()
    p.route("**/api/signins", listed)


def wrong(field, words: str) -> None:
    """The field has the focus and is marked, with `words` in sight and tied to it."""
    expect(field).to_be_focused()
    expect(field).to_have_attribute("aria-invalid", "true")
    expect(field).to_have_accessible_description(re.compile(re.escape(words)))


def test_saving_a_search_key_with_none_typed_says_so_at_the_key(app, browser):
    page, p, sent = settings(app, browser, "privacy")
    fold = p.locator("[data-item=search-key]")
    fold.locator("> summary").click()
    fold.locator(".setup-button-primary").click()
    key, words = fold.locator("input"), i18n.t("setup_model.errors.key_required", "en")
    wrong(key, words)
    expect(fold.get_by_text(words)).to_be_visible()
    key.press_sequentially("k")
    expect(key).to_have_attribute("aria-invalid", "false")
    expect(fold.get_by_text(words)).to_have_count(0)
    assert sent == [] and page.errors == []


def test_adding_with_nothing_typed_goes_to_the_box_beside_the_button(app, browser):
    page, p, sent = settings(app, browser, "privacy")
    rules = p.locator("[data-item=rules]")
    rules.locator("> summary").click()
    row = rules.locator(".setup-shell-add")
    row.locator("button").click()
    expect(row.locator("input")).to_be_focused()
    p.locator(".setup-nav-item[data-part=abilities]").click()
    skills = p.locator(".setup-section-skills")
    skills.locator(".skm-add > summary").click()
    address = skills.locator(".setup-shell-add input:not([type=file])")
    skills.locator(".setup-shell-add input:not([type=file]) + button").click()
    expect(address).to_be_focused()
    expect(address).to_have_accessible_name(i18n.t("setup_skills.addressPlaceholder", "en"))
    p.locator(".setup-section-abilities .setup-segment[data-value=tools]").click()
    tools = p.locator(TOOLS)
    tools.locator(".skm-add > summary").click()
    tools.locator(".skm-add .setup-button-primary").click()
    expect(tools.locator("textarea")).to_be_focused()
    assert tools.locator("textarea").get_attribute("aria-invalid") is None
    assert sent == [] and page.errors == []


def test_importing_with_none_ticked_goes_to_the_first_that_can_be(app, browser):
    rows = [{"key": key, "original": key, "app": "Cursor", "path": "", "values": [], "have": have}
            for key, have in (("had", True), ("notes", False))]
    page, p, sent = settings(app, browser, "abilities")
    p.route("**/api/mcp/market", lambda route: route.fulfill(json={"found": rows}))
    p.locator(".setup-section-abilities .setup-segment[data-value=tools]").click()
    tools = p.locator(TOOLS)
    tools.locator(".skm-toolbar .setup-button-secondary").click()
    boxes = tools.locator(".skm-check")
    expect(boxes).to_have_count(2)
    del sent[:]
    tools.locator(".setup-card:has(.skm-check) .setup-button-primary").click()
    expect(boxes.nth(1)).to_be_focused()
    assert sent == [] and page.errors == []


@pytest.mark.parametrize("tab, address, listed", (
    ("skills", "**/api/skills/market", lambda: market.catalog(market.snapshot_path().parent)[0]["skills"]),
    ("tools", "**/api/mcp/market", lambda: mcp_market.shipped()["servers"])), ids=("skills", "tools"))
def test_words_typed_before_the_marketplace_is_in_choose_what_it_shows(app, browser, tab, address, listed):
    name, held, open_now = listed()[-1]["title"]["en"], [], []

    def hold(route):
        if open_now:
            route.fallback()
        else:
            held.append(route)

    page, p, _ = settings(app, browser, "model", lambda p: p.route(address, hold))
    p.locator(".setup-nav-item[data-part=abilities]").click()
    p.locator(f".setup-section-abilities .setup-segment[data-value={tab}]").click()
    section = p.locator(f".setup-section-{tab}")
    section.locator(".skm-head .setup-segment[data-value=market]").click()
    section.locator(".skm-search-input").fill(name)
    # Longer than the page waits before it searches.
    p.wait_for_timeout(300)
    assert page.errors == []
    open_now.append(True)
    for route in held:
        route.fallback()
    cards = section.locator(".skm-grid:visible > .skm-card:not(.skm-card-loading)")
    expect(cards.filter(has=p.get_by_role("heading", name=name, exact=True))).to_have_count(1)
    assert cards.count() < len(listed())
    assert page.errors == []


def test_installing_a_connector_with_a_field_left_empty_goes_to_the_first(app, browser):
    page, p, sent = settings(app, browser, "abilities")
    p.locator(".setup-section-abilities .setup-segment[data-value=tools]").click()
    tools = p.locator(TOOLS)
    tools.locator(".skm-head .setup-segment[data-value=market]").click()
    one = next(one for one in mcp_market.shipped()["servers"]
               if not one["sync"] and any(row.get("required") for row in one["ways"][0]["inputs"]))
    tools.locator(".skm-search-input").fill(one["title"]["en"])
    tools.locator(".skm-grid > .skm-card").first.click()
    detail = tools.locator(".skm-detail")
    detail.locator(".skm-row .setup-button-primary").click()
    first = [bool(row.get("required")) for row in one["ways"][0]["inputs"]].index(True)
    field = detail.locator(".setup-field input").nth(first)
    wrong(field, i18n.t("setup_tools.errors.tools_required", "en"))
    field.press_sequentially("v")
    expect(field).to_have_attribute("aria-invalid", "false")
    assert sent == [] and page.errors == []


def test_a_character_saved_with_nothing_written_says_so_at_its_name(app, browser):
    page, p, sent = settings(app, browser, "character")
    p.locator(".pac-own").click()
    form = p.locator(".pac-form")
    form.locator(".pac-primary").click()
    name, words = form.locator("input.pac-input"), i18n.t("characters.errors.custom_empty", "en")
    expect(name).to_be_focused()
    expect(name).to_have_attribute("aria-invalid", "true")
    expect(form.get_by_text(words)).to_be_visible()
    assert name.evaluate("(node) => document.getElementById(node.getAttribute('aria-describedby')).textContent") == words
    form.locator("textarea").press_sequentially("Calm")
    expect(name).to_have_attribute("aria-invalid", "false")
    expect(form.get_by_text(words)).to_have_count(0)
    assert sent == [] and page.errors == []


def test_a_model_setting_the_app_refuses_takes_the_focus(app, browser):
    page, p, _ = settings(app, browser, "model")
    more = p.locator(".setup-section-model [data-item=more]")
    with p.expect_response("**/api/tuning"):
        more.locator("> summary").click()
    page.settle()
    address = more.locator("input[inputmode=url]")
    address.fill("ftp://models.example/v1")
    more.locator("button[type=submit]").click()
    expect(address).to_be_focused()
    expect(address).to_have_attribute("aria-invalid", "true")
    assert page.errors == []


def test_the_ends_of_the_model_list_are_a_key_away_and_the_list_has_a_name(app, browser):
    listed = {"models": ["tide-1", "tide-2", "tide-3"], "recent": [], "free": []}
    page, p, _ = settings(app, browser, "model",
                          lambda p: p.route("**/api/modelbar/models*", lambda route: route.fulfill(json=listed)))
    p.locator(".mp-pick-button").click()
    rows = p.locator(".mp-row")
    expect(rows).to_have_count(4)
    p.locator(".mp-search-input").press("ArrowDown")
    p.keyboard.press("End")
    expect(rows.last).to_be_focused()
    p.keyboard.press("Home")
    expect(rows.first).to_be_focused()
    expect(p.locator(".mp-rows")).to_have_accessible_name(i18n.t("setup_model.changeModel", "en"))
    assert page.errors == []


def test_signing_in_to_a_site_keeps_its_mark_and_an_empty_address_is_gone_to(app, browser):
    page, p, sent = settings(app, browser, "connect")
    p.locator(".sites-head button").click()
    sheet = p.locator("dialog.sites-picker")
    expect(sheet).to_have_accessible_name(i18n.t("sites.pickTitle", "en"))
    sheet.locator(".sites-add button").click()
    expect(sheet.locator(".sites-add input")).to_be_focused()
    assert sent == []
    # No window here, so the sign-in cannot open: the tile is as it was, its mark with it.
    tile = sheet.locator(".sites-pick").first
    before = tile.inner_html()
    with p.expect_response("**/api/signins"):
        tile.click()
    expect(tile).to_be_enabled()
    assert tile.inner_html() == before
    assert page.errors == []


def test_with_no_site_yet_the_words_stand_beside_the_button_that_adds_one(app, browser):
    page, p, _ = settings(app, browser, "connect")
    head = p.locator(".sites-head")
    expect(head.get_by_text(i18n.t("sites.empty", "en"))).to_be_visible()
    with_sites(p)
    p.locator(".setup-nav-item[data-part=language]").click()
    p.locator(".setup-nav-item[data-part=connect]").click()
    expect(p.locator(".sites-row")).to_have_count(1)
    expect(head.get_by_text(i18n.t("sites.about", "en"))).to_be_visible()
    p.locator(".sites-row .places-service-main").click()
    expect(p.locator("dialog.sites-sheet")).to_have_accessible_name("Tides")
    assert page.errors == []


def test_a_text_button_that_ends_a_line_stands_on_its_edge(app, browser):
    page, p, _ = settings(app, browser, "device", with_sites)
    lines = {"device": ".setup-option:has(> .setup-button)", "connect": ".sites-row, .sites-head",
             "model": ".mb-card-head"}
    for part, lines_of in lines.items():
        p.locator(f".setup-nav-item[data-part={part}]").click()
        page.settle()
        short = p.locator(lines_of).locator("visible=true").evaluate_all(f"(lines) => lines.map({SHORT_OF_THE_EDGE})")
        # Its transparent edge, which a contrast theme paints, is a pixel wide.
        assert short and max(short) <= 1.5, (part, short)
    assert page.errors == []


def test_a_fold_among_lines_starts_where_they_do_with_a_line_between(app, browser):
    page, p, _ = settings(app, browser, "privacy")
    found = p.locator("[data-item=rules], [data-item=never], [data-item=record]").evaluate_all("""(folds) => folds.map((fold) => {
      const words = fold.querySelector("summary span").getBoundingClientRect();
      const row = fold.closest(".setup-options").querySelector(".setup-option-name").getBoundingClientRect();
      return [Math.abs(words.left - row.left) < 1, getComputedStyle(fold).borderTopWidth];
    })""")
    assert found == [[True, "1px"]] * 3
    assert page.errors == []


def test_the_list_of_sections_keeps_its_place_whichever_is_open(app, browser):
    page, p, _ = settings(app, browser, "model", width=1700)
    seen = []
    for step in (".setup-nav-item[data-part=abilities]", ".setup-section-abilities .setup-segment[data-value=tools]",
                 ".setup-nav-item[data-part=privacy]"):
        seen.append(p.locator(".setup-nav").bounding_box()["x"])
        p.locator(step).click()
        page.settle()
    assert len({*seen, p.locator(".setup-nav").bounding_box()["x"]}) == 1, seen
    assert page.errors == []


def test_a_page_a_group_and_a_row_step_down_in_size_and_figures_lie_on_the_page(app, browser):
    page, p, _ = settings(app, browser, "privacy")
    size = "(node) => parseFloat(getComputedStyle(node).fontSize)"
    sizes = [p.locator(f".setup-section-privacy {one}").first.evaluate(size)
             for one in (".setup-section-title", ".setup-card-title", ".setup-option-name")]
    assert sizes == sorted(set(sizes), reverse=True), sizes
    p.locator(".setup-nav-item[data-part=model]").click()
    figure = p.locator(".setup-section-model .mb-period").first
    expect(figure).to_be_visible()
    assert figure.evaluate("(node) => getComputedStyle(node).backgroundColor") == "rgba(0, 0, 0, 0)"
    assert page.errors == []


def test_the_sign_in_page_takes_the_apps_own_colours_and_type():
    sheet = (ASSETS / "signin.css").read_text(encoding="utf-8")
    assert "#" not in sheet and "var(--pa-font)" in sheet and "prefers-color-scheme" not in sheet


def test_in_a_narrow_window_the_open_tab_has_its_bar_under_it(app, browser):
    page, p, _ = settings(app, browser, "model", width=600)
    bar = "(tab) => { const look = getComputedStyle(tab); return [look.backgroundPosition, look.backgroundSize]; }"
    where, size = p.locator(".setup-nav-item.active").evaluate(bar)
    assert where.endswith("100%") and size.endswith("2px"), json.dumps([where, size])
    assert page.errors == []


def test_the_provider_in_use_keeps_its_tick_in_a_narrow_window(app, browser):
    page, p, _ = settings(app, browser, "model", width=420)
    p.locator(".mp-change-service").click()
    chosen = p.locator(".mp-tile[aria-checked=true]")
    expect(chosen.locator(".mp-tile-tick")).to_be_visible()
    tick, name = (chosen.locator(one).bounding_box() for one in (".mp-tile-tick", ".mp-tile-name"))
    assert tick["x"] >= name["x"] + name["width"] or tick["y"] + tick["height"] <= name["y"], (tick, name)
    assert page.errors == []
