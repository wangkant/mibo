"""A Word document as it looks, read from the .docx itself for the panel beside the chat (made.py, fileview.js): its
page size and margins, its header and footer, and each paragraph and table with the look Word gives it; the page
lays the blocks out on pages of that size.

Styles resolve as in Word (ECMA-376 17.7.2); text boxes, shapes, footnotes and comments are not drawn."""
from __future__ import annotations

import io

from docx import Document
from lxml import etree

from mibo.shell.office import preview_chart
from mibo.shell.office.preview_kit import (
    NS,
    PRESET,
    Pictures,
    auto_number,
    bare,
    css,
    modified,
    theme_colors,
    theme_fonts,
)

W_ = "{" + NS["w"] + "}"
R_ = "{" + NS["r"] + "}"
# The most blocks one preview carries [own choice: a long report still opens at once].
BLOCKS_MOST = 1500
# Word's sizes when a document gives none: 10 pt text, US Letter with 1 in margins.
SIZE = 10
PAGE = (612.0, 792.0, (72.0, 72.0, 72.0, 72.0))
# The private-use characters bullet fonts draw, as the characters they are (Symbol, Wingdings).
BULLETS = {"": "•", "": "▪", "": "➢", "": "✓", "": "❖", "": "□", "": "■",
           "": "➔", "​": "➢", "o": "◦", "§": "▪"}
_THEME_SLOTS = {"text1": "dk1", "text2": "dk2", "background1": "lt1", "background2": "lt2", "dark1": "dk1",
                "dark2": "dk2", "light1": "lt1", "light2": "lt2", "hyperlink": "hlink",
                "followedHyperlink": "folHlink"}


def _w(name: str) -> str:
    return W_ + name


def _on(element) -> bool | None:
    """A toggle property: on when present without a false value; None when absent."""
    if element is None:
        return None
    return element.get(_w("val"), "true") not in ("0", "false", "off", "none")


def _twips(value) -> float:
    return round(int(float(value)) / 20, 1)


