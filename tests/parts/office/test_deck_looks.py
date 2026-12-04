"""Slides drawn from the shape of their Markdown (office/deck_looks.py), charts, pictures and themes (office/pptx.py,
deck_media.py, deck_theme.py): number cards, lead cards, steps, columns and a quote made of shapes and text the person
edits in PowerPoint; a chart PowerPoint draws from its own numbers; pictures cropped or fitted and never stretched;
text readable on every ground in every theme; and nothing that runs off a slide or lies on something else."""
from __future__ import annotations

import io
import itertools
import math
import unicodedata
import zipfile

import pytest
from lxml import etree
from PIL import Image
from pptx import Presentation
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.dml import MSO_THEME_COLOR
from pptx.enum.shapes import MSO_SHAPE, MSO_SHAPE_TYPE
from pptx.util import Emu, Inches

from mibo.shell import office as package
from mibo.shell.office import deck_layout, deck_looks, deck_media, deck_theme
from mibo.shell.office import pptx as office

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"

STATS = """# 第一年的目标
- 180 人：日均客流
  - 客单价 32 元
- **45%** 复购率
  - 会员 2,000 人
- **9 个月**：收回装修投入

周末举办 2 场社区活动，带动工作日客流。
"""
CARDS = """# 店内的三个区域
- **吧台区**：6 个高脚座，可看到出品
- **阅读角**：两面书墙，邻居可寄存图书
- **外摆区**：20 个座位，可带宠物
"""
STEPS = """# 开业前的四个阶段
1. **选址签约**：比较三处铺面，签两年租约
   - 1 月
2. **装修进场**：水电改造，吧台和座位区
3. 试营业：邀请邻居试喝，调整菜单
4. 正式开业
"""
COLUMNS = """# 两处铺面的比较
### 街角店
- 月租 2.8 万元
- 临街，人流量大
### **园区店**
- 月租 2.1 万元
- 可设 20 个外摆座位
"""
QUOTE = """# 住户的话
“希望楼下有一个能坐一下午、不被催着走的地方。”
—— 筹备期问卷，园区住户
"""
CHART = """# 前六个月的营收预测
```chart bar
| 月份 | 营收（万元） |
|---|---:|
| 4 月 | 13 |
| 5 月 | 18.5 |
| 6 月 | 1,230 |
```
- 6 月营收最高
"""


def _png(width: int, height: int, mode: str = "RGB", kind: str = "PNG") -> bytes:
    out = io.BytesIO()
    Image.new(mode, (width, height), 120 if mode == "L" else (43, 122, 120, 255)[:len(mode)]).save(out, kind)
    return out.getvalue()


PICTURES = {"front.jpg": _png(3000, 2000, kind="JPEG"), "bar.png": _png(1200, 1600, "RGBA"),
            "plan.png": _png(2400, 1200, "L")}
LOOKS = "\n".join((
    "# 社区咖啡店开业计划\n2027 年春季 · 筹备组\n![店门口](front.jpg)\n", STATS, CARDS, STEPS, COLUMNS, "# 运营\n", CHART,
    "# 店内的样子\n- **吧台区**：6 个高脚座\n- **阅读角**：两面书墙\n![吧台效果图](bar.png)\n",
    "# 平面图\n![一层平面图，入口在南侧](plan.png)\n", QUOTE))


def _deck(text: str, pictures: dict | None = None):
    """The deck made, opened again as PowerPoint files are opened."""
    return Presentation(io.BytesIO(package.make(".pptx", text, pictures)))


def _shapes(shapes):
    """Every shape, those inside groups too."""
    for shape in shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from _shapes(shape.shapes)
        else:
            yield shape


def _after_cover(text: str, pictures: dict | None = None):
    """The slide `text` makes when it is not the first: a first slide of two lines or a picture is the cover."""
    deck = _deck("# 封面\n\n" + text, pictures)
    assert len(deck.slides) == 2
    return deck.slides[1]


def _groups(slide) -> list:
    return [s for s in slide.shapes if s.shape_type == MSO_SHAPE_TYPE.GROUP]


