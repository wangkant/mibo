"""The design a model chooses for a deck or a Word document, written as front matter at the top of its Markdown.

The model is the designer: it picks the colours, the typefaces and (in a deck) each slide's layout from what the
document is about and who reads it, the way Anthropic's pptx and docx skills have the model choose a palette and
fonts for the topic before it writes (github.com/anthropics/skills, skills/pptx/SKILL.md "Design Principles"), and
Gamma and Microsoft Designer pick a look per deck. Code keeps what a designer is not asked to check by hand: every
text colour readable on what it sits on (WCAG 2.1 AA), every text fitting its box, and a file every Office program
opens. The form is Markdown's own front matter, YAML between two "---" lines at the very top, as Marp and Slidev
read a deck's and Jekyll and Hugo a page's settings; a slide's own choices are an HTML comment inside it, as Marp's
local directives are (<!-- layout: cards -->), so a Markdown viewer shows neither.

Keys (all optional, any order):
  theme: slate | warm | plain          a deck's starting palette (deck_theme.py)
  background, text, primary, secondary, accent: six-digit hex colours
  heading-font, body-font: a typeface from FONTS; cjk-font (and in a document cjk-heading-font): one from CJK_FONTS
  title-slides: dark | light           a deck's cover, section and closing slides
  cover: yes, line-spacing: 1.0 to 2.0 a document's title page and its body's line spacing
"""
from __future__ import annotations

import colorsys
import re
from xml.etree import ElementTree

# Typefaces a design may name: ones Windows ships and Microsoft Office installs on Windows and macOS, so a file
# looks as designed wherever it is opened (a typeface missing there is replaced by the program). Each with how much
# wider its letters run than Segoe UI's, the face text is measured against (deck_layout.py) [measured: the average
# advance of an English sentence in each face as Windows 11 ships it, bold where bold runs wider]; under 1 is
# measured as 1, so a narrower face only leaves room.
FONTS = {
    "Segoe UI": 1.0, "Arial": 1.03, "Calibri": 0.92, "Calibri Light": 0.91, "Cambria": 0.97, "Georgia": 1.09,
    "Verdana": 1.16, "Tahoma": 1.02, "Trebuchet MS": 1.01, "Times New Roman": 0.95, "Garamond": 0.93,
    "Palatino Linotype": 1.03, "Book Antiqua": 1.03, "Century Gothic": 1.08, "Franklin Gothic Medium": 0.97,
    "Gill Sans MT": 0.95, "Corbel": 0.93, "Candara": 0.94, "Constantia": 0.99, "Arial Black": 1.23, "Impact": 0.88,
    "Consolas": 1.15,
}
# Chinese typefaces Windows ships (each as Office names it in a file), with the name a person may write.
CJK_FONTS = {"microsoft yahei": "Microsoft YaHei", "微软雅黑": "Microsoft YaHei", "dengxian": "DengXian",
             "等线": "DengXian", "simhei": "SimHei", "黑体": "SimHei", "simsun": "SimSun", "宋体": "SimSun",
             "kaiti": "KaiTi", "楷体": "KaiTi", "fangsong": "FangSong", "仿宋": "FangSong",
             "microsoft jhenghei": "Microsoft JhengHei", "微軟正黑體": "Microsoft JhengHei"}
COLORS = ("background", "text", "primary", "secondary", "accent")
KEYS = (*COLORS, "theme", "heading-font", "body-font", "cjk-font", "cjk-heading-font", "title-slides", "cover",
        "line-spacing")

