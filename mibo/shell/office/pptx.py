"""PowerPoint decks: made from Markdown the model writes, and changed by exact replacement.

The model designs the deck (design.py): its front matter gives the colours, typefaces and whether title slides are
dark, and each slide's comment its layout and emphasis; code draws, measures and fits what it chose, and makes every
text readable on what it sits on. deck_layout.py reads the Markdown and shares it out over slides so nothing runs
off one, deck_looks.py lays out each slide in the look named for it (or the one its shape gives); this module sets
it. A slide named a cover (or, unnamed, the first slide with no more than two short plain lines and a picture under
its title) is a cover, and a slide named a section (or a later slide with a title and nothing else) is a divider.
write_file's result gives back the design and each slide's layout (outline), as the agents that make decks check
what they made before they hand it over (Anthropic's pptx skill renders thumbnails to check).

Every deck is built on a theme of its own (deck_theme.py: slate, warm, plain, or the model's own): 16:9, its
typefaces (Segoe UI, and for East Asian text the face of its language beside it, unless the design names others),
and five layouts (cover, content, section, picture, title only) that share one title position, one margin and one
slide-number mark. Each run of text is marked with its language as PowerPoint marks what is typed
(design.language). Text stays in placeholders and text boxes, cards and steps are shapes, tables are real tables,
charts are PowerPoint's own with their numbers in an embedded workbook, and pictures are pictures, so the deck is
edited in PowerPoint like any other.
"""
from __future__ import annotations

import copy
import io
import re
import unicodedata
import zipfile
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import replace

from lxml import etree
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION, XL_MARKER_STYLE, XL_TICK_MARK
from pptx.enum.dml import MSO_THEME_COLOR
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE, MSO_SHAPE_TYPE, PP_PLACEHOLDER
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.exc import PackageNotFoundError
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml import parse_xml
from pptx.oxml.ns import nsdecls, qn
from pptx.text.text import _Run
from pptx.util import Emu, Inches, Pt

from mibo.shell.office import deck_media
from mibo.shell.office import design as designs
from mibo.shell.office.deck_layout import (
    BODY,
    BODY_SIZES,
    CELL,
    GAP,
    INDENT,
    INSET,
    LATIN,
    LINE,
    SPACE_BEFORE,
    UNIT,
    Box,
    Chart,
    Page,
    Para,
    Picture,
    Row,
    Seg,
    Source,
    Table,
    column_widths,
    lines,
    para_size,
    parse,
    plain,
    room,
    row_heights,
    text_height,
    theme_of,
    title_size,
)
from mibo.shell.office.deck_looks import PICTURE_AREA, PICTURE_TEXT, PICTURE_TITLE, RADIUS, RULE, slides
from mibo.shell.office.deck_theme import DEFAULT, GIVEN, MUTED, THEMES, Theme, designed, resolve

# ---------------------------------------------------------------- the theme

PALETTE = THEMES[DEFAULT].slots
# The typefaces a deck with no design of its own is set in.
HEAD_FONT, BODY_FONT = THEMES[DEFAULT].fonts
CODE_FONT = "Consolas"
# The languages of the deck being made, while it is made (make): each run is marked with one of them (_write).
_LANG: ContextVar[designs.Language] = ContextVar("lang", default=designs.UNSAID)
# The theme's script fonts (a:font, named by ISO 15924 script codes) by the language each is for.
_SCRIPTS = {"Hans": "zh-Hans", "Hant": "zh-Hant", "Jpan": "ja", "Hang": "ko"}

WIDE, HIGH = Emu(12192000), Emu(6858000)  # 13.333 in by 7.5 in
# Where things sit, in inches: left, top, width, height.
TITLE = (0.7, 0.5, 11.933, 1.1)
NUMBER = (12.18, 6.88, 0.5, 0.32)
DOT = (12.03, 6.985, 0.11, 0.11)
# On the picture layout the number and its dot stand left of the picture.
PICTURE_NUMBER = (PICTURE_AREA[0] - 0.62, 6.88, 0.5, 0.32)
PICTURE_DOT = (PICTURE_AREA[0] - 0.77, 6.985, 0.11, 0.11)
# The cover's text keeps left of its panel, the part of the cover a picture fills.
COVER_TITLE = (0.9, 1.9, PICTURE_AREA[0] - 0.9 - 0.5, 2.3)
COVER_SUB = (0.9, 4.4, COVER_TITLE[2], 1.5)
# The short accent bar above the cover's title, and the gaps under it and under the title [own choice: the approved
# mock's 44 by 5 px bar].
COVER_BAR = (0.6, 0.08)
COVER_GAPS = (0.3, 0.15)
COVER_RING = (PICTURE_AREA[0] + (PICTURE_AREA[2] - 3.6) / 2, (7.5 - 3.6) / 2, 3.6, 3.6)
# On the ring, up and to the left of its centre.
COVER_DOT = (COVER_RING[0] + 1.8 - 1.8 * 0.7071 - 0.14, COVER_RING[1] + 1.8 - 1.8 * 0.7071 - 0.14, 0.28, 0.28)
SECTION_NO = (0.9, 1.5, 4.0, 1.3)
SECTION_TITLE = (0.9, 2.9, 7.4, 2.6)
RING = (8.55, 1.6, 4.3, 4.3)
RING_DOT = (9.04, 2.09, 0.28, 0.28)  # on the ring, up and to the left of its centre

TITLE_SIZES = (32, 28, 24, 20)
COVER_SIZES = (40, 36, 32, 28)
SUB_SIZES = (20, 18, 16)
# A chart's text [own choice: the body's smallest size for categories and the legend, the table's for labels]; the
# colour of each series in turn and of a pie's slices; the room between bars as a share of a bar (PowerPoint's own
# is 219%; the approved mock's bars are wider) and a line series' width [own choice].
CHART_TEXT, CHART_LABELS = 14, 12
SERIES = ("accent1", "accent2", "accent3")
SLICES = ("accent1", "accent2", "accent3", "accent5", "accent6")
GAP_WIDTH = 80
LINE_WIDTH = 2.5
STEP_LINE = 2.25  # the line joining steps' circles [own choice: the mock's 2 px]

# A table cell that is a number, set right: a currency sign before it, a percent sign or a unit of up to three
# letters of any script after it [own choice: three].
_NUMERIC = re.compile(rf"[+\-−]?{designs.MONEY}?\d[\d,]*(\.\d+)?\s*([%‰]|[^\W\d_]{{1,3}})?")
_SCHEME = {"tx1": MSO_THEME_COLOR.TEXT_1, "tx2": MSO_THEME_COLOR.TEXT_2, "bg1": MSO_THEME_COLOR.BACKGROUND_1,
           "bg2": MSO_THEME_COLOR.BACKGROUND_2,
           **{f"accent{n}": getattr(MSO_THEME_COLOR, f"ACCENT_{n}") for n in range(1, 7)}}


# ---------------------------------------------------------------- the deck's frame

