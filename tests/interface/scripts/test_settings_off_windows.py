"""Settings on a Mac and on Linux: what runs on Windows alone is said to; a skill
with scripts says each is approved there as on Windows, General names the Dock or the tray and shows no switch that would
do nothing, and About says what macOS asks after an update.
The page is told its system by the browser's own name for it."""
from __future__ import annotations

import json

import pytest
from harness.page import measured

from mibo.text import i18n

pytestmark = pytest.mark.browser

AGENTS = {"mac": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15",
          "linux": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36", "windows": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}


@pytest.fixture
def settings(app, browser):
    app.post("/api/look/toured")
    measured(app)

    def opened(system: str, answers: dict | None = None):
        page = browser.open(app, lang="en", settle=False, before=(
            f"Object.defineProperty(navigator, 'userAgent', {{ get: () => {json.dumps(AGENTS[system])} }});"))

        def changed(fields):
            def answer(route):
                response = route.fetch()
                route.fulfill(response=response, body=json.dumps({**response.json(), **fields}), content_type="application/json")
            return answer
        for path, fields in (answers or {}).items():
            page.page.route(f"**/api/{path}", changed(fields))
        page.page.locator("#side-settings").click()
        return page

    return opened


def _part(page, name: str):
    page.page.locator(f'.setup-nav-item[data-part="{name}"]').click()
    return page.page.locator(".setup-section:visible")


@pytest.mark.parametrize("system", ["mac", "linux", "windows"])
def test_the_permission_mode_says_what_only_windows_has(settings, system):
    page, privacy, shell = settings(system), i18n.words("setup_privacy", "en"), i18n.words("setup_shell", "en")
    section = _part(page, "privacy")
    section.locator('[data-item="mode"] [aria-checked=true]').wait_for()
    here = system == "windows"
    said = section.locator('[data-item="mode"]').inner_text()
    assert (privacy["onlyWindows"] in said) == (not here)
    section.locator('[data-item="record"] > summary').click()
    record = section.locator('[data-item="record"]')
    record.locator(".setup-shell-log p").first.wait_for()
    said = record.inner_text()
    assert privacy["recordCommands"] in said.split("\n") and shell["logNone"] in said
    assert page.errors == [] and page.missing_words("en") == []


def test_on_a_mac_about_names_the_keychain(settings):
    about = i18n.words("setup_about", "en")
    page = settings("mac", {"runtime": {"how": "macos", "update": {"version": "99.0.0", "url": "https://mibo.example/v99"}}})
    updates = _part(page, "about").locator('[data-item="updates"]')
    # The version stands there first, the rest once the app's state is read.
    updates.locator("[role=status]:not(:empty)").wait_for()
    assert about["macKeys"] in updates.inner_text()
    assert page.errors == []


@pytest.mark.parametrize("system", ["mac", "linux", "windows"])
def test_closing_the_window_and_what_else_the_general_page_offers_are_the_systems_own(settings, system):
    words = i18n.words("setup_device", "en")
    page = settings(system, {"desk/shortcuts": {"login_supported": True, "login": "on"},
                             "runtime": {"canHide": True, "background": True},
                             "pet": {"available": system == "windows", "shown": True}})
    section = _part(page, "device")
    behind = section.locator('[data-item="background"]')
    behind.wait_for()
    assert behind.inner_text().strip() == words["bgTitle"]
    assert behind.locator("input").is_checked() and behind.locator("input").is_enabled()
    assert section.locator('[data-item="start"]').inner_text().strip() == words["startTitle"]
    page.settle()
    assert section.locator('[data-item="pet-shown"]').is_visible() is (system == "windows")
    # The first group of the page holds something on each.
    assert section.locator(".setup-options").first.locator(".setup-option-name").locator("visible=true").count() > 0
    assert page.errors == [] and page.missing_words("en") == []


def test_where_no_window_can_be_put_away_the_switch_says_what_it_needs(settings):
    page = settings("linux", {"runtime": {"canHide": False, "background": False}})
    behind = _part(page, "device").locator('[data-item="background"]')
    behind.wait_for()
    assert i18n.t("setup_device.bgOnlyWindow", "en") in behind.inner_text() and behind.locator("input").is_disabled()
    page.settle()


def test_elsewhere_about_names_no_keychain(settings):
    about = i18n.words("setup_about", "en")
    page = settings("windows", {"runtime": {"how": "installer"}})
    updates = _part(page, "about").locator('[data-item="updates"]')
    updates.locator("[role=status]:not(:empty)").wait_for()
    assert about["macKeys"] not in updates.inner_text()


@pytest.mark.parametrize("system", ["mac", "windows"])
def test_a_skill_with_scripts_says_that_each_is_approved(settings, system):
    words = i18n.words("setup_skills", "en")
    page = settings(system)
    p = page.page

    def scripted(route):
        response = route.fetch()
        body = response.json()
        for one in body["skills"]:
            one["needs"] = {"scripts": True, "tools": [], "runtimes": []}
            one["package"] = ""
        body["packages"] = []
        route.fulfill(response=response, body=json.dumps(body), content_type="application/json")
    p.route("**/api/skills/market", scripted)
    _part(page, "abilities")
    p.locator(".skm-grid:visible .skm-open").first.click()
    facts = p.locator(".setup-section-skills .skm-detail")
    facts.wait_for()
    assert words["cardCommand"] in facts.inner_text()
