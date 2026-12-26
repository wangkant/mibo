"""Excel workbooks made from the table a model writes, and changed by exact replacement: values typed the way a
person means them, formulas live, checked and with their results, the table styled, and an edit that writes the cells it
changes and leaves every other part of the file byte for byte."""
from __future__ import annotations

import datetime
import io
import re
import zipfile
from xml.etree import ElementTree

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.cell.text import InlineFont
from openpyxl.chart import BarChart, Reference
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.table import Table

from mibo.shell import office
from mibo.shell.office import xlsx

BUDGET = """# 2026 年家庭预算
## 收支
| 项目 | 类别 | 金额 | 占比 (%) | 日期 |
|---|---|---|---|---|
| 房租 | 固定 | 4,500 | =C2/C$6 | 2026-01-05 |
| 餐饮 | 日常 | 2,300.50 | =C3/C$6 | 2026-01-10 |
| 交通 | 日常 | 600 | =C4/C$6 | 2026-01-12 |
| 教育 | 固定 | 1,000 | =C5/C$6 | 2026-01-15 |
| 合计 | | =SUM(C2:C5) | =SUM(D2:D5) | |

# 汇总
指标,数值
支出总额,=收支!C6
房租占比,='收支'!D2
"""

CONTACTS = """姓名,手机,身份证号,工号,邮编,余额,备注
张三,'13812345678,110101199001011234,0012,'100080,"1,200",老同学
李四,'13987654321,11010119900101123X,0013,'200000,35.5,=== 待确认 ===
"""


def _book(data: bytes):
    return load_workbook(io.BytesIO(data))


def _saved(book: Workbook) -> bytes:
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def test_numbers_dates_and_percentages_are_stored_as_values_with_a_matching_format() -> None:
    ws = _book(xlsx.make(BUDGET))["收支"]
    assert ws["C2"].value == 4500 and ws["C3"].value == 2300.5
    assert ws["C2"].number_format == ws["C3"].number_format == "#,##0.00"
    assert ws["E2"].value == datetime.datetime(2026, 1, 5) and ws["E2"].number_format == "yyyy-mm-dd"
    ws = _book(xlsx.make("| a | b | c |\n|---|---|---|\n| 12.5% | ¥1,200.00 | ₩3,000 |"))["Sheet1"]
    assert ws["A2"].value == 0.125 and ws["A2"].number_format == "0.0%"
    assert (ws["B2"].value, ws["B2"].number_format, ws["C2"].value, ws["C2"].number_format) == (
        1200, '"¥"#,##0.00', 3000, '"₩"#,##0')


def test_typing_follows_how_people_write() -> None:
    assert xlsx._typed("33.3%").value == 0.333
    assert (xlsx._typed("¥1,200.50").value, xlsx._typed("¥1,200.50").kind) == (1200.5, "money")
    assert xlsx._format("money", 2, True, "¥") == '"¥"#,##0.00'
    # Any currency sign stands before an amount, its full-width form as the usual sign; a unit written as a word
    # after the number is not read as money in any language (the skill puts units in the header).
    assert [(t.value, t.kind, t.unit) for t in map(xlsx._typed, ("€5", "＄5", "₹1,200"))] == [
        (5, "money", "€"), (5, "money", "$"), (1200, "money", "₹")]
    assert xlsx._typed("30元").kind == xlsx._typed("30 euros").kind == "text"
    assert xlsx._typed("2026-02-30").kind == "text"
    assert xlsx._typed("2026-03-01 09:30").value == datetime.datetime(2026, 3, 1, 9, 30)
    assert xlsx._typed("-42").value == -42


def test_digits_that_name_something_stay_text() -> None:
    # Written after an apostrophe as in Excel, or digits a number would change: text, as written.
    ws = _book(xlsx.make(CONTACTS))["Sheet1"]
    for ref, text in (("B2", "13812345678"), ("C2", "110101199001011234"), ("D2", "0012"), ("E2", "100080")):
        assert ws[ref].value == text and ws[ref].data_type == "s" and ws[ref].number_format == "@"
    assert ws["C3"].value == "11010119900101123X" and ws["C3"].data_type == "s"
    assert ws["F2"].value == 1200 and ws["F3"].value == 35.5
    # No header's words make digits text, in any language: the same digits under 手机 or Phone are numbers.
    for header in ("手机", "Phone", "電話番号"):
        assert _book(xlsx.make(f"{header}\n13812345678"))["Sheet1"]["A2"].value == 13812345678
    assert xlsx._typed("12345").value == 12345 and xlsx._typed("'12345").value == "12345"
    assert xlsx._typed("1234567890123456").kind == "digits"
    assert xlsx._typed("+8613812345678").kind == "digits"
    # A cell formatted as Text keeps digits typed into it as text, as Excel does.
    assert xlsx._typed("100080", True).kind == "digits"


def test_excels_mark_on_text_digits_is_turned_off_in_well_formed_xml() -> None:
    data = xlsx.make(CONTACTS)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for name in z.namelist():
            if name.endswith((".xml", ".rels")):
                ElementTree.fromstring(z.read(name))
        sheet = z.read("xl/worksheets/sheet1.xml").decode()
    assert '<ignoredError sqref="B2:B3 C2 D2:D3 E2:E3" numberStoredAsText="1"/>' in sheet
    assert sheet.index("<ignoredErrors>") > sheet.index("<pageSetup")


