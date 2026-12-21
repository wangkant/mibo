"""Draw a PowerPoint deck as one HTML page, to look at what office/pptx.py made without opening PowerPoint:
python tools/measure/deck_preview.py deck.pptx out.html [--columns 2] [--width 700] [--slides 1-6]

Each slide is drawn from its own shapes at their own positions, as python-pptx reads them: the layout's marks and
background, rectangles, rounded rectangles, ellipses, lines, text with its size, weight and colour (inherited from
the layout and master as PowerPoint inherits it), tables, pictures with their crop, and charts as simple bars, lines
or slices from their data. Text wraps as the browser wraps it, so a box whose text runs past it shows in red. A
headless browser takes a picture of the page; nothing here opens a window.
"""
from __future__ import annotations

import argparse
import base64
import colorsys
import html
import re
import sys
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE, PP_PLACEHOLDER
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.util import Emu

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
ALIAS = {"tx1": "dk1", "bg1": "lt1", "tx2": "dk2", "bg2": "lt2"}
FONTS = '"Segoe UI", "Microsoft YaHei", sans-serif'
# PowerPoint's single line spacing for these fonts, as a multiple of the size.
LINE = 1.22


class Deck:
    def __init__(self, path: str, width: float):
        self.deck = Presentation(path)
        self.px = width / Emu(self.deck.slide_width).inches  # pixels to the inch
        theme = etree.fromstring(self.deck.slide_master.part.part_related_by(RT.THEME).blob)
        self.scheme = {}
        for slot in theme.find(f".//{A}clrScheme"):
            value = slot[0].get("val") or slot[0].get("lastClr")
            self.scheme[etree.QName(slot).localname] = value
        self.master = self.deck.slide_master._element

    # ------------------------------------------------------------ colours

    def color(self, holder) -> str | None:
        """A CSS colour for the solidFill (or the colour element) under `holder`."""
        if holder is None:
            return None
        fill = holder if holder.tag in (A + "srgbClr", A + "schemeClr") else holder.find(A + "solidFill")
        if fill is None:
            return None
        node = fill if fill.tag in (A + "srgbClr", A + "schemeClr") else (fill[0] if len(fill) else None)
        if node is None:
            return None
        if node.tag == A + "srgbClr":
            value = node.get("val")
        elif node.tag == A + "schemeClr":
            value = self.scheme.get(ALIAS.get(node.get("val"), node.get("val")), "000000")
        else:
            return None
        r, g, b = (int(value[i:i + 2], 16) / 255 for i in (0, 2, 4))
        mod = node.find(A + "lumMod")
        off = node.find(A + "lumOff")
        if mod is not None or off is not None:
            h, lum, s = colorsys.rgb_to_hls(r, g, b)
            lum = lum * (int(mod.get("val")) / 100000 if mod is not None else 1) + (
                int(off.get("val")) / 100000 if off is not None else 0)
            r, g, b = colorsys.hls_to_rgb(h, min(1, lum), s)
        alpha = node.find(A + "alpha")
        a = int(alpha.get("val")) / 100000 if alpha is not None else 1
        return f"rgba({round(r * 255)},{round(g * 255)},{round(b * 255)},{a:.2f})"

    # ------------------------------------------------------------ inheritance

    def _levels(self, slide, shape, level: int) -> list:
        """The lvlNpPr elements that hold a paragraph's inherited look, nearest first."""
        tag = f"{A}lvl{level + 1}pPr"
        out = []
        body = shape._element.find(P + "txBody")
        if body is not None and body.find(A + "lstStyle") is not None:
            out.append(body.find(A + "lstStyle").find(tag))
        kind = "other"
        if shape.is_placeholder:
            fmt = shape.placeholder_format
            kind = ("title" if fmt.type in (PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE) else
                    "body" if fmt.type in (PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT, PP_PLACEHOLDER.SUBTITLE)
                    else "other")
            for owner in (slide.slide_layout, self.deck.slide_master):
                for ph in owner.placeholders:
                    if ph.placeholder_format.idx == fmt.idx or (
                            owner is self.deck.slide_master and ph.placeholder_format.type == fmt.type):
                        found = ph._element.find(P + "txBody")
                        if found is not None and found.find(A + "lstStyle") is not None:
                            out.append(found.find(A + "lstStyle").find(tag))
                        break
        styles = self.master.find(P + "txStyles")
        out.append(styles.find({"title": P + "titleStyle", "body": P + "bodyStyle"}.get(kind, P + "otherStyle"))
                   .find(tag))
        return [e for e in out if e is not None]

    def _body_pr(self, slide, shape):
        """The bodyPr values (insets, anchor) of the shape, inherited from its layout placeholder."""
        found = {}
        chain = [shape._element]
        if shape.is_placeholder:
            idx = shape.placeholder_format.idx
            chain += [ph._element for ph in slide.slide_layout.placeholders if ph.placeholder_format.idx == idx]
        for element in chain:
            body = element.find(P + "txBody")
            pr = body.find(A + "bodyPr") if body is not None else None
            if pr is not None:
                for key, value in pr.attrib.items():
                    found.setdefault(key, value)
        return found

    # ------------------------------------------------------------ drawing

    def box(self, left, top, width, height) -> str:
        p = self.px
        return (f"left:{Emu(left).inches * p:.1f}px;top:{Emu(top).inches * p:.1f}px;"
                f"width:{Emu(width).inches * p:.1f}px;height:{Emu(height).inches * p:.1f}px")

    def pt(self, size: float) -> float:
        return size * self.px / 72

    def text(self, slide, shape) -> str:
        frame = shape.text_frame
        pr = self._body_pr(slide, shape)
        ins = [int(pr.get(k, d)) for k, d in (("lIns", 91440), ("tIns", 45720), ("rIns", 91440), ("bIns", 45720))]
        anchor = {"ctr": "center", "b": "flex-end"}.get(pr.get("anchor", "t"), "flex-start")
        out = []
        number = {}
        for paragraph in frame.paragraphs:
            levels = self._levels(slide, shape, paragraph.level)
            ppr = paragraph._p.pPr

            def find(attr: str | None, tag: str | None = None, ppr=ppr, levels=levels):
                for holder in ([ppr] if ppr is not None else []) + levels:
                    if tag:
                        node = holder.find(A + tag)
                        if node is not None:
                            return node
                    elif holder.get(attr) is not None:
                        return holder.get(attr)
                return None

            def run_value(rpr, attr: str, levels=levels):
                if rpr is not None and rpr.get(attr) is not None:
                    return rpr.get(attr)
                for holder in levels:
                    d = holder.find(A + "defRPr")
                    if d is not None and d.get(attr) is not None:
                        return d.get(attr)
                return None

            def run_color(rpr, levels=levels):
                if rpr is not None and self.color(rpr):
                    return self.color(rpr)
                for holder in levels:
                    d = holder.find(A + "defRPr")
                    if d is not None and self.color(d):
                        return self.color(d)
                style = shape._element.find(P + "style")
                if style is not None and style.find(A + "fontRef") is not None:
                    return self.color(style.find(A + "fontRef").find(A + "schemeClr"))
                return "#000"

            align = {"ctr": "center", "r": "right"}.get(find("algn") or "l", "left")
            mar = int(find("marL") or 0)
            indent = int(find("indent") or 0)
            before = find(None, "spcBef")
            space = int(before.find(A + "spcPts").get("val")) / 100 if before is not None and before.find(
                A + "spcPts") is not None else 0
            runs = []
            first_size = None
            for r in paragraph._p.iter(A + "r"):
                rpr = r.find(A + "rPr")
                size = int(run_value(rpr, "sz") or 1800) / 100
                first_size = first_size or size
                bold = run_value(rpr, "b") in ("1", "true")
                italic = run_value(rpr, "i") in ("1", "true")
                latin = rpr.find(A + "latin") if rpr is not None else None
                font = f'"{latin.get("typeface")}", {FONTS}' if latin is not None and not latin.get(
                    "typeface").startswith("+") else FONTS
                t = r.find(A + "t").text or ""
                runs.append(f'<span style="font-size:{self.pt(size):.1f}px;font-weight:{700 if bold else 400};'
                            f'font-style:{"italic" if italic else "normal"};color:{run_color(rpr)};font-family:{font}">'
                            f"{html.escape(t)}</span>")
            for fld in paragraph._p.iter(A + "fld"):
                rpr = fld.find(A + "rPr")
                size = int(run_value(rpr, "sz") or 1800) / 100
                first_size = first_size or size
                runs.append(f'<span style="font-size:{self.pt(size):.1f}px;color:{run_color(rpr)}">'
                            f"{html.escape(fld.find(A + 't').text or '')}</span>")
            size = first_size or int(run_value(None, "sz") or 1800) / 100
            bullet = ""
            if find(None, "buNone") is None and runs:
                char, auto = find(None, "buChar"), find(None, "buAutoNum")
                color = find(None, "buClr")
                bcolor = self.color(color[0]) if color is not None else "inherit"
                if auto is not None:
                    n = number.get(paragraph.level, int(auto.get("startAt", 1)))
                    number[paragraph.level] = n + 1
                    bullet = f"{n}."
                elif char is not None:
                    bullet = char.get("char")
                if bullet:
                    bullet = (f'<span style="position:absolute;left:{(mar + indent) / 914400 * self.px:.1f}px;'
                              f'color:{bcolor};font-size:{self.pt(size):.1f}px">{html.escape(bullet)}</span>')
            out.append(f'<div style="position:relative;text-align:{align};padding-left:{mar / 914400 * self.px:.1f}px;'
                       f'margin-top:{self.pt(space):.1f}px;line-height:{LINE};min-height:{self.pt(size) * LINE:.1f}px">'
                       f'{bullet}{"".join(runs)}</div>')
        pad = ";".join(f"padding-{side}:{v / 914400 * self.px:.1f}px"
                       for side, v in zip(("left", "top", "right", "bottom"), ins))
        return (f'<div class="tf" style="{pad};justify-content:{anchor}">{"".join(out)}</div>')

    def geometry(self, element) -> tuple[str, str]:
        """(CSS for the shape's outline and fill, the preset's name)."""
        sppr = element.find(P + "spPr")
        geom = sppr.find(A + "prstGeom") if sppr is not None else None
        prst = geom.get("prst") if geom is not None else "rect"
        css = []
        fill = self.color(sppr) if sppr is not None else None
        style = element.find(P + "style")
        if fill is None and sppr is not None and sppr.find(A + "noFill") is None and style is not None:
            fill = self.color(style.find(A + "fillRef").find(A + "schemeClr"))
        if fill:
            css.append(f"background:{fill}")
        ln = sppr.find(A + "ln") if sppr is not None else None
        if ln is not None and ln.find(A + "noFill") is None and self.color(ln):
            width = int(ln.get("w", 12700)) / 12700
            css.append(f"border:{self.pt(width):.1f}px solid {self.color(ln)};box-sizing:border-box")
        if prst == "ellipse":
            css.append("border-radius:50%")
        elif prst == "roundRect":
            gd = geom.find(f"{A}avLst/{A}gd")
            adj = int(gd.get("fmla").split()[-1]) / 100000 if gd is not None else 0.16667
            ext = element.find(f"{P}spPr/{A}xfrm/{A}ext")
            short = min(int(ext.get("cx")), int(ext.get("cy"))) / 914400 * self.px
            css.append(f"border-radius:{adj * short:.1f}px")
        return ";".join(css), prst

    def shapes(self, slide, shapes) -> str:
        out = []
        for shape in shapes:
            kind = shape.shape_type
            if kind == MSO_SHAPE_TYPE.GROUP:
                out.append(self.shapes(slide, shape.shapes))
                continue
            where = self.box(shape.left, shape.top, shape.width, shape.height)
            if kind == MSO_SHAPE_TYPE.PICTURE:
                cl, ct, cr, cb = shape.crop_left, shape.crop_top, shape.crop_right, shape.crop_bottom
                w = Emu(shape.width).inches * self.px / (1 - cl - cr)
                h = Emu(shape.height).inches * self.px / (1 - ct - cb)
                data = base64.b64encode(shape.image.blob).decode()
                out.append(f'<div class="s" style="{where};overflow:hidden"><img src="data:{shape.image.content_type};'
                           f'base64,{data}" style="position:absolute;left:{-cl * w:.1f}px;top:{-ct * h:.1f}px;'
                           f'width:{w:.1f}px;height:{h:.1f}px"></div>')
            elif kind == MSO_SHAPE_TYPE.LINE or shape._element.tag == P + "cxnSp":
                ln = shape._element.find(f"{P}spPr/{A}ln")
                color = self.color(ln) or "#999"
                width = int(ln.get("w", 12700)) / 12700 if ln is not None else 1
                out.append(f'<div class="s" style="{where};border-top:{self.pt(width):.1f}px solid {color};'
                           f'height:0"></div>')
            elif shape.has_chart:
                out.append(f'<div class="s" style="{where}">{self.chart(shape)}</div>')
            elif shape.has_table:
                out.append(f'<div class="s" style="{where}">{self.table(slide, shape)}</div>')
            else:
                css, _ = self.geometry(shape._element)
                inner = self.text(slide, shape) if shape.has_text_frame and shape.text_frame.text else ""
                out.append(f'<div class="s" style="{where};{css}">{inner}</div>')
        return "".join(out)

    def table(self, slide, shape) -> str:
        grid = shape.table
        rows = []
        for row in grid.rows:
            cells = []
            for cell in row.cells:
                fill = self.color(cell._tc.tcPr) if cell._tc.tcPr is not None else None
                words = []
                for paragraph in cell.text_frame.paragraphs:
                    algn = (paragraph._p.pPr.get("algn") if paragraph._p.pPr is not None else None) or "l"
                    spans = []
                    for r in paragraph.runs:
                        rpr = r._r.find(A + "rPr")
                        size = r.font.size.pt if r.font.size else 18
                        spans.append(f'<span style="font-size:{self.pt(size):.1f}px;font-weight:'
                                     f'{700 if r.font.bold else 400};color:{self.color(rpr) or "#222"}">'
                                     f"{html.escape(r.text)}</span>")
                    words.append(f'<div style="text-align:{ {"r": "right", "ctr": "center"}.get(algn, "left")}">'
                                 f'{"".join(spans)}</div>')
                cells.append(f'<td style="background:{fill or "transparent"};width:'
                             f'{Emu(grid.columns[len(cells)].width).inches * self.px:.1f}px;height:'
                             f'{Emu(row.height).inches * self.px:.1f}px">{"".join(words)}</td>')
            rows.append(f'<tr>{"".join(cells)}</tr>')
        return f'<table>{"".join(rows)}</table>'

    def chart(self, shape) -> str:
        chart = shape.chart
        plot = chart.plots[0]
        cats = [str(c) for c in plot.categories]
        series = []
        for s in plot.series:
            sppr = s._element.find(C + "spPr")
            color = None
            if sppr is not None:
                color = self.color(sppr) or self.color(sppr.find(A + "ln"))
            points = [self.color(dpt.find(C + "spPr")) for dpt in s._element.findall(C + "dPt")]
            fmt = s._element.find(f"{C}dLbls/{C}numFmt")
            series.append((s.name, list(s.values), color or "#888", points, fmt.get("formatCode") if fmt is not None
                           else "General"))
        w = Emu(shape.width).inches * self.px
        h = Emu(shape.height).inches * self.px
        tag = chart.chart_type
        name = str(tag)
        svg = [f'<svg width="{w:.0f}" height="{h:.0f}" style="font-family:{html.escape(FONTS)}">']
        small = self.pt(12)

        def label(value, form):
            decimals = len(re.search(r"0\.(0+)", form)[1]) if re.search(r"0\.(0+)", form) else 0
            text = f"{value:,.{decimals}f}" if "," in form else f"{value:.{decimals}f}"
            return text + ("%" if '"%"' in form else "")

        if "PIE" in name:
            import math
            values = series[0][1]
            total = sum(v or 0 for v in values)
            cx, cy, r = w / 2, h / 2, min(w, h) * 0.32
            angle = -math.pi / 2
            for k, v in enumerate(values):
                part = (v or 0) / total * 2 * math.pi
                x1, y1 = cx + r * math.cos(angle), cy + r * math.sin(angle)
                x2, y2 = cx + r * math.cos(angle + part), cy + r * math.sin(angle + part)
                color = series[0][3][k] if k < len(series[0][3]) else "#888"
                svg.append(f'<path d="M{cx},{cy} L{x1:.1f},{y1:.1f} A{r},{r} 0 {1 if part > math.pi else 0} 1 '
                           f'{x2:.1f},{y2:.1f} Z" fill="{color}" stroke="#fff" stroke-width="2"/>')
                mid = angle + part / 2
                lx, ly = cx + (r + 30) * math.cos(mid), cy + (r + 30) * math.sin(mid)
                svg.append(f'<text x="{lx:.1f}" y="{ly:.1f}" font-size="{small:.1f}" text-anchor='
                           f'"{"start" if math.cos(mid) > 0.2 else "end" if math.cos(mid) < -0.2 else "middle"}">'
                           f"{html.escape(cats[k])}, {label(v, series[0][4])}</text>")
                angle += part
        else:
            top = 30 if len(series) > 1 else 14
            left, bottom = 46, h - 26
            values = [v for s in series for v in s[1] if v is not None]
            most = max(values) * 1.15 or 1
            for k in range(5):
                y = bottom - (bottom - top) * k / 4
                svg.append(f'<line x1="{left}" x2="{w - 6}" y1="{y:.1f}" y2="{y:.1f}" stroke="#ddd"/>'
                           f'<text x="{left - 6}" y="{y + 4:.1f}" font-size="{small:.1f}" text-anchor="end" '
                           f'fill="#666">{most * k / 4:.0f}</text>')
            step = (w - left - 6) / len(cats)
            for k, cat in enumerate(cats):
                svg.append(f'<text x="{left + step * (k + 0.5):.1f}" y="{h - 8}" font-size="{self.pt(14):.1f}" '
                           f'text-anchor="middle">{html.escape(cat)}</text>')
            for n, (sname, vals, color, _, form) in enumerate(series):
                if "LINE" in name:
                    pts = [(left + step * (k + 0.5), bottom - (bottom - top) * v / most) for k, v in enumerate(vals)
                           if v is not None]
                    svg.append(f'<polyline fill="none" stroke="{color}" stroke-width="3" points="'
                               f'{" ".join(f"{x:.1f},{y:.1f}" for x, y in pts)}"/>')
                    for x, y in pts:
                        svg.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="{color}"/>')
                    for (x, y), v in zip(pts, [v for v in vals if v is not None]):
                        svg.append(f'<text x="{x:.1f}" y="{y - 8:.1f}" font-size="{small:.1f}" text-anchor="middle">'
                                   f"{label(v, form)}</text>")
                else:
                    width = step / (1 + 0.8) / len(series)
                    for k, v in enumerate(vals):
                        if v is None:
                            continue
                        x = left + step * k + (step - width * len(series)) / 2 + n * width
                        y = bottom - (bottom - top) * v / most
                        svg.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{width:.1f}" height="{bottom - y:.1f}" '
                                   f'fill="{color}"/><text x="{x + width / 2:.1f}" y="{y - 5:.1f}" '
                                   f'font-size="{small:.1f}" text-anchor="middle">{label(v, form)}</text>')
                if len(series) > 1:
                    svg.append(f'<rect x="{left + n * 160}" y="4" width="12" height="12" fill="{color}"/>'
                               f'<text x="{left + n * 160 + 18}" y="15" font-size="{self.pt(14):.1f}">'
                               f"{html.escape(sname)}</text>")
        svg.append("</svg>")
        return "".join(svg)

    def background(self, owner) -> str | None:
        bg = owner._element.find(f"{P}cSld/{P}bg/{P}bgPr")
        return self.color(bg) if bg is not None else None

    def slide(self, n: int, slide) -> str:
        layout = slide.slide_layout
        ref = self.master.find(f"{P}cSld/{P}bg/{P}bgRef")
        color = self.background(slide) or self.background(layout) or (
            self.color(ref[0]) if ref is not None and len(ref) else None) or "#fff"
        marks = "".join(self.shapes(slide, [s]) for s in layout.shapes if not s.is_placeholder)
        w = Emu(self.deck.slide_width).inches * self.px
        h = Emu(self.deck.slide_height).inches * self.px
        return (f'<div class="cell"><div class="slide" style="width:{w:.0f}px;height:{h:.0f}px;background:{color}">'
                f'{marks}{self.shapes(slide, slide.shapes)}</div><div class="cap">{n} · {layout.name}</div></div>')


PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"><style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{background:#e9ecef;padding:14px;font-family:{fonts}}}
.grid{{display:grid;grid-template-columns:repeat({columns},{width}px);gap:16px 18px}}
.slide{{position:relative;overflow:hidden;box-shadow:0 1px 4px rgba(0,0,0,.25)}}
.s{{position:absolute}}
.tf{{position:absolute;inset:0;display:flex;flex-direction:column;overflow:visible}}
.cap{{font-size:12px;color:#555;margin-top:4px}}
table{{border-collapse:collapse;table-layout:fixed}} td{{padding:2px 6px;vertical-align:middle;overflow:hidden}}
</style></head><body><div class="grid">{slides}</div>
<script>
// A text frame whose text runs past its shape is outlined in red.
for (const tf of document.querySelectorAll('.tf')) {{
  const box = tf.parentElement.getBoundingClientRect();
  let bottom = 0; for (const c of tf.children) bottom = Math.max(bottom, c.getBoundingClientRect().bottom);
  if (bottom > box.bottom + 2) tf.parentElement.style.outline = '2px solid red';
}}
</script></body></html>"""


def main(argv: list[str]) -> int:
    args = argparse.ArgumentParser()
    args.add_argument("deck")
    args.add_argument("out")
    args.add_argument("--columns", type=int, default=2)
    args.add_argument("--width", type=float, default=700)
    args.add_argument("--slides", default="")
    opts = args.parse_args(argv)
    deck = Deck(opts.deck, opts.width)
    chosen = list(enumerate(deck.deck.slides, 1))
    if opts.slides:
        first, _, last = opts.slides.partition("-")
        chosen = chosen[int(first) - 1:int(last or first)]
    page = PAGE.format(fonts=FONTS, columns=opts.columns, width=int(opts.width),
                       slides="".join(deck.slide(n, s) for n, s in chosen))
    Path(opts.out).write_text(page, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
