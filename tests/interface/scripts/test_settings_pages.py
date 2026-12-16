"""Settings (setup.js and its sections under setup/) drawn by the page in each of the ten languages: every section
opens with no script error, and every word its scripts take is in that language's own catalog, so no screen
shows a key, an empty label or English in its place."""
from __future__ import annotations

import pytest
from harness.page import measured

from mibo.engine import appmap
from mibo.text import langs
from mibo.window import shortcut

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


def test_a_tool_that_needs_the_person_every_time_shows_the_mark_and_has_no_always_allow(app, browser):
    import json

    def tool(name, **flags):
        return {"name": name, "title": name, "description": "", "mode": "ask", "changed": False, "destructive": False,
                "hard": "", "requires_interaction": False, "group": "write", **flags}

    shown = {"servers": [{
        "name": "stub", "kind": "address", "command": "", "url": "https://mcp.example.com/mcp", "sse": False,
        "values": [], "disabled": False, "state": "connected", "error": "", "detail": "", "retry_in": 0, "cut": False,
        "write": "ask", "always_start": False, "folder": "", "signed_in": False, "signin_url": "", "need": "",
        "tools": [tool("plain"), tool("person", destructive=True, requires_interaction=True)]},
    ], "bad": [], "elevated": False, "runtimes": {}}
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, lang="en", settle=False)
    page.page.route("**/api/mcp", lambda route: route.fulfill(
        status=200, content_type="application/json", body=json.dumps(shown)) if route.request.method == "GET"
        else route.continue_())
    p = page.page
    p.locator("#side-settings").click()
    p.locator(".setup-nav-item[data-part=abilities]").click()
    p.locator(".setup-section-abilities .setup-segment[data-value=tools]").click()
    p.locator(".setup-section-tools .setup-mcp-server").wait_for()
    p.evaluate("for (const d of document.querySelectorAll('.setup-section-tools details')) d.open = true")
    rows = p.locator(".setup-section-tools .setup-mcp-server .setup-option", has=p.locator(".setup-segment[data-value=ask]"))
    marked = rows.filter(has=p.locator(".setup-help", has_text="Ask every time"))
    assert marked.count() == 1
    assert marked.locator(".setup-segment[data-value=always]").count() == 0
    assert rows.filter(has_text="plain").locator(".setup-segment[data-value=always]").count() == 1
    assert p.locator(".setup-section-tools").get_by_text("Connect only to servers from organizations you trust").count() == 1
    assert page.errors == []
