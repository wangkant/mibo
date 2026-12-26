"""Settings › About's licences (setup/about.js): two links, the licence of this version and the notices of the software it
carries, which open as a document of their own in the system's text program (POST /api/runtime/notices)."""
from __future__ import annotations

import pytest
from harness.page import measured
from playwright.sync_api import expect

from mibo.system import shown
from mibo.text import i18n

pytestmark = pytest.mark.browser


@pytest.mark.parametrize("lang", ["en", "zh"])
def test_a_press_opens_the_third_party_notices_and_one_that_cannot_says_so(app, browser, monkeypatch, lang):
    opened, refused = [], [True]

    def open_path(path) -> None:
        if refused.pop() if refused else False:
            raise OSError("no program opens it")
        opened.append(path)
    monkeypatch.setattr(shown, "open_path", open_path)
    measured(app)
    app.post("/api/look/toured")
    page = browser.open(app, lang=lang, settle=False)
    p = page.page
    p.locator("#side-settings").click()
    p.locator('.setup-nav-item[data-part="about"]').click()
    row = p.locator('.setup-section-about [data-item="licences"]')
    words = i18n.words("licences", lang)
    # The licence of this version is the row's one link, and no text of a licence stands on the page.
    expect(row.locator("a")).to_have_text([i18n.t("setup_about.licences", lang)])
    assert p.locator(".setup-section-about pre").count() == 0
    press = row.get_by_role("button", name=words["thirdParty"])
    press.click()
    expect(row.locator(".setup-error")).to_have_text(words["thirdPartyFailed"])
    press.click()
    expect(row.locator(".setup-error")).to_be_hidden()
    page.settle()
    (path,) = opened
    text = path.read_text(encoding="utf-8")
    assert path.suffix == ".txt" and text.startswith("mibo ") and "\nPython " in text
    assert page.errors == [] and page.missing_words(lang) == []
