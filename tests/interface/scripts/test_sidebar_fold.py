"""The sidebar beside a web page (app.js): a page in front leaves the sidebar as it is; only the person folds it,
with its own button, and their fold stays when the page leaves. Folded it keeps the agents' marks where they were, each
named beside it; a very small window shows its button alone, with a sign for what waits out of sight. How the page was left (the fold, the chat put away
beside a page, the messages read) is there at the app's next start, whose window has no storage of its own."""
from __future__ import annotations

import pytest
from harness.model import say
from harness.page import measured

from mibo.text import i18n

pytestmark = pytest.mark.browser

RAILED = "document.body.classList.contains('side-rail')"


def test_a_page_in_front_leaves_the_sidebar_as_the_person_has_it(app, browser):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, width=1800)
    p = page.page
    p.evaluate("sessionStorage.setItem('mibo-frame', 'stand-in')")
    page.reload()
    p.locator(".chat-empty .chat-input:visible").wait_for()
    assert p.evaluate(RAILED) is False
    p.evaluate("paBrowse({ open: true, url: 'https://example.org/', title: 'Example' })")
    p.wait_for_function("() => document.body.classList.contains('beside')")
    assert p.evaluate(RAILED) is False, "the page opens and the sidebar stays whole"
    side, chat = p.evaluate("""() => [document.getElementById('side').getBoundingClientRect().width,
                                      document.getElementById('chat-view').getBoundingClientRect().left]""")
    assert side > 200 and chat >= side
    # Their own fold, with a page in front, is kept after the page has left.
    p.locator("#side-toggle").click()
    assert p.evaluate(RAILED) is True
    p.evaluate("paBrowse({ open: false })")
    p.locator("section.browse").wait_for(state="hidden")
    assert p.evaluate(RAILED) is True
    assert page.errors == [] and page.refused == []


def _started(app, browser, before: str = ""):
    """The page as a new start of the app shows it: nothing in the browser's own storage."""
    page = browser.open(app, width=1800, settle=False, before=before)
    page.page.wait_for_function("() => document.body && !document.body.classList.contains('starting')")
    page.settle()
    return page


def test_the_sidebar_and_the_chat_beside_a_page_are_as_they_were_left_after_a_restart(app, browser):
    app.post("/api/look/toured")
    measured(app)
    page = _started(app, browser)
    page.page.locator("#side-toggle").click()
    assert page.page.evaluate(RAILED) is True
    page.settle()
    page = _started(app, browser)
    assert page.page.evaluate(RAILED) is True
    page.page.locator("#side-toggle").click()
    page.settle()
    assert _started(app, browser).page.evaluate(RAILED) is False
    # The chat put away beside a page stays away the next time a page opens.
    beside = "() => document.body.classList.contains('beside')"
    for left in (True, False):
        page = _started(app, browser)
        p = page.page
        p.evaluate("sessionStorage.setItem('mibo-frame', 'stand-in')")
        page.reload()
        p.evaluate("paBrowse({ open: true, url: 'https://example.org/', title: 'Example' })")
        assert p.evaluate(beside) is left
        if left:
            p.locator(".browse-beside").click()
            assert p.evaluate(beside) is False
            page.settle()
        assert page.errors == []


def test_messages_read_before_a_restart_are_not_counted_as_new(app, model, browser):
    app.post("/api/look/toured")
    measured(app)
    model.script(say("Low tide at six."), say("High tide at noon."))
    page = _started(app, browser)
    p = page.page
    # The count is kept a moment after the last message: that moment is given by the clock.
    p.clock.install()
    page.type("When is low tide?")
    p.get_by_text("Low tide at six.").wait_for()
    p.locator(".chat-send:not(.stopping)").wait_for()
    with p.expect_response("**/api/page"):
        p.clock.run_for(1000)
    # Left open, it would go on reading what comes.
    p.close()
    # The app opened at Settings from the pet's menu: the main chat has not been drawn.
    at_settings = "sessionStorage.setItem('mibo-goto', 'setup/language');"
    p = _started(app, browser, at_settings).page
    p.locator("#side-main-name").wait_for()
    assert p.locator("#side-count").is_hidden()
    # What came since is.
    app.post("/api/chat", {"text": "And high tide?"})
    p = _started(app, browser, at_settings).page
    p.locator("#side-count:not([hidden])").wait_for()
    assert p.locator("#side-count").inner_text() == "2"


