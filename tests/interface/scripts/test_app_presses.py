"""What the app's page sends with each ask: its token always, and its window's key whenever the window gave it one, so
that the app alone decides what only its own page may do (panels/page.py); and what that lets the person do in
Settings, in the app's own window."""
from __future__ import annotations

import pytest
from harness.app import TOKEN
from harness.page import measured
from harness.wait import until
from playwright.sync_api import expect

pytestmark = pytest.mark.browser


@pytest.mark.parametrize("frame", ["stand-in", ""])
def test_every_ask_of_the_page_carries_the_token_and_the_windows_key_when_there_is_one(app, browser, frame):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app)
    p = page.page
    p.evaluate("(frame) => frame ? sessionStorage.setItem('mibo-frame', frame) : sessionStorage.removeItem('mibo-frame')",
               frame)
    asked = {}
    p.on("request", lambda request: asked.setdefault(request.url.split("?")[0].rsplit("/api/", 1)[-1],
                                                      request.headers) if "/api/" in request.url else None)
    page.reload()
    p.locator(".chat-empty .chat-input:visible").wait_for()
    token = p.evaluate("() => sessionStorage.getItem('mibo-setup-token')")
    assert token
    sent = {"content-type": "application/json", "x-mibo-setup-token": token, **({"x-mibo-window": frame} if frame else {})}
    shown = {path: {k: v for k, v in asked[path].items() if k in ("content-type", "x-mibo-setup-token", "x-mibo-window")}
             for path in ("window", "state", "chats")}
    assert shown == {"window": sent, "state": sent, "chats": sent}
    assert page.errors == []


def _privacy(app, browser, key: str):
    """Settings › Privacy & security with the app's window there, in the window's own page (`key` "own") or in a tab."""
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, settle=False)
    p = page.page
    p.goto(f"{app.url}/?again#token={TOKEN}{key and '&frame=' + key}")
    p.locator("#side-settings").click()
    p.locator('.setup-nav-item[data-part="privacy"]').click()
    p.locator("[data-fold=advanced] > summary").click()
    p.locator('[data-item="guards"] select:enabled').wait_for()
    page.settle()
    return page


def _allow(p, site: str):
    """A site added as Always allow, as the person adds one; the app's answer."""
    rules = p.locator('[data-item="rules"]')
    if rules.get_attribute("open") is None:
        rules.locator("summary").first.click()
    add = p.locator(".setup-shell-add:has(> select)")
    add.locator("select").first.select_option("site")
    add.locator("input").fill(site)
    add.locator("select").last.select_option("allow")
    with p.expect_response(lambda r: r.url.endswith("/api/rules") and r.request.method == "POST") as told:
        rules.locator(".setup-acts button").first.click()
    return told.value


def _choose(p, value: str):
    with p.expect_response(lambda r: r.url.endswith("/api/guardset") and r.request.method == "POST") as told:
        p.locator('[data-item="guards"] select').select_option(value)
    return told.value


def test_in_its_own_window_settings_adds_a_rule_that_allows_and_gives_the_protection_back(app, app_window, browser):
    page = _privacy(app, browser, "own")
    p = page.page
    assert _allow(p, "github.com").status == 200
    (row,) = [row for row in app.get("/api/rules").json()["rows"] if row["kind"] == "site"]
    assert row["decision"] == "allow" and "github.com" in str(row)
    # Full protection for every model, and back to the one the model gives.
    assert _choose(p, "full").status == 200 and _choose(p, "model").status == 200
    expect(p.locator('[data-item="guards"] select')).to_have_value("model")
    assert app.get("/api/guardset").json()["choice"] == "model"
    assert page.errors == []


def test_of_two_protection_choices_the_later_one_shows_though_its_answer_comes_first(app, app_window, browser):
    page = _privacy(app, browser, "own")
    p = page.page
    first: list = []

    def answer(route) -> None:
        if route.request.method != "POST" or first:
            route.continue_()
        else:
            first.append((route, route.fetch()))
    p.route("**/api/guardset", answer)
    choose = p.locator('[data-item="guards"] select')
    choose.select_option("full")
    until(lambda: p.wait_for_timeout(20) or first, what="the first choice taken")
    assert _choose(p, "model").status == 200
    p.wait_for_function("() => window.__out() === 1")
    ((route, taken),) = first
    route.fulfill(response=taken)
    page.settle()
    expect(choose).to_have_value("model")
    assert app.get("/api/guardset").json()["choice"] == "model" and page.errors == []


def test_a_tab_beside_the_window_is_still_refused_what_allows_more(app, app_window, browser):
    page = _privacy(app, browser, "")
    p = page.page
    assert _allow(p, "github.com").status == 403
    assert not [row for row in app.get("/api/rules").json()["rows"] if row["kind"] == "site"]
    assert _choose(p, "full").status == 200 and _choose(p, "model").status == 403
    assert app.get("/api/guardset").json()["choice"] == "full"
    assert page.errors == []
