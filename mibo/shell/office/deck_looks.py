"""How a written slide is drawn, chosen from the shape of its Markdown so the model is told nothing about it, and
where each part goes (pptx.py draws it). Every look is measured first and taken only when all of it fits.

A slide of text alone (no table, chart or picture) is tried for these looks, in this order:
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

from . import text_width
from .deck_layout import (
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
from .deck_theme import MUTED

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

_SEPARATORS = " 　：:—–-·、"
# A number and its unit leading a point, then a colon or a space before what it counts.
_STAT = re.compile(r"\s*([+\-−]?[¥$€£]?\d[\d,]*(?:\.\d+)?)\s*([%‰]|[^\s\d:：,，。;；、*]{1,3})?\s*(?:[:：]|\s)\s*(\S.*)")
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


def _stats(paras: list[Para]) -> Look | None:
    run = _list_run(paras, "point")
    if not run or not 2 <= len(run[1]) <= 4:
        return None
    before, groups, after = run
    leads = [_number_lead(item.segs) for item, _ in groups]
    if not all(leads):
        return None

    def build(tier: tuple) -> list:
        number, label, note = tier
        # A unit in words stands a space apart from its number, as a percent sign does not.
        return [([Row([Seg(value)], number, bold=True, color="tx2", unit=unit if unit[:1] in "%‰" else f" {unit}"),
                  Row(counted, label, bold=True, before=6), *(Row(s.segs, note, color=MUTED, before=4) for s in subs)],
                 ["number", "head", *["note"] * len(subs)], "bg2", RULES[n])
                for n, ((_, subs), (value, unit, counted)) in enumerate(zip(groups, leads))]
    return _card_row("stats", before, after, STATS, build)


def _cards(paras: list[Para]) -> Look | None:
    run = _list_run(paras, "point")
    if not run or not 2 <= len(run[1]) <= 4:
        return None
    before, groups, after = run
    leads = [_bold_lead(item.segs) for item, _ in groups]
    # A point all in bold has no lead: the card would be a heading alone.
    if not all(lead and (lead[1] or subs) for lead, (_, subs) in zip(leads, groups)):
        return None

    def build(tier: tuple) -> list:
        head, text, note = tier
        out = []
        for n, ((_, subs), (lead, rest)) in enumerate(zip(groups, leads)):
            rows = [Row(lead, head, bold=True, color="tx2")] + ([Row(rest, text, before=6)] if rest else [])
            rows += [Row(s.segs, note, color=MUTED, before=4) for s in subs]
            out.append((rows, ["head", *(["text"] if rest else []), *["note"] * len(subs)], "bg2", RULES[n]))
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


def _steps(paras: list[Para]) -> Look | None:
    run = _list_run(paras, "number")
    if not run or not 3 <= len(run[1]) <= 5:
        return None
    before, groups, after = run
    parts = [_step_parts(item.segs) for item, _ in groups]
    column = WIDTH / len(groups)
    width = column - GUTTER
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
        last = len(groups) - 1
        lines = [Box("line", (LEFT + n * column + CIRCLE, top + CIRCLE / 2, column - CIRCLE, 0), fill="accent3")
                 for n in range(last)]
        circles = [Box("circle", (LEFT + n * column, top, CIRCLE, CIRCLE),
                       [Row([Seg(str(item.number))], STEP_NUMBER, bold=True,
                            color="on_highlight" if n == last else "on_primary", align="c")],
                       fill="accent2" if n == last else "accent1", anchor="ctr")
                   for n, (item, _) in enumerate(groups)]
        words = [Box("text", (LEFT + n * column, top + CIRCLE + STEP_GAP, width, rows_height(rows, width) / 72), rows)
                 for n, rows in enumerate(texts)]
        return Look("steps", boxes + lines + circles + words)
    return None


def _columns(paras: list[Para]) -> Look | None:
    heads = [n for n, p in enumerate(paras) if p.kind == "head"]
    if not 2 <= len(heads) <= 3 or any(p.kind != "line" for p in paras[:heads[0]]):
        return None
    groups = []
    for k, start in enumerate(heads):
        body = paras[start + 1:heads[k + 1] if k + 1 < len(heads) else len(paras)]
        if not any(p.kind in ("point", "number") for p in body) or any(p.kind == "code" for p in body):
            return None
        groups.append((paras[start], body))

    def build(tier: tuple) -> list:
        head, point = tier
        out = []
        for heading, body in groups:
            dark = all(seg.bold for seg in heading.segs if seg.text.strip())
            ink = "bg1" if dark else "tx1"
            rows = [Row(heading.segs, head, bold=True, color="bg1" if dark else "tx2")]
            rows += [Row(p.segs, point if p.level == 0 else point - 2, color=ink, bullet=p.kind != "line",
                         level=min(p.level, 1), before=8 if p.level == 0 else 4) for p in body]
            out.append((rows, ["head"] + [""] * len(body), "tx2" if dark else "bg2", ""))
        return out
    return _card_row("columns", paras[:heads[0]], [], COLUMNS, build)


def _quote(paras: list[Para]) -> Look | None:
    if not 1 <= len(paras) <= 2 or any(p.kind != "line" for p in paras):
        return None
    full = plain(paras[0].segs)
    text = full.strip()
    close = _QUOTE_MARKS.get(text[:1])
    if not close or len(text) < 3 or not text.endswith(close):
        return None
    start = len(full) - len(full.lstrip()) + 1
    said = _cut(paras[0].segs, start, start + len(text) - 2)
    source = []
    if len(paras) == 2:
        if not plain(paras[1].segs).lstrip().startswith(("—", "--")):
            return None
        source = [Row(_lstrip(paras[1].segs, " 　—–-"), SOURCE, color=MUTED)]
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


def look(paras: list[Para]) -> Look | None:
    """The look a slide of text alone takes, or None for points (see the module's rule)."""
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


def slides(source: Source) -> list[Page]:
    """The slides one written slide becomes, each in its look; pictures that were not read are left out."""
    pictures = [b for b in source.blocks if isinstance(b, Picture) and b.size[0]]
    rest = [b for b in source.blocks if not isinstance(b, Picture)]
    text = all(isinstance(b, Para) for b in rest)
    out: list[Page] = []
    if rest and pictures and text:
        page = _beside(source.title, rest, pictures[0])
        if page:
            out, pictures = [page], pictures[1:]
    if rest and not out:
        found = look(rest) if text else None
        out = [Page(source.title, look=found)] if found else pages(Source(source.title, rest))
    return out + [_alone(source.title, picture) for picture in pictures]
