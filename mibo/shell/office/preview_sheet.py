"""A workbook's sheets and a CSV file as tables, for the panel beside the chat (made.py, fileview.js).

Cells read as Excel shows them, through their number formats (number_format.py); a formula whose result the file does not
hold is worked out where that is certain (formulas.py), and else shows itself."""
from __future__ import annotations

import csv
import io
import re
import zipfile
from xml.etree import ElementTree

from lxml import etree
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from openpyxl.utils.datetime import to_excel

from mibo.shell.office import formulas, main_part, preview_chart, related
from mibo.shell.office.number_format import formatted
from mibo.shell.office.preview_kit import NS, Pictures, pt, theme_colors
from mibo.shell.office.xlsx import OWN_DAYS

# The most rows and columns of one sheet the panel shows, and the most sheets [own choice: the panel is a glance;
# the file is opened for more].
ROWS_MOST, COLUMNS_MOST, SHEETS_MOST = 300, 40, 12
# Excel's default column width in characters, and a character's width in points at the default font.
WIDTH_DEFAULT, CHAR_PT = 8.43, 5.6
HEIGHT_DEFAULT = 15.0
SIDES = ("Top", "Right", "Bottom", "Left")
LINES = {"hair": 1, "thin": 1, "medium": 2, "thick": 3, "double": 3}
XDR = {**NS, "xdr": "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"}


def _color(color) -> str:
    """A cell colour as #rrggbb when the file gives it as ARGB; theme and indexed colours are left to the page."""
    if color is None or getattr(color, "type", "") != "rgb" or not isinstance(color.rgb, str):
        return ""
    value = color.rgb[-6:]
    # Excel does not go by the alpha, which openpyxl writes as 00; all zeros is what it gives for no colour.
    return f"#{value.lower()}" if re.fullmatch(r"[0-9A-Fa-f]{6}", value) and color.rgb != "00000000" else ""


def _numbers(values, written) -> formulas.Book:
    """The workbook's cells for its formulas: each one's stored value, or its formula where the file holds no result."""
    titles = {ws.title.lower(): ws.title for ws in written.worksheets}

    def load(name: str) -> dict[tuple[int, int], object]:
        kept, found = values[titles[name]], {}
        for line in written[titles[name]].iter_rows():
            for cell in line:
                value = kept.cell(cell.row, cell.column).value
                if value is None and cell.data_type == "f":
                    value = formulas.Formula(cell.value) if isinstance(cell.value, str) else formulas.LEFT
                if value is not None:
                    found[cell.row, cell.column] = value if isinstance(value, (bool, int, float, str)) or \
                        value is formulas.LEFT else to_excel(value, values.epoch)
        return found

    return formulas.Book(load, {name.lower(): one.attr_text or "" for name, one in written.defined_names.items()})


def _values(book: formulas.Book, sheet: str, ref: str) -> list:
    """The cells a chart's reference names, in their order, formulas worked out."""
    span = book.span(ref.replace("$", ""), sheet)
    if span is None or (span.right - span.left + 1) * (span.bottom - span.top + 1) > ROWS_MOST * COLUMNS_MOST:
        return []
    places = [(span.sheet, row, column) for row in range(span.top, span.bottom + 1) for column in range(span.left, span.right + 1)]
    found = formulas.worked(book, places)
    return [found.get(place) for place in places]


