"""The panel draws a deck, a Word document, a workbook and a CSV file as they look, from the file alone (office/
preview_doc.py, preview_chart.py, preview_sheet.py) and a deck in a frame of its own (deckview.js): no Office program runs. What it hands the page is data: numbers,
plain strings and colours in the two forms made here, pictures only as data: URLs of a PNG or JPEG made here; and
read_file shows a deck's design and speaker notes, so a palette is changed in one edit and a deck written again keeps
its notes."""
from __future__ import annotations

import io
import re
import zipfile

import pytest
from docx import Document
from docx.enum.text import WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from docx.shared import Pt, RGBColor
from lxml import etree
from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.drawing.image import Image as SheetImage
from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor as PptxColor
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches

from mibo.shell import files, office
from mibo.shell.bench import workshop
from mibo.shell.office import preview_chart, preview_doc, preview_sheet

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
        # In a chart "none" is a part it hides, and "" an edge it leaves to the page.
        if key in ("c", "fill", "bg", "ln", "color", "hl", "pts", "grid", "line"):
            assert COLOR.fullmatch(text) or text == "none", (key, text)
        if key == "edge":
            assert COLOR.fullmatch(text) or text in ("", "none"), (key, text)
        if key in ("img", "src") or text.startswith("data:"):
            assert PICTURE.fullmatch(text), key


def _png(color=(200, 40, 40)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (40, 30), color).save(out, "PNG")
    return out.getvalue()


def _chart_part(kind, series: dict[str, tuple], shape=lambda chart: None) -> bytes:
    deck, numbers, out = Presentation(), CategoryChartData(number_format="0.00"), io.BytesIO()
    numbers.categories = ["Q1", "Q2", "Q3"]
    for name, values in series.items():
        numbers.add_series(name, values)
    chart = deck.slides.add_slide(deck.slide_layouts[6]).shapes.add_chart(kind, 0, 0, Inches(4), Inches(3), numbers).chart
    shape(chart)
    deck.save(out)
    with zipfile.ZipFile(out) as package:
        return package.read(next(name for name in package.namelist() if re.match(r"ppt/charts/chart\d*\.xml", name)))


def test_a_chart_is_read_with_the_colours_labels_and_axis_it_gives_itself() -> None:
    def look(chart) -> None:
        chart.has_legend = False
        chart.value_axis.maximum_scale = 0.6
        plot = chart.plots[0]
        plot.has_data_labels = True
        plot.data_labels.number_format, plot.data_labels.number_format_is_linked = "0.00", False
        plot.series[0].format.fill.background()
        point = plot.series[1].points[2].format.fill
        point.solid()
        point.fore_color.rgb = PptxColor.from_string("F2542D")

    scheme = {"accent1": "112233", "accent2": "445566", "dk1": "0E1B2A"}
    chart = preview_chart.ticked(preview_chart.read(_chart_part(XL_CHART_TYPE.COLUMN_STACKED, {"Hidden": (0.1, 0.2, 0.3), "Shown": (0.2, 0.2, 0.2)}, look), scheme))
    hidden, shown = chart["plots"][0]["series"]
    # A series with no fill is not drawn in the theme's colour, which would show what its maker hid.
    assert hidden["c"] == "none" and shown["c"] == "#445566" and shown["pts"] == ["#445566", "#445566", "#f2542d"]
    assert shown["lab"] == ["0.20"] * 3 and chart["cats"] == ["Q1", "Q2", "Q3"] and chart["plots"][0]["stack"]
    assert chart["ink"]["c"] == "#0e1b2a" and chart["leg"] is None
    assert chart["up"]["max"] == 0.6 and chart["up"]["marks"][0][0] == 0.0
    _colors_and_pictures_are_only_made_here(chart)


def test_a_pies_slices_and_a_line_over_bars_are_read() -> None:
    pie = preview_chart.read(_chart_part(XL_CHART_TYPE.PIE, {"Share": (1, 2, 3)}), {"accent1": "111111", "accent3": "333333"})
    assert pie["plots"][0]["series"][0]["k"] == "pie" and pie["plots"][0]["series"][0]["pts"] == ["#111111", "#808080", "#333333"]
    line = preview_chart.read(_chart_part(XL_CHART_TYPE.LINE_MARKERS, {"Sales": (3, None, 5)}), {})
    assert line["plots"][0]["series"][0]["v"] == [3.0, None, 5.0] and line["plots"][0]["series"][0]["marks"] == 1


