"""Settings › About (setup/about.js) and the chat's line after an update: each state of the update has its own
sentence in the page's language, the one button only where this copy updates itself, the command where it does
not, and the bar while the file comes in."""
from __future__ import annotations

import json
import re

import pytest
from harness.page import measured

from mibo import updates
from mibo.text import i18n
from mibo.text.chatlangs import CODES
from mibo.window.app import MIN_SIZE

pytestmark = pytest.mark.browser

NEW = "99.0.0"
MB = 1048576
# (way of running, the update under way, what the last check found, what the start after an update found).
STATES = {
    "latest": ("installer", None, updates.__version__, None),
    "found": ("installer", None, NEW, None),
    "found-mac": ("macos", None, NEW, None),
    "found-zip": ("zip", None, NEW, None),
    "found-pip": ("pip", None, NEW, None),
    "found-checkout": ("checkout", None, NEW, None),
    "downloading": ("installer", {"state": "downloading", "done": 31 * MB, "total": 74 * MB}, NEW, None),
    "verifying": ("installer", {"state": "verifying", "done": 74 * MB, "total": 74 * MB}, NEW, None),
    "waiting": ("installer", {"state": "waiting", "done": 74 * MB, "total": 74 * MB}, NEW, None),
    "installing": ("installer", {"state": "installing", "done": 74 * MB, "total": 74 * MB}, NEW, None),
    "opened": ("macos", {"state": "opened", "done": 74 * MB, "total": 74 * MB}, NEW, None),
    "blocked": ("installer", {"state": "failed", "error": "update_blocked"}, NEW, None),
    "mismatch": ("installer", {"state": "failed", "error": "update_mismatch"}, NEW, None),
    "no-room": ("installer", {"state": "failed", "error": "update_no_room", "need": 500 * MB - 1}, NEW, None),
    "updated": ("installer", None, updates.__version__, True),
    "not-updated": ("installer", None, "99.0.1", False),
    # The installer's log said why (updates._why).
    "not-updated-held": ("installer", None, "99.0.1", False, "held"),
}


def stage(app, monkeypatch, name: str) -> None:
    """The app as it stands in that state, its check's record and its update record written as they would be."""
    how, job, latest, ok, *why = STATES[name]
    monkeypatch.setattr(updates, "way", lambda: how)
    monkeypatch.setattr(updates, "job", lambda home: job and {"version": NEW, "done": 0, "total": 0, "error": "",
                                                             **job})
    cache = app.workspace.desktop / "update.json"
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps({"checked": 1, "latest": latest, "failed": False}))
    record = app.home / "runtime" / "updates" / "state.json"
    record.parent.mkdir(parents=True, exist_ok=True)
    outcome = None if ok is None else {"version": updates.__version__ if ok else "99.0.1", "from": "0.1.0", "ok": ok,
                                       **({"why": why[0]} if why else {})}
    record.write_text(json.dumps({"outcome": outcome} if outcome else {}))


def open_about(app, browser, lang: str, width: int = 1200):
    measured(app)
    app.post("/api/look/toured")
    page = browser.open(app, lang=lang, width=width, settle=False)
    page.page.locator("#side-settings").click()
    page.page.locator('.setup-nav-item[data-part="about"]').click()
    page.page.locator('.setup-section-about [data-item="updates"]:not([hidden])').wait_for()
    page.settle()
    return page


def said(page) -> dict:
    return page.page.evaluate("""() => {
      const row = document.querySelector('.setup-section-about [data-item="updates"]');
      const shown = (node) => node && !node.hidden && node.offsetParent !== null;
      const go = [...row.querySelectorAll(".setup-button-primary")].find(shown);
      return {
        text: row.innerText,
        button: go ? go.innerText.trim() : "",
        command: shown(row.querySelector(".setup-command")) ? row.querySelector(".setup-command").innerText : "",
        meter: shown(row.querySelector(".setup-meter")),
        link: [...row.querySelectorAll("a")].find(shown)?.href || "",
      };
    }""")