def _boxes(slide) -> list:
    return [s for s in slide.shapes if s.shape_type == MSO_SHAPE_TYPE.TEXT_BOX]


def _fill(shape):
    return shape.fill.fore_color.theme_color


def _units(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(ch) in "WFA" else 1 for ch in text)


def _fits(shape) -> None:
    """A floor PowerPoint cannot beat: a line holds at most its width over half a run's size in width units, and a
    line is at least 1.2 times its size tall, with the space before it."""
    frame = shape.text_frame
    width = Emu(shape.width - frame.margin_left - frame.margin_right).pt
    used = 0.0
    for paragraph in frame.paragraphs:
        sizes = [r.font.size.pt for r in paragraph.runs if r.font.size]
        if not sizes:
            continue
        across = sum(_units(r.text) * r.font.size.pt / 2 for r in paragraph.runs)
        used += math.ceil(across / width) * max(sizes) * 1.2 + (paragraph.space_before.pt if paragraph.space_before
                                                              else 0)
    assert used <= Emu(shape.height - frame.margin_top - frame.margin_bottom).pt + 0.5, (frame.text, used)


def test_points_that_lead_with_a_number_become_cards_with_the_number_large_and_the_rest_under_it() -> None:
    slide = _deck(STATS).slides[0]
    assert slide.slide_layout.name == "Title Only"
    groups = _groups(slide)
    cards = [list(g.shapes)[-1] for g in groups]
    assert [c.text_frame.text for c in cards] == ["180 人\n日均客流\n客单价 32 元", "45%\n复购率\n会员 2,000 人",
                                                 "9 个月\n收回装修投入"]
    number, label, note = (p.runs[0] for p in cards[0].text_frame.paragraphs)
    assert number.font.bold and number.font.size > label.font.size > note.font.size
    # Each card lies on one of the rule's colour, in the order teal, amber, grey; the cards are the soft ground.
    assert [_fill(next(iter(g.shapes))) for g in groups] == [MSO_THEME_COLOR.ACCENT_1, MSO_THEME_COLOR.ACCENT_2,
                                                            MSO_THEME_COLOR.ACCENT_3]
    assert {_fill(c) for c in cards} == {MSO_THEME_COLOR.BACKGROUND_2}
    # The line after the list stands under the cards.
    after = _boxes(slide)
    assert [b.text_frame.text for b in after] == ["周末举办 2 场社区活动，带动工作日客流。"]
    assert after[0].top >= max(g.top + g.height for g in groups)


def test_points_that_start_with_a_bold_lead_become_cards_headed_by_it() -> None:
    slide = _deck(CARDS).slides[0]
    cards = [list(g.shapes)[-1] for g in _groups(slide)]
    assert [c.text_frame.text for c in cards] == ["吧台区\n6 个高脚座，可看到出品", "阅读角\n两面书墙，邻居可寄存图书",
                                                 "外摆区\n20 个座位，可带宠物"]
    assert all(c.text_frame.paragraphs[0].runs[0].font.bold for c in cards)
    assert not cards[0].text_frame.paragraphs[1].runs[0].font.bold


def test_three_to_five_numbered_items_become_steps_joined_by_a_line_the_last_in_the_accent() -> None:
    slide = _deck(STEPS).slides[0]
    circles = [s for s in slide.shapes if s.shape_type == MSO_SHAPE_TYPE.AUTO_SHAPE
               and s.auto_shape_type == MSO_SHAPE.OVAL]
    lines = [s for s in slide.shapes if s.shape_type == MSO_SHAPE_TYPE.LINE]
    assert [c.text_frame.text for c in circles] == ["1", "2", "3", "4"] and len(lines) == 3
    assert [_fill(c) for c in circles] == [MSO_THEME_COLOR.ACCENT_1] * 3 + [MSO_THEME_COLOR.ACCENT_2]
    # A bold lead or the words before a colon name the step; an item with neither is all name.
    words = [b.text_frame.text for b in _boxes(slide)]
    assert words == ["选址签约\n比较三处铺面，签两年租约\n1 月", "装修进场\n水电改造，吧台和座位区", "试营业\n邀请邻居试喝，调整菜单",
                     "正式开业"]
    # Each line runs from one circle to the next.
    for line, (left, right) in zip(lines, itertools.pairwise(circles)):
        assert line.begin_x == pytest.approx(left.left + left.width, abs=2)
        assert line.end_x == pytest.approx(right.left, abs=2)


