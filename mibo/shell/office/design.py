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
  lang: a BCP 47 tag (en-GB, ja-JP)    the language the text is marked with (language)
  paper: letter | legal | a3 | a4      a document's page size (paper)

The language and the paper are what Word and PowerPoint take from the person's own setup, the keyboard's language
and the region: here the model says them; else East Asian text is marked with the language its script shows, other
text is left for the program to determine, and the paper is the region's (language, regional_paper).
"""
from __future__ import annotations

import colorsys
import ctypes
import functools
import re
import subprocess
import sys
import unicodedata
from dataclasses import dataclass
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
# East Asian typefaces Windows ships, by the language they are drawn for (the same character is drawn differently in
# Chinese, Japanese and Korean faces), each by its English name with the name Windows registers for it in the
# language's own script, either of which a file may hold. On every Windows 11: Microsoft YaHei, SimSun, Microsoft
# JhengHei, MS Gothic, Yu Gothic and Malgun Gothic; the others are the language's supplemental fonts, which Windows
# adds with the language (learn.microsoft.com/en-us/typography/fonts/windows_11_font_list).
CJK_FONTS = {
    "zh-Hans": {"Microsoft YaHei": "微软雅黑", "DengXian": "等线", "SimSun": "宋体", "SimHei": "黑体", "KaiTi": "楷体",
                "FangSong": "仿宋"},
    "zh-Hant": {"Microsoft JhengHei": "微軟正黑體", "PMingLiU": "新細明體", "MingLiU": "細明體", "DFKai-SB": "標楷體"},
    "ja": {"Yu Gothic": "游ゴシック", "Yu Mincho": "游明朝", "Meiryo": "メイリオ", "MS Gothic": "ＭＳ ゴシック",
           "MS PGothic": "ＭＳ Ｐゴシック", "MS Mincho": "ＭＳ 明朝", "MS PMincho": "ＭＳ Ｐ明朝"},
    "ko": {"Malgun Gothic": "맑은 고딕", "Batang": "바탕", "Gulim": "굴림", "Dotum": "돋움"},
}
LANGUAGES = {"zh-Hans": "Chinese (Simplified)", "zh-Hant": "Chinese (Traditional)", "ja": "Japanese", "ko": "Korean"}


@dataclass(frozen=True)
class Faces:
    """A language's East Asian faces by where they go."""
    deck: str      # slides, beside Segoe UI
    body: str      # a document's body, beside Times New Roman
    heading: str   # a document's headings, beside Arial
    sheet: str     # a workbook's cells


# deck: Windows' own interface face for the language, Segoe UI's companion ("Fonts for non-Latin languages",
# learn.microsoft.com/en-us/windows/apps/design/style/typography). body and heading: the script fonts of Office's
# own "Arial-Times New Roman" font set, whose body is Times New Roman and headings Arial as a document's are
# (Document Themes 16/Theme Fonts/Arial-Times New Roman.xml: minorFont 宋体, 新細明體, ＭＳ Ｐ明朝, 바탕; majorFont 黑体,
# 微軟正黑體, ＭＳ Ｐゴシック, 굴림). sheet: Excel's own face for the language, the minor font of Office's theme
# (Theme Fonts/Office 2013 - 2022.xml: 等线, 新細明體, 游ゴシック, 맑은 고딕).
EAST_FACES = {
    "zh-Hans": Faces("Microsoft YaHei", "SimSun", "SimHei", "DengXian"),
    "zh-Hant": Faces("Microsoft JhengHei", "PMingLiU", "Microsoft JhengHei", "PMingLiU"),
    "ja": Faces("Yu Gothic", "MS PMincho", "MS PGothic", "Yu Gothic"),
    "ko": Faces("Malgun Gothic", "Batang", "Gulim", "Malgun Gothic"),
}
# A workbook with no East Asian text: the minor Latin font of Office's 2013-2022 theme, which Windows ships (the
# newest theme's Aptos comes only with Microsoft 365).
SHEET_FONT = "Calibri"

# Page sizes as Word writes them (width and height in twentieths of a point) and the number Windows, its printers and
# SpreadsheetML give each (DMPAPER_*: the values LOCALE_IPAPERSIZE returns,
# learn.microsoft.com/en-us/windows/win32/intl/locale-ipapersize).
PAPERS = {"letter": (12240, 15840, 1), "legal": (12240, 20160, 5), "a3": (16838, 23811, 8), "a4": (11906, 16838, 9)}
# The same sizes in millimetres as a locale's LC_PAPER gives them (height, width).
_PAPER_MM = {("279", "216"): "letter", ("356", "216"): "legal", ("420", "297"): "a3", ("297", "210"): "a4"}
# Countries whose paper is US Letter, A4 everywhere else: CLDR's measurementData (common/supplemental/
# supplementalData.xml, paperSize US-Letter and A4 "001"), the data ICU's ulocdata_getPaperSize reads.
_LETTER_REGIONS = frozenset({"BZ", "CA", "CL", "CO", "CR", "GT", "MX", "NI", "PA", "PH", "PR", "SV", "US", "VE"})

