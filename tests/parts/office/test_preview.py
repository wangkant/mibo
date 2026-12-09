"""The panel draws a deck, a Word document, a workbook and a CSV file as they look, from the file alone (office/
preview_deck.py, preview_doc.py, preview_sheet.py): no Office program runs. What it hands the page is data: numbers,
plain strings and colours in the two forms made here, pictures only as data: URLs of a PNG or JPEG made here; and
read_file shows a deck's design and speaker notes, so a palette is changed in one edit and a deck written again keeps
its notes."""
from __future__ import annotations

import io
import json
import re

import pytest
from docx import Document
from docx.shared import Pt, RGBColor
from openpyxl import Workbook
from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches
from pptx.util import Pt as SlidePt

from mibo.shell import files, office
from mibo.shell.office import preview_deck, preview_doc, preview_sheet

# The only forms a colour may take in a preview, and a picture.
COLOR = re.compile(r"#[0-9a-f]{6}|rgba\(\d{1,3}, \d{1,3}, \d{1,3}, (?:0|1|0?\.\d+)\)")
PICTURE = re.compile(r"data:image/(?:png|jpeg);base64,[A-Za-z0-9+/=]+")


def _strings(value, key: str = ""):
    """Every string in a preview with the key it is under."""
    if isinstance(value, dict):
        for k, item in value.items():
            yield from _strings(item, k)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item, key)
    elif isinstance(value, str):
        yield key, value


def _colors_and_pictures_are_only_made_here(preview: dict) -> None:
    for key, text in _strings(preview):
        if key in ("c", "fill", "bg", "ln", "color", "hl"):
            assert COLOR.fullmatch(text), (key, text)
        # A chart's text and lines: a colour, "none" for a line it hides, "" for one it leaves to the page.
        if key in ("ink", "leg", "li", "grid", "axis", "edge"):
            assert COLOR.fullmatch(text) or text in ("", "none"), (key, text)
        if key in ("img", "src") or text.startswith("data:"):
            assert PICTURE.fullmatch(text), key


def _png(color=(200, 40, 40)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (40, 30), color).save(out, "PNG")
    return out.getvalue()


def _texts(slide: dict) -> list[str]:
    return ["".join(run.get("t", "") for p in shape["text"]["paras"] for run in p.get("runs", []))
            for shape in slide["shapes"] if shape.get("text")]


def test_a_deck_made_here_is_drawn_slide_by_slide_in_its_own_colours_and_text() -> None:
    data = office.make(".pptx", """---
background: "#FFFFFF"
primary: "#1B3A5C"
accent: "#F18F01"
heading-font: Georgia
---
# 年度回顾
2026 年 12 月

# 三个数字
<!-- layout: stats -->
- 180 人：日均客流
- 45%：复购率

# 销量
```chart
| 月 | 杯 |
|---|---|
| 1 月 | 10 |
| 2 月 | 20 |
```
""")
    scene = preview_deck.deck(data)
    assert (scene["w"], scene["h"], scene["count"]) == (960.0, 540.0, 3) and "cut" not in scene
    cover, stats, chart = scene["slides"]
    # The title slides sit on the primary; the rest on the page.
    assert cover["bg"] == {"fill": "#1b3a5c"} and stats["bg"] == {"fill": "#ffffff"}
    assert "年度回顾" in _texts(cover) and "2026 年 12 月" in _texts(cover)
    title = next(s for s in stats["shapes"] if s.get("text") and _texts({"shapes": [s]}) == ["三个数字"])
    run = title["text"]["paras"][0]["runs"][0]
    assert run["c"] == "#1b3a5c" and run["f"][0] == "Georgia" and run["b"] == 1
    assert {"180 人日均客流", "45%复购率"} <= set(_texts(stats))
    drawn = next(s for s in chart["shapes"] if s["k"] == "chart")
    assert drawn["chart"]["cats"] == ["1 月", "2 月"] and drawn["chart"]["series"][0]["v"] == [10, 20]
    for slide in scene["slides"]:
        for shape in slide["shapes"]:
            assert shape["x"] >= 0 and shape["x"] + shape["w"] <= 960.5 and shape["y"] + shape["h"] <= 540.5
    _colors_and_pictures_are_only_made_here(scene)


def test_a_charts_text_and_lines_are_drawn_in_the_colours_the_deck_gives_them() -> None:
    from mibo.shell.office import design

    data = office.make(".pptx", """---
background: "#1E1E2E"
text: "#F5F5F5"
primary: "#F28C28"
title-slides: dark
---
# Newspapers
A strip

# Newspapers by year
```chart bar
| Year | Papers |
|---|---|
| 1980 | 300 |
| 2000 | 2580 |
```

# Readers
```chart pie
| Who | Share |
|---|---|
| Office | 60 |
| School | 40 |
```
""")
    _, bars, pie = preview_deck.deck(data)["slides"]
    drawn = next(s for s in bars["shapes"] if s["k"] == "chart")["chart"]
    # On the dark page every text of the chart is in the deck's light text colour (tx1), so it reads (WCAG AA);
    # gridlines and the axis are the theme's colours the deck gives them, none of a light deck's greys.
    page = bars["bg"]["fill"].lstrip("#")
    assert drawn["ink"] == drawn["leg"] == drawn["series"][0]["li"] == "#f5f5f5"
    assert design.ratio(drawn["ink"].lstrip("#"), page) >= 4.5
    assert drawn["grid"] not in ("", "none", "#e5e5e5") and drawn["axis"] not in ("", "none", "#bfbfbf")
    slices = next(s for s in pie["shapes"] if s["k"] == "chart")["chart"]
    # A pie's slices are parted by the page's own colour.
    assert slices["series"][0]["edge"] == "#" + page and slices["series"][0]["li"] == "#f5f5f5"
    _colors_and_pictures_are_only_made_here(preview_deck.deck(data))


