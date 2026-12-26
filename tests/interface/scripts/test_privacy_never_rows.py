"""Settings › Privacy & security (setup/privacy.js): the never lists are read from the row's {language: text} map in
the page's language, and fall back to English where the producer sent no text for it."""
from __future__ import annotations

import json
import sys

import pytest
from harness.page import measured
from harness.skips import WINDOWS_ONLY
from playwright.sync_api import expect

pytestmark = [pytest.mark.browser,
              pytest.mark.skipif(sys.platform != "win32", reason=WINDOWS_ONLY)]

COMMAND_ROWS = [{"en": "Delete a folder", "de": "Einen Ordner löschen"}, {"en": "Only English", "zh": "仅中文"}]
PROGRAM_ROWS = [{"en": "Close a program", "de": "Ein Programm schließen"}]


def _patch(route, rows):
    response = route.fetch()
    body = response.json()
    body["never"] = rows
    route.fulfill(response=response, body=json.dumps(body), content_type="application/json")


def test_the_never_lists_read_the_page_language_with_english_for_a_row_without_it(app, browser):
    measured(app)
    app.post("/api/look/toured")
    page = browser.open(app, lang="de", width=1200, settle=False)
    page.page.route("**/api/shell", lambda route: _patch(route, COMMAND_ROWS))
    page.page.route("**/api/programs", lambda route: _patch(route, PROGRAM_ROWS))
    page.page.locator("#side-settings").click()
    page.page.locator('.setup-nav-item[data-part="privacy"]').click()
    page.page.locator('[data-item="rules"] > summary').click()
    page.page.locator('[data-item="never"] > summary').click()
    commands = page.page.locator(".setup-shell-never").first
    commands.locator("li").first.wait_for()
    assert commands.locator("li").all_text_contents() == ["Einen Ordner löschen", "Only English"]
    assert page.page.locator(".setup-shell-never").nth(1).locator("li").all_text_contents() == ["Ein Programm schließen"]
    assert page.errors == []


def test_the_never_lists_are_read_again_when_the_protection_level_changes(app, browser):
    measured(app)
    app.post("/api/look/toured")
    page = browser.open(app, lang="en", settle=False)
    p, rows = page.page, [{"en": "Under automatic"}]
    p.route("**/api/programs", lambda route: _patch(route, rows))
    p.locator("#side-settings").click()
    p.locator('.setup-nav-item[data-part="privacy"]').click()
    page.settle()
    for fold in ("rules", "never"):
        p.locator(f'[data-item="{fold}"] > summary').click()
    listed = p.locator(".setup-shell-never").nth(1).locator("li")
    expect(listed).to_have_text(["Under automatic"])
    rows[:] = [{"en": "Always strict"}]
    p.locator('[data-fold="advanced"] > summary').click()
    p.locator('[data-item="guards"] select').select_option("full")
    expect(listed).to_have_text(["Always strict"])
    assert page.errors == []