# Unicode's currency signs (general category Sc), any of which may stand before an amount, as a regex class.
MONEY = "[" + re.escape("".join(chr(c) for c in range(0x20, 0x10000) if unicodedata.category(chr(c)) == "Sc")) + "]"

COLORS = ("background", "text", "primary", "secondary", "accent")
KEYS = (*COLORS, "theme", "heading-font", "body-font", "cjk-font", "cjk-heading-font", "title-slides", "cover",
        "line-spacing", "lang", "paper")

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


def _folded(name: str) -> str:
    return unicodedata.normalize("NFKC", name).casefold().strip()


_CJK_NAMES = {_folded(name): (language, english) for language, faces in CJK_FONTS.items()
              for english, native in faces.items() for name in (english, native)}


def cjk_font(value: str) -> str:
    """An East Asian typeface of CJK_FONTS by its English name, written in either of its names; "" for another."""
    return _CJK_NAMES.get(_folded(value or ""), ("", ""))[1]


def cjk_language(face: str) -> str:
    """The language an East Asian typeface of CJK_FONTS is drawn for."""
    return _CJK_NAMES[_folded(face)][0]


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
                told.append(f"{key}: {value} is not one of " + "; ".join(
                    f"{LANGUAGES[language]} {', '.join(faces)}" for language, faces in CJK_FONTS.items())
                    + ", so the default was kept")
        elif key == "lang":
            said = tag(value)
            if said:
                out[key] = said
            else:
                told.append(f"lang: {value} is not a BCP 47 language tag such as en-GB or ja-JP, so the language "
                            "was read from the text")
        elif key == "paper":
            if value.lower() in PAPERS:
                out[key] = value.lower()
            else:
                told.append(f"paper: {value} is not one of {', '.join(PAPERS)}, so the region's paper was used")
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


# ---------------------------------------------------------------- the language a document is written in, its paper

# A BCP 47 tag's language, script and region (RFC 5646 2.1), with any variants after them.
_TAG = re.compile(r"([A-Za-z]{2,3})(?:-([A-Za-z]{4}))?(?:-([A-Za-z]{2}|\d{3}))?((?:-(?:[A-Za-z\d]{5,8}|\d[A-Za-z\d]{3}))*)")
# The tag an East Asian language or script is marked with when no region is said: CLDR's likely subtags
# (common/supplemental/likelySubtags.xml: und_Hani and und_Hans zh_*_CN, und_Hant zh_Hant_TW, und_Jpan, und_Hira and
# und_Kana ja_*_JP, und_Hang and und_Kore ko_*_KR); Chinese is in Traditional characters in TW, HK and MO there.
_LIKELY = {"zh-Hans": "zh-CN", "zh-Hant": "zh-TW", "ja": "ja-JP", "ko": "ko-KR"}
_HANT = ("TW", "HK", "MO")
# Letters by the script their Unicode name gives: Japanese kana, Korean Hangul, Han ideographs.
_EAST_LETTERS = (("HIRAGANA", "ja"), ("KATAKANA", "ja"), ("HALFWIDTH KATAKANA", "ja"), ("HANGUL", "ko"),
                 ("HALFWIDTH HANGUL", "ko"), ("CJK UNIFIED IDEOGRAPH", "han"), ("CJK COMPATIBILITY IDEOGRAPH", "han"))


def tag(value: str) -> str:
    """A BCP 47 tag in its usual casing (ja-JP, zh-Hant-TW); "" for text that is not one."""
    found = _TAG.fullmatch((value or "").strip().replace("_", "-"))
    if not found:
        return ""
    language, script, region, rest = found.groups()
    return "-".join(part for part in (language.lower(), (script or "").title(), (region or "").upper()) if part) \
        + rest.lower()


def east_of(said: str) -> str:
    """The East Asian language a tag names ("zh-Hans", "zh-Hant", "ja", "ko"), "" for another language."""
    parts = said.split("-")
    if parts[0] in ("ja", "ko"):
        return parts[0]
    if parts[0] != "zh":
        return ""
    return "zh-Hant" if "Hans" not in parts and ("Hant" in parts or set(parts) & set(_HANT)) else "zh-Hans"


