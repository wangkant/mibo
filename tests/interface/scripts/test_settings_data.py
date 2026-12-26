"""Settings › General, "Data" (setup/device.js): what a reset could not delete is named, and a refusal
names the files or the space it is about; a full disk is named wherever a change is refused for it."""
from __future__ import annotations

import json

import pytest
from harness.page import measured

from mibo.panels.desk import Desk
from mibo.text import i18n

pytestmark = pytest.mark.browser


def test_backups_elsewhere_are_looked_for_when_asked(app, browser):
    """On a Mac the Desktop and Documents wait, as macOS asks the person at the first look into them."""
    words, kept = i18n.words("setup_device", "en"), Desk(app.workspace).data()
    there = [{"place": "desktop", "name": "mibo-backup-1.zip", "size": 1, "when": 1}]
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, lang="en", settle=False)
    p = page.page
    p.route("**/api/desk/data", lambda route: route.fulfill(json={**kept, "backups": [], "unread": ["desktop", "documents"]}))
    found = [{"backups": [], "unread": ["documents"], "closed": ["desktop"]}, {"backups": there, "unread": [], "closed": []}]
    p.route("**/api/desk/look", lambda route: route.fulfill(json=found.pop(0)))
    p.locator("#side-settings").click()
    p.locator(".setup-nav-item[data-part=device]").click()
    card = p.locator(".setup-section-device [data-item=data]")
    card.get_by_text(words["restoreUnread"]).wait_for()
    look = card.get_by_role("button", name=words["look"])
    look.click()
    # macOS keeps one closed, as they told it to: said, not taken for a place without a backup.
    card.get_by_text(words["restoreClosed"]).wait_for()
    look.click()
    card.get_by_role("button", name=words["restore"]).click()
    chosen = p.locator("dialog.confirm select")
    assert chosen.locator("option").all_inner_texts() == [f"mibo-backup-1.zip · {words['places']['desktop']}"]
    p.keyboard.press("Escape")
    assert not look.is_visible() and not card.get_by_text(words["restoreUnread"]).is_visible()
    assert page.errors == [] and page.missing_words("en") == []


def test_the_section_names_what_a_reset_left_and_what_a_backup_or_a_restore_is_refused_for(app, browser):
    # The page's own answer with the places as they are, but one archive to restore and two files left.
    data = {**Desk(app.workspace).data(), "left": ["persona.txt", "library/files/t1/letter.docx"],
            "backups": [{"place": "backups", "name": "mibo-backup-1.zip", "size": 1, "when": 1}]}
    answers = {"desk/data": data, "desk/restore": {"error": "desk_no_room", "slots": {"size": 12}},
               "desk/backup": {"error": "desk_bad_names", "slots": {"names": "skills/notes/Q1: plan.md"}}}
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, lang="en", settle=False)
    p = page.page

    def answer(route) -> None:
        said = answers[route.request.url.split("/api/")[1]]
        route.fulfill(status=400 if "error" in said else 200, content_type="application/json", body=json.dumps(said))
    p.route("**/api/desk/*", lambda route: answer(route) if route.request.url.split("/api/")[1] in answers
            else route.continue_())
    p.locator("#side-settings").click()
    p.locator(".setup-nav-item[data-part=device]").click()
    card = p.locator(".setup-section-device [data-item=data]")
    card.get_by_text("persona.txt, library/files/t1/letter.docx").wait_for()
    card.get_by_role("button", name="Back up now", exact=True).click()
    # What goes into it is asked as it is made.
    p.locator("dialog.confirm .confirm-ok").click()
    card.get_by_text("Rename these files and try again: skills/notes/Q1: plan.md").wait_for()
    card.get_by_role("button", name="Choose backup…").click()
    p.get_by_role("button", name="Restore and restart").click()
    card.get_by_text("The restore needs 12 GB.").wait_for()
    # Not one of this section's own words: those of every section.
    answers["desk/restore"] = {"error": "disk_full"}
    card.get_by_role("button", name="Choose backup…").click()
    p.get_by_role("button", name="Restore and restart").click()
    card.get_by_text(i18n.t("setup.errors.disk_full", "en")).wait_for()
    # The browser says each refused answer in its console; nothing else went wrong.
    assert [error for error in page.errors if "400" not in error] == []