def test_text_that_only_looks_like_a_formula_stays_text() -> None:
    ws = _book(xlsx.make(CONTACTS))["Sheet1"]
    assert ws["G3"].value == "=== 待确认 ===" and ws["G3"].data_type == "s"
    assert xlsx._typed("=> 下一步").kind == "text" and xlsx._typed("=").kind == "text"


def test_formulas_stay_live_as_written_and_calculate_on_opening() -> None:
    book = _book(xlsx.make(BUDGET))
    ws = book["收支"]
    assert ws["C6"].value == "=SUM(C2:C5)" and ws["D2"].value == "=C2/C$6"
    assert ws["D2"].number_format == "0.0%" and ws["C6"].number_format == "#,##0.00"
    assert book["汇总"]["B2"].value == "=收支!C6" and book["汇总"]["B3"].value == "='收支'!D2"
    assert book.calculation.fullCalcOnLoad


def test_a_workbook_made_here_holds_what_its_formulas_come_to() -> None:
    from mibo.shell import files

    data = xlsx.make(BUDGET + "房租,=SUMIF(收支!A2:A5,\"房租\",收支!C2:C5)\n今天,=TODAY()\n超支,=IF(B2>8000,\"是\",\"否\")\n比例,=B2/0\n")
    values = load_workbook(io.BytesIO(data), data_only=True)
    assert values["收支"]["C6"].value == 8400.5 and values["收支"]["D2"].value == pytest.approx(4500 / 8400.5)
    # On another sheet as well; what only Excel can tell is left to it, and an error is said as it will show.
    assert [values["汇总"][f"B{n}"].value for n in range(2, 8)] == [
        8400.5, pytest.approx(4500 / 8400.5), 4500, None, "是", "#DIV/0!"]
    lines = files.document_lines("a.xlsx", data)
    assert "B2=8400.5 (=收支!C6)" in lines[lines.index("[sheet 2: 汇总]") + 2]
    assert any("(=TODAY(), worked out when Excel opens it)" in line for line in lines)


def test_a_formula_in_a_column_without_values_takes_a_format_from_its_row_or_its_references() -> None:
    ws = _book(xlsx.make(BUDGET + "储蓄率,=收支!D2\n住房,=SUMIF(收支!B2:B5,\"固定\",收支!C2:C5)\n"))["汇总"]
    assert ws["B2"].number_format == "#,##0.00"   # what Income_Expense!C6 shows
    assert ws["B4"].number_format == "0.0%" and ws["B5"].number_format == "#,##0.00"
    assert ws["B5"].alignment.horizontal == "right"


def test_formulas_are_spelled_as_excel_stores_them() -> None:
    ws = _book(xlsx.make("a,b\n1,=sum(a2:a2)\n2,\"=TEXTJOIN(\"\",\"\",TRUE,A2:A3)\""))["Sheet1"]
    assert ws["B2"].value == "=SUM(A2:A2)"
    assert ws["B3"].value == '=_xlfn.TEXTJOIN(",",TRUE,A2:A3)'


def test_a_formula_split_at_its_commas_in_csv_is_put_back_together() -> None:
    ws = _book(xlsx.make("a,b,c\n1,2,=IF(A2>B2,A2,B2)\n3,4,=IF(A3>0,\"正\",\"负\")"))["Sheet1"]
    assert ws["C2"].value == "=IF(A2>B2,A2,B2)" and ws["C3"].value == '=IF(A3>0,"正","负")'
    ws = _book(xlsx.make("a\tb\tc\n\t5\t=B2*2"))["Sheet1"]
    assert ws["A2"].value is None and ws["C2"].value == "=B2*2"


def test_a_total_row_is_known_by_how_it_is_written_and_one_added_up_by_hand_becomes_a_sum() -> None:
    # A row written in bold is a total: a number in it that is the sum above becomes that SUM.
    ws = _book(xlsx.make("| Item | Amount |\n|---|---|\n| A | 100 |\n| B | 250 |\n| **Total** | **350** |"))["Sheet1"]
    assert ws["B4"].value == "=SUM(B2:B3)" and ws["A4"].font.b and ws.auto_filter.ref == "A1:B3"
    ws = _book(xlsx.make("| 项目 | 金额 |\n|---|---|\n| 甲 | 100 |\n| 乙 | 250 |\n| **合计** | **999** |"))["Sheet1"]
    assert ws["B4"].value == 999 and ws["A4"].fill.fgColor.rgb.endswith("F2F2F2")
    # So is a row whose formula works on the column above it, in any language.
    ws = _book(xlsx.make("| Item | Amount |\n|---|---|\n| A | 100 |\n| B | 250 |\n| x | =AVERAGE(B2:B3) |"))["Sheet1"]
    assert ws["A4"].font.b and ws.auto_filter.ref == "A1:B3"
    # A word alone makes nothing a total, and neither does bold that marks every row or only a row's label.
    for text in ("| Item | Amount |\n|---|---|\n| A | 100 |\n| B | 250 |\n| Total | 350 |",
                 "| Item | Amount |\n|---|---|\n| **A** | **100** |\n| **B** | **250** |\n| **C** | **350** |",
                 "| Item | Amount |\n|---|---|\n| A | 100 |\n| B | 250 |\n| **Total** | 350 |",
                 "| Item | Value | Share |\n|---|---|---|\n| A | 100 | =B2/SUM(B$2:B$3) |\n"
                 "| B | 250 | =B3/SUM(B$2:B$3) |"):
        ws = _book(xlsx.make(text))["Sheet1"]
        assert ws["B4"].value in (350, None), text
        assert not any(c.fill.fgColor.rgb.endswith("F2F2F2") for row in ws.iter_rows(min_row=2) for c in row), text


