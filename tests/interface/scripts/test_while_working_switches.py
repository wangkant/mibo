"""Settings › General: the two switches of a task left running, a notification when a reply finishes and the computer
kept awake (setup/device.js, panels/runtime.py), drawn on and saved as they are pressed."""
from __future__ import annotations

import pytest
from harness.page import measured
from playwright.sync_api import expect

pytestmark = pytest.mark.browser


def test_each_switch_starts_on_and_is_saved_when_pressed(app, browser):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, lang="en")
    p = page.page
    p.locator("#side-settings").click()
    p.locator(".setup-nav-item[data-part=device]").click()
    for switch, key in (("#setup-switch-notify-done", "notifyDone"), ("#setup-switch-awake", "awake")):
        expect(p.locator(switch)).to_be_checked()
        p.locator(switch).click()
        expect(p.locator(switch)).not_to_be_checked()
        expect(p.locator(switch)).to_be_enabled()
        assert app.get("/api/runtime").json()[key] is False
    expect(p.get_by_text("Notify when a reply is ready")).to_be_visible()
    expect(p.get_by_text("Keep the computer awake while working")).to_be_visible()
    assert page.errors == []
