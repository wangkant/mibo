"""A deck as it looks, read from the .pptx itself for the panel beside the chat (made.py, fileview.js): every slide
with its background, its shapes, text, pictures, tables and charts where they sit, for any deck, not only Mibo's.

No program draws it: the slide's parts are read here the way PowerPoint reads them (ECMA-376 Part 1, PresentationML
and DrawingML) and the page lays them out at their places, as web viewers of .pptx do (PPTXjs, Office for the web's
reading view draws slides in HTML too). What is followed, as PowerPoint does:
- a placeholder takes its place, its text's look and its frame's insets and anchoring from the layout's placeholder
  of the same index or type, then the master's (19.3.1.36); the master's title, body and other text styles and the
  presentation's default text style come after (19.3.1.51, 19.2.1.8); a shape's style reference gives its fill, line
  and text colour when it sets none (20.1.4.2.10);
- scheme colours go through the master's colour map (19.3.1.6) to the theme, with their modifiers (20.1.2.3);
- the layout's and the master's own drawings lie under the slide's unless the slide or layout hides them;
- a picture is cropped as its srcRect says (20.1.8.55); a group's children are placed through its child frame.
What is not drawn: SmartArt, embedded objects, video, animation and effects (shadows, glow); a shape PowerPoint draws
from a path of its own is drawn as its frame. [own choice] Charts are drawn from their own numbers (column, bar,
line, area, pie, doughnut), not as PowerPoint would draw every kind.
"""
from __future__ import annotations

import io
import re

from pptx import Presentation

from mibo.shell.office.preview_kit import NS, Pictures, drawing_color, pt, theme_colors, theme_fonts
from mibo.shell.office.preview_sheet import formatted