@pytest.mark.parametrize(("text", "words"), [
    ("a,b\n1,=SUM(A2:A3", "do not pair up"),
    ("a,b\n1,\"=IF(A2>0,\"\"是)\"", "not closed"),
    ("a,b\n1,=SUM(收入)", "neither a cell reference"),
    ("a,b\n1,=FOO(A2)", "FOO, which Excel does not have"),
    ("a,b\n1,=支出!A2", "the sheet 支出"),
    ("a,b\n1,=SUM(B2:B3)", "its own cell B2"),
    ("a,b\n1,=UNIQUE(A2:A9)", "fills several cells"),
    ("a,b\n1,=#REF!+1", "#REF!"),
    ("a,b\n1,=XFE1", "beyond the last"),
])
def test_a_malformed_formula_stops_the_workbook_with_a_sentence_naming_the_cell(text: str, words: str) -> None:
    with pytest.raises(ValueError, match="Sheet1!B2") as caught:
        xlsx.make(text)
    assert words in str(caught.value)


def test_the_table_is_styled_frozen_filtered_and_sized() -> None:
    ws = _book(xlsx.make(BUDGET))["收支"]
    assert ws.freeze_panes == "A2"
    assert ws.auto_filter.ref == "A1:E5"   # the total row stays out of sorting
    assert ws["A1"].font.b and ws["A1"].fill.fgColor.rgb.endswith("DDEBF7")
    assert ws["B2"].font.name == "DengXian"
    assert ws["C2"].alignment.horizontal == "right" and ws["D2"].alignment.horizontal == "right"
    assert ws["A6"].font.b and ws.print_title_rows == "$1:$1"
    long = "这是一段很长的说明文字，" * 6
    ws = _book(xlsx.make(f"编号,说明\nA1,{long}"))["Sheet1"]
    assert ws["B2"].alignment.wrap_text and ws.column_dimensions["B"].width == xlsx._WRAP + 2
    ws = _book(xlsx.make("名称,English\n中文名字很长,abc"))["Sheet1"]
    assert ws.column_dimensions["A"].width == 14 and ws.column_dimensions["B"].width == 12


def test_sheet_names_are_ones_excel_accepts_and_references_follow_them() -> None:
    names = xlsx._sheet_names(["收支/2026", "收支 2026", "x" * 40, None, "'引号'", "history"])
    assert names == ["收支 2026", "收支 2026 (2)", "x" * 31, "Sheet4", "引号", "history 1"]
    book = _book(xlsx.make("# 收支/2026\na,b\n1,2\n# 汇总\nx,y\n总,='收支/2026'!B2"))
    assert book.sheetnames == ["收支 2026", "汇总"]
    assert book["汇总"]["B2"].value == "='收支 2026'!B2"


def test_a_title_heading_before_the_sheets_name_is_dropped_and_markdown_marks_go() -> None:
    book = _book(xlsx.make("# 预算\n## 一月\n项目 | 金额\n--- | ---\n**房租** | 1\n房租<br>押金 | 2"))
    ws = book["一月"]
    assert book.sheetnames == ["一月"]
    assert ws["A2"].value == "房租" and ws["A2"].font.b and ws["A3"].value == "房租\n押金"


def test_text_without_a_table_is_refused() -> None:
    with pytest.raises(ValueError, match="no table rows"):
        xlsx.make("# 空\n\n")


def test_a_whole_cell_replacement_is_typed_and_keeps_the_cells_look() -> None:
    data = xlsx.make(BUDGET)
    book = _book(xlsx.replaced(data, "600", "800", False))
    ws = book["收支"]
    assert ws["C4"].value == 800 and ws["C4"].number_format == "#,##0.00" and ws["C4"].font.name == "DengXian"
    assert ws["C6"].value == "=SUM(C2:C5)" and ws.freeze_panes == "A2" and book.sheetnames == ["收支", "汇总"]
    assert ws.column_dimensions["A"].width == _book(data)["收支"].column_dimensions["A"].width
    ws = _book(xlsx.replaced(data, "2026-01-12", "2026-02-01", False))["收支"]
    assert ws["E4"].value == datetime.datetime(2026, 2, 1)
    ws = _book(xlsx.replaced(data, "=SUM(C2:C5)", "=SUM(C2:C4)", False))["收支"]
    assert ws["C6"].value == "=SUM(C2:C4)"


