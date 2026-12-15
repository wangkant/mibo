"""What a deck's Markdown says, and how it is shared out over slides so nothing runs off one (pptx.py sets it).

The Markdown: front matter between "---" lines at the top holds the design the model chose (design.py), and a
first line "theme: slate", "theme: warm" or "theme: plain" alone chooses the colours (deck_theme.py); an HTML comment
in a slide holds that slide's own choices (<!-- layout: cards, emphasis: 2 -->, deck_looks.py); a
"#" or "##" line starts a slide and is its title; "-" items are its points, indented for sub-points, and "1." items
are numbered; plain lines are paragraphs; "###" lines are bold lines inside the slide; a Markdown table becomes a
table, and one inside a ```chart block (```chart bar, line or pie) a chart; a line that is only ![caption](file)
places that picture; "> " lines are the slide's speaker notes. deck_looks.py chooses how a slide of points is drawn.

Text is measured before it is set: an East Asian character is as wide as the font size, any other character half
that (times how much wider the deck's typeface runs than Segoe UI, design.FONTS), and a line holds 85% of the box's
width in those units. A slide's points are set at 20, 18, 16 or 14 pt, the
largest size at which they fit; points that do not fit at 14 pt continue on further slides with the same title,
packed at 18 pt and never leaving a sub-point apart from its parent where that can be helped. A table is set at 16,
14 or 12 pt the same way; one that does not fit at 12 pt continues on further slides with its header row repeated,
packed at 14 pt. A chart takes the body, or its left part with the slide's text beside it when that text fits there.
Text or a table that one slide holds whole stands in the middle of the body's height; continued, each slide of it
starts at the body's top.
"""
from __future__ import annotations

import math
import re
from contextvars import ContextVar
from dataclasses import dataclass, field

from pptx.util import Emu, Inches

from mibo.shell.office import design as designs
from mibo.shell.office import text_width

# Where the body sits, in inches: left, top, width, height.
BODY = (0.7, 1.8, 11.933, 4.95)
GAP = 0.25  # between a slide's text and its table

BODY_SIZES = (20, 18, 16, 14)
TABLE_SIZES = (16, 14, 12)
BODY_PACKED, TABLE_PACKED = 18, 14
FILL = 0.85          # the share of a line's width that is counted on, for word wrapping and wide Latin letters
LINE = 1.35       # a line's height as a multiple of its font size, for these fonts at single spacing
SPACE_BEFORE = (10, 4)  # points before a top-level paragraph, and before a sub-point
INDENT = (0.3, 0.65, 1.0, 1.3, 1.6)  # inches from the box's edge to each level's text
INSET = (0.1, 0.05)  # a text box's own inner margin, left and right, top and bottom
CELL = (0.12, 0.06)  # a table cell's inner margin
# Text and table sizes tried, largest first, when both share one slide.
TOGETHER = ((20, 16), (18, 16), (18, 14), (16, 14), (16, 12), (14, 12))
# A chart's width when the slide's text sits beside it [own choice: about three fifths of the body, as the approved
# mock], and the gap between them.
CHART_BESIDE = 7.3
GUTTER = 0.3  # between a chart or a picture and text, and between cards [own choice, from the approved mock]

# ---------------------------------------------------------------- reading the Markdown

# A picture is written as Markdown writes one; a path may hold one pair of brackets, as "photo (1).jpg" does.
_PICTURE = re.compile(r"!\[([^\]]*)\]\(([^()]*(?:\([^()]*\)[^()]*)*)\)")
_PICTURES = re.compile(rf"(?:{_PICTURE.pattern}\s*)+")
# Inside a line of text a picture is not placed: its caption stands in its place.
_INLINE = re.compile(r"(!\[[^\]]*\]\([^()]*(?:\([^()]*\)[^()]*)*\)|\*\*\*.+?\*\*\*|\*\*.+?\*\*|`[^`]+`|"
                     r"\[[^\]]+\]\([^)\s]+\)|\*[^*\s][^*]*?\*)")
_LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
THEME_LINE = re.compile(r"theme\s*[:：]\s*(\S*)", re.IGNORECASE)
_CHART = re.compile(r"```\s*chart(?:\s+(\w+))?\s*", re.IGNORECASE)
CHART_KINDS = ("bar", "line", "pie")
# A number in a chart's table: a sign, a currency, digits grouped by commas or not, decimals, a percent sign.
_NUMBER = re.compile(rf"([+\-−]?)\s*({designs.MONEY}?)\s*(\d{{1,3}}(?:,\d{{3}})+|\d+)(?:\.(\d+))?\s*(%?)")
_HEADING = re.compile(r"(#{1,6})\s+(.*)")
_BULLET = re.compile(r"[-*+•]\s+(.*)")
_NUMBERED = re.compile(r"(\d+)[.)]\s+(.*)")
_RULE = re.compile(r"\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?")
_BREAK = re.compile(r"[-*_]{3,}")
# Where a long paragraph may be cut: after a sentence's end.
_SENTENCE_END = re.compile(r"[。！？；!?;](\s*)|[.](\s+)")


@dataclass
class Seg:
    """A stretch of a line with one look."""
    text: str
    bold: bool = False
    italic: bool = False
    code: bool = False
    link: str = ""


@dataclass
class Para:
    kind: str  # "point", "number", "line", "head" or "code"
    level: int
    segs: list[Seg]
    number: int = 0


@dataclass
class Table:
    rows: list[list[list[Seg]]]
    align: list[str]


@dataclass
class Picture:
    """A picture file as written (its path, from the deck's folder when relative) and its caption; `size` is its
    width and height in pixels once it has been read (pptx.make), and a picture that was not stays (0, 0)."""
    path: str
    caption: list[Seg]
    size: tuple[int, int] = (0, 0)


@dataclass
class Chart:
    """A chart's numbers: one value (or None for an empty cell) per category in each series, and the number format
    its labels are shown in, taken from how the numbers were written."""
    kind: str
    categories: list[str]
    series: list[tuple[str, list[float | None]]]
    formats: list[str]


@dataclass
class Source:
    """One slide as written: a title, its paragraphs, tables, charts and pictures in order, its notes, and what in it
    could not be made as written (said in write_file's result)."""
    title: list[Seg]
    blocks: list = field(default_factory=list)
    notes: list[list[Seg]] = field(default_factory=list)
    unmade: list[str] = field(default_factory=list)
    # The slide's own choices, from an HTML comment in it: its layout, the card or step it emphasises.
    design: dict = field(default_factory=dict)


def _segs(text: str) -> list[Seg]:
    out = []
    for part in _INLINE.split(text):
        if not part:
            continue
        if part.startswith("![") and (picture := _PICTURE.fullmatch(part)):
            if picture[1].strip():
                out.append(Seg(picture[1].strip()))
        elif part.startswith("***") and part.endswith("***") and len(part) > 6:
            out.append(Seg(part[3:-3], bold=True, italic=True))
        elif part.startswith("**") and part.endswith("**") and len(part) > 4:
            out.append(Seg(part[2:-2], bold=True))
        elif part.startswith("`") and len(part) > 2:
            out.append(Seg(part[1:-1], code=True))
        elif part.startswith("[") and (link := _LINK.fullmatch(part)):
            out.append(Seg(link[1], link=link[2]))
        elif part.startswith("*") and part.endswith("*") and len(part) > 2:
            out.append(Seg(part[1:-1], italic=True))
        else:
            out.append(Seg(part))
    return out


def plain(segs: list[Seg]) -> str:
    return "".join(seg.text for seg in segs)


def _cells(row: str) -> list[str]:
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", row.strip().strip("|"))]


def _alignment(rule: str) -> list[str]:
    return ["c" if cell.startswith(":") and cell.endswith(":") else "r" if cell.endswith(":") else
            "l" if cell.startswith(":") else "" for cell in _cells(rule)]


