"""Settings (setup.js and its sections under setup/) drawn by the page in each of the ten languages: every section
opens with no script error, and every word its scripts take is in that language's own catalog, so no screen
shows a key, an empty label or English in its place."""
from __future__ import annotations

import pytest
from harness.page import measured

from mibo import appmap, langs, shortcut

pytestmark = pytest.mark.browser


def test_every_settings_section_draws_in_each_language_with_every_word_in_its_catalog(app, browser, monkeypatch):
    # Windows' answer about starting at sign-in as on a machine where Mibo does not: the device section draws the
    # same words on every machine, the one who runs the test's own Startup folder unread.
    monkeypatch.setattr(shortcut, "_powershell", lambda source: ("[]", ""))
    app.post("/api/look/toured")
    measured(app)
    pages = {code: browser.open(app, lang=code, settle=False) for code in langs.CODES}
    # Each section is built and drawn as it opens: all are opened in every language, then each page is read once
    # nothing is still being fetched.
    for page in pages.values():
        page.page.locator("#side-settings").click()
        page.page.locator(".setup-nav-item").first.wait_for()
        page.page.evaluate("for (const part of document.querySelectorAll('.setup-nav-item')) part.click()")
    lacking, sections = {}, {}
    for code, page in pages.items():
        page.settle()
        sections[code] = page.page.eval_on_selector_all(".setup-nav-item", "parts => parts.map((part) => part.dataset.part)")
        assert page.page.evaluate("document.documentElement.lang") == ("zh-CN" if code == "zh" else code)
        lacking[code] = page.missing_words(code)
        assert page.errors == [] and page.refused == [], code
    assert lacking == {code: [] for code in langs.CODES}
    # Every page the settings tool names, in its order (appmap.PAGES, setup.js ORDER), on every system.
    assert all(found == list(appmap.PAGES) for found in sections.values()), sections["en"]
