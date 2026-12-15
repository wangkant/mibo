"""How a written slide is drawn, and where each part goes (pptx.py draws it). Every look is measured first and taken
only when all of it fits.

The model designs the slide: a comment in it names its layout and what it emphasises (<!-- layout: cards,
emphasis: 2 -->; design.py), as a designer picks a layout per slide in Gamma or from PowerPoint's Designer ideas.
A named layout (LOOKS) is taken whenever the slide's text fits it, its rules below relaxed where the name settles
what the shape would have had to show (cards need no bold lead, steps may be points, a quote needs no marks); one
whose text does not fit is set as points and write_file's result says so, with what that layout needs (NEEDS).
"statement" sets one message large and is only taken by name; "points" keeps a slide as points. emphasis: n makes
the nth card or column the dark one and the nth step the one in the accent colour.

A slide that names no layout is set by its shape, as before the model could name one; a slide of text alone (no
table, chart or picture) is tried for these looks, in this order:
- number cards: 2 to 4 top-level points that each lead with a number and its unit, followed by a colon, a space or
  the end of a bold stretch ("180 people: daily footfall", "**45%** repurchase rate"); the rest is the card's label, its sub-points its notes.
- lead cards: 2 to 4 top-level points that each start with a bold stretch and say more after it or under it
  ("**Bar area**: 6 bar stools"); the bold stretch is the card's heading, its sub-points the card's notes.
- process: 3 to 5 numbered items; a bold lead, or the text before a colon, is the step's name and the rest its text,
  its sub-points its small lines; numbered circles joined by a line, the last in the accent colour.
- columns: 2 or 3 "###" headings, each followed by points; a heading written in bold is the emphasised dark card.
- quote: one paragraph in quotation marks (“…”, "…", or corner brackets), and optionally a line after it starting with — or
  ——, its source.
Plain lines before the list stand above the cards or steps and plain lines after it below, and the whole is centred
in the body. A look whose parts are longer than a card, step or quote holds (LIMITS) or that does not fit at its
smallest sizes is not taken: the slide is set as points, continued over slides as ever.

A slide with a picture and text has the text on the left and the picture filling the right part of the slide, when
the text fits there; a picture with no text, or one that did not go beside text, has a slide of its own, as large as
the body holds with its caption under it.
"""
from __future__ import annotations

import re

from mibo.shell.office import text_width
from mibo.shell.office.deck_layout import (
    BODY,
    GUTTER,
    INSET,
    SPACE_BEFORE,
    Box,
    Look,
    Page,
    Para,
    Picture,
    Row,
    Seg,
    Source,
    _cut,
    fit_text,
    pages,
    plain,
    row_lines,
    rows_height,
)
from mibo.shell.office.deck_theme import MUTED
from mibo.shell.office.design import MONEY

LEFT, TOP, WIDTH, HEIGHT = BODY
# A card: its coloured rule along the top, its inner margins, and its corner's radius [own choice: the approved
# mock's 4 px rule, 18 px margins and 10 px corners on a 656 px slide].
RULE = 0.07
CARD_PAD = (0.3, 0.25)
RADIUS = 0.15
# The rules of a row of cards in turn: the mock's teal, amber and grey, then one more.
RULES = ("accent1", "accent2", "accent3", "accent5")
# A step: its circle, the gap from it to the step's name, and its number's size [own choice: the mock's 38 px circle].
CIRCLE = 0.72
STEP_GAP = 0.22
STEP_NUMBER = 20
# Sizes tried, largest first [own choice: the approved mock's sizes at this slide's scale, then down to the body's
# smallest, 14 pt, and 12 pt for notes as for tables]: a number card's number, label and notes;
STATS = ((60, 20, 16), (54, 20, 16), (48, 18, 14), (44, 18, 14), (40, 16, 14), (36, 16, 12))
# a lead card's heading, text and notes;
CARDS = ((24, 20, 16), (22, 18, 16), (20, 18, 14), (20, 16, 14), (18, 16, 14), (18, 14, 12))
# a step's name, text and small lines;
STEPS = ((22, 18, 16), (20, 16, 14), (18, 16, 14), (18, 14, 12), (16, 14, 12))
# a column's heading and points;
COLUMNS = ((24, 20), (22, 18), (20, 16), (18, 14))
# a quote, and its source.
QUOTES = (40, 36, 32, 28, 24)
SOURCE = 18
# The quotation mark beside a quote [own choice], in Georgia, the serif Windows ships whose marks are curly.
MARK, MARK_FONT = 80, "Georgia"
CAPTION = 16  # a picture's caption [own choice]
# The most lines each part may take, past which a look is not taken [own choice]: a card's heading or label, its
# text, a note; a step's name, its text; a quote.
LIMITS = {"number": 1, "head": 2, "text": 6, "note": 2, "name": 2, "step": 4, "quote": 4}
# A picture beside text: the text on the left, the picture filling the slide's right part to its edges [own choice:
# two fifths of the slide, as the approved mock].
PICTURE_AREA = (8.0, 0.0, 13.333 - 8.0, 7.5)
PICTURE_TEXT = (LEFT, TOP, 8.0 - LEFT - GUTTER - 0.1, HEIGHT)
PICTURE_TITLE = (LEFT, 0.5, PICTURE_TEXT[2], 1.1)