@pytest.mark.parametrize("lang", ["en", "zh"])
def test_each_state_of_the_update_has_its_sentence_and_only_its_controls(app, browser, monkeypatch, lang):
    words = i18n.words("setup_about", lang)
    expect = {
        "latest": [words["latest"]],
        "found": [words["newer"].replace("{v}", NEW)],
        "found-mac": [words["macText"]],
        "found-zip": [words["zipText"]],
        "found-pip": [words["pipText"]],
        "found-checkout": [words["checkoutText"]],
        "downloading": [words["downloading"].replace("{v}", NEW).replace("{done}", "31.0").replace("{total}", "74.0")],
        "verifying": [words["verifying"]],
        "waiting": [words["waiting"].replace("{v}", NEW)],
        "installing": [words["installing"].replace("{v}", NEW)],
        "opened": [words["opened"].replace("{v}", NEW)],
        "blocked": [words["errors"]["update_blocked"]],
        "mismatch": [words["errors"]["update_mismatch"]],
        "no-room": [words["errors"]["update_no_room"].replace("{need}", "500")],
        "updated": [words["updated"].replace("{v}", updates.__version__)],
        "not-updated": [words["updateFailed"].replace("{v}", "99.0.1").replace("{current}", updates.__version__)],
        "not-updated-held": [words["updateFailedBecause"].replace("{v}", "99.0.1").replace("{current}", updates.__version__)
                             .replace("{why}", words["failedWhy"]["held"])],
    }
    page = open_about(app, browser, lang)
    seen = {}
    for name in STATES:
        stage(app, monkeypatch, name)
        # Away through a section that only reads a table, and back: About reads the state again as it opens.
        page.page.locator('.setup-nav-item[data-part="language"]').click()
        page.page.locator('.setup-nav-item[data-part="about"]').click()
        page.settle()
        # The row is drawn again once the state has been read: waited for, not read on the way.
        page.page.wait_for_function(
            """(s) => document.querySelector('.setup-section-about [data-item="updates"]')?.innerText.includes(s)""",
            arg=expect[name][0])
        seen[name] = said(page)
        for sentence in expect[name]:
            assert sentence in seen[name]["text"], (name, sentence, seen[name]["text"])
    app_words = i18n.words("app", lang)
    to_it = app_words["newVersion"].replace("{v}", NEW)
    # One press in the words of the sidebar's row; where Windows stood in the way the installer is had by hand.
    assert {name: one["button"] for name, one in seen.items() if one["button"]} == {
        "found": to_it, "found-mac": app_words["updateGet"], "found-zip": words["getInstaller"],
        "blocked": words["getInstaller"], "mismatch": app_words["updateAgain"], "no-room": app_words["updateAgain"],
        "not-updated": app_words["newVersion"].replace("{v}", "99.0.1"),
        "not-updated-held": app_words["newVersion"].replace("{v}", "99.0.1")}
    # Nothing looks for a newer version while one is offered.
    assert [name for name, one in seen.items() if words["check"] in one["text"]] == ["latest", "updated"]
    assert seen["found-pip"]["command"].endswith("-m pip install -U mibo")
    assert seen["found-checkout"]["command"].startswith("git -C ")
    assert [name for name, one in seen.items() if one["command"]] == ["found-pip", "found-checkout"]
    assert [name for name, one in seen.items() if one["meter"]] == ["downloading"]
    assert seen["blocked"]["link"].endswith(f"/v{NEW}") and seen["not-updated"]["link"].endswith("/v99.0.1")
    assert seen["found"]["link"].endswith(f"/v{NEW}") and not seen["installing"]["link"] and not seen["latest"]["link"]
    assert page.missing_words(lang) == [] and page.errors == [] and page.refused == []