A = "{" + NS["a"] + "}"
P_ = "{" + NS["p"] + "}"
R_ = "{" + NS["r"] + "}"
# The most slides one preview draws [own choice: a long deck still opens at once].
SLIDES_MOST = 80
# PowerPoint's defaults: a text frame's insets (0.1 in left and right, 0.05 in top and bottom), 18 pt text.
INSETS = (91440, 45720, 91440, 45720)
SIZE = 18
# A preset shape's outline as a polygon of shares of its frame, for the shapes decks use most; any other preset is
# drawn as its frame [own choice].
POLYGONS = {
    "triangle": [(0.5, 0), (1, 1), (0, 1)], "rtTriangle": [(0, 0), (1, 1), (0, 1)],
    "diamond": [(0.5, 0), (1, 0.5), (0.5, 1), (0, 0.5)],
    "parallelogram": [(0.25, 0), (1, 0), (0.75, 1), (0, 1)], "trapezoid": [(0.25, 0), (0.75, 0), (1, 1), (0, 1)],
    "pentagon": [(0.5, 0), (1, 0.38), (0.82, 1), (0.18, 1), (0, 0.38)],
    "hexagon": [(0.25, 0), (0.75, 0), (1, 0.5), (0.75, 1), (0.25, 1), (0, 0.5)],
    "octagon": [(0.29, 0), (0.71, 0), (1, 0.29), (1, 0.71), (0.71, 1), (0.29, 1), (0, 0.71), (0, 0.29)],
    "homePlate": [(0, 0), (0.8, 0), (1, 0.5), (0.8, 1), (0, 1)],
    "chevron": [(0, 0), (0.8, 0), (1, 0.5), (0.8, 1), (0, 1), (0.2, 0.5)],
    "rightArrow": [(0, 0.25), (0.7, 0.25), (0.7, 0), (1, 0.5), (0.7, 1), (0.7, 0.75), (0, 0.75)],
    "leftArrow": [(1, 0.25), (0.3, 0.25), (0.3, 0), (0, 0.5), (0.3, 1), (0.3, 0.75), (1, 0.75)],
}
# Automatic numbering (20.1.10.61): the number's form and what stands around it.
_ROMAN = ((1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"), (50, "l"), (40, "xl"),
          (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i"))
_CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"
_TITLES = ("title", "ctrTitle")


def _roman(n: int) -> str:
    out = ""
    for value, mark in _ROMAN:
        while n >= value:
            out, n = out + mark, n - value
    return out


def _alpha(n: int) -> str:
    out = ""
    while n > 0:
        n, rest = divmod(n - 1, 26)
        out = chr(97 + rest) + out
    return out


def auto_number(kind: str, n: int) -> str:
    if kind.startswith("circleNum"):
        return _CIRCLED[n - 1] if 0 < n <= len(_CIRCLED) else f"{n}."
    form = re.match(r"(arabic|alphaLc|alphaUc|romanLc|romanUc)", kind)
    base = form[1] if form else "arabic"
    text = {"arabic": str(n), "alphaLc": _alpha(n), "alphaUc": _alpha(n).upper(), "romanLc": _roman(n),
            "romanUc": _roman(n).upper()}[base]
    if kind.endswith("ParenBoth"):
        return f"({text})"
    if kind.endswith("ParenR"):
        return f"{text})"
    if kind.endswith("Plain"):
        return text
    return f"{text}."


class _Master:
    """A slide master's theme, colour map, text styles and placeholders, read once per preview."""

    def __init__(self, master) -> None:
        self.element = master._element
        theme = None
        for rel in master.part.rels.values():
            if rel.reltype.endswith("/theme"):
                from lxml import etree
                theme = etree.fromstring(rel.target_part.blob)
        self.scheme = theme_colors(theme)
        self.fonts = theme_fonts(theme)
        mapping = self.element.find("p:clrMap", NS)
        self.mapping = dict(mapping.attrib) if mapping is not None else {}
        styles = self.element.find("p:txStyles", NS)
        self.styles = {name: styles.find(f"p:{name}", NS) if styles is not None else None
                       for name in ("titleStyle", "bodyStyle", "otherStyle")}


class _Context:
    def __init__(self, master: _Master, part, pictures: Pictures, default_style) -> None:
        self.master, self.part, self.pictures, self.default_style = master, part, pictures, default_style
        self.scheme, self.mapping, self.fonts = master.scheme, dict(master.mapping), master.fonts

    def color(self, holder, placeholder: str = "") -> str:
        return drawing_color(holder, self.scheme, self.mapping, placeholder)

    def font(self, face: str | None, east: bool = False) -> str:
        if not face:
            return ""
        found = re.fullmatch(r"\+(mj|mn)-(lt|ea|cs)", face)
        if found:
            return self.fonts.get(f"{found[1]}-{'ea' if found[2] == 'ea' else 'lt'}", "")
        return face


# ---------------------------------------------------------------- placeholders and their inheritance

def _ph(element):
    return element.find("./*/p:nvPr/p:ph", NS)


def _ph_kind(ph) -> str:
    return ph.get("type", "obj") if ph is not None else ""


def _find_ph(tree, ph, by_type_only: bool = False):
    """The placeholder in a layout's or master's shape tree that a slide's placeholder `ph` inherits from: the same
    index first, then the same type (a title from the title, other text from the body)."""
    if tree is None or ph is None:
        return None
    kind = _ph_kind(ph)
    found_type = None
    for sp in tree.iter(P_ + "sp", P_ + "pic", P_ + "graphicFrame"):
        other = _ph(sp)
        if other is None:
            continue
        if not by_type_only and ph.get("idx") is not None and other.get("idx") == ph.get("idx"):
            return sp
        other_kind = _ph_kind(other)
        same = (other_kind == kind or (kind in _TITLES and other_kind in _TITLES)
                or (kind in ("body", "obj", "subTitle") and other_kind in ("body", "obj")))
        if same and found_type is None:
            found_type = sp
    return found_type


def _xfrm(element):
    spPr = element.find("p:spPr", NS)
    if spPr is None:
        spPr = element.find("p:grpSpPr", NS)
    found = spPr.find("a:xfrm", NS) if spPr is not None else None
    if found is None:
        found = element.find("p:xfrm", NS)
    return found


def _frame(xfrm) -> tuple[int, int, int, int] | None:
    if xfrm is None:
        return None
    off, ext = xfrm.find("a:off", NS), xfrm.find("a:ext", NS)
    if off is None or ext is None:
        return None
    return int(off.get("x", 0)), int(off.get("y", 0)), int(ext.get("cx", 0)), int(ext.get("cy", 0))


# ---------------------------------------------------------------- fills and lines

def _fill(spPr, ctx: _Context, style_ref: str = "") -> dict:
    """{"fill": css} or {"grad": [[stop, css]...], "angle": deg} or {"img": url} or {} for none; `style_ref` is
    the fill the shape's style gives when its own properties give none."""
    if spPr is not None:
        for child in spPr:
            tag = child.tag.rsplit("}", 1)[-1]
            if tag == "noFill":
                return {}
            if tag == "solidFill":
                color = ctx.color(child)
                return {"fill": color} if color else {}
            if tag == "gradFill":
                stops = sorted(((int(gs.get("pos", 0)) / 1000, ctx.color(gs))
                                for gs in child.iterfind("a:gsLst/a:gs", NS)), key=lambda s: s[0])
                stops = [[round(pos, 1), color] for pos, color in stops if color]
                lin = child.find("a:lin", NS)
                angle = int(lin.get("ang", 0)) / 60000 if lin is not None else 90
                return {"grad": stops, "angle": round(angle + 90, 1)} if stops else {}
            if tag == "blipFill":
                url = _blip(child, ctx)
                return {"img": url} if url else {}
            if tag == "pattFill":
                color = ctx.color(child.find("a:fgClr", NS))
                return {"fill": color} if color else {}
            if tag == "grpFill":
                return {}
    return {"fill": style_ref} if style_ref else {}


def _line(spPr, ctx: _Context, style_ref: str = "") -> dict:
    ln = spPr.find("a:ln", NS) if spPr is not None else None
    width = round(int(ln.get("w", 12700)) / 12700, 2) if ln is not None and ln.get("w") else 0.75
    if ln is not None:
        if ln.find("a:noFill", NS) is not None:
            return {}
        color = ctx.color(ln.find("a:solidFill", NS))
        if color:
            return {"c": color, "w": width}
    return {"c": style_ref, "w": width} if style_ref else {}


def _style_refs(element, ctx: _Context) -> dict:
    """The colours a shape's style references stand for: its fill, line and text (fillRef, lnRef, fontRef)."""
    style = element.find("p:style", NS)
    out = {}
    if style is None:
        return out
    for key, tag in (("fill", "fillRef"), ("line", "lnRef"), ("font", "fontRef")):
        ref = style.find(f"a:{tag}", NS)
        if ref is not None and (tag == "fontRef" or ref.get("idx", "0") != "0"):
            out[key] = ctx.color(ref)
    return out


def _blip(holder, ctx: _Context) -> str:
    blip = holder.find("a:blip", NS)
    rid = blip.get(R_ + "embed") if blip is not None else None
    if not rid:
        return ""
    try:
        data = ctx.part.related_part(rid).blob
    except (KeyError, AttributeError):
        return ""
    rect = holder.find("a:srcRect", NS)
    crop = tuple(int(rect.get(k, 0)) / 100000 for k in ("l", "t", "r", "b")) if rect is not None else (0, 0, 0, 0)
    return ctx.pictures.url(data, crop)


def _background(trees, ctx: _Context) -> dict:
    """The slide's background: its own, else its layout's, else its master's; white when none says."""
    for tree in trees:
        bg = tree.find("p:cSld/p:bg", NS) if tree is not None else None
        if bg is None:
            continue
        pr = bg.find("p:bgPr", NS)
        if pr is not None:
            found = _fill(pr, ctx)
            if found:
                return found
        ref = bg.find("p:bgRef", NS)
        if ref is not None:
            color = ctx.color(ref)
            if color:
                return {"fill": color}
    return {"fill": "#" + ctx.scheme.get(ctx.mapping.get("bg1", "lt1"), "FFFFFF").lower()}


# ---------------------------------------------------------------- text

class _Chain:
    """Where a paragraph's and a run's look come from, nearest first: the shape's own list style, its layout's and
    master's placeholder, the shape style's text colour, then the master's text style and the presentation's
    default (see the module's rule)."""

    def __init__(self, own: list, rest: list, font_color: str = "") -> None:
        self.own, self.rest, self.font_color = own, rest, font_color

    def levels(self, level: int) -> tuple[list, list]:
        tag = f"a:lvl{level + 1}pPr"

        def pick(styles: list) -> list:
            return [found for s in styles if s is not None for found in [s.find(tag, NS)] if found is not None]
        return pick(self.own), pick(self.rest)


def _first(elements: list, getter):
    for element in elements:
        if element is None:
            continue
        value = getter(element)
        if value is not None:
            return value
    return None


def _spacing(holder, size: float) -> float | None:
    if holder is None:
        return None
    pts = holder.find("a:spcPts", NS)
    if pts is not None:
        return int(pts.get("val", 0)) / 100
    pct = holder.find("a:spcPct", NS)
    if pct is not None:
        return int(pct.get("val", 0)) / 100000 * size * 1.2
    return None


def _paragraphs(body, chain: _Chain, ctx: _Context, color: str = "", scale: float = 1.0) -> list[dict]:
    """A text body's paragraphs as the page draws them: alignment, indents, spacing, bullet or number, and runs
    each with its own size, weight, slant, underline, colour and typeface."""
    out = []
    counters: dict[int, tuple[str, int]] = {}
    for p in body.iterfind("a:p", NS):
        pPr = p.find("a:pPr", NS)
        level = int(pPr.get("lvl", 0)) if pPr is not None else 0
        own, rest = chain.levels(level)
        props = [pPr, *own, *rest]
        defs = [x.find("a:defRPr", NS) for x in own], [x.find("a:defRPr", NS) for x in rest]

        def attr(name, default=None, props=props):
            found = _first(props, lambda e: e.get(name))
            return found if found is not None else default

        def run_attr(rPr, name, defs=defs):
            return _first([rPr, *defs[0], *defs[1]], lambda e: e.get(name))

        def run_color(rPr, defs=defs):
            found = _first([rPr, *defs[0]], lambda e: ctx.color(e.find("a:solidFill", NS)) or None)
            if found:
                return found
            if color:
                return color
            if chain.font_color:
                return chain.font_color
            return _first(defs[1], lambda e: ctx.color(e.find("a:solidFill", NS)) or None) or ctx.color(
                _scheme("tx1"))

        def run_font(rPr, script, defs=defs):
            return _first([rPr, *defs[0], *defs[1]], lambda e: (e.find(f"a:{script}", NS).get("typeface")
                                                                 if e.find(f"a:{script}", NS) is not None else None))

        runs, first_size, first_color = [], None, None
        for child in p:
            tag = child.tag.rsplit("}", 1)[-1]
            if tag not in ("r", "br", "fld"):
                continue
            rPr = child.find("a:rPr", NS)
            size = int(run_attr(rPr, "sz") or SIZE * 100) / 100 * scale
            if tag == "br":
                runs.append({"t": "\n", "s": round(size, 1)})
                continue
            text = child.findtext("a:t", "", NS)
            run = {"t": text, "s": round(size, 1)}
            link = rPr is not None and rPr.find("a:hlinkClick", NS) is not None
            ink = ctx.color(_scheme("hlink")) if link and not (
                rPr is not None and rPr.find("a:solidFill", NS) is not None) else run_color(rPr)
            run["c"] = ink
            if run_attr(rPr, "b") in ("1", "true"):
                run["b"] = 1
            if run_attr(rPr, "i") in ("1", "true"):
                run["i"] = 1
            if (run_attr(rPr, "u") or "none") != "none" or link:
                run["u"] = 1
            if (run_attr(rPr, "strike") or "noStrike") != "noStrike":
                run["k"] = 1
            if run_attr(rPr, "cap") == "all":
                run["cap"] = 1
            if (base := run_attr(rPr, "baseline")) and base != "0":
                run["sup"] = 1 if int(base) > 0 else -1
            latin, east = ctx.font(run_font(rPr, "latin")), ctx.font(run_font(rPr, "ea"), True)
            run["f"] = [face for face in (latin, east) if face]
            runs.append(run)
            if first_size is None:
                first_size, first_color = size, ink
        end = p.find("a:endParaRPr", NS)
        size = first_size or int(run_attr(end, "sz") or SIZE * 100) / 100 * scale
        para = {"runs": runs, "s": round(size, 1), "a": attr("algn", "l"), "lvl": level}
        if (marL := attr("marL")) is not None:
            para["ml"] = pt(marL)
        if (indent := attr("indent")) is not None:
            para["in"] = pt(indent)
        before = _spacing(_first(props, lambda e: e.find("a:spcBef", NS)), size)
        after = _spacing(_first(props, lambda e: e.find("a:spcAft", NS)), size)
        line = _first(props, lambda e: e.find("a:lnSpc", NS))
        if before:
            para["sb"] = round(before, 1)
        if after:
            para["sa"] = round(after, 1)
        if line is not None:
            if line.find("a:spcPct", NS) is not None:
                para["lh"] = round(int(line.find("a:spcPct", NS).get("val", 100000)) / 100000, 3)
            elif line.find("a:spcPts", NS) is not None:
                para["lp"] = int(line.find("a:spcPts", NS).get("val", 0)) / 100
        kind = _first(props, lambda e: next((c for c in e if c.tag.rsplit("}", 1)[-1] in
                                             ("buNone", "buChar", "buAutoNum", "buBlip")), None))
        if kind is not None and runs and "".join(r["t"] for r in runs).strip():
            tag = kind.tag.rsplit("}", 1)[-1]
            mark = ""
            if tag == "buChar":
                mark = kind.get("char", "•")
                counters.pop(level, None)
            elif tag == "buAutoNum":
                form, start = kind.get("type", "arabicPeriod"), int(kind.get("startAt", 1))
                was = counters.get(level)
                n = was[1] + 1 if was and was[0] == form else start
                counters[level] = (form, n)
                for deeper in [k for k in counters if k > level]:
                    counters.pop(deeper)
                mark = auto_number(form, n)
            elif tag == "buBlip":
                mark = "•"
            if mark:
                bullet = {"t": mark}
                bu_color = _first(props, lambda e: ctx.color(e.find("a:buClr", NS)) or None)
                bullet["c"] = bu_color or first_color
                face = _first(props, lambda e: e.find("a:buFont", NS).get("typeface")
                              if e.find("a:buFont", NS) is not None else None)
                if face and not face.startswith("+"):
                    bullet["f"] = face
                share = _first(props, lambda e: e.find("a:buSzPct", NS).get("val")
                               if e.find("a:buSzPct", NS) is not None else None)
                bullet["s"] = round(size * (int(share) / 100000 if share else 1), 1)
                para["bu"] = bullet
        elif kind is None or kind.tag.endswith("buNone"):
            counters.pop(level, None)
        out.append(para)
    return out


def _scheme(name: str):
    from lxml import etree
    holder = etree.Element(A + "solidFill")
    etree.SubElement(holder, A + "schemeClr", val=name)
    return holder


def _text(element, ctx: _Context, layout_tree, master_tree, color: str = "") -> dict | None:
    """The text frame of a shape: its insets, anchoring, wrapping and paragraphs; None for one with no words."""
    body = element.find("p:txBody", NS)
    if body is None or not "".join(body.itertext()).strip():
        return None
    ph = _ph(element)
    inherited = []
    if ph is not None:
        inherited = [_find_ph(layout_tree, ph), _find_ph(master_tree, ph, by_type_only=True)]
    bodies = [body, *[x.find("p:txBody", NS) for x in inherited if x is not None]]
    prs = [b.find("a:bodyPr", NS) for b in bodies if b is not None]

    def body_attr(name, default):
        found = _first(prs, lambda e: e.get(name))
        return found if found is not None else default

    if ph is not None:
        kind = _ph_kind(ph)
        style = ctx.master.styles["titleStyle" if kind in _TITLES else
                                  "bodyStyle" if kind in ("body", "obj", "subTitle") else "otherStyle"]
        rest = [*[b.find("a:lstStyle", NS) for b in bodies[1:] if b is not None], style, ctx.default_style]
    else:
        rest = [ctx.default_style, ctx.master.styles["otherStyle"]]
    refs = _style_refs(element, ctx)
    chain = _Chain([body.find("a:lstStyle", NS)], rest, refs.get("font", ""))
    fit = _first(prs, lambda e: e.find("a:normAutofit", NS))
    scale = int(fit.get("fontScale", 100000)) / 100000 if fit is not None else 1.0
    insets = [pt(body_attr(k, d)) for k, d in zip(("lIns", "tIns", "rIns", "bIns"), INSETS)]
    return {"anchor": body_attr("anchor", "t"), "ins": insets, "wrap": body_attr("wrap", "square") != "none",
            "vert": body_attr("vert", "horz") not in ("horz", ""),
            "paras": _paragraphs(body, chain, ctx, color, scale)}


# ---------------------------------------------------------------- tables and charts

def _table(tbl, ctx: _Context) -> dict:
    """A table's columns, rows and cells: each cell's text, fill, margins, anchoring and borders, and how many
    columns and rows it spans. A table drawn by a table style and no fills of its own takes the look of PowerPoint's
    default style (Medium Style 2, accent 1): the header in the accent, rows banded in its tints."""
    pr = tbl.find("a:tblPr", NS)
    header = pr is not None and pr.get("firstRow") in ("1", "true")
    banded = pr is not None and pr.get("bandRow") in ("1", "true")
    styled = pr is not None and pr.find("a:tableStyleId", NS) is not None
    accent = ctx.scheme.get("accent1", "4472C4")
    columns = [pt(c.get("w", 0)) for c in tbl.iterfind("a:tblGrid/a:gridCol", NS)]
    rows = []
    for r, tr in enumerate(tbl.iterfind("a:tr", NS)):
        cells = []
        for tc in tr.iterfind("a:tc", NS):
            if tc.get("hMerge") in ("1", "true") or tc.get("vMerge") in ("1", "true"):
                cells.append(None)
                continue
            tcPr = tc.find("a:tcPr", NS)
            fill = _fill(tcPr, ctx) if tcPr is not None else {}
            ink = ""
            if not fill and styled:
                if header and r == 0:
                    fill, ink = {"fill": "#" + accent.lower()}, ctx.color(_scheme("lt1"))
                else:
                    from mibo.shell.office.preview_kit import css, modified
                    share = 40000 if banded and (r - header) % 2 == 0 else 20000
                    fill = {"fill": css(*modified(accent, [("lumMod", share), ("lumOff", 100000 - share)]))}
            body = tc.find("a:txBody", NS)
            chain = _Chain([body.find("a:lstStyle", NS) if body is not None else None], [ctx.default_style])
            cell = {"paras": _paragraphs(body, chain, ctx, ink) if body is not None else [], **fill}
            if styled and header and r == 0:
                for para in cell["paras"]:
                    for run in para["runs"]:
                        run["b"] = 1
            for key, name in (("cs", "gridSpan"), ("rs", "rowSpan")):
                if int(tc.get(name, 1)) > 1:
                    cell[key] = int(tc.get(name))
            if tcPr is not None:
                cell["ins"] = [pt(tcPr.get(k, d)) for k, d in (("marL", 91440), ("marT", 45720), ("marR", 91440),
                                                                ("marB", 45720))]
                cell["anchor"] = tcPr.get("anchor", "t")
                edges = {}
                for side in ("L", "T", "R", "B"):
                    line = _line_of(tcPr.find(f"a:ln{side}", NS), ctx)
                    if line:
                        edges[side.lower()] = line
                if edges:
                    cell["edges"] = edges
            elif styled:
                cell["edges"] = {side: {"c": ctx.color(_scheme("lt1")), "w": 1} for side in "ltrb"}
            cells.append(cell)
        rows.append({"h": pt(tr.get("h", 0)), "cells": cells})
    return {"cols": columns, "rows": rows}


def _line_of(ln, ctx: _Context) -> dict:
    if ln is None or ln.find("a:noFill", NS) is not None:
        return {}
    color = ctx.color(ln.find("a:solidFill", NS))
    return {"c": color, "w": round(int(ln.get("w", 12700)) / 12700, 2)} if color else {}


def _chart_ink(holder, fallback: str, ctx: _Context) -> str:
    """The colour of a chart part's text: its own text properties' (c:txPr), else `fallback`."""
    rpr = holder.find("c:txPr/a:p/a:pPr/a:defRPr", NS) if holder is not None else None
    return (ctx.color(rpr.find("a:solidFill", NS)) if rpr is not None else "") or fallback


def _chart_line(holder, ctx: _Context) -> str:
    """The colour of a chart part's line (c:spPr/a:ln): "none" when it has no fill, "" when it gives none."""
    ln = holder.find("c:spPr/a:ln", NS) if holder is not None else None
    if ln is None:
        return ""
    return "none" if ln.find("a:noFill", NS) is not None else ctx.color(ln.find("a:solidFill", NS))


def _chart(part, ctx: _Context) -> dict | None:
    """A chart's kind, categories, series with their colours and the labels shown on them, from its own numbers,
    and the colours of its text and lines. Text takes its part's own text properties, then the chart's, then the
    theme's Text 1, all through the slide's colour map, as PowerPoint colours a chart's text from the deck's theme
    (ISO/IEC 29500-1 21.2, c:txPr), so a dark deck's chart reads in its light text colour."""
    try:
        chart = part.chart
        plot = chart.plots[0]
    except (AttributeError, IndexError, KeyError, ValueError):
        return None
    space = chart._chartSpace
    ink = _chart_ink(space, ctx.color(_scheme("tx1")), ctx)
    axes = space.find("c:chart/c:plotArea", NS)
    category = next((found for found in (axes.find("c:catAx", NS), axes.find("c:dateAx", NS)) if found is not None),
                    None)
    value = axes.find("c:valAx", NS)
    plot_labels = _chart_ink(plot._element.find("c:dLbls", NS), ink, ctx)
    name = str(chart.chart_type).split(" ")[0].upper()
    kind = ("doughnut" if "DOUGHNUT" in name else "pie" if "PIE" in name else "line" if "LINE" in name or
            "XY" in name or "SCATTER" in name else "area" if "AREA" in name else "bar" if name.startswith("BAR")
            else "col")
    accents = [ctx.scheme.get(f"accent{n}", "808080") for n in range(1, 7)]
    labels_on = plot.has_data_labels
    series = []
    for n, ser in enumerate(plot.series):
        element = ser._element
        spPr = element.find("c:spPr", NS)
        color = ""
        if spPr is not None:
            color = ctx.color(spPr.find("a:solidFill", NS)) or ctx.color(spPr.find("a:ln/a:solidFill", NS))
        values = [None if v is None else float(v) for v in ser.values]
        form = element.findtext("c:val/c:numRef/c:numCache/c:formatCode", "General", NS)
        dlbls = element.find("c:dLbls", NS)
        if dlbls is not None and dlbls.find("c:numFmt", NS) is not None:
            form = dlbls.find("c:numFmt", NS).get("formatCode", form)
        shown = labels_on or (dlbls is not None and dlbls.find("c:showVal", NS) is not None
                              and dlbls.find("c:showVal", NS).get("val") in ("1", "true"))
        entry = {"name": str(ser.name or ""), "v": values, "c": color or "#" + accents[n % 6].lower(),
                 "lab": [formatted(v, form) if v is not None else "" for v in values] if shown else [],
                 "li": _chart_ink(dlbls, plot_labels, ctx)}
        if kind in ("pie", "doughnut"):
            points, edges = {}, []
            for dpt in element.iterfind("c:dPt", NS):
                idx = int(dpt.find("c:idx", NS).get("val", 0))
                points[idx] = ctx.color(dpt.find("c:spPr/a:solidFill", NS))
                edges.append(_chart_line(dpt, ctx))
            entry["pts"] = [points.get(k) or "#" + accents[k % 6].lower() for k in range(len(values))]
            entry["edge"] = next((edge for edge in edges if edge), "") or _chart_line(element, ctx)
        series.append(entry)
    try:
        categories = [str(c) for c in plot.categories]
    except (AttributeError, IndexError, ValueError):
        categories = []
    return {"type": kind, "cats": categories, "series": series, "legend": bool(chart.has_legend),
            "stack": "STACKED" in name, "ink": _chart_ink(category, ink, ctx),
            "leg": _chart_ink(space.find("c:chart/c:legend", NS), ink, ctx),
            "grid": _chart_line(value.find("c:majorGridlines", NS) if value is not None else None, ctx),
            "axis": _chart_line(category, ctx)}


# ---------------------------------------------------------------- shapes

class _Place:
    """A group's mapping of its children's coordinates onto the slide."""

    def __init__(self, ox=0, oy=0, sx=1.0, sy=1.0, cx=0, cy=0) -> None:
        self.ox, self.oy, self.sx, self.sy, self.cx, self.cy = ox, oy, sx, sy, cx, cy

    def frame(self, x, y, w, h) -> tuple[float, float, float, float]:
        return (self.ox + (x - self.cx) * self.sx, self.oy + (y - self.cy) * self.sy, w * self.sx, h * self.sy)

    def inner(self, xfrm) -> _Place:
        x, y, w, h = _frame(xfrm) or (0, 0, 0, 0)
        ch_off, ch_ext = xfrm.find("a:chOff", NS) if xfrm is not None else None, \
            xfrm.find("a:chExt", NS) if xfrm is not None else None
        cx, cy = (int(ch_off.get("x", 0)), int(ch_off.get("y", 0))) if ch_off is not None else (x, y)
        cw, chh = (int(ch_ext.get("cx", 0)), int(ch_ext.get("cy", 0))) if ch_ext is not None else (w, h)
        X, Y, W, H = self.frame(x, y, w, h)
        return _Place(X, Y, W / cw if cw else self.sx, H / chh if chh else self.sy, cx, cy)


def _box(element, place: _Place, inherited) -> dict | None:
    xfrm = _xfrm(element)
    found = _frame(xfrm)
    if found is None:
        for source in inherited:
            found = _frame(_xfrm(source)) if source is not None else None
            if found:
                xfrm = _xfrm(source)
                break
    if found is None:
        return None
    x, y, w, h = place.frame(*found)
    box = {"x": round(x / 12700, 1), "y": round(y / 12700, 1), "w": round(w / 12700, 1), "h": round(h / 12700, 1)}
    if xfrm is not None:
        if (rot := int(xfrm.get("rot", 0))):
            box["rot"] = round(rot / 60000, 2)
        if xfrm.get("flipH") in ("1", "true"):
            box["fh"] = 1
        if xfrm.get("flipV") in ("1", "true"):
            box["fv"] = 1
    return box


def _shapes(tree, ctx: _Context, out: list, place: _Place, layout_tree=None, master_tree=None,
            frame_only: bool = False) -> None:
    """The shapes of a shape tree in drawing order onto `out`; on a layout or master (`frame_only`) its
    placeholders are left out, as PowerPoint shows only the slide's."""
    for element in tree:
        tag = element.tag.rsplit("}", 1)[-1]
        if tag == "AlternateContent":
            chosen = element.find("{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback")
            if chosen is not None:
                _shapes(chosen, ctx, out, place, layout_tree, master_tree, frame_only)
            continue
        if tag not in ("sp", "cxnSp", "pic", "graphicFrame", "grpSp"):
            continue
        ph = _ph(element)
        if frame_only and ph is not None:
            continue
        if tag == "grpSp":
            _shapes(element, ctx, out, place.inner(_xfrm(element)), layout_tree, master_tree, frame_only)
            continue
        inherited = [_find_ph(layout_tree, ph), _find_ph(master_tree, ph, by_type_only=True)] if ph is not None \
            else []
        box = _box(element, place, inherited)
        if box is None:
            continue
        spPr = element.find("p:spPr", NS)
        refs = _style_refs(element, ctx)
        if tag == "pic":
            url = _blip(element.find("p:blipFill", NS), ctx)
            out.append({"k": "pic", **box, "img": url, **_line(spPr, ctx)})
            continue
        if tag == "graphicFrame":
            data = element.find("a:graphic/a:graphicData", NS)
            tbl = data.find("a:tbl", NS) if data is not None else None
            if tbl is not None:
                out.append({"k": "table", **box, **_table(tbl, ctx)})
                continue
            ref = data.find("c:chart", NS) if data is not None else None
            if ref is not None:
                try:
                    found = _chart(ctx.part.related_part(ref.get(R_ + "id")), ctx)
                except KeyError:
                    found = None
                if found:
                    out.append({"k": "chart", **box, "chart": found})
            continue
        geometry = spPr.find("a:prstGeom", NS) if spPr is not None else None
        prst = geometry.get("prst", "rect") if geometry is not None else (
            "rect" if spPr is None or spPr.find("a:custGeom", NS) is None else "custom")
        if tag == "cxnSp" or prst.endswith("line") or prst.startswith(("straightConnector", "bentConnector",
                                                                          "curvedConnector")):
            line = _line(spPr, ctx, refs.get("line", ""))
            if line:
                x1, y1 = box["x"], box["y"]
                x2, y2 = x1 + box["w"], y1 + box["h"]
                if box.get("fh"):
                    x1, x2 = x2, x1
                if box.get("fv"):
                    y1, y2 = y2, y1
                out.append({"k": "line", "x1": x1, "y1": y1, "x2": x2, "y2": y2, **line})
            continue
        shape = {"k": "sp", **box, "geom": prst if prst in ("rect", "roundRect", "ellipse") else "rect",
                 **_fill(spPr, ctx, refs.get("fill", ""))}
        if prst in POLYGONS:
            shape["poly"] = POLYGONS[prst]
        if prst == "roundRect":
            adj = geometry.find("a:avLst/a:gd", NS) if geometry is not None else None
            share = int(re.sub(r"\D", "", adj.get("fmla", "")) or 16667) / 100000 if adj is not None else 0.16667
            shape["r"] = round(min(box["w"], box["h"]) * share, 1)
        line = _line(spPr, ctx, refs.get("line", ""))
        if line:
            shape["ln"] = line
        text = _text(element, ctx, layout_tree, master_tree)
        if text:
            shape["text"] = text
        if text or "fill" in shape or "grad" in shape or "img" in shape or line:
            out.append(shape)


def _shows_master(element) -> bool:
    return element.get("showMasterSp", "1") not in ("0", "false")


def deck(data: bytes, most: int = SLIDES_MOST) -> dict:
    """The deck as the page draws it: {"w", "h"} in points, "slides" each {"bg", "shapes", "hidden"}, "count", and
    "cut" when it holds more slides than are drawn."""
    prs = Presentation(io.BytesIO(data))
    width, height = prs.slide_width or 9144000, prs.slide_height or 6858000
    pictures = Pictures()
    default_style = prs.part._element.find("p:defaultTextStyle", NS)
    masters: dict = {}
    slides = []
    for n, slide in enumerate(prs.slides):
        if n >= most:
            break
        layout = slide.slide_layout
        master_obj = layout.slide_master
        master = masters.setdefault(id(master_obj._element), _Master(master_obj))
        layout_tree, master_tree = layout._element.find("p:cSld/p:spTree", NS), master.element.find(
            "p:cSld/p:spTree", NS)
        shapes: list = []
        own = slide._element
        if _shows_master(own) and _shows_master(layout._element):
            _shapes(master_tree, _Context(master, master_obj.part, pictures, default_style), shapes, _Place(),
                    frame_only=True)
        if _shows_master(own):
            _shapes(layout_tree, _Context(master, layout.part, pictures, default_style), shapes, _Place(),
                    frame_only=True)
        ctx = _Context(master, slide.part, pictures, default_style)
        override = own.find("p:clrMapOvr/a:overrideClrMapping", NS)
        if override is not None:
            ctx.mapping = dict(override.attrib)
        _shapes(own.find("p:cSld/p:spTree", NS), ctx, shapes, _Place(), layout_tree, master_tree)
        background = _background([own, layout._element, master.element], ctx)
        slides.append({"bg": background, "shapes": shapes, **({"hidden": 1} if own.get("show") == "0" else {})})
    return {"w": pt(width), "h": pt(height), "slides": slides, "count": len(prs.slides),
            **({"cut": True} if len(prs.slides) > len(slides) else {})}