def east_char(ch: str) -> bool:
    """Whether a character is set as East Asian text: wide, full-width or half-width (Unicode's East Asian Width),
    other than a symbol such as an emoji."""
    return unicodedata.east_asian_width(ch) in "WFH" and unicodedata.category(ch) != "So"


def _letters(text: str) -> dict[str, int]:
    """How many of the text's letters are kana, Hangul, Han, right-to-left (Unicode's bidi classes R and AL), or
    another left-to-right script."""
    counts = dict.fromkeys(("ja", "ko", "han", "rtl", "ltr"), 0)
    for ch in text:
        if not unicodedata.category(ch).startswith("L"):
            continue
        name = unicodedata.name(ch, "") if ord(ch) >= 0x1100 else ""
        kind = next((k for prefix, k in _EAST_LETTERS if name.startswith(prefix)), "")
        counts[kind or ("rtl" if unicodedata.bidirectional(ch) in ("R", "AL") else "ltr")] += 1
    return counts


@dataclass(frozen=True)
class Language:
    """What a document's text is marked with, in the three places Word keeps a language (w:lang's val, eastAsia and
    bidi, ISO/IEC 29500-1 17.3.2.20); "" where nothing says it, which leaves it unmarked: the program then determines
    it from the text and the person's own setup, as the standard says for text with no language."""
    latin: str = ""      # the language of its left-to-right text
    east: str = ""       # its East Asian text: "zh-Hans", "zh-Hant", "ja" or "ko"
    east_tag: str = ""   # the tag East Asian text is marked with
    bidi: str = ""       # the language of its right-to-left text


# Nothing said and nothing East Asian: every language left unmarked.
UNSAID = Language()


def language(said: str, text: str) -> Language:
    """The language of a document: the tag its front matter says (`said`, from tag()), or else, for East Asian text,
    the language its script shows, as an editor marks text by the keyboard it is typed with: with kana Japanese, with
    Hangul Korean, Han alone Chinese, each with CLDR's likely region [own choice: kana or Hangul anywhere decides over
    Han, the larger count between them]. A tag for text mostly in a right-to-left script is its bidi language. Latin,
    Cyrillic or any other script alone shows no language and is left unmarked."""
    east = east_of(said)
    if east:
        region = _TAG.fullmatch(said)[3]
        return Language(east=east, east_tag=said if region else _LIKELY[east])
    counts = _letters(text)
    found = ("ja" if counts["ja"] >= counts["ko"] else "ko") if counts["ja"] + counts["ko"] else \
        "zh-Hans" if counts["han"] else ""
    right = bool(said) and counts["rtl"] > counts["ltr"]
    return Language(latin="" if right else said, east=found, east_tag=_LIKELY.get(found, ""),
                    bidi=said if right else "")


def mismatched(chosen: dict, said: Language) -> list[str]:
    """A note for each East Asian typeface chosen for another language than the text's, which draws its characters
    in that language's forms."""
    return [f"{key}: {chosen[key]} is a {LANGUAGES[cjk_language(chosen[key])]} face and the East Asian text is "
            f"{LANGUAGES[said.east]}; it was used as asked (lang: names the text's language when its script alone "
            "does not)"
            for key in ("cjk-font", "cjk-heading-font")
            if key in chosen and said.east and cjk_language(chosen[key]) != said.east]


@functools.cache
def regional_paper() -> str:
    """The paper of the person's region, which a word processor takes for a new document: on Windows the user
    locale's LOCALE_IPAPERSIZE, as Word does; on Linux the locale's LC_PAPER (glibc), as LibreOffice does; on macOS,
    or where LC_PAPER names none of PAPERS, the system's region by CLDR (_LETTER_REGIONS)."""
    if sys.platform == "win32":
        number = ctypes.c_uint32()
        # LOCALE_NAME_USER_DEFAULT (NULL), LOCALE_IPAPERSIZE (0x100A) | LOCALE_RETURN_NUMBER (0x20000000), a DWORD
        # of two WCHARs.
        ctypes.windll.kernel32.GetLocaleInfoEx(None, 0x100A | 0x20000000, ctypes.byref(number), 2)
        return next((name for name, (_, _, code) in PAPERS.items() if code == number.value), "a4")
    if sys.platform != "darwin":
        try:
            said = subprocess.run(["locale", "-k", "LC_PAPER"], capture_output=True, text=True, timeout=5).stdout
        except (OSError, subprocess.SubprocessError):
            said = ""
        size = dict(re.findall(r"(height|width)=(\d+)", said))
        if (size.get("height"), size.get("width")) in _PAPER_MM:
            return _PAPER_MM[size["height"], size["width"]]
    from mibo.store import situation  # noqa: PLC0415 start
    return "letter" if situation.os_region() in _LETTER_REGIONS else "a4"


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
