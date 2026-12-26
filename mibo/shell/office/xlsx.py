"""Excel workbooks: made from the tables a model writes, read as lines of cells, and changed by exact replacement of
a cell's text.

One table per sheet, as Markdown, CSV or tab-separated rows; a "# name" line names the next sheet. What a cell is
comes from how it is written, never its words: digits a number would change stay text, and formulas are checked
before anything is written."""
from __future__ import annotations

import copy
import datetime
import io
import re
import unicodedata
import zipfile
from collections import Counter
from decimal import Decimal
from posixpath import join
from typing import NamedTuple
from xml.etree import ElementTree

from lxml import etree
from openpyxl import Workbook
from openpyxl.formula import Tokenizer
from openpyxl.formula.tokenizer import TokenizerError
from openpyxl.formula.translate import Translator
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.styles.numbers import BUILTIN_FORMATS, is_date_format, is_timedelta_format
from openpyxl.utils import column_index_from_string, get_column_letter, quote_sheetname
from openpyxl.utils.datetime import MAC_EPOCH, WINDOWS_EPOCH, from_excel, to_excel
from openpyxl.utils.escape import unescape
from openpyxl.utils.formulas import FORMULAE

from mibo.shell.office import UNWORKED, design, formulas, main_part, patched, related, text_width
from mibo.shell.office.formulas import LAST_COLUMN, LAST_ROW, bounds
from mibo.shell.office.number_format import plain

_HEADER_FILL = PatternFill("solid", fgColor="DDEBF7")
_TOTAL_FILL = PatternFill("solid", fgColor="F2F2F2")
_GRID = Side("thin", color="BFBFBF")
_RULE = Side("thin", color="595959")
_WIDEST = 50   # a column is never wider than this; longer text wraps
_WRAP = 40     # text wider than this wraps

_TABLE_RULE = re.compile(r"\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?")
_HEADING = re.compile(r"#{1,6}\s+(.*?)\s*#*")
# A number as people write it: a sign, a currency sign, thousands separators, decimals, a percent sign.
_NUMBER = re.compile(rf"([-+]?)({design.MONEY}?)(\d{{1,3}}(?:,\d{{3}})+|\d+)(?:\.(\d+))?\s*(%|％)?")
_DATE = re.compile(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})(?:[ T](\d{1,2}):(\d{2})(?::(\d{2}))?)?")
_CLOCK = re.compile(r"(\d+):(\d{2})(?::(\d{2}))?")
# A header or a row's label that names a share: a formula under it shows as a percentage.
_PERCENT_HEADER = re.compile(r"%|％")
_DATE_FUNCTIONS = ("=TODAY(", "=DATE(", "=EDATE(", "=EOMONTH(", "=WORKDAY(", "=DATEVALUE(")

# Functions newer than Excel 2007, which the file must name with the _xlfn. prefix Excel itself writes.
_XLFN = frozenset(["CONCAT", "TEXTJOIN", "IFS", "SWITCH", "MAXIFS", "MINIFS", "XLOOKUP", "XMATCH", "IFNA", "DAYS", "ISOWEEKNUM", "XOR", "NUMBERVALUE", "FORMULATEXT", "ISFORMULA", "SHEET", "SHEETS", "UNICHAR", "UNICODE", "ARABIC", "BASE", "DECIMAL", "AGGREGATE", "CEILING.MATH", "FLOOR.MATH", "CEILING.PRECISE", "FLOOR.PRECISE", "STDEV.S", "STDEV.P", "VAR.S", "VAR.P", "PERCENTILE.INC", "PERCENTILE.EXC", "QUARTILE.INC", "QUARTILE.EXC", "RANK.EQ", "RANK.AVG", "MODE.SNGL", "NORM.DIST", "NORM.INV", "NORM.S.DIST", "NORM.S.INV", "T.DIST", "T.INV", "T.TEST", "CHISQ.TEST", "F.TEST", "BINOM.DIST", "POISSON.DIST", "EXPON.DIST", "GAMMA.DIST", "LOGNORM.DIST", "WEIBULL.DIST", "CONFIDENCE.NORM", "CONFIDENCE.T", "COVARIANCE.S", "COVARIANCE.P", "TEXTBEFORE", "TEXTAFTER"])
# Functions whose result fills several cells; a file written here has none of the metadata that spilling needs.
_SPILL = frozenset(["FILTER", "SORT", "SORTBY", "UNIQUE", "SEQUENCE", "RANDARRAY", "TEXTSPLIT", "LET", "LAMBDA", "VSTACK", "HSTACK", "TOCOL", "TOROW", "CHOOSECOLS", "CHOOSEROWS", "TAKE", "DROP", "EXPAND", "WRAPROWS", "WRAPCOLS"])


class _Bad(Exception):
    """A formula Excel would refuse or compute wrongly; the message completes a sentence about its cell."""


# ---------------------------------------------------------------- what a written cell holds

class _Typed:
    """A cell's value and what kind of value it is, with how it was written (decimals, separators, unit)."""
    __slots__ = ("decimals", "grouped", "kind", "unit", "value")

    def __init__(self, value, kind: str, decimals: int = 0, grouped: bool = False, unit: str = "") -> None:
        self.value, self.kind, self.decimals, self.grouped, self.unit = value, kind, decimals, grouped, unit


def _meant_formula(text: str) -> bool:
    """A cell starting with = is a formula unless it plainly is not one: "=", "== Note ==", "=> Next"."""
    rest = text[1:].lstrip()
    return bool(rest) and rest[0] not in "=<>" and re.search(r"[A-Za-z0-9]", rest) is not None


def _typed(text: str, as_text: bool = False) -> _Typed:
    """The value `text` stands for, as make() stores it. As in Excel, a leading apostrophe keeps what follows it
    as text ("Stop automatically changing numbers to dates", support.microsoft.com), and so does `as_text`, a cell
    formatted as Text (@), for digits; so do digits a number would change: a leading zero, more than the 15 digits
    Excel keeps ("Excel specifications and limits"), or a leading + as an international phone number has (E.164)."""
    if text == "":
        return _Typed(None, "empty")
    if text.startswith("'") and len(text) > 1:
        return _Typed(text[1:], "digits" if text[1:].isdigit() else "text")
    if text.startswith("="):
        return _Typed(text, "formula") if _meant_formula(text) else _Typed(text, "text")
    if number := _NUMBER.fullmatch(text):
        sign, money, whole, decimals, after = number.groups()
        bare = whole.replace(",", "")
        plain = not (money or after or decimals or "," in whole)
        if plain and (as_text or (len(bare) > 1 and bare.startswith("0")) or len(bare) > 15
                      or (sign == "+" and len(bare) >= 7)):
            return _Typed(text, "digits")
        if not (money and after):
            amount = Decimal(sign + bare + ("." + decimals if decimals else ""))
            places = len(decimals or "")
            if after:
                return _Typed(float(amount / 100), "percent", places)
            value = float(amount) if decimals else int(amount)
            if money:
                # The full-width forms (￥, ＄) as their usual signs.
                return _Typed(value, "money", places, True, unicodedata.normalize("NFKC", money))
            return _Typed(value, "number", places, "," in whole)
    if date := _DATE.fullmatch(text):
        try:
            parts = [int(p) for p in date.groups() if p is not None]
            if len(parts) == 3:
                return _Typed(datetime.date(*parts), "date")
            return _Typed(datetime.datetime(*parts), "datetime")
        except ValueError:
            pass
    return _Typed(text, "text")


def _format(kind: str, decimals: int = 0, grouped: bool = False, unit: str = "", big: bool = False) -> str:
    """The number format that shows a value of this kind the way it was written."""
    tail = "." + "0" * decimals if decimals else ""
    if kind == "percent":
        return "0" + tail + "%"
    if kind == "money":
        return f'"{unit}"#,##0{tail}'
    if kind == "date":
        return "yyyy-mm-dd"
    if kind == "datetime":
        return "yyyy-mm-dd hh:mm"
    if kind == "number" and (grouped or tail or big):
        return ("#,##0" if grouped else "0") + tail
    if kind == "digits":
        return "@"
    return "General"


def _shown(typed: _Typed) -> str:
    """Roughly what Excel shows for the value, to size its column."""
    value, d = typed.value, typed.decimals
    if typed.kind == "percent":
        return f"{value * 100:.{d}f}%"
    if typed.kind == "money":
        return f"{typed.unit}{value:,.{d}f}"
    if typed.kind == "number":
        return f"{value:,.{d}f}" if typed.grouped else f"{value:.{d}f}"
    if typed.kind in ("date", "datetime"):
        return "2026-01-01" + (" 00:00" if typed.kind == "datetime" else "")
    return str(value)


def _width(text: str) -> int:
    """Display width: East Asian characters take two columns."""
    return max(text_width(line) for line in text.split("\n"))


# ---------------------------------------------------------------- formulas

