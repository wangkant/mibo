"""The browser pane's own controls (browse.js and the scripts it mounts), their marks and their requests."""
from __future__ import annotations

import pytest
from harness.app import TOKEN
from harness.model import say
from harness.page import measured

pytestmark = pytest.mark.browser

OPEN = "paBrowse({ open: true, url: 'https://example.org/', title: 'Example' })"
FOCUSED = "() => document.activeElement?.dataset.act || document.activeElement?.className"


def _pane(app, browser, width=1200):
    """The app's page as its own window has it (its window's key kept), the pane open on a page."""
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, width=width)
    page.page.evaluate("sessionStorage.setItem('mibo-frame', 'stand-in')")
    page.reload()
    page.page.locator(".chat-empty .chat-input:visible").wait_for()
    # In front before the page opens over the chat, as when the person opens one from it.
    page.in_front()
    page.page.evaluate(OPEN)
    page.page.locator("section.browse").wait_for(state="visible")
    return page


def _asked(p, path):
    """The requests the page makes under /api/`path`, as (method, url, headers, body), as they go."""
    seen = []
    p.on("request", lambda request: seen.append((request.method, request.url, request.headers, request.post_data))
         if f"/api/{path}" in request.url else None)
    return seen


def test_the_arrow_keys_walk_the_menu_from_end_to_end_and_escape_gives_the_focus_back_to_its_button(app, browser):
    page = _pane(app, browser)
    p = page.page
    p.locator(".browse-more").click()
    p.locator(".browse-menu:not([hidden])").wait_for()
    shown = p.evaluate("[...document.querySelectorAll('.browse-menu button:not(:disabled)')].map((b) => b.dataset.act)")
    assert p.evaluate(FOCUSED) == shown[0], "the menu opens on its first button"
    p.keyboard.press("ArrowUp")
    assert p.evaluate(FOCUSED) == shown[-1], "up from the first goes round to the last"
    p.keyboard.press("ArrowDown")
    assert p.evaluate(FOCUSED) == shown[0], "down from the last goes round to the first"
    p.keyboard.press("ArrowDown")
    assert p.evaluate(FOCUSED) == shown[1]
    p.keyboard.press("Escape")
    assert p.locator(".browse-menu").is_hidden()
    assert p.evaluate("document.activeElement === document.querySelector('.browse-more')")
    assert page.errors == []


def test_every_request_of_the_pane_carries_the_token_and_the_window_s_key(app, browser):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app)
    p = page.page
    p.evaluate("sessionStorage.setItem('mibo-frame', 'stand-in')")
    seen = _asked(p, "browser/")
    page.reload()
    p.locator(".chat-empty .chat-input:visible").wait_for()
    p.evaluate(OPEN)
    p.locator("section.browse").wait_for(state="visible")
    # The suggestions are asked for as the person types in the address.
    p.locator(".browse-address").focus()
    with p.expect_request(lambda request: "/api/browser/suggest" in request.url):
        p.locator(".browse-address").fill("tide")
    asked = {(method, url.split("/api/")[1].split("?")[0]) for method, url, _, _ in seen}
    assert {("GET", "browser/acting"), ("GET", "browser/suggest"), ("POST", "browser/do")} <= asked, asked
    keys = {(h.get("x-mibo-setup-token"), h.get("x-mibo-window"), h.get("content-type")) for _, _, h, _ in seen}
    assert keys == {(TOKEN, "stand-in", "application/json")}
    assert page.errors == []


TABS = """paBrowse({ open: true, url: 'https://example.org/', title: 'Example', tab: 2, tabs: [
  { id: 1, url: 'https://www.shore.example/a', title: '' },
  { id: 2, url: 'https://example.org/', title: 'Example' },
  { id: 3, url: '', title: '', private: true },
], prompt: { kind: 'permission', what: ['camera'], host: 'shore.example', id: 2 } })"""
# Each mark as drawn: the classes of the svg (null for none) and how many shapes it holds.
MARK = "(sel) => [...document.querySelectorAll(sel)].map((s) => [s.getAttribute('class'), s.children.length])"