def _xfrm(shape, box: tuple) -> None:
    shape.left, shape.top, shape.width, shape.height = (Inches(v) for v in box)


def _style(placeholder, anchor: str, size: int, color: str, bold: bool = False, align: str = "l",
           font: str = "+mn") -> None:
    """The placeholder's look as its layout gives it: anchoring, alignment, size, color and weight of level 1."""
    body = placeholder._element.txBody
    pr = body.find(qn("a:bodyPr"))
    pr.attrib.clear()
    pr.set("wrap", "square")
    pr.set("anchor", anchor)
    old = body.find(qn("a:lstStyle"))
    style = parse_xml(
        f'<a:lstStyle {nsdecls("a")}><a:lvl1pPr marL="0" indent="0" algn="{align}">'
        f'<a:spcBef><a:spcPts val="0"/></a:spcBef><a:buNone/>'
        f'<a:defRPr sz="{size * 100}" b="{int(bold)}" cap="none">{_fill(color)}'
        f'<a:latin typeface="{font}-lt"/><a:ea typeface="{font}-ea"/></a:defRPr></a:lvl1pPr></a:lstStyle>')
    body.replace(old, style)


def _fill(color: str) -> str:
    """A solidFill of a scheme color ("tx2") or a scheme color softened ("tx1/60")."""
    if "/" in color:
        name, keep = color.split("/")
        return (f'<a:solidFill><a:schemeClr val="{name}"><a:lumMod val="{int(keep) * 1000}"/>'
                f'<a:lumOff val="{(100 - int(keep)) * 1000}"/></a:schemeClr></a:solidFill>')
    return f'<a:solidFill><a:schemeClr val="{color}"/></a:solidFill>'


def _level(n: int, size: int, color: str, bullet: str, bullet_color: str) -> str:
    left = Inches(INDENT[min(n, len(INDENT) - 1)])
    hang = Inches(INDENT[0]) if n == 0 else Inches(INDENT[1] - INDENT[0])
    before = SPACE_BEFORE[n > 0] * 100
    return (f'<a:lvl{n + 1}pPr marL="{left}" indent="{-hang}" algn="l" defTabSz="457200" rtl="0" eaLnBrk="1" '
            f'latinLnBrk="0" hangingPunct="1"><a:lnSpc><a:spcPct val="100000"/></a:lnSpc>'
            f'<a:spcBef><a:spcPts val="{before}"/></a:spcBef><a:buClr><a:schemeClr val="{bullet_color}"/></a:buClr>'
            f'<a:buFont typeface="Arial"/><a:buChar char="{bullet}"/>'
            f'<a:defRPr sz="{size * 100}" kern="1200">{_fill(color)}<a:latin typeface="+mn-lt"/>'
            f'<a:ea typeface="+mn-ea"/><a:cs typeface="+mn-cs"/></a:defRPr></a:lvl{n + 1}pPr>')


def _master_styles(master) -> None:
    styles = master._element.find(qn("p:txStyles"))
    title = parse_xml(
        f'<p:titleStyle {nsdecls("a", "p")}><a:lvl1pPr algn="l" defTabSz="457200" rtl="0" eaLnBrk="1" '
        f'latinLnBrk="0" hangingPunct="1"><a:lnSpc><a:spcPct val="100000"/></a:lnSpc><a:spcBef><a:spcPct val="0"/>'
        f'</a:spcBef><a:buNone/><a:defRPr sz="{TITLE_SIZES[0] * 100}" b="1" kern="1200">{_fill("tx2")}'
        f'<a:latin typeface="+mj-lt"/><a:ea typeface="+mj-ea"/><a:cs typeface="+mj-cs"/></a:defRPr></a:lvl1pPr>'
        f'</p:titleStyle>')
    top = BODY_SIZES[0]
    levels = [_level(0, top, "tx1", "•", "accent1")] + [
        _level(n, top - 2, "tx1/75", "–" if n % 2 else "•", "accent3") for n in range(1, 9)]
    body = parse_xml(f'<p:bodyStyle {nsdecls("a", "p")}>{"".join(levels)}</p:bodyStyle>')
    styles.replace(styles.find(qn("p:titleStyle")), title)
    styles.replace(styles.find(qn("p:bodyStyle")), body)


def _retheme(part, theme: Theme) -> None:
    """The theme part with this deck's colors and fonts: East Asian text in the deck's East Asian face when it has
    one, and each East Asian script's own face for text the deck marks with that language (the theme's script fonts,
    which Office's themes fill and PowerPoint picks by a run's language)."""
    a = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    root = etree.fromstring(part.blob)
    root.set("name", "Mibo")
    scheme = root.find(f".//{a}clrScheme")
    scheme.set("name", f"Mibo {theme.name.title()}")
    for name, value in theme.slots.items():
        slot = scheme.find(a + name)
        for child in list(slot):
            slot.remove(child)
        etree.SubElement(slot, a + "srgbClr", val=value)
    fonts = root.find(f".//{a}fontScheme")
    fonts.set("name", "Mibo")
    for tag, latin in (("majorFont", theme.fonts[0]), ("minorFont", theme.fonts[1])):
        holder = fonts.find(a + tag)
        holder.find(a + "latin").set("typeface", latin)
        holder.find(a + "ea").set("typeface", theme.east)
        for script in holder.findall(a + "font"):
            if script.get("script") in _SCRIPTS:
                script.set("typeface", designs.EAST_FACES[_SCRIPTS[script.get("script")]].deck)
    part._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def _mark(layout, name: str, box: tuple, fill: str = "", line: str = "", shape: str = "ellipse") -> None:
    """A circle (or another preset `shape`) drawn on the layout, so it is part of the frame and not of any slide's
    content: filled with a scheme color, or outlined in one ("accent4/40" is that color at 40% opacity)."""
    tree = layout.shapes._spTree
    ids = [int(e.get("id")) for e in tree.iter(qn("p:cNvPr"))]
    x, y, w, h = (Inches(v) for v in box)

    def color(spec: str) -> str:
        name, _, alpha = spec.partition("/")
        inner = f'<a:alpha val="{int(alpha) * 1000}"/>' if alpha else ""
        return f'<a:solidFill><a:schemeClr val="{name}">{inner}</a:schemeClr></a:solidFill>'

    sp = parse_xml(
        f'<p:sp {nsdecls("a", "p")}><p:nvSpPr><p:cNvPr id="{max(ids) + 1}" name="{name}"/><p:cNvSpPr/><p:nvPr/>'
        f'</p:nvSpPr><p:spPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{w}" cy="{h}"/></a:xfrm>'
        f'<a:prstGeom prst="{shape}"><a:avLst/></a:prstGeom>{color(fill) if fill else "<a:noFill/>"}'
        f'<a:ln w="{Pt(1.5)}">{color(line) if line else "<a:noFill/>"}</a:ln></p:spPr></p:sp>')
    # Drawn first, so it sits behind the placeholders.
    tree.insert(2, sp)