def test_headings_with_points_under_them_become_columns_and_a_bold_heading_is_the_dark_one() -> None:
    slide = _deck(COLUMNS).slides[0]
    cards = [list(g.shapes)[-1] for g in _groups(slide)]
    assert [c.text_frame.text for c in cards] == ["街角店\n月租 2.8 万元\n临街，人流量大", "园区店\n月租 2.1 万元\n可设 20 个外摆座位"]
    assert [_fill(c) for c in cards] == [MSO_THEME_COLOR.BACKGROUND_2, MSO_THEME_COLOR.TEXT_2]
    assert cards[1].text_frame.paragraphs[1].runs[0].font.color.theme_color == MSO_THEME_COLOR.BACKGROUND_1


def test_a_quoted_paragraph_with_its_source_fills_the_slide_without_its_marks() -> None:
    slide = _after_cover(QUOTE)
    assert slide.background.fill.fore_color.theme_color == MSO_THEME_COLOR.BACKGROUND_2
    words = [b.text_frame.text for b in _boxes(slide)]
    assert words == ["“", "希望楼下有一个能坐一下午、不被催着走的地方。", "筹备期问卷，园区住户"]
    assert len([s for s in slide.shapes if s.shape_type == MSO_SHAPE_TYPE.LINE]) == 1


@pytest.mark.parametrize("text", [
    # Five cards are too many, and a point in bold alone has nothing under its heading.
    "# 风险\n" + "".join(f"- **风险{n}**：说明{n}\n" for n in range(5)),
    "# 要点\n- **第一点**\n- **第二点**\n",
    # Two numbered items are too few for steps, six too many.
    "# 决定\n1. 甲\n2. 乙\n",
    "# 决定\n" + "".join(f"{n}. 第 {n} 件事\n" for n in range(1, 7)),
    # A card's text longer than a card holds, and a list whose items do not all lead alike.
    "# 区域\n- **吧台区**：" + "很长的说明文字" * 30 + "\n- **阅读角**：两面书墙\n",
    "# 目标\n- 180 人：日均客流\n- **阅读角**：两面书墙\n",
    # A line with no quotation marks, and a quote followed by a line that is not its source.
    "# 住户的话\n希望楼下有一个能坐一下午的地方。\n",
    "# 住户的话\n“希望楼下有一个能坐一下午的地方。”\n还有别的话。\n",
])
def test_a_slide_whose_shape_fits_no_look_stays_points(text: str) -> None:
    slide = _after_cover(text)
    assert slide.slide_layout.name == "Content" and not _groups(slide) and not _boxes(slide)


def test_a_chart_block_is_a_chart_powerpoint_draws_from_its_numbers_with_the_points_beside_it() -> None:
    slide = _deck(CHART).slides[0]
    frame = next(s for s in slide.shapes if s.has_chart)
    chart = frame.chart
    assert chart.chart_type == XL_CHART_TYPE.COLUMN_CLUSTERED and not chart.has_legend
    plot = chart.plots[0]
    assert list(plot.categories) == ["4 月", "5 月", "6 月"]
    assert list(plot.series[0].values) == [13.0, 18.5, 1230.0] and plot.series[0].name == "营收（万元）"
    labels = plot.series[0].data_labels
    # Shown as written: one decimal, thousands grouped.
    assert labels.show_value and labels.number_format == "#,##0.0"
    beside = _boxes(slide)
    assert [b.text_frame.text for b in beside] == ["6 月营收最高"] and beside[0].left >= frame.left + frame.width
    # Its numbers are in its own workbook, which PowerPoint opens to change them.
    with zipfile.ZipFile(io.BytesIO(frame.chart_part.chart_workbook.xlsx_part.blob)) as book:
        assert "xl/worksheets/sheet1.xml" in book.namelist()


