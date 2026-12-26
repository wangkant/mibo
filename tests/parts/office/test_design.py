"""The model designs the deck or the document (office/design.py): front matter chooses the colours and typefaces, a
slide's own comment its layout and the card or step it stresses. Code keeps the rest true whatever was chosen: every
text readable on what it sits on (WCAG 2.1 AA), a layout taken only when the slide's text fits it and said when it
does not, text measured in the typeface it is set in, and write_file's result saying back what was made."""
from __future__ import annotations

import io
import random
import zipfile

import pytest
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from lxml import etree
from openpyxl import load_workbook
from pptx import Presentation
from pptx.enum.dml import MSO_THEME_COLOR
from pptx.enum.shapes import MSO_SHAPE_TYPE

from mibo.shell import office
from mibo.shell.office import deck_layout, deck_theme, design, preview_doc
from mibo.shell.office import docx as word
from mibo.shell.office import pptx as deck

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"

DESIGNED = """---
background: "#FFFFFF"
text: "#222222"
primary: "#1B3A5C"
secondary: "#2E86AB"
accent: "#F18F01"
heading-font: Georgia
body-font: Calibri
cjk-font: DengXian
title-slides: dark
---
# 年度回顾
2026 年 12 月

# 三个数字
<!-- layout: stats, emphasis: 2 -->
- 180 人：日均客流
- 45%：复购率
- 9 个月：回本

# 三个区域
<!-- layout: cards, emphasis: 3 -->
- 吧台区：6 个高脚座
- 阅读角：两面书墙
- 外摆区：20 个座位

# 一句话
<!-- layout: statement -->
明年只做一件事：把老客留住。
其余都为它让路。
"""


def _deck(text: str):
    return Presentation(io.BytesIO(office.make(".pptx", text)))


def _scheme(data: bytes):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return etree.fromstring(archive.read("ppt/theme/theme1.xml"))


def _groups(slide) -> list:
    return [s for s in slide.shapes if s.shape_type == MSO_SHAPE_TYPE.GROUP]


def test_front_matter_puts_the_models_colours_in_their_slots_and_its_typefaces_in_the_theme() -> None:
    data = office.make(".pptx", DESIGNED)
    theme = _scheme(data)
    scheme = theme.find(f".//{A}clrScheme")
    slot = {name: scheme.find(f"{A}{name}/{A}srgbClr").get("val") for name in ("lt1", "dk1", "dk2", "accent2")}
    assert slot == {"lt1": "FFFFFF", "dk1": "222222", "dk2": "1B3A5C", "accent2": "F18F01"}
    fonts = theme.find(f".//{A}fontScheme")
    assert fonts.find(f"{A}majorFont/{A}latin").get("typeface") == "Georgia"
    assert fonts.find(f"{A}minorFont/{A}latin").get("typeface") == "Calibri"
    assert {fonts.find(f"{A}{t}/{A}ea").get("typeface") for t in ("majorFont", "minorFont")} == {"DengXian"}
    # The front matter and the layout comments are not words on any slide.
    shown = Presentation(io.BytesIO(data))
    assert [s.shapes.title.text for s in shown.slides] == ["年度回顾", "三个数字", "三个区域", "一句话"]
    words = " ".join(s.text_frame.text for slide in shown.slides for s in slide.shapes if s.has_text_frame)
    assert "layout" not in words and "Georgia" not in words and "---" not in words


def test_whatever_colours_a_model_gives_every_text_the_deck_draws_is_readable_on_its_ground() -> None:
    chance = random.Random(131)
    for _ in range(400):
        given = {key: f"{chance.randrange(1 << 24):06X}" for key in design.COLORS if chance.random() < 0.8}
        if chance.random() < 0.5:
            given["title-slides"] = chance.choice(("dark", "light"))
        theme, told = deck_theme.designed(given)
        # Readable with the model's own hues: the fallback to a fixed palette is never needed.
        assert deck_theme.failing(theme) == [] and theme.name == "custom", (given, told)
    # A colour that had to move keeps its hue and is said, so the model knows what the deck holds.
    theme, told = deck_theme.designed({"background": "FFFFFF", "secondary": "9FD8FF"})
    assert theme.slots["lt1"] == "FFFFFF" and theme.slots["accent1"] != "9FD8FF"
    assert told == [f"secondary 9FD8FF became {theme.slots['accent1']} so text on it is readable (WCAG AA)"]


