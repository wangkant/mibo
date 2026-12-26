"""read_file on a workbook gives what its cells say in Excel: the sheets by name and in the workbook's order, dates, times
and percentages as written, a formula beside its result or, with no result kept, as one Excel works out, never as an
empty cell. What was read can be given back to edit_file, and the difference of an edit holds only what was changed."""
from __future__ import annotations

import datetime
import io
import re
import zipfile

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.utils.datetime import MAC_EPOCH

from mibo.shell import filejob, files
from mibo.shell.grants import Grants
from mibo.shell.office import xlsx


def _with(data: bytes, **parts: tuple[str, str]) -> bytes:
    """The package with `old` replaced by `new` in the parts whose name ends so (sheet1=("<v/>", "<v>3</v>"))."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as source, zipfile.ZipFile(out, "w") as target:
        for name in source.namelist():
            # openpyxl writes an empty element in one way with lxml and in another without.
            body = re.sub(rb"<v ?/>|<v></v>", b"<v/>", source.read(name))
            for part, (old, new) in parts.items():
                if name.endswith(f"/{part}.xml"):
                    assert old.encode() in body, (name, old)
                    body = body.replace(old.encode(), new.encode())
            target.writestr(name, body)
    return out.getvalue()


def _saved(book: Workbook) -> bytes:
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


@pytest.fixture
def spending() -> bytes:
    """A workbook whose sheets were put in another order than their parts, March before January, with a total, a
    column filled down as Excel stores one (one shared formula), and results kept."""
    book = Workbook()
    march = book.active
    march.title = "March"
    for row in (["Day", "At", "Amount", "Share"],
                [datetime.date(2026, 3, 22), datetime.time(14, 30), 3000, 0.125],
                [datetime.datetime(2026, 3, 23, 9, 5), None, 200, 0.5]):
        march.append(row)
    march["D2"].number_format = march["D3"].number_format = "0.0%"
    march["C4"], march["E2"], march["E3"] = "=SUM(C2:C3)", "=C2*D2", "=C3*D3"
    january = book.create_sheet("January")
    january["A1"], january["B1"], january["C1"] = True, datetime.timedelta(hours=26, minutes=15), "=1/3"
    january.sheet_state = "hidden"
    book.move_sheet("January", -1)
    data = _saved(book)
    part = next(n for n in ("sheet1", "sheet2") if b"SUM(C2:C3)" in zipfile.ZipFile(io.BytesIO(data)).read(
        f"xl/worksheets/{n}.xml"))
    for old, new in (("<f>SUM(C2:C3)</f><v/>", "<f>SUM(C2:C3)</f><v>3200</v>"),
                     ("<f>C2*D2</f><v/>", '<f t="shared" ref="E2:E3" si="0">C2*D2</f><v>375</v>'),
                     ("<f>C3*D3</f><v/>", '<f t="shared" si="0"/><v>100</v>')):
        data = _with(data, **{part: (old, new)})
    return data


def _read(tmp_path, data: bytes) -> list[str]:
    path = tmp_path / "spending.xlsx"
    path.write_bytes(data)
    out = files.read(str(path))
    assert "text of the Excel document" in out
    return [line.split("\t", 1)[1] for line in out.splitlines()[1:]]


def test_a_workbook_reads_as_excel_shows_it(tmp_path, spending):
    rows = _read(tmp_path, spending)
    assert rows[0] == "[sheet 1: January] (hidden)" and rows[2] == "[sheet 2: March]"
    assert rows[1] == "A1=TRUE\tB1=26:15\tC1=(=1/3, worked out when Excel opens it)"
    assert rows[4] == "A2=2026-03-22\tB2=14:30\tC2=3000\tD2=12.5%\tE2=375 (=C2*D2)"
    assert "A3=2026-03-23 09:05" in rows[5] and rows[5].endswith("E3=100 (formula)")
    assert rows[6].endswith("C4=3200 (=SUM(C2:C3))")


def test_dates_count_from_the_workbooks_own_day_and_east_asian_date_formats_are_dates(tmp_path):
    book = Workbook()
    book.epoch = MAC_EPOCH
    book.active["A1"] = datetime.date(2026, 11, 22)
    assert "A1=2026-11-22" in _read(tmp_path, _saved(book))
    # Format 31 is Excel's yyyy年m月d日, which openpyxl leaves as General: read, and found again, as the date it is.
    plain = Workbook()
    plain.active["A2"] = 46348
    plain.active["A2"].number_format = "0.00"
    east = _with(_saved(plain), styles=('numFmtId="2"', 'numFmtId="31"'))
    assert "A2=2026-11-22" in _read(tmp_path, east)
    changed = xlsx.replaced(east, "2026-11-22", "2026-11-23", False)
    # Still a day in the format it had, not in one of ours.
    assert "A2=2026-11-23" in _read(tmp_path, changed) and load_workbook(io.BytesIO(changed)).active["A2"]._style.numFmtId == 31


@pytest.mark.parametrize(("old", "new", "cell", "value"), [
    ("2026-03-22", "2026-03-24", "A2", datetime.datetime(2026, 3, 24)),
    ("2026-03-23 09:05", "2026-03-23 10:00", "A3", datetime.datetime(2026, 3, 23, 10, 0)),
    ("14:30", "15:45", "B2", datetime.time(15, 45)), ("12.5%", "20%", "D2", 0.2),
    ("=SUM(C2:C3)", "=SUM(C2:C3)*2", "C4", "=SUM(C2:C3)*2")])
def test_what_was_read_is_found_by_an_edit(spending, old, new, cell, value):
    assert load_workbook(io.BytesIO(xlsx.replaced(spending, old, new, False)))["March"][cell].value == value


def test_an_edit_shows_only_the_cell_it_changed_and_brings_what_follows_from_it_up_to_date(tmp_path, spending):
    path, home = tmp_path / "spending.xlsx", tmp_path / "home"
    path.write_bytes(spending)
    home.mkdir()
    grants = Grants(home / "runtime" / "desktop", home)
    job = filejob.prepare("edit", {"path": str(path), "old_string": "200", "new_string": "250"}, str(tmp_path), grants)
    changed = [line for line in job["card"]["diff"].split("\n") if line.startswith(("-", "+"))]
    row = "A3=2026-03-23 09:05\tC3={}\tD3=50%\tE3==C3*D3"
    assert changed == ["-" + row.format(200), "+" + row.format(250)]
    assert "worked out only when they open it in Excel" in filejob.perform(job, grants, home)   # January's =1/3
    after = files.read(str(path))
    assert "C4=3250 (=SUM(C2:C3))" in after and "E3=125 (formula)" in after and "E2=375 (=C2*D2)" in after


def test_a_formula_only_excel_works_out_loses_a_result_that_no_longer_holds(tmp_path):
    book = Workbook()
    for row in (["Food", 200], ["Rent", 900], ['=VLOOKUP("Food",A1:B2,2,FALSE)', "=B2*2"]):
        book.active.append(row)
    data = _with(_saved(book), sheet1=("FALSE)</f><v/>", "FALSE)</f><v>200</v>"))
    data = _with(data, sheet1=("<f>B2*2</f><v/>", "<f>B2*2</f><v>1800</v>"))
    after = _read(tmp_path, xlsx.replaced(data, "200", "250", False))
    assert after[3] == 'A3=(=VLOOKUP("Food",A1:B2,2,FALSE), worked out when Excel opens it)\tB3=1800 (=B2*2)'


def test_only_filled_cells_are_read_and_a_cell_that_does_not_say_its_place_is_read_where_it_stands(tmp_path):
    book = Workbook()
    book.active["A1"], book.active["C1"], book.active["B3"] = "a", "c", "b"
    book.active["B1"].number_format = book.active["A2"].number_format = "0.00"   # styled, and empty
    assert _read(tmp_path, _saved(book)) == ["[sheet 1: Sheet]", "A1=a\tC1=c", "B3=b"]
    # Some programs write rows and cells without their places.
    bare = Workbook()
    bare.active.append(["x", 5])
    bare = _with(_saved(bare), sheet1=(' r="A1"', ""))
    bare = _with(_with(bare, sheet1=(' r="B1"', "")), sheet1=('<row r="1"', "<row"))
    assert _read(tmp_path, bare)[1] == "A1=x\tB1=5"
    assert _read(tmp_path, xlsx.replaced(bare, "5", "6", False))[1] == "A1=x\tB1=6"


def test_a_package_that_does_not_name_its_sheets_is_read_by_their_numbers(tmp_path):
    book = Workbook()
    book.active["A1"] = "only"
    data = _with(_saved(book), workbook=("<sheets>", "<other>"))
    data = _with(data, workbook=("</sheets>", "</other>"))
    data = _with(data, workbook=("<sheet ", "<leaf "))
    assert _read(tmp_path, data) == ["[sheet 1]", "A1=only"]


def test_a_japanese_texts_reading_is_not_read_as_part_of_it(tmp_path):
    book = Workbook()
    book.active["A1"] = "city"
    city = '<t>東京</t><rPh sb="0" eb="2"><t>トウキョウ</t></rPh>'
    # In the cell itself, as openpyxl writes a text, and among the shared texts, as Excel does.
    inside = _with(_saved(book), sheet1=("<t>city</t>", city))
    assert _read(tmp_path, inside)[1] == "A1=東京"
    assert load_workbook(io.BytesIO(xlsx.replaced(inside, "東京", "大阪", False))).active["A1"].value == "大阪"
    shared = io.BytesIO(_with(_saved(book), sheet1=('t="inlineStr"><is><t>city</t></is>', 't="s"><v>0</v>')))
    with zipfile.ZipFile(shared, "a") as package:
        package.writestr("xl/sharedStrings.xml", (
            f'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><si>{city}</si></sst>').encode())
    assert _read(tmp_path, shared.getvalue())[1] == "A1=東京"
