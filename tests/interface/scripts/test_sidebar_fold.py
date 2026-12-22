"""The sidebar beside a web page (app.js): a page in front leaves the sidebar as it is; only the person folds it,
with its own button, and their fold stays when the page leaves. How the page was left (the fold, the chat put away
beside a page, the messages read) is there at the app's next start, whose window has no storage of its own."""
from __future__ import annotations

import pytest
from harness.model import say
from harness.page import measured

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
    page.page.wait_for_function("() => !document.body.classList.contains('starting')")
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