def _with(p, change) -> None:
    """The list of chats as the app gives it, passed through `change` on its way to the page."""
    def route(r) -> None:
        if r.request.method != "GET":
            r.fallback()
            return
        value = r.fetch().json()
        change(value)
        r.fulfill(json=value)
    p.route("**/api/chats", route)


def _agents(app, *names) -> None:
    app.post("/api/look/toured")
    measured(app)
    for name in names:
        app.post("/api/agents", {"name": name, "task": "Read what they paste."}, own_page=True)


MARKS = """() => [...document.querySelectorAll("#side-toggle, .who-face, .side-chat-open .agent-mark, #side-agent-new svg, #side-settings svg")]
  .map((node) => { const at = node.getBoundingClientRect(); return at.left + at.width / 2; })"""


def test_the_folded_sidebar_keeps_every_mark_in_its_place_and_names_it_beside_it(app, browser):
    _agents(app, "Flight finder", "Reviewer")
    page = browser.open(app)
    p = page.page
    _with(p, lambda value: value["agents"][1].update(asking=True))
    page.reload()
    waits = p.locator(".side-agent[data-run='asking'] .side-chat-open")
    waits.wait_for()
    at = p.evaluate(MARKS)
    assert at == [34.0] * 6, "one column of marks"
    assert waits.get_attribute("title") == f"Reviewer · {i18n.t('petline.asked', 'en')}"
    p.locator("#side-toggle").click()
    assert p.evaluate(RAILED) is True and p.evaluate(MARKS) == at
    # Told by its shape on the mark, and by a name beside it: one, not the browser's own too.
    assert p.locator(".side-agent[data-run='asking'] .run-badge").is_visible()
    tip = p.locator(".side-tip")
    waits.hover()
    tip.wait_for()
    assert tip.inner_text().split("\n") == ["Reviewer", i18n.t("petline.asked", "en")]
    assert waits.get_attribute("title") == ""
    beside, row = tip.bounding_box(), waits.bounding_box()
    assert beside["x"] == 64 and abs(beside["y"] + beside["height"] / 2 - row["y"] - row["height"] / 2) <= 1
    # Read out by its words, which are out of sight only.
    assert p.get_by_role("button", name=f"Reviewer {i18n.t('petline.asked', 'en')}").count() == 1
    assert p.get_by_role("button", name=i18n.t("app.settings", "en"), exact=True).count() == 1
    p.mouse.move(700, 400)
    tip.wait_for(state="hidden")
    # The keyboard brings it too.
    page.in_front()
    p.locator("#side-main").focus()
    p.keyboard.press("Tab")
    tip.wait_for()
    assert tip.inner_text() == "Flight finder"
    # Escape puts it away where it covers something.
    p.keyboard.press("Escape")
    tip.wait_for(state="hidden")
    p.keyboard.press("Tab")
    tip.wait_for()
    p.locator("#side-toggle").click()
    tip.wait_for(state="hidden")
    assert p.evaluate(RAILED) is False and page.errors == []


