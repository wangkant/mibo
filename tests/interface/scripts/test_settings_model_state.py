"""Settings › Model (setup/model.js): the card says how the model in use stands now. A test that passed is this visit's
alone; a reply that failed since is told with its reason and what to do about it, until the model answers again."""
from __future__ import annotations

import pytest
from harness.model import fail, say
from harness.page import measured
from playwright.sync_api import expect

pytestmark = pytest.mark.browser


def _model(p) -> None:
    p.locator("#side-settings").click()
    p.locator('.setup-nav-item[data-part="model"]').click()
    p.locator(".mp-now .mp-state").wait_for()


def test_the_card_says_why_replies_fail_though_a_test_passed_before(app, model, browser, key_accepted):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app)
    p = page.page
    words = p.evaluate("paI18n.words('setup_model')")
    state = p.locator(".mp-now .mp-state")
    _model(p)
    p.locator(".mp-now .setup-links button").get_by_text(words["test"], exact=True).click()
    expect(state).to_have_text(words["tested"])
    # The key is taken back at the service, and a reply fails.
    model.script(fail(401))
    p.locator("#side-main").click()
    page.type("When is low tide?")
    p.locator(".chat-messages .notice").wait_for()
    _model(p)
    expect(state).to_have_text(words["states"]["key"])
    fix = p.locator(".mp-now .mp-fix")
    expect(fix.locator(".mp-fix-words")).to_have_text(words["fixes"]["key"])
    # The one next step is the button at the right; the others are links under it.
    assert p.locator(".mp-now .setup-button-primary").all_inner_texts() == [words["replaceKey"]]
    assert p.locator(".mp-now .setup-links button").all_inner_texts() == [words["changeModel"], words["changeService"], words["test"]]
    # A reply that comes ends it.
    model.script(say("At six."))
    p.locator("#side-main").click()
    page.type("When is low tide?")
    p.get_by_text("At six.").wait_for()
    p.locator(".chat-send:not(.stopping)").wait_for()
    _model(p)
    expect(state).to_have_text(words["states"]["ok"])
    expect(fix).to_be_hidden()
    assert page.errors == []
