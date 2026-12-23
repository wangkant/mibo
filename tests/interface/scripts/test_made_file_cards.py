"""Under a reply whose turn gave the person files (present_files, madefiles.js): a row for each file still there, across
the reply's width and as tall as its tile with room around it, naming the file and, under the name, the type its name
gives and its size. A press, or Enter on a focused card, opens the file in the panel beside the chat (replypanel.js),
a column of its own on a wide chat and over the chat on a narrow one, with its text (a page's markup as text), its
picture, or a line saying it cannot be shown here; Markdown is drawn as it reads with its source a press away, and a
deck, a Word document or a sheet as it looks, from the file alone (fileview.js); nothing of any file is ever an
element of the page. The presses save, show, open and copy it; a program is never opened from there. Esc closes it
and gives the card back the focus, and a second press of the card shuts it."""
from __future__ import annotations

import base64
import sys

import pytest
from harness.folders import granted
from harness.model import call, say
from harness.page import measured

pytestmark = pytest.mark.browser

# The smallest PNG: one transparent pixel.
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==")
PLAN = "# Plan\n<b>Three steps</b>\n"
PROGRAM = b"MZ\x00\x00binary"
# The row's least height: its 40px tile and the room around it (chat.css .out-row).
CARD_HEIGHT = 64


@pytest.fixture
def folder(app, tmp_path, monkeypatch):
    """A folder granted to change in, with a picture and a program the turn renames; nothing is opened and nothing
    reaches the clipboard (SHELL_OPEN_DRY)."""
    monkeypatch.setenv("SHELL_OPEN_DRY", "1")
    place = tmp_path / "work"
    place.mkdir()
    (place / "dot-src.png").write_bytes(PNG)
    (place / "tool-src.exe").write_bytes(PROGRAM)
    return granted(app, place)


def _replied(app, turn, browser, folder, **opened):
    """The page after a turn that wrote plan.md and renamed the picture and the program, its cards drawn."""
    app.post("/api/look/toured")
    measured(app)
    moves = [{"from": "dot-src.png", "to": "dot.png"}, {"from": "tool-src.exe", "to": "setup.exe"}]
    turn("Write the plan and tidy the folder", call("write_file", path="plan.md", content=PLAN, folder=str(folder)),
         call("move_files", moves=moves, folder=str(folder)),
         call("present_files", paths=["plan.md", "dot.png", "setup.exe"], folder=str(folder)),
         say("The plan is written."))
    page = browser.open(app, **opened)
    page.page.locator(".made-card").first.wait_for()
    return page


def _bytes(page, count: int) -> str:
    """A size in bytes as the page says it, in its own language."""
    return page.page.evaluate(
        "(n) => new Intl.NumberFormat(paI18n.locale, { style: 'unit', unit: 'byte', unitDisplay: 'short' }).format(n)",
        count)


