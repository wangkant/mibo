"""Settings › Privacy & security (setup/privacy.js), a kept program's tier: the control offers its category's tier and
those below it, never one above (desk/grants.py fixes the most by category, as Claude's computer use does), and a
program an earlier version kept above its category shows the category's. A browser has none: its pages are worked, whatever its
window is (panels/rules.py)."""
from __future__ import annotations

import sys

import pytest
from harness.page import measured
from harness.skips import WINDOWS_ONLY

from mibo.safety.rules import Rules
from mibo.text import i18n

pytestmark = [pytest.mark.browser,
              pytest.mark.skipif(sys.platform != "win32", reason=WINDOWS_ONLY)]

# Each kept as an earlier version could keep it: the browser raised to full, the editor at its own, Paint lowered.
KEPT = (("Google Chrome", "C:\\Browsers\\chrome.exe", "full"), ("Visual Studio Code", "C:\\Editors\\Code.exe", "click"),
        ("Paint", "C:\\Windows\\mspaint.exe", "view"))


def test_the_tier_control_offers_no_tier_above_the_programs_category(app, browser):
    table = Rules(app.workspace.desktop)
    for name, exe, tier in KEPT:
        table.put({"kind": "program", "match": "path", "key": exe.lower(), "decision": "allow", "exe": exe,
                   "shown": name, "by": "earlier", "tier": tier})
    measured(app)
    app.post("/api/look/toured")
    page = browser.open(app, width=1200, settle=False)
    with page.page.expect_response(lambda r: r.url.endswith("/api/programs") and r.request.method == "GET"):
        page.page.locator("#side-settings").click()
        page.page.locator('.setup-nav-item[data-part="privacy"]').click()
    page.page.locator('[data-item="rules"] > summary').click()
    page.page.locator(".setup-shell-row").first.wait_for()
    page.settle()
    words = i18n.words("setup_programs", "en")["tiers"]
    offered = {}
    browser_row = page.page.locator(".setup-shell-row").filter(has_text="Google Chrome")
    assert browser_row.locator("select").count() == 1, "only whether it is allowed"
    for name, _, _ in KEPT[1:]:
        select = page.page.get_by_label(i18n.t("setup_programs.tierOf", "en", name=name), exact=True)
        select.focus()
        offered[name] = (select.locator("option").all_text_contents(), select.input_value())
    assert offered == {"Visual Studio Code": ([words["click"], words["view"]], "click"),
                       "Paint": ([words["full"], words["click"], words["view"]], "view")}
    assert page.errors == []