class _Doc:
    def __init__(self, document) -> None:
        part = document.part
        self.part = part
        styles = part.styles.element
        self.styles = {s.get(_w("styleId")): s for s in styles.iterfind("w:style", NS)}
        self.default_para = next((s.get(_w("styleId")) for s in styles.iterfind("w:style", NS)
                                  if s.get(_w("type")) == "paragraph" and s.get(_w("default")) in ("1", "true")),
                                 None)
        defaults = styles.find("w:docDefaults", NS)
        self.default_r = defaults.find("w:rPrDefault/w:rPr", NS) if defaults is not None else None
        self.default_p = defaults.find("w:pPrDefault/w:pPr", NS) if defaults is not None else None
        theme = None
        for rel in part.rels.values():
            if rel.reltype.endswith("/theme"):
                theme = etree.fromstring(rel.target_part.blob)
        self.scheme, self.fonts = theme_colors(theme), theme_fonts(theme)
        try:
            self.numbering = part.numbering_part.element
        except (NotImplementedError, KeyError, AttributeError):
            self.numbering = None
        self.counters: dict[str, list[int]] = {}
        self.started: set[str] = set()
        self.pictures = Pictures()
        self.sections: list = []

    def chain(self, style_id: str | None, kind: str = "paragraph") -> list:
        """A style and the styles it is based on, nearest first."""
        out, seen = [], set()
        while style_id and style_id not in seen and style_id in self.styles:
            seen.add(style_id)
            style = self.styles[style_id]
            out.append(style)
            based = style.find("w:basedOn", NS)
            style_id = based.get(_w("val")) if based is not None else None
        return out

    def color(self, element, attr: str = "val") -> str:
        """A run's colour (its w:val) or a border's (its w:color): its theme colour with its shade or tint, else
        its value; "" for auto."""
        if element is None:
            return ""
        theme = element.get(_w("themeColor"))
        base = self.scheme.get(_THEME_SLOTS.get(theme, theme), "") if theme else ""
        if base:
            mods = []
            if shade := element.get(_w("themeShade")):
                mods.append(("lumMod", int(shade, 16) * 100000 // 255))
            if tint := element.get(_w("themeTint")):
                share = int(tint, 16) * 100000 // 255
                mods += [("lumMod", share), ("lumOff", 100000 - share)]
            return css(*modified(base, mods))
        value = element.get(_w(attr), "auto")
        return css(value) if len(value) == 6 and all(ch in "0123456789abcdefABCDEF" for ch in value) and value != "auto" else ""

    def font(self, fonts, east: bool) -> str:
        if fonts is None:
            return ""
        theme = fonts.get(_w("eastAsiaTheme" if east else "asciiTheme"))
        if theme:
            return self.fonts.get(f"{'mj' if theme.startswith('major') else 'mn'}-{'ea' if east else 'lt'}", "")
        return fonts.get(_w("eastAsia" if east else "ascii"), "") or (fonts.get(_w("hAnsi"), "") if not east else "")


def _first(elements, getter):
    for element in elements:
        if element is None:
            continue
        value = getter(element)
        if value is not None:
            return value
    return None


def _run_look(doc: _Doc, rPrs: list) -> dict:
    def child(name):
        return _first(rPrs, lambda e: e.find(f"w:{name}", NS))

    look = {}
    size = child("sz")
    look["s"] = int(size.get(_w("val"), SIZE * 2)) / 2 if size is not None else SIZE
    for key, name in (("b", "b"), ("i", "i"), ("k", "strike"), ("cap", "caps")):
        if _first(rPrs, lambda e, name=name: _on(e.find(f"w:{name}", NS))):
            look[key] = 1
    underline = child("u")
    if underline is not None and underline.get(_w("val"), "single") != "none":
        look["u"] = 1
    color = doc.color(child("color"))
    if color:
        look["c"] = color
    fonts = [doc.font(f, east) for east in (False, True)
             for f in [_first(rPrs, lambda e, east=east: e.find("w:rFonts", NS) if doc.font(
                 e.find("w:rFonts", NS), east) else None)]]
    look["f"] = [face for face in fonts if face]
    highlight = child("highlight")
    if highlight is not None and highlight.get(_w("val"), "none") in PRESET:
        look["hl"] = css(PRESET[highlight.get(_w("val"))])
    else:
        shade = child("shd")
        if shade is not None and len(shade.get(_w("fill"), "auto")) == 6:
            look["hl"] = css(shade.get(_w("fill")))
    vertical = child("vertAlign")
    if vertical is not None and vertical.get(_w("val")) in ("superscript", "subscript"):
        look["sup"] = 1 if vertical.get(_w("val")) == "superscript" else -1
    return look


def _number(doc: _Doc, numPr, rPrs: list) -> dict | None:
    """A list item's number or bullet as Word draws it, counting the list on."""
    if numPr is None or doc.numbering is None:
        return None
    num_id = numPr.find("w:numId", NS)
    level = numPr.find("w:ilvl", NS)
    num_id = num_id.get(_w("val")) if num_id is not None else None
    level = int(level.get(_w("val"), 0)) if level is not None else 0
    if not num_id or num_id == "0":
        return None
    num = doc.numbering.find(f"w:num[@w:numId='{num_id}']", NS)
    if num is None:
        return None
    abstract_id = num.find("w:abstractNumId", NS).get(_w("val"))
    abstract = doc.numbering.find(f"w:abstractNum[@w:abstractNumId='{abstract_id}']", NS)
    if abstract is None:
        return None
    lvls = {int(lv.get(_w("ilvl"), 0)): lv for lv in abstract.iterfind("w:lvl", NS)}
    lvl = lvls.get(level)
    if lvl is None:
        return None
    counters = doc.counters.setdefault(abstract_id, [0] * 9)
    if num_id not in doc.started:
        doc.started.add(num_id)
        for override in num.iterfind("w:lvlOverride", NS):
            start = override.find("w:startOverride", NS)
            if start is not None:
                k = int(override.get(_w("ilvl"), 0))
                counters[k] = int(start.get(_w("val"), 1)) - 1
    for k in range(9):
        if k not in lvls:
            continue
        if counters[k] == 0 and k < level:
            start = lvls[k].find("w:start", NS)
            counters[k] = int(start.get(_w("val"), 1)) if start is not None else 1
    if counters[level] == 0:
        start = lvl.find("w:start", NS)
        counters[level] = int(start.get(_w("val"), 1)) if start is not None else 1
    else:
        counters[level] += 1
    for deeper in range(level + 1, 9):
        counters[deeper] = 0
    form = lvl.find("w:numFmt", NS)
    form = form.get(_w("val"), "decimal") if form is not None else "decimal"
    text = lvl.find("w:lvlText", NS)
    text = text.get(_w("val"), "") if text is not None else ""
    if form == "bullet":
        label = BULLETS.get(text, text or "•")
    elif form == "none":
        label = text
    else:
        kinds = {"decimal": "arabicPlain", "lowerLetter": "alphaLcPlain", "upperLetter": "alphaUcPlain",
                 "lowerRoman": "romanLcPlain", "upperRoman": "romanUcPlain",
                 "decimalEnclosedCircle": "circleNumDbPlain", "chineseCounting": "arabicPlain"}
        label = text
        for k in range(9):
            label = label.replace(f"%{k + 1}", auto_number(kinds.get(form if k == level else "decimal",
                                                                     "arabicPlain"), max(counters[k], 1)))
    look = _run_look(doc, [lvl.find("w:rPr", NS), *rPrs])
    out = {"t": label, "s": look["s"]}
    if look.get("c"):
        out["c"] = look["c"]
    if look.get("b"):
        out["b"] = 1
    ind = lvl.find("w:pPr/w:ind", NS)
    if ind is not None:
        out["ind"] = ind
    return out


def _paragraph(doc: _Doc, p, header: bool = False) -> list:
    """A paragraph as one or more blocks: itself, split where a page break stands in it."""
    pPr = p.find("w:pPr", NS)
    style_id = pPr.find("w:pStyle", NS).get(_w("val")) if pPr is not None and pPr.find("w:pStyle", NS) is not None \
        else doc.default_para
    styles = doc.chain(style_id)
    pPrs = [pPr, *[s.find("w:pPr", NS) for s in styles], doc.default_p]
    para_rPrs = [*[s.find("w:rPr", NS) for s in styles], doc.default_r]

    def child(name):
        return _first(pPrs, lambda e: e.find(f"w:{name}", NS))

    block: dict = {}
    align = child("jc")
    if align is not None:
        block["a"] = {"center": "ctr", "right": "r", "end": "r", "both": "just", "distribute": "just"}.get(
            align.get(_w("val")), "l")
    numPr = child("numPr")
    number = _number(doc, numPr, para_rPrs)
    ind = _first(pPrs, lambda e: e.find("w:ind", NS))
    sources = [number.pop("ind")] if number and "ind" in number else []
    sources += [e.find("w:ind", NS) for e in pPrs if e is not None]
    for key, names in (("ml", ("left", "start")), ("mr", ("right", "end"))):
        value = _first(sources, lambda e, names=names: next((e.get(_w(n)) for n in names if e is not None and e.get(_w(n))),
                                               None))
        if value:
            block[key] = _twips(value)
    first = _first(sources, lambda e: e.get(_w("firstLine")) if e is not None else None)
    hanging = _first(sources, lambda e: e.get(_w("hanging")) if e is not None else None)
    if hanging:
        block["fi"] = -_twips(hanging)
    elif first:
        block["fi"] = _twips(first)
    del ind
    spacing = [e.find("w:spacing", NS) for e in pPrs if e is not None]
    for key, name in (("sb", "before"), ("sa", "after")):
        value = _first(spacing, lambda e, name=name: e.get(_w(name)))
        if value is not None:
            block[key] = _twips(value)
    line = _first(spacing, lambda e: e if e.get(_w("line")) else None)
    if line is not None:
        rule = line.get(_w("lineRule"), "auto")
        value = int(line.get(_w("line")))
        if rule == "auto":
            block["lh"] = round(value / 240, 3)
        else:
            block["lp"] = _twips(value)
    stops = sorted((_twips(tab.get(_w("pos"), 0)), {"end": "right"}.get(kind, kind), tab.get(_w("leader"), "none") != "none")
                   for e in pPrs if e is not None for tab in e.iterfind("w:tabs/w:tab", NS)
                   if (kind := tab.get(_w("val"), "left")) in ("left", "start", "center", "right", "end", "decimal"))
    if stops:
        block["tabs"] = [[at, kind if kind in ("center", "right") else "left", int(dots)] for at, kind, dots in stops]
    shade = child("shd")
    if shade is not None and len(shade.get(_w("fill"), "auto")) == 6:
        block["bg"] = css(shade.get(_w("fill")))
    if _on(child("keepNext")):
        block["kn"] = 1
    borders = child("pBdr")
    if borders is not None:
        edges = {}
        for side, key in (("top", "t"), ("bottom", "b"), ("left", "l"), ("right", "r")):
            edge = borders.find(f"w:{side}", NS)
            if edge is not None and edge.get(_w("val"), "nil") not in ("nil", "none"):
                edges[key] = {"c": doc.color(edge, "color") or "#000000", "w": round(int(edge.get(_w("sz"), 4)) / 8, 2),
                              "sp": int(edge.get(_w("space"), 0))}
        if edges:
            block["bd"] = edges
    if number:
        block["num"] = number
    before_break = _on(child("pageBreakBefore"))
    out = [{"break": 1}] if before_break and not header else []
    runs: list = []
    field = {"depth": 0, "instr": "", "shown": True}

    def add_run(r, extra_rPrs=()):
        rPr = r.find("w:rPr", NS)
        char_style = rPr.find("w:rStyle", NS).get(_w("val")) if rPr is not None and rPr.find(
            "w:rStyle", NS) is not None else None
        rPrs = [rPr, *extra_rPrs, *[s.find("w:rPr", NS) for s in doc.chain(char_style, "character")], *para_rPrs]
        look = _run_look(doc, rPrs)
        for child_el in r:
            tag = child_el.tag.rsplit("}", 1)[-1]
            if tag == "fldChar":
                kind = child_el.get(_w("fldCharType"))
                if kind == "begin":
                    field.update(depth=field["depth"] + 1, instr="", shown=False)
                elif kind == "separate":
                    if header and "PAGE" in field["instr"].upper():
                        runs.append({"field": "pages" if "NUMPAGES" in field["instr"].upper() else "page", **look})
                        field["shown"] = False
                    else:
                        field["shown"] = True
                elif kind == "end":
                    field.update(depth=max(field["depth"] - 1, 0), shown=True)
                continue
            if tag == "instrText":
                field["instr"] += child_el.text or ""
                continue
            if field["depth"] and not field["shown"]:
                continue
            if tag == "t":
                runs.append({"t": child_el.text or "", **look})
            elif tag == "tab":
                runs.append({"t": "\t", **look})
            elif tag in ("br", "cr"):
                if child_el.get(_w("type")) == "page" and not header:
                    runs.append({"break": 1})
                else:
                    runs.append({"t": "\n", **look})
            elif tag == "noBreakHyphen":
                runs.append({"t": "‑", **look})
            elif tag == "sym":
                runs.append({"t": BULLETS.get(chr(int(child_el.get(_w("char"), "2022"), 16)), "•"), **look})
            elif tag == "drawing":
                blip = child_el.find(".//a:blip", NS)
                extent = child_el.find(".//{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
                                       "extent")
                if extent is None:
                    continue
                w, h = (round(int(extent.get(side, 0)) / 12700, 1) for side in ("cx", "cy"))
                chart = child_el.find(".//c:chart", NS)
                if chart is not None and chart.get(R_ + "id") in doc.part.related_parts:
                    drawn = preview_chart.read(doc.part.related_parts[chart.get(R_ + "id")].blob, doc.scheme)
                    if drawn:
                        runs.append({"chart": preview_chart.ticked(drawn), "w": w, "h": h})
                if blip is None:
                    continue
                try:
                    data = doc.part.related_parts[blip.get(R_ + "embed")].blob
                except KeyError:
                    continue
                runs.append({"img": doc.pictures.url(data), "w": w, "h": h})

    def walk(parent, extra=()):
        for child_el in parent:
            tag = child_el.tag.rsplit("}", 1)[-1]
            if tag == "r":
                add_run(child_el, extra)
            elif tag in ("hyperlink", "ins", "smartTag", "customXml", "moveTo"):
                walk(child_el, extra)
            elif tag == "fldSimple":
                instr = (child_el.get(_w("instr")) or "").upper()
                if header and "PAGE" in instr:
                    look = _run_look(doc, para_rPrs)
                    runs.append({"field": "pages" if "NUMPAGES" in instr else "page", **look})
                else:
                    walk(child_el, extra)
            elif tag == "sdt":
                content = child_el.find("w:sdtContent", NS)
                if content is not None:
                    walk(content, extra)

    walk(p)
    size = (runs[0].get("s") if runs and "s" in runs[0] else None) or _run_look(doc, para_rPrs)["s"]
    part: list = []
    for run in runs:
        if run.get("break"):
            out.append({**block, "runs": part, "s": size})
            out.append({"break": 1})
            block.pop("num", None)
            part = []
        else:
            part.append(run)
    out.append({**block, "runs": part, "s": size})
    section = pPr.find("w:sectPr", NS) if pPr is not None else None
    if section is not None and not header:
        doc.sections.append(section)
        out.append({"break": 1, "section": len(doc.sections)})
    return out


def _continuous(section) -> bool:
    kind = section.find("w:type", NS) if section is not None else None
    return kind is not None and kind.get(_w("val")) == "continuous"


def _table(doc: _Doc, tbl) -> dict:
    """A table's columns, rows and cells: each cell's blocks, fill, alignment, and the columns and rows it spans;
    its border from the table's own properties or its style's."""
    tblPr = tbl.find("w:tblPr", NS)
    style_id = tblPr.find("w:tblStyle", NS).get(_w("val")) if tblPr is not None and tblPr.find(
        "w:tblStyle", NS) is not None else None
    sources = [tblPr, *[s.find("w:tblPr", NS) for s in doc.chain(style_id, "table")]]
    borders = _first(sources, lambda e: e.find("w:tblBorders", NS))
    border = ""
    if borders is not None:
        edge = next((b for b in borders if b.get(_w("val"), "nil") not in ("nil", "none")), None)
        if edge is not None:
            border = doc.color(edge, "color") or "#000000"
    columns = [_twips(c.get(_w("w"), 0)) for c in tbl.iterfind("w:tblGrid/w:gridCol", NS)]
    # Word goes by the cells' own widths, which a program that wrote the grid first need not have brought into it.
    for tr in tbl.iterfind("w:tr", NS):
        own = [tc.find("w:tcPr/w:tcW", NS) for tc in tr.iterfind("w:tc", NS)]
        if len(own) == len(columns) and all(one is not None and one.get(_w("type")) == "dxa" for one in own):
            columns = [_twips(one.get(_w("w"), 0)) for one in own]
            break
    rows: list = []
    origins: dict[int, dict] = {}
    for tr in tbl.iterfind("w:tr", NS):
        cells, column = [], 0
        for tc in tr.iterfind("w:tc", NS):
            tcPr = tc.find("w:tcPr", NS)
            span = int(tcPr.find("w:gridSpan", NS).get(_w("val"), 1)) if tcPr is not None and tcPr.find(
                "w:gridSpan", NS) is not None else 1
            merge = tcPr.find("w:vMerge", NS) if tcPr is not None else None
            if merge is not None and merge.get(_w("val"), "continue") == "continue" and column in origins:
                origins[column]["rs"] = origins[column].get("rs", 1) + 1
                cells.append(None)
                column += span
                continue
            blocks = []
            for child in tc:
                tag = child.tag.rsplit("}", 1)[-1]
                if tag == "p":
                    blocks += [b for b in _paragraph(doc, child) if not b.get("break")]
                elif tag == "tbl":
                    blocks.append({"table": _table(doc, child)})
            cell = {"blocks": blocks}
            if span > 1:
                cell["cs"] = span
            if tcPr is not None:
                shade = tcPr.find("w:shd", NS)
                if shade is not None and len(shade.get(_w("fill"), "auto")) == 6:
                    cell["bg"] = css(shade.get(_w("fill")))
                edges = {name: ({"c": doc.color(edge, "color") or "#000000", "w": round(int(edge.get(_w("sz"), 4)) / 8, 2)}
                                if edge.get(_w("val"), "nil") not in ("nil", "none") else None)
                         for side, name in (("top", "Top"), ("bottom", "Bottom"), ("left", "Left"), ("start", "Left"), ("right", "Right"), ("end", "Right"))
                         for edge in [tcPr.find(f"w:tcBorders/w:{side}", NS)] if edge is not None}
                if edges:
                    cell["bd"] = edges
                valign = tcPr.find("w:vAlign", NS)
                if valign is not None:
                    cell["va"] = valign.get(_w("val"), "top")
            origins[column] = cell
            cells.append(cell)
            column += span
        trPr = tr.find("w:trPr", NS)
        rows.append({"cells": cells, **({"head": 1} if trPr is not None and trPr.find("w:tblHeader", NS)
                                         is not None else {})})
    return {"cols": columns, "rows": rows, "border": border}


def _blocks(doc: _Doc, parent, out: list, header: bool = False) -> None:
    for child in parent:
        if len(out) >= BLOCKS_MOST:
            return
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            out.extend(_paragraph(doc, child, header))
        elif tag == "tbl":
            out.append({"table": _table(doc, child)})
        elif tag == "sdt":
            content = child.find("w:sdtContent", NS)
            if content is not None:
                _blocks(doc, content, out, header)


def _page(sectPr) -> dict:
    w, h, margins = PAGE
    if sectPr is not None:
        size = sectPr.find("w:pgSz", NS)
        if size is not None:
            w, h = _twips(size.get(_w("w"), w * 20)), _twips(size.get(_w("h"), h * 20))
        mar = sectPr.find("w:pgMar", NS)
        if mar is not None:
            margins = tuple(abs(_twips(mar.get(_w(k), m * 20))) for k, m in zip(("top", "right", "bottom", "left"),
                                                                                 margins))
    return {"w": w, "h": h, "m": list(margins)}


def _bands(doc: _Doc, section, before: dict) -> dict:
    """A section's own headers and footers, {"header", "footer", "first": the two of its first page}; one it names none of is
    the section's `before` it."""
    title_page = section is not None and _on(section.find("w:titlePg", NS)) is True
    out: dict = {"default": dict(before.get("default", {})), "first": dict(before.get("first", {}))}
    for kind in ("header", "footer"):
        for ref in section.iterfind(f"w:{kind}Reference", NS) if section is not None else ():
            which, part = ref.get(_w("type"), "default"), doc.part.related_parts.get(ref.get(R_ + "id"))
            if which not in out or part is None:
                continue
            found: list = []
            band = etree.fromstring(part.blob)
            bare(band)
            _blocks(doc, band, found, header=True)
            out[which][kind] = found if any(b.get("runs") for b in found) else []
    return {**out, "shown": {**out["default"], **({"first": out["first"]} if title_page else {})}}


def document(data: bytes) -> dict:
    """{"page": {"w", "h", "m"}, "blocks", "sections", "cut"}: the page in points (margins top, right, bottom, left), the
    body's paragraphs ({"runs", ...}), tables ({"table"}) and page breaks ({"break"}, with the number of the "section" that
    begins there), and each section's headers and footers (`_bands`), with margins "m" of its own."""
    source = Document(io.BytesIO(data))
    bare(source.element, source.part.styles.element)
    doc = _Doc(source)
    body = source.element.body
    blocks: list = []
    _blocks(doc, body, blocks)
    last = body.find("w:sectPr", NS)
    sections = [*doc.sections, last]
    # Where the next section goes on on the same page, there is no break.
    blocks = [block for block in blocks if not (block.get("section") and _continuous(sections[block["section"]]))]
    out = {"page": _page(last), "blocks": blocks[:BLOCKS_MOST], "sections": []}
    if len(blocks) >= BLOCKS_MOST:
        out["cut"] = True
    before: dict = {}
    for section in sections:
        before = _bands(doc, section, before)
        margins = _page(section)["m"]
        out["sections"].append({**before["shown"], **({"m": margins} if margins != out["page"]["m"] else {})})
    return out