# The marks a number's unit stands right after it in, with no space.
PERCENT = '%‰'
_SEPARATORS = " 　：:—–-·、"
# A number and its unit leading a point, then a colon or a space before what it counts.
_STAT = re.compile(rf"\s*([+\-−]?{MONEY}?\d[\d,]*(?:\.\d+)?)\s*([%‰]|[^\s\d:：,，。;；、*]{{1,3}})?\s*(?:[:：]|\s)\s*(\S.*)")
_QUOTE_MARKS = {"“": "”", '"': '"', "「": "」", "『": "』"}


def _lstrip(segs: list[Seg], chars: str = _SEPARATORS) -> list[Seg]:
    text = plain(segs)
    return _cut(segs, len(text) - len(text.lstrip(chars)), len(text))


def _bold_lead(segs: list[Seg]) -> tuple[list[Seg], list[Seg]] | None:
    """A point's bold lead, without the colon after it, and the rest; None when it does not start bold."""
    first = next((n for n, seg in enumerate(segs) if seg.text.strip()), None)
    if first is None or not segs[first].bold:
        return None
    lead = segs[first].text.strip().rstrip("：:").strip()
    return ([Seg(lead, bold=True)], _lstrip(segs[first + 1:])) if lead else None


def _number_lead(segs: list[Seg]) -> tuple[str, str, list[Seg]] | None:
    """A point that leads with a number: the number, its unit and what it counts."""
    text = plain(segs)
    first = next((seg for seg in segs if seg.text.strip()), None)
    found = _STAT.fullmatch(text)
    if not found and first and first.bold:
        # "**45%** repurchase rate": the bold stretch ends the number.
        found = _STAT.fullmatch(f"{first.text.strip()} {text[text.index(first.text) + len(first.text):]}")
    if not found:
        return None
    rest = _lstrip(_cut(segs, len(text) - len(found[3]), len(text)))
    return found[1], found[2] or "", rest


def _list_run(paras: list[Para], kind: str) -> tuple[list[Para], list[tuple[Para, list[Para]]], list[Para]] | None:
    """The slide's one list: plain lines before it, its top-level items of `kind` each with what is under it, and
    plain lines after it; None when the slide holds anything else."""
    start = next((n for n, p in enumerate(paras) if p.kind in ("point", "number")), None)
    if start is None or paras[start].level:
        return None
    end = start
    while end < len(paras) and paras[end].kind in ("point", "number"):
        end += 1
    around = paras[:start] + paras[end:]
    if any(p.kind not in ("line", "head") for p in around):
        return None
    groups: list[tuple[Para, list[Para]]] = []
    for para in paras[start:end]:
        if para.level == 0:
            if para.kind != kind:
                return None
            groups.append((para, []))
        else:
            groups[-1][1].append(para)
    return paras[:start], groups, paras[end:]


def _lines(paras: list[Para], size: int) -> list[Row]:
    return [Row(p.segs, size, bold=p.kind == "head", before=SPACE_BEFORE[0] if n else 0) for n, p in enumerate(paras)]