def test_a_sheets_charts_and_pictures_come_with_their_place_and_their_numbers_from_the_cells() -> None:
    book = Workbook()
    sheet = book.active
    for row in (("Month", "Cups"), ("May", 10), ("June", "=B2*2")):
        sheet.append(row)
    bars, line = BarChart(), LineChart()
    for chart in (bars, line):
        chart.add_data(Reference(sheet, min_col=2, min_row=1, max_row=3), titles_from_data=True)
    bars.set_categories(Reference(sheet, min_col=1, min_row=2, max_row=3))
    bars += line
    sheet.add_chart(bars, "D2")
    sheet.add_image(SheetImage(io.BytesIO(_png())), "A8")
    out = io.BytesIO()
    book.save(out)
    shown = preview_sheet.workbook(out.getvalue())["sheets"][0]
    drawn, picture = shown["over"]
    # openpyxl keeps no copy of the numbers in the chart: they come from the cells, the formula worked out.
    assert drawn["at"] == [3, 1] and [plot["series"][0]["v"] for plot in drawn["chart"]["plots"]] == [[10.0, 20.0]] * 2
    assert [plot["series"][0]["k"] for plot in drawn["chart"]["plots"]] == ["col", "line"]
    assert drawn["chart"]["cats"] == ["May", "June"] and drawn["chart"]["plots"][0]["series"][0]["name"] == "Cups"
    assert picture["at"] == [0, 7] and PICTURE.fullmatch(picture["img"])
    # The grid goes on as far as the chart does.
    assert shown["rows"][-1]["n"] >= drawn["to"][1]
    _colors_and_pictures_are_only_made_here(shown)