def _formula(text: str, sheet: str, column: int, row: int, sheets: dict[str, str], names: set[str],
             before: str | None = None) -> str:
    """The formula as the file should hold it, after checking it: brackets and quotes closed, every function one
    Excel has (newer ones given their _xlfn. prefix), every reference inside a sheet the workbook has and not its
    own cell. `sheets` maps each sheet name the model may use, lowercased, to the sheet's name in the workbook;
    a reference to a renamed sheet is rewritten to the new name. What a formula already there held (`before`) is Excel's
    own, a program's added function or another workbook's cells among it, and stands."""
    try:
        tokens = Tokenizer(text)
    except (TokenizerError, IndexError):
        raise _Bad(f"the formula {text} has a quote or bracket that is not closed or not opened") from None
    depth = 0
    for token in tokens.items:
        depth += (token.subtype == "OPEN") - (token.subtype == "CLOSE")
        if depth < 0:
            break
    if depth:
        raise _Bad(f"the formula {text} has brackets that do not pair up")
    held = {token.value for token in Tokenizer(before).items} if before else set()
    for token in tokens.items:
        if token.value in held:
            continue
        if token.type == "FUNC" and token.subtype == "OPEN" and token.value != "(":
            name = token.value[:-1].upper()
            bare = name.removeprefix("_XLFN.").removeprefix("_XLWS.")
            if bare in _SPILL:
                raise _Bad(f"the formula uses {bare}, whose result fills several cells and cannot be kept in this "
                           "file: write the values themselves, or use INDEX and MATCH")
            if bare in _XLFN:
                token.value = "_xlfn." + bare + "("
            elif name in FORMULAE:
                token.value = name + "("
            else:
                raise _Bad(f"the formula uses the function {token.value[:-1]}, which Excel does not have")
        elif token.type == "OPERAND" and token.subtype == "ERROR":
            raise _Bad(f"the formula holds the error value {token.value}")
        elif token.type == "OPERAND" and token.subtype == "RANGE":
            where, _, ref = token.value.rpartition("!")
            target = sheet
            if where:
                said = where[1:-1].replace("''", "'") if where.startswith("'") and where.endswith("'") else where
                if said.lower() not in sheets:
                    raise _Bad(f"the formula refers to the sheet {said}, which the workbook does not have (its sheets: "
                               + ", ".join(dict.fromkeys(sheets.values())) + ")")
                target = sheets[said.lower()]
            span = bounds(ref)
            if span is None:
                if not where and ref.partition("[")[0].lower() in names:
                    continue
                raise _Bad(f"the formula uses {token.value}, which is neither a cell reference nor a name in the "
                           "workbook: write a reference such as B2:B9, or put text in double quotes")
            c1, r1, c2, r2 = span
            if max(c1, c2) > LAST_COLUMN or max(r1, r2) > LAST_ROW or min(r1, r2) < 1:
                raise _Bad(f"the formula refers to {ref}, which lies beyond the last row or column of a sheet")
            if target == sheet and min(c1, c2) <= column <= max(c1, c2) and min(r1, r2) <= row <= max(r1, r2):
                raise _Bad(f"the formula refers to its own cell {get_column_letter(column)}{row}, a circular "
                           "reference: leave the cell out of the range")
            # Excel's own spelling: the sheet's name as the workbook has it, the reference in capitals.
            if where and target != said:
                where = quote_sheetname(target)
            token.value = (where + "!" if where else "") + ref.upper()
    return tokens.render()


# ---------------------------------------------------------------- reading the model's text

def _clean(cell: str) -> tuple[str, bool]:
    """A cell's text without its Markdown marks, and whether the whole cell was bold."""
    text = cell.strip().replace("\\|", "|")
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    if text.startswith("="):
        return text, False
    bold = len(text) > 4 and text[:2] == text[-2:] in ("**", "__")
    if bold:
        text = text[2:-2].strip()
    if len(text) > 2 and text[0] == text[-1] == "`":
        text = text[1:-1]
    return re.sub(r"\*\*(.+?)\*\*", r"\1", text), bold


def _split(line: str, sep: str) -> list[str]:
    """A CSV or tab-separated line's fields. A field in double quotes loses them ("1,200" is 1,200); a formula
    keeps its quotes and is split only at separators outside its brackets and strings, so the commas between
    its arguments stay in it whether or not the model quoted the whole formula."""
    fields, field, depth, quoted = [], "", 0, False
    for ch in line:
        if ch == sep and not quoted and depth <= 0:
            fields.append(field)
            field, depth = "", 0
            continue
        field += ch
        if ch == '"':
            quoted = not quoted
        elif not quoted and field.lstrip().startswith("="):
            depth += (ch == "(") - (ch == ")")
    fields.append(field)
    out = []
    for field in fields:
        field = field.strip()
        if len(field) > 1 and field[0] == field[-1] == '"':
            field = field[1:-1].replace('""', '"')
        out.append(field)
    return out


def _sheets(text: str) -> list[tuple[str | None, list[list[str]]]]:
    """The sheets the text describes: each one's name as written (None for none) and its rows of cell text."""
    sheets: list[tuple[str | None, list[list[str]]]] = [(None, [])]
    lines = text.replace("\r\n", "\n").split("\n")
    # A Markdown table may be written without the pipes at the ends of its rows; its rule line still shows it.
    piped = any("|" in line and _TABLE_RULE.fullmatch(line.strip()) for line in lines)
    for line in lines:
        bare = line.strip()
        if not bare or bare.startswith("```") or re.fullmatch(r"[-*_]{3,}", bare) or _TABLE_RULE.fullmatch(bare):
            continue
        if heading := _HEADING.fullmatch(bare):
            name = _clean(heading[1])[0]
            if sheets[-1][1]:
                sheets.append((name, []))
            else:
                # A heading straight after another names the sheet; the one before was the document's title.
                sheets[-1] = (name, [])
            continue
        if bare.startswith("|") or (piped and re.search(r"(?<!\\)\|", bare)):
            bare = bare[1:] if bare.startswith("|") else bare
            bare = bare[:-1] if bare.endswith("|") and not bare.endswith("\\|") else bare
            row = re.split(r"(?<!\\)\|", bare)
        elif "\t" in line:
            row = _split(line.strip("\r\n"), "\t")   # not stripped further: an empty first cell is a cell
        else:
            row = _split(bare, ",")
        sheets[-1][1].append(row)
    if not sheets[-1][1] and len(sheets) > 1:
        sheets.pop()
    return sheets


def _sheet_names(said: list[str | None]) -> list[str]:
    """Names Excel accepts: at most 31 characters, none of []:*?/\\, no apostrophe at either end, none repeated."""
    names: list[str] = []
    for n, name in enumerate(said, 1):
        name = re.sub(r"\s+", " ", re.sub(r"[\[\]:*?/\\]", " ", name or "")).strip(" '")[:31].strip(" '")
        name = name or f"Sheet{n}"
        if name.lower() == "history":
            name += " 1"
        base, count = name, 2
        while name.lower() in (taken.lower() for taken in names):
            suffix = f" ({count})"
            name, count = base[:31 - len(suffix)] + suffix, count + 1
        names.append(name)
    return names


# ---------------------------------------------------------------- making a workbook

def _worked(book: Workbook) -> dict[int, dict[tuple[int, int], object]]:
    """The results of the workbook's formulas (formulas.py), by each sheet's number and each cell's row and column."""
    sheets = {ws.title.lower(): (n, ws) for n, ws in enumerate(book.worksheets)}

    def cells(name: str):
        return (cell for line in sheets[name][1].iter_rows() for cell in line if cell.value is not None)

    def load(name: str) -> dict[tuple[int, int], object]:
        return {(cell.row, cell.column): formulas.Formula(cell.value) if cell.data_type == "f" else
                to_excel(cell.value) if isinstance(cell.value, datetime.date) else cell.value for cell in cells(name)}

    places = [(name, cell.row, cell.column) for name in sheets for cell in cells(name) if cell.data_type == "f"]
    found: dict[int, dict[tuple[int, int], object]] = {}
    for (name, row, column), value in formulas.worked(formulas.Book(load), places).items():
        found.setdefault(sheets[name][0], {})[row, column] = value
    return found


# What follows a sheet's ignoredErrors in the schema's order (18.3.1.99).
_AFTER_IGNORED = ("smartTags", "drawing", "legacyDrawing", "legacyDrawingHF", "drawingHF", "picture", "oleObjects",
                  "controls", "webPublishItems", "tableParts", "extLst")


