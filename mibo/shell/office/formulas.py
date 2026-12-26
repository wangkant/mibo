"""A workbook's formulas worked out where their result is certain, and what each one reads (xlsx.py, preview_sheet.py).

Arithmetic, comparison, joined text and the functions of `_CALLS`, over every sheet, names and tables included, by Excel's
own rules (ECMA-376 part 1, 18.17). Anything else raises Unworked: Excel works it out when it opens the file, and a missing
result is told, where a wrong one would be believed."""
from __future__ import annotations

import math
import re
from bisect import bisect_left, bisect_right
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator
from decimal import ROUND_DOWN, ROUND_HALF_UP, ROUND_UP, Context, Decimal
from typing import NamedTuple

from openpyxl.formula import Tokenizer
from openpyxl.formula.tokenizer import TokenizerError
from openpyxl.utils import column_index_from_string

LAST_COLUMN, LAST_ROW = 16384, 1048576
# Cells read for one workbook's formulas at most [own choice: a few seconds; past it they are left to Excel].
READ_MOST = 3_000_000
_PLAIN_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")
_BINDS = {"=": 1, "<>": 1, "<": 1, ">": 1, "<=": 1, ">=": 1, "&": 2, "+": 3, "-": 3, "*": 4, "/": 4, "^": 5}
# Functions that find what they read as they run.
_FINDS = ("INDIRECT", "OFFSET")
_EXACT = Context(prec=400)
# Formulas followed one into another at once; a longer chain is taken from its far end (`worked`).
_CHAIN = 40


class Unworked(Exception):
    """A formula left to Excel."""


class Formula(str):
    """A cell's formula whose result is still to be worked out."""


# A cell whose formula is Excel's to work out.
LEFT = object()


class Error(str):
    """An error value, #DIV/0! for one."""


class _Deep(Exception):
    """A formula reads a chain of others too long to follow at once; `place` is where it was left."""

    def __init__(self, place: tuple[str, int, int]) -> None:
        self.place = place


class _Raised(Exception):
    def __init__(self, error: str) -> None:
        self.error = Error(error)


class Span(NamedTuple):
    """Cells of one sheet, its name in small letters."""
    sheet: str
    left: int
    top: int
    right: int
    bottom: int

    def holds(self, row: int, column: int) -> bool:
        return self.left <= column <= self.right and self.top <= row <= self.bottom


class Table(NamedTuple):
    """A table's own rows and columns: its whole place, its columns' names, how many rows of headers and of totals."""
    place: Span
    columns: list[str]
    heads: int
    totals: int


def bounds(ref: str) -> tuple[int, int, int, int] | None:
    """Columns and rows a reference covers (first column, first row, last column, last row); None if it is not one."""
    ref = ref.replace("$", "")
    if m := re.fullmatch(r"([A-Za-z]{1,3})(\d+)(?::([A-Za-z]{1,3})(\d+))?", ref):
        c1, r1 = column_index_from_string(m[1].upper()), int(m[2])
        c2, r2 = (column_index_from_string(m[3].upper()), int(m[4])) if m[3] else (c1, r1)
    elif m := re.fullmatch(r"([A-Za-z]{1,3}):([A-Za-z]{1,3})", ref):
        c1, c2, r1, r2 = column_index_from_string(m[1].upper()), column_index_from_string(m[2].upper()), 1, LAST_ROW
    elif m := re.fullmatch(r"(\d+):(\d+)", ref):
        c1, c2, r1, r2 = 1, LAST_COLUMN, int(m[1]), int(m[2])
    else:
        return None
    return c1, r1, c2, r2


def _tidy(value: float) -> float | int:
    """A number with the fifteen figures Excel keeps."""
    if not math.isfinite(value):
        raise _Raised("#NUM!")
    value = float(f"{value:.15g}")
    return int(value) if value.is_integer() and abs(value) < 1e15 else value


