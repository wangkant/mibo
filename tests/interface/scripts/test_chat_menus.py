"""The chat's own menus: where they open, and how the keyboard walks them and gives the focus back."""
from __future__ import annotations

import re
import sys

import pytest
from harness.page import measured

from mibo.text import i18n

pytestmark = pytest.mark.browser

# A page short enough that the composer's menus cannot open above their button (kit.js placeAbove).
SHORT = 400
# What placeAbove set on the button's menu (left, max-height, bottom), whether the menu fits neither under its button in
# an empty chat nor above it, and what the button's, the chat's and the menu's own geometry as they stand ask for
# beside it.
PLACED = """(button) => {
  const wrap = button.parentElement;
  const menu = wrap.querySelector(".side-menu");
  const view = (wrap.closest(".chat") || document.body).getBoundingClientRect();
  const at = button.getBoundingClientRect();
  const tall = menu.scrollHeight;
  const room = view.height - 24;
  const bottom = Math.min(view.bottom - 12, view.top + 12 + Math.min(tall, room));
  const under = Boolean(wrap.closest(".chat-empty")) && at.bottom + tall + 20 <= view.bottom;
  return {
    beside: !under && tall > at.top - view.top - 20,
    under, down: menu.classList.contains("down"),
    shown: [menu.style.left, menu.style.maxHeight, menu.style.bottom],
    want: [at.width + 8, room, wrap.getBoundingClientRect().bottom - bottom],
  };
}"""
# The focused element's place among the visible matches of a selector; -1 when it is none of them.
FOCUSED = """(selector) => [...document.querySelectorAll(selector)].filter((node) => node.offsetParent)
  .indexOf(document.activeElement)"""


def _chat(app, browser, height=820):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, height=height)
    page.page.locator(".chat-empty .chat-input:visible").wait_for()
    return page


def _placed(button) -> bool:
    """The menu stands where placeAbove puts it for the geometry as it stands: under its button or above it with
    nothing set where it fits there, beside it otherwise; True when beside. The browser writes a style's length to a
    few decimals, so each is compared to within a hundredth of a pixel."""
    found = button.evaluate(PLACED)
    assert found["down"] == found["under"], found
    if not found["beside"]:
        assert found["shown"] == ["", "", ""], found
        return False
    for shown, want in zip(found["shown"], found["want"], strict=True):
        assert shown.endswith("px") and float(shown[:-2]) == pytest.approx(want, abs=0.01), found
    return True


def test_the_plus_menu_wraps_reaches_its_ends_and_gives_the_focus_back(app, browser):
    page = _chat(app, browser)
    p = page.page
    page.in_front()
    p.locator(".chat-attach:visible").focus()
    p.keyboard.press("ArrowDown")
    p.locator(".plus-menu:visible").wait_for()
    p.wait_for_function("() => document.activeElement.matches('.plus-item')")
    count = p.locator(".plus-menu:visible .plus-item").count()
    assert count > 2
    walked = []
    for key in ("ArrowDown", "ArrowUp", "ArrowUp", "ArrowDown", "End", "Home"):
        p.keyboard.press(key)
        walked.append(p.evaluate(FOCUSED, ".plus-item"))
    assert walked == [1, 0, count - 1, 0, count - 1, 0]
    p.keyboard.press("Escape")
    assert p.locator(".plus-menu:visible").count() == 0
    assert p.evaluate("() => document.activeElement.matches('.chat-attach')")
    assert page.errors == []


def test_tab_leaves_the_plus_menu_closed(app, browser):
    page = _chat(app, browser)
    p = page.page
    page.in_front()
    p.locator(".chat-attach:visible").focus()
    p.keyboard.press("ArrowUp")
    p.wait_for_function("() => document.activeElement.matches('.plus-item')")
    p.keyboard.press("Tab")
    assert p.locator(".plus-menu:visible").count() == 0
    assert p.locator(".chat-attach:visible").get_attribute("aria-expanded") == "false"
    assert page.errors == []


def test_the_plus_menu_stands_beside_its_button_where_the_chat_leaves_too_little_room_above(app, browser):
    page = _chat(app, browser, height=SHORT)
    p = page.page
    p.locator(".chat-attach:visible").click()
    p.locator(".plus-menu:visible .plus-item").first.wait_for()
    assert _placed(p.locator(".chat-attach:visible")), "the menu fits above its button"
    assert page.errors == []


