"""Settings › About's licences row (setup/about.js): beside the link to this version's notice, a fold that shows the
licences of the software this copy carries, read from the app the first time it opens (GET /api/runtime/notices)."""
from __future__ import annotations

import pytest
from harness.page import measured

from mibo.text import i18n

pytestmark = pytest.mark.browser


def _licences(app, browser, lang: str):
    measured(app)
    app.post("/api/look/toured")
    page = browser.open(app, lang=lang, settle=False)
    page.page.locator("#side-settings").click()
    page.page.locator('.setup-nav-item[data-part="about"]').click()
    row = page.page.locator('.setup-section-about [data-item="licences"]')
    row.wait_for()
    page.settle()
    return page, row


@pytest.mark.parametrize("lang", ["en", "zh"])
def test_the_third_party_notices_open_in_the_row_with_the_text_this_copy_carries(app, browser, lang):
    page, row = _licences(app, browser, lang)
    fold = page.page.locator(".setup-section-about details.setup-fold")
    summary = fold.locator(".setup-fold-summary")
    assert summary.inner_text().strip() == i18n.words("licences", lang)["thirdParty"]
    # The notice of this version stays the row's one link.
    assert row.locator("a").count() == 1
    assert fold.locator("pre").is_hidden()
    summary.click()
    text = fold.locator("pre.setup-shell-pre")
    text.wait_for()
    assert text.inner_text().startswith("mibo ") and "\nPython " in text.inner_text()
    assert fold.locator(".setup-error").is_hidden()
    assert page.errors == [] and page.refused == [] and page.missing_words(lang) == []


def test_notices_that_cannot_be_read_say_so_and_are_asked_again_on_the_next_open(app, browser):
    page, _ = _licences(app, browser, "en")
    page.page.route("**/api/runtime/notices", lambda route: route.fulfill(status=500, body="{}"))
    fold = page.page.locator(".setup-section-about details.setup-fold")
    summary = fold.locator(".setup-fold-summary")
    summary.click()
    error = fold.locator(".setup-error")
    error.wait_for()
    assert error.inner_text() == i18n.words("licences", "en")["thirdPartyFailed"]
    page.page.unroute("**/api/runtime/notices")
    summary.click()
    summary.click()
    fold.locator("pre.setup-shell-pre").wait_for()
    assert error.is_hidden()
    assert page.errors == [] and page.refused == []