def _joined(value) -> str:
    """A value as & joins it."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, str):
        return value
    if value and not 1e-4 <= abs(value) < 1e15:
        raise Unworked
    return str(_tidy(value))


def _number(value) -> float | int:
    if value is None:
        return 0
    if isinstance(value, (bool, int, float)):
        return value
    if _PLAIN_NUMBER.fullmatch(value):
        return float(value)
    # Excel also takes a day, a percentage or an amount written as text, as the computer's language writes them.
    if re.search(r"\d", value):
        raise Unworked
    raise _Raised("#VALUE!")


def _compared(sign: str, a, b) -> bool:
    """Numbers come before text and text before TRUE and FALSE; an empty cell equals 0 and ""."""
    if a is None or b is None:
        blank = {bool: False, str: ""}.get(type(a if b is None else b), 0)
        a, b = blank if a is None else a, blank if b is None else b
    ranks = [2 if isinstance(v, bool) else 1 if isinstance(v, str) else 0 for v in (a, b)]
    if ranks[0] != ranks[1]:
        a, b = ranks
    elif ranks[0] == 1:
        a, b = a.lower(), b.lower()
        if a != b and sign not in ("=", "<>"):
            # The order of two texts is the computer's language's own.
            raise Unworked
    elif ranks[0] == 0:
        a, b = _tidy(a), _tidy(b)
    return {"=": a == b, "<>": a != b, "<": a < b, ">": a > b, "<=": a <= b, ">=": a >= b}[sign]


def _worked(sign: str, a, b):
    if sign == "&":
        return _joined(a) + _joined(b)
    if sign in ("=", "<>", "<", ">", "<=", ">="):
        return _compared(sign, a, b)
    a, b = _number(a), _number(b)
    if sign in "+-":
        total = a + b if sign == "+" else a - b
        # What is left of two numbers that cancel out but for their last figure is none.
        return 0 if abs(total) < 1e-15 * abs(a) else total
    if sign == "*":
        return a * b
    if sign == "/":
        if not b:
            raise _Raised("#DIV/0!")
        return a / b
    if not a and b <= 0:
        raise _Raised("#NUM!" if not b else "#DIV/0!")
    if a < 0 and not float(b).is_integer():
        raise _Raised("#NUM!")
    return float(a) ** b


# ---------------------------------------------------------------- a formula's tree

def _tree(formula: str, place: Callable[[str], object]):
    """The formula as nested tuples; `place` gives a reference its Span or its name's own tree. Unworked for what is not
    read here, an array or a union among it."""
    try:
        tokens = [token for token in Tokenizer(formula).items if token.type != "WHITE-SPACE"]
    except (TokenizerError, IndexError):
        raise Unworked from None
    at = 0

    def expression(least: int):
        nonlocal at
        left = operand()
        while at < len(tokens) and tokens[at].type == "OPERATOR-INFIX":
            sign = tokens[at].value
            binds = _BINDS.get(sign)
            if binds is None:
                raise Unworked
            if binds < least:
                break
            at += 1
            left = ("op", sign, left, expression(binds + 1))
        return left

    def operand():
        nonlocal at
        if at >= len(tokens):
            raise Unworked
        token = tokens[at]
        at += 1
        if token.type == "OPERATOR-PREFIX":
            # A plus before a text or a number changes nothing.
            node = operand() if token.value == "+" else ("op", token.value, ("value", 0), operand())
        elif token.type == "PAREN" and token.subtype == "OPEN":
            node = expression(0)
            closing()
        elif token.type == "FUNC" and token.subtype == "OPEN":
            node = ("call", token.value[:-1].upper(), arguments())
        elif token.type == "OPERAND":
            node = plain(token)
        else:
            raise Unworked
        while at < len(tokens) and tokens[at].type == "OPERATOR-POSTFIX":
            at += 1
            node = ("op", "/", node, ("value", 100))
        return node

    def plain(token):
        if token.subtype == "NUMBER":
            return "value", float(token.value)
        if token.subtype == "TEXT":
            return "value", token.value[1:-1].replace('""', '"')
        if token.subtype == "LOGICAL":
            return "value", token.value.upper() == "TRUE"
        if token.subtype == "ERROR":
            return "value", Error(token.value.upper())
        return place(token.value)

    def closing():
        nonlocal at
        if at >= len(tokens) or tokens[at].subtype != "CLOSE":
            raise Unworked
        at += 1

    def arguments() -> list:
        nonlocal at
        found = []
        while at < len(tokens) and tokens[at].subtype != "CLOSE":
            if tokens[at].type == "SEP":
                if tokens[at].subtype != "ARG":
                    raise Unworked
                found.append(("value", None))
                at += 1
                continue
            found.append(expression(0))
            if at < len(tokens) and tokens[at].type == "SEP" and tokens[at].subtype == "ARG":
                at += 1
                if at < len(tokens) and tokens[at].subtype == "CLOSE":
                    found.append(("value", None))
            elif at < len(tokens) and tokens[at].subtype != "CLOSE":
                # Two ranges with a space between them: the cells they share.
                raise Unworked
        closing()
        return found

    if tokens[:1] and tokens[0].type == "LITERAL":
        raise Unworked
    node = expression(0)
    if at != len(tokens):
        raise Unworked
    return node


class Book:
    """A workbook's cells for its formulas: `load(sheet)` gives those of a sheet, by its name in small letters, as
    {(row, column): value}, a day as its number, a formula to be worked out as a Formula, one Excel's to work out as LEFT;
    KeyError for no such sheet.
    `names` maps each defined name, in small letters, to what it stands for, `tables` each table's to its Table."""

    def __init__(self, load: Callable[[str], dict[tuple[int, int], object]], names: dict[str, str] | None = None,
                 tables: dict[str, Table] | None = None) -> None:
        self._load, self._names, self._tables = load, names or {}, tables or {}
        self._cells: dict[str, dict[tuple[int, int], object]] = {}
        self._rows: dict[str, dict[int, list[int]]] = {}
        self._left, self._chain = READ_MOST, 0

    # ---- references

    def _table(self, ref: str, sheet: str, row: int) -> Span | None:
        """The cells a reference to a table's column names: its rows, or the formula's own (@)."""
        # A bracket, an apostrophe or a # in a column's name stands after an apostrophe.
        found = re.fullmatch(r"(\w[\w.]*)\[(?:\[#This Row\],\[(?P<own>(?:'.|[^\[\]'])+)\]|(?P<all>(?:'.|[^\[\]'#@])+))\]",
                             ref, re.IGNORECASE)
        table = self._tables.get(found[1].lower()) if found else None
        if table is None:
            return None
        said = re.sub(r"'(.)", r"\1", found["own"] or found["all"]).lower()
        columns = [name.lower() for name in table.columns]
        if said not in columns:
            return None
        column = table.place.left + columns.index(said)
        top, bottom = table.place.top + table.heads, table.place.bottom - table.totals
        if found["own"]:
            return Span(table.place.sheet, column, row, column, row) if sheet == table.place.sheet and top <= row <= bottom \
                else None
        return Span(table.place.sheet, column, top, column, bottom) if top <= bottom else None

    def span(self, ref: str, sheet: str) -> Span | None:
        where, _, cells = ref.rpartition("!")
        found = bounds(cells)
        if found is None:
            return None
        if ":" in where:
            # Cells of several sheets.
            return None
        if where:
            sheet = (where[1:-1].replace("''", "'") if where.startswith("'") and where.endswith("'") else where).lower()
        c1, r1, c2, r2 = found
        return Span(sheet, min(c1, c2), min(r1, r2), max(c1, c2), max(r1, r2))

    def reads(self, formula: str, sheet: str, depth: int = 0) -> list[Span] | None:
        """The cells a formula of `sheet` reads, a table's whole place for any reference to it; None when they cannot be
        told from it."""
        try:
            tokens = Tokenizer(formula).items
        except (TokenizerError, IndexError):
            return None
        spans: list[Span] = []
        for token in tokens:
            if token.type == "FUNC" and token.subtype == "OPEN" and token.value[:-1].upper() in _FINDS:
                return None
            # Another workbook's cells do not change here; a LET's or a LAMBDA's own names stand for none.
            if token.type != "OPERAND" or token.subtype != "RANGE" or token.value.lstrip("'").startswith(("[", "_xlpm.")):
                continue
            if span := self.span(token.value, sheet):
                spans.append(span)
                continue
            name = token.value.rpartition("!")[2].lower()
            table = self._tables.get(name.partition("[")[0])
            inner = [table.place] if table else self.reads("=" + self._names[name], sheet, depth + 1) \
                if self._names.get(name) and depth < 8 else None
            if inner is None:
                return None
            spans += inner
        return spans

    # ---- cells

    def _sheet(self, sheet: str) -> dict[tuple[int, int], object]:
        if sheet not in self._cells:
            try:
                self._cells[sheet] = dict(self._load(sheet))
            except KeyError:
                raise Unworked from None
        return self._cells[sheet]

    def _within(self, span: Span) -> Iterator[tuple[int, int, object]]:
        """(row, column, value) of every filled cell of a span, by columns."""
        cells = self._sheet(span.sheet)
        if span.sheet not in self._rows:
            rows: dict[int, list[int]] = defaultdict(list)
            for row, column in cells:
                rows[column].append(row)
            self._rows[span.sheet] = {column: sorted(held) for column, held in rows.items()}
        for column, rows in self._rows[span.sheet].items():
            if span.left <= column <= span.right:
                for row in rows[bisect_left(rows, span.top):bisect_right(rows, span.bottom)]:
                    yield row, column, self.at(span.sheet, row, column)

    def at(self, sheet: str, row: int, column: int):
        """A cell's value, its formula worked out."""
        self._left -= 1
        cells = self._sheet(sheet)
        value = cells.get((row, column))
        if value is LEFT or self._left < 0:
            raise Unworked
        if not isinstance(value, Formula):
            return value
        if self._chain == _CHAIN:
            raise _Deep((sheet, row, column))
        # A formula that comes back to itself has no result.
        cells[row, column] = LEFT
        self._chain += 1
        try:
            cells[row, column] = self.result(value, sheet, row)
        except _Deep:
            cells[row, column] = value
            raise
        except (RecursionError, TypeError):
            # Brackets within brackets past any a person writes; a function given more or fewer arguments than it takes.
            raise Unworked from None
        finally:
            self._chain -= 1
        return cells[row, column]

    def leave(self, place: tuple[str, int, int]) -> None:
        """A formula left to Excel, and with it all that read it."""
        self._sheet(place[0])[place[1:]] = LEFT

    # ---- results

    def result(self, formula: str, sheet: str, row: int):
        """What a formula of `sheet`, standing in `row`, comes to: a number, a text, true or false, or an Error."""
        def place(ref: str, depth: int = 0):
            if span := self.span(ref, sheet) or self._table(ref, sheet, row):
                return "cells", span
            name = ref.lower()
            if name not in self._names or depth > 8:
                raise Unworked
            return _tree("=" + self._names[name], lambda inner: place(inner, depth + 1))

        try:
            value = self._one(_tree(formula, place))
            return 0 if value is None else value if isinstance(value, (bool, str)) else _tidy(value)
        except _Raised as raised:
            return raised.error
        except OverflowError:
            return Error("#NUM!")

    def _one(self, node):
        """A tree's single value; a row or a column of cells has none here."""
        kind = node[0]
        if kind == "value":
            value = node[1]
        elif kind == "cells":
            span = node[1]
            if span.left != span.right or span.top != span.bottom:
                raise Unworked
            value = self.at(span.sheet, span.top, span.left)
        elif kind == "op":
            value = _worked(node[1], self._one(node[2]), self._one(node[3]))
        else:
            call = _CALLS.get(node[1])
            if call is None:
                raise Unworked
            value = call(self, *node[2])
        if isinstance(value, Error):
            raise _Raised(value)
        return value

    def _numbers(self, nodes) -> Iterator[float | int]:
        """The numbers of an aggregate's arguments: of cells, those that hold one."""
        for node in nodes:
            if node[0] != "cells":
                yield _number(self._one(node))
                continue
            for _, _, value in self._within(node[1]):
                if isinstance(value, Error):
                    raise _Raised(value)
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    yield value

    # ---- criteria

    def _matcher(self, node) -> Callable[[object], bool]:
        """What a criterion of SUMIF and its like holds for; Unworked for one an empty cell may meet, one with wildcards,
        and one Excel may take for a day."""
        try:
            said = self._one(node)
        except _Raised:
            said = None
        if said is None or isinstance(said, bool):
            raise Unworked
        sign, words = ("=", said) if not isinstance(said, str) else re.fullmatch(
            r"(<=|>=|<>|<|>|=)?(.*)", said, re.DOTALL).groups()
        sign = sign or "="
        if not isinstance(words, str) or _PLAIN_NUMBER.fullmatch(words):
            number = float(words)
            if sign == "<>":
                raise Unworked
            return lambda value: (isinstance(value, (int, float)) and not isinstance(value, bool)
                                  and _compared(sign, value, number)) or (
                sign == "=" and isinstance(value, str) and bool(_PLAIN_NUMBER.fullmatch(value)) and float(value) == number)
        if sign != "=" or not words or re.search(r"[\d*?~]", words) or words.upper() in ("TRUE", "FALSE"):
            raise Unworked
        return lambda value: isinstance(value, str) and value.lower() == words.lower()

    def _met(self, pairs) -> Iterator[tuple[int, int]]:
        """The places, from the top left of each range, where every (range, criterion) of `pairs` holds."""
        if len(pairs) % 2 or any(node[0] != "cells" for node in pairs[::2]):
            raise Unworked
        spans, tests = [node[1] for node in pairs[::2]], [self._matcher(node) for node in pairs[1::2]]
        first = spans[0]
        if any(_shape(span) != _shape(first) for span in spans):
            raise Unworked
        for row, column, value in self._within(first):
            down, across = row - first.top, column - first.left
            if tests[0](value) and all(test(self.at(s.sheet, s.top + down, s.left + across))
                                       for s, test in zip(spans[1:], tests[1:])):
                yield down, across

    def _summed(self, cells, pairs) -> list[float | int]:
        """The numbers of `cells` where `pairs` hold."""
        if cells[0] != "cells":
            raise Unworked
        span, found = cells[1], []
        for down, across in self._met(pairs):
            value = self.at(span.sheet, span.top + down, span.left + across)
            if isinstance(value, Error):
                raise _Raised(value)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                found.append(value)
        return found