def _read_code(lines: list[str], n: int, blocks: list) -> int:
    """The fenced block's lines from line `n` on, as code paragraphs; returns the line after its closing fence."""
    while n < len(lines) and not lines[n].strip().startswith("```"):
        if lines[n].strip():
            blocks.append(Para("code", 0, [Seg(lines[n].rstrip(), code=True)]))
        n += 1
    return n + 1


def _read_table(lines: list[str], n: int) -> tuple[Table, int]:
    """The table whose first row is line `n`, its rows padded to one width; and the line after it."""
    rows, align = [], []
    while n < len(lines) and lines[n].strip().startswith("|"):
        row = lines[n].strip()
        if _RULE.fullmatch(row):
            align = _alignment(row)
        else:
            rows.append([_segs(cell) for cell in _cells(row)])
        n += 1
    width = max(len(row) for row in rows)
    rows = [row + [[] for _ in range(width - len(row))] for row in rows]
    return Table(rows, (align + [""] * width)[:width]), n


def _format(cells: list[re.Match]) -> str:
    """The number format the labels of a series take: the most decimals written, thousands grouped when any number
    was, and the currency sign or percent sign every one carried."""
    decimals = max(len(m[4] or "") for m in cells)
    money = {m[2] for m in cells}
    form = ("#,##0" if any("," in m[3] or len(m[3]) > 3 for m in cells) else "0") + ("." + "0" * decimals if decimals
                                                                                     else "")
    if len(money) == 1 and "" not in money:
        form = f'"{money.pop()}"{form}'
    # The percent sign as a literal: the numbers are the percentages as written, not fractions to be multiplied.
    return form + ('"%"' if all(m[5] for m in cells) else "")


def _chart(table: Table, kind: str) -> Chart | None:
    """The chart a table inside a ```chart block makes: the header first, the first column the categories, one to
    three columns of numbers (an empty cell is a gap); None when it is not such a table."""
    rows = table.rows
    if len(rows) < 3 or not 2 <= len(rows[0]) <= 4:
        return None
    series, formats = [], []
    for c in range(1, len(rows[0])):
        values, cells = [], []
        for row in rows[1:]:
            text = plain(row[c]).strip()
            found = _NUMBER.fullmatch(text)
            if text and not found:
                return None
            if found:
                cells.append(found)
            values.append(None if not found else float(f"{'-' if found[1] else ''}{found[3].replace(',', '')}."
                                                       f"{found[4] or 0}"))
        if not cells:
            return None
        series.append((plain(rows[0][c]).strip(), values))
        formats.append(_format(cells))
    # A pie shows one series of parts of a whole.
    if kind == "pie" and (len(series) > 1 or any((v or 0) < 0 for v in series[0][1])):
        kind = "bar"
    return Chart(kind, [plain(row[0]).strip() for row in rows[1:]], series, formats)


def _read_chart(lines: list[str], n: int, kind: str, source: Source) -> int:
    """The ```chart block from line `n` on as a chart; a table that is not one of numbers is set as a table, and
    anything else as code. Returns the line after its closing fence."""
    start = n
    while n < len(lines) and not lines[n].strip().startswith("```"):
        n += 1
    body = [line for line in lines[start:n] if line.strip()]
    if body and all(line.strip().startswith("|") for line in body):
        table, _ = _read_table(body, 0)
        chart = _chart(table, kind)
        source.blocks.append(chart or table)
        if not chart:
            source.unmade.append("a chart whose table is not a header row, then categories each with one to three "
                                 "numbers (it is set as a table)")
    else:
        _read_code(lines, start, source.blocks)
        source.unmade.append("a chart block without a Markdown table in it (it is set as code)")
    return n + 1


def _pictures(bare: str) -> list[Picture]:
    """The pictures a line holds when it holds nothing else; a title in quotes after the path, and the angle brackets
    Markdown puts around a path with spaces, are not part of the path."""
    if not _PICTURES.fullmatch(bare):
        return []
    out = []
    for caption, path in _PICTURE.findall(bare):
        path = re.sub(r"\s+\"[^\"]*\"$", "", path.strip()).strip("<>").strip()
        out.append(Picture(path, _segs(caption.strip())))
    return out