def test_each_file_is_a_card_across_the_reply_that_opens_it_beside_a_wide_chat(app, turn, browser, folder):
    page = _replied(app, turn, browser, folder)
    cards = page.page.locator(".made-card")
    told = "(nodes) => nodes.map((n) => [n.querySelector('.out-name').textContent, " \
           "n.querySelector('.out-about').textContent, n.title])"
    assert cards.evaluate_all(told) == [
        ["plan.md", f"MD · {_bytes(page, (folder / 'plan.md').stat().st_size)}", str(folder / "plan.md")],
        ["dot.png", f"PNG · {_bytes(page, len(PNG))}", str(folder / "dot.png")],
        ["setup.exe", f"EXE · {_bytes(page, len(PROGRAM))}", str(folder / "setup.exe")]]
    # A row is a large press: its words stand on both edges of the reply's line, its fill reaching past them, and it is as
    # tall as its tile with room around it.
    for left, right, height in cards.evaluate_all("""(nodes) => nodes.map((n) => {
            const line = n.closest(".line").getBoundingClientRect(), mark = n.lastElementChild.getBoundingClientRect();
            return [n.firstElementChild.getBoundingClientRect().left - line.left, line.right - mark.right, n.offsetHeight]; })"""):
        assert abs(left) <= 1 and abs(right) <= 1 and height >= CARD_HEIGHT
    page.in_front()
    cards.nth(0).focus()
    page.page.keyboard.press("Enter")
    panel = page.page.get_by_role("complementary", name="File")
    panel.locator(".fv-md").wait_for()
    assert panel.locator(".reply-panel-name").inner_text() == "plan.md"
    assert panel.locator(".reply-panel-meta").inner_text().startswith("Markdown · ")
    assert panel.locator(".reply-panel-place").inner_text() == str(folder)
    # Markdown is drawn as it reads, from its own words: its heading is a heading, and the markup written in it is
    # text, never an element of the page.
    assert panel.locator(".fv-md h1").inner_text() == "Plan"
    assert panel.locator(".fv-md b").count() == 0 and "<b>Three steps</b>" in panel.locator(".fv-md").inner_text()
    assert panel.get_by_role("button", name="Preview").get_attribute("aria-pressed") == "true"
    # Its source is the file's text exactly, with nothing in the panel made from it.
    panel.get_by_role("button", name="Source").click()
    assert panel.get_by_role("button", name="Source").get_attribute("aria-pressed") == "true"
    assert panel.locator(".made-text").text_content() == PLAN.rstrip("\n")
    assert panel.locator(".made-text *").count() == 0
    presses = ["Save a copy", "Show in folder", "Open"] + (["Copy file"] if sys.platform == "win32" else [])
    assert panel.locator(".reply-panel-actions button").all_inner_texts() == presses
    # Beside the conversation, not over it.
    thread, side = page.page.locator(".chat-main .chat-scroll").bounding_box(), panel.bounding_box()
    assert thread["x"] + thread["width"] <= side["x"] + 1
    # The conversation is laid out by the width it is left: the character's face is whole in it.
    assert page.page.locator(".chat-main .ai-face").first.bounding_box()["x"] >= thread["x"]
    assert cards.nth(0).get_attribute("aria-expanded") == "true"
    assert cards.nth(0).get_attribute("aria-controls") == panel.get_attribute("id")
    # Esc closes it from its text too, where a click focuses nothing.
    panel.locator(".made-text").click()
    page.page.keyboard.press("Escape")
    assert panel.is_hidden() and cards.nth(0).get_attribute("aria-expanded") == "false"
    assert page.page.evaluate("document.activeElement.title") == str(folder / "plan.md")
    assert page.errors == [] and page.refused == []


def test_a_picture_shows_and_a_file_of_no_shown_kind_keeps_its_presses(app, turn, browser, folder):
    page = _replied(app, turn, browser, folder)
    cards = page.page.locator(".made-card")
    cards.nth(1).click()
    page.page.wait_for_function("() => document.querySelector('.reply-panel .made-picture')?.naturalWidth === 1")
    assert page.page.locator(".made-picture").get_attribute("src").startswith("blob:")
    # Another card changes what the one panel shows.
    cards.nth(2).click()
    panel = page.page.locator(".reply-panel")
    panel.locator(".made-note").wait_for()
    assert panel.locator(".made-note").inner_text() == (
        "Preview is not available for this file type. Save a copy or open it in another program.")
    assert panel.locator(".reply-panel-name").inner_text() == "setup.exe" and panel.count() == 1
    assert cards.nth(1).get_attribute("aria-expanded") == "false"
    # A program is never opened from here; it can still be saved, shown and copied.
    assert "Open" not in panel.locator(".reply-panel-actions button").all_inner_texts()
    if sys.platform == "win32":
        panel.get_by_role("button", name="Copy file").click()
        panel.get_by_text("Copied").wait_for()
    # In a page with no app window there is no Save As dialog to show: the press says it could not finish.
    panel.get_by_role("button", name="Save a copy").click()
    panel.get_by_text("Could not finish").wait_for()
    # The card that opened the panel shuts it.
    cards.nth(2).click()
    assert panel.is_hidden() and cards.nth(2).get_attribute("aria-expanded") == "false"
    assert page.errors == [] and page.refused == []