def _shape(span: Span) -> tuple[int, int]:
    return span.right - span.left, span.bottom - span.top


def _mean(numbers: list) -> float:
    if not numbers:
        raise _Raised("#DIV/0!")
    return math.fsum(numbers) / len(numbers)


def _rounded(way: str) -> Callable:
    def call(book: Book, number, places):
        value, count = _tidy(_number(book._one(number))), int(_number(book._one(places)))
        return float(Decimal(repr(value)).quantize(Decimal(1).scaleb(-count), way, _EXACT))
    return call


def _if(book: Book, test, then, other=("value", False)):
    met = book._one(test)
    if isinstance(met, str):
        raise Unworked
    return book._one(then if met else other)


def _iferror(book: Book, node, other):
    try:
        return book._one(node)
    except _Raised:
        return book._one(other)


def _all_met(together: Callable) -> Callable:
    def call(book: Book, *nodes):
        values = [book._one(node) for node in nodes]
        if not values or any(value is None or isinstance(value, str) for value in values):
            raise Unworked
        return together(map(bool, values))
    return call


def _counted(counts: Callable[[object], bool]) -> Callable:
    def call(book: Book, *nodes):
        if any(node[0] != "cells" for node in nodes):
            raise Unworked
        return sum(counts(value) for node in nodes for _, _, value in book._within(node[1]))
    return call