def test_a_chosen_choice_is_a_chip_whose_cross_takes_it_off_and_gives_the_focus_to_the_box(app, browser):
    page = _chat(app, browser)
    p = page.page
    words = p.evaluate("() => paI18n.words('plus')")
    p.locator(".chat-attach:visible").click()
    p.locator(".plus-menu:visible .plus-item").get_by_text(words["search"], exact=True).click()
    chip = p.locator(".plus-chip:visible")
    chip.wait_for()
    assert chip.locator(".plus-chip-text").inner_text() == words["searchOff"]
    cross = chip.locator(".plus-chip-x")
    label = words["remove"].replace("{what}", words["searchOff"])
    assert cross.get_attribute("aria-label") == cross.get_attribute("title") == label
    assert cross.evaluate("(x) => [...x.children].map((s) => s.getAttribute('class'))") == ["i"]
    cross.click()
    assert p.locator(".plus-chip").count() == 0
    assert p.evaluate("() => document.activeElement.matches('.chat-input')")
    assert page.errors == []


def test_the_page_from_the_plus_menu_counts_among_a_messages_attachments(app, browser):
    page = _chat(app, browser)
    p = page.page
    words = p.evaluate("() => paI18n.words('plus')")
    # The app's browser has a page in front: the menu offers it.
    p.route(re.compile(r"/api/compose(\?.*)?$"),
            lambda route: route.fulfill(json={"page": {"url": "https://example.com/tide", "title": "Tides"}}))
    p.locator(".chat-compose input[type=file]").set_input_files(
        files=[{"name": f"note{n}.txt", "mimeType": "text/plain", "buffer": b"tide"} for n in range(4)])
    tray = p.locator(".chat-tray .att")
    p.wait_for_function("() => document.querySelectorAll('.chat-tray .att').length === 4")

    def add_page() -> None:
        p.locator(".chat-attach:visible").click()
        p.locator(".plus-menu:visible .plus-item").get_by_text(words["page"], exact=True).click()

    add_page()
    refused = p.locator(".chat-refused-text")
    assert refused.inner_text() == p.evaluate("() => paI18n.words('chat').refusedMany")
    assert tray.count() == 4 and p.locator(".chat-tray .att-page").count() == 0
    tray.first.locator(".att-x").click()
    add_page()
    p.locator(".chat-tray .att-page").wait_for()
    assert tray.count() == 4 and p.locator(".chat-refused:visible").count() == 0
    assert page.errors == []


def test_the_model_menu_stands_beside_its_button_where_the_chat_leaves_too_little_room_above(app, browser):
    page = _chat(app, browser, height=SHORT)
    p = page.page
    # Three used lately, shown in the menu itself, and more than its search shows from, so the models view has a
    # list to narrow.
    recent = [f"vendor/reef-{n}" for n in range(3)]
    listed = [f"vendor/tide-{n}" for n in range(12)]
    p.route("**/api/modelbar/models", lambda route: route.fulfill(
        json={"current": "", "recent": recent, "models": listed, "free": [], "listed": True}))
    pill = p.locator(".mb-pill:visible")
    pill.click()
    more = p.locator(".mb-menu:visible .mb-more")
    more.wait_for()
    _placed(pill)
    # The models view places again as it is drawn, and again as the search narrows its list (paintList).
    more.click()
    p.locator(".mb-menu:visible .mb-search-input").wait_for()
    assert _placed(pill), "the list of models fits above its button"
    before = p.locator(".mb-menu:visible").evaluate("(menu) => menu.style.bottom")
    p.locator(".mb-menu:visible .mb-search-input").fill("reef")
    p.wait_for_function("() => document.querySelectorAll('.mb-menu .mb-list .mb-item').length === 3")
    # The short list fits above its button on a machine whose empty chat scrolled further to show the search field.
    _placed(pill)
    assert p.locator(".mb-menu:visible").evaluate("(menu) => menu.style.bottom") != before
    assert page.errors == []