def test_on_a_narrow_chat_the_panel_lies_over_it_and_a_file_gone_says_so(app, turn, browser, folder):
    page = _replied(app, turn, browser, folder, width=760, lang="zh")
    (folder / "plan.md").unlink()
    page.page.locator(".made-card").first.click()
    panel = page.page.locator(".reply-panel")
    panel.locator(".made-note").wait_for()
    assert panel.locator(".made-note").inner_text() == "文件已被移动或删除。"
    assert panel.locator(".reply-panel-actions").is_hidden()
    chat, side = page.page.locator(".chat-main").bounding_box(), panel.bounding_box()
    assert abs(side["x"] - chat["x"]) <= 1 and abs(side["width"] - chat["width"]) <= 1
    panel.get_by_role("button", name="关闭").click()
    assert panel.is_hidden()
    assert page.missing_words("zh") == [] and page.errors == []


def test_a_deck_a_word_document_and_a_sheet_are_drawn_as_they_look_from_their_own_words(app, turn, browser, folder):
    deck = "# <b>Launch</b> plan\nSpring 2027\n\n# Three numbers\n<!-- layout: stats -->\n- 180: visitors a day\n- 45%: return\n"
    report = "# Report\n\n## Summary\n\n1. First <i>step</i>\n2. Second\n\n| Item | Cost |\n|---|---:|\n| Rent | 100 |\n"
    sheet = "# Budget\n| Item | Cost |\n|---|---:|\n| Rent | 100 |\n| Staff | 300 |\n| Total | =SUM(B2:B3) |\n"
    writes = [call("write_file", path=name, content=text, folder=str(folder))
              for name, text in (("plan.pptx", deck), ("report.docx", report), ("budget.xlsx", sheet))]
    app.post("/api/look/toured")
    measured(app)
    # Each kind's skill first: a new file of its kind is made only after it (skills/tool.py MADE_WITH).
    skills = [call("use_skill", name=name) for name in ("powerpoint-deck", "word-document", "excel-workbook")]
    turn("Make the plan, the report and the budget", skills, *writes,
         call("present_files", paths=["plan.pptx", "report.docx", "budget.xlsx"], folder=str(folder)), say("Done."))
    page = browser.open(app)
    cards = page.page.locator(".made-card")
    cards.first.wait_for()
    panel = page.page.locator(".reply-panel")
    cards.nth(0).click()
    panel.locator(".fv-slide").nth(1).wait_for()
    assert panel.locator(".reply-panel-meta").inner_text().startswith("Presentation · 2 slides · ")
    assert panel.locator(".fv-slide").count() == 2
    assert panel.locator("[aria-label='Slide 1']").count() == 1
    words = panel.locator(".fv-deck").inner_text()
    assert "<b>Launch</b> plan" in words and "Spring 2027" in words and "visitors a day" in words
    assert panel.locator(".fv-deck b").count() == 0
    # Each slide is drawn 16:9 across the panel.
    box = panel.locator(".fv-slide").first.bounding_box()
    assert abs(box["width"] / box["height"] - 16 / 9) < 0.02
    cards.nth(1).click()
    panel.locator(".fv-page").first.wait_for()
    assert panel.locator(".reply-panel-meta").inner_text().startswith("Word document · 1 page · ")
    words = panel.locator(".fv-pages").inner_text()
    assert "Report" in words and "First <i>step</i>" in words and panel.locator(".fv-pages i").count() == 0
    assert panel.locator(".fv-wtable td, .fv-wtable th").count() == 4
    box = panel.locator(".fv-page").first.bounding_box()
    assert abs(box["height"] / box["width"] - 841.9 / 595.3) < 0.02
    cards.nth(2).click()
    panel.locator(".fv-grid").wait_for()
    assert panel.locator(".reply-panel-meta").inner_text().startswith("Spreadsheet · ")
    cells = panel.locator(".fv-grid td").all_inner_texts()
    assert cells[-2:] == ["Total", "400"] and "Rent" in cells
    assert page.errors == [] and page.refused == []
