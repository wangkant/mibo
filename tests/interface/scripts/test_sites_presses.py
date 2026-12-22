"""Settings › Connections (sites.js): every press carries the page's token and its window's key, the key even when
the window has none, so the app tells a press of this page from one of any other; and a site is browsed in the
background with the person's account only after they were told what that risks and said yes."""
from __future__ import annotations

import types

import pytest
from harness.page import measured
from harness.wait import until

from mibo.text import i18n
from mibo.web import signin
from mibo.window import signwatch

pytestmark = pytest.mark.browser

# The headers of every sign-in press, as the page hands them to fetch.
PRESSES = """
window.__presses = [];
const fetched = window.fetch;
window.fetch = (url, init = {}, ...rest) => {
  if (String(url).startsWith("/api/signins")) window.__presses.push(JSON.stringify(init.headers));
  return fetched(url, init, ...rest);
};
"""


def test_a_sign_in_press_carries_the_token_and_the_window_key(app, browser):
    measured(app)
    app.post("/api/look/toured")
    page = browser.open(app, settle=False, before=PRESSES)
    p = page.page
    p.locator("#side-settings").click()
    p.locator('.setup-nav-item[data-part="connect"]').click()
    p.locator(".sites-list").wait_for(state="attached")
    page.settle()
    token = p.evaluate("() => sessionStorage.getItem('mibo-setup-token')")
    assert token and p.evaluate("() => sessionStorage.getItem('mibo-frame')") is None
    sent = p.evaluate("() => window.__presses")
    assert sent and set(sent) == {
        f'{{"Content-Type":"application/json","X-Mibo-Setup-Token":"{token}","X-Mibo-Window":""}}'}


def test_a_sites_feed_stays_unread_until_the_person_was_told_the_risk_and_agreed(app, app_window, browser, monkeypatch):
    measured(app)
    app.post("/api/look/toured")
    # The window's browser, whose sign-ins cannot be read here: the site is signed in as the app keeps it.
    monkeypatch.setattr(signwatch.Profile, "names", lambda profile: None)
    app_window.pane, app_window.browse_do = types.SimpleNamespace(), lambda action, tab=0: True
    desktop = app.home / "runtime" / "desktop"
    signin.became(desktop, "https://www.douyin.com/", "signin")
    page = browser.open(app, "/", before="sessionStorage.setItem('mibo-frame', 'own')")
    p = page.page
    p.locator("#side-settings").click()
    p.locator('.setup-nav-item[data-part="connect"]').click()
    p.locator(".sites-list").wait_for()
    p.locator(".sites-list button", has_text="Douyin").first.click()
    switch = p.locator(".sites-sheet[open] .sites-choice", has_text=i18n.t("sites.choices.background.name", "en")).locator("input")
    ask = p.locator("dialog.confirm[open]")
    switch.click()
    assert ask.locator(".confirm-text").inner_text() == i18n.t("setup_privacy.feedWarn", "en")
    assert not switch.is_checked()
    ask.locator(".confirm-btn").first.click()
    page.settle()
    assert not switch.is_checked() and not signin.background(desktop, "https://www.douyin.com/")
    switch.click()
    ask.locator(".confirm-ok").click()
    until(lambda: signin.background(desktop, "https://www.douyin.com/"), 10, 0.05, "the feed read")
    p.wait_for_function("(name) => [...document.querySelectorAll('.sites-sheet[open] .sites-choice')]"
                        ".some((one) => one.textContent.includes(name) && one.querySelector('input').checked)",
                        arg=i18n.t("sites.choices.background.name", "en"))
    assert page.errors == []
