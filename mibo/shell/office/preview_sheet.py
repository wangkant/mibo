"""A workbook's sheets and a CSV file as tables, for the panel beside the chat (made.py, fileview.js).

Each sheet is read as Excel shows it: a cell's value through its number format (a percentage as 50%, money with its
sign and separators, a date as a date), its weight, colour, fill and alignment, merged cells spanning, hidden rows and
columns left out, and the width each column was given. A formula whose value the file does not hold (a workbook
written by a library and never opened in Excel) shows the formula. A CSV file's separator is found as Python's
csv.Sniffer finds it.
"""
from __future__ import annotations

import csv
import datetime
import io
import re

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

# The most rows and columns of one sheet the panel shows, and the most sheets [own choice: the panel is a glance;
# the file is opened for more].
ROWS_MOST, COLUMNS_MOST, SHEETS_MOST = 300, 40, 12
# Excel's default column width in characters, and a character's width in points at the default font.
WIDTH_DEFAULT, CHAR_PT = 8.43, 5.6
_SECTION = re.compile(r'"[^"]*"|\\.|\[[^\]]*\]')


def formatted(value, form: str = "General") -> str:
    """`value` as Excel shows it in number format `form`: the first section of the format, its decimals, thousands
    separators, percent and the literal text around the number (a currency sign, a unit); a date as a date."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, datetime.datetime):
        return value.strftime("%Y-%m-%d %H:%M") if (value.hour or value.minute) else value.strftime("%Y-%m-%d")
    if isinstance(value, datetime.date):
        return value.strftime("%Y-%m-%d")
    if isinstance(value, datetime.time):
        return value.strftime("%H:%M")
    if not isinstance(value, (int, float)):
        return str(value)
    form = (form or "General").split(";")[0 if value >= 0 or ";" not in (form or "") else 1]
    if form == "General" or not re.search(r"[0#?]", form):
        if isinstance(value, float) and not value.is_integer():
            return f"{value:.10g}"
        return str(int(value)) if isinstance(value, float) else str(value)
    bare = _SECTION.sub("", form)
    percent = "%" in bare
    number = value * 100 if percent else value
    digits = re.search(r"[0#?][0#?,]*(?:\.([0#?]+))?", bare)
    decimals = len(digits[1]) if digits and digits[1] else 0
    grouped = "," in (digits[0].split(".")[0] if digits else "")
    text = f"{abs(number):,.{decimals}f}" if grouped else f"{abs(number):.{decimals}f}"
    if value < 0 and ";" not in form:
        text = "-" + text
    # The literal text around the number: quoted strings, escaped characters and currency signs, in place.
    first = re.search(r"[0#?]", form)
    last = max(m.end() for m in re.finditer(r"[0#?%]", form))

    def literal(part: str) -> str:
        return "".join(q[1:-1] if q.startswith('"') else q[1:] if q.startswith("\\") else
                       re.sub(r"\[\$([^-\]]*)[^\]]*\]", r"\1", q) if q.startswith("[") else q
                       for q in re.findall(r'"[^"]*"|\\.|\[[^\]]*\]|[^"\\\[#0?,.%_*]', part))
    return f"{literal(form[:first.start()]).strip() if first else ''}{text}{'%' if percent else ''}" \
           f"{literal(form[last:]).replace('%', '')}"


_TOKEN = re.compile(r"\s*(?:(?P<num>\d+(?:\.\d+)?)|(?P<range>\$?[A-Z]{1,3}\$?\d+:\$?[A-Z]{1,3}\$?\d+)|"
                    r"(?P<ref>\$?[A-Z]{1,3}\$?\d+)|(?P<fn>SUM|AVERAGE|MIN|MAX|COUNT)\(|(?P<op>[-+*/()]))")
_FUNCTIONS = {"SUM": sum, "AVERAGE": lambda v: sum(v) / len(v) if v else None, "MIN": min, "MAX": max,
              "COUNT": len}


def computed(formula: str, number):
    """The value of a formula a workbook holds no value for, when it is arithmetic on numbers and cells or SUM,
    AVERAGE, MIN, MAX or COUNT of one range on the same sheet (the totals a table carries); None for any other.
    `number(row, column)` is a cell's number, or None. [own choice] A full engine is Excel's: this is the preview of a
    workbook written by a library, which holds formulas without their values."""
    tokens, at, text = [], 0, formula.lstrip("=").upper()
    while at < len(text):
        found = _TOKEN.match(text, at)
        if not found or found.end() == at:
            return None
        tokens.append((found.lastgroup, found[found.lastgroup]))
        at = found.end()

    def cell(ref: str):
        found = re.fullmatch(r"\$?([A-Z]{1,3})\$?(\d+)", ref)
        from openpyxl.utils import column_index_from_string
        return int(found[2]), column_index_from_string(found[1])

    def expr(k):
        value, k = term(k)
        while k < len(tokens) and tokens[k][1] in "+-" and tokens[k][0] == "op":
            right, nxt = term(k + 1)
            value = None if value is None or right is None else value + right if tokens[k][1] == "+" else value - right
            k = nxt
        return value, k

    def term(k):
        value, k = atom(k)
        while k < len(tokens) and tokens[k][1] in "*/" and tokens[k][0] == "op":
            right, nxt = atom(k + 1)
            value = (None if value is None or right is None or (tokens[k][1] == "/" and not right) else
                     value * right if tokens[k][1] == "*" else value / right)
            k = nxt
        return value, k

    def atom(k):
        if k >= len(tokens):
            raise ValueError
        kind, word = tokens[k]
        if kind == "num":
            return float(word), k + 1
        if kind == "ref":
            return number(*cell(word)), k + 1
        if kind == "op" and word == "-":
            value, k = atom(k + 1)
            return (None if value is None else -value), k
        if kind == "op" and word == "(":
            value, k = expr(k + 1)
            if k >= len(tokens) or tokens[k][1] != ")":
                raise ValueError
            return value, k + 1
        if kind == "fn" and k + 2 < len(tokens) and tokens[k + 1][0] == "range" and tokens[k + 2][1] == ")":
            (r1, c1), (r2, c2) = (cell(part) for part in tokens[k + 1][1].split(":"))
            values = [v for r in range(min(r1, r2), max(r1, r2) + 1) for c in range(min(c1, c2), max(c1, c2) + 1)
                      if (v := number(r, c)) is not None]
            return (_FUNCTIONS[word](values) if values or word in ("SUM", "COUNT") else None), k + 3
        raise ValueError

    try:
        value, end = expr(0)
    except (ValueError, ZeroDivisionError, RecursionError):
        return None
    return value if end == len(tokens) else None


def _color(color) -> str:
    """A cell colour as #rrggbb when the file gives it as ARGB; theme and indexed colours are left to the page."""
    if color is None or getattr(color, "type", "") != "rgb" or not isinstance(color.rgb, str):
        return ""
    value = color.rgb[-6:]
    return f"#{value.lower()}" if re.fullmatch(r"[0-9A-Fa-f]{6}", value) and color.rgb[:2] != "00" else ""