def test_a_dark_background_given_makes_light_text_and_the_background_stays_as_given() -> None:
    theme, told = deck_theme.designed({"background": "0F172A", "primary": "38BDF8", "accent": "F59E0B"})
    assert theme.slots["lt1"] == "0F172A" and told == []
    assert design.luminance(theme.slots["dk1"]) > 0.5 and deck_theme.failing(theme) == []
    # A primary lighter than the page: the title slides keep the page and set their title in the primary.
    assert not theme.dark and theme.cover_bg == "bg1"


def test_what_of_a_design_was_not_taken_is_said_and_no_design_keeps_the_deck_as_it_was() -> None:
    told = deck.notes("---\nprimary: teal\nheading-font: Comic Sans\nmood: calm\n---\n# 甲\n- 一\n")
    assert told[0] == "primary: teal is not a six-digit hex colour, so it was left out"
    assert told[1].startswith("heading-font: Comic Sans is not one of the typefaces Office installs everywhere")
    assert told[2].startswith("mood is not a design key")
    plain = _scheme(office.make(".pptx", "# 甲\n- 一\n")).find(f".//{A}clrScheme")
    assert plain.get("name") == "Mibo Slate" and plain.find(f"{A}lt1/{A}srgbClr").get("val") == "FFFFFF"


def test_a_named_layout_is_taken_when_the_text_fits_it_and_the_card_it_stresses_is_the_dark_one() -> None:
    shown = _deck(DESIGNED)
    stats, cards = (_groups(shown.slides[n]) for n in (1, 2))
    assert len(stats) == 3 and len(cards) == 3
    # Points with no bold lead are cards when the model names the layout; the third is stressed.
    faces = [list(g.shapes)[-1] for g in cards]
    assert [f.text_frame.text for f in faces] == ["吧台区\n6 个高脚座", "阅读角\n两面书墙", "外摆区\n20 个座位"]
    assert [f.fill.fore_color.theme_color for f in faces] == [MSO_THEME_COLOR.BACKGROUND_2] * 2 + [
        MSO_THEME_COLOR.TEXT_2]
    assert [f.fill.fore_color.theme_color for f in (list(g.shapes)[-1] for g in stats)] == [
        MSO_THEME_COLOR.BACKGROUND_2, MSO_THEME_COLOR.TEXT_2, MSO_THEME_COLOR.BACKGROUND_2]


def test_a_statement_sets_one_message_large_with_its_line_under_it() -> None:
    slide = _deck(DESIGNED).slides[3]
    boxes = [s for s in slide.shapes if s.shape_type == MSO_SHAPE_TYPE.TEXT_BOX]
    assert [b.text_frame.text for b in boxes] == ["明年只做一件事：把老客留住。", "其余都为它让路。"]
    big, under = (b.text_frame.paragraphs[0].runs[0].font.size for b in boxes)
    assert big > 2 * under and boxes[1].top > boxes[0].top
    assert len([s for s in slide.shapes if s.shape_type == MSO_SHAPE_TYPE.LINE]) == 1


@pytest.mark.parametrize(("text", "said"), [
    ("# 甲\n<!-- layout: stats -->\n今天天气很好，我们去散步。\n",
     "slide “甲”: layout stats needs two to four points, each starting with its number, short enough to fit; it is "
     "set as points"),
    ("# 甲\n<!-- layout: zigzag -->\n- 一\n- 二\n",
     "layout: zigzag is not one of stats, cards, steps, columns, quote, statement, points, picture, full-picture, "
     "cover, section (the slide is set by its shape)"),
])
def test_a_layout_the_text_cannot_take_is_set_as_points_and_said(text: str, said: str) -> None:
    assert deck.notes(text) == [said]
    slide = _deck(text).slides[0]
    assert slide.slide_layout.name == "Content" and not _groups(slide)