def _stacked(before: list[Para], after: list[Para], size: int, height: float) -> tuple[float, list] | None:
    """Where a look's block of `height` inches starts when the lines before and after it are set at `size` above and
    below it, the whole centred in the body; with the boxes of those lines. None when it does not fit."""
    parts = [(_lines(paras, size), rows_height(_lines(paras, size), WIDTH - 2 * INSET[0]) / 72 + 2 * INSET[1])
             for paras in (before, after)]
    total = height + sum(h + GUTTER for rows, h in parts if rows)
    if total > HEIGHT:
        return None
    top = TOP + (HEIGHT - total) / 2
    (above, above_h), (below, below_h) = parts
    block = top + (above_h + GUTTER if above else 0)
    boxes = ([Box("text", (LEFT, top, WIDTH, above_h), above, pad=INSET)] if above else []) + (
        [Box("text", (LEFT, block + height + GUTTER, WIDTH, below_h), below, pad=INSET)] if below else [])
    return block, boxes


def _too_long(rows: list[Row], width: float, limits: list[str]) -> bool:
    return any(limit and row_lines(row, width) > LIMITS[limit] for row, limit in zip(rows, limits))


def _card_row(kind: str, before: list[Para], after: list[Para], tiers: tuple, build) -> Look | None:
    """Cards side by side across the body at the largest sizes at which each part keeps within LIMITS and all of it
    fits; `build(tier)` gives each card's rows, the part of LIMITS each row keeps to, its fill and its rule."""
    for tier in tiers:
        cards = build(tier)
        width = (WIDTH - (len(cards) - 1) * GUTTER) / len(cards)
        inner = width - 2 * CARD_PAD[0]
        if any(_too_long(rows, inner, limits) for rows, limits, _, _ in cards):
            continue
        height = max(rows_height(rows, inner) / 72 + 2 * CARD_PAD[1] + (RULE if rule else 0)
                     for rows, _, _, rule in cards)
        placed = _stacked(before, after, tier[1], height)
        if not placed:
            continue
        top, boxes = placed
        return Look(kind, boxes + [
            Box("card", (LEFT + n * (width + GUTTER), top, width, height), rows, fill=fill, rule=rule, pad=CARD_PAD)
            for n, (rows, _, fill, rule) in enumerate(cards)])
    return None


def _inks(dark: bool) -> tuple[str, str, str, str]:
    """A card's fill and the colours of its heading, text and notes: the light card, or the emphasised one in the
    primary colour with its words in the background colour (deck_theme.PAIRS: bg1 on tx2)."""
    return ("tx2", "bg1", "bg1", "bg1") if dark else ("bg2", "tx2", "tx1", MUTED)


def _stats(paras: list[Para], named: bool = False, emphasis: int = 0) -> Look | None:
    run = _list_run(paras, "point")
    if not run or not 2 <= len(run[1]) <= 4:
        return None
    before, groups, after = run
    leads = [_number_lead(item.segs) for item, _ in groups]
    if not all(leads):
        return None

    def build(tier: tuple) -> list:
        number, label, note = tier
        out = []
        for n, ((_, subs), (value, unit, counted)) in enumerate(zip(groups, leads)):
            fill, head, text, small = _inks(n + 1 == emphasis)
            # A unit in words stands a space apart from its number, as a percent sign does not.
            rows = [Row([Seg(value)], number, bold=True, color=head, unit=unit if unit[:1] in PERCENT else f" {unit}"),
                    Row(counted, label, bold=True, color=text, before=6),
                    *(Row(s.segs, note, color=small, before=4) for s in subs)]
            out.append((rows, ["number", "head", *["note"] * len(subs)], fill,
                        "accent2" if n + 1 == emphasis else RULES[n]))
        return out
    return _card_row("stats", before, after, STATS, build)


def _cards(paras: list[Para], named: bool = False, emphasis: int = 0) -> Look | None:
    run = _list_run(paras, "point") or (_list_run(paras, "number") if named else None)
    if not run or not 2 <= len(run[1]) <= 4:
        return None
    before, groups, after = run
    # Asked for by name, a point without a bold lead is headed by what comes before its colon, or is its heading.
    leads = [_step_parts(item.segs) if named else _bold_lead(item.segs) for item, _ in groups]
    # A point all in bold has no lead: unasked, the card would be a heading alone.
    if not all(lead and (lead[1] or subs or named) for lead, (_, subs) in zip(leads, groups)):
        return None

    def build(tier: tuple) -> list:
        head, text, note = tier
        out = []
        for n, ((_, subs), (lead, rest)) in enumerate(zip(groups, leads)):
            fill, ink_head, ink_text, ink_note = _inks(n + 1 == emphasis)
            rows = [Row(lead, head, bold=True, color=ink_head)] + (
                [Row(rest, text, color=ink_text, before=6)] if rest else [])
            rows += [Row(s.segs, note, color=ink_note, before=4) for s in subs]
            out.append((rows, ["head", *(["text"] if rest else []), *["note"] * len(subs)], fill,
                        "accent2" if n + 1 == emphasis else RULES[n]))
        return out
    return _card_row("cards", before, after, CARDS, build)


