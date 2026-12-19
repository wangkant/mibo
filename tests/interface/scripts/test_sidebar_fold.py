"""The sidebar beside a web page (app.js): a page in front leaves the sidebar as it is; only the person folds it,
with its own button, and their fold stays when the page leaves."""
from __future__ import annotations

import pytest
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
    assert p.evaluate("localStorage.getItem('mibo-side')") == "collapsed"
    assert page.errors == [] and page.refused == []