def test_the_tabs_and_a_site_s_question_draw_their_marks_and_answer_a_press(app, browser):
    page = _pane(app, browser)
    p = page.page
    done = _asked(p, "browser/do")
    p.evaluate(TABS)
    words = p.evaluate("paI18n.words('browse')")
    # A tab behind is its site's initial, the www. left off; the private one is the struck eye.
    assert p.locator(".browse-tabs-side .browse-tab-go").all_inner_texts() == ["S", ""]
    assert p.evaluate(MARK, ".browse-tab.private .browse-tab-go svg") == [[None, 3]]
    assert p.evaluate(MARK, ".browse-tab-x svg") == [[None, 1]] * 3
    assert [x.get_attribute("aria-label") for x in p.locator(".browse-tab-x").all()] == [words["closeTab"]] * 3
    # The site's question: its icon in the app's icon style, and one press answers it.
    strip = p.locator(".browse-prompt")
    strip.wait_for()
    assert p.evaluate(MARK, ".browse-prompt .browse-ask-icon svg") == [["i", 2]]
    assert [b.get_attribute("data-act") for b in strip.locator("button").all()] == ["once", "always", "no"]
    strip.locator("button[data-act='once']").click()
    p.wait_for_function("() => [...document.querySelectorAll('.browse-prompt button')].every((b) => b.disabled)")
    page.settle()
    assert any(body == '{"action":"allow_once","tab":2}' for _, _, _, body in done), done
    assert page.errors == []


RUN = """paBrowse({ operating: { task: 'sign in', steps: [
  { text: 'Opened the page', state: 'done' },
  { text: 'Pressed Sign in', state: 'failed', why: 'Not found' },
], card: { id: 'c1', kind: 'auto_sign_in', site: 'shore.example' } } })"""


def test_the_run_s_sign_in_card_says_when_its_answer_did_not_reach_the_run(app, browser):
    page = _pane(app, browser, width=1800)
    p = page.page
    p.route("**/api/signins/card", lambda route: route.fulfill(json={"ok": False}))
    p.evaluate(RUN)
    card = p.locator(".browse-run .browse-ask")
    card.wait_for()
    # Each step's mark, drawn bare; the card's icon in the app's icon style.
    assert p.evaluate(MARK, ".browse-step .browse-step-mark svg") == [[None, 1], [None, 1]]
    assert p.evaluate(MARK, ".browse-run .browse-ask-icon svg") == [["i", 2]]
    card.locator("button").first.click()
    gone = p.evaluate("paI18n.words('browse').col.signin.gone")
    card.locator(".browse-ask-told").get_by_text(gone).wait_for()
    # Its buttons, which can do nothing more, leave with the line, and the keys are in the message box.
    assert all(b.is_disabled() for b in card.locator(".browse-ask-buttons button").all())
    assert card.locator("button:visible").count() == 0
    assert p.evaluate("() => document.activeElement.matches('.chat-input')")
    assert page.errors == []


def test_the_zoom_tag_shows_as_the_zoom_changes_and_hides_once_it_has_stopped_changing(app, browser):
    page = _pane(app, browser)
    p = page.page
    # Stopped before the first zoom: an installed clock otherwise moves on with real time.
    p.clock.install()
    p.clock.pause_at(p.evaluate("() => Date.now()") + 1000)
    tag = p.locator(".browse-zoom")
    p.evaluate("paBrowse({ zoom: 110, zoom_show: true })")
    assert tag.is_visible() and tag.inner_text() == "110%"
    p.clock.run_for(1000)
    p.evaluate("paBrowse({ zoom: 120, zoom_show: true })")
    p.clock.run_for(1499)
    assert tag.is_visible() and tag.inner_text() == "120%"
    p.clock.run_for(1)
    assert tag.is_hidden()
    assert page.errors == []


CHIP = "() => [...document.querySelector('.browse-return').children].map((n) => n.className)"