def test_a_very_small_window_shows_the_sidebars_button_alone_with_a_sign_for_what_waits(app, browser):
    _agents(app, "Reviewer")
    app.post("/api/agents/chat", {"id": app.get("/api/agents").json()["agents"][0]["id"]})
    page = browser.open(app, width=400, height=560)
    p = page.page
    says = {"asking": False, "last": 0}

    def change(value) -> None:
        value["agents"][0]["asking"] = says["asking"]
        value["main"]["last"] = says["last"]
    _with(p, change)
    p.route("**/api/window", lambda route: route.fulfill(json={
        "frameless": True, "maximized": False, "front": True, "figure": "mibo", "goto": "setup/about"}))
    page.reload()
    p.locator("body.frameless").wait_for()
    toggle, sign = p.locator("#side-toggle"), p.locator("#side-toggle-badge")
    opens = i18n.t("app.sideOpen", "en")
    assert sign.is_hidden() and toggle.get_attribute("aria-label") == opens
    # Nothing but it in the page's corner, and every button of the window inside the window.
    assert p.evaluate("document.querySelector('.stage').getBoundingClientRect().left") == 0
    assert p.locator("#side-main").is_hidden() and p.locator("#side-settings").is_hidden()
    close = p.locator("#window-close").bounding_box()
    assert close["x"] + close["width"] == 400 and close["width"] == 46
    for change_, name, words in (({"last": 3}, "new", "app.unread"), ({"asking": True}, "asking", "petline.asked")):
        says.update(change_)
        p.evaluate("window.paChats()")
        p.locator(f"#side-toggle-badge[data-run='{name}']").wait_for()
        assert toggle.get_attribute("aria-label") == f"{opens} · {i18n.t(words, 'en')}"
    # Opened, it lies whole over the page, and says itself what the sign stood for.
    toggle.click()
    assert p.locator("#side").evaluate("(node) => node.offsetWidth") == 264 and sign.is_hidden()
    # Settings is open: its way back carries the sign.
    assert p.locator(".side .setup-back .run-badge[data-run='asking']").is_visible()
    # The sign hangs over its mark's corner, and is not cut there.
    assert p.locator(".side .setup-back .side-slot").evaluate("(node) => getComputedStyle(node).overflow") == "visible"
    p.locator(".side .setup-back").click()
    toggle.click()
    assert p.locator(".side-agent[data-run='asking'] .side-state").is_visible()
    # A dialog as high as the window reaches over the bar, which moves the window only where nothing lies on it.
    p.locator("#side-agent-new").click()
    drags = "(id) => getComputedStyle(document.getElementById(id)).getPropertyValue('app-region')"
    assert [p.evaluate(drags, one) for one in ("titlebar", "agent-form")] == ["drag", "no-drag"]
    p.keyboard.press("Escape")
    # An agent's empty chat has its mark over its name, both at the text's edge.
    p.locator(".side-agent .side-chat-open").click()
    p.locator(".chat-agent:visible .chat-hello .agent-mark").wait_for()
    mark, name = (p.locator(f".chat-agent:visible .chat-hello {one}").bounding_box() for one in (".agent-mark", "h1"))
    assert mark["y"] + mark["height"] <= name["y"] and abs(mark["x"] - name["x"]) <= 1
    p.locator("#side-main").evaluate("(node) => node.click()")
    toggle.click()
    p.keyboard.press("Escape")
    assert p.locator("#side-main").is_hidden() and sign.is_visible()
    # Wider, it is the strip of marks again.
    p.set_viewport_size({"width": 700, "height": 560})
    p.wait_for_function("() => document.querySelector('.stage').getBoundingClientRect().left === 68")
    sign.wait_for(state="hidden")
    assert page.errors == []


def test_a_newer_version_is_said_over_settings_and_opens_where_it_is_installed(app, browser):
    _agents(app)
    page = browser.open(app)
    p = page.page
    row = p.locator("#side-update")
    assert row.is_hidden()
    # Found while the window was out of sight: read again as it comes back.
    p.route("**/api/state", lambda route: route.fulfill(
        json={**route.fetch().json(), "update": {"version": "9.9.9", "url": "https://example.com"}}))
    p.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    row.wait_for()
    assert row.inner_text() == i18n.t("app.newVersion", "en", v="9.9.9")
    row.click()
    p.locator(".setup-nav-item.active[data-part='about']").wait_for()
    page.settle()
    assert page.errors == []


def test_the_control_left_with_the_window_has_the_keyboard_when_the_window_is_back(app, browser):
    _agents(app, "Reviewer")
    page = browser.open(app)
    page.in_front()
    p = page.page
    held = "() => document.activeElement.id"
    # The window's own events, as the browser sends them: its focus first, then the control's.
    p.locator("#side-main").focus()
    p.evaluate("""() => { window.dispatchEvent(new Event("blur")); window.dispatchEvent(new Event("focus"));
      document.activeElement.dispatchEvent(new FocusEvent("focusin", { bubbles: true })); }""")
    assert p.evaluate(held) == "side-main"
    # One the system picks by itself still lets it go.
    p.evaluate("""() => { window.dispatchEvent(new Event("blur")); window.dispatchEvent(new Event("focus"));
      document.getElementById("side-settings").focus(); }""")
    assert p.evaluate(held) == "" and page.errors == []
