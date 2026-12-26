"""The chat's own menus: where they open, and how the keyboard walks them and gives the focus back."""
from __future__ import annotations

import re
import sys

import pytest
from harness.page import measured
from playwright.sync_api import expect

from mibo.text import i18n

pytestmark = pytest.mark.browser

# A page short enough that the composer's menus cannot open above their button (kit.js placeAbove).
SHORT, LOW = 400, 256
COMPOSE = re.compile(r"/api/compose(\?.*)?$")
# Everything that can go with a message.
ALL_WORK = {"capture": True, "window": True, "clipboard": "text", "files": True, "computer": True}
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
    p.route(COMPOSE, lambda route: route.fulfill(json=ALL_WORK))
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


def test_the_plus_menu_holds_what_can_go_with_a_message_and_the_temporary_chat_and_nothing_else(app, browser):
    page = _chat(app, browser)
    p = page.page
    words = p.evaluate("() => paI18n.words('plus')")
    p.route(COMPOSE, lambda route: route.fulfill(json=ALL_WORK))
    p.locator(".chat-attach:visible").click()
    rows = p.locator(".plus-menu:visible .plus-item")
    p.wait_for_function("() => document.querySelectorAll('.plus-menu .plus-item').length === 5")
    assert rows.all_inner_texts() == [words["files"], words["shot"], words["window"], words["clip"], words["private"]]
    assert p.locator(".plus-menu:visible > :not(.plus-item)").count() == 0 and page.errors == []


def test_the_plus_menu_stands_beside_its_button_where_the_chat_leaves_too_little_room_above(app, browser):
    page = _chat(app, browser, height=LOW)
    p = page.page
    p.route(COMPOSE, lambda route: route.fulfill(json=ALL_WORK))
    p.locator(".chat-attach:visible").click()
    p.locator(".plus-menu:visible .plus-item").first.wait_for()
    assert _placed(p.locator(".chat-attach:visible")), "the menu fits above its button"
    assert page.errors == []


def test_a_choice_a_draft_kept_is_a_chip_whose_cross_takes_it_off_and_gives_the_focus_to_the_box(app, browser):
    page = _chat(app, browser)
    p = page.page
    words = p.evaluate("() => paI18n.words('plus')")
    p.evaluate("() => paPlus.of(document.querySelector('.chat-input')).put(['search_off'])")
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


def test_the_model_menu_shows_a_short_list_whole_and_of_a_long_one_those_to_choose_from(app, browser):
    page = _chat(app, browser)
    p = page.page
    listed: dict = {}
    p.route("**/api/modelbar/models", lambda route: route.fulfill(json=listed))
    pill, rows = p.locator(".mb-pill:visible"), p.locator(".mb-menu:visible .mb-model .mb-label")
    more = p.locator(".mb-menu:visible .mb-more")

    def opened(**answer) -> list[str]:
        listed.clear()
        listed.update({"current": "", "recent": [], "models": [], "good": [], "free": [], "facts": {}, "listed": True, **answer})
        with p.expect_response("**/api/modelbar/models"):
            pill.click()
        page.settle()
        return rows.all_inner_texts()
    # A service with one other model: it is there to press, with no list to open first.
    assert opened(models=["deepseek-v4-pro"], good=["deepseek-v4-pro"]) == ["deepseek-v4-pro"] and more.count() == 0
    p.keyboard.press("Escape")
    many = [f"vendor/tide-{n:02}" for n in range(30)]
    assert opened(models=[*many, "vendor/reef-9"], good=["vendor/reef-9"], recent=["vendor/tide-07"]) == ["tide-07", "reef-9"]
    more.click()
    heads = p.locator(".mb-list:visible .mb-head")
    assert heads.all_inner_texts() == [i18n.t(f"modelbar.{key}", "en") for key in ("recent", "recommended", "all")]
    assert page.errors == []


def test_the_model_menu_says_each_models_name_alone_and_its_facts_in_the_tooltip(app, browser):
    page = _chat(app, browser)
    p = page.page
    facts = {"vendor/reef-9-1214": {"name": "Reef 9 1214", "price": [0.15, 0.6], "context": 1000000, "pictures": True},
             "vendor/tide-1": {"name": "Tide 1", "context": 200000, "pictures": True},
             "vendor/plain-2": {}}
    p.route("**/api/modelbar/models", lambda route: route.fulfill(
        json={"current": "", "recent": [], "models": list(facts), "good": [], "free": ["vendor/plain-2"], "facts": facts, "listed": True}))
    p.locator(".mb-pill:visible").click()
    rows = p.locator(".mb-menu:visible .mb-model")
    expect(rows).to_have_count(3)
    said = rows.evaluate_all("""(rows) => rows.map((row) => [row.title, row.querySelector('.mb-label').textContent,
      row.querySelector('.mb-text').textContent + '|' + (row.querySelector('.mb-free')?.textContent ?? '')])""")
    assert said == [
        ["vendor/reef-9-1214\n1M context · Image input · Input $0.15, output $0.60 per 1M tokens", "Reef 9 1214", "Reef 9 1214|"],
        ["vendor/tide-1\n200K context · Image input", "Tide 1", "Tide 1|"],
        ["vendor/plain-2", "plain-2", f"plain-2|{i18n.t('modelbar.free', 'en')}"]]
    assert page.errors == []