def _masters(deck, theme: Theme) -> None:
    """The slide master and the notes master in this deck's theme, their placeholders where the layouts put them."""
    master = deck.slide_master
    _retheme(master.part.part_related_by(RT.THEME), theme)
    _retheme(deck.notes_master.part.part_related_by(RT.THEME), theme)
    _master_styles(master)
    spots = {PP_PLACEHOLDER.TITLE: TITLE, PP_PLACEHOLDER.BODY: BODY, PP_PLACEHOLDER.SLIDE_NUMBER: NUMBER,
             PP_PLACEHOLDER.DATE: (0.7, 6.88, 3.0, 0.32), PP_PLACEHOLDER.FOOTER: (4.5, 6.88, 4.3, 0.32)}
    for placeholder in master.placeholders:
        _xfrm(placeholder, spots[placeholder.placeholder_format.type])
    _style(master.placeholders[0], "t", TITLE_SIZES[0], "tx2", bold=True, font="+mj")
    # The slide image on a notes page, shaped like the slide.
    for placeholder in deck.notes_master.placeholders:
        if placeholder.placeholder_format.type == PP_PLACEHOLDER.SLIDE_IMAGE:
            _xfrm(placeholder, (0.75, 0.75, 6.0, 3.375))


def _frame(name: str, layout, theme: Theme) -> None:
    """A kept layout named, without the date and footer (and the slide number on the cover and section slides),
    and its marks: the cover's panel and ring, the section's ring, the dot beside every other slide's number."""
    layout._element.cSld.set("name", name)
    framed = name in ("Cover", "Section")
    for placeholder in list(layout.placeholders):
        kind = placeholder.placeholder_format.type
        if kind in (PP_PLACEHOLDER.DATE, PP_PLACEHOLDER.FOOTER) or (kind == PP_PLACEHOLDER.SLIDE_NUMBER and framed):
            _drop(placeholder)
        elif kind == PP_PLACEHOLDER.SLIDE_NUMBER:
            _xfrm(placeholder, PICTURE_NUMBER if name == "Picture" else NUMBER)
            _style(placeholder, "ctr", 11, MUTED)
    if framed and theme.dark:
        layout.background.fill.solid()
        layout.background.fill.fore_color.theme_color = MSO_THEME_COLOR.TEXT_2
    # Each mark goes under the ones before it, so the last drawn here is the lowest.
    if name == "Cover":
        _mark(layout, "Dot", COVER_DOT, fill="accent2")
        _mark(layout, "Ring", COVER_RING, line=theme.ring)
        _mark(layout, "Panel", PICTURE_AREA, fill=theme.panel, shape="rect")
    elif name == "Section":
        _mark(layout, "Dot", RING_DOT, fill="accent2")
        _mark(layout, "Ring", RING, line="accent4/45" if theme.dark else "accent3/45")
    else:
        _mark(layout, "Dot", PICTURE_DOT if name == "Picture" else DOT, fill="accent2")


def _layouts(deck, theme: Theme) -> dict:
    """The five layouts kept from the template, by name, each placeholder where this deck puts it."""
    layouts = list(deck.slide_layouts)
    keep = {"Cover": layouts[0], "Content": layouts[1], "Section": layouts[2], "Picture": layouts[3],
            "Title Only": layouts[5]}
    for layout in layouts:
        if layout not in keep.values():
            deck.slide_layouts.remove(layout)
    # The picture layout is the template's two-content one with its right-hand content placeholder taken out: the
    # picture fills that part of the slide.
    _drop(next(p for p in keep["Picture"].placeholders if p.placeholder_format.idx == 2))
    for name, layout in keep.items():
        _frame(name, layout, theme)
    title, sub = keep["Cover"].placeholders[0], keep["Cover"].placeholders[1]
    _xfrm(title, COVER_TITLE)
    _style(title, "b", COVER_SIZES[0], theme.cover_title, bold=True, font="+mj")
    _xfrm(sub, COVER_SUB)
    _style(sub, "t", SUB_SIZES[0], theme.cover_sub)
    title, number = keep["Section"].placeholders[0], keep["Section"].placeholders[1]
    _xfrm(title, SECTION_TITLE)
    _style(title, "t", COVER_SIZES[0], theme.cover_title, bold=True, font="+mj")
    _xfrm(number, SECTION_NO)
    _style(number, "b", 60, "accent2", bold=True, font="+mj")
    for name in ("Content", "Title Only", "Picture"):
        _xfrm(keep[name].placeholders[0], PICTURE_TITLE if name == "Picture" else TITLE)
        _style(keep[name].placeholders[0], "t", TITLE_SIZES[0], "tx2", bold=True, font="+mj")
    # Points beside a picture sit in the middle of its height, as the picture fills it.
    for name, box, anchor in (("Content", BODY, "t"), ("Picture", PICTURE_TEXT, "ctr")):
        _xfrm(keep[name].placeholders[1], box)
        keep[name].placeholders[1]._element.txBody.find(qn("a:bodyPr")).set("anchor", anchor)
    return keep


def _deck(theme: Theme):
    """A presentation holding this deck's theme, master and five layouts, and no slides."""
    deck = Presentation()
    deck.slide_width, deck.slide_height = WIDE, HIGH
    deck.part._element.find(qn("p:sldSz")).attrib.pop("type", None)
    # The template's preview picture shows its own blank 4:3 slide; a deck with none gets a preview drawn by
    # whatever opens it. Its printer settings came from the machine it was made on.
    package = deck.part.package
    for rid, rel in list(package._rels.items()):
        if rel.reltype == RT.THUMBNAIL:
            package.drop_rel(rid)
    for rid, rel in list(deck.part.rels.items()):
        if rel.reltype == RT.PRINTER_SETTINGS:
            deck.part.drop_rel(rid)
    _masters(deck, theme)
    # Text that marks no language of its own takes the presentation's (defaultTextStyle, as PowerPoint writes it).
    _languaged(deck.part._element.find(qn("p:defaultTextStyle")).find(qn("a:defPPr")).find(qn("a:defRPr")))
    return deck, _layouts(deck, theme)


# ---------------------------------------------------------------- filling slides

def _languaged(element) -> None:
    """`element` (an a:defRPr or a:endParaRPr) marked with the deck's main language, or with none when nothing says
    it, so the program determines it; the template's is an English PowerPoint's en-US."""
    said = _LANG.get()
    main = said.latin or said.east_tag or said.bidi
    if main:
        element.set("lang", main)
    else:
        element.attrib.pop("lang", None)


def _marked(text: str) -> str:
    """The language a run of `text` is marked with: the deck's East Asian one when it holds East Asian characters,
    its right-to-left one when it holds such letters, else the one the design names; "" leaves the template's."""
    said = _LANG.get()
    if said.east_tag and any(designs.east_char(ch) for ch in text):
        return said.east_tag
    if said.bidi and any(unicodedata.bidirectional(ch) in ("R", "AL") for ch in text):
        return said.bidi
    return said.latin


