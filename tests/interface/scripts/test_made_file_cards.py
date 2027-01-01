"""Under a reply whose turn gave the person files (present_files, madefiles.js): a picture as it is, with its name
and presses under it, and a row for each other file, with its first page or the sign of its kind, naming the file and, beside the name, its pages, or the type its
name gives and its size, with two presses at its end, Download and Show in folder. A press on the rest, or Enter on a focused
card, opens the file in the panel beside the chat (replypanel.js),
a column of its own on a wide chat and over the chat on a narrow one, with its text (a page's markup as text), its
picture, a PDF's pages in the browser's own viewer (its words where there is none), or a line saying it cannot be shown here; Markdown is drawn as it reads with its source a press away, and a
deck, a Word document or a sheet as it looks, from the file alone (fileview.js); nothing of any file is ever an
element of the page. The panel's header holds the same two, the program it opens in by its name, and the rest in a menu;
a program is never opened from there. A file moved or deleted keeps its row, which says so. Esc closes the panel and gives the card back the focus, and a second press of the card shuts it."""
from __future__ import annotations

import base64
import os
import shutil
import sys
from pathlib import Path

import pytest
from harness.folders import granted
from harness.model import call, say
from harness.page import measured
from harness.wait import until

from mibo.shell import library
from mibo.shell.grants import KNOWN, known_folder

pytestmark = pytest.mark.browser

# The smallest PNG: one transparent pixel.
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==")
PLAN = "# Plan\n<b>Three steps</b>\n"
PROGRAM = b"MZ\x00\x00binary"
# The row's height: its first page, 36px high, and the room around it (chat.css .out-thumb).
CARD_HEIGHT = 56
REVEAL = "Show in Finder" if sys.platform == "darwin" else "Show in folder"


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


def _menu(page, panel) -> list[str]:
    """The words of the panel's menu, opened."""
    panel.get_by_role("button", name="More actions").click()
    return page.page.locator(".made-menu [role=menuitem]").all_inner_texts()


def _bytes(page, count: int) -> str:
    """A size in bytes as the page says it, in its own language."""
    return page.page.evaluate(
        "(n) => new Intl.NumberFormat(paI18n.locale, { style: 'unit', unit: 'byte', unitDisplay: 'long' }).format(n)",
        count)