def test_line_and_pie_charts_and_a_block_that_is_not_a_chart_say_what_was_made() -> None:
    line = ("# 客流\n```chart line\n| 月份 | 客流 | 会员 |\n|---|---:|---:|\n| 4 月 | 120 | 260 |\n| 5 月 | 140 | 310 |\n"
            "```\n")
    pie = "# 构成\n```chart pie\n| 品类 | 占比 |\n|---|---:|\n| 咖啡 | 58% |\n| 茶饮 | 42% |\n```\n"
    two = "# 构成\n```chart pie\n| 品类 | 甲 | 乙 |\n|---|---:|---:|\n| 咖啡 | 5 | 6 |\n| 茶饮 | 4 | 3 |\n```\n"
    words = "# 名单\n```chart\n| 姓名 | 城市 |\n|---|---|\n| 张三 | 上海 |\n| 李四 | 杭州 |\n```\n"
    charts = [next(s for s in _deck(t).slides[0].shapes if s.has_chart).chart for t in (line, pie, two)]
    assert [c.chart_type for c in charts] == [XL_CHART_TYPE.LINE_MARKERS, XL_CHART_TYPE.PIE,
                                              XL_CHART_TYPE.COLUMN_CLUSTERED]
    assert charts[0].has_legend and len(list(charts[0].plots[0].series)) == 2
    assert charts[1].plots[0].series[0].data_labels.number_format == '0"%"'
    slide = _deck(words).slides[0]
    assert any(s.has_table for s in slide.shapes) and not any(s.has_chart for s in slide.shapes)
    assert office.notes(words) == ["a chart whose table is not a header row, then categories each with one to three "
                                   "numbers (it is set as a table)"]
    assert office.notes(line) == []


def test_the_same_text_and_pictures_make_the_same_bytes() -> None:
    first, second = package.make(".pptx", LOOKS, PICTURES), package.make(".pptx", LOOKS, PICTURES)
    assert first == second
    with zipfile.ZipFile(io.BytesIO(first)) as deck:
        books = [n for n in deck.namelist() if n.endswith(".xlsx")]
        assert books
        with zipfile.ZipFile(io.BytesIO(deck.read(books[0]))) as book:
            assert b"1980-01-01T00:00:00Z" in book.read("docProps/core.xml")


def _shown(picture) -> tuple[float, float]:
    """The pixels of the picture's file that show, across and down."""
    width, height = picture.image.size
    return (width * (1 - picture.crop_left - picture.crop_right),
            height * (1 - picture.crop_top - picture.crop_bottom))


def test_a_picture_with_points_fills_the_right_part_cropped_about_its_centre_never_stretched() -> None:
    text = "# 店内的样子\n- **吧台区**：6 个高脚座\n- **阅读角**：两面书墙\n![吧台效果图](bar.png)\n"
    slide = _deck(text, PICTURES).slides[0]
    assert slide.slide_layout.name == "Picture"
    picture = next(s for s in slide.shapes if s.shape_type == MSO_SHAPE_TYPE.PICTURE)
    assert (picture.left, picture.top) == (Inches(deck_looks.PICTURE_AREA[0]), 0)
    across, down = _shown(picture)
    assert across / down == pytest.approx(picture.width / picture.height, rel=0.01)
    assert picture.crop_left == pytest.approx(picture.crop_right) and picture.crop_left > 0
    assert picture.crop_top == picture.crop_bottom == 0
    # Set down to 150 pixels to the inch where it is shown, as PowerPoint's Web (150 ppi) compression.
    assert across <= Emu(picture.width).inches * deck_media.PPI + 1
    assert picture._element.nvPicPr.cNvPr.get("descr") == "吧台效果图"
    assert "吧台区" in slide.placeholders[1].text_frame.text


def test_a_picture_alone_is_as_large_as_the_body_holds_with_its_caption_under_it() -> None:
    slide = _after_cover("# 平面图\n![一层平面图，入口在南侧](plan.png)\n", PICTURES)
    picture = next(s for s in slide.shapes if s.shape_type == MSO_SHAPE_TYPE.PICTURE)
    assert (picture.crop_left, picture.crop_top, picture.crop_right, picture.crop_bottom) == (0, 0, 0, 0)
    assert picture.width / picture.height == pytest.approx(2.0, rel=0.01)
    caption = _boxes(slide)[0]
    assert caption.text_frame.text == "一层平面图，入口在南侧" and caption.top >= picture.top + picture.height
    # It takes the body's whole width or, with its caption, the body's whole height.
    across = Emu(picture.width).inches / deck_layout.BODY[2]
    down = Emu(caption.top + caption.height - picture.top).inches / deck_layout.BODY[3]
    assert max(across, down) == pytest.approx(1, rel=0.01)