def _write(paragraph, segs: list[Seg], size: int | None = None, bold: bool | None = None,
           color: MSO_THEME_COLOR | None = None) -> None:
    """The line's stretches as runs, each carrying its own look."""
    for seg in segs:
        run = paragraph.add_run()
        run.text = seg.text
        # Proofing, line breaking and the theme's face for a script follow the language the run is marked with.
        if marked := _marked(seg.text):
            run._r.get_or_add_rPr().set("lang", marked)
        if seg.bold or bold:
            run.font.bold = True
        if seg.italic:
            run.font.italic = True
        if seg.code:
            run.font.name = CODE_FONT
        if seg.link:
            run.hyperlink.address = seg.link
        if size:
            run.font.size = Pt(size)
        if color is not None:
            run.font.color.theme_color = color


def _bullets(paragraph, para: Para, expected: dict, explicit: bool) -> None:
    """The paragraph's bullet: inherited from the layout for a point, numbered for a numbered item, none for a
    line. Outside a placeholder (`explicit`) nothing is inherited, so everything is written out."""
    pr = paragraph._p.get_or_add_pPr()
    if para.kind in ("point", "number"):
        paragraph.level = para.level
        if explicit:
            pr.set("marL", str(Inches(INDENT[para.level])))
            pr.set("indent", str(-Inches(INDENT[0] if para.level == 0 else INDENT[1] - INDENT[0])))
            pr.append(parse_xml(f'<a:spcBef {nsdecls("a")}><a:spcPts val="{SPACE_BEFORE[para.level > 0] * 100}"/>'
                                f'</a:spcBef>'))
            pr.append(parse_xml(f'<a:buClr {nsdecls("a")}><a:schemeClr val="accent1"/></a:buClr>'))
        if para.kind == "number":
            pr.append(parse_xml(f'<a:buFont {nsdecls("a")} typeface="+mj-lt"/>'))
            numbering = parse_xml(f'<a:buAutoNum {nsdecls("a")} type="arabicPeriod"/>')
            if para.number != expected.get(para.level, 1):
                numbering.set("startAt", str(para.number))
            pr.append(numbering)
            expected[para.level] = para.number + 1
        elif explicit:
            pr.append(parse_xml(f'<a:buFont {nsdecls("a")} typeface="Arial"/>'))
            pr.append(parse_xml(f'<a:buChar {nsdecls("a")} char="{"•" if para.level % 2 == 0 else "–"}"/>'))
    else:
        pr.set("marL", "0")
        pr.set("indent", "0")
        if explicit:
            pr.append(parse_xml(f'<a:spcBef {nsdecls("a")}><a:spcPts val="{SPACE_BEFORE[0] * 100}"/></a:spcBef>'))
        pr.append(parse_xml(f'<a:buNone {nsdecls("a")}/>'))
    if para.kind != "number":
        expected.clear()


def _text(frame, paras: list[Para], size: int, explicit: bool = False) -> None:
    frame.word_wrap = True
    expected: dict = {}
    for row, para in enumerate(paras):
        paragraph = frame.paragraphs[0] if row == 0 else frame.add_paragraph()
        _bullets(paragraph, para, expected, explicit)
        own = para_size(para, size) - (2 if para.kind == "code" else 0)
        # Sizes the layout already gives are left to it.
        _write(paragraph, para.segs, size=own if explicit or size != BODY_SIZES[0] or para.kind == "code" else None,
               bold=para.kind == "head" or None)


def _number(slide, n: int) -> None:
    """The layout's slide-number placeholder brought onto the slide, showing the slide's number."""
    source = next(p for p in slide.slide_layout.placeholders
                  if p.placeholder_format.type == PP_PLACEHOLDER.SLIDE_NUMBER)
    sp = copy.deepcopy(source._element)
    tree = slide.shapes._spTree
    taken = max(int(e.get("id")) for e in tree.iter(qn("p:cNvPr")))
    sp.find(qn("p:nvSpPr")).find(qn("p:cNvPr")).set("id", str(taken + 1))
    pr = sp.find(qn("p:spPr"))
    for child in list(pr):
        pr.remove(child)
    sp.txBody.replace(sp.txBody.find(qn("a:lstStyle")), parse_xml(f'<a:lstStyle {nsdecls("a")}/>'))
    sp.txBody.find(qn("a:bodyPr")).attrib.clear()
    sp.find(".//" + qn("a:fld")).find(qn("a:t")).text = str(n)
    for mark in sp.iter(qn("a:rPr"), qn("a:endParaRPr")):
        _languaged(mark)
    tree.append(sp)


def _title(slide, segs: list[Seg], box: tuple, sizes: tuple) -> None:
    if not segs:
        slide.shapes._spTree.remove(slide.shapes.title._element)
        return
    size = title_size(segs, box, sizes)
    _write(slide.shapes.title.text_frame.paragraphs[0], segs, size=None if size == sizes[0] else size)


def _drop(placeholder) -> None:
    placeholder._element.getparent().remove(placeholder._element)


def _table(slide, table: Table, size: int, top: int) -> int:
    """The table set on the slide from `top`; returns where it ends."""
    total = Inches(BODY[2])
    heights = row_heights(table, size, total)
    shape = slide.shapes.add_table(len(table.rows), len(table.align), Inches(BODY[0]), top, total,
                                   Pt(sum(heights)))
    grid = shape.table
    grid.first_row, grid.horz_banding = True, False
    for column, width in zip(grid.columns, column_widths(table, total)):
        column.width = width
    for r, (row, height) in enumerate(zip(table.rows, heights)):
        grid.rows[r].height = Pt(height)
        for c, segs in enumerate(row):
            cell = grid.cell(r, c)
            cell.margin_left = cell.margin_right = Inches(CELL[0])
            cell.margin_top = cell.margin_bottom = Inches(CELL[1])
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.fill.solid()
            cell.fill.fore_color.theme_color = (MSO_THEME_COLOR.TEXT_2 if r == 0 else
                                                MSO_THEME_COLOR.BACKGROUND_2 if r % 2 == 0 else
                                                MSO_THEME_COLOR.BACKGROUND_1)
            paragraph = cell.text_frame.paragraphs[0]
            align = table.align[c] or ("r" if r and _NUMERIC.fullmatch(plain(segs).strip()) else "l")
            paragraph.alignment = {"l": PP_ALIGN.LEFT, "r": PP_ALIGN.RIGHT, "c": PP_ALIGN.CENTER}[align]
            _write(paragraph, segs, size=size, bold=r == 0 or None,
                   color=MSO_THEME_COLOR.BACKGROUND_1 if r == 0 else MSO_THEME_COLOR.TEXT_1)
            if not segs:
                # An empty cell still carries the size, so its row is not taller than its neighbours.
                paragraph.font.size = Pt(size)
    return top + Pt(sum(heights))