def theme_of(text: str) -> str:
    """The theme the deck's front matter or its first line names ("" when there is none)."""
    front, text = designs.front_matter(text)
    if front.get("theme"):
        return front["theme"].lower()
    first = next((line.strip() for line in text.splitlines() if line.strip()), "")
    found = THEME_LINE.fullmatch(first)
    return found[1].lower() if found else ""


def _list_item(raw: str, bare: str, indents: list[int]) -> Para | None:
    """The line as a point or a numbered item, its level found from `indents` (the open list's indents, outermost
    first, kept up to date here); None when it is not a list item."""
    item = _BULLET.fullmatch(bare)
    numbered = None if item else _NUMBERED.fullmatch(bare)
    if not (item or numbered):
        return None
    indent = len(raw) - len(raw.lstrip())
    while indents and indents[-1] > indent:
        indents.pop()
    if not indents or indent > indents[-1]:
        indents.append(indent)
    level = min(len(indents) - 1, len(INDENT) - 1)
    if item:
        return Para("point", level, _segs(item[1]))
    return Para("number", level, _segs(numbered[2]), int(numbered[1]))


def parse(text: str) -> list[Source]:
    """The slides the Markdown describes."""
    slides: list[Source] = []
    now = None
    indents: list[int] = []
    # The front matter says how the deck looks, not what is on it.
    text = designs.front_matter(text)[1]
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    n = 0
    themed = bool(THEME_LINE.fullmatch(next((line.strip() for line in lines if line.strip()), "")))
    while n < len(lines):
        raw = lines[n].rstrip().replace("\t", "    ")
        bare = raw.strip()
        n += 1
        if not bare or _BREAK.fullmatch(bare):
            continue
        if themed:
            # The theme line is the first line; it says how the deck looks, not what is on it.
            themed = False
            continue
        comment = designs.DIRECTIVE.fullmatch(bare)
        if comment:
            # A slide's own choices; any other comment is the writer's note, never shown.
            if now is not None:
                now.design.update(designs.pairs(comment[1]))
            continue
        heading = _HEADING.fullmatch(bare)
        if heading and len(heading[1]) <= 2:
            now = Source(_segs(heading[2].rstrip("# ").strip()))
            slides.append(now)
            indents = []
            continue
        item = _BULLET.fullmatch(bare)
        pictures = _pictures(item[1] if item else bare)
        if now is None:
            # Text before the first heading: its first plain line is the title of the slide it makes.
            titled = not (heading or pictures or bare.startswith(("|", ">", "```")) or item
                          or _NUMBERED.fullmatch(bare))
            now = Source(_segs(bare) if titled else [])
            slides.append(now)
            if titled:
                continue
        chart = _CHART.fullmatch(bare)
        if not pictures and _PICTURE.search(bare):
            now.unmade.append("a picture inside a line of text (only a picture on a line of its own is placed; its "
                              "caption is kept as text)")
        if pictures:
            now.blocks.extend(pictures)
        elif chart:
            kind = (chart[1] or "bar").lower()
            n = _read_chart(lines, n, kind if kind in CHART_KINDS else "bar", now)
            indents = []
        elif bare.startswith("```"):
            n = _read_code(lines, n, now.blocks)
        elif bare.startswith("|"):
            table, n = _read_table(lines, n - 1)
            now.blocks.append(table)
            indents = []
        elif bare.startswith(">"):
            now.notes.append(_segs(bare.lstrip(">").strip()))
        elif item := _list_item(raw, bare, indents):
            now.blocks.append(item)
        elif heading:
            indents = []
            now.blocks.append(Para("head", 0, _segs(heading[2].rstrip("# ").strip())))
        else:
            indents = []
            now.blocks.append(Para("line", 0, _segs(bare)))
    return slides


# ---------------------------------------------------------------- measuring

# An ambiguous character counts as wide too: a Chinese font draws it full width.
_WIDE = "WFA"
# How much wider the deck's Latin typeface runs than Segoe UI (design.FONTS), while a deck is measured (pptx.py).
LATIN = ContextVar("latin", default=1.0)