def test_any_deck_is_drawn_from_its_layouts_master_and_parts_with_its_pictures_tables_and_hidden_slides() -> None:
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = "<b>Quarterly</b> review"
    slide.placeholders[1].text_frame.text = "Revenue up"
    slide.shapes.add_picture(io.BytesIO(_png()), Inches(5), Inches(4), Inches(2), Inches(1.5))
    table = slide.shapes.add_table(2, 2, Inches(0.5), Inches(5), Inches(4), Inches(1)).table
    table.cell(0, 0).text, table.cell(1, 1).text = "Region", "42"
    chart_data = CategoryChartData()
    chart_data.categories = ["Q1", "Q2"]
    chart_data.add_series("Sales", (3, 5))
    prs.slides.add_slide(prs.slide_layouts[5]).shapes.add_chart(
        XL_CHART_TYPE.PIE, Inches(1), Inches(1), Inches(4), Inches(3), chart_data)
    prs.slides[1]._element.set("show", "0")
    out = io.BytesIO()
    prs.save(out)
    scene = preview_deck.deck(out.getvalue())
    first, second = scene["slides"]
    # The markup in a title is its words, as written.
    assert "<b>Quarterly</b> review" in _texts(first) and "Revenue up" in _texts(first)
    # The title takes the master's title style: 44 pt, the layout's placeholder size, no own run size.
    title = next(s for s in first["shapes"] if s.get("text") and "<b>Quarterly</b> review" in _texts({"shapes": [s]}))
    assert title["text"]["paras"][0]["runs"][0]["s"] == 44.0
    picture = next(s for s in first["shapes"] if s["k"] == "pic")
    assert PICTURE.fullmatch(picture["img"]) and (picture["w"], picture["h"]) == (144.0, 108.0)
    cells = next(s for s in first["shapes"] if s["k"] == "table")
    assert json.dumps(cells, ensure_ascii=False).count("Region") == 1 and "42" in json.dumps(cells)
    pie = next(s for s in second["shapes"] if s["k"] == "chart")["chart"]
    assert second.get("hidden") == 1 and pie["type"] == "pie"
    # A chart that colours nothing of its own: its text in the theme's Text 1 through the master's colour map.
    assert pie["ink"] == pie["leg"] == pie["series"][0]["li"] == "#000000" and pie["series"][0]["edge"] == ""
    _colors_and_pictures_are_only_made_here(scene)
    assert preview_deck.deck(out.getvalue(), most=1)["cut"] is True


def test_a_word_document_comes_as_its_page_its_styles_numbering_tables_and_header() -> None:
    data = office.make(".docx", "# 标题\n\n## 一节\n\n1. 甲\n2. 乙\n\n| 项目 | 金额 |\n|---|---:|\n| 房租 | 100 |\n\n"
                                "> 引用\n\n\\newpage\n\n第二页的话。\n")
    doc = preview_doc.document(data)
    assert doc["page"]["w"] == pytest.approx(595.3, abs=0.2) and doc["page"]["h"] == pytest.approx(841.9, abs=0.2)
    blocks = doc["blocks"]
    words = ["".join(r["t"] for r in b.get("runs", [])) for b in blocks]
    assert words[:4] == ["标题", "一节", "甲", "乙"]
    assert blocks[0]["s"] == 20.0 and blocks[0]["a"] == "ctr" and blocks[1]["runs"][0]["b"] == 1
    assert [blocks[n]["num"]["t"] for n in (2, 3)] == ["1.", "2."]
    table = next(b["table"] for b in blocks if "table" in b)
    assert [["".join(r["t"] for blk in cell["blocks"] for r in blk["runs"]) for cell in row["cells"]]
            for row in table["rows"]] == [["项目", "金额"], ["房租", "100"]]
    assert table["rows"][0].get("head") == 1 and table["rows"][1]["cells"][1]["blocks"][0]["a"] == "r"
    assert any(b.get("break") for b in blocks) and words[-1] == "第二页的话。"
    _colors_and_pictures_are_only_made_here(doc)

    document = Document()
    document.sections[0].header.paragraphs[0].text = "机密"
    run = document.add_paragraph().add_run("红色的字")
    run.font.color.rgb, run.font.size, run.font.italic = RGBColor(0xC0, 0x00, 0x00), Pt(14), True
    out = io.BytesIO()
    document.save(out)
    page = preview_doc.document(out.getvalue())
    assert ["".join(r["t"] for r in b["runs"]) for b in page["header"]] == ["机密"]
    shown = page["blocks"][0]["runs"][0]
    assert (shown["c"], shown["s"], shown["i"]) == ("#c00000", 14.0, 1)


