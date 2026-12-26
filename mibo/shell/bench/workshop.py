"""For a script in the workshop: what it cannot do by itself, asked of the app that runs it.

    draw(source, out, width=1280, height=720, scale=2)   a picture (.png, .jpg) or a .pdf of HTML, SVG, or an Office file
    icons(words="")                                      names of the icons whose name or tags hold the words
    icon(name, color="#000000")                          one icon as SVG text
    shape(slide, svg, left, top, width, height)          SVG as an editable PowerPoint shape of python-pptx
    deck(colors, heading, body, east="")                 a new 16:9 deck of python-pptx with its theme set and its layouts fitted
    footers(slide, text="", like=None)                   the slide number and the footer its layout has a place for, or as `like` has
    onto(shape, layout)                                  a shape moved from its slide to a layout or a master, behind the words
    describe(it, words)                                  what a picture or a chart shows, for who cannot see it
    chart(paragraph, kind, data, width, height)          a chart of Word's own in a python-docx paragraph"""
import base64
import copy
import functools
import itertools
import json
import mimetypes
import os
import re
import sys
import zipfile

_MARK = os.environ.get("MIBO_BENCH_MARK", "")
_ends: list = []


def connect() -> None:
    """Keeps the two ends to the app for `_ask`; the script itself finds nothing to read on standard input."""
    _ends[:] = [os.fdopen(os.dup(1), "w", encoding="ascii"), os.fdopen(os.dup(0), "r", encoding="ascii")]
    with open(os.devnull, encoding="ascii") as nothing:
        os.dup2(nothing.fileno(), 0)


def tell(**said) -> None:
    sys.stdout.flush()
    # At the start of a line, wherever the script's own printing stands.
    _ends[0].write(f"\n{_MARK}{json.dumps(said)}\n")
    _ends[0].flush()


def _ask(**asked) -> bytes:
    tell(**asked)
    answer = json.loads(_ends[1].readline())
    if "error" in answer:
        raise RuntimeError(answer["error"])
    return base64.b64decode(answer["data"])


def draw(source, out, width=1280, height=720, scale=2, page=1):
    """Draws `source`, a file (.html, .svg, .pptx, .docx, .xlsx) or HTML or SVG text, to `out`; of an Office file its
    `page`th slide, page or sheet, or all of a deck or a document to a .pdf. HTML is drawn by a browser at
    `width` by `height` CSS pixels, `scale` device pixels each, `height` None for as high as it is; the files it names
    by a relative path are taken from this folder. A .png keeps a see-through background."""
    source, out = os.fspath(source), os.fspath(out)
    kind = os.path.splitext(source)[1].lower() if "<" not in source else ".html"
    base = os.path.dirname(os.path.abspath(source)) if "<" not in source else os.getcwd()
    if kind in (".pptx", ".docx", ".xlsx"):
        with open(source, "rb") as file:
            brought = {"file": base64.b64encode(file.read()).decode("ascii"), "page": page}
    else:
        if "<" not in source:
            with open(source, encoding="utf-8") as file:
                source = file.read()
        brought = {"html": _whole(source, base)}
    data = _ask(kind=kind, to=os.path.splitext(out)[1].lower(), width=width, height=height, scale=scale, **brought)
    with open(out, "wb") as file:
        file.write(data)
    return out


def _whole(html: str, base: str) -> str:
    """HTML with the pictures, fonts and style sheets it names by a relative path inside it."""
    def data(name: str) -> str:
        path = os.path.join(base, name.split("#")[0].split("?")[0])
        if re.match(r"[a-z][a-z0-9+.-]+:|#|//", name, re.I) or not os.path.isfile(path):
            return ""
        with open(path, "rb") as file:
            return f"data:{mimetypes.guess_type(path)[0] or 'application/octet-stream'};base64,{base64.b64encode(file.read()).decode()}"

    def styles(found) -> str:
        href = re.search(r"""href\s*=\s*["']([^"']+)""", found[0])
        path = os.path.join(base, href[1]) if href else ""
        if "stylesheet" not in found[0] or not os.path.isfile(path):
            return found[0]
        with open(path, encoding="utf-8") as file:
            return f"<style>{file.read()}</style>"
    html = re.sub(r"<link\b[^>]*>", styles, html, flags=re.I)
    html = re.sub(r"""(\b(?:src|href)\s*=\s*)(["'])([^"']+)\2""", lambda m: f"{m[1]}{m[2]}{data(m[3]) or m[3]}{m[2]}", html)
    return re.sub(r"""url\(\s*(["']?)([^"')]+)\1\s*\)""", lambda m: f"url({data(m[2])})" if data(m[2]) else m[0], html)