def test_a_picture_on_the_cover_fills_its_right_part() -> None:
    slide = _deck("# 开业计划\n2027 年春季\n![店门口](front.jpg)\n", PICTURES).slides[0]
    assert slide.slide_layout.name == "Cover"
    picture = next(s for s in slide.shapes if s.shape_type == MSO_SHAPE_TYPE.PICTURE)
    assert (picture.left, picture.top, picture.height) == (Inches(deck_looks.PICTURE_AREA[0]), 0, Inches(7.5))
    assert _shown(picture)[0] / _shown(picture)[1] == pytest.approx(picture.width / picture.height, rel=0.01)


def test_a_picture_that_was_not_given_is_left_out_and_its_slide_still_made() -> None:
    deck = _deck("# 平面图\n![平面图](plan.png)\n\n# 店内\n- **吧台区**：6 个高脚座\n- 阅读角\n![吧台](bar.png)\n", {})
    assert [s.shapes.title.text for s in deck.slides] == ["平面图", "店内"]
    assert not any(s.shape_type == MSO_SHAPE_TYPE.PICTURE for slide in deck.slides for s in slide.shapes)
    assert deck.slides[1].slide_layout.name == "Content"


def test_the_pictures_a_deck_places_are_named_as_written_each_once_and_one_in_a_line_is_said() -> None:
    text = '# 甲\n![a](<my pic.png> "标题")\n- ![b](b.png)\n\n# 乙\n![a](<my pic.png>)\n- 见图 ![c](c.png) 说明\n'
    assert office.pictures(text) == ["my pic.png", "b.png"]
    assert office.notes(text) == ["a picture inside a line of text (only a picture on a line of its own is placed; "
                                  "its caption is kept as text)"]


def test_a_picture_is_checked_upright_and_resampled_without_its_metadata() -> None:
    image = Image.new("RGB", (400, 200), (200, 100, 50))
    exif = image.getexif()
    exif[0x0112] = 6
    out = io.BytesIO()
    image.save(out, "JPEG", exif=exif.tobytes())
    assert deck_media.size(out.getvalue()) == (200, 400)
    placed, crop = deck_media.placed(out.getvalue(), 1.0, 1.0, True)
    with Image.open(io.BytesIO(placed)) as upright:
        assert upright.size[1] > upright.size[0] and 0x0112 not in upright.getexif()
    assert crop[1] == crop[3] > 0
    assert deck_media.problem(_png(10, 10, kind="TIFF")).startswith("it is a TIFF picture")
    assert deck_media.problem(b"not a picture") == "it is not a picture that can be opened, or it is damaged"
    assert deck_media.problem(_png(10, 10)) == ""


@pytest.mark.parametrize("name", sorted(deck_theme.THEMES))
def test_every_text_a_theme_draws_is_readable_on_what_it_sits_on(name: str) -> None:
    theme = deck_theme.THEMES[name]
    for text, ground, large, where in deck_theme.PAIRS:
        assert deck_theme.contrast(theme, text, ground) >= (3 if large else 4.5), (name, where)


def test_a_theme_line_chooses_the_colours_and_an_unknown_one_is_said() -> None:
    data = package.make(".pptx", "theme: warm\n" + STATS)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        scheme = etree.fromstring(archive.read("ppt/theme/theme1.xml")).find(f".//{A}clrScheme")
    assert scheme.get("name") == "Mibo Warm" and scheme.find(f"{A}lt1/{A}srgbClr").get("val") == "FBF6EE"
    deck = Presentation(io.BytesIO(data))
    assert [s.shapes.title.text for s in deck.slides] == ["第一年的目标"] and len(_groups(deck.slides[0])) == 3
    assert office.notes("theme: purple\n# 甲\n- 一") == ["theme: purple is not one of slate, warm and plain, so the "
                                                       "deck is in slate"]
    assert office.notes("# 甲\n- 一") == []


