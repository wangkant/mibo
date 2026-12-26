"""The sidebar (app.js): only the person folds it, with its own button. Folded it keeps the agents' marks where they were, each
named beside it; a very small window shows its button alone, with a sign for what waits out of sight. How the page was left (the fold, the
messages read) is there at the app's next start, whose window has no storage of its own."""
from __future__ import annotations

import pytest
from harness.model import say
from harness.page import measured

from mibo.text import i18n

pytestmark = pytest.mark.browser

RAILED = "document.body.classList.contains('side-rail')"


def _started(app, browser, before: str = ""):
    """The page as a new start of the app shows it: nothing in the browser's own storage."""
    page = browser.open(app, width=1800, settle=False, before=before)
    page.page.wait_for_function("() => document.body && !document.body.classList.contains('starting')")
    page.settle()
    return page


def test_the_sidebar_is_as_it_was_left_after_a_restart(app, browser):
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
    back = p.locator(".setup-back")
    back.wait_for()
    assert back.locator(".pa-dot").is_hidden()
    # What came since is.
    app.post("/api/chat", {"text": "And high tide?"})
    p = _started(app, browser, at_settings).page
    p.locator(".setup-back .pa-dot").wait_for()
    assert p.locator(".setup-back").get_attribute("aria-label").endswith(i18n.t("app.unread", "en"))


def _with(change):
    """The list of chats as the app gives it, passed through `change` on its way to the page opened with this `first`."""
    def route(r) -> None:
        if r.request.method != "GET":
            r.fallback()
            return
        value = r.fetch().json()
        change(value)
        r.fulfill(json=value)
    return lambda p: p.route("**/api/chats", route)


def _agents(app, *names) -> None:
    app.post("/api/look/toured")
    measured(app)
    for name in names:
        app.post("/api/agents", {"name": name, "task": "Read what they paste."}, own_page=True)


MARKS = """() => [...document.querySelectorAll("#side-toggle, .who-face, .side-chat-open .agent-mark, #side-agent-new svg, #side-settings svg")]
  .map((node) => { const at = node.getBoundingClientRect(); return at.left + at.width / 2; })"""


def test_the_folded_sidebar_keeps_every_mark_in_its_place_and_names_it_beside_it(app, browser):
    _agents(app, "Flight finder", "Reviewer")
    page = browser.open(app, first=_with(lambda value: value["agents"][1].update(asking=True)))
    p = page.page
    waits = p.locator(".side-agent[data-run='asking'] .side-chat-open")
    waits.wait_for()
    at = p.evaluate(MARKS)
    assert at == [27.0] * 6, "one column of marks"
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
    assert beside["x"] == 58 and abs(beside["y"] + beside["height"] / 2 - row["y"] - row["height"] / 2) <= 1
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
    says = {"asking": False, "last": 0}

    def change(value) -> None:
        value["agents"][0]["asking"] = says["asking"]
        value["main"]["last"] = says["last"]

    def answers(p) -> None:
        _with(change)(p)
        p.route("**/api/window", lambda route: route.fulfill(json={
            "frameless": True, "maximized": False, "front": True, "figure": "mibo", "goto": "setup/about"}))
    page = browser.open(app, width=400, height=560, first=answers)
    p = page.page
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
    assert p.locator(".side .setup-back .pa-dot").is_visible()
    p.locator(".side .setup-back").click()
    toggle.click()
    assert p.locator(".side-agent[data-run='asking'] .side-when").is_visible()
    # A dialog as high as the window reaches over the bar, which moves the window only where nothing lies on it.
    p.locator(".side-agent").hover()
    p.locator(".side-agent .side-chat-more").click()
    p.locator("#agent-edit").click()
    drags = "(id) => getComputedStyle(document.getElementById(id)).getPropertyValue('app-region')"
    assert [p.evaluate(drags, one) for one in ("titlebar", "agent-form")] == ["drag", "no-drag"]
    p.keyboard.press("Escape")
    # An agent's empty chat has its mark over its name, both in the middle.
    p.locator(".side-agent .side-chat-open").click()
    p.locator(".chat-agent:visible .chat-hello .agent-mark").wait_for()
    mark, name = (p.locator(f".chat-agent:visible .chat-hello {one}").bounding_box() for one in (".agent-mark", "h1"))
    assert mark["y"] + mark["height"] <= name["y"] and abs(mark["x"] + mark["width"] / 2 - name["x"] - name["width"] / 2) <= 1
    p.locator("#side-main").evaluate("(node) => node.click()")
    toggle.click()
    p.keyboard.press("Escape")
    assert p.locator("#side-main").is_hidden() and sign.is_visible()
    # Wider, it is the strip of marks again.
    p.set_viewport_size({"width": 700, "height": 560})
    p.wait_for_function("() => document.querySelector('.stage').getBoundingClientRect().left === 54")
    sign.wait_for(state="hidden")
    assert page.errors == []


def test_a_newer_version_found_while_out_of_sight_is_a_line_over_settings(app, browser):
    _agents(app)
    page = browser.open(app)
    p = page.page
    row = p.locator("#side-update")
    assert row.is_hidden()
    # Found while the window was out of sight: read again as it comes back.
    p.route("**/api/state", lambda route: route.fulfill(
        json={**route.fetch().json(), "update": {"version": "9.9.9", "url": "https://example.com", "show": True}}))
    p.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    row.wait_for()
    assert row.inner_text() == i18n.t("app.newVersion", "en", v="9.9.9")
    # Not updated from here: how it is stands in Settings.
    row.click()
    p.locator(".setup-nav-item.active[data-part='about']").wait_for()
    page.settle()
    assert page.errors == []


def test_the_control_left_with_the_window_has_the_keyboard_when_the_window_is_back(app, browser):
    _agents(app, "Reviewer")
    # The app's own window: a browser's tab picks nothing by itself.
    page = browser.open(app, before="sessionStorage.setItem('mibo-frame', 'stand-in');")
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