def test_the_return_chip_draws_the_page_and_its_sound_and_its_presses_carry_the_token_and_the_window_s_key(
        app, browser):
    page = _pane(app, browser)
    p = page.page
    words = p.evaluate("paI18n.words('browse')")
    # Minimized while the page is muted: the page goes on behind the chip.
    p.evaluate("paBrowse({ hidden: true, sound: false, muted: true })")
    p.locator(".browse-return").wait_for()
    assert p.evaluate(CHIP) == ["browse-btn browse-sound", "browse-return-go", "browse-btn browse-return-close"]
    go = p.locator(".browse-return-go")
    assert go.evaluate("(n) => [...n.children].map((c) => c.tagName.toLowerCase())") == ["svg", "span"]
    assert go.inner_text() == "Example" and go.get_attribute("title") == f"{words['return']}\nhttps://example.org/"
    mute = p.locator(".browse-return .browse-sound")
    assert mute.get_attribute("aria-pressed") == "true"
    assert mute.get_attribute("aria-label") == mute.get_attribute("title") == words["unmute"]
    assert p.evaluate(MARK, ".browse-return .browse-sound svg") == [[None, 2]]
    close = p.locator(".browse-return-close")
    assert close.get_attribute("aria-label") == words["close"]
    done = _asked(p, "browser/do")
    with p.expect_request(lambda request: "/api/browser/do" in request.url):
        mute.click()
    with p.expect_request(lambda request: "/api/browser/do" in request.url):
        close.click()
    assert p.locator(".browse-return").is_hidden()
    assert [(method, url.split("/api/")[1], body) for method, url, _, body in done] == [
        ("POST", "browser/do", '{"action":"mute"}'), ("POST", "browser/do", '{"action":"close"}')]
    keys = {(h.get("x-mibo-setup-token"), h.get("x-mibo-window"), h.get("content-type")) for _, _, h, _ in done}
    assert keys == {(TOKEN, "stand-in", "application/json")}
    assert page.errors == []


WORKING = """paBrowse({ operating: { task: 'read', steps: [{ text: 'Opened the page', state: 'doing' }] } })"""
# What window/browser.py tells at every load, title and sound of the page.
TOLD = """paBrowse({ url: 'https://example.org/next', title: 'Next', back: true, forward: false, private: false,
  loading: true, sound: true, muted: false,
  operating: { task: 'read', steps: [{ text: 'Opened the page', state: 'done' }, { text: 'Reading', state: 'doing' }] } })"""


@pytest.mark.parametrize("button, action", [(".browse-run-actions .pa-btn-secondary", "op_stop"),
                                            (".browse-run-actions .pa-btn-ghost", "op_take"),
                                            (".browse-bar .browse-close", "close")])
def test_a_press_the_page_is_told_something_under_still_presses(app, model, browser, button, action):
    page = _pane(app, browser, width=1800)
    p = page.page
    # A chat with words in it: its box stands at the foot, where a step more leaves the buttons.
    model.script(say("Opening it."))
    page.type("Read this page")
    p.get_by_text("Opening it.").wait_for()
    p.locator(".chat-send:not(.stopping)").wait_for()
    p.evaluate(WORKING)
    done = _asked(p, "browser/do")
    at = p.locator(button).bounding_box()
    p.mouse.move(at["x"] + at["width"] / 2, at["y"] + at["height"] / 2)
    p.mouse.down()
    p.evaluate(TOLD)
    p.mouse.up()
    page.settle()
    assert f'{{"action":"{action}"}}' in [body for _, _, _, body in done]
    assert page.errors == []



def test_a_press_on_a_tab_behind_counts_though_the_page_in_front_goes_on_under_it(app, browser):
    page = _pane(app, browser)
    p = page.page
    p.evaluate(TABS)
    done = _asked(p, "browser/do")
    at = p.locator(".browse-tabs-side .browse-tab-go").first.bounding_box()
    p.mouse.move(at["x"] + at["width"] / 2, at["y"] + at["height"] / 2)
    p.mouse.down()
    # The page in front says something of itself; the tabs are as they were.
    p.evaluate(TABS.replace("open: true, ", "back: true, sound: true, muted: false, "))
    p.mouse.up()
    page.settle()
    assert '{"action":"tab_select","tab":1}' in [body for _, _, _, body in done]
    # A tab whose title came is drawn with it.
    p.evaluate(TABS.replace("title: '' },\n  { id: 2", "title: 'Shore' },\n  { id: 2"))
    assert p.locator(".browse-tabs-side .browse-tab-go").first.get_attribute("aria-label") == "Shore"
    assert page.errors == []


