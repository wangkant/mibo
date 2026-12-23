"""Settings on a Mac and on Linux: what runs on Windows alone is said to, the record speaks of files, a skill with
scripts says they do not run there, start at sign-in names the Dock, and About says what macOS asks after an update.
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
def test_the_permission_mode_says_what_only_windows_has_and_the_record_speaks_of_files(settings, system):
    page, privacy, shell = settings(system), i18n.words("setup_privacy", "en"), i18n.words("setup_shell", "en")
    section = _part(page, "privacy")
    section.locator('[data-item="mode"] [aria-checked=true]').wait_for()
    here = system == "windows"
    assert (privacy["onlyWindows"] in section.locator('[data-item="mode"]').inner_text()) is not here
    section.locator('[data-item="record"] > summary').click()
    record = section.locator('[data-item="record"]')
    record.locator(".setup-shell-log p").first.wait_for()
    said = record.inner_text()
    assert privacy["recordCommands" if here else "recordFiles"] in said.split("\n")
    assert shell["logNone" if here else "logNoneFiles"] in said
    assert page.errors == [] and page.missing_words("en") == []


def test_on_a_mac_sign_in_names_the_dock_and_about_the_keychain(settings):
    device, about = i18n.words("setup_device", "en"), i18n.words("setup_about", "en")
    page = settings("mac", {"desk/shortcuts": {"login_supported": True, "login": "on"}, "runtime": {"how": "macos"}})
    start = _part(page, "device").locator('[data-item="start"]')
    start.wait_for()
    assert device["startTextMac"] in start.inner_text() and device["startText"] not in start.inner_text()
    updates = _part(page, "about").locator('[data-item="updates"]')
    # The version stands there first, the rest once the app's state is read.
    updates.locator("[role=status]:not(:empty)").wait_for()
    assert about["macKeys"] in updates.inner_text()
    assert page.errors == []


def test_elsewhere_sign_in_and_about_read_as_before(settings):
    device, about = i18n.words("setup_device", "en"), i18n.words("setup_about", "en")
    page = settings("windows", {"desk/shortcuts": {"login_supported": True, "login": "on"}, "runtime": {"how": "installer"}})
    start = _part(page, "device").locator('[data-item="start"]')
    start.wait_for()
    assert device["startText"] in start.inner_text()
    updates = _part(page, "about").locator('[data-item="updates"]')
    updates.locator("[role=status]:not(:empty)").wait_for()
    assert about["macKeys"] not in updates.inner_text()


@pytest.mark.parametrize("system", ["mac", "windows"])
def test_a_skill_with_scripts_says_whether_they_run_here(settings, system):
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
    p.locator(".setup-tabs-line .setup-segments:visible .setup-segment[data-value=market]").click()
    p.locator(".skm-pane:visible .skm-card-title").first.click()
    facts = p.locator(".skm-facts:visible")
    facts.wait_for()
    assert (words["noCommand"] in facts.inner_text()) is (system == "mac")
    assert (words["cardCommand"] in facts.inner_text()) is (system == "windows")