def _sheet(values_ws, formulas_ws) -> dict:
    rows_total, columns_total = values_ws.max_row or 0, values_ws.max_column or 0
    hidden_rows = {n for n, d in values_ws.row_dimensions.items() if d.hidden}
    columns = [c for c in range(1, min(columns_total, COLUMNS_MOST) + 1)
               if not values_ws.column_dimensions[get_column_letter(c)].hidden]
    merged = {}
    covered = set()
    for rng in values_ws.merged_cells.ranges:
        merged[(rng.min_row, rng.min_col)] = (rng.max_row - rng.min_row + 1, rng.max_col - rng.min_col + 1)
        covered.update((r, c) for r in range(rng.min_row, rng.max_row + 1) for c in range(rng.min_col,
                                                                                            rng.max_col + 1))
    rows = []
    numbers: dict = {}

    def number(r: int, c: int, depth: int = 0):
        """A cell's number: its value, or its formula's computed when the file holds no value."""
        if (r, c) in numbers:
            return numbers[(r, c)]
        numbers[(r, c)] = None
        value = values_ws.cell(r, c).value
        if value is None and formulas_ws is not None and depth < 50:
            raw = formulas_ws.cell(r, c).value
            if isinstance(raw, str) and raw.startswith("="):
                value = computed(raw, lambda rr, cc: number(rr, cc, depth + 1))
        found = value if isinstance(value, (int, float)) and not isinstance(value, bool) else None
        numbers[(r, c)] = found
        return found

    for r in range(1, min(rows_total, ROWS_MOST) + 1):
        if r in hidden_rows:
            continue
        row = []
        for c in columns:
            if (r, c) in covered and (r, c) not in merged:
                row.append(None)
                continue
            cell = values_ws.cell(r, c)
            value = cell.value
            if value is None and formulas_ws is not None:
                raw = formulas_ws.cell(r, c).value
                total = number(r, c) if isinstance(raw, str) and raw.startswith("=") else None
                shown = ({"v": formatted(total, cell.number_format), "n": 1} if total is not None else
                         {"v": str(raw), "fx": 1} if isinstance(raw, str) and raw.startswith("=") else {"v": ""})
            else:
                shown = {"v": formatted(value, cell.number_format)}
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                shown["n"] = 1
            font, fill, align = cell.font, cell.fill, cell.alignment
            if font is not None:
                if font.b:
                    shown["b"] = 1
                if font.i:
                    shown["i"] = 1
                if ink := _color(font.color):
                    shown["c"] = ink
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
        rows.append({"n": r, "cells": row})
    widths = [round((values_ws.column_dimensions[get_column_letter(c)].width or WIDTH_DEFAULT) * CHAR_PT, 1)
              for c in columns]
    return {"name": values_ws.title, "cols": [get_column_letter(c) for c in columns], "widths": widths,
            "rows": rows, **({"cut": True} if rows_total > ROWS_MOST or columns_total > COLUMNS_MOST else {})}


def workbook(data: bytes) -> dict:
    """{"sheets": [{"name", "cols", "widths", "rows": [{"n", "cells"}], "cut"}], "count"}: each sheet's cells as
    shown, a merged cell's covered neighbours None."""
    values = load_workbook(io.BytesIO(data), data_only=True)
    formulas = load_workbook(io.BytesIO(data), data_only=False)
    names = [ws.title for ws in values.worksheets]
    sheets = [_sheet(values[name], formulas[name] if name in formulas.sheetnames else None)
              for name in names[:SHEETS_MOST]]
    return {"sheets": sheets, "count": len(names)}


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