def test_what_stands_in_a_first_row_is_typed_as_it_was() -> None:
    # A year, a total set above its column: only a text there is a name.
    data = xlsx.make("a,b\n1,2\n3,4")
    data = xlsx.replaced(xlsx.replaced(data, "a", "2025", False), "b", "Total", False)
    assert _book(data)["Sheet1"]["A1"].value == "2025"
    book = Workbook()
    for row in ([2025, "=SUM(A2:A3)"], [5, 6], [7, 8]):
        book.active.append(row)
    data = xlsx.replaced(xlsx.replaced(_saved(book), "2025", "2026", False), "=SUM(A2:A3)", "=SUM(A2:B3)", False)
    ws, values = _book(data).active, load_workbook(io.BytesIO(data), data_only=True).active
    assert (ws["A1"].value, ws["B1"].value, values["B1"].value) == (2026, "=SUM(A2:B3)", 26)


def test_the_whole_text_of_one_cell_names_that_cell() -> None:
    data = xlsx.make("Item,Amount\nFood,2\nFood market,3\nAll,\"=COUNTIF(A2:A3,\"\"Food\"\")\"")
    ws = _book(xlsx.replaced(data, "Food", "Groceries", False))["Sheet1"]
    assert [ws[f"A{n}"].value for n in (2, 3)] == ["Groceries", "Food market"] and "Food" in ws["B4"].value


def test_a_part_replacement_stays_text_and_inside_a_formula_stays_a_formula() -> None:
    data = xlsx.make(CONTACTS)
    ws = _book(xlsx.replaced(data, "老", "大学", False))["Sheet1"]
    assert ws["G2"].value == "大学同学"
    ws = _book(xlsx.replaced(xlsx.make(BUDGET), "C2:C5", "C2:C4", False))["收支"]
    assert ws["C6"].value == "=SUM(C2:C4)"
    ws = _book(xlsx.replaced(data, "13812345678", "13900001111", False))["Sheet1"]
    assert ws["B2"].value == "13900001111" and ws["B2"].data_type == "s"


def test_a_replacement_that_breaks_a_formula_is_refused() -> None:
    with pytest.raises(ValueError, match=r"收支!C6: .*pair up"):
        xlsx.replaced(xlsx.make(BUDGET), "=SUM(C2:C5)", "=SUM(C2:C5", False)


def test_not_found_and_found_several_times_say_so() -> None:
    data = xlsx.make(BUDGET)
    with pytest.raises(ValueError, match="not found"):
        xlsx.replaced(data, "保险", "车险", False)
    with pytest.raises(ValueError, match=r"2 times \(收支!B2, 收支!B5\)"):
        xlsx.replaced(data, "固定", "长期", False)
    with pytest.raises(ValueError, match="more than one cell"):
        xlsx.replaced(data, "房租 | 固定", "x", False)
    ws = _book(xlsx.replaced(data, "固定", "长期", True))["收支"]
    assert ws["B2"].value == ws["B5"].value == "长期"


def test_a_cell_is_named_by_its_place_as_the_reading_shows_it() -> None:
    """(2026-12-24: one rent among several of 3200 could not be changed alone, nor an empty cell filled.)"""
    book = Workbook()
    sheet, other = book.active, book.create_sheet("My plan")
    sheet.title = "Budget"
    for row in (["Month", "Rent"], ["Jan", 3200], ["Feb", 3200], ["Mar", 3200]):
        sheet.append(row)
    sheet["B7"], other["B3"], other["B4"] = "=SUM(B2:B5)", 3200, 3200
    sheet["B4"].number_format = "#,##0.00"
    data = _saved(book)
    with pytest.raises(ValueError, match=r"5 times.*name the one cell meant by its place.*Budget!B2="):
        xlsx.replaced(data, "3200", "3500", False)
    with pytest.raises(ValueError, match=r"more than one sheet \(Budget, My plan\).*Budget!B3=3200"):
        xlsx.replaced(data, "B3=3200", "3500", False)
    after = _book(xlsx.replaced(data, "'My plan'!B3=3200", "B3=3500", False))
    assert [after["Budget"]["B3"].value, after["My plan"]["B3"].value, after["My plan"]["B4"].value] == [3200, 3500, 3200]
    filled = xlsx.replaced(xlsx.replaced(data, "Budget!B5=", "410.5", False), "Budget!A5=", "Apr", False)
    after = _book(filled)["Budget"]
    assert [after["A5"].value, after["B5"].value, after["B5"].number_format] == ["Apr", 410.5, "#,##0.00"]
    with zipfile.ZipFile(io.BytesIO(filled)) as z:
        assert "A5=Apr\tB5=410.5" in xlsx.lines(z) and "B7=10010.5 (=SUM(B2:B5))" in xlsx.lines(z)
    for old, says in (("B2=9", "B2 does not hold that: Budget!B2=3200"), ("Plan!B2=1", "no sheet named Plan; it has Budget, My plan")):
        with pytest.raises(ValueError, match=re.escape(says)):
            xlsx.replaced(data, old, "1", False)
    # The formula alone, or with the result it is shown with, names its cell too; words a cell holds are those words.
    assert _book(xlsx.replaced(filled, "Budget!B7==SUM(B2:B5)", "=SUM(B2:B6)", False))["Budget"]["B7"].value == "=SUM(B2:B6)"
    noted = _saved_with(data, "C1", "B2=3200")
    assert _book(xlsx.replaced(noted, "B2=3200", "see B2", False))["Budget"]["C1"].value == "see B2"