def _over(package: zipfile.ZipFile, part: str, sheet: str, book: formulas.Book, scheme: dict, pictures: Pictures) -> list[dict]:
    """The charts and pictures of the sheet in `part`: {"at": [column, row] of the cell its corner is in, from 0, "to": where it
    ends, "w", "h" in points, and "chart" or "img"}."""
    drawing = next((place for kind, _, place in related(package, part) if kind == "drawing"), "")
    if not drawing:
        return []
    parts = {rid: place for _, rid, place in related(package, drawing)}
    looks = etree.fromstring(package.read(part))
    default = looks.find("{*}sheetFormatPr")
    high = float(default.get("defaultRowHeight", HEIGHT_DEFAULT)) if default is not None else HEIGHT_DEFAULT
    heights = {int(row.get("r", 0)) - 1: float(row.get("ht")) for row in looks.iter("{*}row") if row.get("ht")}
    widths = {n - 1: float(col.get("width")) for col in looks.iter("{*}col") if col.get("width")
              for n in range(int(col.get("min")), min(int(col.get("max")), COLUMNS_MOST) + 1)}
    found = []
    for anchor in etree.fromstring(package.read(drawing)):
        corner = [int(anchor.findtext(f"xdr:from/xdr:{name}", "0", XDR)) for name in ("col", "row")]
        end, ext = anchor.find("xdr:to", XDR), anchor.find("xdr:ext", XDR)
        if end is not None:
            to = [int(end.findtext(f"xdr:{name}", "0", XDR)) for name in ("col", "row")]
            size = (sum(widths.get(n, WIDTH_DEFAULT) * CHAR_PT for n in range(corner[0], to[0]))
                    + pt(end.findtext("xdr:colOff", "0", XDR)) - pt(anchor.findtext("xdr:from/xdr:colOff", "0", XDR)),
                    sum(heights.get(n, high) for n in range(corner[1], to[1]))
                    + pt(end.findtext("xdr:rowOff", "0", XDR)) - pt(anchor.findtext("xdr:from/xdr:rowOff", "0", XDR)))
        elif ext is not None:
            size = (pt(ext.get("cx")), pt(ext.get("cy")))
            to, left = list(corner), list(size)
            for axis, each in ((0, lambda n: widths.get(n, WIDTH_DEFAULT) * CHAR_PT), (1, lambda n: heights.get(n, high))):
                while left[axis] > 0 and to[axis] < ROWS_MOST:
                    left[axis] -= each(to[axis])
                    to[axis] += 1
        else:
            continue
        one = {"at": corner, "to": to, "w": round(size[0], 1), "h": round(size[1], 1)}
        chart, picture = anchor.find(".//c:chart", XDR), anchor.find(".//a:blip", XDR)
        if chart is not None:
            drawn = preview_chart.read(package.read(parts[chart.get(f"{{{NS['r']}}}id")]), scheme, lambda ref: _values(book, sheet, ref))
            if drawn:
                found.append({**one, "chart": preview_chart.ticked(drawn)})
        elif picture is not None and picture.get(f"{{{NS['r']}}}embed") in parts:
            found.append({**one, "img": pictures.url(package.read(parts[picture.get(f"{{{NS['r']}}}embed")]))})
    return found


def _sheet(values_ws, formulas_ws, book: formulas.Book, over: list[dict]) -> dict:
    # As far as its charts and pictures go, too.
    rows_total = max(values_ws.max_row or 0, *(one["to"][1] + 1 for one in over), 0)
    columns_total = max(values_ws.max_column or 0, *(one["to"][0] + 1 for one in over), 0)
    hidden_rows = {n for n, d in values_ws.row_dimensions.items() if d.hidden}
    # A file writes neighbouring columns of one width once, under the first of them.
    looks = {c: look for look in values_ws.column_dimensions.values() for c in range(look.min, min(look.max, COLUMNS_MOST) + 1)}
    columns = [c for c in range(1, min(columns_total, COLUMNS_MOST) + 1) if c not in looks or not looks[c].hidden]
    merged = {}
    covered = set()
    for rng in values_ws.merged_cells.ranges:
        bottom, right = min(rng.max_row, ROWS_MOST), min(rng.max_col, COLUMNS_MOST)
        merged[(rng.min_row, rng.min_col)] = (bottom - rng.min_row + 1, right - rng.min_col + 1)
        covered.update((r, c) for r in range(rng.min_row, bottom + 1) for c in range(rng.min_col, right + 1))
    rows = []
    name, epoch = values_ws.title.lower(), values_ws.parent.epoch
    unset = [(name, cell.row, cell.column) for line in formulas_ws.iter_rows(
        max_row=min(rows_total, ROWS_MOST) or 1, max_col=min(columns_total, COLUMNS_MOST) or 1)
             for cell in line if cell.data_type == "f" and values_ws.cell(cell.row, cell.column).value is None]
    results = formulas.worked(book, unset)

    usual = next((font.sz for font in values_ws.parent._fonts), 11)
    for r in range(1, min(rows_total, ROWS_MOST) + 1):
        if r in hidden_rows:
            continue
        row = []
        for c in columns:
            if (r, c) in covered and (r, c) not in merged:
                row.append(None)
                continue
            cell = values_ws.cell(r, c)
            value = results.get((name, r, c), cell.value)
            raw = formulas_ws.cell(r, c).value
            if value is None and isinstance(raw, str) and raw.startswith("="):
                shown = {"v": raw, "fx": 1}
            else:
                # The file does not say how the computer writes a day in its own form; the format is read first, as a cell
                # the file does not have takes its style from that.
                code = cell.number_format
                text, ink = formatted(value, None if cell._style.numFmtId in OWN_DAYS else code, epoch)
                shown = {"v": text, **({"c": ink} if ink else {})}
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                shown["n"] = 1
            font, fill, align = cell.font, cell.fill, cell.alignment
            if font is not None:
                if font.b:
                    shown["b"] = 1
                if font.i:
                    shown["i"] = 1
                if (ink := _color(font.color)) and "c" not in shown:
                    shown["c"] = ink
                if font.sz and font.sz != usual:
                    shown["s"] = font.sz
            edges = {side: {"w": LINES.get(edge.style, 1), "c": _color(edge.color) or "#000000"} for side in SIDES
                     if (edge := getattr(cell.border, side.lower())) is not None and edge.style}
            if edges:
                shown["bd"] = edges
            if fill is not None and fill.fill_type == "solid" and (ground := _color(fill.fgColor)):
                shown["bg"] = ground
            if align is not None and align.horizontal in ("left", "center", "right"):
                shown["a"] = align.horizontal[0]
            if (r, c) in merged:
                down, across = merged[(r, c)]
                if down > 1:
                    shown["rs"] = down
                if across > 1:
                    shown["cs"] = across
            row.append(shown)
        height = values_ws.row_dimensions[r].height if r in values_ws.row_dimensions else None
        rows.append({"n": r, "cells": row, **({"h": height} if height else {})})
    widths = [round((looks[c].width if c in looks else WIDTH_DEFAULT) * CHAR_PT, 1) for c in columns]
    return {"name": values_ws.title, "cols": [get_column_letter(c) for c in columns], "widths": widths,
            "rows": rows, **({"plain": 1} if values_ws.sheet_view.showGridLines is False else {}),
            **({"over": [{**one, "at": [columns.index(one["at"][0] + 1), one["at"][1]]} for one in over
                                       if one["at"][0] + 1 in columns]} if over else {}), **({"cut": True} if rows_total > ROWS_MOST or columns_total > COLUMNS_MOST else {})}


