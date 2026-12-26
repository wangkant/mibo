"""Settings › Model (setup/model.js): the card says how the model in use stands now. A test that passed is this visit's
alone; a reply that failed since is told with its reason and what to do about it, until the model answers again."""
from __future__ import annotations

import pytest
from harness.model import fail, say
from harness.page import measured
from playwright.sync_api import expect

from mibo.config import setup_wizard as sw
from mibo.model import abilities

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
    p.locator(".mp-now .setup-button").get_by_text(words["test"], exact=True).click()
    expect(state).to_have_text(words["tested"])
    # The key is taken back at the service, and a reply fails.
    model.script(fail(401))
    p.locator(".setup-back").click()
    page.type("When is low tide?")
    p.locator(".chat-messages .notice").wait_for()
    _model(p)
    expect(state).to_have_text(words["states"]["key"])
    fix = p.locator(".mp-now .mp-fix")
    expect(fix.locator(".mp-fix-words")).to_have_text(words["fixes"]["key"])
    # The one next step is the main button; another model or another service is a press away.
    assert p.locator(".mp-now .setup-button-primary").all_inner_texts() == [words["replaceKey"]]
    assert p.locator(".mp-now").get_by_role("button").all_inner_texts() == [words["changeModel"], words["replaceKey"], words["changeService"]]
    # A reply that comes ends it.
    model.script(say("At six."))
    p.locator(".setup-back").click()
    page.type("When is low tide?")
    p.get_by_text("At six.").wait_for()
    p.locator(".chat-send:not(.stopping)").wait_for()
    _model(p)
    expect(state).to_have_text(words["states"]["ok"])
    expect(fix).to_be_hidden()
    assert page.errors == []


@pytest.mark.parametrize("refusal, body, state", [
    (403, "unsupported_country_region_territory", "region"),
    (404, "Your account 2100000000 has not activated the model m.", "inactive"),
    (404, "No endpoints found matching your data policy", "privacy")])
def test_the_card_names_what_the_service_refused_the_reply_for(app, model, browser, refusal, body, state):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app)
    p = page.page
    model.script(fail(refusal, {"error": {"message": body}}))
    page.type("When is low tide?")
    p.locator(".chat-messages .notice").wait_for()
    words = p.evaluate("paI18n.words('setup_model')")
    assert p.evaluate("paI18n.words('chat')")[f"model_{state}"] in p.locator(".chat-messages .notice").inner_text()
    _model(p)
    expect(p.locator(".mp-now .mp-state")).to_have_text(words["states"][state])
    expect(p.locator(".mp-now .mp-fix-words")).to_have_text(words["fixes"][state])
    assert page.errors == []


def test_a_window_too_small_for_the_chat_is_not_called_connected(app, browser, key_accepted, monkeypatch):
    app.post("/api/look/toured")
    measured(app)
    given = [4096]

    async def served(url: str, model: str) -> int:
        return given[0]
    monkeypatch.setattr(abilities, "_served_window", served)
    page = browser.open(app)
    p = page.page
    page.type("Which files take up the most space?")
    p.locator(".chat-messages .notice").wait_for()
    words = p.evaluate("paI18n.words('setup_model')")
    _model(p)
    state, test = p.locator(".mp-now .mp-state"), p.locator(".mp-now .setup-button-primary")
    expect(state).to_have_text(words["states"]["window_small"])
    expect(p.locator(".mp-now .mp-fix-words")).to_have_text(words["fixes"]["window_small"])
    # A test does not pass it either, until the program gives it more.
    test.click()
    expect(state).to_have_text(words["states"]["window_small"])
    given[0] = 32768
    test.click()
    expect(state).to_have_text(words["tested"])
    assert page.errors == []


def test_a_test_that_gets_no_answer_in_time_says_so(app, browser, monkeypatch):
    app.post("/api/look/toured")
    measured(app)
    monkeypatch.setattr(sw, "probe_key", lambda *a, **kw: sw.Probe("u", 0, sw.LATE))
    page = browser.open(app)
    p = page.page
    _model(p)
    words = p.evaluate("paI18n.words('setup_model')")
    p.locator(".mp-now .setup-button").get_by_text(words["test"], exact=True).click()
    expect(p.locator(".mp-now .mp-fix-words")).to_have_text(words["errors"]["model_timeout"])
    assert page.errors == []
