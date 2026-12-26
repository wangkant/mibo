"""Settings › Privacy & security (setup/privacy.js): a choice that lets the character do more says what it means and
waits for the person's yes in the middle of the window before anything is sent: the acting mode raised from off,
Windows' limits turned off or set to strong; a no sends nothing and the choice stays on what is kept, and one that
lets it do less is sent at once. Windows' limits are shown only on Windows."""
from __future__ import annotations

import json
import sys

import pytest
from harness.page import measured
from playwright.sync_api import expect

from mibo.safety import acting
from mibo.text import i18n

pytestmark = pytest.mark.browser


def open_privacy(app, browser):
    measured(app)
    app.post("/api/look/toured")
    page = browser.open(app, settle=False)
    page.page.locator("#side-settings").click()
    page.page.locator('.setup-nav-item[data-part="privacy"]').click()
    page.page.locator('[data-item="mode"] [aria-checked=true]').wait_for()
    page.settle()
    return page


def posts(page, strong_answer=None) -> list[dict]:
    """The changes the page sends to /api/shell, in order. A change to strong never reaches the app: it would bring
    up Windows' administrator prompt, so `strong_answer` answers it in the app's place."""
    sent = []

    def handle(route):
        body = json.loads(route.request.post_data or "{}") if route.request.method == "POST" else None
        if body is not None:
            sent.append(body)
        if body and body.get("limits") == "strong":
            return route.fulfill(status=400, json=strong_answer)
        return route.continue_()

    page.page.route(f"{page.app.url}/api/shell", handle)
    return sent


def mode_is(page, value: str) -> None:
    expect(page.page.locator('[data-item="mode"] [aria-checked=true]')).to_have_attribute("data-value", value)


def answer(page, title: str, yes: bool) -> None:
    box = page.page.locator("dialog.confirm")
    expect(box.locator(".confirm-title")).to_have_text(title)
    box.locator(".confirm-ok" if yes else ".confirm-btn:not(.confirm-ok)").click()
    expect(box).to_have_count(0)


def test_raising_the_mode_from_off_waits_for_the_persons_yes(app, browser):
    app.post("/api/shell", {"mode": "off"})
    page = open_privacy(app, browser)
    sent = posts(page)
    def choose(value: str) -> None:
        page.page.locator(f'[data-item="mode"] [data-value={value}]').click()

    mode_is(page, "off")
    choose("auto")
    # The choice stays on Off while the question stands, and goes back to the row that was pressed.
    mode_is(page, "off")
    answer(page, i18n.t("setup_privacy.modeAsk", "en"), yes=False)
    mode_is(page, "off")
    expect(page.page.locator('[data-item="mode"] [data-value=auto]')).to_be_focused()
    assert sent == [] and acting.Modes(app.workspace.desktop).mode() == "off"
    with page.page.expect_response(lambda r: r.url.endswith("/api/shell") and r.request.method == "POST"):
        choose("read")
        answer(page, i18n.t("setup_privacy.modeAsk", "en"), yes=True)
    mode_is(page, "read")
    # Lowering asks nothing.
    with page.page.expect_response(lambda r: r.url.endswith("/api/shell") and r.request.method == "POST"):
        choose("off")
    expect(page.page.locator("dialog.confirm")).to_have_count(0)
    assert sent == [{"mode": "read"}, {"mode": "off"}]
    assert page.errors == []


def test_windows_limits_show_only_on_windows_where_off_or_strong_waits_for_the_persons_yes(app, browser):
    page = open_privacy(app, browser)
    page.page.locator("[data-fold=advanced] > summary").click()
    limits = page.page.locator('[data-item="limits"] select')
    if sys.platform != "win32":
        # Elsewhere there are no Windows limits (shell/panel.py `limits`): their row is not shown.
        expect(limits).to_be_hidden()
        assert page.errors == []
        return
    sent = posts(page, strong_answer={"error": "hardening_cancelled"})
    expect(limits).to_have_value("standard")
    for level, title in (("off", "setup_shell.guardsOffAsk"), ("strong", "setup_shell.hardeningOnAsk")):
        limits.select_option(level)
        answer(page, i18n.t(title, "en"), yes=False)
        expect(limits).to_have_value("standard")
    assert sent == []
    # A yes to strong goes to Windows' administrator prompt; cancelled there, the limits stay as they were.
    with page.page.expect_response(lambda r: r.url.endswith("/api/shell") and r.request.method == "POST"):
        limits.select_option("strong")
        answer(page, i18n.t("setup_shell.hardeningOnAsk", "en"), yes=True)
    expect(page.page.locator('[data-item="limits"] .setup-error')).to_have_text(
        i18n.t("setup_shell.errors.hardening_cancelled", "en"))
    expect(limits).to_have_value("standard")
    with page.page.expect_response(lambda r: r.url.endswith("/api/shell") and r.request.method == "POST"):
        limits.select_option("off")
        answer(page, i18n.t("setup_shell.guardsOffAsk", "en"), yes=True)
    expect(limits).to_have_value("off")
    # Back up to standard asks nothing.
    with page.page.expect_response(lambda r: r.url.endswith("/api/shell") and r.request.method == "POST"):
        limits.select_option("standard")
    expect(page.page.locator("dialog.confirm")).to_have_count(0)
    expect(limits).to_have_value("standard")
    assert sent == [{"limits": "strong"}, {"limits": "off"}, {"limits": "standard"}]
    assert page.errors == []