def _bare(data: bytes) -> bytes:
    """The workbook without what ties its pivot tables and other workbooks to it, which openpyxl reads and not every program
    writes as it expects; what they show is in the sheets' cells."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as source, zipfile.ZipFile(out, "w") as target:
        main = main_part(source)
        for info in source.infolist():
            part = source.read(info)
            if info.filename == main or (info.filename.endswith(".rels") and b"/pivotTable" in part):
                root = ElementTree.fromstring(part)
                for child in [child for child in root if child.tag.endswith(("}pivotCaches", "}externalReferences"))
                              or child.get("Type", "").endswith("/pivotTable")]:
                    root.remove(child)
                part = ElementTree.tostring(root)
            target.writestr(info.filename, part)
    return out.getvalue()


def workbook(data: bytes) -> dict:
    """{"sheets": [{"name", "cols", "widths", "rows": [{"n", "cells"}], "over", "cut"}], "count"}: each sheet's cells as
    shown, a merged cell's covered neighbours None, and the charts and pictures over them."""
    whole, data = data, _bare(data)
    values, written = (load_workbook(io.BytesIO(data), data_only=only) for only in (True, False))
    book = _numbers(values, written)
    names = [ws.title for ws in values.worksheets]
    over = _all_over(whole, book)
    return {"sheets": [_sheet(values[name], written[name], book, over.get(name, [])) for name in names[:SHEETS_MOST]], "count": len(names)}


def _all_over(data: bytes, book: formulas.Book) -> dict[str, list[dict]]:
    """What lies over the cells of each sheet (`_over`), by its name."""
    with zipfile.ZipFile(io.BytesIO(data)) as package:
        main = main_part(package)
        parts = related(package, main)
        themes = [place for kind, _, place in parts if kind == "theme"]
        scheme, pictures = theme_colors(etree.fromstring(package.read(themes[0])) if themes else None), Pictures()
        places = {rid: place for _, rid, place in parts}
        found = {}
        for sheet in etree.fromstring(package.read(main)).iter("{*}sheet"):
            part = next((places[value] for key, value in sheet.attrib.items() if key.endswith("}id") and value in places), "")
            if part:
                found[sheet.get("name")] = _over(package, part, sheet.get("name").lower(), book, scheme, pictures)
        return found


def table(text: str) -> dict:
    """A CSV or tab-separated text as one sheet of rows; the first row is its header."""
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel_tab if "\t" in sample and "," not in sample else csv.excel
    rows, cut = [], False
    for n, row in enumerate(csv.reader(io.StringIO(text), dialect)):
        if n >= ROWS_MOST:
            cut = True
            break
        rows.append(row[:COLUMNS_MOST])
        cut = cut or len(row) > COLUMNS_MOST
    width = max((len(r) for r in rows), default=0)
    numeric = re.compile(r"\s*[-+]?[¥$€£]?\d[\d,]*(?:\.\d+)?\s*%?\s*")
    cells = [{"n": n + 1, "cells": [{"v": v, **({"n": 1} if n and numeric.fullmatch(v) else {}),
                                     **({"b": 1} if n == 0 else {})} for v in r + [""] * (width - len(r))]}
             for n, r in enumerate(rows)]
    return {"sheets": [{"name": "", "cols": [get_column_letter(c + 1) for c in range(width)], "widths": [],
                        "rows": cells, **({"cut": True} if cut else {})}], "count": 1}
