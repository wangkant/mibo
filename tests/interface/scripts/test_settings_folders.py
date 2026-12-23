"""Settings › Privacy & security (setup/privacy.js): each row of the permission rules (a folder, a program always
allowed in one) holds its words however long they are, and a folder's select sets Always allow to view only or to
sort too, sent to the rule table (/api/rules)."""
from __future__ import annotations

import ctypes
import json
import sys

import pytest
from harness.page import measured
from playwright.sync_api import expect

from mibo.text import i18n

pytestmark = pytest.mark.browser

LONG = "A folder named for the quarterly reports and the drafts that go with them every year"


@pytest.fixture
def folders(app, tmp_path):
    """A folder in a very long path, one set to view only, and a program always allowed in the first."""
    if sys.platform == "win32":
        ntdll = ctypes.WinDLL("ntdll")
        ntdll.RtlAreLongPathsEnabled.restype = ctypes.c_ubyte
        if not ntdll.RtlAreLongPathsEnabled():
            pytest.skip("this system takes no path past 260 characters (Windows with long paths off, its default)")
    long = tmp_path.joinpath(*(f"{LONG} {n}" for n in range(3)))
    short = tmp_path / "Photos"
    long.mkdir(parents=True)
    short.mkdir()
    app.post("/api/shell", {"add": str(long)})
    app.post("/api/shell", {"add": str(short), "read_only": True})
    grants = app.app.state.shell.grants
    grants.allow(str(long / "tool.exe"), "tool.exe", str(long))
    return long, short


def open_permissions(app, browser, width):
    """The page with the permission rules unfolded."""
    measured(app)
    app.post("/api/look/toured")
    page = browser.open(app, width=width, settle=False)
    if width <= 560:
        # So narrow a window has the sidebar's button alone.
        page.page.locator("#side-toggle").click()
    page.page.locator("#side-settings").click()
    page.page.locator('.setup-nav-item[data-part="privacy"]').click()
    page.page.locator('[data-item="rules"] > summary').click()
    page.page.locator(".setup-shell-row").first.wait_for()
    page.settle()
    return page


@pytest.mark.parametrize("width", [480, 1200])
def test_a_long_path_stays_inside_its_row(app, browser, folders, width):
    page = open_permissions(app, browser, width)
    rows = page.page.evaluate("""() => [...document.querySelectorAll(".setup-shell-row")].map((row) => {
      const box = row.getBoundingClientRect(), card = row.closest(".setup-card").getBoundingClientRect();
      return [...row.querySelectorAll(".setup-option-name, .setup-option-text, select, button")].map((node) => {
        const at = node.getBoundingClientRect();
        // A control's clear side room (setup.css) hangs outside the line, so that what is drawn in it stands on the line.
        const [before, after] = node.matches("select, button") ? [10, 6] : [0, 0];
        return at.left >= box.left - before - 0.5 && at.right <= Math.min(box.right, card.right) + after + 0.5;
      });
    })""")
    assert len(rows) >= 3 and all(all(inside) for inside in rows)
    assert page.page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    titles = page.page.locator(".setup-shell-row .setup-option-words").evaluate_all("(nodes) => nodes.map((n) => n.title)")
    assert any(str(folders[0]) in title for title in titles)
    assert page.errors == []


def test_the_select_sets_view_only_or_sorting_too(app, browser, folders):
    long, short = folders
    page = open_permissions(app, browser, 1200)
    sent = []
    page.page.on("request", lambda request: request.method == "POST" and request.url.endswith("/api/rules")
                 and sent.append(json.loads(request.post_data)))
    kind = i18n.t("setup_rules.kinds.folder", "en")
    # The person's own folders are listed too: these two are found by their names and paths.
    selects = [page.page.locator(".setup-shell-row").filter(has=page.page.get_by_title(
        f"{where.name}\n{kind} · {where}", exact=True)).locator("select") for where in (long, short)]

    def values():
        return [select.input_value() for select in selects]

    assert values() == ["allow:change", "allow:read"]
    ids = [row["id"] for row in app.get("/api/rules").json()["rows"] if row["key"] in (str(long), str(short))]
    selects[0].focus()
    with page.page.expect_response(lambda r: r.url.endswith("/api/rules") and r.request.method == "POST"):
        selects[0].select_option("allow:read")
    # The rows are told anew in place from the answer: the list that was used keeps the keys.
    expect(selects[0]).to_have_value("allow:read")
    expect(selects[0]).to_be_focused()
    with page.page.expect_response(lambda r: r.url.endswith("/api/rules") and r.request.method == "POST"):
        selects[1].select_option("allow:change")
    assert sent == [{"change": {"id": ids[0], "decision": "allow", "access": "read"}},
                    {"change": {"id": ids[1], "decision": "allow", "access": "change"}}]
    # The rows are drawn again once the answer is in.
    for select, value in zip(selects, ("allow:read", "allow:change")):
        expect(select).to_have_value(value)
    assert page.errors == []