def test_points_named_stay_points_though_their_shape_would_make_cards() -> None:
    text = "# 店内的三个区域\n<!-- layout: points -->\n- **吧台区**：6 个高脚座\n- **阅读角**：两面书墙\n- **外摆区**：20 个座位\n"
    assert not _groups(_deck(text).slides[0]) and _groups(_deck(text.replace("points", "cards")).slides[0])


def test_text_is_measured_in_the_typeface_it_is_set_in() -> None:
    words = "The quick brown fox jumps over the lazy dog " * 6
    plain = deck_layout.units(words)
    token = deck_layout.LATIN.set(design.FONTS["Verdana"])
    try:
        wide = deck_layout.units(words)
    finally:
        deck_layout.LATIN.reset(token)
    assert wide == pytest.approx(plain * design.FONTS["Verdana"]) and wide > plain
    # Chinese is measured as it is, whatever the Latin typeface.
    assert deck_layout.units("中文") == 4


def test_the_result_says_back_the_design_and_each_slides_layout() -> None:
    assert deck.outline(DESIGNED) == (
        "Design: background FFFFFF, text 222222, primary 1B3A5C, secondary 2C7FA2, accent F18F01; fonts Georgia / "
        "Calibri, East Asian text DengXian (zh-CN); title slides dark. Slides: 1 cover; 2 stats; 3 cards; "
        "4 statement.")
    assert office.outline(".pptx", DESIGNED) == deck.outline(DESIGNED)
    assert office.outline(".docx", DESIGNED) == "" and office.outline(".xlsx", DESIGNED) == ""


REPORT = """---
primary: "#88C0FF"
accent: "#E07A1F"
heading-font: Georgia
body-font: Calibri
cover: yes
line-spacing: 1.5
background: "#000000"
---
# 年度报告

呈董事会
2026 年 12 月

## 概要

本年完成三项目标。

> 引自年度计划
"""


def test_a_document_takes_its_design_with_headings_readable_on_the_white_page() -> None:
    told = office.notes(".docx", REPORT)
    look, _, _ = word.look_of(REPORT)
    assert design.ratio(look.heading_ink, "FFFFFF") >= 4.5 and look.heading_ink != "88C0FF"
    assert told == [f"primary 88C0FF became {look.heading_ink} so text in it is readable on the white page (WCAG AA)",
                    "background is for decks; a Word page is white and its other colours come from primary and accent"]
    document = Document(io.BytesIO(office.make(".docx", REPORT)))
    styles = document.styles
    assert str(styles["Heading 1"].font.color.rgb) == look.heading_ink
    assert styles["Heading 1"].element.rPr.rFonts.get(
        "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}ascii") == "Georgia"
    assert styles["Normal"].paragraph_format.line_spacing == 1.5
    # The cover: the title large on the left, the plain lines under it as its subtitle, the body on the next page.
    assert [(p.style.name, p.text) for p in document.paragraphs[:3]] == [
        ("Title", "年度报告"), ("Subtitle", "呈董事会"), ("Subtitle", "2026 年 12 月")]
    assert styles["Title"].font.size.pt == 30 and styles["Title"].paragraph_format.alignment == WD_ALIGN_PARAGRAPH.LEFT
    assert 'w:type="page"' in document.paragraphs[3]._p.xml
    # The cover carries no page number: its page has a footer of its own, empty, and the preview draws it so.
    assert document.sections[0].different_first_page_header_footer
    assert preview_doc.document(office.make(".docx", REPORT))["sections"][0]["first"] == {}
    assert document.paragraphs[4].style.name == "Heading 1"
    assert "primary" not in "\n".join(p.text for p in document.paragraphs)


def test_a_document_without_front_matter_is_made_in_the_plain_look_in_its_texts_language() -> None:
    text = "# 标题\n\n## 一节\n\n正文。\n"
    # The paper is the region's, A4 in the suite (conftest).
    assert word.look_of(text)[0] == word.Look(
        body=("Times New Roman", "SimSun"), heading=("Arial", "SimHei"),
        language=design.Language(east="zh-Hans", east_tag="zh-CN"), paper="a4")
    assert office.notes(".docx", text) == []
    document = Document(io.BytesIO(office.make(".docx", text)))
    assert [(p.style.name, p.text) for p in document.paragraphs] == [
        ("Title", "标题"), ("Heading 1", "一节"), ("Normal", "正文。")]
    assert document.styles["Title"].paragraph_format.alignment == WD_ALIGN_PARAGRAPH.CENTER
    assert not document.sections[0].different_first_page_header_footer


