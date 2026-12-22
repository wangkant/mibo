"""Settings › General, "Backup and restore" (setup/device.js): what a reset could not delete is named, and a refusal
names the files or the space it is about."""
from __future__ import annotations

import json

import pytest
from harness.page import measured

from mibo.panels.desk import Desk

pytestmark = pytest.mark.browser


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
    card.get_by_role("button", name="Back up", exact=True).click()
    card.get_by_text("not supported on every system: skills/notes/Q1: plan.md.").wait_for()
    card.get_by_role("button", name="Restore…").click()
    p.get_by_role("button", name="Restore and restart").click()
    card.get_by_text("The restore requires 12 GB.").wait_for()
    # The browser says each refused answer in its console; nothing else went wrong.
    assert [error for error in page.errors if "400" not in error] == []
