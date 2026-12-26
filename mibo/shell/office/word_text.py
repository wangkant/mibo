"""What a Word part says, in reading order: the same to read_file (shell/files.py) and to edit_file (docx.py), so that what
was read is found again. It takes the elements of either library, by their tags alone."""
from __future__ import annotations

from collections.abc import Iterator

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
# The copy of a text box or a symbol kept for older readers.
FALLBACK = _MC + "Fallback"
_BOX = W + "txbxContent"
_SYMBOL = "{http://schemas.microsoft.com/office/word/2015/wordml/symex}"
# What a w:sym shows, by its font and the last two figures of its code (17.3.3.30): the letters and signs of Symbol, and the
# arrows, ticks and boxes of Wingdings that text and forms use. Any other reads as a character that is not known.
_LETTERS = "ΑΒΧΔΕΦΓΗΙϑΚΛΜΝΟΠΘΡΣΤΥςΩΞΨΖ", "αβχδεφγηιϕκλμνοπθρστυϖωξψζ"
_SIGNS = {
    "symbol": {**{first + n: letter for first, row in zip((0x41, 0x61), _LETTERS) for n, letter in enumerate(row)},
               **{code: chr(code) for code in (*range(0x20, 0x22), 0x23, *range(0x25, 0x27), 0x28, 0x29,
                                               *range(0x2B, 0x2D), *range(0x2E, 0x40))},
               0x2D: "−", 0x7E: "∼", 0xA3: "≤", 0xA5: "∞", 0xAB: "↔", 0xAC: "←", 0xAD: "↑", 0xAE: "→", 0xAF: "↓",
               0xB0: "°", 0xB1: "±", 0xB3: "≥", 0xB4: "×", 0xB7: "•", 0xB8: "÷", 0xB9: "≠", 0xBA: "≡", 0xBB: "≈",
               0xC6: "∅", 0xCE: "∈", 0xD6: "√", 0xD7: "⋅", 0xDE: "⇒", 0xE5: "∑", 0xF2: "∫"},
    "wingdings": {0x6F: "☐", 0x71: "❑", 0xA7: "▪", 0xA8: "☐", 0xD8: "➢", 0xDF: "←", 0xE0: "→", 0xE1: "↑", 0xE2: "↓",
                  0xE8: "➔", 0xF0: "⇨", 0xFB: "✗", 0xFC: "✓", 0xFD: "☒", 0xFE: "☑"}}
# The parts that hold a document's notes and its reviewers' comments, by their relationship's kind.
NOTES = ("footnotes", "endnotes", "comments")
# What a piece of a run that is not a w:t reads as.
_MARKS = {W + "tab": "\t", W + "ptab": "\t", W + "br": "\n", W + "cr": "\n", W + "noBreakHyphen": "-"}
# What stands in a paragraph and is not its own words: text tracked as deleted or as moved away, a text box, a copy.
_ASIDE = (W + "del", W + "moveFrom", _BOX, FALLBACK)
# What holds paragraphs and tables without being one (a content control, a change tracked around them).
_HOLDERS = (W + "sdt", W + "sdtContent", W + "customXml", W + "ins", W + "moveTo", _MC + "AlternateContent", _MC + "Choice")


def _within(node, tag: str) -> Iterator:
    """The elements `tag` inside `node`, in order, but for those inside another of them or in _ASIDE."""
    for child in node:
        if child.tag == tag:
            yield child
        elif child.tag not in _ASIDE:
            yield from _within(child, tag)


def _sign(symbol) -> str:
    code = int(symbol.get(W + "char", "FFFD"), 16)
    if not 0xF000 <= code <= 0xF0FF:
        return chr(code)
    return _SIGNS.get(symbol.get(W + "font", "").lower(), {}).get(code & 0xFF, "\ufffd")


def _pieces(run) -> Iterator[tuple[object, str]]:
    for child in run:
        if child.tag == W + "t":
            yield child, child.text or ""
        elif child.tag in _MARKS:
            yield child, _MARKS[child.tag]
        elif child.tag == W + "sym":
            yield child, _sign(child)
        elif child.tag == W + "ruby":
            # The characters, without the reading set over them.
            for base in child:
                if base.tag == W + "rubyBase":
                    for inner in _within(base, W + "r"):
                        yield from _pieces(inner)
        elif child.tag == _MC + "AlternateContent" and (symbol := next(child.iter(_SYMBOL + "symEx"), None)) is not None:
            yield child, chr(int(symbol.get(_SYMBOL + "char", "FFFD"), 16))


def pieces(p) -> list[tuple[object, str]]:
    """(element, its words) for each piece of a paragraph's own text: a w:t, a tab, a break, a symbol."""
    return [(piece, words) for run in _within(p, W + "r") for piece, words in _pieces(run) if words]


def _boxes(node) -> Iterator:
    for child in node:
        if child.tag == _BOX:
            yield child
        elif child.tag not in _ASIDE:
            yield from _boxes(child)


def _said(parent) -> Iterator[str]:
    """The lines of every paragraph under `parent`, its text boxes after it, a table's cells one after another."""
    for child in parent:
        if child.tag == W + "p":
            yield from (line for line in "".join(words for _, words in pieces(child)).split("\n") if line.strip())
            for box in _boxes(child):
                yield from _said(box)
        elif child.tag == W + "tbl":
            for cell in _within(child, W + "tc"):
                yield from _said(cell)
        elif child.tag in _HOLDERS:
            yield from _said(child)


def notes(root) -> list[str]:
    """The lines of a part of NOTES, but for the rules Word keeps among them to part notes from the text (17.11)."""
    return [line for note in root if note.get(W + "type", "normal") == "normal" for line in lines(note)]


def cells(row) -> list:
    return list(_within(row, W + "tc"))


def said_in(cell) -> str:
    """A table cell's words on one line."""
    return " ".join(_said(cell)).strip()


def lines(parent) -> list[str]:
    """The lines under `parent` (a body, a header, a footer), each table row as one line of its cells: | a | b |. A table
    inside a cell is part of that cell's words."""
    rows: list[str] = []
    for child in parent:
        if child.tag == W + "tbl":
            for row in _within(child, W + "tr"):
                said = list(map(said_in, cells(row)))
                if any(said):
                    rows.append("| " + " | ".join(said) + " |")
        elif child.tag in _HOLDERS:
            rows += lines(child)
        else:
            rows += _said((child,))
    return rows