def test_the_licence_is_this_versions_notice(app, browser, monkeypatch):
    stage(app, monkeypatch, "latest")
    page = open_about(app, browser, "en")
    notice = page.page.locator('.setup-section-about [data-item="licences"] a').get_attribute("href")
    assert notice == f"https://github.com/wangkant/mibo/blob/v{updates.__version__}/NOTICE"
    assert page.errors == [] and page.refused == []


def test_the_start_after_an_update_says_it_in_the_chat_until_closed(app, browser, monkeypatch):
    stage(app, monkeypatch, "updated")
    measured(app)
    app.post("/api/look/toured")
    page = browser.open(app)
    banner = page.page.locator(".chat-banner:not([hidden])")
    banner.wait_for()
    words = i18n.words("chat", "en")
    line = words["updated"].replace("{v}", updates.__version__)
    assert banner.locator(".chat-banner-text").inner_text() == line
    assert banner.locator("a").get_attribute("href").endswith(f"/v{updates.__version__}")
    # The month's limit concerns the next message, and a line that waits for days does not hide it.
    limit = {"kind": "cost", "value": 10, "share": 0.83, "state": "near", "told": []}
    usage = re.compile(r"/api/usage(\?.*)?$")
    page.page.route(usage, lambda route: route.fulfill(json={**route.fetch().json(), "limit": limit}))
    page.reload()
    banner.get_by_text(i18n.t("modelbar.limitNear", "en", p=83)).wait_for()
    banner.locator(".chat-banner-close").click()
    banner.get_by_text(line).wait_for()
    page.page.unroute(usage)
    banner.locator(".chat-banner-close").click()
    page.settle()
    assert page.page.locator(".chat-banner").first.is_hidden()
    assert app.get("/api/state").json()["updated"] is None
    stage(app, monkeypatch, "not-updated")
    page.reload()
    line = page.page.locator(".chat-banner:not([hidden])")
    line.wait_for()
    assert "99.0.1" in line.inner_text() and line.locator("a").get_attribute("href").endswith("/v99.0.1")
    stage(app, monkeypatch, "not-updated-held")
    page.reload()
    page.page.locator(".chat-banner:not([hidden])").get_by_text(i18n.t("setup_about.failedWhy.held", "en")).wait_for()
    assert page.errors == [] and page.missing_words("en") == []


def test_the_line_after_an_update_stands_whole_over_the_box_in_the_smallest_window_in_every_language(app, browser, monkeypatch):
    stage(app, monkeypatch, "updated")
    measured(app)
    app.post("/api/look/toured")
    page = browser.open(app, width=MIN_SIZE[0], height=MIN_SIZE[1])
    p = page.page
    p.locator(".chat-banner:not([hidden])").wait_for()
    # Its text and its way to the notes in each language, in the place they have.
    stands = """([line, notes]) => { const banner = document.querySelector(".chat-banner"), at = (one) => one.getBoundingClientRect();
      banner.querySelector(".chat-banner-text").textContent = line;
      banner.querySelector(".chat-banner-link").textContent = notes;
      const inside = [...banner.children].every((one) => at(one).left >= at(banner).left && at(one).right <= at(banner).right + 0.5);
      return [inside, banner.scrollWidth <= banner.clientWidth, at(banner).top >= 0, at(document.querySelector(".chat-send")).bottom <= innerHeight]; }"""
    for code in CODES:
        words, about = i18n.words("chat", code), i18n.words("setup_about", code)
        line = words["updated"].replace("{v}", updates.__version__)
        assert p.evaluate(stands, [line, i18n.t("setup_about.notes", code)]) == [True] * 4, code
        # The longest line it says: that the update did not install, and why.
        why = max(about["failedWhy"].values(), key=len)
        failed = about["updateFailedBecause"].replace("{v}", "99.0.1").replace("{current}", "9.9.9").replace("{why}", why)
        assert p.evaluate(stands, [failed, words["releasePage"]]) == [True] * 4, code
