"""Settings' frame (setup.js, app.js): its sections stand in the sidebar in the place of the agents and the chats, and over
the page while the sidebar is folded; Back leads to the chat that was in front; the window's
bar names the section once its heading has scrolled out; a page that could not be read says so under its name and is
read again on a press; and each page has at most one main button."""
from __future__ import annotations

import pytest
from harness.page import measured
from playwright.sync_api import expect

from mibo.engine import appmap
from mibo.text import i18n

pytestmark = pytest.mark.browser

LIT = """() => [...document.querySelectorAll(".setup-section")].filter((one) => one.offsetParent).map((page) => {
  const seen = (one) => one.offsetParent !== null;
  return [...page.querySelectorAll(".setup-button-primary")].filter(seen).length;
})[0]"""


def opened(app, browser, *agents: str, **options):
    app.post("/api/look/toured")
    measured(app)
    for name in agents:
        app.post("/api/agents", {"name": name, "task": "Read what they paste."}, own_page=True)
    page = browser.open(app, **options)
    page.in_front()
    return page, page.page


def test_the_sections_take_the_place_of_the_chats_and_back_leads_to_the_one_in_front(app, browser):
    page, p = opened(app, browser, "Reviewer")
    agent = p.locator(".side-agent .side-chat-open")
    agent.click()
    name = p.locator("#page-title .titlebar-name")
    row, back = p.locator("#side-settings"), p.locator(".setup-back")
    row.click()
    expect(p.locator(".side .setup-nav-item")).to_have_count(len(appmap.PAGES))
    # Nothing else stands there, and the keys that were on what was pressed are in the list.
    for gone in (agent, row, p.locator("#side-main")):
        expect(gone).to_be_hidden()
    expect(p.locator(".setup-nav-item.active")).to_be_focused()
    assert name.count() == 0
    # A link never closes Settings.
    p.evaluate("paSetup.show('about')")
    expect(p.locator(".setup-section-about")).to_be_visible()
    back.click()
    expect(p.locator("#setup-view")).to_be_hidden()
    expect(agent).to_have_attribute("aria-current", "page")
    expect(p.locator(".chat-input:visible")).to_be_focused()
    # The folded sidebar keeps its marks beside Settings, whose own leads back too.
    p.locator("#side-toggle").click()
    row.click()
    expect(row).to_have_attribute("aria-current", "page")
    expect(agent).to_be_visible()
    row.click()
    expect(p.locator("#setup-view")).to_be_hidden()
    assert page.errors == []


def test_back_says_that_a_chat_waits_for_an_answer(app, browser):
    page, p = opened(app, browser, "Reviewer")
    p.locator("#side-settings").click()
    back = p.locator(".setup-back")
    assert back.get_attribute("aria-label") == i18n.t("modelbar.back", "en")

    def waiting(route):
        value = route.fetch().json()
        for one in value["agents"]:
            one.update(chat="c-asks", asking=True)
        route.fulfill(json=value)
    p.route("**/api/chats", waiting)
    p.evaluate("paChats()")
    expect(back.locator(".pa-dot")).to_be_visible()
    assert back.get_attribute("aria-label").endswith(i18n.t("petline.asked", "en"))
    assert page.errors == []


@pytest.mark.parametrize("width", (800, 420))
def test_a_folded_sidebar_has_the_sections_over_the_page_and_the_way_back_in_the_bar(app, browser, width):
    page, p = opened(app, browser, width=width)
    toggle, row = p.locator("#side-toggle"), p.locator("#side-settings")
    if width <= 560:
        toggle.click()
    row.click()
    nav = p.locator("#setup-view .setup-nav")
    expect(nav.locator(".setup-nav-item")).to_have_count(len(appmap.PAGES))
    expect(p.locator("#page-title .setup-back")).to_be_visible()
    # Every section can be reached, and the open one and the one before it are in sight.
    for part in ("privacy", "about", "character"):
        nav.locator(f"[data-part={part}]").click()
        expect(p.locator(f".setup-section-{part}")).to_be_visible()
        seen = nav.evaluate("""(nav) => { const on = nav.querySelector(".active").getBoundingClientRect(), box = nav.getBoundingClientRect();
          return on.left >= box.left - 1 && on.right <= box.right - 40; }""")
        assert seen, part
    # Opened over the page the sidebar has them, and choosing one there closes it again.
    toggle.click()
    side = p.locator(".side .setup-nav-item")
    expect(side).to_have_count(len(appmap.PAGES))
    expect(nav).to_have_count(0)
    side.nth(3).click()
    expect(nav.locator(".active")).to_have_attribute("data-part", appmap.PAGES[3])
    p.locator("#page-title .setup-back").click()
    expect(p.locator("#setup-view")).to_be_hidden()
    expect(p.locator("#page-title .setup-back")).to_have_count(0)
    assert page.errors == []


def test_the_bar_names_the_section_once_its_heading_is_out_of_sight(app, browser):
    page, p = opened(app, browser, height=600)
    p.locator("#side-settings").click()
    p.locator(".setup-nav-item[data-part=privacy]").click()
    page.settle()
    name = p.locator("#page-title .setup-bar-name")
    expect(name).to_have_count(0)
    p.evaluate("document.getElementById('setup-view').scrollTop = 400")
    expect(name).to_have_text(i18n.t("setup.names.privacy", "en"))
    edges = [p.locator(one).evaluate("(node) => node.getBoundingClientRect().left")
             for one in ("#page-title .setup-bar-name", ".setup-section-privacy .setup-section-title")]
    assert abs(edges[0] - edges[1]) < 1
    p.evaluate("document.getElementById('setup-view').scrollTop = 0")
    expect(name).to_have_count(0)
    assert page.errors == []