@functools.cache
def _icons() -> dict:
    with zipfile.ZipFile(os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons.zip")) as kept:
        return json.loads(kept.read("icons.json"))


def icons(words: str = "") -> list:
    asked = words.lower().split()
    return [name for name, (_, tags) in _icons().items() if all(word in f"{name} {tags}" for word in asked)]


def icon(name: str, color: str = "#000000") -> str:
    """An icon as SVG text, in lines of `color`; KeyError names some that are near."""
    if name not in _icons():
        raise KeyError(f"no icon {name!r}; near it: {', '.join(icons(name.split('-')[0])[:12]) or 'none, try icons(word)'}")
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" '
            f'stroke="{color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{_icons()[name][0]}</svg>')


def shape(slide, svg: str, left, top, width, height):
    """`svg`'s outlines as one freeform on `slide` (python-pptx), at `left`, `top`, `width`, `height` in EMU (Inches(1)),
    filled and lined in the SVG's own first colours: a shape whose colour and size can be changed in PowerPoint. The shape."""
    from fontTools.pens.recordingPen import DecomposingRecordingPen  # noqa: PLC0415 heavy
    from fontTools.svgLib import SVGPath  # noqa: PLC0415 heavy
    from lxml import etree  # noqa: PLC0415 heavy
    from pptx.dml.color import RGBColor  # noqa: PLC0415 heavy
    from pptx.enum.shapes import MSO_SHAPE  # noqa: PLC0415 heavy
    from pptx.oxml.ns import qn  # noqa: PLC0415 heavy
    root = etree.fromstring(svg.encode())
    box = [float(n) for n in re.split(r"[\s,]+", root.get("viewBox") or f"0 0 {root.get('width')} {root.get('height')}")]
    pen = DecomposingRecordingPen({})
    SVGPath.fromstring(svg.encode()).draw(pen)
    made = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, left, top, width, height)
    properties = made._element.spPr
    properties.remove(properties.find(qn("a:prstGeom")))
    outline = etree.SubElement(properties, qn("a:custGeom"))
    for part in ("avLst", "gdLst", "ahLst", "cxnLst"):
        etree.SubElement(outline, qn(f"a:{part}"))
    etree.SubElement(outline, qn("a:rect"), l="0", t="0", r="r", b="b")
    grid = 100000 / max(box[2:])
    path = etree.SubElement(etree.SubElement(outline, qn("a:pathLst")), qn("a:path"),
                            w=str(round(box[2] * grid)), h=str(round(box[3] * grid)))

    def point(holder, at) -> None:
        etree.SubElement(holder, qn("a:pt"), x=str(round((at[0] - box[0]) * grid)), y=str(round((at[1] - box[1]) * grid)))
    for step, points in pen.value:
        if step == "qCurveTo":
            # As TrueType has it: between two points off the curve lies one on it.
            off = points[:-1]
            on = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in itertools.pairwise(off)] + [points[-1]]
            for away, end in zip(off, on):
                bow = etree.SubElement(path, qn("a:quadBezTo"))
                point(bow, away)
                point(bow, end)
        elif step in ("closePath", "endPath"):
            if step == "closePath":
                etree.SubElement(path, qn("a:close"))
        else:
            holder = etree.SubElement(path, qn({"moveTo": "a:moveTo", "lineTo": "a:lnTo", "curveTo": "a:cubicBezTo"}[step]))
            for at in points:
                point(holder, at)
    # Where the outline stands among a shape's properties: after its place, before its fill.
    properties.remove(outline)
    properties.insert(1, outline)

    def first(name: str) -> str:
        return next((one.get(name) for one in root.iter() if one.get(name)), "")
    fill, line = first("fill"), first("stroke")
    made.shadow.inherit = False
    if fill == "none":
        made.fill.background()
    else:
        made.fill.solid()
        made.fill.fore_color.rgb = RGBColor.from_string(_six(fill))
    if line in ("", "none"):
        made.line.fill.background()
    else:
        made.line.color.rgb = RGBColor.from_string(_six(line))
        made.line.width = int(float(first("stroke-width") or 1) * width / box[2])
        ends = made.line._get_or_add_ln()
        ends.set("cap", "rnd")
        etree.SubElement(ends, qn("a:round"))
    return made