def test_where_a_model_set_for_direct_messages_answers_the_main_one_can_be_chosen_back(app, browser):
    page = _chat(app, browser)
    p = page.page
    p.route("**/api/modelbar", lambda route: route.fulfill(
        json={**route.fetch().json(), "model": "vendor/main", "replies": "vendor/apart", "short": "apart"}))
    p.route("**/api/modelbar/models", lambda route: route.fulfill(json={
        "current": "vendor/main", "recent": [], "models": ["vendor/apart", "vendor/other"], "good": [], "free": [], "listed": True,
        "facts": {"vendor/main": {}, "vendor/apart": {"retiring": True}, "vendor/other": {}}}))
    p.reload()
    pill = p.locator(".mb-pill:visible")
    expect(pill).to_have_text("apart")
    pill.click()
    rows = p.locator(".mb-menu:visible .mb-model .mb-label")
    expect(rows).to_have_text(["main", "other"])
    # What is said of the one in use is of the one that answers here.
    assert p.locator(".mb-menu:visible .mb-old").count() == 1 and page.errors == []


def test_a_list_of_models_says_what_each_can_do_and_costs(app, browser):
    page = _chat(app, browser)
    p = page.page
    facts = {"vendor/reef-9": {"context": 1048576, "pictures": True, "tools": True, "price": [0.15, 0.6]},
             "vendor/tide-0": {"context": 131072, "tools": False, "price": [2, 10], "retiring": True},
             "vendor/tide-1:free": {"context": 200000, "tools": True, "price": [0, 0]}}
    p.route("**/api/modelbar/models", lambda route: route.fulfill(json={
        "current": "", "recent": [], "good": ["vendor/reef-9"], "free": ["vendor/tide-1:free"], "listed": True, "facts": facts,
        "models": ["vendor/reef-9", "vendor/tide-0", "vendor/tide-1:free", *(f"vendor/z-{n}" for n in range(9))]}))
    p.locator(".mb-pill:visible").click()
    p.locator(".mb-menu:visible .mb-more").click()
    search = p.locator(".mb-search-input:visible")
    search.wait_for()

    def row(name: str):
        return p.locator(".mb-list .mb-model", has=p.locator(".mb-label", has_text=name))
    # Names alone, and what is known of each in its tooltip.
    assert row("reef-9").get_attribute("title").endswith("1M context · Image input · Input $0.15, output $0.60 per 1M tokens")
    assert row("tide-0").get_attribute("title").endswith("131.1K context · No tool calling · Input $2.00, output $10.00 per 1M tokens")
    assert row("tide-0").locator(".mb-old").inner_text() == i18n.t("modelbar.retiring", "en")
    assert row("tide-1").get_attribute("title").endswith("200K context") and row("tide-1").locator(".mb-free").count() == 1
    # What is being retired stands last; and a model is found by what is said of it.
    assert p.locator(".mb-list .mb-label").last.inner_text() == "tide-0"
    search.fill("image input")
    p.wait_for_function("() => document.querySelectorAll('.mb-list .mb-model').length === 1")
    assert p.locator(".mb-list .mb-label").inner_text() == "reef-9" and page.errors == []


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
    # No assignment runs, so its stop entry is hidden and the walk skips it. The avatars stand over the entries, the first
    # of them after the last entry.
    p.locator(".agent-pick-few.ready").wait_for()
    at = """() => document.activeElement.id || [...document.querySelectorAll(".agent-pick-few > *")].indexOf(document.activeElement)"""
    walked = [p.evaluate(at)]
    for key in ("ArrowUp", "ArrowDown", "ArrowDown", "ArrowDown", "ArrowDown", "ArrowUp"):
        p.keyboard.press(key)
        walked.append(p.evaluate(at))
    assert walked == ["agent-rename", 5, "agent-rename", "agent-edit", "agent-delete", 0, "agent-delete"]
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
    p.route(COMPOSE, lambda route: route.fulfill(json=ALL_WORK))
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
    p.route(COMPOSE, lambda route: route.fulfill(json={"clipboard": "text"}))
    p.route("**/api/compose/clipboard", lambda route: route.fulfill(json={"kind": ""}))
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
    p.locator(".plus-menu:visible .plus-item").get_by_text(words["clip"], exact=True).click()
    p.locator(".chat-refused:visible", has_text=words["clipEmpty"]).wait_for()
    assert p.evaluate(held, ".chat-attach") and page.errors == []


def test_the_months_limit_is_said_over_the_box_until_it_is_closed(app, browser):
    app.post("/api/look/toured")
    measured(app)
    limit = {"kind": "cost", "value": 10, "share": 0.83, "state": "near", "told": []}
    page = browser.open(app, first=lambda p: p.route(
        re.compile(r"/api/usage(\?.*)?$"), lambda route: route.fulfill(json={**route.fetch().json(), "limit": limit})))
    p = page.page
    told = []
    p.on("request", lambda request: told.append(request.post_data_json) if request.url.endswith("/api/usage/told") else None)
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