def test_a_page_that_could_not_be_read_keeps_its_name_and_is_read_again_on_a_press(app, browser):
    _, p = opened(app, browser)
    p.route("**/api/catalog", lambda route: route.abort())
    p.locator("#side-settings").click()
    note = p.locator("#setup-view .setup-note[role=alert]")
    expect(note).to_contain_text(i18n.t("setup.errors.offline", "en"))
    # The name follows the section chosen meanwhile.
    p.locator(".setup-nav-item[data-part=about]").click()
    expect(p.locator(".setup-section-title")).to_have_text(i18n.t("setup.names.about", "en"))
    p.unroute("**/api/catalog")
    note.locator("button").focus()
    p.keyboard.press("Enter")
    expect(p.locator(".setup-section-about [data-item=version]")).to_be_visible()
    # Retry went with its press: the keys go to the page it brought.
    expect(p.locator(".setup-section-about .setup-section-title")).to_be_focused()
    expect(p.locator("#setup-view .setup-note:visible")).to_have_count(0)


def test_each_page_has_one_main_button_at_most(app, browser):
    page, p = opened(app, browser)
    p.locator("#side-settings").click()
    p.locator(".setup-section-title").first.wait_for()
    lit = {}
    for part in appmap.PAGES:
        p.locator(f".setup-nav-item[data-part={part}]").click()
        page.settle()
        lit[part] = p.evaluate(LIT)
    assert max(lit.values()) <= 1, lit
    p.locator(".setup-nav-item[data-part=model]").click()
    p.locator(".mp-change-service").click()
    expect(p.locator(".mp-choose-card .skm-search-input")).to_be_focused()
    assert p.locator(".mp-choose-card .setup-button-primary:visible").count() == 0
    p.locator(".mp-services [data-id=openrouter]").click()
    assert p.locator(".mp-choose-card .setup-button-primary:visible").all_inner_texts() == [i18n.t("setup_model.signin", "en")]
    p.locator(".mp-choose-card [role=radio][data-value=key]").click()
    assert p.locator(".mp-choose-card .setup-button-primary:visible").all_inner_texts() == [i18n.t("setup_model.connect", "en")]
    p.locator(".mp-choose-cancel").click()
    expect(p.locator(".mp-change-service")).to_be_focused()
    assert page.errors == []


def test_the_chooser_opens_under_the_pages_name_and_leaves_it_in_sight(app, browser):
    page, p = opened(app, browser, width=800, height=700)
    p.locator("#side-settings").click()
    p.locator(".setup-nav-item[data-part=model]").click()
    p.locator(".mp-change-service").click()
    expect(p.locator(".mp-choose-card .skm-search-input")).to_be_focused()
    page.settle()
    assert p.evaluate("document.getElementById('setup-view').scrollTop") == 0
    assert page.errors == []


def test_only_a_question_that_deletes_or_ends_something_has_a_red_yes(app, browser):
    page, p = opened(app, browser)
    colour = "() => getComputedStyle(document.querySelector('.confirm-ok')).backgroundColor"
    drawn = "(token) => { const one = document.createElement('i'); one.style.color = `var(${token})`; document.body.append(one); return getComputedStyle(one).color; }"
    app.post("/api/shell", {"mode": "off"})
    p.locator("#side-settings").click()
    p.locator(".setup-nav-item[data-part=privacy]").click()
    p.locator(".setup-choice[data-value=off][aria-checked=true]").wait_for()
    p.locator(".setup-choice[data-value=read]").click()
    p.locator("dialog.confirm[open]").wait_for()
    assert p.evaluate(colour) == p.evaluate(drawn, "--pa-primary")
    p.keyboard.press("Escape")
    p.locator(".setup-nav-item[data-part=device]").click()
    page.settle()
    p.locator(".setup-section-device .setup-button", has_text=i18n.t("setup_device.reset", "en")).last.click()
    p.locator("dialog.confirm[open]").wait_for()
    assert p.evaluate(colour) == p.evaluate(drawn, "--pa-danger")
    p.keyboard.press("Escape")
    assert page.errors == []


def test_the_pet_is_switched_off_with_the_keys_kept_and_no_figure_stands_in_settings(app, browser):
    page, p = opened(app, browser)
    shown = {"available": True, "shown": True}

    def pet(route):
        if route.request.method == "POST":
            shown["shown"] = route.request.post_data_json["shown"]
        route.fulfill(json=shown)
    p.route("**/api/pet", pet)
    p.locator("#side-settings").click()
    p.locator(".setup-nav-item[data-part=device]").click()
    p.locator("#setup-switch-pet-shown").click()
    expect(p.locator("#setup-switch-pet-shown")).to_be_focused()
    p.locator(".setup-nav-item[data-part=character]").click()
    expect(p.locator(".pack-now .pack-face")).to_be_visible()
    assert p.locator("#setup-view .pa-figure").count() == 0
    assert page.errors == []