def _step_parts(segs: list[Seg]) -> tuple[list[Seg], list[Seg]]:
    """A step's name and its text: a bold lead, or what comes before a colon, or the whole item as its name."""
    lead = _bold_lead(segs)
    if lead:
        return lead
    text = plain(segs)
    colon = re.search(r"[:：]", text)
    if colon and 0 < text_width(text[:colon.start()].strip()) <= 20:
        return _cut(segs, 0, colon.start()), _lstrip(_cut(segs, colon.end(), len(text)))
    return segs, []


def _steps(paras: list[Para], named: bool = False, emphasis: int = 0) -> Look | None:
    run = _list_run(paras, "number") or (_list_run(paras, "point") if named else None)
    if not run or not 3 <= len(run[1]) <= 5:
        return None
    before, groups, after = run
    parts = [_step_parts(item.segs) for item, _ in groups]
    column = WIDTH / len(groups)
    width = column - GUTTER
    # The step in the accent: the one the model emphasised, else the last, where the steps lead.
    lit = emphasis - 1 if 0 < emphasis <= len(groups) else len(groups) - 1
    for name, text, small in STEPS:
        texts = [[Row(head, name, bold=True, color="tx2"), *([Row(rest, text, color=MUTED, before=4)] if rest else []),
                  *(Row(s.segs, small, bold=True, color="accent1", before=6) for s in subs)]
                 for (head, rest), (_, subs) in zip(parts, groups)]
        if any(_too_long(rows, width, ["name", *(["step"] if rest else []), *["note"] * len(subs)])
               for rows, (_, rest), (_, subs) in zip(texts, parts, groups)):
            continue
        height = CIRCLE + STEP_GAP + max(rows_height(rows, width) / 72 for rows in texts)
        placed = _stacked(before, after, text, height)
        if not placed:
            continue
        top, boxes = placed
        lines = [Box("line", (LEFT + n * column + CIRCLE, top + CIRCLE / 2, column - CIRCLE, 0), fill="accent3")
                 for n in range(len(groups) - 1)]
        circles = [Box("circle", (LEFT + n * column, top, CIRCLE, CIRCLE),
                       [Row([Seg(str(item.number or n + 1))], STEP_NUMBER, bold=True,
                            color="on_highlight" if n == lit else "on_primary", align="c")],
                       fill="accent2" if n == lit else "accent1", anchor="ctr")
                   for n, (item, _) in enumerate(groups)]
        words = [Box("text", (LEFT + n * column, top + CIRCLE + STEP_GAP, width, rows_height(rows, width) / 72), rows)
                 for n, rows in enumerate(texts)]
        return Look("steps", boxes + lines + circles + words)
    return None


def _columns(paras: list[Para], named: bool = False, emphasis: int = 0) -> Look | None:
    heads = [n for n, p in enumerate(paras) if p.kind == "head"]
    if not 2 <= len(heads) <= 3 or any(p.kind != "line" for p in paras[:heads[0]]):
        return None
    groups = []
    for k, start in enumerate(heads):
        body = paras[start + 1:heads[k + 1] if k + 1 < len(heads) else len(paras)]
        if not (any(p.kind in ("point", "number") for p in body) or (named and body)) or any(
                p.kind == "code" for p in body):
            return None
        groups.append((paras[start], body))

    def build(tier: tuple) -> list:
        head, point = tier
        out = []
        for k, (heading, body) in enumerate(groups):
            dark = k + 1 == emphasis or (not emphasis and all(seg.bold for seg in heading.segs if seg.text.strip()))
            ink = "bg1" if dark else "tx1"
            rows = [Row(heading.segs, head, bold=True, color="bg1" if dark else "tx2")]
            rows += [Row(p.segs, point if p.level == 0 else point - 2, color=ink, bullet=p.kind != "line",
                         level=min(p.level, 1), before=8 if p.level == 0 else 4) for p in body]
            out.append((rows, ["head"] + [""] * len(body), "tx2" if dark else "bg2", ""))
        return out
    return _card_row("columns", paras[:heads[0]], [], COLUMNS, build)