def _finished(data: bytes, digits: dict[int, list[str]], results: dict[int, dict[tuple[int, int], object]]) -> bytes:
    """The workbook with what openpyxl does not write: its formulas' `results`, for readers that do not calculate, and
    Excel's "number stored as text" mark turned off on the cells whose `digits` are a name."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as source, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for item in source.infolist():
            part = source.read(item.filename)
            sheet = re.fullmatch(r"xl/worksheets/sheet(\d+)\.xml", item.filename)
            n = int(sheet[1]) - 1 if sheet else None
            if digits.get(n) or n in results:
                root = etree.fromstring(part, _PARSER)
                cells = {(row, column): node for line in _rows(root) for row, column, node in line} if n in results else {}
                for place, value in results.get(n, {}).items():
                    _set_result(cells[place], value)
                if digits.get(n):
                    ns = f"{{{etree.QName(root).namespace}}}"
                    mark = etree.Element(f"{ns}ignoredErrors")
                    etree.SubElement(mark, f"{ns}ignoredError", sqref=" ".join(digits[n]), numberStoredAsText="1")
                    after = next((node for node in root if _local(node) in _AFTER_IGNORED), None)
                    root.append(mark) if after is None else after.addprevious(mark)
                part = _xml(root)
            target.writestr(item, part)
    return out.getvalue()


def _runs(cells: set[tuple[int, int]]) -> list[str]:
    """Cells as ranges, one per unbroken run down a column: {(3, 2), (3, 3)} gives ["C2:C3"]."""
    ranges = []
    for column in sorted({c for c, _ in cells}):
        letter = get_column_letter(column)
        rows = sorted(r for c, r in cells if c == column)
        start = rows[0]
        for prev, row in zip(rows, [*rows[1:], 0]):
            if row != prev + 1:
                ranges.append(f"{letter}{start}" if start == prev else f"{letter}{start}:{letter}{prev}")
                start = row
    return ranges


def _shape_of(formula: str, sheet: str, written: dict[tuple[str, int, int], str]) -> str | None:
    """The number format of the first formatted cell a checked formula refers to, in the order it names them."""
    for token in Tokenizer(formula).items:
        if token.type == "OPERAND" and token.subtype == "RANGE":
            where, _, ref = token.value.rpartition("!")
            if span := bounds(ref):
                said = (where[1:-1].replace("''", "'") if where.startswith("'") else where) or sheet
                c1, r1, c2, r2 = span
                for (name, c, r), shape in written.items():
                    if name == said and c1 <= c <= c2 and r1 <= r <= r2 and shape != "@":
                        return shape
    return None


def _sums_above(formula: str, column: int, row: int) -> bool:
    """Whether a formula in the cell at `column` and `row` (both from 1) works on a range of at least two cells
    above it in its own column, as a total, an average or a count of the column does."""
    try:
        tokens = Tokenizer(formula).items
    except (TokenizerError, IndexError):
        return False
    for token in tokens:
        if token.type == "OPERAND" and token.subtype == "RANGE" and "!" not in token.value:
            span = bounds(token.value)
            if span and span[0] == span[2] == column and span[3] < row and span[3] - span[1] >= 1:
                return True
    return False


def _totals(body: list[list[tuple[_Typed, bool]]]) -> set[int]:
    """The body rows that are totals, from how the table is written and never from its words: a row holding a
    formula over the column above it, or a row the model wrote in bold (every cell it filled bold, in a table where
    not every row is) that holds a number."""
    def bold(row) -> bool:
        return all(b for t, b in row if t.kind != "empty")

    marked = {r for r, row in enumerate(body) if bold(row)}
    return {r for r, row in enumerate(body)
            if any(t.kind == "formula" and _sums_above(t.value, c + 1, r + 2) for c, (t, _) in enumerate(row))
            or (r in marked and len(marked) < len(body)
                and any(t.kind in ("number", "percent", "money", "formula") for t, _ in row))}


def _sum_totals(body: list[list[tuple[_Typed, bool]]], totals: set[int]) -> None:
    """A total the model added up itself becomes a SUM of the cells above it, when it is exactly their sum."""
    for r in sorted(totals):
        start = max((t for t in totals if t < r), default=-1) + 1
        for c, (typed, bold) in enumerate(body[r]):
            above = [body[i][c][0] for i in range(start, r)]
            if (typed.kind in ("number", "money", "percent") and len(above) >= 2
                    and all(t.kind in (typed.kind, "empty") for t in above)
                    and sum(1 for t in above if t.kind == typed.kind) >= 2
                    and abs(sum(t.value for t in above if t.kind == typed.kind) - typed.value) < 1e-6):
                letter = get_column_letter(c + 1)
                body[r][c] = (_Typed(f"=SUM({letter}{start + 2}:{letter}{r + 1})", "formula"), bold)


def _formats(body: list[list[tuple[_Typed, bool]]], header: list[str], width: int) -> list[dict[str, str]]:
    """Each column's format by kind, from the values written in it; formulas take the format of the column's
    values."""
    formats: list[dict[str, str]] = []
    for c in range(width):
        typed = [row[c][0] for row in body]
        kinds = Counter(t.kind for t in typed if t.kind in ("number", "percent", "money", "date", "datetime"))
        column: dict[str, str] = {}
        for kind in kinds:
            same = [t for t in typed if t.kind == kind]
            units = Counter(t.unit for t in same)
            column[kind] = _format(kind, min(max(t.decimals for t in same), 4), any(t.grouped for t in same),
                                   units.most_common(1)[0][0], any(abs(t.value) >= 1e11 for t in same
                                                                    if kind == "number"))
        if kinds:
            column["formula"] = column[kinds.most_common(1)[0][0]]
        elif c < len(header) and _PERCENT_HEADER.search(header[c]):
            column["formula"] = "0.0%"
        formats.append(column)
    return formats


def _put(ws, cell, typed: _Typed, row: list[tuple[_Typed, bool]], body: list[list[tuple[_Typed, bool]]],
         column: dict[str, str], sheets: dict[str, str], problems: list[str],
         written: dict[tuple[str, int, int], str]) -> int | None:
    """One value into its cell, with its number format and alignment; returns the width it shows at, or None when
    its formula is refused (the reason is added to `problems`)."""
    c, r = cell.column, cell.row
    numeric = typed.kind in ("number", "percent", "money", "date", "datetime")
    if typed.kind == "formula":
        try:
            cell.value = _formula(typed.value, ws.title, c, r, sheets, set())
        except _Bad as bad:
            problems.append(f"{ws.title}!{cell.coordinate}: {bad}")
            return None
        label = row[0][0]
        shape = column.get("formula") or (
            "0.0%" if label.kind == "text" and _PERCENT_HEADER.search(label.value) else None) or _shape_of(
            cell.value, ws.title, written)
        if shape:
            cell.number_format = shape
            numeric = True
        elif typed.value.upper().startswith(_DATE_FUNCTIONS):
            cell.number_format = "yyyy-mm-dd"
        shown = max((_width(_shown(t)) for t, _ in (line[c - 1] for line in body)
                     if t.kind in ("number", "percent", "money")), default=8) + 2
    else:
        cell.value = typed.value
        if typed.kind in ("text", "digits"):
            cell.data_type = "s"
        cell.number_format = column.get(typed.kind) or _format(typed.kind)
        shown = _width(_shown(typed))
    if cell.number_format != "General":
        written[ws.title, c, r] = cell.number_format
    if numeric:
        cell.alignment = Alignment(horizontal="right", vertical="center")
    else:
        wrap = shown > _WRAP or "\n" in str(typed.value)
        cell.alignment = Alignment(vertical="center", wrap_text=wrap or None)
    return shown


def _page(ws, body: list, totals: set[int], width: int, widths: list[int]) -> None:
    """The sheet's frozen header, its filter over the rows above the last total, and its printed page."""
    if body:
        ws.freeze_panes = "A2"
        last = max((r for r in range(len(body)) if r not in totals), default=None)
        if last is not None:
            ws.auto_filter.ref = f"A1:{get_column_letter(width)}{last + 2}"
    ws.print_title_rows = "1:1"
    ws.page_setup.paperSize = design.PAPERS[design.regional_paper()][2]
    ws.page_setup.orientation = "landscape" if sum(min(max(w + 2, 8), _WIDEST) for w in widths) > 100 else "portrait"
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True


