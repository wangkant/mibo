"""A Word document drawn on its pages (fileview.js, as the panel and the pictures for the model draw it): what runs past a
page's foot goes on on the next page and nothing of it is lost. A long table goes on under its header, with a cell that spans
the cut on both sides of it; a paragraph is cut between two lines, never leaving one alone; a row taller than a page is cut
inside its cells; a heading goes with what it is kept with; a word longer than its line breaks; and a table of a thousand
rows is not drawn anew for each of its pages."""
from __future__ import annotations

import io

import pytest
from docx import Document
from docx.shared import Cm, Pt

from mibo.shell import office
from mibo.shell.office import look, preview_doc

pytestmark = pytest.mark.browser

# Each page's words by block, whether each part of it is within the page's text area, and its tables' rows.
DRAWN = """() => [...document.querySelectorAll(".fv-page-body")].map((body) => {
  const area = body.getBoundingClientRect();
  const box = document.createRange();
  const inside = [...body.querySelectorAll(".fv-run")].every((run) => {
    box.selectNodeContents(run);
    return [...box.getClientRects()].every((r) => r.bottom <= area.bottom + 2 && r.right <= area.right + 2);
  });
  return { inside, left: area.bottom - body.lastElementChild.getBoundingClientRect().bottom, high: area.height,
    texts: [...body.children].filter((one) => one.tagName !== "TABLE").map((one) => one.textContent),
    rows: [...body.querySelectorAll(":scope > table > tr")].map((row) => [...row.cells].map((cell) => cell.textContent)) };
})"""


@pytest.fixture
def drawn(app, browser):
    """The pages of a document's bytes, or of its preview, as the page draws them."""
    def draw(data: bytes | dict) -> list[dict]:
        view = {"sections": [{}], **data} if isinstance(data, dict) else preview_doc.document(data)
        page = browser.open(app, "/file-probe", settle=False)
        page.context.route(f"{app.url}/file-probe", lambda route: route.fulfill(
            body=look.page("pages", view), content_type="text/html"))
        page.page.goto(f"{app.url}/file-probe")
        page.page.locator(".fv-page").first.wait_for()
        assert page.errors == []
        return page.page.evaluate(DRAWN)
    return draw


def test_a_long_table_goes_on_under_its_header_with_every_row_on_a_page(drawn):
    rows = "".join(f"| Shop {n} | {n * 7} |\n" for n in range(1, 121))
    pages = drawn(office.make(".docx", f"# Sales\n\nBy shop.\n\n| Shop | Sold |\n|---|---:|\n{rows}\nThe end of it.\n"))
    assert len(pages) > 2 and all(page["inside"] for page in pages)
    assert [page["rows"][0] for page in pages if page["rows"]] == [["Shop", "Sold"]] * len(pages)
    assert [row for page in pages for row in page["rows"][1:]] == [[f"Shop {n}", str(n * 7)] for n in range(1, 121)]
    # The table starts under the paragraph before it, not on a page of its own.
    assert pages[0]["texts"] == ["Sales", "By shop."] and len(pages[0]["rows"]) > 20
    assert pages[-1]["texts"][-1] == "The end of it."


def test_a_table_whose_rows_are_kept_together_goes_on_the_next_page_and_each_section_has_its_own_margins(drawn):
    document = Document()
    document.sections[0].top_margin = 0
    for n in range(20):
        document.add_paragraph(f"line {n}")
    document.add_section().top_margin = Cm(3)
    for n in range(24):
        document.add_paragraph(f"line {n}")
    document.add_paragraph("Shops").paragraph_format.keep_with_next = True
    for row in (rows := document.add_table(rows=14, cols=1).rows):
        row.cells[0].text = "a shop"
        row.cells[0].paragraphs[0].paragraph_format.keep_with_next = row._tr is not rows[-1]._tr
    out = io.BytesIO()
    document.save(out)
    pages = drawn(out.getvalue())
    assert pages[0]["high"] > pages[1]["high"] * 1.1 and pages[1]["rows"] == []
    assert pages[2]["texts"] == ["Shops"] and len(pages[2]["rows"]) == 14


def test_paragraphs_are_cut_between_lines_and_every_word_is_kept(drawn):
    parts = [" ".join(f"word{n}-{k}" for k in range(60 + 40 * n)) for n in range(12)]
    pages = drawn(office.make(".docx", "\n\n".join(parts) + "\n"))
    assert len(pages) > 2 and all(page["inside"] for page in pages)
    assert "".join(text for page in pages for text in page["texts"]) == "".join(parts)
    # No page but the last is left with more than three lines free at its foot.
    assert all(page["left"] < page["high"] * 0.08 for page in pages[:-1])


def test_a_cell_that_spans_the_cut_is_on_both_pages(drawn):
    document = Document()
    table = document.add_table(rows=0, cols=2)
    for n in range(80):
        table.add_row().cells[1].text = f"line {n}"
    table.cell(0, 0).merge(table.cell(79, 0)).text = "All of them"
    out = io.BytesIO()
    document.save(out)
    pages = drawn(out.getvalue())
    assert len(pages) > 1 and all(page["inside"] for page in pages)
    assert pages[0]["rows"][0] == ["All of them", "line 0"]
    # Below the cut the spanning cell stands empty, and every other row has its one cell in the second column.
    assert pages[1]["rows"][0][0] == "" and len(pages[1]["rows"][0]) == 2
    assert [row[-1] for page in pages for row in page["rows"]] == [f"line {n}" for n in range(80)]