def _said(paras: list[Para], named: bool) -> tuple[list[Seg], list[Para]] | None:
    """A quote's words without their marks, and the lines after it; asked for by name, the marks may be left out."""
    if not 1 <= len(paras) <= 2 or any(p.kind != "line" for p in paras):
        return None
    full = plain(paras[0].segs)
    text = full.strip()
    close = _QUOTE_MARKS.get(text[:1])
    if close and len(text) >= 3 and text.endswith(close):
        start = len(full) - len(full.lstrip()) + 1
        return _cut(paras[0].segs, start, start + len(text) - 2), paras[1:]
    return (paras[0].segs, paras[1:]) if named and text else None


def _quote(paras: list[Para], named: bool = False, emphasis: int = 0) -> Look | None:
    found = _said(paras, named)
    if not found:
        return None
    said, rest = found
    source = []
    if rest:
        if not named and not plain(rest[0].segs).lstrip().startswith(("—", "--")):
            return None
        source = [Row(_lstrip(rest[0].segs, " 　—–-"), SOURCE, color=MUTED)]
    left = LEFT + 1.1
    width = WIDTH - 1.1 - 0.6
    inner = width - 2 * INSET[0]
    for size in QUOTES:
        rows = [Row(said, size, bold=True, color="tx2")]
        if row_lines(rows[0], inner) > LIMITS["quote"]:
            continue
        height = rows_height(rows, inner) / 72 + 2 * INSET[1]
        source_h = rows_height(source, inner) / 72 + 2 * INSET[1] if source else 0
        total = height + (GUTTER + source_h if source else 0)
        top = TOP + (HEIGHT - total) / 2
        boxes = [Box("text", (LEFT, max(top - 0.25, TOP), 1.0, MARK * 1.35 / 72 + 2 * INSET[1]),
                     [Row([Seg("“")], MARK, color="accent1", font=MARK_FONT)], pad=INSET),
                 Box("text", (left, top, width, height), rows, pad=INSET)]
        if source:
            at = top + height + GUTTER
            boxes += [Box("line", (left + INSET[0], at + source_h / 2, 0.45, 0), fill="accent2"),
                      Box("text", (left + 0.6, at, width - 0.6, source_h), source, pad=INSET)]
        return Look("quote", boxes, background="bg2")
    return None


def _statement(paras: list[Para], named: bool = False, emphasis: int = 0) -> Look | None:
    """One message set large on the slide, with a line under it in the body's size: the slide a deck makes its point
    on (Gamma's "big text", the takeaway slide of a pitch). Only by name: its shape is any short paragraph."""
    if not named or not 1 <= len(paras) <= 2 or any(p.kind != "line" for p in paras):
        return None
    inner = WIDTH - 2 * INSET[0]
    under = [Row(paras[1].segs, SOURCE, color=MUTED)] if len(paras) == 2 else []
    for size in QUOTES:
        rows = [Row(paras[0].segs, size, bold=True, color="tx2")]
        if row_lines(rows[0], inner) > LIMITS["quote"]:
            continue
        height = rows_height(rows, inner) / 72 + 2 * INSET[1]
        under_h = rows_height(under, inner) / 72 + 2 * INSET[1] if under else 0
        top = TOP + (HEIGHT - height - (GUTTER + under_h if under else 0)) / 2
        boxes = [Box("line", (LEFT + INSET[0], top - 0.25, 0.8, 0), fill="accent2"),
                 Box("text", (LEFT, top, WIDTH, height), rows, pad=INSET)]
        if under:
            boxes.append(Box("text", (LEFT, top + height + GUTTER, WIDTH, under_h), under, pad=INSET))
        return Look("statement", boxes)
    return None


# The looks a slide of text may be set in, by the name a model gives one in a slide's <!-- layout: ... --> comment.
LOOKS = {"stats": _stats, "cards": _cards, "steps": _steps, "columns": _columns, "quote": _quote,
         "statement": _statement}