def test_a_workbook_is_made_without_front_matter_and_says_so() -> None:
    text = "---\nprimary: \"#1B3A5C\"\n---\n# 预算\n| 项目 | 金额 |\n|---|---|\n| 房租 | 100 |\n"
    sheet = load_workbook(io.BytesIO(office.make(".xlsx", text))).active
    assert sheet.title == "预算" and [c.value for c in sheet[1]] == ["项目", "金额"]
    assert office.notes(".xlsx", text) == ["front matter is for decks and documents; a workbook is made without it"]
    assert office.notes(".xlsx", "# 预算\n| a |\n|---|\n| 1 |\n") == []


def test_the_language_is_the_tag_said_or_the_script_the_text_is_written_in() -> None:
    assert design.tag("ZH_hant_tw") == "zh-Hant-TW" and design.tag("en-gb") == "en-GB" and design.tag("Chinese") == ""
    assert design.language("", "Revenue grew") == design.UNSAID
    assert design.language("", "売上が増えた") == design.Language(east="ja", east_tag="ja-JP")
    assert design.language("", "매출이 늘었다") == design.Language(east="ko", east_tag="ko-KR")
    assert design.language("", "收入增长") == design.Language(east="zh-Hans", east_tag="zh-CN")
    # A tag decides over the script; East Asian ones without a region take the region CLDR gives them.
    assert design.language("zh-Hant", "收入增长") == design.Language(east="zh-Hant", east_tag="zh-TW")
    assert design.language("zh-HK", "收入").east == "zh-Hant" and design.language("ja", "收入").east_tag == "ja-JP"
    assert design.language("fr-FR", "Le chiffre") == design.Language(latin="fr-FR")
    assert design.language("en-US", "Tokyo (東京)") == design.Language(latin="en-US", east="zh-Hans",
                                                                       east_tag="zh-CN")
    assert design.language("ar-EG", "\u0645\u0631\u062d\u0628\u0627 Q3") == design.Language(bidi="ar-EG")


def test_east_asian_faces_are_named_for_their_language_in_either_of_their_names() -> None:
    assert design.cjk_font("yu gothic") == design.cjk_font("\u6e38\u30b4\u30b7\u30c3\u30af") == "Yu Gothic"
    assert design.cjk_font("\uff2d\uff33 \u660e\u671d") == "MS Mincho" and design.cjk_font("Arial") == ""
    assert design.cjk_language("Malgun Gothic") == "ko" and design.cjk_language("PMingLiU") == "zh-Hant"
    for language, faces in design.EAST_FACES.items():
        assert {design.cjk_language(face) for face in (faces.deck, faces.body, faces.heading, faces.sheet)} == {
            language}
    _, told = design.read({"cjk-font": "Comic Sans"})
    assert told[0].startswith("cjk-font: Comic Sans is not one of Chinese (Simplified) Microsoft YaHei")


# The region's paper as the app reads it, before the suite sets it to A4 (conftest).
_REGIONAL_PAPER = design.regional_paper.__wrapped__


def test_the_regions_paper_is_windows_locale_setting_lc_paper_or_the_regions_by_cldr(monkeypatch) -> None:
    import subprocess
    import sys

    from mibo.store import situation

    real = _REGIONAL_PAPER
    if sys.platform == "win32":
        assert real() in design.PAPERS
    region = "CN"
    monkeypatch.setattr(situation, "os_region", lambda: region)
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, "height=279\nwidth=216\n"))
    assert real() == "letter"
    # No LC_PAPER, or one of no size it knows: the region's paper, as on macOS, which has no LC_PAPER.
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 1, ""))
    assert real() == "a4"
    region = "CA"
    assert real() == "letter"
    monkeypatch.setattr(sys, "platform", "darwin")
    assert real() == "letter"
    region = "DE"
    assert real() == "a4"