def units(text: str) -> float:
    """The text's width in half-ems of the deck's typeface: an East Asian character two, any other one, widened
    for a typeface wider than Segoe UI."""
    wide = text_width(text, _WIDE) - len(text)
    return wide * 2 + (len(text) - wide) * LATIN.get()


def lines(text: str, size: float, width: float) -> int:
    """How many lines `text` at `size` pt takes in a box `width` pt wide."""
    per_line = max(1, int(width * FILL / (size / 2)))
    return max(1, math.ceil(units(text) / per_line))


def para_size(para: Para, size: int) -> int:
    """The size a paragraph is set at on a slide whose points are `size`: a sub-point two smaller."""
    return size if para.level == 0 else max(size - 2, 12)


def text_height(paras: list[Para], size: int, width_in: float) -> float:
    """The points that paragraphs set at `size` take in a text box `width_in` inches wide."""
    total = 0.0
    for para in paras:
        own = para_size(para, size)
        indent = INDENT[para.level] if para.kind in ("point", "number") else 0
        width = (width_in - 2 * INSET[0] - indent) * 72
        total += lines(plain(para.segs), own, width) * own * LINE + SPACE_BEFORE[para.level > 0]
    return total


def room(height_in: float) -> float:
    """The points of text a box `height_in` inches high holds inside its margins."""
    return (height_in - 2 * INSET[1]) * 72


def column_widths(table: Table, total: int) -> list[int]:
    """Column widths in EMU, in proportion to what each column holds, within bounds so no column is starved."""
    weights = [min(max(max(text_width(plain(row[c]), _WIDE) for row in table.rows), 6), 40)
               for c in range(len(table.align))]
    widths = [int(total * w / sum(weights)) for w in weights]
    widths[-1] = total - sum(widths[:-1])
    return widths


def row_heights(table: Table, size: int, total: int) -> list[float]:
    """Each row's height in points at `size`, in a table `total` EMU wide."""
    widths = column_widths(table, total)
    out = []
    for row in table.rows:
        tallest = max(lines(plain(cell), size, (Emu(w).inches - 2 * CELL[0]) * 72)
                      for cell, w in zip(row, widths))
        out.append(tallest * size * LINE + 2 * CELL[1] * 72)
    return out


# ---------------------------------------------------------------- fitting slides

def _cut(segs: list[Seg], start: int, end: int) -> list[Seg]:
    """The characters start..end of the line, each stretch keeping its look."""
    out, at = [], 0
    for seg in segs:
        a, b = max(start - at, 0), min(end - at, len(seg.text))
        if a < b:
            out.append(Seg(seg.text[a:b], seg.bold, seg.italic, seg.code, seg.link))
        at += len(seg.text)
    return out


def _split_para(para: Para, size: int, width_in: float, height: float) -> list[Para]:
    """A paragraph too long for a whole slide, as pieces that each fit: cut after sentences where it can be,
    and between characters where one sentence alone is too long."""
    text = plain(para.segs)
    ends = [m.end() for m in _SENTENCE_END.finditer(text)] + [len(text)]

    def fits(a: int, b: int) -> bool:
        return text_height([Para(para.kind, para.level, _cut(para.segs, a, b))], size, width_in) <= height

    pieces, start = [], 0
    while start < len(text):
        end = start
        for stop in ends:
            if stop > end and fits(start, stop):
                end = stop
            elif stop > end:
                break
        if end == start:
            end = start + 1
            while end < len(text) and fits(start, end + 1):
                end += 1
        pieces.append(Para(para.kind, para.level, _cut(para.segs, start, end), para.number))
        start = end
        while start < len(text) and text[start] == " ":
            start += 1
    return pieces