def _fill(ws, rows: list[list[str]], sheets: dict[str, str], problems: list[str],
          written: dict[tuple[str, int, int], str], face: str) -> list[str]:
    """Writes one table into the sheet in the typeface `face`, styled; returns the ranges of cells whose digits are
    a name. `written` collects every number format given, so a formula in a column without values can take the
    format of what it refers to."""
    header = [_clean(cell)[0] for cell in rows[0]]
    body = [[(_typed(text), bold) for text, bold in (_clean(cell) for cell in row)] for row in rows[1:]]
    totals = _totals(body)
    width = max(len(header), *(len(row) for row in body)) if body else len(header)
    for row in body:
        row += [(_Typed(None, "empty"), False)] * (width - len(row))
    _sum_totals(body, totals)
    formats = _formats(body, header, width)

    font, strong = Font(name=face, size=11), Font(name=face, size=11, bold=True)
    widths = [0] * width
    for c, text in enumerate(header, 1):
        cell = ws.cell(1, c, text or None)
        if text:
            cell.data_type = "s"
        cell.font, cell.fill, cell.border = strong, _HEADER_FILL, Border(_GRID, _GRID, _GRID, _RULE)
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        widths[c - 1] = _width(text) + 3   # room for the filter's arrow
    digits: set[tuple[int, int]] = set()
    for r, row in enumerate(body, 2):
        total = r - 2 in totals
        for c, (typed, bold) in enumerate(row, 1):
            cell = ws.cell(r, c)
            cell.font = strong if (bold or total) else font
            cell.border = Border(_GRID, _GRID, _RULE if total else _GRID, _GRID)
            if total:
                cell.fill = _TOTAL_FILL
            if typed.kind == "empty":
                continue
            shown = _put(ws, cell, typed, row, body, formats[c - 1], sheets, problems, written)
            if shown is None:
                continue
            if typed.kind == "digits":
                digits.add((c, r))
            widths[c - 1] = max(widths[c - 1], min(shown, _WRAP) if typed.kind == "text" else shown)
    for c, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(c)].width = min(max(w + 2, 8), _WIDEST)
    _page(ws, body, totals, width, widths)
    return _runs(digits)


def make(text: str) -> bytes:
    """The workbook the text describes: one table per sheet, "# name" lines naming the sheets."""
    said = _sheets(text)
    if not any(rows for _, rows in said):
        raise ValueError("the text has no table rows: write each sheet as Markdown table rows or CSV lines, the "
                         "first row the headers, and a \"# name\" line before each sheet to name it")
    titles = _sheet_names([name for name, _ in said])
    sheets: dict[str, str] = {}
    for (name, _), title in zip(said, titles):
        sheets.setdefault(title.lower(), title)
        if name:
            sheets.setdefault(name.strip().lower(), title)
    book = Workbook()
    book.properties.creator = "Mibo"
    east = design.language("", text).east
    face = design.EAST_FACES[east].sheet if east else design.SHEET_FONT
    problems: list[str] = []
    written: dict[tuple[str, int, int], str] = {}
    digits: dict[int, list[str]] = {}
    for n, ((_, rows), title) in enumerate(zip(said, titles)):
        ws = book.active if n == 0 else book.create_sheet()
        ws.title = title
        if rows:
            digits[n] = _fill(ws, rows, sheets, problems, written, face)
    if problems:
        raise ValueError("the workbook was not written, because of these cells: " + "; ".join(problems[:8])
                         + (f"; and {len(problems) - 8} more" if len(problems) > 8 else "")
                         + ". Correct them and write the whole text again.")
    # Excel works every formula out itself when it opens the file, those left out here among them.
    book.calculation.fullCalcOnLoad = True
    out = io.BytesIO()
    book.save(out)
    return _finished(out.getvalue(), digits, _worked(book))


# ---------------------------------------------------------------- reading a workbook

# The built-in formats East Asian Excels show days in, which openpyxl takes for General (18.8.30), and with them the ones
# shown in the computer's own form.
_EAST_DAYS = frozenset([*range(27, 37), *range(50, 59)])
OWN_DAYS = _EAST_DAYS | {14, 22}
_PARSER = etree.XMLParser(huge_tree=True, resolve_entities=False)
_KEEP_SPACES = "{http://www.w3.org/XML/1998/namespace}space"


def _local(node) -> str:
    return node.tag.rpartition("}")[2] if isinstance(node.tag, str) else ""


def _child(node, name: str):
    return next((child for child in node if _local(child) == name), None)


def _xml(root) -> bytes:
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def _texts(item) -> list:
    """The elements that hold a stored text's words, without the reading Japanese Excel keeps beside its characters (rPh)."""
    return [t for part in item if _local(part) != "rPh" for t in part.iter() if _local(t) == "t"]


def _words(item) -> str:
    return unescape("".join(t.text or "" for t in _texts(item)))


class _Parts(NamedTuple):
    """Where a package keeps its workbook: the main part, its worksheets by their relationship's id, and the parts that are
    one of a kind by that kind."""
    main: str
    worksheets: dict[str, str]
    one: dict[str, str]

    @classmethod
    def of(cls, z: zipfile.ZipFile) -> _Parts:
        main = main_part(z) or "xl/workbook.xml"
        found, names = related(z, main), set(z.namelist())
        # Where a package does not say, the names Excel gives them.
        usual = {kind: f"xl/{kind}.xml" for kind in ("sharedStrings", "styles") if f"xl/{kind}.xml" in names}
        return cls(main, {ident: place for kind, ident, place in found if kind == "worksheet"},
                   usual | {kind: place for kind, _, place in found})


def _sheets_of(z: zipfile.ZipFile, parts: _Parts) -> tuple[list[tuple[str | None, bool, str]], datetime.datetime]:
    """Each sheet's name, whether it is hidden and its part, in the workbook's order, and the day its dates count from."""
    named, epoch, names = [], WINDOWS_EPOCH, z.namelist()
    if parts.main in names:
        for node in ElementTree.fromstring(z.read(parts.main)).iter():
            if _local(node) == "workbookPr" and node.get("date1904") in ("1", "true"):
                epoch = MAC_EPOCH
            elif _local(node) == "sheet" and (part := parts.worksheets.get(
                    next((v for k, v in node.items() if k.endswith("}id")), ""))):
                named.append((node.get("name"), node.get("state", "visible") != "visible", part))
    if not named:
        # A package that does not say: by the parts' numbers.
        found = [n for n in names if re.match(r"xl/worksheets/sheet\d+\.xml$", n)]
        named = [(None, False, n) for n in sorted(found, key=lambda n: int(re.findall(r"\d+", n)[0]))]
    return named, epoch


def _styles(z: zipfile.ZipFile, parts: _Parts) -> list[tuple[str | None, str]]:
    """What a cell of each style shows its number by: the format's code (None for one of _EAST_DAYS), and what that makes
    of the number: "date" (a day, a time of day or both), "span" (hours past 24), "percent" or "" for a plain number."""
    if "styles" not in parts.one:
        return []
    root = ElementTree.fromstring(z.read(parts.one["styles"]))
    own = {node.get("numFmtId"): node.get("formatCode", "") for node in root.iter() if _local(node) == "numFmt"}
    styles: list[tuple[str | None, str]] = []
    for style in (xf for node in root if _local(node) == "cellXfs" for xf in node):
        ident = style.get("numFmtId", "0")
        code = own.get(ident) or BUILTIN_FORMATS.get(int(ident))
        if code is None:
            styles.append((None, "date") if int(ident) in _EAST_DAYS else ("General", ""))
            continue
        styles.append((code, "span" if is_timedelta_format(code) else "date" if is_date_format(code) else
                       "percent" if code.split(";")[0].rstrip().endswith("%") else ""))
    return styles


def _shown_as(text: str, kind: str, epoch: datetime.datetime) -> str:
    """A stored number as its cell shows it (`_styles`); as stored where that gives no date."""
    if not kind:
        return text
    try:
        if kind == "percent":
            return f"{float(text) * 100:.10g}%"
        return plain(from_excel(float(text), epoch, timedelta=kind == "span"))
    except (OverflowError, ValueError):
        return text


def _rows(root):
    """A sheet's rows as lists of (row, column, element); a file may leave the places unsaid (18.3.1.4, 18.3.1.73)."""
    row = 0
    for line in (line for data in root if _local(data) == "sheetData" for line in data if _local(line) == "row"):
        row, column, cells = int(line.get("r") or row + 1), 0, []
        for cell in line:
            if _local(cell) == "c":
                said = re.match(r"[A-Za-z]+", cell.get("r") or "")
                column = column_index_from_string(said[0].upper()) if said else column + 1
                cells.append((row, column, cell))
        yield cells


def lines(z: zipfile.ZipFile, results: bool = True) -> list[str]:
    """The workbook as read_file gives it: each sheet under its name, a line a row, each filled cell as B3=value, a formula
    in brackets after its value. Without `results` a formula stands alone, so that two versions of a workbook compare by
    what is written in them."""
    parts = _Parts.of(z)
    shared = [_words(si) for si in ElementTree.fromstring(z.read(parts.one["sharedStrings"])) if _local(si) == "si"] \
        if "sharedStrings" in parts.one else []
    styles = _styles(z, parts)
    sheets, epoch = _sheets_of(z, parts)

    def cell(row: int, column: int, c, first: dict[str, Translator]) -> str:
        place, kind, style = f"{get_column_letter(column)}{row}", c.get("t", "n"), int(c.get("s", 0))
        inside = {_local(node): node for node in c}
        stored = inside["v"].text if "v" in inside else None
        if kind == "s" and stored is not None:
            stored = shared[int(stored)] if int(stored) < len(shared) else stored
        elif kind == "b" and stored is not None:
            stored = "TRUE" if stored == "1" else "FALSE"
        elif kind == "n" and stored is not None:
            stored = _shown_as(stored, styles[style][1] if style < len(styles) else "", epoch)
        shown = _words(inside["is"]) if "is" in inside else stored or ""
        if "f" not in inside:
            return f"{place}={shown}" if shown else ""
        formula, group = inside["f"], inside["f"].get("si", "")
        text = f"={formula.text}" if formula.text else ""
        if not results:
            if text and group:
                first[group] = Translator(text, place)
            elif not text and group in first:
                text = first[group].translate_formula(place)
            return f"{place}={text or 'formula'}"
        text = text or "formula"
        return f"{place}={shown} ({text})" if shown or (kind == "str" and "v" in inside) else \
            f"{place}=({text}, {UNWORKED})"

    rows = []
    for n, (name, hidden, part) in enumerate(sheets, 1):
        rows.append(f"[sheet {n}{'' if name is None else f': {name}'}]" + (" (hidden)" if hidden else ""))
        # A formula filled down is written out once, in its first cell.
        first: dict[str, Translator] = {}
        rows += filter(None, ("\t".join(filter(None, (cell(*one, first) for one in line)))
                              for line in _rows(ElementTree.fromstring(z.read(part)))))
    return rows