def _page(deck, layouts, page: Page, n: int):
    slide = deck.slides.add_slide(layouts["Title Only" if page.table and not (page.before or page.after)
                                          else "Content"])
    _title(slide, page.title, TITLE, TITLE_SIZES)
    _number(slide, n)
    if page.table is None:
        frame = slide.placeholders[1].text_frame
        _text(frame, page.before, page.text_size)
        if not page.continued:
            frame.vertical_anchor = MSO_ANCHOR.MIDDLE
        return slide
    body = slide.placeholders[1] if (page.before or page.after) else None
    before, after = (Pt(text_height(paras, page.text_size, BODY[2])) + Inches(2 * INSET[1]) if paras else 0
                     for paras in (page.before, page.after))
    total = Pt(sum(row_heights(page.table, page.table_size, Inches(BODY[2])))) + sum(
        height + Inches(GAP) for height in (before, after) if height)
    top = Inches(BODY[1]) + (0 if page.continued else max(Inches(BODY[3]) - total, 0) // 2)
    if page.before:
        _xfrm(body, BODY)
        body.top, body.height = top, before
        _text(body.text_frame, page.before, page.text_size)
        top += before + Inches(GAP)
    end = _table(slide, page.table, page.table_size, top)
    if page.after:
        if page.before:
            box = slide.shapes.add_textbox(Inches(BODY[0]), end + Inches(GAP), Inches(BODY[2]), after)
            _text(box.text_frame, page.after, page.text_size, explicit=True)
        else:
            _xfrm(body, BODY)
            body.top, body.height = end + Inches(GAP), after
            _text(body.text_frame, page.after, page.text_size)
    return slide


# ---------------------------------------------------------------- the looks

def _paint(color, spec: str, theme: Theme) -> None:
    """A colour format set to a scheme colour ("accent2"), or one at a share of its luminance ("tx1/75")."""
    name, _, keep = resolve(theme, spec).partition("/")
    color.theme_color = _SCHEME[name]
    if keep:
        color.brightness = 1 - int(keep) / 100


def _solid(shape, spec: str, theme: Theme) -> None:
    """A shape filled with one colour, with no outline and no shadow (the template's shape style gives both)."""
    shape.fill.solid()
    _paint(shape.fill.fore_color, spec, theme)
    shape.line.fill.background()
    shape.shadow.inherit = False


def _frame_at(frame, pad: tuple, anchor: str) -> None:
    frame.word_wrap = True
    frame.margin_left = frame.margin_right = Inches(pad[0])
    frame.margin_top = frame.margin_bottom = Inches(pad[1])
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE if anchor == "ctr" else MSO_ANCHOR.TOP


def _rows(frame, rows: list[Row], theme: Theme, bullet: str = "accent1") -> None:
    """A look's rows as paragraphs, each with the size, weight, colour, spacing and bullet it was measured with."""
    for n, row in enumerate(rows):
        paragraph = frame.paragraphs[0] if n == 0 else frame.add_paragraph()
        paragraph.alignment = PP_ALIGN.CENTER if row.align == "c" else PP_ALIGN.LEFT
        pr = paragraph._p.get_or_add_pPr()
        if row.bullet:
            pr.set("marL", str(Inches(INDENT[row.level])))
            pr.set("indent", str(-Inches(INDENT[0] if row.level == 0 else INDENT[1] - INDENT[0])))
            pr.append(parse_xml(f'<a:buClr {nsdecls("a")}><a:schemeClr val="{bullet}"/></a:buClr>'))
            pr.append(parse_xml(f'<a:buFont {nsdecls("a")} typeface="Arial"/>'))
            pr.append(parse_xml(f'<a:buChar {nsdecls("a")} char="{"•" if row.level == 0 else "–"}"/>'))
        else:
            pr.set("marL", "0")
            pr.set("indent", "0")
            pr.append(parse_xml(f'<a:buNone {nsdecls("a")}/>'))
        paragraph.space_before = Pt(row.before)
        _write(paragraph, row.segs, size=row.size, bold=row.bold or None)
        if row.unit:
            _write(paragraph, [Seg(row.unit)], size=round(row.size * UNIT), bold=row.bold or None)
        for run in paragraph.runs:
            _paint(run.font.color, row.color, theme)
            if row.font:
                run.font.name = row.font


def _card(slide, box: Box, theme: Theme) -> None:
    """A rounded card holding its rows; with a rule, the card lies on a card of the rule's colour that shows
    above it, so the rule follows the rounded corners. The two are one group, moved as one."""
    x, y, w, h = box.at
    group = slide.shapes.add_group_shape()
    if box.rule:
        under = group.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, *(Inches(v) for v in box.at))
        under.adjustments[0] = RADIUS / min(w, h)
        _solid(under, box.rule, theme)
        y, h = y + RULE, h - RULE
    card = group.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, *(Inches(v) for v in (x, y, w, h)))
    card.adjustments[0] = RADIUS / min(w, h)
    _solid(card, box.fill, theme)
    _frame_at(card.text_frame, box.pad, box.anchor)
    _rows(card.text_frame, box.rows, theme, "accent4" if box.fill == "tx2" else "accent1")


def _chart(slide, at: tuple, chart: Chart, theme: Theme) -> None:
    """A PowerPoint chart of the numbers, in the theme's colours, with its values shown on it; its workbook holds
    the numbers so they are changed in PowerPoint."""
    data = CategoryChartData()
    data.categories = chart.categories
    for (name, values), form in zip(chart.series, chart.formats):
        data.add_series(name, values, number_format=form)
    kind = {"bar": XL_CHART_TYPE.COLUMN_CLUSTERED, "line": XL_CHART_TYPE.LINE_MARKERS, "pie": XL_CHART_TYPE.PIE}
    frame = slide.shapes.add_chart(kind[chart.kind], *(Inches(v) for v in at), data)
    graph = frame.chart
    graph.has_title = False
    graph.font.size = Pt(CHART_TEXT)
    _paint(graph.font.color, "tx1", theme)
    graph.has_legend = len(chart.series) > 1
    if graph.has_legend:
        graph.legend.position = XL_LEGEND_POSITION.TOP
        graph.legend.include_in_layout = False
    plot = graph.plots[0]
    for n, (series, form) in enumerate(zip(plot.series, chart.formats)):
        labels = series.data_labels
        labels.show_value = True
        labels.number_format, labels.number_format_is_linked = form, False
        labels.font.size = Pt(CHART_LABELS)
        _paint(labels.font.color, "tx1", theme)
        if chart.kind == "pie":
            labels.show_category_name = True
            labels.position = XL_LABEL_POSITION.OUTSIDE_END
            for k, point in enumerate(series.points):
                # Past the fifth slice the colours come round again, lighter; slices are parted by the background.
                point.format.fill.solid()
                _paint(point.format.fill.fore_color, SLICES[k % len(SLICES)] + ("" if k < len(SLICES) else "/60"), theme)
                _paint(point.format.line.color, "bg1", theme)
            continue
        if chart.kind == "line":
            labels.position = XL_LABEL_POSITION.ABOVE
            series.smooth = False
            series.format.line.width = Pt(LINE_WIDTH)
            _paint(series.format.line.color, SERIES[n], theme)
            series.marker.style, series.marker.size = XL_MARKER_STYLE.CIRCLE, 7
            series.marker.format.fill.solid()
            _paint(series.marker.format.fill.fore_color, SERIES[n], theme)
            series.marker.format.line.fill.background()
        else:
            labels.position = XL_LABEL_POSITION.OUTSIDE_END
            series.format.fill.solid()
            _paint(series.format.fill.fore_color, SERIES[n], theme)
    if chart.kind != "pie":
        if chart.kind == "bar":
            plot.gap_width = GAP_WIDTH
        value, category = graph.value_axis, graph.category_axis
        value.has_major_gridlines = True
        _paint(value.major_gridlines.format.line.color, "bg2", theme)
        value.format.line.fill.background()
        value.major_tick_mark = category.major_tick_mark = XL_TICK_MARK.NONE
        value.tick_labels.font.size = Pt(CHART_LABELS)
        _paint(value.tick_labels.font.color, MUTED, theme)
        value.tick_labels.number_format, value.tick_labels.number_format_is_linked = chart.formats[0], False
        _paint(category.format.line.color, "accent3", theme)
    for mark in graph._chartSpace.iter(qn("a:endParaRPr")):
        _languaged(mark)
    workbook = frame.chart_part.chart_workbook
    workbook.update_from_xlsx_blob(deck_media.fixed_workbook(workbook.xlsx_part.blob))