def fit_text(paras: list[Para], width_in: float, height_in: float) -> list[tuple[list[Para], int]]:
    """The paragraphs as slides' worth, each with the size it is set at (see the module's rule)."""
    space = room(height_in)
    for size in BODY_SIZES:
        if text_height(paras, size, width_in) <= space:
            return [(paras, size)]
    queue = []
    for para in paras:
        queue.extend(_split_para(para, BODY_PACKED, width_in, space)
                     if text_height([para], BODY_PACKED, width_in) > space else [para])
    chunks, chunk = [], []
    while queue:
        para = queue.pop(0)
        if not chunk or text_height([*chunk, para], BODY_PACKED, width_in) <= space:
            chunk.append(para)
            continue
        # A sub-point does not start a slide: its parent and earlier siblings move along with it, as long as
        # something is left behind.
        carry = []
        if para.level > 0:
            back = len(chunk)
            while back > 0 and chunk[back - 1].level > 0:
                back -= 1
            if back > 1:
                carry, chunk = chunk[back - 1:], chunk[:back - 1]
        chunks.append(chunk)
        chunk = []
        queue[:0] = [*carry, para]
    chunks.append(chunk)
    return [(c, BODY_PACKED) for c in chunks]


def fit_table(table: Table, total: int, height_in: float) -> list[tuple[Table, int]]:
    """The table as slides' worth, each with the size it is set at (see the module's rule)."""
    space = height_in * 72
    for size in TABLE_SIZES:
        if sum(row_heights(table, size, total)) <= space:
            return [(table, size)]
    heights = row_heights(table, TABLE_PACKED, total)
    parts, rows, used = [], [], heights[0]
    for row, height in zip(table.rows[1:], heights[1:]):
        if rows and used + height > space:
            parts.append(rows)
            rows, used = [], heights[0]
        rows.append(row)
        used += height
    parts.append(rows)
    return [(Table([table.rows[0], *part], table.align), TABLE_PACKED) for part in parts]


@dataclass
class Row:
    """One paragraph of a look's text, with everything it is set with, so it is measured as it is drawn."""
    segs: list[Seg]
    size: float
    bold: bool = False
    color: str = "tx1"
    before: float = 0          # points of space before it
    bullet: bool = False       # a point: bulleted and indented as one, at `level`
    level: int = 0
    unit: str = ""             # a number's unit, written after it on its line at UNIT of its size
    align: str = "l"
    font: str = ""


# A number's unit beside it, as a share of the number's size [own choice: the approved mock's 17 px beside 40 px].
UNIT = 0.45


def row_width(row: Row) -> float:
    """The points a row of a number and its unit takes on its one line."""
    return (units(plain(row.segs)) * row.size + units(row.unit) * row.size * UNIT) / 2


def row_lines(row: Row, width_in: float) -> int:
    """The lines a row takes in a text area `width_in` inches wide (inside its margins); a number and its unit, when
    they do not fit on one, are counted as two."""
    width = (width_in - (INDENT[row.level] if row.bullet else 0)) * 72
    if row.unit:
        return 1 if row_width(row) <= width * FILL else 2
    return lines(plain(row.segs), row.size, width)


def rows_height(rows: list[Row], width_in: float) -> float:
    """The points rows take in a text area `width_in` inches wide (inside its margins)."""
    return sum(row.before + row_lines(row, width_in) * row.size * LINE for row in rows)


@dataclass
class Box:
    """One thing a look draws, at (left, top, width, height) in inches: "text" (rows in a text box), "paras" (slide
    text in a text box), "body" (slide text in the layout's body), "card" (rows on a rounded card, with a coloured
    rule along its top when `rule` names a colour), "circle" (rows in a circle), "line" (from its left to its right
    edge, at its top), "chart" or "picture"."""
    kind: str
    at: tuple
    rows: list[Row] = field(default_factory=list)
    paras: list[Para] = field(default_factory=list)
    size: int = 0
    fill: str = ""
    rule: str = ""
    pad: tuple = (0.0, 0.0)
    anchor: str = "t"


@dataclass
class Look:
    """How a slide of one shape is drawn (deck_looks.py): its boxes in drawing order, the chart or picture it shows,
    the layout it is made on, and the slide's own background when it has one."""
    kind: str
    boxes: list[Box]
    chart: Chart | None = None
    picture: Picture | None = None
    layout: str = "Title Only"
    background: str = ""


