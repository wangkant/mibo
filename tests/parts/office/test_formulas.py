"""Formulas worked out as Excel works them out, over every sheet, names and tables included; one that is not certain here is
left to Excel, never guessed; and the formulas whose result an edit outdates are found through any chain of them."""
from __future__ import annotations

import pytest

from mibo.shell.office import formulas
from mibo.shell.office.formulas import Book, Error, Formula, Span, Table

SHEETS = {
    "costs": {(1, 1): "Item", (1, 2): "Amount", (2, 1): "Food", (2, 2): 10, (3, 1): "Rent", (3, 2): 2.5, (4, 1): "food",
              (4, 2): 5, (5, 1): "5", (5, 2): True, (6, 2): Formula("=SUM(B2:B5)"), (7, 2): Formula("=B6*2"),
              (9, 2): Error("#N/A"), (10, 2): Formula("=B11"), (11, 2): Formula("=B10")},
    "my sheet": {(1, 1): Formula("=Costs!B6"), (2, 1): 3}}


def _book() -> Book:
    return Book(lambda name: SHEETS[name], {"total": "Costs!$B$6", "rate": "0.1"},
                {"t": Table(Span("costs", 1, 1, 2, 6), ["Item", "Net [EUR]"], 1, 1)})


@pytest.mark.parametrize(("formula", "result"), [
    ("=1+2*3", 7), ("=-2^2", 4), ("=2^3^2", 64), ("=50%", 0.5), ("=0.1+0.2", 0.3), ("=1.1-1-0.1", 0), ("=1/0", "#DIV/0!"),
    ("=(B2+B3)*2", 25), ("=+A2", "Food"), ('="5"*2', 10), ("=A2+1", "#VALUE!"), ("=C9", 0), ('=C9=""', True),
    ('="a"&B2&TRUE', "a10TRUE"), ("=B2<>10", False),
    # Text, true and an empty cell in a range are no numbers; an error in it is the result.
    ("=SUM(B2:B5)", 17.5), ("=SUM(A2:B5,5)", 22.5), ("=AVERAGE(B2:B4)", 5.83333333333333), ("=AVERAGE(A2:A4)", "#DIV/0!"),
    ("=MAX(B2:B4)-MIN(B2:B4)", 7.5), ("=COUNT(B1:B5)", 3), ("=COUNTA(A1:A5)", 5), ("=SUM(B2:B9)", "#N/A"),
    ("=IFERROR(B9,0)", 0), ("=PRODUCT(B2:B4)", 125),
    ("=ROUND(2.675,2)", 2.68), ("=ROUND(-2.5,0)", -3), ("=ROUNDDOWN(-1.99,1)", -1.9), ("=INT(-1.5)", -2),
    ('=IF(B6>10,"over","ok")', "over"), ("=IF(B2=11,1)", False), ("=AND(B2>1,B3>1)", True), ("=NOT(OR(B2>99,B3>99))", True),
    ('=SUMIF(A2:A5,"food",B2:B5)', 15), ('=COUNTIF(B2:B7,">3")', 4), ("=COUNTIF(A2:A5,5)", 1),
    ('=SUMIFS(B2:B5,A2:A5,"Food",B2:B5,">5")', 10), ('=AVERAGEIF(A2:A5,"Food",B2:B5)', 7.5),
    ("=B7", 35), ("='My Sheet'!A1+'My Sheet'!A2", 20.5), ("=Total*Rate", 1.75), ("=SUM(T[Net '[EUR']])", 17.5),
])
def test_a_formula_comes_to_what_excel_gives(formula, result):
    found = _book().result(formula, "costs", 1)
    assert found == result and isinstance(found, bool) == isinstance(result, bool)


@pytest.mark.parametrize("formula", [
    "=NOW()", '=INDIRECT("B2")', "=B2:B4*2", "={1,2}", "=B2 B3", "=SUM(B2:B4 B3:B5)", "=COUNTIF(B2:B9,1/0)", "=SUM((B2,B3))", "=[1]Data!A1", "=Sheet1:Sheet3!A1",
    "=Other!A1", "=B10", '=COUNTIF(A2:A5,"<>Food")', '=COUNTIF(A2:A5,"F*")', '=COUNTIF(A2:A5,"2026-01-05")', '=A2<"a"',
    '="5%"*2', "=T[Item]", "=ROUND(1", "=SUMIFS(B2:B5,A2:A4,1)"])
def test_what_is_not_certain_is_left_to_excel(formula):
    with pytest.raises(formulas.Unworked):
        _book().result(formula, "costs", 1)


def test_a_long_column_is_followed_up_and_down_and_a_circle_ends():
    rows = 3000
    cells = {(1, 1): 1, **{(r, 1): Formula(f"=A{r - 1}+1") for r in range(2, rows + 1)},
             **{(r, 2): Formula(f"=B{r + 1}+1") for r in range(1, rows)}, (rows, 2): 1,
             **{(r, 3): Formula(f"=C{r % 90 + 1}+1") for r in range(1, 91)}}
    found = formulas.worked(Book(lambda _: cells), [("s", *at) for at, value in cells.items() if isinstance(value, Formula)])
    assert found["s", rows, 1] == found["s", 1, 2] == rows and len(found) == 2 * (rows - 1)


def test_the_formulas_an_edit_outdates_are_found_through_every_chain():
    held = {("s", 1, 2): ("=A1*2", []), ("s", 2, 2): ("=A2*2", []), ("s", 9, 2): ("=SUM(B1:B8)", []),
            ("t", 1, 1): ("=Total/2", []), ("t", 2, 1): ("=SUM(X[Net])", []), ("t", 3, 1): ('=INDIRECT("s!A1")', []),
            ("t", 4, 1): ("=NOW()", []), ("t", 5, 1): ("=S!A1:A2", [("t", 6, 1)]), ("t", 7, 1): ("=A6", [])}
    book = Book(dict, {"total": "S!$B$9"}, {"x": Table(Span("s", 7, 1, 8, 9), ["Net"], 1, 0)})
    assert formulas.outdated(book, held, {("s", 1, 1)}) == {("s", 1, 2), ("s", 9, 2), ("t", 1, 1), ("t", 3, 1), ("t", 5, 1),
                                                            ("t", 7, 1)}
    assert formulas.outdated(book, held, {("s", 3, 7)}) == {("t", 2, 1), ("t", 3, 1)}
    # What fills cells from another's (B1#), and a name a formula gives itself, are told from the formula.
    assert book.reads("=SUM(_xlfn.ANCHORARRAY(B1))", "s") == [Span("s", 2, 1, 2, 1)]
    assert book.reads("=_xlfn.LET(_xlpm.x,C1,_xlpm.x*2)", "s") == [Span("s", 3, 1, 3, 1)]