def test_each_file_is_a_line_that_opens_it_beside_a_wide_chat(app, turn, browser, folder):
    page = _replied(app, turn, browser, folder)
    cards = page.page.locator(".made-card")
    told = "(nodes) => nodes.map((n) => [n.querySelector('.out-name').textContent, " \
           "n.querySelector('.out-about').textContent, n.title])"
    assert cards.evaluate_all(told) == [
        ["plan.md", f"MD · {_bytes(page, (folder / 'plan.md').stat().st_size)}", str(folder / "plan.md")],
        ["setup.exe", f"EXE · {_bytes(page, len(PROGRAM))}", str(folder / "setup.exe")]]
    # A row begins on the edge of the reply's words, is as tall as its first page with room around it, and the presses of all
    # stand in one column near the names.
    boxes = cards.evaluate_all("""(nodes) => nodes.map((n) => {
            const line = n.closest(".line").getBoundingClientRect(), row = n.parentElement.getBoundingClientRect();
            return [n.firstElementChild.getBoundingClientRect().left - line.left, row.right, line.right, n.offsetHeight]; })""")
    for left, right, end, height in boxes:
        assert abs(left) <= 1 and right == boxes[0][1] < end - 200 and height >= CARD_HEIGHT
    page.in_front()
    cards.nth(0).focus()
    page.page.keyboard.press("Enter")
    panel = page.page.get_by_role("complementary", name="File")
    panel.locator(".fv-md").wait_for()
    assert panel.locator(".reply-panel-name").inner_text() == "plan.md"
    assert panel.locator(".reply-panel-meta").inner_text() == _bytes(page, (folder / "plan.md").stat().st_size)
    assert panel.locator(".reply-panel-name").get_attribute("title") == str(folder)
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
    assert panel.locator(".reply-panel-tools button").evaluate_all("(nodes) => nodes.map((n) => n.title)") == [
        "Open", "Download", REVEAL, "More actions"]
    assert _menu(page, panel) == ["Save as…"] + (["Copy file"] if sys.platform == "win32" else [])
    # Its keys walk it, and Esc shuts the menu alone.
    page.page.keyboard.press("Escape")
    assert page.page.evaluate("document.activeElement.matches('.made-more')") and panel.is_visible()
    # Beside the conversation, not over it.
    thread, side = page.page.locator(".chat-main .chat-scroll").bounding_box(), panel.bounding_box()
    assert thread["x"] + thread["width"] <= side["x"] + 1
    # The conversation is laid out by the width it is left, with no room for the character's face, and its words share their
    # edge with the box under them.
    assert page.page.locator(".chat-main .ai-face").first.is_hidden()
    words, box = (page.page.locator(f".chat-main {one}").first.bounding_box() for one in (".say", ".chat-composer"))
    assert abs(words["x"] - box["x"]) <= 1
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
    cards, picture = page.page.locator(".made-card"), page.page.locator(".made-see")
    page.page.wait_for_function("() => document.querySelector('.made-see img')?.naturalWidth === 1")
    picture.click()
    page.page.wait_for_function("() => document.querySelector('.reply-panel .made-large img')?.naturalWidth === 1")
    assert page.page.locator(".made-large img").get_attribute("src").startswith("blob:")
    # Beside the conversation, another card changes what the one panel shows.
    page.page.locator(".made-large").click()
    cards.nth(1).click()
    panel = page.page.locator(".reply-panel")
    panel.locator(".made-note").wait_for()
    assert panel.locator(".made-note").inner_text() == (
        "This file can't be previewed")
    assert panel.locator(".reply-panel-name").inner_text() == "setup.exe" and panel.count() == 1
    assert picture.get_attribute("aria-expanded") == "false"
    # A program is never opened from here; it can still be saved, shown and copied.
    assert panel.locator(".made-open").count() == 0
    if sys.platform == "win32":
        _menu(page, panel)
        page.page.get_by_role("menuitem", name="Copy file").click()
        panel.get_by_text("Copied").wait_for()
    # In a page with no app window there is no Save As dialog to show: the press says it could not finish.
    _menu(page, panel)
    page.page.get_by_role("menuitem", name="Save as…").click()
    panel.get_by_text("Couldn't finish").wait_for()
    # The card that opened the panel shuts it.
    cards.nth(1).click()
    assert panel.is_hidden() and cards.nth(1).get_attribute("aria-expanded") == "false"
    assert page.errors == [] and page.refused == []