# ---------------------------------------------------------------- changing a workbook

class _Spot(NamedTuple):
    """A cell's place: its sheet's name as the workbook has it, its row and its column."""
    sheet: str
    row: int
    column: int

    def __str__(self) -> str:
        return f"{self.sheet}!{self.ref}"

    @property
    def ref(self) -> str:
        return f"{get_column_letter(self.column)}{self.row}"

    @property
    def key(self) -> tuple[str, int, int]:
        """The place as formulas.py names it."""
        return self.sheet.lower(), self.row, self.column


class _Table(NamedTuple):
    """A table of the workbook: its part, that part's root and where it lies (18.5.1.2)."""
    part: str
    root: object
    at: formulas.Table

    @classmethod
    def of(cls, part: str, root, sheet: str) -> _Table:
        left, top, right, bottom = bounds(root.get("ref"))
        return cls(part, root, formulas.Table(
            formulas.Span(sheet.lower(), left, top, right, bottom),
            [unescape(column.get("name", "")) for column in _child(root, "tableColumns")],
            int(root.get("headerRowCount", 1)), int(root.get("totalsRowCount", 0))))

    @property
    def name(self) -> str:
        return (self.root.get("displayName") or self.root.get("name") or "").lower()

    def headed(self, spot: _Spot) -> bool:
        """Whether `spot` is one of its header cells, whose words are its columns' names."""
        return bool(self.at.heads) and spot.key[0] == self.at.place.sheet and spot.row == self.at.place.top \
            and self.at.place.holds(spot.row, spot.column)


class _Package:
    """A workbook's parts for an edit that leaves the rest of the file as it is: each part read when it is asked for, and
    only those in `changed` written again."""

    def __init__(self, data: bytes) -> None:
        self.data, self.z = data, zipfile.ZipFile(io.BytesIO(data))
        self.parts = _Parts.of(self.z)
        sheets, self.epoch = _sheets_of(self.z, self.parts)
        self.sheets = {name or place: place for name, _, place in sheets}
        self.styles = _styles(self.z, self.parts)
        self.changed: set[str] = set()
        self.gone: set[str] = set()
        self._roots: dict[str, object] = {}
        self._cells: dict[str, dict[tuple[int, int], object]] = {}
        self._first: dict[str, dict[str, Translator]] = {}
        self._arrays: dict[str, list[formulas.Span]] = {}
        shared = self.parts.one.get("sharedStrings")
        self.shared = [si for si in self.root(shared) if _local(si) == "si"] if shared else []
        self.tables = [_Table.of(part, self.root(part), sheet) for sheet, place in self.sheets.items()
                       for kind, _, part in related(self.z, place) if kind == "table"]

    def root(self, part: str):
        if part not in self._roots:
            self._roots[part] = etree.fromstring(self.z.read(part), _PARSER)
        return self._roots[part]

    def cells(self, sheet: str) -> dict[tuple[int, int], object]:
        if sheet not in self._cells:
            self._cells[sheet] = {(row, column): node for line in _rows(self.root(self.sheets[sheet]))
                                  for row, column, node in line}
        return self._cells[sheet]

    def spots(self):
        for sheet in self.sheets:
            for row, column in self.cells(sheet):
                yield _Spot(sheet, row, column)

    def node(self, spot: _Spot):
        return self.cells(spot.sheet)[spot.row, spot.column]

    def formula(self, spot: _Spot) -> str | None:
        """The formula in a cell; one filled down, which the file writes once, as it stands there."""
        held = _child(self.node(spot), "f")
        if held is None:
            return None
        if held.text or held.get("t") != "shared":
            return f"={held.text or ''}"
        if spot.sheet not in self._first:
            self._first[spot.sheet] = {
                f.get("si", ""): Translator(f"={f.text}", _Spot(spot.sheet, *at).ref)
                for at, node in self.cells(spot.sheet).items()
                if (f := _child(node, "f")) is not None and f.get("t") == "shared" and f.text}
        first = self._first[spot.sheet].get(held.get("si", ""))
        return first.translate_formula(spot.ref) if first else "="

    def stored(self, node):
        """The value a cell's element keeps, a day as its number; None for an empty cell."""
        if (inline := _child(node, "is")) is not None:
            return _words(inline)
        value, kind = _child(node, "v"), node.get("t", "n")
        if value is None or (value.text is None and kind != "str"):
            return None
        text = value.text or ""
        if kind == "s":
            return _words(self.shared[int(text)]) if int(text) < len(self.shared) else None
        if kind == "b":
            return text == "1"
        if kind == "e":
            return formulas.Error(text)
        if kind != "n":
            return unescape(text)
        return int(text) if re.fullmatch(r"-?\d+", text) else float(text)

    def style(self, node) -> tuple[str | None, str]:
        index = int(node.get("s", 0))
        return self.styles[index] if index < len(self.styles) else ("General", "")

    def value(self, spot: _Spot):
        """What a cell holds as `_sought` compares it: its formula, its text, its number, or the day its number shows."""
        if (formula := self.formula(spot)) is not None:
            return formula
        node = self.node(spot)
        value, kind = self.stored(node), self.style(node)[1]
        if kind in ("date", "span") and isinstance(value, (int, float)) and not isinstance(value, bool):
            try:
                return from_excel(value, self.epoch, timedelta=kind == "span")
            except (OverflowError, ValueError):
                return value
        return value

    def named(self) -> dict[str, str]:
        """The workbook's names, in small letters, and what each stands for; "" for one that two sheets have of their own."""
        found: dict[str, str] = {}
        for node in self.root(self.parts.main).iter():
            if _local(node) == "definedName":
                name = node.get("name", "").lower()
                found[name] = "" if name in found else node.text or ""
        return found

    def array(self, spot: _Spot) -> formulas.Span | None:
        """The cells one formula fills together, when `spot` is among them."""
        if spot.sheet not in self._arrays:
            self._arrays[spot.sheet] = [
                formulas.Span(spot.key[0], *bounds(f.get("ref"))) for node in self.cells(spot.sheet).values()
                if (f := _child(node, "f")) is not None and f.get("t") in ("array", "dataTable") and ":" in f.get("ref", "")]
        return next((array for array in self._arrays[spot.sheet] if array.holds(spot.row, spot.column)), None)

    def made(self, spot: _Spot) -> None:
        """An empty cell given its element, in its place and in the style of the cell over it, which says how its column's
        values show."""
        root = self.root(self.sheets[spot.sheet])
        ns, data = f"{{{etree.QName(root).namespace}}}", _child(root, "sheetData")
        # A file may leave a row's or a cell's place unsaid: told by those before it, which one put in would move.
        rows = [line for line in data if _local(line) == "row"]
        for line, cells in zip(rows, _rows(root)):
            if cells:
                line.set("r", str(cells[0][0]))
            for row, column, node in cells:
                node.set("r", _Spot(spot.sheet, row, column).ref)
        line = next((line for line in rows if int(line.get("r") or 0) == spot.row), None)
        if line is None:
            line = etree.Element(f"{ns}row", r=str(spot.row))
            after = [other for other in rows if int(other.get("r") or 0) < spot.row]
            data.insert(data.index(after[-1]) + 1 if after else 0, line)
        cell = etree.Element(f"{ns}c", r=spot.ref)
        over = self.cells(spot.sheet).get((spot.row - 1, spot.column))
        if over is not None and spot.row > 2 and over.get("s"):
            cell.set("s", over.get("s"))
        before = [other for other in line if _local(other) == "c" and column_index_from_string(
            re.match(r"[A-Za-z]+", other.get("r"))[0].upper()) < spot.column]
        line.insert(line.index(before[-1]) + 1 if before else 0, cell)
        line.attrib.pop("spans", None)
        extent = _child(root, "dimension")
        if extent is not None and (held := bounds(extent.get("ref") or "")):
            left, top, right, bottom = min(held[0], spot.column), min(held[1], spot.row), max(held[2], spot.column), max(held[3], spot.row)
            extent.set("ref", f"{_Spot('', top, left).ref}:{_Spot('', bottom, right).ref}")
        self._cells.pop(spot.sheet, None)

    def alone(self, spot: _Spot) -> None:
        """The cell's formula parted from those filled down from it, each of which then says its own."""
        held = _child(self.node(spot), "f")
        if held is None or held.get("t") != "shared" or not held.text:
            return
        for at, node in self.cells(spot.sheet).items():
            other = _child(node, "f")
            if other is not None and other is not held and other.get("t") == "shared" and other.get("si") == held.get("si"):
                other.text = self.formula(_Spot(spot.sheet, *at))[1:]
                for name in ("t", "si", "ref"):
                    other.attrib.pop(name, None)

    def restyled(self, node, code: str) -> None:
        """The cell in the style it has but for the number format `code`."""
        if "styles" not in self.parts.one:
            return
        root = self.root(self.parts.one["styles"])
        ns, styles, formats = etree.QName(root).namespace, _child(root, "cellXfs"), _child(root, "numFmts")
        ident = next((n for n, known in BUILTIN_FORMATS.items() if known == code), None)
        if ident is None:
            if formats is None:
                formats = etree.Element(f"{{{ns}}}numFmts")
                root.insert(0, formats)
            ident = next((int(one.get("numFmtId")) for one in formats if one.get("formatCode") == code), None)
        if ident is None:
            ident = max([163, *(int(one.get("numFmtId")) for one in formats)]) + 1
            etree.SubElement(formats, f"{{{ns}}}numFmt", numFmtId=str(ident), formatCode=code)
            formats.set("count", str(len(formats)))
        style = copy.deepcopy(styles[int(node.get("s", 0))])
        style.set("numFmtId", str(ident))
        style.set("applyNumberFormat", "1")
        styles.append(style)
        styles.set("count", str(len(styles)))
        self.styles.append((code, ""))
        node.set("s", str(len(styles) - 1))
        self.changed.add(self.parts.one["styles"])

    def saved(self) -> bytes:
        return patched(self.data, {part: _xml(self._roots[part]) for part in self.changed}, self.gone)