def test_a_documents_chart_tabs_cell_edges_and_sections_are_read() -> None:
    document, numbers = Document(), CategoryChartData()
    contents = document.add_paragraph("Summary\t2")
    contents.paragraph_format.tab_stops.add_tab_stop(Pt(400), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
    document.sections[0].header.paragraphs[0].text = ""
    body = document.add_section()
    body.header.is_linked_to_previous = False
    body.header.paragraphs[0].text = "Annual report"
    numbers.categories = ["Q1"]
    numbers.add_series("Sales", (3,))
    workshop.chart(document.add_paragraph(), XL_CHART_TYPE.COLUMN_CLUSTERED, numbers, Pt(300), Pt(200))
    cell = document.add_table(1, 1).cell(0, 0)
    cell._tc.get_or_add_tcPr().append(parse_xml(f'<w:tcBorders {nsdecls("w")}><w:bottom w:val="single" w:sz="8" w:color="1F5C4A"/></w:tcBorders>'))
    out = io.BytesIO()
    document.save(out)
    shown = preview_doc.document(out.getvalue())
    assert shown["blocks"][0]["tabs"] == [[400.0, "right", 1]]
    assert [block.get("section") for block in shown["blocks"] if block.get("break")] == [1]
    # The cover has no header; the pages after it have theirs.
    assert not shown["sections"][0].get("header") and shown["sections"][1]["header"][0]["runs"][0]["t"] == "Annual report"
    chart = next(run for block in shown["blocks"] for run in block.get("runs", []) if "chart" in run)
    assert (chart["w"], chart["h"]) == (300.0, 200.0) and chart["chart"]["plots"][0]["series"][0]["v"] == [3.0]
    table = next(block["table"] for block in shown["blocks"] if "table" in block)
    assert table["rows"][0]["cells"][0]["bd"] == {"Bottom": {"c": "#1f5c4a", "w": 1.0}}
    # Word finds the chart and its numbers: a part of its own, with the workbook they open in.
    with zipfile.ZipFile(out) as package:
        assert {"word/charts/chart1.xml", "word/embeddings/Microsoft_Excel_Sheet1.xlsx"} <= set(package.namelist())
        assert b"externalData" in package.read("word/charts/chart1.xml")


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
    assert ["".join(r["t"] for r in b["runs"]) for b in page["sections"][0]["header"]] == ["机密"]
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


def test_columns_and_totals_of_a_sheet_are_shown_as_the_file_has_them() -> None:
    book = Workbook()
    sheet, other = book.active, book.create_sheet("Total")
    sheet.append(["a", "b", "c", "d", "e"])
    sheet.append([1, -2.5, 0, 4, 46331])
    # Neighbouring columns of one width are written once: B and C hidden, D and E 30 characters wide.
    sheet.column_dimensions.group("B", "C", hidden=True)
    sheet.column_dimensions["D"].width = 30
    sheet.column_dimensions.group("D", "E", hidden=False)
    sheet["D2"].number_format, sheet["E2"].number_format = "#,##0;[Red](#,##0)", "mm-dd-yy"
    sheet["A2"].number_format = '_("$"* #,##0.00_);_("$"* \\(#,##0.00\\);_("$"* "-"??_);_(@_)'
    other["A1"], other["A2"], other["A3"] = f"='{sheet.title}'!A2*-3", '=IF(A1<0,"loss","gain")', "=VLOOKUP(1,A1:A2,1)"
    other["A1"].number_format = "#,##0;[Red](#,##0)"
    out = io.BytesIO()
    book.save(out)
    first, second = preview_sheet.workbook(out.getvalue())["sheets"]
    assert first["cols"] == ["A", "D", "E"] and first["widths"][1] == first["widths"][2] == 168.0
    # The day is in the computer's own form, which the file does not say.
    assert [cell["v"] for cell in first["rows"][1]["cells"]] == ["$ 1.00", "4", "2026-11-05"]
    assert [row["cells"][0] for row in second["rows"]] == [
        {"v": "(3)", "c": "#ff0000", "n": 1}, {"v": "loss"}, {"v": "=VLOOKUP(1,A1:A2,1)", "fx": 1}]


def test_a_pivot_table_openpyxl_cannot_read_does_not_keep_its_sheet_from_being_shown() -> None:
    import zipfile

    book = Workbook()
    book.active.append(["Name", "Sum"])
    book.active.merge_cells("A3:D5000")
    out, made = io.BytesIO(), io.BytesIO()
    book.save(out)
    kind = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/pivotTable"
    with zipfile.ZipFile(out) as source, zipfile.ZipFile(made, "w") as target:
        for name in source.namelist():
            target.writestr(name, source.read(name))
        target.writestr("xl/worksheets/_rels/sheet1.xml.rels", (
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" '
            f'Type="{kind}" Target="../pivotTables/pivotTable1.xml"/></Relationships>'))
        target.writestr("xl/pivotTables/pivotTable1.xml", "<pivotTableDefinition/>")
    rows = preview_sheet.workbook(made.getvalue())["sheets"][0]["rows"]
    assert [cell["v"] for cell in rows[0]["cells"][:2]] == ["Name", "Sum"]
    assert (rows[2]["cells"][0]["rs"], rows[2]["cells"][0]["cs"]) == (298, 4)


def test_a_comment_among_a_parts_elements_is_passed_over() -> None:
    document = Document()
    document.add_paragraph("Words")._p.addprevious(etree.Comment(" made by a program "))
    out = io.BytesIO()
    document.save(out)
    assert preview_doc.document(out.getvalue())["blocks"][0]["runs"][0]["t"] == "Words"


def test_a_picture_that_another_program_would_draw_is_a_blank_box(monkeypatch) -> None:
    from PIL import EpsImagePlugin

    from mibo.shell.office.preview_kit import Pictures

    ran = []
    monkeypatch.setattr(EpsImagePlugin, "Ghostscript", lambda *args: ran.append(args) or Image.new("RGB", (40, 40)).im)
    assert Pictures().url(b"%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 40 40\n%%EndComments\nshowpage\n%%EOF\n") == ""
    assert ran == [] and PICTURE.fullmatch(Pictures().url(_png()))


def test_a_heading_says_that_it_is_kept_with_what_follows() -> None:
    blocks = preview_doc.document(office.make(".docx", "# Title\n\n## Part\n\nWords.\n"))["blocks"]
    assert [block.get("kn") for block in blocks][-2:] == [1, None]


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
    with zipfile.ZipFile(io.BytesIO(changed)) as package:
        assert b"7A1F1F" in package.read("ppt/theme/theme1.xml")
    with pytest.raises(ValueError, match="primary: red is not a six-digit hex colour"):
        office.replaced(".pptx", data, "primary: #1B3A5C", "primary: red", False)
