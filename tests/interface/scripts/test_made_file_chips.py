"""Under a reply whose turn made or changed files (madefiles.js): a quiet chip for each file still there, its icon and
name and nothing else. A chip opens the file in a panel beside the chat, a column of its own on a wide chat and over
the chat on a narrow one, with its text (a page's markup as text), its picture, or a line saying it cannot be shown
here, and the presses that save, show, open and copy it; Esc closes it and gives the chip back the focus."""
from __future__ import annotations

import base64
import sys

import pytest
from harness.model import call, say
from harness.page import measured

from mibo.shell.grants import Grants

pytestmark = pytest.mark.browser

# The smallest PNG: one transparent pixel.
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==")
PLAN = "# Plan\n<b>Three steps</b>\n"


@pytest.fixture
def folder(app, tmp_path, monkeypatch):
    """A folder granted to change in, with a picture and a program the turn renames; nothing is opened and nothing
    reaches the clipboard (SHELL_OPEN_DRY)."""
    monkeypatch.setenv("SHELL_OPEN_DRY", "1")
    place = tmp_path / "work"
    place.mkdir()
    (place / "dot-src.png").write_bytes(PNG)
    (place / "tool-src.exe").write_bytes(b"MZ\x00\x00binary")
    assert Grants(app.home / "runtime" / "desktop", app.home).add(str(place)) == ""
    return place


def _replied(app, turn, browser, folder, **opened):
    """The page after a turn that wrote plan.md and renamed the picture and the program, its chips drawn."""
    app.post("/api/look/toured")
    measured(app)
    moves = [{"from": "dot-src.png", "to": "dot.png"}, {"from": "tool-src.exe", "to": "setup.exe"}]
    turn("Write the plan and tidy the folder", call("write_file", path="plan.md", content=PLAN, folder=str(folder)),
         call("move_files", moves=moves, folder=str(folder)), say("The plan is written."))
    page = browser.open(app, **opened)
    page.page.locator(".made-chip").first.wait_for()
    return page


def test_each_file_is_a_chip_that_opens_it_beside_a_wide_chat(app, turn, browser, folder):
    page = _replied(app, turn, browser, folder)
    chips = page.page.locator(".made-chip")
    assert chips.evaluate_all("(nodes) => nodes.map((n) => [n.textContent, n.title])") == [
        ["plan.md", str(folder / "plan.md")], ["dot.png", str(folder / "dot.png")],
        ["setup.exe", str(folder / "setup.exe")]]
    # A button focused in the page's first 400 ms lets the focus go (app.js); a person's click comes later.
    page.page.wait_for_timeout(400)
    chips.nth(0).click()
    panel = page.page.get_by_role("complementary", name="File")
    panel.locator(".made-text").wait_for()
    assert panel.locator(".made-name").inner_text() == "plan.md"
    assert panel.locator(".made-meta").inner_text().startswith("Text · ")
    # The page's markup is its text: nothing in the panel is made from it.
    assert panel.locator(".made-text").text_content() == PLAN.rstrip("\n")
    assert panel.locator(".made-text *").count() == 0
    presses = ["Save a copy", "Show in folder", "Open"] + (["Copy file"] if sys.platform == "win32" else [])
    assert panel.locator(".made-actions button").all_inner_texts() == presses
    # Beside the conversation, not over it.
    thread, side = page.page.locator(".chat-main .chat-scroll").bounding_box(), panel.bounding_box()
    assert thread["x"] + thread["width"] <= side["x"] + 1
    assert chips.nth(0).get_attribute("aria-expanded") == "true"
    # Esc closes it from its text too, where a click focuses nothing.
    panel.locator(".made-text").click()
    page.page.keyboard.press("Escape")
    assert panel.is_hidden() and chips.nth(0).get_attribute("aria-expanded") == "false"
    assert page.page.evaluate("document.activeElement.textContent") == "plan.md"
    assert page.errors == [] and page.refused == []


def test_a_picture_shows_and_a_file_of_no_shown_kind_keeps_its_presses(app, turn, browser, folder):
    page = _replied(app, turn, browser, folder)
    chips = page.page.locator(".made-chip")
    chips.nth(1).click()
    page.page.wait_for_function("() => document.querySelector('.made-panel .made-picture')?.naturalWidth === 1")
    assert page.page.locator(".made-picture").get_attribute("src").startswith("blob:")
    # Another chip changes what the one panel shows.
    chips.nth(2).click()
    panel = page.page.locator(".made-panel")
    panel.locator(".made-note").wait_for()
    assert panel.locator(".made-note").inner_text() == (
        "This kind of file cannot be shown here. Save a copy or open it in another program.")
    assert panel.locator(".made-name").inner_text() == "setup.exe" and page.page.locator(".made-panel").count() == 1
    # A program is never opened from here; it can still be saved, shown and copied.
    assert "Open" not in panel.locator(".made-actions button").all_inner_texts()
    if sys.platform == "win32":
        panel.get_by_role("button", name="Copy file").click()
        panel.get_by_text("Copied").wait_for()
    # In a page with no app window there is no Save As dialog to show: the press says it could not finish.
    panel.get_by_role("button", name="Save a copy").click()
    panel.get_by_text("Could not finish").wait_for()
    assert page.errors == [] and page.refused == []


def test_on_a_narrow_chat_the_panel_lies_over_it_and_a_file_gone_says_so(app, turn, browser, folder):
    page = _replied(app, turn, browser, folder, width=760, lang="zh")
    (folder / "plan.md").unlink()
    page.page.locator(".made-chip").first.click()
    panel = page.page.locator(".made-panel")
    panel.locator(".made-note").wait_for()
    assert panel.locator(".made-note").inner_text() == "文件已不在原处。"
    assert panel.locator(".made-actions").is_hidden()
    chat, side = page.page.locator(".chat-main").bounding_box(), panel.bounding_box()
    assert abs(side["x"] - chat["x"]) <= 1 and abs(side["width"] - chat["width"]) <= 1
    panel.get_by_role("button", name="关闭").click()
    assert panel.is_hidden()
    assert page.missing_words("zh") == [] and page.errors == []