def _sought(old: str, epoch: datetime.datetime):
    """How often `old` is in a cell's value, and whether it is the whole cell, as a function of the value. Text and
    formulas match in part; numbers, dates, times and true/false only as a whole, written as make() would read them, as
    stored or as `lines` shows them."""
    said, bare = _typed(old), old.strip()
    # A very large or small number is stored with a power of ten.
    number = said.value if said.kind in ("number", "percent", "money") else float(bare) if re.fullmatch(
        r"-?\d+(\.\d+)?E[-+]?\d+", bare, re.IGNORECASE) else None
    serial = to_excel(said.value, epoch) if said.kind in ("date", "datetime") else said.value if said.kind == "number" else None

    def hits(value) -> tuple[int, bool]:
        if isinstance(value, str):
            return (1, True) if value == old else (value.count(old), False)
        if isinstance(value, bool):
            return int(str(value).upper() == old.upper()), True
        if isinstance(value, (int, float)):
            return int(number is not None and abs(number - value) < 1e-9 * max(1, abs(value))), True
        if isinstance(value, datetime.datetime):
            return int(serial is not None and abs(serial - to_excel(value, epoch)) < 1e-9), True
        return int(value is not None and bare == plain(value)), True
    return hits


def _swapped(item, old: str, new: str, every: bool) -> None:
    """`old` replaced in a stored text: the new words go into the first run they touch, and every run keeps its look."""
    for reading in [part for part in item if _local(part) in ("rPh", "phoneticPr")]:
        item.remove(reading)
    texts = _texts(item)
    for text in texts:
        text.text = unescape(text.text or "")
        text.set(_KEEP_SPACES, "preserve")
    starts = [found.start() for found in re.finditer(re.escape(old), "".join(text.text for text in texts))]
    for start in reversed(starts if every else starts[:1]):
        at, words = 0, new
        for text in texts:
            low, high, held = max(start - at, 0), min(start + len(old) - at, len(text.text)), text.text
            at += len(held)
            if low < high:
                text.text, words = held[:low] + words + held[high:], ""


def _emptied(node, *names: str) -> None:
    for child in [child for child in node if _local(child) in names]:
        node.remove(child)


def _set_result(node, value) -> None:
    """The result of a cell's formula, in the kinds a file keeps (18.18.11); None for one left to Excel."""
    _emptied(node, "v")
    node.attrib.pop("t", None)
    if value is None:
        return
    held = etree.Element(f"{{{etree.QName(node).namespace}}}v")
    held.text = str(int(value)) if isinstance(value, bool) else str(value)
    _child(node, "f").addnext(held)
    if isinstance(value, (bool, str)):
        node.set("t", "b" if isinstance(value, bool) else "e" if isinstance(value, formulas.Error) else "str")


def _text_item(node, words: str):
    """A text as a cell keeps one of its own."""
    ns = f"{{{etree.QName(node).namespace}}}"
    item = etree.Element(f"{ns}is")
    text = etree.SubElement(item, f"{ns}t")
    text.text = words
    text.set(_KEEP_SPACES, "preserve")
    return item


def _set_value(node, value) -> None:
    """A cell's new contents, its place and its style as they were: a Formula, a stored text with its runs, a text, a
    number, true or false, or None for nothing."""
    held = _child(node, "f")
    # An array's formula stays one, and fills the cells it did.
    kept = {name: said for name, said in held.items() if name in ("t", "ref", "aca")} if isinstance(
        value, formulas.Formula) and held is not None and held.get("t") == "array" else {}
    _emptied(node, "f", "v", "is")
    for name in ("t", "vm", *(() if kept else ("cm",))):
        node.attrib.pop(name, None)
    if value is None:
        return
    ns = f"{{{etree.QName(node).namespace}}}"
    if isinstance(value, formulas.Formula):
        made = etree.Element(f"{ns}f", kept)
        made.text = value[1:]
    elif isinstance(value, (bool, int, float)):
        made = etree.Element(f"{ns}v")
        made.text = str(int(value)) if isinstance(value, bool) else repr(value)
        if isinstance(value, bool):
            node.set("t", "b")
    else:
        made = _text_item(node, value) if isinstance(value, str) else value
        made.tag = f"{ns}is"
        node.set("t", "inlineStr")
    node.insert(0, made)


def _change(package: _Package, spot: _Spot, whole: bool, old: str, new: str, every: bool, sheets: dict[str, str],
            names: set[str]) -> None:
    """One matched cell changed: a whole match typed as make() types it, a part match within the text or formula."""
    node, before = package.node(spot), package.value(spot)
    code, formula = package.style(node)[0], _child(node, "f") is not None
    table = next((table for table in package.tables if table.headed(spot)), None)
    if not whole and not formula:
        inline, value = _child(node, "is"), _child(node, "v")
        item = copy.deepcopy(inline) if inline is not None else copy.deepcopy(package.shared[int(value.text)]) \
            if node.get("t") == "s" else _text_item(node, before)
        _swapped(item, old, new, every)
        if table:
            _renamed(package, table, spot, _words(item))
        _set_value(node, item)
        return
    if not whole:
        typed = _Typed(before.replace(old, new) if every else before.replace(old, new, 1), "formula")
    elif new.strip() and (table or (spot.row == 1 and isinstance(before, str) and not formula)):
        # The words of a table's header, and those in a first row, are names.
        typed = _Typed(new, "text")
    else:
        typed = _typed(new.strip(), code == "@")
    if (array := package.array(spot)) and typed.kind != "formula":
        raise _Bad(f"its formula fills {_named(array)} together, which Excel changes only as a whole: replace it with another "
                   "formula")
    package.alone(spot)
    value = typed.value
    if table:
        _renamed(package, table, spot, value or "")
    if typed.kind == "formula":
        value = formulas.Formula(_formula(value, spot.sheet, spot.column, spot.row, sheets, names,
                                          before if formula else None))
    elif isinstance(before, bool) and new.strip().upper() in ("TRUE", "FALSE"):
        value = new.strip().upper() == "TRUE"
    elif isinstance(before, (datetime.time, datetime.timedelta)) and (clock := _CLOCK.fullmatch(new.strip())):
        hours, minutes, seconds = (int(part or 0) for part in clock.groups())
        value = (hours * 3600 + minutes * 60 + seconds) / 86400
    elif isinstance(value, datetime.date):
        value = to_excel(value, package.epoch)
    if code in ("General", "@") and typed.kind not in ("text", "formula", "empty"):
        wanted = _format(typed.kind, typed.decimals, typed.grouped, typed.unit,
                         typed.kind == "number" and abs(typed.value) >= 1e11)
        if wanted != code:
            package.restyled(node, wanted)
    _set_value(node, value)