def test_a_workbook_shows_its_values_as_formatted_and_its_totals_computed_when_the_file_has_none() -> None:
    book = Workbook()
    sheet = book.active
    sheet.title = "预算"
    sheet.append(["项目", "金额", "占比"])
    sheet.append(["房租", 1200.5, 0.25])
    sheet.append(["人工", 3600, 0.75])
    sheet["B4"], sheet["C4"] = "=SUM(B2:B3)", "=C2+C3"
    sheet["B2"].number_format = "#,##0.00"
    sheet["C2"].number_format = sheet["C3"].number_format = sheet["C4"].number_format = "0%"
    sheet.merge_cells("A6:C6")
    sheet["A6"] = "备注"
    sheet.row_dimensions[5].hidden = True
    book.create_sheet("空表")
    out = io.BytesIO()
    book.save(out)
    shown = preview_sheet.workbook(out.getvalue())
    assert shown["count"] == 2 and [s["name"] for s in shown["sheets"]] == ["预算", "空表"]
    rows = {row["n"]: row["cells"] for row in shown["sheets"][0]["rows"]}
    assert [c["v"] for c in rows[2]] == ["房租", "1,200.50", "25%"]
    # openpyxl writes no cached value for a formula: the preview works it out.
    assert [c["v"] for c in rows[4][1:]] == ["4800.5", "100%"]
    assert 5 not in rows and rows[6][0] == {"v": "备注", "cs": 3} and rows[6][1:] == [None, None]
    assert preview_sheet.formatted(0.125, "0.0%") == "12.5%" and preview_sheet.formatted(3, "General") == "3"
    assert preview_sheet.computed("=AVERAGE(A1:A2)*2", lambda r, c: {(1, 1): 2, (2, 1): 4}.get((r, c))) == 6


def test_a_csv_file_is_a_table_its_quoted_commas_kept() -> None:
    shown = preview_sheet.table('名称,说明\n甲,"一,二"\n乙,"<script>x</script>"\n')
    rows = shown["sheets"][0]["rows"]
    assert [[c["v"] for c in row["cells"]] for row in rows] == [["名称", "说明"], ["甲", "一,二"],
                                                                 ["乙", "<script>x</script>"]]
    assert preview_sheet.table("a\tb\n1\t2\n")["sheets"][0]["rows"][1]["cells"][1]["v"] == "2"


def test_read_file_shows_a_decks_design_and_notes_and_one_edit_changes_its_palette() -> None:
    data = office.make(".pptx", "---\nprimary: \"#1B3A5C\"\nheading-font: Georgia\n---\n# 封面\n2026\n> 开场先问好\n\n"
                                "# 要点\n- 一\n- 二\n> 讲两分钟\n")
    lines = files.document_lines("deck.pptx", data)
    assert lines[:10] == ["---", "background: #FFFFFF", "text: #1F2A30", "primary: #1B3A5C", "secondary: #2B7A78",
                          "accent: #D9893A", "heading-font: Georgia", "body-font: Segoe UI",
                          "cjk-font: Microsoft YaHei", "---"]
    assert lines[10:14] == ["[slide 1]", "封面", "2026", "> 开场先问好"] and lines[-1] == "> 讲两分钟"
    changed = office.replaced(".pptx", data, "primary: #1B3A5C", "primary: #7A1F1F", False)
    changed = office.replaced(".pptx", changed, "heading-font: Georgia", "heading-font: Cambria", False)
    after = files.document_lines("deck.pptx", changed)
    assert "primary: #7A1F1F" in after and "heading-font: Cambria" in after and after[10:] == lines[10:]
    deck = Presentation(io.BytesIO(changed))
    assert [s.notes_slide.notes_text_frame.text for s in deck.slides] == ["开场先问好", "讲两分钟"]
    assert preview_deck.deck(changed)["slides"][0]["bg"] == {"fill": "#7a1f1f"}
    with pytest.raises(ValueError, match="primary: red is not a six-digit hex colour"):
        office.replaced(".pptx", data, "primary: #1B3A5C", "primary: red", False)


def test_a_slide_size_and_font_size_set_in_points_come_out_in_points() -> None:
    prs = Presentation()
    box = prs.slides.add_slide(prs.slide_layouts[6]).shapes.add_textbox(Inches(1), Inches(1), Inches(3), Inches(1))
    box.text_frame.text = "Hello"
    box.text_frame.paragraphs[0].runs[0].font.size = SlidePt(18)
    out = io.BytesIO()
    prs.save(out)
    shape = preview_deck.deck(out.getvalue())["slides"][0]["shapes"][0]
    assert (shape["x"], shape["y"], shape["w"]) == (72.0, 72.0, 216.0)
    assert shape["text"]["paras"][0]["runs"][0]["s"] == 18.0