def _saved_with(data: bytes, ref: str, value: str) -> bytes:
    book = _book(data)
    book["Budget"][ref] = value
    return _saved(book)


_X14 = ('xmlns:x14="http://schemas.microsoft.com/office/spreadsheetml/2009/9/main" '
        'xmlns:xm="http://schemas.microsoft.com/office/excel/2006/main"')
# What Excel 2010 and later keep in a sheet's extension part: a rule drawn as bars, and a list whose choices are on another
# sheet.
BARS = (f'<ext uri="{{78C0D931}}" {_X14}><x14:conditionalFormattings><x14:conditionalFormatting><x14:cfRule type="dataBar" '
        'id="{0-2}"/><xm:sqref>C2:C9</xm:sqref></x14:conditionalFormatting></x14:conditionalFormattings></ext>')
LIST = (f'<ext uri="{{CCE6A557}}" {_X14}><x14:dataValidations count="1"><x14:dataValidation type="list"><x14:formula1><xm:f>'
        "Costs!$A$1:$A$3</xm:f></x14:formula1><xm:sqref>B2:B9</xm:sqref></x14:dataValidation></x14:dataValidations></ext>")


def _parts(data: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return {name: z.read(name) for name in z.namelist()}


def _package(parts: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, part in parts.items():
            z.writestr(name, part)
    return out.getvalue()


def _written(before: bytes, after: bytes) -> list[str]:
    """The parts an edit wrote; it adds none and, but for the order of calculation, drops none."""
    old, new = _parts(before), _parts(after)
    assert not new.keys() - old.keys() and not old.keys() - new.keys() - {"xl/calcChain.xml"}
    return sorted(name for name in new if new[name] != old[name])


@pytest.fixture
def excels() -> bytes:
    """A workbook as Excel saves one: texts shared between cells, a chart, a logo kept as a metafile, printer settings, rules
    of a newer Excel, results, an order of calculation, and the second sheet in a part out of order."""
    book = Workbook()
    sheet, other = book.active, book.create_sheet("名单")
    sheet.title = "Costs"
    for row in (["Item", "Amount"], ["Rent", 3200], ["Food", 800], ["Total", "=SUM(B2:B3)"], ["Again", "Rent"]):
        sheet.append(row)
    chart = BarChart()
    chart.add_data(Reference(sheet, min_col=2, min_row=1, max_row=3), titles_from_data=True)
    sheet.add_chart(chart, "D2")
    other.append(["=Costs!B4/2", "=1+1"])
    parts = _parts(_saved(book))
    words = ["Item", "Amount", "Rent", "Food", "Total", "Again"]
    first = parts["xl/worksheets/sheet1.xml"].decode()
    for n, word in enumerate(words):
        first = first.replace(f't="inlineStr"><is><t>{word}</t></is>', f't="s"><v>{n}</v>')
    first = re.sub(r"(SUM\(B2:B3\)</f>)(<v ?/>|<v></v>)", r"\1<v>4000</v>", first)
    assert first.count('t="s"') == 7 and "<v>4000</v>" in first
    parts["xl/worksheets/sheet1.xml"] = first.replace("<drawing ", '<pageSetup r:id="rId9" xmlns:r="http://schemas.'
                                                      'openxmlformats.org/officeDocument/2006/relationships"/><drawing ').encode()
    second = re.sub(r"(</f>)(<v ?/>|<v></v>)", r"\1<v>2000</v>", parts.pop("xl/worksheets/sheet2.xml").decode())
    parts["xl/worksheets/sheet7.xml"] = second.replace("</worksheet>", f"<extLst>{BARS}{LIST}</extLst></worksheet>").encode()
    rels = parts["xl/_rels/workbook.xml.rels"].decode().replace("sheet2.xml", "sheet7.xml")
    kind = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    parts["xl/_rels/workbook.xml.rels"] = rels.replace("</Relationships>", "".join(
        f'<Relationship Id="rIdOwn{n}" Type="{kind}/{name}" Target="{name}.xml"/>'
        for n, name in enumerate(("sharedStrings", "calcChain"))) + "</Relationships>").encode()
    parts["[Content_Types].xml"] = parts["[Content_Types].xml"].decode().replace("sheet2.xml", "sheet7.xml").replace(
        "</Types>", '<Default Extension="emf" ContentType="image/x-emf"/><Default Extension="bin" ContentType="application/'
                    'vnd.openxmlformats-officedocument.spreadsheetml.printerSettings"/>' + "".join(
            f'<Override PartName="/xl/{name}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.'
            f'{name}+xml"/>' for name in ("sharedStrings", "calcChain")) + "</Types>").encode()
    main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    parts["xl/sharedStrings.xml"] = (f'<sst xmlns="{main}" count="7" uniqueCount="6">' + "".join(
        f"<si><t>{word}</t></si>" for word in words) + "</sst>").encode()
    parts["xl/calcChain.xml"] = f'<calcChain xmlns="{main}"><c r="B4" i="1"/><c r="A1" i="2"/></calcChain>'.encode()
    parts["xl/media/image1.emf"], parts["xl/printerSettings/printerSettings1.bin"] = b"\x01\0\0\0" + bytes(99), b"printer"
    return _package(parts)


def test_an_edit_writes_its_cell_and_leaves_every_other_part_as_it_was(excels) -> None:
    after = xlsx.replaced(excels, "Food", "Groceries", False)
    # The old word is in no part of the file any more: no cell showed it but the one changed.
    assert _written(excels, after) == ["xl/sharedStrings.xml", "xl/worksheets/sheet1.xml"]
    assert _book(after)["Costs"]["A3"].value == "Groceries" and b"Food" not in _parts(after)["xl/sharedStrings.xml"]
    # A word that another cell shows as well stays among the shared ones.
    after = xlsx.replaced(excels, "Again", "Rent", False)
    assert [_book(after)["Costs"][at].value for at in ("A2", "A5", "B5")] == ["Rent", "Rent", "Rent"]


def test_a_cell_put_into_a_workbook_of_excels_leaves_the_rest_as_it_was(excels) -> None:
    after = xlsx.replaced(excels, "Costs!C6=", "new", False)
    assert _written(excels, after) == ["xl/worksheets/sheet1.xml"]
    assert [_book(after)["Costs"][at].value for at in ("C6", "B5", "B4")] == ["new", "Rent", "=SUM(B2:B3)"]


def test_an_edit_of_a_number_brings_the_results_that_follow_up_to_date_on_every_sheet(excels) -> None:
    after = xlsx.replaced(excels, "800", "1000", False)
    assert _written(excels, after) == ["xl/workbook.xml", "xl/worksheets/sheet1.xml", "xl/worksheets/sheet7.xml"]
    values = load_workbook(io.BytesIO(after), data_only=True)
    assert (values["Costs"]["B4"].value, values["名单"]["A1"].value, values["名单"]["B1"].value) == (4200, 2100, 2000)
    # Excel works them all out again itself, and its order of calculation stands, as no formula came or went.
    assert _book(after).calculation.fullCalcOnLoad and "xl/calcChain.xml" in _parts(after)


def test_a_formula_that_comes_or_goes_takes_the_order_of_calculation_with_it(excels) -> None:
    for old, new in (("=SUM(B2:B3)", "4100"), ("800", "=B2/4")):
        after = xlsx.replaced(excels, old, new, False)
        parts = _parts(after)
        assert "xl/calcChain.xml" not in parts and b"calcChain" not in parts["[Content_Types].xml"]
        assert b"calcChain" not in parts["xl/_rels/workbook.xml.rels"] and _book(after).sheetnames == ["Costs", "名单"]


def test_rich_text_keeps_its_runs_and_new_words_take_the_look_of_the_first_they_touch() -> None:
    book = Workbook()
    book.active["A1"] = CellRichText(["普通", TextBlock(InlineFont(b=True), "加粗部分")])
    cell = load_workbook(io.BytesIO(xlsx.replaced(_saved(book), "加粗", "强调", False)), rich_text=True).active["A1"]
    assert str(cell.value) == "普通强调部分" and cell.value[1].font.b
    cell = load_workbook(io.BytesIO(xlsx.replaced(_saved(book), "通加", "常", False)), rich_text=True).active["A1"]
    assert str(cell.value) == "普常粗部分" and cell.value[1].text == "粗部分" and cell.value[1].font.b


def _with_formulas(cells: dict[str, str]) -> bytes:
    """1 to 4 down the columns A and B, with the elements `cells` in place of those cells."""
    book = Workbook()
    for n in range(1, 5):
        book.active.append([n, n])
    parts = _parts(_saved(book))
    name = "xl/worksheets/sheet1.xml"
    for at, element in cells.items():
        parts[name] = re.sub(rf'<c r="{at}".*?</c>'.encode(), element.encode(), parts[name])
    return _package(parts)


def test_a_formula_filled_down_from_a_changed_cell_stays_with_each_of_the_others() -> None:
    shared = {f"B{n}": f'<c r="B{n}"><f t="shared" si="0"/><v>{n * 2}</v></c>' for n in (2, 3, 4)}
    data = _with_formulas({**shared, "B1": '<c r="B1"><f t="shared" ref="B1:B4" si="0">A1*2</f><v>2</v></c>'})
    after = xlsx.replaced(data, "=A1*2", "=A1*3", False)
    assert [_book(after).active[f"B{n}"].value for n in range(1, 5)] == ["=A1*3", "=A2*2", "=A3*2", "=A4*2"]
    assert [load_workbook(io.BytesIO(after), data_only=True).active[f"B{n}"].value for n in range(1, 5)] == [3, 4, 6, 8]
    # The one below, said in full only where it stands.
    after = _book(xlsx.replaced(data, "=A3*2", "7", False)).active
    assert after["B3"].value == 7 and after["B4"].value == "=A4*2"


def test_what_a_formula_already_held_stands_when_a_part_of_it_is_changed() -> None:
    data = _with_formulas({"B1": '<c r="B1"><f>_xludf.RATES(A1)+[1]Rates!A1*2</f><v>5</v></c>',
                           "A4": '<c r="A4"><v>3E-104</v></c>'})
    after = xlsx.replaced(data, "A1*2", "A1*3", False)
    assert _book(after).active["B1"].value == "=_xludf.RATES(A1)+[1]Rates!A1*3"
    with pytest.raises(ValueError, match="RATIOS, which Excel does not have"):
        xlsx.replaced(data, "RATES", "RATIOS", False)
    # As read_file gives a number the file keeps with a power of ten.
    assert _book(xlsx.replaced(data, "3E-104", "4", False)).active["A4"].value == 4


def test_the_results_of_a_data_table_stay_unless_what_they_come_from_changes() -> None:
    table = '<c r="B2"><f t="dataTable" ref="B2:B4" dt2D="0" dtr="0" r1="D1"/><v>7</v></c>'
    data = _with_formulas({"B1": '<c r="B1"><f>D1*2</f><v>2</v></c><c r="E1" t="str"><v>note</v></c>', "B2": table})
    for old, new, kept in (("note", "remark", [2, 7, 3, 4]), ("=D1*2", "=D1*2+1", [1, None, None, None])):
        after = load_workbook(io.BytesIO(xlsx.replaced(data, old, new, False)), data_only=True).active
        assert [after[f"B{n}"].value for n in (1, 2, 3, 4)] == kept


def test_an_array_is_changed_by_its_formula_and_the_cells_it_fills_are_its_results() -> None:
    array = '<c r="B1"><f t="array" ref="B1:B3">A1:A3*2</f><v>2</v></c>'
    data = _with_formulas({"B1": array, "B3": '<c r="B3"><v>60</v></c>'})
    with pytest.raises(ValueError, match="Sheet!B3 shows a result of the formula in B1, which fills B1:B3"):
        xlsx.replaced(data, "60", "5", False)
    with pytest.raises(ValueError, match="fills B1:B3 together, which Excel changes only as a whole"):
        xlsx.replaced(data, "=A1:A3*2", "5", False)
    # Its results go with the number or the formula they came from: Excel alone works an array out.
    data = _with_formulas({"B1": array, "A2": '<c r="A2"><v>70</v></c>'})
    for old, new, kept in (("70", "80", b"A1:A3*2"), ("=A1:A3*2", "=A1:A3*4", b"A1:A3*4")):
        after = xlsx.replaced(data, old, new, False)
        values = load_workbook(io.BytesIO(after), data_only=True).active
        assert [values[f"B{n}"].value for n in (1, 2, 3, 4)] == [None, None, None, 4]
        assert b'<f t="array" ref="B1:B3">' + kept in _parts(after)["xl/worksheets/sheet1.xml"]
    alone = _with_formulas({"B1": '<c r="B1" cm="1"><f t="array" ref="B1">SUM(A1:A3*A1:A3)</f><v>14</v></c>'})
    after = _parts(xlsx.replaced(alone, "=SUM(A1:A3*A1:A3)", "=SUM(A1:A4*A1:A4)", False))["xl/worksheets/sheet1.xml"]
    assert re.search(rb'<c r="B1" cm="1"><f t="array" ref="B1">SUM\(A1:A4\*A1:A4\)</f></c>', after)


def test_the_header_of_a_table_names_its_column_wherever_a_formula_does() -> None:
    book = Workbook()
    for row in (["Item", "Amount"], ["Rent", 3200], ["Food", 800]):
        book.active.append(row)
    book.active["D1"], book.active["D2"] = "=SUM(Costs[Amount])", "=Costs[[#This Row],[Amount]]*2"
    book.active.add_table(Table(displayName="Costs", ref="A1:B3"))
    data = _saved(book)
    after = xlsx.replaced(data, "Amount", "Net [EUR]", False)
    ws = _book(after).active
    assert [column.name for column in ws.tables["Costs"].tableColumns] == ["Item", "Net [EUR]"]
    assert (ws["D1"].value, ws["D2"].value) == ("=SUM(Costs[Net '[EUR']])", "=Costs[[#This Row],[Net '[EUR']]]*2")
    values = load_workbook(io.BytesIO(xlsx.replaced(after, "3200", "3300", False)), data_only=True).active
    assert (values["D1"].value, values["D2"].value) == (4100, 6600)
    with pytest.raises(ValueError, match="another column named Amount"):
        xlsx.replaced(data, "Item", "amount", False)
    with pytest.raises(ValueError, match="needs a name"):
        xlsx.replaced(data, "Item", "", False)


def test_a_new_format_is_a_style_of_its_own_beside_the_one_the_cell_had() -> None:
    book = Workbook()
    book.active["A1"], book.active["A2"], book.active["A3"] = "x", "plan", "plan b"
    for at in ("A2", "A3"):
        book.active[at].font = book.active[at].font.copy(b=True)
    ws = _book(xlsx.replaced(_saved(book), "plan", "12.5%", False)).active
    assert (ws["A2"].value, ws["A2"].number_format, ws["A2"].font.b) == (0.125, "0.0%", True)
    assert ws["A3"].number_format == "General" and ws["A3"].font.b


def _filled(fill) -> bytes:
    book = Workbook()
    fill(book.active)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _shown(data: bytes) -> list[str]:
    return xlsx.lines(zipfile.ZipFile(io.BytesIO(data)))[1:]


def test_a_cell_named_by_its_place_is_that_cell_though_a_formula_holds_the_same_words() -> None:
    """(2026-12-24: "B2=100" stood in =IF(B2=100,10,0), which was changed in place of the cell, and "B3=" could fill none.)"""
    def fill(ws) -> None:
        for at, value in (("A1", "Item"), ("B1", "Price"), ("C1", "Fee"), ("A2", "Pen"), ("B2", 100), ("C2", "=IF(B2=100,10,0)"),
                          ("C3", '=IF(B3="","",B3*20)')):
            ws[at] = value
    data = _filled(fill)
    assert _shown(xlsx.replaced(data, "B2=100", "120", False))[1] == "A2=Pen\tB2=120\tC2=0 (=IF(B2=100,10,0))"
    assert _shown(xlsx.replaced(data, "B3=", "6", False))[2] == 'B3=6\tC3=120 (=IF(B3="","",B3*20))'
    # Words that name no such cell are looked for as ever.
    assert "B2=90" in _shown(xlsx.replaced(data, "B2=100,10", "B2=90,10", False))[1]


def test_a_row_filled_under_a_table_belongs_to_it_and_to_its_total() -> None:
    """(2026-12-24: the row was written, the table ended above it, and its total stayed as it was.)"""
    def fill(ws) -> None:
        for row in (["Day", "What", "Amount"], ["Mon", "Tea", 20.5], ["Tue", "Bus", 40]):
            ws.append(row)
        ws.add_table(Table(displayName="Costs", ref="A1:C3"))
        ws["E1"] = "=SUM(Costs[Amount])"
    data = _filled(fill)
    for old, new in (("A4=", "Wed"), ("B4=", "Lunch"), ("C4=", "35")):
        data = xlsx.replaced(data, old, new, False)
    assert _shown(data)[0].endswith("E1=95.5 (=SUM(Costs[Amount]))") and _shown(data)[3] == "A4=Wed\tB4=Lunch\tC4=35"
    assert load_workbook(io.BytesIO(data)).active.tables["Costs"].ref == "A1:C4"
    # Several cells in one call, so that a list is sorted in the sheet it stands in.
    again = xlsx.replaced(data, "A2=Mon\tB2=Tea\tC2=20.5\nA3=Tue\tB3=Bus\tC3=40", "A2=Tue\tB2=Bus\tC2=40\nA3=Mon\tB3=Tea\tC3=20.5", False)
    assert _shown(again)[1:3] == ["A2=Tue\tB2=Bus\tC2=40", "A3=Mon\tB3=Tea\tC3=20.5"]
    with pytest.raises(ValueError, match="the same cells"):
        xlsx.replaced(data, "A2=Mon\tB2=Tea", "A2=Tue", False)


def test_a_cell_that_merged_cells_hide_is_refused_by_the_one_that_shows() -> None:
    def fill(ws) -> None:
        ws["A1"], ws["B1"], ws["B2"] = "Week", "Topic", "Start"
        ws.merge_cells("B2:B4")
    with pytest.raises(ValueError, match="only B2 shows"):
        xlsx.replaced(_filled(fill), "B3=", "Tests", False)


def test_a_workbook_written_anew_is_told_what_of_its_look_it_loses() -> None:
    def fill(ws) -> None:
        ws.append(["Name", "Mark"])
        ws.append(["Kim", "=40*2"])
        ws["A1"].fill = PatternFill("solid", start_color="FFCC00")
        ws.conditional_formatting.add("B2:B9", CellIsRule(operator="lessThan", formula=["80"], font=Font(color="FF0000")))
        ws.oddHeader.center.text = "Class 3"
        ws.add_data_validation(DataValidation(type="list", formula1='"a,b"', sqref="A2:A9"))
    lost = office.lost(_filled(fill), _filled(lambda ws: ws.append(["Name", "Mark"])))
    assert all(one in lost for one in ("1 colour rule", "1 print header", "1 dropdown list", "1 formula", "1 cell colour")), lost


def test_a_file_that_is_no_workbook_is_said_to_be_so() -> None:
    with pytest.raises(ValueError, match="not a readable Excel workbook"):
        xlsx.replaced(b"not a zip", "a", "b", False)


def test_summary_names_the_sheets_and_their_rows() -> None:
    assert xlsx.summary(xlsx.make(BUDGET)) == "an Excel workbook with 收支 (6 rows), 汇总 (3 rows)"
    assert xlsx.summary(xlsx.make("a\n1")) == "an Excel workbook with Sheet1 (2 rows)"
    assert xlsx.summary(_saved(Workbook())) == "an Excel workbook with Sheet (empty)"


def test_cells_are_in_excels_face_for_the_texts_language_and_print_on_the_regions_paper(monkeypatch) -> None:
    def face(text: str) -> str:
        return _book(xlsx.make(text))["Sheet1"]["A2"].font.name

    assert face("Name,Amount\nRent,100") == "Calibri"
    assert face("品名,メモ\nお茶,あとで払う") == "Yu Gothic" and face("이름,금액\n월세,100") == "Malgun Gothic"
    # Han alone reads as Chinese: Japanese written without kana needs a workbook with some kana in it.
    assert face("名前,金額\n家賃,100") == "DengXian"
    assert _book(xlsx.make("a,b\n1,2"))["Sheet1"].page_setup.paperSize == 9
    monkeypatch.setattr(xlsx.design, "regional_paper", lambda: "letter")
    assert _book(xlsx.make("a,b\n1,2"))["Sheet1"].page_setup.paperSize == 1