def _named(array: formulas.Span) -> str:
    return f"{_Spot('', array.top, array.left).ref}:{_Spot('', array.bottom, array.right).ref}"


# The elements that hold a formula: of a cell, a rule, a name and a table's column.
_FORMULAS = ("f", "formula", "formula1", "formula2", "definedName", "calculatedColumnFormula", "totalsRowFormula")


def _renamed(package: _Package, table: _Table, spot: _Spot, name: str) -> None:
    """A table's column named as its header cell is (18.5.1.3), and wherever a formula names it; Excel repairs a file where
    the two differ."""
    if not name.strip():
        raise _Bad("the cell heads a table's column, which needs a name")
    n = spot.column - table.at.place.left
    if twin := next((other for k, other in enumerate(table.at.columns) if k != n and other.lower() == name.lower()), None):
        raise _Bad(f"the table has another column named {twin}, and Excel keeps the names in a table apart")
    _child(table.root, "tableColumns")[n].set("name", name.replace("\n", "_x000a_"))
    package.changed.add(table.part)
    old, new = ("[" + re.sub(r"(['\[\]#])", r"'\1", words) + "]" for words in (table.at.columns[n], name))
    table.at.columns[n] = name
    said = f"{table.name}["
    for part in (*package.sheets.values(), package.parts.main, *(one.part for one in package.tables)):
        for node in package.root(part).iter():
            if _local(node) in _FORMULAS and said in (node.text or "").lower():
                tokens = Tokenizer(f"={node.text}")
                for token in tokens.items:
                    if token.type == "OPERAND" and token.value.lower().startswith(said):
                        token.value = re.sub(re.escape(old), lambda _: new, token.value, flags=re.IGNORECASE)
                node.text = tokens.render()[1:]
                package.changed.add(part)
    package._first.clear()


def _recounted(package: _Package, changed: set[tuple[str, int, int]], formula_before: set[tuple[str, int, int]]) -> None:
    """The stored results of the formulas that read the cells `changed` brought up to date: worked out here where that is
    certain, taken out where it is not, and all of them Excel's to work out again when it opens the file.
    `formula_before` are the changed cells that held a formula."""
    titles = {sheet.lower(): sheet for sheet in package.sheets}
    held: dict[tuple[str, int, int], tuple[str, list[tuple[str, int, int]]]] = {}
    # What one formula fills together is Excel's alone to work out.
    together: set[tuple[str, int, int]] = set()
    for spot in package.spots():
        if (f := _child(package.node(spot), "f")) is None:
            continue
        kind, formula, fills = f.get("t"), package.formula(spot), []
        if kind in ("array", "dataTable"):
            span = formulas.Span(spot.key[0], *(bounds(f.get("ref") or "") or (spot.column, spot.row) * 2))
            fills = [(spot.key[0], *at) for at in package.cells(spot.sheet) if span.holds(*at) and at != spot[1:]]
        if fills or kind == "dataTable":
            together.add(spot.key)
        if kind == "dataTable":
            # What-if results: from the values above and left of them, the formula at their corner and its inputs.
            corner = _Spot(spot.sheet, max(span.top - 1, 1), max(span.left - 1, 1))
            inputs = [f.get(name) for name in ("r1", "r2") if bounds(f.get(name) or "")]
            formula = f"=SUM({','.join([_named(span._replace(left=corner.column, top=corner.row)), *inputs])})"
        held[spot.key] = formula, fills
    stale: set[tuple[str, int, int]] = set()
    filled: set[tuple[str, int, int]] = set()

    def load(name: str) -> dict[tuple[int, int], object]:
        found = {}
        for at, node in package.cells(titles[name]).items():
            place, value = (name, *at), package.stored(node)
            if place in filled:
                found[at] = formulas.LEFT
            elif place in held and (place in stale or value is None):
                found[at] = formulas.Formula(held[place][0])
            elif value is not None:
                found[at] = value
        return found

    book = formulas.Book(load, package.named(), {table.name: table.at for table in package.tables})
    stale |= formulas.outdated(book, held, changed) | (changed & held.keys())
    if not stale and not formula_before:
        return
    filled |= {one for place in stale & together for one in (place, *held[place][1])}
    results = formulas.worked(book, sorted(stale - filled))
    for name, *at in stale | filled:
        node = package.cells(titles[name])[tuple(at)]
        if _child(node, "f") is None:
            _emptied(node, "v")
        else:
            _set_result(node, results.get((name, *at)))
        package.changed.add(package.sheets[titles[name]])
    _calculated(package, formula_before != changed & held.keys())


def worked_out(data: bytes) -> tuple[bytes, list[str]]:
    """The workbook with the results of the formulas that hold none, as openpyxl writes them all, and what is to be said of
    them: those that end in an error, and those that are Excel's alone to work out."""
    package = _Package(data)
    bare = [spot for spot in package.spots() if _child(package.node(spot), "f") is not None and package.stored(package.node(spot)) is None]
    if not bare:
        return data, []
    titles, waiting = {sheet.lower(): sheet for sheet in package.sheets}, {spot.key for spot in bare}

    def load(name: str) -> dict[tuple[int, int], object]:
        found = {}
        for at, node in package.cells(titles[name]).items():
            if (name, *at) in waiting:
                # What one formula fills together is Excel's alone to work out.
                found[at] = formulas.LEFT if _child(node, "f").get("t") in ("array", "dataTable") else formulas.Formula(
                    package.formula(_Spot(titles[name], *at)))
            elif (value := package.stored(node)) is not None:
                found[at] = value
        return found
    found = formulas.worked(formulas.Book(load, package.named(), {table.name: table.at for table in package.tables}), [spot.key for spot in bare])
    for spot in bare:
        _set_result(package.node(spot), found.get(spot.key))
        package.changed.add(package.sheets[spot.sheet])
    _calculated(package, False)
    wrong = [f"{spot} comes to {found[spot.key]}" for spot in bare if isinstance(found.get(spot.key), formulas.Error)]
    left = [str(spot) for spot in bare if found.get(spot.key) is None]
    return package.saved(), wrong[:8] + ([
        f"{len(left)} formulas have no result until Excel opens the file, {left[0]} for one: another program may show nothing there"] if left else [])


def _calculated(package: _Package, moved: bool) -> None:
    """Excel told to work the formulas out as it opens the file and, when a cell gained or lost its formula (`moved`), to
    make its list of them (calcChain) again."""
    main = package.root(package.parts.main)
    calculation = _child(main, "calcPr")
    if calculation is None:
        calculation = etree.Element(f"{{{etree.QName(main).namespace}}}calcPr")
        [node for node in main if _local(node) in ("sheets", "functionGroups", "externalReferences", "definedNames")][
            -1].addnext(calculation)
    calculation.set("fullCalcOnLoad", "1")
    package.changed.add(package.parts.main)
    chain = package.parts.one.get("calcChain")
    if not moved or not chain:
        return
    folder, _, name = package.parts.main.rpartition("/")
    package.gone.add(chain)
    for part in ("[Content_Types].xml", join(folder, "_rels", f"{name}.rels")):
        root = package.root(part)
        for one in [one for one in root if (one.get("PartName") or one.get("Target") or "").endswith(
                "/" + chain.rpartition("/")[2]) or one.get("Target") == chain.rpartition("/")[2]]:
            root.remove(one)
        package.changed.add(part)


def _forgotten(package: _Package, once: set[int]) -> None:
    """The shared texts no cell shows any more, among those the changed cells did (`once`), taken out of the file, as Excel
    does when it saves one."""
    if not once:
        return
    used = {int(value.text) for spot in package.spots() if (node := package.node(spot)).get("t") == "s"
            and (value := _child(node, "v")) is not None and value.text}
    for n in once - used:
        item = package.shared[n]
        for child in list(item):
            item.remove(child)
        etree.SubElement(item, f"{{{etree.QName(item).namespace}}}t")
        package.changed.add(package.parts.one["sharedStrings"])


# One cell as `lines` shows it, its sheet before it where two could be meant: B4=3200, Budget!B4=3200, 'My budget'!B6= for an
# empty one.
_PLACED = re.compile(r"(?:(?:'((?:[^']|'')+)'|([^'!\t\n=]+))!)?\$?([A-Za-z]{1,3})\$?([1-9]\d{0,6})=(.*)", re.DOTALL)


class _Twice(ValueError):
    """A place that names a cell on more than one sheet."""