def deck(colors: dict, heading: str, body: str, east: str = ""):
    """A Presentation of 13.333 by 7.5 in. in this theme, with no slides: `colors` by the theme's names (dk1, lt1, dk2, lt2,
    accent1 to accent6, hlink, folHlink) as "1B5FAE", the typefaces of titles and of the rest, and `east` for Chinese, Japanese
    or Korean. python-pptx's own layouts, made as wide; move, restyle or drop what is on them and on the master as you like."""
    from lxml import etree  # noqa: PLC0415 heavy
    from pptx import Presentation  # noqa: PLC0415 heavy
    from pptx.opc.constants import RELATIONSHIP_TYPE as REL  # noqa: PLC0415 heavy
    made = Presentation()
    wide = 12192000 / made.slide_width
    made.slide_width, made.slide_height = 12192000, 6858000
    master = made.slide_master
    for holder in (master, *made.slide_layouts):
        for placed in holder._element.iter("{*}off", "{*}ext"):
            for side in ("x", "cx"):
                if placed.get(side):
                    placed.set(side, str(round(int(placed.get(side)) * wide)))
    main = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    for part in (master.part, made.notes_master.part):
        theme = part.part_related_by(REL.THEME)
        root = etree.fromstring(theme.blob)
        for name, color in colors.items():
            slot = root.find(f".//{main}{name}")
            slot[:] = [etree.Element(main + "srgbClr", val=color.lstrip("#").upper())]
        for effects in root.iter(main + "effectStyle"):
            # No shadow under every shape, as python-pptx's own theme has it.
            effects[:] = [etree.Element(main + "effectLst")]
        for kind, face in (("majorFont", heading), ("minorFont", body)):
            fonts = root.find(f".//{main}{kind}")
            fonts.find(main + "latin").set("typeface", face)
            fonts.find(main + "ea").set("typeface", east)
        theme._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    return made


def footers(slide, text: str = "", like=None) -> None:
    """The slide number that `slide`'s layout has a place for, as the field PowerPoint counts by, which python-pptx leaves out of a
    slide it adds; and, with `text` or words of the layout's own there, its footer. `like` another slide of the deck: as they are there."""
    from pptx.oxml.ns import qn  # noqa: PLC0415 heavy
    there = {one.get("type") for one in slide._element.iter(qn("p:ph"))}
    for placed in (like or slide.slide_layout).placeholders:
        kind = placed._element.find(".//" + qn("p:ph")).get("type")
        if kind not in ("sldNum", "ftr") or kind in there or (kind == "ftr" and not (text or placed.text_frame.text)):
            continue
        own = copy.deepcopy(placed._element)
        if like is None:
            own.spPr[:] = []
            own.txBody.find(qn("a:lstStyle"))[:] = []
        slide.shapes._spTree.append(own)
        own.nvSpPr.cNvPr.set("id", str(1 + max(int(one.get("id")) for one in slide._element.iter(qn("p:cNvPr")))))
        if kind == "ftr" and text:
            slide.shapes[-1].text_frame.text = text


def onto(shape, layout):
    """`shape`, made on a slide, moved to `layout` (a slide layout or a master), so that every slide of it has it: under the words
    and over what was put there before. The shape as it is there."""
    element, link = shape._element, "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed"
    for one in element.iter():
        if one.get(link):
            source = shape.part.rels[one.get(link)]
            one.set(link, layout.part.relate_to(source.target_part, source.reltype))
    tree = layout.shapes._spTree
    words = next((n for n, one in enumerate(tree) if one.find(".//{*}nvPr/{*}ph") is not None), len(tree))
    element.xpath(".//p:cNvPr")[0].set("id", str(1 + max(int(one.get("id")) for one in tree.xpath(".//p:cNvPr"))))
    tree.insert(words, element)
    return next(one for one in layout.shapes if one._element is element)