def test_exact_replacement_reaches_the_words_on_cards_steps_and_a_quote() -> None:
    data = office.make(LOOKS, PICTURES)
    for old, new in (("日均客流", "日均到店"), ("选址签约", "选址谈判"), ("不被催着走", "不用赶时间"), ("园区店", "园区新店")):
        data = office.replaced(data, old, new, False)
    deck = Presentation(io.BytesIO(data))
    words = [s.text_frame.text for slide in deck.slides for s in _shapes(slide.shapes) if s.has_text_frame]
    assert any("日均到店" in w for w in words) and any(w.startswith("选址谈判") for w in words)
    assert "希望楼下有一个能坐一下午、不用赶时间的地方。" in words and any(w.startswith("园区新店") for w in words)
    step = next(s for s in _boxes(deck.slides[3]) if s.text_frame.text.startswith("选址谈判"))
    assert step.text_frame.paragraphs[0].runs[0].font.bold


def _overlap(a, b) -> bool:
    return (a.left < b.left + b.width and b.left < a.left + a.width and a.top < b.top + b.height
            and b.top < a.top + a.height)


@pytest.mark.parametrize("name", sorted(deck_theme.THEMES))
def test_no_look_runs_off_its_slide_lies_on_another_part_or_holds_more_text_than_it_fits(name: str) -> None:
    deck = _deck(f"theme: {name}\n{LOOKS}", PICTURES)
    assert [s.slide_layout.name for s in deck.slides] == [
        "Cover", "Title Only", "Title Only", "Title Only", "Title Only", "Section", "Title Only", "Picture",
        "Title Only", "Title Only"]
    for slide in deck.slides:
        parts = list(slide.shapes)
        for shape in parts:
            assert shape.left >= 0 and shape.top >= 0, shape.name
            assert shape.left + shape.width <= deck.slide_width and shape.top + shape.height <= deck.slide_height
        for n, shape in enumerate(parts):
            for other in parts[n + 1:]:
                # A line lies between two circles, touching each.
                assert not _overlap(shape, other) or MSO_SHAPE_TYPE.LINE in (shape.shape_type, other.shape_type), (
                    slide.slide_layout.name, shape.name, other.name)
        for shape in _shapes(parts):
            if shape.has_text_frame and not shape.is_placeholder and shape.text_frame.text.strip("“"):
                _fits(shape)


def test_a_slide_that_holds_all_its_text_is_centred_and_a_continued_one_starts_at_the_top() -> None:
    short = _deck("# 背景\n- 现有系统上线于 2021 年\n- 用户反馈集中在积分到账慢").slides[0]
    assert short.placeholders[1].text_frame._bodyPr.get("anchor") == "ctr"
    long = _deck("# 背景\n" + "".join(f"- 第 {n} 条：这是一段较长的说明文字，用来模拟真实汇报中冗长的要点描述。\n"
                                       for n in range(30)))
    assert len(long.slides) > 1
    assert all(s.placeholders[1].text_frame._bodyPr.get("anchor") is None for s in long.slides)
    table = _deck("# 对比\n| 指标 | 改版前 |\n|---|---:|\n| 到账时间 | 24 小时 |\n").slides[0]
    grid = next(s for s in table.shapes if s.has_table)
    body_top, body_height = Inches(deck_layout.BODY[1]), Inches(deck_layout.BODY[3])
    assert grid.top - body_top == pytest.approx(body_top + body_height - grid.top - grid.height, abs=Inches(0.02))


def test_text_after_a_table_too_long_to_share_its_slide_is_on_the_slide_after_it() -> None:
    rows = "\n".join(f"| {n} | 希望生成的文档能直接交付，不需要再次排版 |" for n in range(1, 41))
    deck = _deck(f"# 受访者\n| 序号 | 诉求 |\n|---|---|\n{rows}\n以上为全部受访者。")
    assert deck.slides[-1].placeholders[1].text_frame.text == "以上为全部受访者。"
