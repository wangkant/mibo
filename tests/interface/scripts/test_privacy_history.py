"""Settings › Privacy & security (setup/privacy.js), the browsing history: a search is asked for once the typing has
stopped for 250 ms, and each day of entries opens with its line, today and yesterday by name, the date by the
locale's pattern, the year only for another year."""
from __future__ import annotations

import json

import pytest
from harness.page import measured

pytestmark = pytest.mark.browser

HISTORY = "**/api/browser/history*"
# Every history page the page asks for, as it asks: the fetch wrapped before the page's own scripts.
ASKED = """
window.__asked = [];
const fetched = window.fetch;
window.fetch = (url, ...rest) => {
  if (String(url).includes("browser/history")) window.__asked.push(String(url));
  return fetched(url, ...rest);
};
"""
TYPED = """([text]) => {
  const search = document.querySelector(".setup-history-search");
  search.value = text;
  search.dispatchEvent(new Event("input", { bubbles: true }));
}"""


def _privacy(app, browser, **opened):
    measured(app)
    app.post("/api/look/toured")
    page = browser.open(app, settle=False, **opened)
    page.page.locator("#side-settings").click()
    page.page.locator('.setup-nav-item[data-part="privacy"]').click()
    page.page.locator(".setup-history-search").wait_for(state="attached")
    page.settle()
    return page


def test_a_history_search_waits_until_the_typing_stops(app, browser):
    page = _privacy(app, browser, before=ASKED)
    p = page.page
    p.route(HISTORY, lambda route: route.fulfill(json={"pages": [], "next": None}))
    # Stopped before typing: an installed clock otherwise moves on with real time.
    p.clock.install()
    p.clock.pause_at(p.evaluate("() => Date.now()") + 1000)
    p.evaluate("() => { window.__asked.length = 0; }")
    p.evaluate(TYPED, ["new"])
    p.clock.run_for(200)
    p.evaluate(TYPED, ["news"])
    p.clock.run_for(249)
    assert p.evaluate("() => window.__asked") == []
    p.clock.run_for(1)
    assert p.evaluate("() => window.__asked") == ["/api/browser/history?q=news"]
    assert page.errors == []


def test_each_day_of_history_opens_with_its_line(app, browser):
    page = _privacy(app, browser, lang="en")
    p = page.page
    p.clock.set_fixed_time("2026-06-10T12:00:00")
    # The entries' times in seconds, in the browser's own time zone.
    at = p.evaluate("""() => [[2026, 5, 10], [2026, 5, 9], [2026, 5, 1], [2025, 2, 3]]
      .map(([y, m, d]) => new Date(y, m, d, 9).getTime() / 1000)""")
    pages = [{"day": f"d{n}", "at": when, "url": f"https://example.com/{n}", "title": f"Page {n}",
              "host": "example.com"} for n, when in enumerate(at)]
    p.route(HISTORY, lambda route: route.fulfill(body=json.dumps({"pages": pages, "next": None}),
                                                 content_type="application/json"))
    p.evaluate("() => { document.querySelector('details.setup-history').open = true; }")
    p.locator(".setup-history-day").nth(3).wait_for(state="attached")
    lines = p.evaluate("() => [...document.querySelectorAll('.setup-history-day')].map((line) => line.textContent)")
    assert lines == ["Today · Wed, Jun 10", "Yesterday · Tue, Jun 9", "Mon, Jun 1", "Mon, Mar 3, 2025"]
    assert page.errors == []