def test_a_chats_menu_opens_under_its_button_wraps_and_gives_the_focus_back(app, browser):
    page = _chat(app, browser)
    p = page.page

    def with_chat(route) -> None:
        if route.request.method != "GET":
            route.fallback()
            return
        answer = route.fetch().json()
        answer["chats"] = [{"id": "tides", "title": "Tide tables", "at": 0}, *answer["chats"]]
        route.fulfill(json=answer)

    p.route("**/api/chats", with_chat)
    page.reload()
    page.in_front()
    more = p.locator(".side-chat[data-id='tides'] .side-chat-more")
    more.click()
    p.locator("#side-menu:not([hidden])").wait_for()
    placed = p.evaluate("""() => {
      const at = document.querySelector(".side-chat[data-id='tides'] .side-chat-more").getBoundingClientRect();
      const box = document.getElementById("side-menu");
      const below = at.bottom + 4 + box.offsetHeight < innerHeight - 8;
      return [box.style.left === `${Math.max(8, at.right - box.offsetWidth)}px`,
        box.style.top === `${below ? at.bottom + 4 : at.top - 4 - box.offsetHeight}px`];
    }""")
    assert placed == [True, True]
    walked = [p.evaluate("() => document.activeElement.id")]
    for key in ("ArrowDown", "ArrowDown", "ArrowUp"):
        p.keyboard.press(key)
        walked.append(p.evaluate("() => document.activeElement.id"))
    assert walked == ["side-rename", "side-delete", "side-rename", "side-delete"]
    p.keyboard.press("Escape")
    assert p.locator("#side-menu").is_hidden()
    assert p.evaluate("() => document.activeElement.matches(\".side-chat[data-id='tides'] .side-chat-more\")")
    assert page.errors == []


def test_an_agents_menu_wraps_over_its_shown_entries_and_gives_the_focus_back(app, browser):
    app.post("/api/agents", {"name": "Reviewer", "task": "Read the report and list what is missing."}, own_page=True)
    page = _chat(app, browser)
    p = page.page
    page.in_front()
    row = p.locator(".side-agent")
    row.hover()
    row.locator(".side-chat-more").click()
    p.locator("#agent-menu:not([hidden])").wait_for()
    assert p.evaluate("""() => {
      const at = document.querySelector(".side-agent .side-chat-more").getBoundingClientRect();
      const box = document.getElementById("agent-menu");
      const below = at.bottom + 4 + box.offsetHeight < innerHeight - 8;
      return box.style.left === `${Math.max(8, at.right - box.offsetWidth)}px`
        && box.style.top === `${below ? at.bottom + 4 : at.top - 4 - box.offsetHeight}px`;
    }""")
    # No assignment runs, so its stop entry is hidden and the walk skips it.
    walked = [p.evaluate("() => document.activeElement.id")]
    for key in ("ArrowUp", "ArrowDown", "ArrowDown", "ArrowDown"):
        p.keyboard.press(key)
        walked.append(p.evaluate("() => document.activeElement.id"))
    assert walked == ["agent-rename", "agent-delete", "agent-rename", "agent-edit", "agent-delete"]
    p.keyboard.press("Escape")
    assert p.locator("#agent-menu").is_hidden()
    assert p.evaluate("() => document.activeElement.matches('.side-agent .side-chat-more')")
    assert page.errors == []


def test_home_and_end_go_to_the_ends_of_the_model_menu_and_stay_the_caret_s_in_its_search(app, browser):
    page = _chat(app, browser)
    p = page.page
    page.in_front()
    listed = [f"vendor/tide-{n}" for n in range(12)]
    p.route("**/api/modelbar/models", lambda route: route.fulfill(
        json={"current": "", "recent": [], "models": listed, "free": [], "listed": True}))
    pill = p.locator(".mb-pill:visible")
    pill.focus()
    p.keyboard.press("ArrowDown")
    more = p.locator(".mb-menu:visible .mb-more")
    more.wait_for()
    count = p.locator(".mb-menu:visible .mb-item").count()
    walked = []
    for key in ("End", "ArrowDown", "Home", "ArrowUp", "Home"):
        p.keyboard.press(key)
        walked.append(p.evaluate(FOCUSED, ".mb-item"))
    assert walked == [count - 1, 0, 0, count - 1, 0]
    more.click()
    search = p.locator(".mb-search-input:visible")
    search.fill("tide")
    p.keyboard.press("Home")
    # macOS goes to a line's ends with Command and an arrow; Home and End leave the caret where it is.
    start = 4 if sys.platform == "darwin" else 0
    assert search.evaluate("(node) => [document.activeElement === node, node.selectionStart]") == [True, start]
    p.keyboard.press("End")
    assert search.evaluate("(node) => [document.activeElement === node, node.selectionStart]") == [True, 4]
    p.keyboard.press("ArrowDown")
    p.keyboard.press("End")
    assert p.evaluate(FOCUSED, ".mb-list .mb-item") == len(listed) - 1
    p.keyboard.press("Home")
    assert p.evaluate("() => document.activeElement.matches('.mb-back')") and page.errors == []


