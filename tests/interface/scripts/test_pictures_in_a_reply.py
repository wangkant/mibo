"""A picture a reply gives is seen in the reply itself (madepictures.js), at its own size at most and never taller than the
view allows, its room kept from before it is loaded; several stand in a grid of even cells; its name is under it with the
presses every file has, and a press opens it large over the chat, another there beside it. What is clear in it stands
on a ground it is read on in either theme. One that cannot be read, or that left, says so in a row. A file the reply both
changed and gave is told of once: its row holds the changes and their undo (activity.js)."""
from __future__ import annotations

import io

import pytest
from harness.folders import granted
from harness.model import call, say
from harness.page import measured
from PIL import Image

from mibo.text import i18n

pytestmark = pytest.mark.browser
HEAD = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}">'


def _raster(w: int, h: int, color="teal") -> bytes:
    out = io.BytesIO()
    Image.new("RGBA", (w, h), color).save(out, "PNG")
    return out.getvalue()


@pytest.fixture
def folder(app, tmp_path, monkeypatch):
    monkeypatch.setenv("SHELL_OPEN_DRY", "1")
    app.post("/api/look/toured")
    measured(app)
    place = tmp_path / "work"
    place.mkdir()
    return granted(app, place)


def _given(turn, folder, *names: str) -> None:
    turn("Show me", call("present_files", paths=list(names), folder=str(folder)), say("Here."))


def test_each_picture_has_its_own_size_within_the_view_and_its_room_before_it_is_loaded(app, turn, browser, folder):
    for name, size in (("wide.png", (2400, 1200)), ("tall.png", (600, 5000)), ("small.png", (60, 40))):
        (folder / name).write_bytes(_raster(*size))
        _given(turn, folder, name)
    (folder / "icon.svg").write_text(HEAD.format(w=24, h=24) + "<title>A house</title><path d='M3 11 12 3l9 8'/></svg>",
                                     encoding="utf-8")
    _given(turn, folder, "icon.svg")
    held, loads = [], []

    def hold(route) -> None:
        if loads:
            route.continue_()
        else:
            held.append(route)
    page = browser.open(app, settle=False, first=lambda p: p.route("**/api/shell/made/picture*", hold))
    p = page.page
    p.locator(".made-see").nth(3).wait_for()
    boxes = """(nodes) => nodes.map((n) => { const box = n.getBoundingClientRect(); return [Math.round(box.width), Math.round(box.height)]; })"""
    before = p.locator(".made-see").evaluate_all(boxes)
    assert before[0] == [560, 280] and before[2] == [60, 40]
    # A very long one shows its beginning, as high as the view allows; a drawing's lines are drawn up without a blur.
    assert before[1][1] <= 440 and before[1][0] < 220 and before[3] == [240, 240]
    # Each is asked for as it comes near, and its room is the same once it has come.
    loads.append(True)
    while held:
        held.pop().continue_()
    for n in range(4):
        p.locator(".made-see").nth(n).scroll_into_view_if_needed()
        p.locator(".made-see").nth(n).locator("img").wait_for()
    assert p.locator(".made-see").evaluate_all(boxes) == before
    assert p.locator(".made-see img").evaluate_all("(nodes) => nodes.map((n) => n.alt)") == [
        "wide.png", "tall.png", "small.png", "A house (icon.svg)"]
    assert p.locator(".made-see.cut").count() == 1
    assert page.errors == [] and page.refused == []


def test_several_stand_in_even_cells_and_one_opens_over_the_chat_then_beside_it(app, turn, browser, folder):
    for n in range(8):
        (folder / f"{n}.png").write_bytes(_raster(900, 600))
    _given(turn, folder, *[f"{n}.png" for n in range(8)])
    page = browser.open(app)
    p = page.page
    cells = p.locator(".made-see:visible")
    cells.first.wait_for()
    assert cells.count() == 6
    p.get_by_role("button", name="Show all 8 images").click()
    assert cells.count() == 8
    at = cells.evaluate_all("(nodes) => nodes.map((n) => { const b = n.getBoundingClientRect(); return [Math.round(b.x), Math.round(b.width), Math.round(b.height)]; })")
    assert len({x for x, _, _ in at}) == 3 and len({tuple(size) for _, *size in at}) == 1
    # Its name and the two presses every file has are under each.
    assert p.locator(".made-pic-foot").first.locator("button").count() == 2
    cells.first.click()
    panel, large = p.locator(".reply-panel"), p.locator(".made-large")
    large.locator("img").wait_for()
    assert panel.locator(".reply-panel-meta").inner_text() == "900 × 600"
    # Over the whole chat, no larger than it is; a press has it beside the conversation, another over it again.
    assert large.bounding_box()["width"] > 850 and p.locator(".chat-main .chat-scroll").is_hidden()
    large.click()
    assert large.bounding_box()["width"] < 600 and p.locator(".chat-main .chat-scroll").is_visible()
    large.click()
    p.keyboard.press("Escape")
    assert panel.is_hidden() and p.locator(".chat-main .chat-scroll").is_visible()
    assert cells.first.evaluate("(node) => node === document.activeElement")
    assert page.errors == [] and page.refused == []


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_what_is_clear_in_a_picture_stands_on_a_ground_it_is_read_on(app, turn, browser, folder, scheme):
    for name, ink in (("dark.svg", "#111"), ("light.svg", "#fff")):
        (folder / name).write_text(HEAD.format(w=80, h=80) + f"<rect x='20' y='20' width='40' height='40' fill='{ink}'/></svg>",
                                   encoding="utf-8")
    (folder / "full.png").write_bytes(_raster(80, 80))
    _given(turn, folder, "dark.svg", "light.svg", "full.png")
    page = browser.open(app, first=lambda p: p.emulate_media(color_scheme=scheme))
    page.page.locator(".made-see img").nth(2).wait_for()
    page.settle()
    grounds = page.page.locator(".made-see").evaluate_all("(nodes) => nodes.map((n) => [n.classList.contains('clear'), getComputedStyle(n).backgroundColor])")
    assert grounds[0] == [True, "rgb(255, 255, 255)"] and grounds[1] == [True, "rgb(29, 29, 31)"] and grounds[2][0] is False