def _sumif(together: Callable) -> Callable:
    def call(book: Book, where, criterion, cells=None):
        return together(book._summed(cells or where, (where, criterion)))
    return call


def _sumifs(together: Callable) -> Callable:
    def call(book: Book, cells, *pairs):
        if not pairs or cells[0] != "cells" or pairs[0][0] != "cells" or _shape(cells[1]) != _shape(pairs[0][1]):
            raise Unworked
        return together(book._summed(cells, pairs))
    return call


_CALLS: dict[str, Callable] = {
    "SUM": lambda book, *nodes: math.fsum(book._numbers(nodes)),
    "AVERAGE": lambda book, *nodes: _mean(list(book._numbers(nodes))),
    "MIN": lambda book, *nodes: min(book._numbers(nodes), default=0),
    "MAX": lambda book, *nodes: max(book._numbers(nodes), default=0),
    "COUNT": _counted(lambda value: isinstance(value, (int, float)) and not isinstance(value, bool)),
    "COUNTA": _counted(lambda value: value is not None),
    "PRODUCT": lambda book, *nodes: math.prod(list(book._numbers(nodes)) or [0]),
    "ABS": lambda book, node: abs(_number(book._one(node))),
    "ROUND": _rounded(ROUND_HALF_UP),
    "ROUNDUP": _rounded(ROUND_UP),
    "ROUNDDOWN": _rounded(ROUND_DOWN),
    "INT": lambda book, node: math.floor(_tidy(_number(book._one(node)))),
    "IF": _if,
    "IFERROR": _iferror,
    "AND": _all_met(all),
    "OR": _all_met(any),
    "NOT": lambda book, node: not _all_met(all)(book, node),
    "SUMIF": _sumif(math.fsum),
    "AVERAGEIF": _sumif(_mean),
    "COUNTIF": lambda book, where, criterion: sum(1 for _ in book._met((where, criterion))),
    "SUMIFS": _sumifs(math.fsum),
    "AVERAGEIFS": _sumifs(_mean),
    "COUNTIFS": lambda book, *pairs: sum(1 for _ in book._met(pairs)),
}