def _picture(slide, at: tuple, picture: Picture, data: bytes, fill: bool) -> None:
    """The picture in its box: filling it, cropped about its centre, or whole; its caption is its alt text."""
    blob, crop = deck_media.placed(data, at[2], at[3], fill)
    shape = slide.shapes.add_picture(io.BytesIO(blob), *(Inches(v) for v in at))
    shape.crop_left, shape.crop_top, shape.crop_right, shape.crop_bottom = crop
    shape._element.nvPicPr.cNvPr.set("descr", plain(picture.caption))


def _draw(slide, box: Box, page: Page, theme: Theme, images: dict) -> None:
    look = page.look
    at = tuple(Inches(v) for v in box.at)
    if box.kind in ("text", "paras"):
        frame = slide.shapes.add_textbox(*at).text_frame
        _frame_at(frame, box.pad if box.kind == "text" else INSET, box.anchor)
        if box.kind == "text":
            _rows(frame, box.rows, theme)
        else:
            _text(frame, box.paras, box.size, explicit=True)
    elif box.kind == "body":
        _text(slide.placeholders[1].text_frame, box.paras, box.size)
    elif box.kind == "card":
        _card(slide, box, theme)
    elif box.kind == "circle":
        circle = slide.shapes.add_shape(MSO_SHAPE.OVAL, *at)
        _solid(circle, box.fill, theme)
        _frame_at(circle.text_frame, box.pad, box.anchor)
        _rows(circle.text_frame, box.rows, theme)
    elif box.kind == "line":
        line = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, at[0], at[1], at[0] + at[2], at[1])
        line.line.width = Pt(STEP_LINE)
        _paint(line.line.color, box.fill, theme)
        line.shadow.inherit = False
    elif box.kind == "chart":
        _chart(slide, box.at, look.chart, theme)
    else:
        _picture(slide, box.at, look.picture, images[look.picture.path], look.kind == "picture")


def _look(deck, layouts, page: Page, n: int, theme: Theme, images: dict):
    slide = deck.slides.add_slide(layouts[page.look.layout])
    _title(slide, page.title, PICTURE_TITLE if page.look.layout == "Picture" else TITLE, TITLE_SIZES)
    _number(slide, n)
    if page.look.background:
        slide.background.fill.solid()
        _paint(slide.background.fill.fore_color, page.look.background, theme)
    for box in page.look.boxes:
        _draw(slide, box, page, theme, images)
    return slide


def _cover(deck, layouts, source: Source, size: int, theme: Theme, images: dict):
    """The cover: an accent bar, the title and the subtitle one under the other, centred on the slide's height; a
    picture written on it fills the right-hand panel."""
    slide = deck.slides.add_slide(layouts["Cover"])
    paras = [b for b in source.blocks if isinstance(b, Para)]
    left, _, width, _ = COVER_TITLE
    inner = (width - 2 * INSET[0]) * 72
    title = title_size(source.title, COVER_TITLE, COVER_SIZES)
    title_h = (lines(plain(source.title), title, inner) * title * LINE / 72 + 2 * INSET[1]) if source.title else 0
    sub_h = sum(lines(plain(p.segs), size, inner) for p in paras) * size * LINE / 72 + 2 * INSET[1]
    top = (HIGH.inches - (COVER_BAR[1] + COVER_GAPS[0] + title_h + (COVER_GAPS[1] + sub_h if paras else 0))) / 2
    bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, *(Inches(v) for v in (left + INSET[0], top, *COVER_BAR)))
    _solid(bar, "accent2", theme)
    top += COVER_BAR[1] + COVER_GAPS[0]
    if source.title:
        _xfrm(slide.shapes.title, (left, top, width, title_h))
        top += title_h + COVER_GAPS[1]
    _title(slide, source.title, COVER_TITLE, COVER_SIZES)
    sub = slide.placeholders[1]
    if paras:
        _xfrm(sub, (left, top, width, sub_h))
        for row, para in enumerate(paras):
            paragraph = sub.text_frame.paragraphs[0] if row == 0 else sub.text_frame.add_paragraph()
            _write(paragraph, para.segs, size=None if size == SUB_SIZES[0] else size)
    else:
        _drop(sub)
    picture = next((b for b in source.blocks if isinstance(b, Picture) and b.size[0]), None)
    if picture:
        _picture(slide, PICTURE_AREA, picture, images[picture.path], True)
    return slide


def _numbered(title: str) -> bool:
    """Whether a section title carries its own number, so no big number stands above it: a numeral of any script
    (a character with a Unicode numeric value) at its start or after one character, or opening its second word
    ("1. Scope", "第三部分", "Part 2") [own choice]."""
    words = title.split()
    return any(unicodedata.numeric(ch, None) is not None for ch in title.strip()[:2]) or (
        len(words) > 1 and unicodedata.numeric(words[1][0], None) is not None)


def _section(deck, layouts, source: Source, n: int):
    slide = deck.slides.add_slide(layouts["Section"])
    _title(slide, source.title, SECTION_TITLE, COVER_SIZES)
    number = slide.placeholders[1]
    if _numbered(plain(source.title)):
        _drop(number)
    else:
        number.text_frame.paragraphs[0].add_run().text = f"{n:02d}"
    return slide


def _notes(slide, notes: list[list[Seg]]) -> None:
    frame = slide.notes_slide.notes_text_frame
    for row, segs in enumerate(notes):
        _write(frame.paragraphs[0] if row == 0 else frame.add_paragraph(), segs)


