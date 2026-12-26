"""The main screen's word of a newer version (updatesign.js): one row over Settings, whose press updates and which says how
that goes; what is new and "Later" on a right-click or by the keys, and Settings › About for what needs more words."""
from __future__ import annotations

import json
import time

import pytest
from harness.page import measured

from mibo import updates
from mibo.text import i18n

pytestmark = pytest.mark.browser

NEW = "99.0.0"
MB = 1048576
NEWS = {"en": "Downloads continue where GitHub is slow.", "zh": "GitHub 较慢时，下载会继续进行。"}  # copy: voice


@pytest.fixture
def newer(app, monkeypatch):
    """The app with version NEW found by its check, and `how`, `job` and `pressed` of the update as the test sets them."""
    monkeypatch.setenv("UPDATE_CHECK_ENABLED", "true")
    state = {"how": "installer", "job": None, "pressed": 0}
    monkeypatch.setattr(updates, "way", lambda: state["how"])
    monkeypatch.setattr(updates, "job", lambda home: state["job"])

    def start(home, **_named):
        state["pressed"] += 1
        state["job"] = {"state": "downloading", "version": NEW, "done": 31 * MB, "total": 74 * MB, "error": ""}

    monkeypatch.setattr(updates, "start", start)
    cache = app.workspace.desktop / "update.json"
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps({"checked": time.time(), "latest": NEW, "failed": False, "news": NEWS}), encoding="utf-8")
    measured(app)
    app.post("/api/look/toured")
    return state


ROW = "#side-update"


def words(key: str, lang: str = "en", **values) -> str:
    return i18n.t(key, lang, **values)


def row_says(p, name: str, end: str = "") -> None:
    p.wait_for_function("""([name, end]) => { const row = document.getElementById("side-update");
      return !row.hidden && row.querySelector(".side-name").textContent === name && row.querySelector(".side-when").textContent === end; }""",
                        arg=[name, end])


@pytest.mark.parametrize("lang", ["en", "zh"])
def test_one_press_updates_and_the_row_says_how_it_goes(app, browser, newer, lang):
    page = browser.open(app, lang=lang)
    p = page.page
    row, about = p.locator(ROW), i18n.words("setup_about", lang)
    row.wait_for()
    row_says(p, words("app.newVersion", lang, v=NEW))
    assert row.locator(".pa-dot").is_visible()
    row.click()
    row_says(p, words("app.updateNow", lang), "41%")
    assert newer["pressed"] == 1 and row.locator(".pa-dot").is_hidden()
    newer["job"]["done"] = 60 * MB
    row_says(p, words("app.updateNow", lang), "81%")
    # The whole of it is heard and stands under the pointer.
    newer["job"].update(state="waiting")
    whole = about["waiting"].replace("{v}", NEW)
    p.wait_for_function("(whole) => document.getElementById('side-update').title === whole", arg=whole)
    assert p.locator(".side-foot [role=status]").inner_text() == whole
    newer["job"].update(state="installing")
    p.locator(".side-foot [role=status]", has_text=about["installing"].replace("{v}", NEW)).wait_for(state="attached")
    row_says(p, words("app.updateNow", lang))
    # Under way, a press leads to where it is told whole.
    row.click()
    p.locator(".setup-nav-item.active[data-part='about']").wait_for()
    assert newer["pressed"] == 1 and page.missing_words(lang) == [] and page.errors == [] and page.refused == []


@pytest.mark.parametrize("by", ["mouse", "keys"])
def test_what_is_new_and_later_are_on_its_menu(app, browser, newer, by):
    page = browser.open(app)
    p = page.page
    row, menu = p.locator(ROW), p.locator("#update-menu")
    row.wait_for()

    def opened() -> None:
        if by == "mouse":
            row.click(button="right")
        else:
            row.focus()
            p.keyboard.press("Shift+F10")
        menu.locator("button:focus").wait_for()
    opened()
    assert menu.locator("button").all_inner_texts() == [words("setup_about.notes"), words("app.updateLater")]
    p.keyboard.press("Escape")
    assert menu.is_hidden() and row.evaluate("(node) => node === document.activeElement")
    # What is new, in the page's language, with the release's own page and the update a press away.
    opened()
    p.keyboard.press("Enter")
    news = p.locator("dialog.confirm")
    news.locator(".confirm-text", has_text=NEWS["en"]).wait_for()
    assert news.locator("a").get_attribute("href").endswith(f"/v{NEW}")
    news.locator(".confirm-btn").first.click()
    assert newer["pressed"] == 0
    # Later, it is quiet, after a restart of the page too; Settings still has it.
    opened()
    p.keyboard.press("ArrowDown")
    p.keyboard.press("Enter")
    row.wait_for(state="hidden")
    page.reload()
    assert row.is_hidden() and app.get("/api/state").json()["update"]["show"] is False
    p.locator("#side-settings").click()
    p.locator('.setup-nav-item[data-part="about"]').click()
    p.locator(".setup-section-about .setup-button-primary:visible").wait_for()
    assert page.errors == []


def test_folded_away_its_mark_keeps_the_dot_and_a_press_updates(app, browser, newer):
    page = browser.open(app, width=900)
    p = page.page
    row = p.locator(ROW)
    row.wait_for()
    page.settle()
    assert row.locator(".pa-dot").is_visible()
    row.hover()
    assert p.locator(".side-tip span").inner_text() == words("app.newVersion", v=NEW)
    row.click()
    row_says(p, words("app.updateNow"), "41%")
    assert newer["pressed"] == 1 and page.errors == []


def test_a_copy_that_is_not_updated_from_here_is_shown_how(app, browser, newer):
    newer["how"] = "pip"
    page = browser.open(app)
    p = page.page
    p.locator(ROW).click()
    p.locator(".setup-section-about .setup-command:visible").wait_for()
    assert newer["pressed"] == 0 and page.errors == []


def test_an_update_that_failed_says_so_and_leads_to_why_and_the_way_to_try_again(app, browser, newer):
    newer["job"] = {"state": "failed", "version": NEW, "done": 0, "total": 0, "error": "update_unreachable"}
    page = browser.open(app)
    p = page.page
    row = p.locator(ROW)
    row.wait_for()
    row_says(p, words("app.newVersion", v=NEW), words("schedulechat.failed"))
    why = words("setup_about.errors.update_unreachable")
    assert row.get_attribute("title") == why and row.locator(".pa-dot").is_hidden()
    row.click()
    p.locator(".setup-section-about .setup-error", has_text=why).wait_for()
    p.locator(".setup-section-about").get_by_role("button", name=words("app.updateAgain")).click()
    p.locator(".setup-section-about .setup-meter:visible").wait_for()
    assert newer["pressed"] == 1 and page.errors == []