def test_one_that_cannot_be_read_or_that_left_says_so_in_a_row_of_its_own(app, turn, browser, folder):
    (folder / "torn.png").write_bytes(_raster(80, 80)[:60])
    (folder / "no.png").write_bytes(b"no picture")
    (folder / "gone.png").write_bytes(_raster(80, 80))
    (folder / "kept.png").write_bytes(_raster(80, 80))
    _given(turn, folder, "torn.png", "no.png", "gone.png", "kept.png")
    (folder / "gone.png").unlink()
    page = browser.open(app, lang="zh")
    p = page.page
    p.locator(".made-see img").wait_for()
    p.locator(".made-row", has_text="torn.png").wait_for()
    told = {row.split("\n")[0]: row.split("\n")[1] for row in p.locator(".made-row").all_inner_texts()}
    assert told["torn.png"].endswith("图片已损坏或无法读取") and told["no.png"].endswith("图片已损坏或无法读取")
    assert told["gone.png"] == "文件已移动或删除" and p.locator(".made-see").count() == 1
    # Gone while it is in sight: the press on it says so, and a row takes its place.
    (folder / "kept.png").unlink()
    p.locator(".made-see").click()
    p.locator(".reply-panel .made-note").wait_for()
    p.locator(".made-gone", has_text="kept.png").wait_for()
    assert p.locator(".made-see").count() == 0
    assert page.missing_words("zh") == [] and page.errors == []


def test_a_new_file_given_has_its_undo_under_the_reply(app, turn, browser, folder):
    turn("Write the plan", call("write_file", path="plan.md", content="# Plan\n"), call("present_files", paths=["plan.md"]),
         say("Written."))
    page = browser.open(app)
    p = page.page
    held = p.locator(".act-src > .act-undo")
    held.wait_for()
    assert p.locator(".act-chg > .out-row").is_hidden() and held.inner_text() == i18n.t("activity.undoTurn", "en")
    held.click()
    # Taken back, the file is given no more, and the line that says so stands in its place.
    p.locator(".act-chg > .out-row").get_by_text("Undone").wait_for()
    assert p.locator(".made-files").is_hidden() and held.count() == 0 and page.errors == []


def test_a_file_changed_and_given_is_told_of_once_with_its_changes_and_their_undo_under_the_reply(app, turn, browser, folder):
    turn("Write the plan", call("write_file", path="plan.md", content="# Plan\n"), say("Written."))
    turn("Name the day", call("edit_file", path="plan.md", old_string="# Plan", new_string="# Plan for Monday"),
         call("present_files", paths=["plan.md"]), say("Changed."))
    page = browser.open(app)
    p = page.page
    held, changes = p.locator(".act-src > .act-chg-open"), p.locator(".act-chg").last
    held.wait_for()
    assert changes.locator(":scope > .out-row").is_hidden() and held.inner_text() == "Changes in this reply"
    held.click()
    assert held.get_attribute("aria-expanded") == "true" and changes.locator(".act-chg-name").inner_text() == "plan.md"
    changes.locator(".act-chg-foot").get_by_role("button", name="Undo").click()
    # Taken back, the file is given no more, and the line that says so stands in its place.
    changes.locator(":scope > .out-row").get_by_text("Undone").wait_for()
    assert p.locator(".made-files").is_hidden() and page.errors == []


def test_a_changed_file_says_in_one_line_where_and_opens_as_it_is_now(app, turn, browser, folder):
    turn("Write the hours", call("write_file", path="hours.txt", content="Hours\n\nWeekdays 9 to 18\nSunday closed\nCall us\n",
                                 folder=str(folder)), say("Written."))
    turn("Open later in hours.txt", call("edit_file", path="hours.txt", old_string="9 to 18", new_string="9 to 20", folder=str(folder)),
         call("edit_file", path="hours.txt", old_string="Call us\n", new_string="", folder=str(folder)), say("Changed."))
    page = browser.open(app)
    p = page.page
    line = p.locator(".act-chg").last
    line.locator(".act-chg-head").wait_for()
    assert line.locator(".out-name").inner_text() == "hours.txt"
    assert line.locator(".act-chg-head").inner_text() == "Changed in 2 places"
    # Nothing of the change opens by itself; one press shows the file whole, as it is now.
    assert line.locator(".chg").count() == 1 and line.locator(".chg").is_hidden()
    line.locator(".act-chg-head").click()
    shown = line.locator(".chg-line:visible")
    assert [text.strip("\u200b") for text in shown.all_text_contents()] == [
        "Hours", "", "Weekdays 9 to 20", "Sunday closed", "1 line removed"]
    assert line.locator("mark").all_text_contents() == ["20"]
    line.get_by_role("button", name="Show previous text").click()
    assert "Weekdays 9 to 18" in shown.all_text_contents() and "Call us" in shown.all_text_contents()
    assert "+" not in line.inner_text() and "−" not in line.inner_text() and page.errors == []