def _subtitle_size(source: Source) -> int | None:
    """The size the cover's subtitle takes when the slide can be the cover: no more than two plain lines and one
    picture under the title, the lines short enough to fit the subtitle at one of its sizes. None when the slide is
    not a cover."""
    paras = [b for b in source.blocks if not isinstance(b, Picture)]
    if len(paras) > 2 or len(source.blocks) - len(paras) > 1 or not all(
            isinstance(b, Para) and b.kind == "line" for b in paras):
        return None
    width = (COVER_SUB[2] - 2 * INSET[0]) * 72
    return next((s for s in SUB_SIZES if sum(lines(plain(p.segs), s, width) for p in paras) * s * LINE
                 <= room(COVER_SUB[3])), None)


def pictures(text: str) -> list[str]:
    """The picture files the Markdown places, by their paths as written, each once."""
    return list(dict.fromkeys(b.path for source in parse(text) for b in source.blocks if isinstance(b, Picture)))


def _design(text: str) -> tuple[Theme, list[str], designs.Language]:
    """The theme the deck's front matter or theme line asks for (design.py, deck_theme.designed), what of it was
    not taken or was changed so every text is readable, and the deck's languages (design.language); East Asian text
    is in its language's face beside Segoe UI unless the design names one."""
    front, rest = designs.front_matter(text)
    chosen, told = designs.read(front)
    said = designs.language(chosen.pop("lang", ""), rest)
    told += designs.mismatched(chosen, said)
    if chosen.pop("paper", None):
        told.append("paper is for documents; a deck's slides are 16:9")
    if said.east and "cjk-font" not in chosen:
        chosen["cjk-font"] = designs.EAST_FACES[said.east].deck
    name = theme_of(text)
    if name:
        chosen["theme"] = name
    if name and name not in THEMES:
        told.insert(0, f"theme: {name} is not one of slate, warm and plain, so the deck "
                       f"{'starts from' if set(chosen) & set(GIVEN) else 'is in'} {DEFAULT}")
    theme, changed = designed(chosen)
    return theme, told + changed, said


@contextmanager
def _measured(theme: Theme, said: designs.Language = designs.UNSAID):
    """Text measured for the deck's typefaces while the deck is laid out (deck_layout.LATIN), and runs marked with
    the deck's languages while it is made (_LANG)."""
    token = LATIN.set(max(1.0, *(designs.FONTS.get(face, 1.0) for face in theme.fonts)))
    marking = _LANG.set(said)
    try:
        yield
    finally:
        LATIN.reset(token)
        _LANG.reset(marking)


def _role(index: int, source: Source, last: bool = False) -> tuple[str, int]:
    """What a written slide is made as: ("cover", subtitle size), ("section", 0) or ("slides", 0). The model names
    a cover or a section in the slide's comment (a closing slide may be a cover); unnamed, the first slide is the
    cover when it can be, the last slide with a title alone closes the deck on the cover's layout (Slidev's `end`
    layout), and any other slide with a title alone is a section."""
    named = source.design.get("layout", "").strip().lower()
    title = plain(source.title) or "untitled"
    if named == "cover":
        # Points written under a cover's title are its lines: a cover has no bullets.
        source.blocks = [replace(b, kind="line", level=0) if isinstance(b, Para) and b.kind in ("point", "number")
                         else b for b in source.blocks]
    if named == "cover" or (index == 0 and not named) or (last and index and not named and not source.blocks):
        size = _subtitle_size(source)
        if size:
            return "cover", size
        if named == "cover":
            source.unmade.append(f"slide “{title}”: a cover holds its title, at most two short lines and one "
                                 "picture; it is set as a slide")
    if named == "section" or (not named and not source.blocks):
        if not source.blocks:
            return "section", 0
        source.unmade.append(f"slide “{title}”: a section slide holds its title alone; it is set as a slide")
    return "slides", 0


def notes(text: str) -> list[str]:
    """What in the Markdown is made otherwise than written, for write_file's result: design keys not taken,
    colours made readable, layouts the text did not fit."""
    theme, told, _ = _design(text)
    sources = parse(text)
    with _measured(theme):
        for index, source in enumerate(sources):
            if _role(index, source, index == len(sources) - 1)[0] == "slides":
                slides(source)
    return list(dict.fromkeys([*told, *(item for source in sources for item in source.unmade)]))


def outline(text: str) -> str:
    """The design the deck was made in and the layout of each slide, for write_file's result, so the model sees
    what it made and can change it."""
    theme, _, said = _design(text)
    sources = parse(text)
    kinds = []
    with _measured(theme):
        for index, source in enumerate(sources):
            role, _ = _role(index, source, index == len(sources) - 1)
            made = [role] if role != "slides" else [
                page.look.kind if page.look else "table" if page.table else "points" for page in slides(source)]
            kinds += made or ["title only"]
    colors = ", ".join(f"{key} {theme.slots[slot]}" for key, slot in GIVEN.items())
    east = f", East Asian text {theme.east} ({said.east_tag})" if said.east and theme.east else ""
    return (f"Design: {colors}; fonts {theme.fonts[0]} / {theme.fonts[1]}{east}; title slides "
            f"{'dark' if theme.dark else 'light'}. Slides: "
            + "; ".join(f"{n} {kind}" for n, kind in enumerate(kinds, 1)) + ".")


def make(text: str, pictures: dict[str, bytes] | None = None) -> bytes:
    """The deck that `text`, written as Markdown, describes, holding the pictures it names that are in `pictures`
    (each one's bytes by its path as written, checked with deck_media.problem); a picture not there is left out."""
    sources = parse(text)
    if not sources:
        raise ValueError("The text is empty: write the deck as Markdown, a '# ' line for each slide's title "
                         "and '- ' lines for its points.")
    theme, _, said = _design(text)
    with _measured(theme, said):
        return _made(sources, theme, pictures)


def _made(sources: list[Source], theme: Theme, pictures: dict[str, bytes] | None) -> bytes:
    deck, layouts = _deck(theme)
    images = {}
    for block in (b for source in sources for b in source.blocks if isinstance(b, Picture)):
        if block.path in (pictures or {}):
            images[block.path] = pictures[block.path]
            block.size = deck_media.size(pictures[block.path])
    sections = 0
    for index, source in enumerate(sources):
        role, size = _role(index, source, index == len(sources) - 1)
        if role == "cover":
            made = [_cover(deck, layouts, source, size, theme, images)]
        elif role == "section":
            sections += 1
            made = [_section(deck, layouts, source, sections)]
        else:
            # A slide whose only picture could not be placed keeps its title.
            made = [_look(deck, layouts, page, len(deck.slides) + 1, theme, images) if page.look else
                    _page(deck, layouts, page, len(deck.slides) + 1) for page in slides(source) or [Page(source.title)]]
        if source.notes:
            _notes(made[0], source.notes)
    # The file's properties: its title, and nothing of the library's template (its author, its dates), so the same
    # text makes the same deck.
    props = deck.core_properties
    props.title = plain(sources[0].title)[:200]
    props.author = props.last_modified_by = props.comments = props.subject = props.keywords = ""
    props.revision = 1
    for tag in ("dcterms:created", "dcterms:modified", "cp:lastPrinted"):
        for found in props._element.findall(qn(tag)):
            props._element.remove(found)
    # The template's application properties describe a 4:3 deck from another program; these describe this one.
    noted = sum(slide.has_notes_slide for slide in deck.slides)
    deck.part.package.part_related_by(RT.EXTENDED_PROPERTIES)._blob = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Properties xmlns="http://schemas.openxmlformats.org/'
        'officeDocument/2006/extended-properties"><TotalTime>0</TotalTime><Application>Mibo</Application>'
        f'<PresentationFormat>Widescreen</PresentationFormat><Slides>{len(deck.slides)}</Slides>'
        f'<Notes>{noted}</Notes></Properties>').encode()
    out = io.BytesIO()
    deck.save(out)
    return out.getvalue()