def test_in_an_empty_chat_a_menu_opens_under_its_button_where_there_is_room(app, browser):
    page = _chat(app, browser, height=1000)
    p = page.page
    for button, menu in ((".chat-attach:visible", ".plus-menu:visible"), (".mb-pill:visible", ".mb-menu:visible")):
        p.locator(button).click()
        p.locator(menu).wait_for()
        page.settle()
        assert _placed(p.locator(button)) is False
        above, below = p.locator(button).bounding_box(), p.locator(menu).bounding_box()
        assert below["y"] >= above["y"] + above["height"] and below["height"] > 100, "the greeting stays in view"
        p.keyboard.press("Escape")
    assert page.errors == []


def test_an_entry_chosen_gives_the_keyboard_back_to_the_button_of_its_menu(app, browser):
    page = _chat(app, browser)
    p = page.page
    page.in_front()
    words = p.evaluate("() => paI18n.words('plus')")
    p.route("**/api/modelbar/models", lambda route: route.fulfill(
        json={"current": "", "recent": ["vendor/reef-1"], "models": [], "free": ["vendor/reef-1"], "listed": True}))
    p.route("**/api/modelbar/model", lambda route: route.fulfill(status=400, json={"error": "model_not_found"}))
    p.route("**/api/compose/recommend", lambda route: route.fulfill(json={"count": 0}))
    held = "(cls) => document.activeElement.matches(cls)"
    p.locator(".mb-pill:visible").click()
    row = p.locator(".mb-menu:visible .mb-model")
    assert row.locator(".mb-free").inner_text() == i18n.t("modelbar.free", "en")
    row.click()
    # What went wrong is read out, and there until it is closed.
    said = p.locator(".chat-refused[role=alert]:visible .chat-refused-text")
    said.wait_for()
    assert said.inner_text() == i18n.t("modelbar.errors.model_not_found", "en") and p.evaluate(held, ".mb-pill")
    p.locator(".chat-attach:visible").click()
    p.locator(".plus-menu:visible .plus-item").get_by_text(words["find"], exact=True).click()
    p.locator(".chat-hint.flash:visible", has_text=words["noFind"]).wait_for()
    assert p.evaluate(held, ".chat-attach") and page.errors == []


def test_the_months_limit_is_said_over_the_box_until_it_is_closed(app, browser):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app)
    p = page.page
    limit = {"kind": "cost", "value": 10, "share": 0.83, "state": "near", "told": []}
    p.route(re.compile(r"/api/usage(\?.*)?$"), lambda route: route.fulfill(json={**route.fetch().json(), "limit": limit}))
    told = []
    p.on("request", lambda request: told.append(request.post_data_json) if request.url.endswith("/api/usage/told") else None)
    page.reload()
    line = p.locator(".chat-banner[role=status]:visible")
    line.wait_for()
    assert line.locator(".chat-banner-text").inner_text() == i18n.t("modelbar.limitNear", "en", p=83)
    page.settle()
    assert told == [], "shown is not yet seen"
    with p.expect_response("**/api/usage/told"):
        line.locator(".chat-banner-close").click()
    assert told == [{"what": "near"}] and p.locator(".chat-banner:visible").count() == 0
    # Another chat does not say it again.
    p.locator(".chat-attach:visible").click()
    p.locator(".plus-menu:visible .plus-item").get_by_text(i18n.t("plus.private", "en"), exact=True).click()
    p.locator(".chat-plain:visible .chat-input").wait_for()
    page.settle()
    assert p.locator(".chat-banner:visible").count() == 0
    # The next line, at the limit, is one of its own.
    limit.update(share=1.0, state="reached")
    page.reload()
    line.wait_for()
    assert line.locator(".chat-banner-text").inner_text() == i18n.t("modelbar.limitReached", "en")
    line.locator(".chat-banner-link").click()
    p.locator(".setup-nav-item.active[data-part='model']").wait_for()
    assert page.errors == []