# What each named look needs, said when a slide's text cannot be set in it.
NEEDS = {"stats": "two to four points, each starting with its number",
         "cards": "two to four points",
         "steps": "three to five numbered items or points",
         "columns": "two or three ### headings, each with points or lines under it",
         "quote": "one paragraph, then optionally a line with its source",
         "statement": "one short paragraph, then optionally one line under it"}


def look(paras: list[Para], named: str = "", emphasis: int = 0) -> Look | None:
    """The look a slide of text alone takes: the one the model named for it when its text fits that look, else the
    one its shape gives (see the module's rule); None for points."""
    if named:
        return LOOKS[named](paras, True, emphasis)
    for detect in (_stats, _cards, _steps, _columns, _quote):
        found = detect(paras)
        if found:
            return found
    return None


def _beside(title: list[Seg], paras: list[Para], picture: Picture) -> Page | None:
    """Text on the left and the picture on the right, when the text fits on the left of one slide."""
    chunks = fit_text(paras, PICTURE_TEXT[2], PICTURE_TEXT[3])
    if len(chunks) > 1:
        return None
    paras, size = chunks[0]
    return Page(title, look=Look("picture", [Box("body", PICTURE_TEXT, paras=paras, size=size),
                                             Box("picture", PICTURE_AREA)], picture=picture, layout="Picture"))


def _alone(title: list[Seg], picture: Picture) -> Page:
    """A picture as large as the body holds, never stretched, its caption under it; a caption that would take more
    than a third of the body is left to the picture's alt text."""
    rows = [Row(picture.caption, CAPTION, color=MUTED, align="c")] if picture.caption else []
    caption = rows_height(rows, WIDTH - 2 * INSET[0]) / 72 + 2 * INSET[1] if rows else 0
    if caption > HEIGHT / 3:
        rows, caption = [], 0
    room = HEIGHT - (caption + 0.1 if rows else 0)
    w, h = picture.size
    scale = min(WIDTH / w, room / h)
    width, height = w * scale, h * scale
    top = TOP + (HEIGHT - height - (caption + 0.1 if rows else 0)) / 2
    boxes = [Box("picture", (LEFT + (WIDTH - width) / 2, top, width, height))]
    if rows:
        boxes.append(Box("text", (LEFT, top + height + 0.1, WIDTH, caption), rows, pad=INSET))
    return Page(title, look=Look("alone", boxes, picture=picture))


def layout_of(source: Source) -> tuple[str, int]:
    """The layout a slide's own comment names and the card or step it emphasises (0 for none); a layout this deck
    does not have is said in the slide's notes for write_file's result."""
    name = source.design.get("layout", "").strip().lower()
    try:
        emphasis = int(source.design.get("emphasis", "0") or 0)
    except ValueError:
        emphasis = 0
    known = (*LOOKS, "points", "picture", "full-picture", "cover", "section")
    if name and name not in known:
        source.unmade.append(f"layout: {name} is not one of {', '.join(known)} (the slide is set by its shape)")
        name = ""
    return name, emphasis


def slides(source: Source) -> list[Page]:
    """The slides one written slide becomes, each in its look; pictures that were not read are left out. A layout
    the model named is taken when the slide's text fits it; when it does not, the slide is set as points and that
    is said (Source.unmade), so the model can write it again."""
    named, emphasis = layout_of(source)
    pictures = [b for b in source.blocks if isinstance(b, Picture) and b.size[0]]
    rest = [b for b in source.blocks if not isinstance(b, Picture)]
    text = all(isinstance(b, Para) for b in rest)
    title = plain(source.title) or "untitled"
    out: list[Page] = []
    if rest and pictures and text and named != "full-picture" and named not in LOOKS:
        page = _beside(source.title, rest, pictures[0])
        if page:
            out, pictures = [page], pictures[1:]
        elif named == "picture":
            source.unmade.append(f"slide “{title}”: its text is too long to stand beside its picture, so the "
                                 "picture has a slide of its own")
    if rest and not out:
        found = None
        if named in LOOKS:
            found = look(rest, named, emphasis) if text else None
            if not found:
                source.unmade.append(f"slide “{title}”: layout {named} needs {NEEDS[named]}, short enough to fit; "
                                     "it is set as points")
        elif named != "points" and text:
            found = look(rest)
        out = [Page(source.title, look=found)] if found else pages(Source(source.title, rest))
    return out + [_alone(source.title, picture) for picture in pictures]