def _placed(package: _Package, old: str, new: str) -> tuple[_Spot, str] | None:
    """The one cell `old` names by its place, as read_file shows it, and what `new` puts there; None where it names none.
    ValueError says which it may be."""
    named = _PLACED.fullmatch(old)
    if not named:
        return None
    quoted, plain_name, letters, row, held = named.groups()
    sheet, column = (quoted or "").replace("''", "'") or (plain_name or "").strip(), column_index_from_string(letters.upper())
    ref, shown = f"{letters.upper()}{row}", {}
    for line in lines(package.z):
        if at := re.fullmatch(r"\[sheet (\d+)(?:: (.*))?\](?: \(hidden\))?", line, re.DOTALL):
            title = list(package.sheets)[int(at[1]) - 1]
            shown[title] = ""
        elif cell := next((one for one in line.split("\t") if one.startswith(f"{ref}=")), ""):
            shown[title] = cell.partition("=")[2]
    if sheet and not (sheets := [title for title in shown if title.lower() == sheet.lower()]):
        raise ValueError(f"the workbook has no sheet named {sheet}; it has {', '.join(shown)}")
    def says(value: str) -> bool:
        # A formula's cell is shown with its result before it.
        both = re.fullmatch(r"(.*) \((=.*)\)", value, re.DOTALL)
        return held.strip() in (value, *(both.groups() if both else ()))
    fits = [title for title in (sheets if sheet else shown) if says(shown[title])]
    if len(fits) > 1:
        raise _Twice(f"{ref} is so on more than one sheet ({', '.join(fits)}): put the sheet's name before it, as in {fits[0]}!{ref}={held}")
    if not fits:
        said = {title: value for title, value in shown.items() if not sheet or title in sheets}
        raise ValueError(f"{ref} does not hold that: " + ", ".join(f"{title}!{ref}={value}" for title, value in list(said.items())[:5]))
    given = _PLACED.fullmatch(new)
    if given and f"{given[3].upper()}{given[4]}" == ref:
        new = given[5]
    return _Spot(fits[0], int(row), column), new


def _several(package: _Package, old: str, new: str) -> list[tuple[_Spot, str]]:
    """The cells `old` names one after another, as a line of read_file's gives them, and what `new` puts in each; [] for a text
    that is no such line."""
    was, now = ([part for part in re.split(r"[\t\n]", text) if part.strip()] for text in (old, new))
    if len(was) < 2 or not all(map(_PLACED.fullmatch, was)):
        return []
    if len(was) != len(now) or any(not (one := _PLACED.fullmatch(part)) or one.group(3, 4) != _PLACED.fullmatch(before).group(3, 4)
                                   for before, part in zip(was, now)):
        raise ValueError("new_string must name the same cells as old_string, in the same order, each by its place")
    return [_placed(package, before, part) for before, part in zip(was, now)]


def _joined(package: _Package, spot: _Spot) -> None:
    """What a cell filled belongs to: one straight under a table lengthens the table, as Excel does, with its filter and the
    formulas its columns repeat; one that merged cells hide is refused by the name of the cell that shows."""
    for merged in (node.get("ref") for node in package.root(package.sheets[spot.sheet]).iter() if _local(node) == "mergeCell"):
        left, top, right, bottom = bounds(merged)
        if left <= spot.column <= right and top <= spot.row <= bottom and (spot.column, spot.row) != (left, top):
            raise ValueError(f"{spot} lies in the merged cells {merged}, of which only {_Spot('', top, left).ref} shows: change that one")
    for n, table in enumerate(package.tables):
        place = table.at.place
        if place.sheet != spot.key[0] or spot.row != place.bottom + 1 or not place.left <= spot.column <= place.right:
            continue
        if table.at.totals:
            raise ValueError(f"{spot} stands under the totals row of the table there, and what is under it is no part of the table: "
                             "write a new row over the totals and the totals again below it, or a note one row further down")
        ref = f"{_Spot('', place.top, place.left).ref}:{_Spot('', spot.row, place.right).ref}"
        for node in (table.root, _child(table.root, "autoFilter")):
            if node is not None:
                node.set("ref", ref)
        package.changed.add(table.part)
        package.tables[n] = table._replace(at=table.at._replace(place=place._replace(bottom=spot.row)))
        for k, column in enumerate(_child(table.root, "tableColumns")):
            above, here = _Spot(spot.sheet, place.bottom, place.left + k), _Spot(spot.sheet, spot.row, place.left + k)
            if here != spot and _child(column, "calculatedColumnFormula") is not None and above[1:] in package.cells(spot.sheet) and (
                    formula := package.formula(above)):
                if here[1:] not in package.cells(spot.sheet):
                    package.made(here)
                _set_value(package.node(here), formulas.Formula(Translator(formula, above.ref).translate_formula(here.ref)))
        return


def replaced(data: bytes, old: str, new: str, every: bool) -> bytes:
    """The workbook with the cell text `old` replaced by `new`, once, or in every cell when `every`; or the cells `old` names
    by their places, as read_file shows them. A whole-cell match takes `new` as make() would type it (a number, a date, a
    formula); a match inside a cell's text stays text, and one inside a formula keeps it a formula. Only those cells are
    written, with the results that follow from them, a table that grows by them and the names a table's header gives; every
    other part of the file stays byte for byte."""
    if not old:
        raise ValueError("old_string is empty: give the exact text of the cell, or of part of it, to replace; an empty cell by its "
                         "place, as B6=")
    try:
        package = _Package(data)
        sought = _sought(old, package.epoch)
        hits = [(spot, *found) for spot in package.spots() if (found := sought(package.value(spot)))[0]]
        # What an array's formula put into the cells after its first is a result, as any other formula's is.
        filled = {spot: array for spot, _, _ in hits if (array := package.array(spot)) and package.formula(spot) is None}
        hits, given, no_place = [hit for hit in hits if hit[0] not in filled], {}, None
        # A cell named by its place comes first, unless a cell holds just those words: the same words may stand in a formula.
        if not filled and not any(whole for _, _, whole in hits):
            try:
                given = dict(_several(package, old, new) or filter(None, [_placed(package, old, new)]))
            except _Twice:
                raise
            except ValueError as said:
                no_place = said
        if no_place is not None and not hits:
            raise no_place
        for spot in sorted(given):
            if (spot.row, spot.column) not in package.cells(spot.sheet):
                package.made(spot)
            _joined(package, spot)
        if given:
            hits, every = [(spot, 1, True) for spot in given], False
    except (zipfile.BadZipFile, KeyError, OSError, etree.XMLSyntaxError, ElementTree.ParseError):
        raise ValueError("the file is not a readable Excel workbook (it may be damaged or protected by a password)") \
            from None
    # The whole text of one cell means that cell, though others hold it among their words.
    if not every and len(wholes := [hit for hit in hits if hit[2]]) == 1:
        hits = wholes
    found = 1 if given else sum(count for _, count, _ in hits)
    if not found and filled:
        spot, array = next(iter(filled.items()))
        raise ValueError(f"{spot} shows a result of the formula in {_Spot(spot.sheet, array.top, array.left).ref}, which fills "
                         f"{_named(array)}: change that formula, or what it reads")
    if not found:
        if any(mark in old.strip() for mark in ("\n", "\t", "|")):
            raise ValueError("old_string spans more than one cell: in a workbook, replace the text of one cell, or name several by "
                             "their places as read_file shows them (A2=Kim, a tab, B2=90)")
        raise ValueError("old_string was not found in the workbook (it must match the text of one cell, or part "
                         "of it, exactly; a number or date matches only as the whole cell, a formula without the "
                         "value and brackets read_file gives it with)")
    if found > 1 and not every:
        where = ", ".join(str(spot) for spot, _, _ in hits[:5])
        raise ValueError(f"old_string is in the workbook {found} times ({where}{', …' if len(hits) > 5 else ''}): "
                         "name the one cell meant by its place, as read_file shows it and with its sheet where two are alike "
                         f"({hits[0][0]}=...), or set replace_all to change every one")
    sheets = {sheet.lower(): sheet for sheet in package.sheets}
    names = {*package.named(), *(table.name for table in package.tables)}
    nodes = {spot: package.node(spot) for spot, _, _ in hits}
    formula_before = {spot.key for spot, node in nodes.items() if _child(node, "f") is not None}
    once = {int(value.text) for node in nodes.values() if node.get("t") == "s" and (value := _child(node, "v")) is not None}
    for spot, _, whole in hits:
        try:
            _change(package, spot, whole, old, given.get(spot, new), every, sheets, names)
        except _Bad as bad:
            raise ValueError(f"{spot}: {bad}") from None
        package.changed.add(package.sheets[spot.sheet])
    _recounted(package, {spot.key for spot in nodes}, formula_before)
    _forgotten(package, once)
    return package.saved()


def summary(data: bytes) -> str:
    """A few words for the model: "an Excel workbook with Income_Expense (14 rows), Summary (3 rows)"."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        sheets, _ = _sheets_of(z, _Parts.of(z))
        said = []
        for name, _, part in sheets[:6]:
            rows = max((row for line in _rows(ElementTree.fromstring(z.read(part))) for row, _, node in line if len(node)),
                       default=0)
            said.append(f"{name} ({f'{rows} row' + 's' * (rows != 1) if rows else 'empty'})")
    more = len(sheets) - 6
    return "an Excel workbook with " + ", ".join(said) + (f", and {more} more sheets" if more > 0 else "")