def test_a_row_taller_than_a_page_and_a_long_word_lose_nothing(drawn):
    document = Document()
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Experience"
    cell = table.cell(0, 1)
    cell.text = "https://example.org/" + "a" * 400
    for n in range(90):
        cell.add_paragraph(f"In {1930 + n} something was done.").runs[0].font.size = Pt(11)
    out = io.BytesIO()
    document.save(out)
    pages = drawn(out.getvalue())
    assert len(pages) > 1 and all(page["inside"] for page in pages)
    words = "".join(row[1] for page in pages for row in page["rows"])
    assert words == cell.text.replace("\n", "")


def test_rows_that_fit_a_page_only_without_the_header_and_one_with_a_picture_too_tall_lose_nothing(drawn):
    def line(words: str) -> dict:
        return {"runs": [{"t": words, "s": 11}], "s": 11, "lp": 16}

    def row(name: str, count: int, **more) -> dict:
        return {"cells": [{"blocks": [line(f"{name}-{k}") for k in range(count)]}], **more}

    # A page holds 40 lines of 16 points: each row alone fits it, and with the header above it does not.
    page = {"w": 612, "h": 792, "m": [72, 72, 72, 72]}
    table = {"cols": [468], "border": "#000000", "rows": [row("head", 3, head=1), row("a", 39), row("b", 39), row("c", 2)]}
    pages = drawn({"page": page, "blocks": [{"table": table}, line("After.")]})
    words = "".join("".join(cells) for one in pages for cells in one["rows"] if not cells[0].startswith("head"))
    assert words == "".join(f"{name}-{k}" for name, count in (("a", 39), ("b", 39), ("c", 2)) for k in range(count))
    assert all(one["inside"] for one in pages) and pages[-1]["texts"] == ["After."]
    # Under a row of 39 lines there is room for one more, not for the two a paragraph is cut after: no cell is left empty.
    long = {"cells": [{"blocks": [line("name")]}, {"blocks": [line("words " * 900)]}]}
    pages = drawn({"page": page, "blocks": [{"table": {"cols": [234, 234], "border": "#000000", "rows": [
        {"cells": [{"blocks": [line(f"a-{k}") for k in range(39)]}, {"blocks": []}]}, long]}}]})
    assert [row[0] for row in pages[1]["rows"]] == ["name"] and len(pages[0]["rows"]) == 1
    assert "".join(row[1] for one in pages for row in one["rows"]) == "words " * 900
    # A picture taller than the page stays on one, and the rows after it still come.
    tall = {"cells": [{"blocks": [{"runs": [{"img": "", "w": 200, "h": 900}], "s": 11}]}]}
    pages = drawn({"page": page, "blocks": [{"table": {**table, "rows": [tall, row("d", 2)]}}]})
    assert [cells for one in pages for cells in one["rows"]][-1] == ["d-0d-1"]


def test_a_very_long_table_is_not_drawn_anew_for_every_page(app, browser):
    view = preview_doc.document(office.make(".docx", "| Shop | Sold |\n|---|---:|\n| A | 7 |\n"))
    (table,) = (block["table"] for block in view["blocks"] if "table" in block)
    table["rows"] += table["rows"][1:] * 1199
    page = browser.open(app, "/file-probe", settle=False)
    page.page.add_init_script("""(() => { const make = Document.prototype.createElement; window.__rows = 0;
      Document.prototype.createElement = function (tag, ...more) {
        window.__rows += tag === "tr"; return make.call(this, tag, ...more); }; })()""")
    page.context.route(f"{app.url}/file-probe", lambda route: route.fulfill(
        body=look.page("pages", view), content_type="text/html"))
    page.page.goto(f"{app.url}/file-probe")
    shown = page.page.locator(".fv-page tr").count()
    # The header on every page, the 1,200 rows once; each row made about four times, not once for each page before it.
    assert shown == 1200 + page.page.locator(".fv-page").count() and page.page.evaluate("window.__rows") < 5 * shown


def test_a_heading_goes_to_the_next_page_with_what_it_is_kept_with(drawn):
    def line(words: str, **more) -> dict:
        return {"runs": [{"t": words, "s": 11}], "s": 11, **more}

    # Forty lines of 16 points in 660: the heading is the last that fits, its paragraph of three lines does not.
    view = {"page": {"w": 612, "h": 792, "m": [66, 72, 66, 72]},
            "blocks": [*(line(f"line {n}", lp=16) for n in range(40)), line("Heading", lp=16, kn=1),
                       line("words " * 40, lp=16), line("Alone", lp=16, kn=1)]}
    first, second = drawn(view)
    assert first["texts"][-1] == "line 39" and second["texts"] == ["Heading", "words " * 40, "Alone"]
    # With nothing before them on the page, the kept lines stay where they are.
    whole = drawn({**view, "blocks": [line(f"kept {n}", lp=16, kn=1) for n in range(60)]})
    assert [text for page in whole for text in page["texts"]] == [f"kept {n}" for n in range(60)] and len(whole) == 2