def test_the_mode_s_list_keeps_its_place_as_the_page_goes_on_and_the_chip_keeps_the_focus(app, browser):
    page = _pane(app, browser, width=1800)
    p = page.page
    p.evaluate(WORKING)
    mode = p.locator(".browse-mode")
    mode.focus()
    mode.evaluate("(node) => { window.moved = 0; new MutationObserver((all) => { for (const one of all)"
                  " if ([...one.removedNodes].includes(node)) window.moved += 1; })"
                  ".observe(node.parentElement, { childList: true }); }")
    p.evaluate(TOLD)
    p.locator(".browse-context-chip").get_by_text("Next", exact=True).wait_for()
    assert p.evaluate("[window.moved, document.activeElement.className]") == [0, "pa-select browse-mode"]
    p.locator(".browse-context-x").click()
    assert "browse-context-add" in p.evaluate(FOCUSED)
    p.locator(".browse-context-add").click()
    assert "browse-context-x" in p.evaluate(FOCUSED)
    assert page.errors == []


def test_the_run_s_foot_still_follows_the_run(app, browser):
    page = _pane(app, browser, width=1800)
    p = page.page
    p.evaluate(WORKING)
    shown = "() => [...document.querySelectorAll('.browse-run-actions button')].map((b) => b.textContent)"
    words = p.evaluate("paI18n.words('browse').col")
    assert p.evaluate(shown) == [words["take"], f"{words['stop']}Esc"]
    p.evaluate("paBrowse({ operating: { task: 'read', end: 'paused', steps: [] } })")
    assert p.evaluate(shown) == [words["goOnPaused"]]
    p.evaluate(WORKING)
    assert p.evaluate(shown) == [words["take"], f"{words['stop']}Esc"]
    assert page.errors == []


@pytest.mark.parametrize("contrast", ["none", "active"])
def test_the_address_not_typed_in_shows_the_site_alone_in_a_contrast_theme_too(app, browser, contrast):
    page = _pane(app, browser)
    p = page.page
    p.emulate_media(forced_colors=contrast)
    shown = """() => ["address", "where"].map((part) => { const style = getComputedStyle(document.querySelector(`.browse-${part}`));
      return style.opacity !== "0" && style.visibility === "visible"; })"""
    p.evaluate("document.querySelector('.browse-address').blur()")
    assert p.evaluate(shown) == [False, True]
    p.locator(".browse-field").click()
    assert p.evaluate(shown) == [True, False] and p.locator(".browse-address").input_value() == "https://example.org/"
    p.locator(".browse-address").evaluate("(node) => node.blur()")
    # A tab with no page yet says what the field is for.
    p.evaluate("paBrowse({ open: true, url: '', title: '' })")
    assert p.evaluate(shown)[0] and p.locator(".browse-address").get_attribute("placeholder")
    assert page.errors == []


def test_the_mark_of_a_button_that_is_on_stands_in_its_middle(app, browser):
    page = _pane(app, browser, width=1800)
    p = page.page
    p.locator(".browse-beside.on").wait_for()
    off = p.locator(".browse-beside").evaluate("""(node) => { const box = node.getBoundingClientRect(),
      mark = node.firstElementChild.getBoundingClientRect(); return box.left + box.right - mark.left - mark.right; }""")
    assert abs(off) <= 1 and page.errors == []


SKIP = """paBrowse({ operating: { task: 'read', steps: [{ text: 'Opened the page', state: 'doing' }], wait: { site: 'shore.example' },
  card: { kind: 'wait', id: 'c2', site: 'shore.example', say: 'Sign in', wall: 'signin', go: 'Go', pass: 'Skip' } } })"""


@pytest.mark.parametrize("told, button", [
    (SKIP, ".browse-run .browse-ask button"), (WORKING, ".browse-run-actions .pa-btn-secondary"),
    (WORKING, ".browse-run-actions .pa-btn-ghost"), (TABS, ".browse-prompt button[data-act='no']")])
def test_a_press_that_takes_its_own_button_away_leaves_the_keys_in_the_message_box(app, browser, told, button):
    page = _pane(app, browser, width=1800)
    p = page.page
    p.evaluate(told)
    p.locator(button).click()
    assert p.evaluate("() => document.activeElement.matches('.chat-input')") and page.errors == []
