"""Settings › Connections (sites.js): every press carries the page's token and its window's key, the key even when
the window has none, so the app tells a press of this page from one of any other."""
from __future__ import annotations

import pytest
from harness.page import measured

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