def test_on_a_narrow_chat_the_panel_lies_over_it_and_a_file_gone_says_so(app, turn, browser, folder):
    page = _replied(app, turn, browser, folder, width=760, lang="zh")
    (folder / "plan.md").unlink()
    page.page.locator(".made-card").first.click()
    panel = page.page.locator(".reply-panel")
    panel.locator(".made-note").wait_for()
    assert panel.locator(".made-note").inner_text() == "文件已移动或删除"
    assert panel.locator(".reply-panel-tools").is_hidden()
    assert page.page.locator(".made-gone").text_content().startswith("plan.md")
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
    # How each kind is made first (shell/office/guide.py).
    told = [call("write_file", path=f"new{ext}", content="") for ext in (".pptx", ".docx", ".xlsx")]
    turn("Make the plan, the report and the budget", told, *writes,
         call("present_files", paths=["plan.pptx", "report.docx", "budget.xlsx"], folder=str(folder)), say("Done."))
    page = browser.open(app)
    cards = page.page.locator(".made-card")
    cards.first.wait_for()
    # On its row its first slide alone, in the same kind of frame, which takes no press and no focus.
    small = cards.nth(0).locator("iframe.fv-deck")
    small.content_frame.locator(".slide").get_by_text("Spring 2027").wait_for()
    assert small.content_frame.locator(".slide").count() == 1 and small.content_frame.locator(".slide-no").is_hidden()
    assert small.bounding_box()["height"] < 60 and small.content_frame.locator(".slide").bounding_box()["width"] <= 73
    assert small.get_attribute("sandbox") == "allow-scripts" and small.get_attribute("tabindex") == "-1"
    panel = page.page.locator(".reply-panel")
    cards.nth(0).click()
    # A deck is drawn in a frame that has none of the page's rights, whatever its file brings.
    assert panel.locator("iframe.fv-deck").get_attribute("sandbox") == "allow-scripts"
    slides = panel.frame_locator("iframe.fv-deck")
    slides.locator(".slide").nth(1).get_by_text("visitors a day").wait_for()
    panel.locator(".reply-panel-meta").get_by_text("2 slides", exact=True).wait_for()
    assert slides.locator(".slide").count() == 2
    # Its words are read by a screen reader too, under its number.
    assert slides.get_by_role("group", name="Slide 1").count() == 1
    words = slides.locator("body").inner_text()
    assert "<b>Launch</b> plan" in words and "Spring 2027" in words
    # The frame is as high as its slides, so the panel alone scrolls; each slide is drawn 16:9 across it.
    def foot(node) -> float:
        box = node.bounding_box()
        return box["y"] + box["height"]
    until(lambda: foot(slides.locator(".slide").last) <= foot(panel.locator("iframe.fv-deck")) + 1, 10, 0.05, "the frame as high as its slides")
    whole = panel.locator("iframe.fv-deck").bounding_box()
    box = slides.locator(".slide").first.bounding_box()
    assert abs(box["width"] / box["height"] - 16 / 9) < 0.02 and box["x"] + box["width"] <= whole["x"] + whole["width"]
    cards.nth(1).click()
    panel.locator(".fv-page").first.wait_for()
    assert panel.locator(".reply-panel-meta").inner_text() == "1 page"
    # So does the row, where all of the document has come.
    assert cards.nth(1).locator(".out-about").inner_text() == "1 page"
    # A document and a deck can be saved as a PDF too; what refuses it is said under the title, and stays.
    assert _menu(page, panel)[:2] == ["Save as…", "Save as PDF"]
    page.page.route("**/api/shell/made/pdf", lambda route: route.fulfill(status=400, json={"error": "pdf_browser"}))
    page.page.get_by_role("menuitem", name="Save as PDF").click()
    panel.locator(".reply-panel-meta").get_by_text("needs Microsoft Edge, Google Chrome or Chromium").wait_for()
    words = panel.locator(".fv-pages").inner_text()
    assert "Report" in words and "First <i>step</i>" in words and panel.locator(".fv-pages i").count() == 0
    assert panel.locator(".fv-wtable td, .fv-wtable th").count() == 4 and panel.get_by_role("group", name="Page 1").count() == 1
    box = panel.locator(".fv-page").first.bounding_box()
    assert abs(box["height"] / box["width"] - 841.9 / 595.3) < 0.02
    cards.nth(2).click()
    panel.locator(".fv-grid").wait_for()
    cells = panel.locator(".fv-grid td").all_inner_texts()
    assert cells[-2:] == ["Total", "400"] and "Rent" in cells
    assert "Save as PDF" not in _menu(page, panel)
    assert page.errors == [] and page.refused == []


def _pdf(words: str) -> bytes:
    """A PDF of one page that carries `words`."""
    stream = f"BT /F1 24 Tf 72 700 Td ({words}) Tj ET"
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [4 0 R] /Count 1 >>",
               "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
               "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> "
               "/Contents 5 0 R >>", f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream"]
    out, offsets = b"%PDF-1.4\n", []
    for n, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{n} 0 obj\n{body}\nendobj\n".encode()
    start = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    return out + f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n".encode()


def _pdf_panel(app, turn, browser, folder, **opened):
    """The panel beside the chat showing report.pdf, which the turn gave."""
    (folder / "report.pdf").write_bytes(_pdf("Quarterly report"))
    app.post("/api/look/toured")
    measured(app)
    turn("Give me the report", call("present_files", paths=["report.pdf"], folder=str(folder)), say("Here it is."))
    page = browser.open(app, **opened)
    page.page.locator(".made-card").first.click()
    return page, page.page.get_by_role("complementary", name="File")


