"""A chart in a Word document or on a sheet as the app's page draws it (fileview.js), read from its own part (ISO/IEC 29500-1,
21.2): its plots, one over the other, with their categories, series, colours, labels and axes. Not drawn: titles of axes,
error bars, trend lines, and any plot but bars, lines, areas, points, pies and rings."""
from __future__ import annotations

from collections.abc import Callable

from lxml import etree

from mibo.shell.office.number_format import formatted
from mibo.shell.office.preview_kit import NS, css, drawing_color

_PLOTS = {"barChart": "col", "bar3DChart": "col", "lineChart": "line", "line3DChart": "line", "areaChart": "area",
          "area3DChart": "area", "pieChart": "pie", "pie3DChart": "pie", "doughnutChart": "doughnut", "scatterChart": "points"}


def _on(holder, name: str) -> bool:
    found = holder.find(f"c:{name}", NS) if holder is not None else None
    return found is not None and found.get("val", "1") in ("1", "true")


def _value(holder, name: str, default=None):
    found = holder.find(f"c:{name}", NS) if holder is not None else None
    return found.get("val", default) if found is not None else default


def read(part: bytes, scheme: dict, looked_up: Callable[[str], list] = lambda ref: []) -> dict | None:
    """The chart, or None for one with no plot drawn here. `scheme`: the file's theme colours; `looked_up`: the cells a
    reference names, for a file that keeps no copy of the numbers in its chart, as openpyxl's."""
    space = etree.fromstring(part)
    area = space.find("c:chart/c:plotArea", NS)
    accents = [css(scheme.get(f"accent{n}", "808080")) for n in range(1, 7)]

    def color(holder) -> str:
        return drawing_color(holder, scheme, {}) if holder is not None else ""

    def fill(holder) -> str:
        look = holder.find("c:spPr", NS) if holder is not None else None
        if look is None:
            return ""
        return "none" if look.find("a:noFill", NS) is not None else color(look.find("a:solidFill", NS))

    def line(holder) -> str:
        ln = holder.find("c:spPr/a:ln", NS) if holder is not None else None
        if ln is None:
            return ""
        return "none" if ln.find("a:noFill", NS) is not None else color(ln.find("a:solidFill", NS))

    def text(holder) -> dict:
        look = next((found for path in ("c:txPr/a:p/a:pPr/a:defRPr", "c:tx/c:rich/a:p/a:pPr/a:defRPr", "c:tx/c:rich/a:p/a:r/a:rPr")
                     for found in [holder.find(path, NS)] if found is not None), None) if holder is not None else None
        if look is None:
            return {}
        return {**({"c": ink} if (ink := color(look.find("a:solidFill", NS))) else {}),
                **({"s": int(look.get("sz")) / 100} if look.get("sz") else {}), **({"b": 1} if look.get("b") in ("1", "true") else {})}

    def points(holder) -> tuple[list, str]:
        kept = next((one for name in ("numRef/c:numCache", "strRef/c:strCache", "numLit", "strLit", "multiLvlStrRef/c:multiLvlStrCache/c:lvl")
                     for one in [holder.find(f"c:{name}", NS)] if one is not None), None) if holder is not None else None
        if kept is None:
            ref = holder.findtext(".//c:f", "", NS) if holder is not None else ""
            return (looked_up(ref) if ref else []), "General"
        known = {int(pt.get("idx", 0)): pt.findtext("c:v", "", NS) for pt in kept.iterfind("c:pt", NS)}
        count = int(_value(kept, "ptCount", 0) or 0) or max(known, default=-1) + 1
        return [known.get(n) for n in range(count)], kept.findtext("c:formatCode", "General", NS)

    def number(value) -> float | None:
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    plots, categories = [], []
    for plot in area if area is not None else ():
        kind = _PLOTS.get(etree.QName(plot).localname)
        if kind is None:
            continue
        if kind == "col" and _value(plot, "barDir") == "bar":
            kind = "bar"
        stacked = _value(plot, "grouping", "") in ("stacked", "percentStacked")
        series = []
        for ser in plot.iterfind("c:ser", NS):
            order = int(_value(ser, "order", 0) or 0)
            values, form = points(ser.find("c:yVal" if kind == "points" else "c:val", NS))
            names, name_form = points(ser.find("c:xVal" if kind == "points" else "c:cat", NS))
            if len(names) > len(categories):
                categories = [formatted(float(one), name_form)[0] if number(one) is not None and name_form != "General" else str(one or "")
                              for one in names]
            labels = ser.find("c:dLbls", NS) if ser.find("c:dLbls", NS) is not None else plot.find("c:dLbls", NS)
            own = {int(_value(one, "idx", 0) or 0): one for one in (labels.iterfind("c:dLbl", NS) if labels is not None else ())}
            shape = labels.find("c:numFmt", NS) if labels is not None else None
            form = shape.get("formatCode", form) if shape is not None and shape.get("sourceLinked", "0") not in ("1", "true") else form
            numbers = [number(one) for one in values]
            whole = sum(one for one in numbers if one) or 1
            said = []
            for n, one in enumerate(numbers):
                holder = own.get(n, labels)
                words = [] if holder is None or one is None or _on(holder, "delete") else [
                    word for shown, word in ((_on(holder, "showSerName"), "".join(ser.find("c:tx", NS).itertext()).strip() if ser.find("c:tx", NS) is not None else ""),
                                             (_on(holder, "showCatName"), categories[n] if n < len(categories) else ""),
                                             (_on(holder, "showVal"), formatted(one, form)[0]),
                                             (_on(holder, "showPercent"), f"{one / whole:.0%}")) if shown]
                said.append(" ".join(word for word in words if word))
            title = points(ser.find("c:tx", NS))[0]
            paint = fill(ser) if kind in ("col", "bar", "area", "pie", "doughnut") else line(ser)
            marker = ser.find("c:marker", NS)
            entry = {"name": str(title[0] or "") if title else ser.findtext("c:tx/c:v", "", NS), "k": kind, "v": numbers, "lab": said,
                     "c": paint or accents[order % 6], "at": _value(own.get(0, labels), "dLblPos", "") or "", "li": text(labels),
                     **({"x": [number(one) for one in names]} if kind == "points" else {}),
                     **({"marks": 1} if kind == "points" or (kind == "line" and _on(plot, "marker") and _value(marker, "symbol") != "none") else {})}
            parts = {int(_value(dot, "idx", 0) or 0): fill(dot) for dot in ser.iterfind("c:dPt", NS)}
            if kind in ("pie", "doughnut"):
                entry["pts"] = [parts.get(n) or accents[n % 6] for n in range(len(numbers))]
                entry["edge"] = next((edge for dot in ser.iterfind("c:dPt", NS) if (edge := line(dot))), "") or line(ser)
            elif any(parts.values()):
                entry["pts"] = [parts.get(n) or entry["c"] for n in range(len(numbers))]
            elif _on(plot, "varyColors") and len(plot.findall("c:ser", NS)) == 1 and kind in ("col", "bar") and not paint:
                entry["pts"] = [accents[n % 6] for n in range(len(numbers))]
            series.append(entry)
        plots.append({"stack": stacked, "share": _value(plot, "grouping", "") == "percentStacked", "series": series,
                      "gap": int(_value(plot, "gapWidth", 150) or 150), "hole": int(_value(plot, "holeSize", 50) or 50)})
    if not any(plot["series"] for plot in plots):
        return None
    across = next((found for name in ("catAx", "dateAx") for found in [area.find(f"c:{name}", NS)] if found is not None), None)
    axes = area.findall("c:valAx", NS)
    up = axes[-1] if axes else None
    grid = up.find("c:majorGridlines", NS) if up is not None else None
    legend = space.find("c:chart/c:legend", NS)
    title = space.find("c:chart/c:title", NS)
    base = text(space)
    shape = up.find("c:numFmt", NS) if up is not None else None
    limits = up.find("c:scaling", NS) if up is not None else None
    return {"cats": categories, "plots": plots, "ink": {"c": css(scheme.get("dk1", "000000")), "s": 10, **base},
            "title": "".join(one.text or "" for one in title.iter("{" + NS["a"] + "}t")) if title is not None else "",
            "leg": {"at": _value(legend, "legendPos", "r"), **text(legend)} if legend is not None else None,
            "grid": (line(grid) or "#d9d9d9") if grid is not None else "none",
            "down": {"hide": _on(across, "delete"), "line": line(across) or "#bfbfbf", "last": _value(across.find("c:scaling", NS), "orientation") == "maxMin",
                     **text(across)} if across is not None else {"line": "#bfbfbf"},
            "up": {"hide": up is None or _on(up, "delete") or _value(up, "tickLblPos") == "none", **text(up),
                   "form": shape.get("formatCode", "General") if shape is not None else "General",
                   "min": number(_value(limits, "min")), "max": number(_value(limits, "max"))}}