_FRONT = re.compile(r"\A﻿?\s*---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.S)
_PAIR = re.compile(r"\s*([A-Za-z][\w-]*)\s*[:：]\s*(.*?)\s*")
_HEX = re.compile(r"#?([0-9A-Fa-f]{6})")
DIRECTIVE = re.compile(r"<!--\s*(.*?)\s*-->")


def _value(raw: str) -> str:
    raw = raw.strip()
    if _HEX.fullmatch(raw.split()[0] if raw else ""):
        return raw.split()[0]
    # A YAML comment after the value; a hex colour written with its # is kept above.
    raw = re.split(r"\s#", raw, maxsplit=1)[0].strip()
    return raw.strip("\"'")


def pairs(text: str) -> dict[str, str]:
    """`key: value` pairs, one a line or separated by commas or semicolons, keys in lower case."""
    out = {}
    for part in re.split(r"[\n;,，；]", text):
        found = _PAIR.fullmatch(part)
        if found:
            out[found[1].lower().replace("_", "-")] = _value(found[2])
    return out


def front_matter(text: str) -> tuple[dict[str, str], str]:
    """The front matter's keys and the Markdown after it; ({}, text) when the text has none."""
    found = _FRONT.match(text)
    if not found:
        return {}, text
    return pairs(found[1]), text[found.end():]


def hex_color(value: str) -> str:
    """Six upper-case hex digits, or "" for anything else."""
    found = _HEX.fullmatch((value or "").strip())
    return found[1].upper() if found else ""


def font(value: str) -> str:
    """A typeface of FONTS as Office names it, matched without regard to case; "" for one not there."""
    return next((name for name in FONTS if name.lower() == (value or "").strip().lower()), "")


def cjk_font(value: str) -> str:
    return CJK_FONTS.get((value or "").strip().lower(), "")


def read(design: dict[str, str]) -> tuple[dict, list[str]]:
    """The design's keys checked: colours as hex, typefaces as Office names them; with what was not taken, said so
    the model can choose again."""
    out: dict = {}
    told = []
    for key, value in design.items():
        if key in COLORS:
            color = hex_color(value)
            if color:
                out[key] = color
            else:
                told.append(f"{key}: {value} is not a six-digit hex colour, so it was left out")
        elif key in ("heading-font", "body-font"):
            face = font(value)
            if face:
                out[key] = face
            else:
                told.append(f"{key}: {value} is not one of the typefaces Office installs everywhere "
                            f"({', '.join(FONTS)}), so the default was kept")
        elif key in ("cjk-font", "cjk-heading-font"):
            face = cjk_font(value)
            if face:
                out[key] = face
            else:
                told.append(f"{key}: {value} is not one of {', '.join(sorted(set(CJK_FONTS.values())))}, so the "
                            "default was kept")
        elif key == "title-slides":
            if value.lower() in ("dark", "light"):
                out[key] = value.lower()
            else:
                told.append(f"title-slides: {value} is neither dark nor light")
        elif key == "cover":
            out[key] = value.lower() in ("yes", "true", "1", "on")
        elif key == "line-spacing":
            try:
                out[key] = min(max(float(value), 1.0), 2.0)
            except ValueError:
                told.append(f"line-spacing: {value} is not a number")
        elif key == "theme":
            out[key] = value.lower()
        else:
            told.append(f"{key} is not a design key ({', '.join(KEYS)}), so it was left out")
    return out, told


# ---------------------------------------------------------------- colour arithmetic, shared by decks and documents

def rgb(hex6: str) -> tuple[float, float, float]:
    return tuple(int(hex6[i:i + 2], 16) / 255 for i in (0, 2, 4))


def to_hex(color: tuple[float, float, float]) -> str:
    return "".join(f"{max(0, min(255, round(v * 255))):02X}" for v in color)


def mix(a: str, b: str, share: float) -> str:
    """`a` moved `share` of the way to `b`."""
    return to_hex(tuple(x + (y - x) * share for x, y in zip(rgb(a), rgb(b))))


def luminance(hex6: str) -> float:
    """WCAG 2.1's relative luminance."""
    lin = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in rgb(hex6)]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def ratio(a: str, b: str) -> float:
    """WCAG 2.1's contrast ratio of two colours."""
    x, y = sorted((luminance(a), luminance(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


def away(color: str, other: str, step: float = 0.04) -> str:
    """`color` a step lighter or darker in HSL lightness, keeping its hue, away from `other`: darker when `other` is
    the lighter of the two, so they never cross on the way; at black or white, the same colour."""
    h, light, s = colorsys.rgb_to_hls(*rgb(color))
    darker = luminance(other) > luminance(color) or (luminance(other) == luminance(color) and light > 0.5)
    light = max(0.0, light - step) if darker else min(1.0, light + step)
    return to_hex(colorsys.hls_to_rgb(h, light, 0.0 if light in (0.0, 1.0) else s))


def lightness(color: str) -> float:
    """`color`'s HSL lightness, 0..1."""
    return colorsys.rgb_to_hls(*rgb(color))[1]


def lit(color: str, light: float) -> str:
    """`color` at HSL lightness `light`, keeping its hue and saturation."""
    h, _, s = colorsys.rgb_to_hls(*rgb(color))
    return to_hex(colorsys.hls_to_rgb(h, light, s))


def nearest(color: str, passes, end: float) -> str:
    """`color` moved in lightness toward `end` (0 or 1) only as far as `passes(colour)` needs, keeping its hue:
    the end itself when even that does not pass. Bisection [own choice: 12 halvings, finer than one 8-bit step]."""
    start = lightness(color)
    if passes(color) or start == end:
        return color
    if not passes(lit(color, end)):
        return lit(color, end)
    near, far = start, end
    for _ in range(12):
        middle = (near + far) / 2
        near, far = (near, middle) if passes(lit(color, middle)) else (middle, far)
    return lit(color, far)


def readable(color: str, ground: str, least: float) -> str:
    """`color` moved in lightness away from `ground` until their contrast reaches `least`; black or white reach 4.5:1
    on any ground, so the end is taken when the hue cannot."""
    end = 0.0 if ratio("000000", ground) >= ratio("FFFFFF", ground) else 1.0
    found = nearest(color, lambda c: ratio(c, ground) >= least, end)
    return found if ratio(found, ground) >= least else ("000000" if end == 0.0 else "FFFFFF")


# ---------------------------------------------------------------- a deck's design, read back

_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
# The front matter's colours by the theme slot each fills (deck_theme.GIVEN), and its typefaces by where the theme
# keeps them.
SLOTS = {"background": "lt1", "text": "dk1", "primary": "dk2", "secondary": "accent1", "accent": "accent2"}
TYPEFACES = {"heading-font": ("majorFont", "latin"), "body-font": ("minorFont", "latin"),
             "cjk-font": ("minorFont", "ea")}


def theme_lines(theme_xml: bytes) -> list[str]:
    """The design a deck's theme part holds, written as the front matter that makes it: read_file shows it above the
    slides, so a colour or a typeface is changed with one exact replacement in edit_file (pptx.replaced)."""
    root = ElementTree.fromstring(theme_xml)
    scheme = root.find(f".//{_A}clrScheme")
    fonts = root.find(f".//{_A}fontScheme")
    rows = []
    for key, slot in SLOTS.items():
        found = scheme.find(_A + slot) if scheme is not None else None
        value = next((c.get("val") if c.tag == _A + "srgbClr" else c.get("lastClr") for c in (list(found) if found is not None else [])), None)
        if value and _HEX.fullmatch(value):
            rows.append(f"{key}: #{value.upper()}")
    for key, (tag, script) in TYPEFACES.items():
        found = fonts.find(f"{_A}{tag}/{_A}{script}") if fonts is not None else None
        if found is not None and found.get("typeface"):
            rows.append(f"{key}: {found.get('typeface')}")
    return ["---", *rows, "---"] if rows else []