def test_a_pdf_shows_its_pages_in_the_webviews_own_viewer(app, turn, browser, folder):
    # Whether the viewer draws it is the window's own (tools/window_smoke.py): here, that it is given the file whole.
    page, panel = _pdf_panel(app, turn, browser, folder, before=(
        "Object.defineProperty(Navigator.prototype, 'pdfViewerEnabled', { get: () => true });"
        "const make = URL.createObjectURL; URL.createObjectURL = (blob) => { const url = make(blob);"
        " (window.blobs ||= {})[url] = blob; return url; };"))
    assert panel.locator(".reply-panel-name").inner_text() == "report.pdf"
    frame = panel.locator("iframe.fv-pdf")
    frame.wait_for()
    # A blob of the bytes the page fetched with its token, as wide as the panel at first.
    assert frame.get_attribute("src").startswith("blob:http://127.0.0.1") and frame.get_attribute("src").endswith("#view=FitH")
    assert frame.get_attribute("title") == "report.pdf"
    given = page.page.evaluate("""async (frame) => { const blob = window.blobs[frame.src.split("#")[0]];
        return [blob.type, Array.from(new Uint8Array(await blob.arrayBuffer()))]; }""", frame.element_handle())
    assert given == ["application/pdf", list((folder / "report.pdf").read_bytes())]
    # It fills the panel under its header, the viewer's own scrolling in it.
    body, whole = panel.locator(".reply-panel-body").bounding_box(), frame.bounding_box()
    assert abs(whole["height"] - body["height"]) <= 1 and abs(whole["width"] - body["width"]) <= 1
    assert panel.locator(".made-text, .made-cut").count() == 0
    # Where the test browser has a viewer, its own chrome:// files are the only others asked for.
    assert page.errors == [] and [url for url in page.refused if not url.startswith("chrome://")] == []


def test_where_the_webview_has_no_pdf_viewer_a_pdf_shows_its_words(app, turn, browser, folder):
    page, panel = _pdf_panel(app, turn, browser, folder,
                             before="Object.defineProperty(Navigator.prototype, 'pdfViewerEnabled', { get: () => false });")
    assert panel.locator(".made-text").inner_text() == "[page 1]\nQuarterly report"
    assert panel.locator("iframe").count() == 0 and page.errors == []


def test_a_row_takes_its_file_further_without_opening_it_and_says_what_it_did(app, turn, browser, folder):
    app.post("/api/look/toured")
    measured(app)
    names = [f"part {n}.md" for n in range(1, 8)]
    turn("Write the seven parts", *[call("write_file", path=name, content=PLAN, folder="scratch") for name in names],
         call("present_files", paths=names, folder="scratch"), say("Done."))
    downloads = Path(known_folder(dict(KNOWN)["downloads"]))
    downloads.mkdir(parents=True, exist_ok=True)
    (downloads / "part 3.md").write_text("another", encoding="utf-8")
    page = browser.open(app)
    rows, panel = page.page.locator(".made-row"), page.page.locator(".reply-panel")
    rows.first.wait_for()
    # Many files stay a short list until the rest are asked for.
    assert rows.count() == 7 and rows.locator("visible=true").count() == 4
    page.page.get_by_role("button", name="Show all 7 files").click()
    assert rows.locator("visible=true").count() == 7
    # In sight without the pointer, and by the keys: after the card come its two.
    page.in_front()
    rows.first.locator(".made-card").focus()
    page.page.keyboard.press("Tab")
    assert page.page.evaluate("document.activeElement.getAttribute('aria-label')") == "Download: part 1.md"
    page.page.keyboard.press("Enter")
    rows.first.get_by_text("Saved to Downloads").wait_for()
    assert (downloads / "part 1.md").is_file() and panel.count() == 0
    # One kept here goes there before it is shown, and says so; nothing opened beside the chat.
    rows.nth(1).get_by_role("button", name=REVEAL).click()
    rows.nth(1).get_by_text("Saved to Downloads").wait_for()
    assert (downloads / "part 2.md").is_file() and panel.count() == 0
    # Where another file there has its name, it is told by the name it got, and the row is of that one.
    rows.nth(2).get_by_role("button", name="Download").click()
    rows.nth(2).get_by_text("Saved to Downloads as part 3 (2).md").wait_for()
    assert rows.nth(2).locator(".out-name").inner_text() == "part 3 (2).md"
    assert (downloads / "part 3.md").read_text(encoding="utf-8") == "another"
    # The panel tells of the same file, now in that folder.
    rows.first.locator(".made-card").click()
    panel.locator(".fv-md").wait_for()
    assert panel.locator(".reply-panel-name").get_attribute("title") == os.path.realpath(downloads)
    # Theirs and the kept copy gone while the row is in sight: the press says so, and the row stays to say it.
    (downloads / "part 2.md").unlink()
    shutil.rmtree(library.root(app.home) / "files")
    rows.nth(1).get_by_role("button", name=REVEAL).click()
    rows.nth(1).locator(".made-gone").get_by_text("moved or deleted").wait_for()
    assert page.errors == [] and page.refused == []