def worked(book: Book, places: Iterable[tuple[str, int, int]]) -> dict[tuple[str, int, int], object]:
    """The results of the formulas at `places` (sheet, row, column), those left to Excel not among them."""
    found: dict[tuple[str, int, int], object] = {}
    for place in places:
        waiting = [place]
        while waiting:
            try:
                value = book.at(*waiting[-1])
                if waiting[-1] == place:
                    found[place] = value
            except _Deep as deep:
                if deep.place not in waiting:
                    waiting.append(deep.place)
                    continue
                # Round and round: formulas that read one another.
                book.leave(deep.place)
            except Unworked:
                pass
            waiting.pop()
    return found


def outdated(book: Book, formulas: dict[tuple[str, int, int], tuple[str, list[tuple[str, int, int]]]],
             changed: set[tuple[str, int, int]]) -> set[tuple[str, int, int]]:
    """The places of `formulas` ({place: (formula, the cells it fills besides its own)}) whose stored result may no longer
    hold after the cells `changed`: they read one of them, or one of these."""
    single: dict[tuple[str, int, int], list] = defaultdict(list)
    wide: dict[str, dict[Span, list]] = defaultdict(lambda: defaultdict(list))
    stale: set[tuple[str, int, int]] = set()
    waiting: list[tuple[str, int, int]] = list(changed)

    def mark(place: tuple[str, int, int]) -> None:
        if place in stale:
            return
        stale.add(place)
        waiting.extend((place, *formulas[place][1]))

    for place, (formula, _) in formulas.items():
        spans = book.reads(formula, place[0])
        if spans is None:
            mark(place)
            continue
        for span in spans:
            if span.left == span.right and span.top == span.bottom:
                single[span.sheet, span.top, span.left].append(place)
            else:
                wide[span.sheet][span].append(place)
    while waiting:
        sheet, row, column = waiting.pop()
        for place in single.pop((sheet, row, column), ()):
            mark(place)
        for span in [span for span in wide[sheet] if span.holds(row, column)]:
            for place in wide[sheet].pop(span):
                mark(place)
    return stale