def ticked(chart: dict) -> dict:
    """The chart with the values its axis shows, and their words in the axis's own number format."""
    bounds: list[float] = [0.0]
    for plot in chart["plots"]:
        if plot["share"]:
            for n in range(max((len(one["v"]) for one in plot["series"]), default=0)):
                whole = sum(abs(one["v"][n] or 0) for one in plot["series"] if n < len(one["v"])) or 1
                for one in plot["series"]:
                    if n < len(one["v"]) and one["v"][n] is not None:
                        one["v"][n] /= whole
        if plot["stack"]:
            for n in range(max((len(one["v"]) for one in plot["series"]), default=0)):
                column = [one["v"][n] or 0 for one in plot["series"] if n < len(one["v"])]
                bounds += [sum(v for v in column if v > 0), sum(v for v in column if v < 0)]
        else:
            bounds += [v for one in plot["series"] for v in one["v"] if v is not None]
    low, high = min(bounds), max(bounds) or 1.0
    rough = (high - low) / 5
    power = 10 ** (len(str(int(rough))) - 1) if rough >= 1 else 10 ** -next(n for n in range(1, 13) if rough * 10 ** n >= 1)
    step = next(power * n for n in (1, 2, 5, 10) if power * n >= rough)
    up = chart["up"]
    top = up["max"] if up["max"] is not None else step * (int(high / step + 0.999) + (high % step == 0))
    foot = up["min"] if up["min"] is not None else (0.0 if low >= 0 else -step * int(-low / step + 0.999))
    marks, at = [], foot
    while at <= top + step / 1e6 and len(marks) < 12:
        marks.append([at, formatted(round(at, 10), "0%" if any(plot["share"] for plot in chart["plots"]) else up["form"])[0]])
        at += step
    return {**chart, "up": {**up, "min": foot, "max": top, "marks": marks}}