def describe(it, words: str) -> None:
    """`words` as the alternative text of a shape, a picture or a chart, of python-pptx or, in a document, of what add_picture or
    a paragraph with a chart in it gave."""
    element = next(getattr(it, name) for name in ("_inline", "_element", "_p") if hasattr(it, name))
    next(element.iter("{*}cNvPr", "{*}docPr")).set("descr", words)


def chart(paragraph, kind, data, width, height):
    """A chart in `paragraph` (python-docx) that Word draws and whose numbers open in Excel: `kind` (XL_CHART_TYPE) and `data`
    (CategoryChartData) as python-pptx's add_chart takes them, its Chart to be styled as given back."""
    from docx.opc.constants import CONTENT_TYPE, RELATIONSHIP_TYPE  # noqa: PLC0415 heavy
    from docx.opc.packuri import PackURI  # noqa: PLC0415 heavy
    from docx.opc.part import Part  # noqa: PLC0415 heavy
    from docx.oxml import parse_xml  # noqa: PLC0415 heavy
    from lxml import etree  # noqa: PLC0415 heavy
    from pptx.chart.chart import Chart  # noqa: PLC0415 heavy
    from pptx.chart.xmlwriter import ChartXmlWriter  # noqa: PLC0415 heavy
    from pptx.oxml import parse_xml as parse_chart  # noqa: PLC0415 heavy

    class ChartPart(Part):
        @property
        def blob(self):
            return etree.tostring(self.space, xml_declaration=True, encoding="UTF-8", standalone=True)
    package = paragraph.part.package
    number = 1 + sum(isinstance(getattr(part, "space", None), etree._Element) for part in package.iter_parts())
    part = ChartPart(PackURI(f"/word/charts/chart{number}.xml"), CONTENT_TYPE.DML_CHART, None, package)
    part.space = parse_chart(ChartXmlWriter(kind, data).xml.encode())
    book = Part(PackURI(f"/word/embeddings/Microsoft_Excel_Sheet{number}.xlsx"), CONTENT_TYPE.SML_SHEET,
                data._workbook_writer.xlsx_blob, package)
    space = "http://schemas.openxmlformats.org/drawingml/2006/chart"
    # With nothing said, Word draws a frame around it.
    part.space.find(f"{{{space}}}chart").addnext(etree.fromstring(
        f'<c:spPr xmlns:c="{space}" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:noFill/><a:ln><a:noFill/></a:ln></c:spPr>'))
    office = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    numbers = etree.SubElement(part.space, f"{{{space}}}externalData")
    numbers.set(f"{{{office}}}id", part.relate_to(book, RELATIONSHIP_TYPE.PACKAGE))
    etree.SubElement(numbers, f"{{{space}}}autoUpdate").set("val", "0")
    drawing = "http://schemas.openxmlformats.org/drawingml/2006/"
    paragraph.add_run()._r.append(parse_xml(
        f'<w:drawing xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><wp:inline '
        f'xmlns:wp="{drawing}wordprocessingDrawing" distT="0" distB="0" distL="0" distR="0"><wp:extent cx="{int(width)}" '
        f'cy="{int(height)}"/><wp:docPr id="{1000 + number}" name="Chart {number}"/><wp:cNvGraphicFramePr/><a:graphic '
        f'xmlns:a="{drawing}main"><a:graphicData uri="{space}"><c:chart xmlns:c="{space}" xmlns:r="{office}" '
        f'r:id="{paragraph.part.relate_to(part, RELATIONSHIP_TYPE.CHART)}"/></a:graphicData></a:graphic></wp:inline></w:drawing>'))
    return Chart(part.space, part)


def _six(color: str) -> str:
    found = re.fullmatch(r"#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})", color or "#000000")
    if not found:
        return "000000"
    return (found[1] if len(found[1]) == 6 else "".join(c * 2 for c in found[1])).upper()
