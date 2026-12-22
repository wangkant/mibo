"""The page opened with a one-time code (app/running.py open_page) spends it and goes on as with the token: nothing of
the code stays in the address, and a code spent already opens no chat."""
from __future__ import annotations

from harness.app import TOKEN
from harness.page import measured

from mibo.store.appfiles import CODE_ROUTE


def test_the_page_spends_its_code_and_opens_as_with_the_token(app, browser):
    measured(app)
    page = browser.open(app)
    page.page.evaluate("sessionStorage.clear()")
    code = app.post(CODE_ROUTE).json()["code"]
    for spent in (False, True):
        page.page.goto("about:blank")
        page.page.goto(f"{app.url}/#code={code}")
        page.page.wait_for_url(f"{app.url}/")
        if not spent:
            page.page.locator(".chat-input:visible").wait_for()
            assert page.page.evaluate("sessionStorage.getItem('mibo-setup-token')") == TOKEN and page.errors == []
            page.page.evaluate("sessionStorage.clear()")
    page.settle()
    assert page.page.evaluate("sessionStorage.getItem('mibo-setup-token')") is None
    assert page.page.locator(".chat-input:visible").count() == 0