# ---------------------------------------------------------------- an existing deck

def _open(data: bytes):
    try:
        return Presentation(io.BytesIO(data))
    except (zipfile.BadZipFile, KeyError, PackageNotFoundError, etree.XMLSyntaxError) as error:
        raise ValueError(f"The file is not a PowerPoint deck that can be opened ({error}).") from None


def summary(data: bytes) -> str:
    """The deck in a few words for the model."""
    count = len(_open(data).slides)
    return f"a PowerPoint deck of {count} slide{'' if count == 1 else 's'}"


def _frames(deck):
    """Every text frame of the deck that holds its words: shapes (inside groups too), table cells, and notes."""
    def within(shapes):
        for shape in shapes:
            if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
                yield from within(shape.shapes)
            elif shape.has_text_frame:
                yield shape.text_frame
            elif shape.has_table:
                for row in shape.table.rows:
                    for cell in row.cells:
                        yield cell.text_frame
    for slide in deck.slides:
        yield from within(slide.shapes)
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame is not None:
            yield slide.notes_slide.notes_text_frame


def _stretches(frame):
    """Each paragraph's runs, split where a line break or a field comes between them."""
    for paragraph in frame.paragraphs:
        group = []
        for child in paragraph._p:
            if child.tag == qn("a:r"):
                group.append(child)
            elif child.tag in (qn("a:br"), qn("a:fld")):
                if group:
                    yield group
                group = []
        if group:
            yield group


def _swap(runs, old: str, new: str, every: bool) -> None:
    """`old` replaced inside these runs: only the runs it touches change, and the text put in takes the look of
    the run where the match begins."""
    texts = [run.text for run in (_Run(r, None) for r in runs)]
    joined = "".join(texts)
    starts, at = [], joined.find(old)
    while at >= 0:
        starts.append(at)
        at = -1 if not every else joined.find(old, at + len(old))
    emptied = set()
    for a in reversed(starts):
        b, edges, pos = a + len(old), [], 0
        for t in texts:
            edges.append((pos, pos + len(t)))
            pos += len(t)
        first = next(k for k, (s, e) in enumerate(edges) if s <= a < e)
        last = next(k for k, (s, e) in enumerate(edges) if s < b <= e)
        if first == last:
            s = edges[first][0]
            texts[first] = texts[first][:a - s] + new + texts[first][b - s:]
        else:
            texts[first] = texts[first][:a - edges[first][0]] + new
            for k in range(first + 1, last):
                texts[k] = ""
                emptied.add(k)
            texts[last] = texts[last][b - edges[last][0]:]
            if not texts[last]:
                emptied.add(last)
        if not texts[first]:
            emptied.add(first)
    for k, (r, t) in enumerate(zip(runs, texts)):
        if k in emptied and not t and len(r.getparent().findall(qn("a:r"))) > 1:
            r.getparent().remove(r)
        else:
            _Run(r, None).text = t


def _title_slides_dark(deck) -> bool:
    """Whether the deck's cover layout sits on the primary colour (a dark title slide, _layouts) or on the page."""
    cover = next((layout for layout in deck.slide_layouts if layout.name == "Cover"), None)
    ground = cover._element.find(qn("p:cSld") + "/" + qn("p:bg")) if cover is not None else None
    found = ground.find(".//" + qn("a:schemeClr")) if ground is not None else None
    return found is not None and found.get("val") in ("tx2", "dk2")


def _redesigned(deck, old: str, new: str) -> bool:
    """A change to the deck's design as read_file shows it (design.theme_lines): `old` a line of it such as
    "primary: #1B3A5C", `new` what it becomes. The theme is made again from the design so changed, every text kept
    readable (deck_theme.designed), so a new palette or typeface is one call and every slide, note and picture
    stays as it is. False when `old` is not a line of the design."""
    part = deck.slide_masters[0].part.part_related_by(RT.THEME)
    theme_lines = designs.theme_lines(part.blob)
    if not theme_lines or not re.match(r"\s*[A-Za-z][\w-]*\s*[:：]", old) or "\n".join(theme_lines).count(old) != 1:
        return False
    front, _ = designs.front_matter("\n".join(theme_lines).replace(old, new) + "\n")
    chosen, told = designs.read(front)
    if told:
        raise ValueError(f"The design was not changed: {'; '.join(told)}.")
    chosen["title-slides"] = "dark" if _title_slides_dark(deck) else "light"
    theme, _ = designed(chosen)
    _retheme(part, theme)
    return True


def replaced(data: bytes, old: str, new: str, every: bool) -> bytes:
    """The deck with `old` replaced by `new`, exactly once unless `every`; ValueError says what went wrong. A line
    of the design read_file shows above the slides changes the deck's colours or typefaces (_redesigned)."""
    old, new = old.strip("\r\n"), new.strip("\r\n")
    if not old:
        raise ValueError("old_string is empty: give the exact text to replace.")
    deck = _open(data)
    if "\n" not in old + new and _redesigned(deck, old.strip(), new.strip()):
        out = io.BytesIO()
        deck.save(out)
        return out.getvalue()
    if "\n" in old:
        raise ValueError("old_string spans more than one paragraph: in a deck, replace the text of one paragraph, "
                         "one table cell or one note at a time.")
    if "\n" in new:
        raise ValueError("new_string holds a line break: a replacement stays inside one paragraph; to add points, "
                         "write the deck again with write_file.")
    groups = [g for frame in _frames(deck) for g in _stretches(frame)
              if old in "".join(_Run(r, None).text for r in g)]
    count = sum("".join(_Run(r, None).text for r in g).count(old) for g in groups)
    if count == 0:
        raise ValueError("old_string was not found in the deck (it must match the text of one paragraph, table cell "
                         "or note exactly, without the line numbers read_file shows).")
    if count > 1 and not every:
        raise ValueError(f"old_string is in the deck {count} times: give more of the text around it so it is found "
                         "once, or set replace_all to change every one.")
    for group in groups:
        _swap(group, old, new, every)
    out = io.BytesIO()
    deck.save(out)
    return out.getvalue()
