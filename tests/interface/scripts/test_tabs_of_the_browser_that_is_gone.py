"""The line that says the built-in browser is gone (app/pastbrowser.py, chatthread.js, linkcard.js): each tab that was open in it
is one row that opens it in the person's own browser; and its data, still on this device, goes at a press here or in Settings ›
General, after one question a no to which deletes nothing."""
from __future__ import annotations

import pytest
from harness.page import measured

from mibo.app import pastbrowser
from mibo.text import i18n

pytestmark = pytest.mark.browser

TABS = [{"url": "https://shore.example/tides", "title": "Tides"}, {"url": "https://town.example/", "title": ""}]


def test_each_tab_is_a_row_that_leads_to_its_page(app, browser):
    app.post("/api/look/toured")
    measured(app)
    app.workspace._append([{"role": "assistant", "text": i18n.t("chat.pastTabs", "en"), "tabs": TABS}])
    page = browser.open(app)
    rows = page.page.locator(".line .links a.lk")
    rows.first.wait_for()
    assert [(row.get_attribute("href"), row.get_attribute("target")) for row in rows.all()] == [(tab["url"], "_blank") for tab in TABS]
    # Named by its title, or by its site where it had none.
    assert [row.locator(".out-name").inner_text() for row in rows.all()] == ["Tides", "town.example"]
    assert page.page.get_by_text(i18n.t("chat.pastTabs", "en")).count() == 1 and page.errors == []


def _left(app):
    folder = app.workspace.desktop / pastbrowser.FOLDER
    folder.mkdir(parents=True)
    (folder / "Login Data").write_bytes(b"a saved password")
    app.post("/api/look/toured")
    measured(app)
    return folder


@pytest.mark.parametrize("place", ["chat", "settings"])
def test_its_data_goes_at_a_press_after_one_question_and_the_press_with_it(app, browser, place):
    folder, words = _left(app), i18n.words("pastbrowser", "en")
    app.workspace._append([{"role": "assistant", "text": i18n.t("chat.pastBrowser", "en"), "pastBrowser": True}])
    page = browser.open(app, lang="en", settle=False)
    p = page.page
    if place == "settings":
        p.locator("#side-settings").click()
        p.locator(".setup-nav-item[data-part=device]").click()
        spot = p.locator(".setup-section-device [data-item=data]")
        spot.get_by_text(words["title"], exact=True).wait_for()
    else:
        spot = p.locator(".chat-messages .past-row")
    press = spot.get_by_role("button", name=words["delete"], exact=True)
    press.click()
    asked = p.locator("dialog.confirm")
    assert asked.locator(".confirm-title").inner_text() == words["ask"]
    assert asked.locator(".confirm-text").inner_text() == words["askText"]
    asked.locator(".confirm-btn").first.click()
    asked.wait_for(state="detached")
    assert folder.exists() and press.is_visible()
    press.click()
    asked.locator(".confirm-ok").click()
    spot.get_by_text(words["deleted"], exact=True).wait_for()
    assert not folder.exists() and press.count() == 0
    p.reload()
    p.locator(".chat-messages .past-row").wait_for(state="attached")
    p.wait_for_load_state("networkidle")
    assert p.get_by_role("button", name=words["delete"], exact=True).count() == 0 and page.errors == []