@dataclass
class Page:
    """One slide to make: a title, text above a table, the table, text below it, and the sizes they take; or a title
    and a look. A slide that holds all of its text or table is centred in the body; one of several it is continued
    over (`continued`) starts at the body's top, where the one before it left off."""
    title: list[Seg]
    before: list[Para] = field(default_factory=list)
    table: Table | None = None
    after: list[Para] = field(default_factory=list)
    text_size: int = BODY_SIZES[0]
    table_size: int = TABLE_SIZES[0]
    look: Look | None = None
    continued: bool = False


def _text_pages(title: list[Seg], paras: list[Para], width_in: float, height_in: float) -> list[Page]:
    """Text as the slides it takes."""
    chunks = fit_text(paras, width_in, height_in) if paras else []
    return [Page(title, chunk, text_size=size, continued=len(chunks) > 1) for chunk, size in chunks]


def _chart_pages(title: list[Seg], before: list[Para], chart: Chart, after: list[Para]) -> list[Page]:
    """A chart with the text written around it beside it, at the largest size at which that text fits there;
    otherwise the chart takes the body and the text is set before and after it on slides of its own."""
    text = before + after
    left, top, width, height = BODY
    if text:
        side = width - CHART_BESIDE - GUTTER
        for size in BODY_SIZES:
            if text_height(text, size, side) <= room(height):
                return [Page(title, look=Look("chart", [
                    Box("chart", (left, top, CHART_BESIDE, height)),
                    Box("paras", (left + CHART_BESIDE + GUTTER, top, side, height), paras=text, size=size,
                        anchor="ctr")],
                    chart=chart))]
    return [*_text_pages(title, before, width, height), Page(title, look=Look("chart", [Box("chart", BODY)], chart=chart)),
            *_text_pages(title, after, width, height)]


def pages(source: Source) -> list[Page]:
    """The slides one written slide becomes: one table or chart to a slide, and long content continued."""
    # (text before, table, text after): text goes with the table after it, and text after the last table with that.
    groups, text = [], []
    for block in source.blocks:
        if isinstance(block, (Table, Chart)):
            groups.append((text, block, []))
            text = []
        else:
            text.append(block)
    if text and groups:
        groups[-1] = (groups[-1][0], groups[-1][1], text)
    elif text:
        groups.append((text, None, []))
    width_in, height_in = BODY[2], BODY[3]
    total = Inches(width_in)
    out = []
    for before, table, after in groups:
        if table is None:
            out.extend(_text_pages(source.title, before, width_in, height_in))
            continue
        if isinstance(table, Chart):
            out.extend(_chart_pages(source.title, before, table, after))
            continue
        page = _together(source.title, before, table, after)
        if page:
            out.append(page)
            continue
        out.extend(_text_pages(source.title, before, width_in, height_in))
        parts = fit_table(table, total, height_in)
        out.extend(Page(source.title, table=part, table_size=size, continued=len(parts) > 1) for part, size in parts)
        out.extend(_text_pages(source.title, after, width_in, height_in))
    return out


def _together(title: list[Seg], before: list[Para], table: Table, after: list[Para]) -> Page | None:
    """Text and a table on one slide, at the largest pair of sizes at which all of it fits; None if it does not."""
    width_in, space = BODY[2], BODY[3] * 72
    total = Inches(width_in)
    for text_size, table_size in TOGETHER:
        used = sum(row_heights(table, table_size, total))
        for paras in (before, after):
            if paras:
                used += text_height(paras, text_size, width_in) + 2 * INSET[1] * 72 + GAP * 72
        if used <= space:
            return Page(title, before, table, after, text_size, table_size)
    return None


def title_size(segs: list[Seg], box: tuple, sizes: tuple) -> int:
    """The largest size at which the title fits its box; the smallest when none does."""
    width, space = (box[2] - 2 * INSET[0]) * 72, room(box[3])
    for size in sizes:
        if lines(plain(segs), size, width) * size * LINE <= space:
            return size
    return sizes[-1]

