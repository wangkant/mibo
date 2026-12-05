"""The turn's box for the app's browser (browsechip.js): while a turn works in a page of the app's browser, one chip
in the waiting row says so with the site, the pane left where it is; a press on it, by mouse, Enter or Space, asks
the app window to bring that page up (/api/browser/turn) with the turn's token. The chip stays under the reply as the
turn's record, drawn again on reload, and once the app says the page is gone it brings nothing up. The site is text
alone. The app's browser is a stand-in of its answers; the press is answered by the test."""
from __future__ import annotations

import re
import threading

import pytest
from harness.model import call, held, say
from harness.page import measured

from mibo import surface

pytestmark = pytest.mark.browser

ADDRESS = "https://tides.example/today"


@pytest.fixture
def pane(monkeypatch):
    """The app's browser as the service reaches it: a page opened out of sight in tab 7; what it was asked."""
    asked = []

    async def browser(home, op, timeout=60, **fields):
        asked.append(op)
        if op == "place":
            return {"id": 7, "url": fields["url"], "title": "Tides"}
        return {"status": "ok", "tabs": []}

    monkeypatch.setattr(surface, "_browser", browser)
    return asked


def _chat(app, browser, lang: str = ""):
    """The app's page past its first run, on the main chat, with the app window's key; each press on a box answered
    in turn by `answers` and kept in `presses` as (its body, its window key)."""
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, lang=lang)
    page.page.evaluate("sessionStorage.setItem('mibo-frame', 'stand-in')")
    page.page.locator(".chat-empty .chat-input:visible").wait_for()
    page.presses, page.answers = [], []

    def answer(route):
        page.presses.append((route.request.post_data_json, route.request.headers.get("x-mibo-window")))
        route.fulfill(json={"ok": page.answers.pop(0)})
    page.page.route("**/api/browser/turn", answer)
    return page


def _send(page, text: str) -> None:
    box = page.page.locator(".chat-input:visible")
    box.fill(text)
    box.press("Enter")


def test_a_box_says_the_browser_is_in_use_and_a_press_brings_the_page_up(app, model, browser, pane):
    gate = threading.Event()
    model.script(call("open", name=ADDRESS, show=True), held(gate, say("The tide table is ready.")))
    page = _chat(app, browser)
    p = page.page
    _send(page, f"Show me {ADDRESS}")
    live = p.locator(".line.typing .browse-chip")
    live.wait_for()
    name = p.locator(".ai-name").last.inner_text()
    assert live.locator(".made-chip-name").inner_text() == f"{name} is working in the browser"
    assert live.locator(".browse-chip-host").inner_text() == "tides.example"
    assert live.get_attribute("title") == "Show this page in the browser"
    # A button in the tab order, its parts the app's own: the site is text, nothing of a page is markup.
    assert live.evaluate("(n) => [n.tagName, n.tabIndex, n.disabled, [...n.children].map((c) => c.tagName)]") == [
        "BUTTON", 0, False, ["svg", "SPAN", "SPAN"]]
    # Opened for them to see, in a tab out of sight: nothing brought the pane up.
    assert pane == ["tabs", "place", "worked"]
    page.answers.append(True)
    live.focus()
    with p.expect_response("**/api/browser/turn"):
        p.keyboard.press("Enter")
    [(sent, key)] = page.presses
    assert re.fullmatch(r"[0-9a-f]{16}", sent["turn"]) and key == "stand-in"
    gate.set()
    p.get_by_text("The tide table is ready.").wait_for()
    p.locator(".line.typing").wait_for(state="detached")
    # Under the reply, the same turn's box as its record, one for the turn.
    done = p.locator(".browse-chip")
    assert done.count() == 1 and done.get_attribute("data-turn") == sent["turn"]
    assert done.locator(".made-chip-name").inner_text() == f"{name} worked in the browser"
    assert done.locator(".browse-chip-host").inner_text() == "tides.example"
    # The page is gone: the box stays as a record and asks nothing more.
    page.answers.append(False)
    done.focus()
    with p.expect_response("**/api/browser/turn"):
        p.keyboard.press("Space")
    p.wait_for_function("document.querySelector('.browse-chip').getAttribute('aria-disabled') === 'true'")
    assert done.get_attribute("title") == "This page has been closed"
    p.keyboard.press("Enter")
    p.wait_for_timeout(200)
    assert len(page.presses) == 2
    # Drawn again from the turn's record.
    page.reload()
    again = p.locator(".browse-chip")
    again.wait_for()
    assert again.count() == 1 and again.get_attribute("data-turn") == sent["turn"]
    assert again.locator(".made-chip-name").inner_text() == f"{name} worked in the browser"
    assert page.errors == [] and page.refused == []


def test_the_box_speaks_the_pages_language(app, model, browser, pane):
    model.script(call("open", name=ADDRESS, show=True), say("潮汐表已经打开。"))  # copy: voice
    page = _chat(app, browser, lang="zh")
    _send(page, f"打开 {ADDRESS} 给我看")  # copy: voice
    page.page.get_by_text("潮汐表已经打开。").wait_for()
    chip = page.page.locator(".browse-chip")
    name = page.page.locator(".ai-name").last.inner_text()
    assert chip.locator(".made-chip-name").inner_text() == f"{name}操作了浏览器"
    assert chip.get_attribute("title") == "在浏览器中显示此网页"
    assert page.missing_words("zh") == [] and page.errors == [] and page.refused == []
