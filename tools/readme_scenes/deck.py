# ruff: noqa: F821  SAID is written over this by the scene.
import workshop
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches, Pt

NIGHT, PAPER, INK, GREY, BLUE, SAND = "16283F", "FFFFFF", "16283F", "66758A", "2F74D0", "F2B45A"
deck = workshop.deck({"dk1": INK, "lt1": PAPER, "dk2": NIGHT, "lt2": "F3F5F9", "accent1": BLUE, "accent2": SAND},
                     "Segoe UI Semibold", "Segoe UI", SAID["east"])


def block(slide, x, y, wide, high, color, shape=MSO_SHAPE.RECTANGLE):
    made = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(wide), Inches(high))
    made.fill.solid()
    made.fill.fore_color.rgb = RGBColor.from_string(color)
    made.line.fill.background()
    return made


def words(slide, x, y, wide, text, size, color=INK, bold=False):
    frame = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(wide), Inches(1)).text_frame
    frame.word_wrap = True
    run = frame.paragraphs[0].add_run()
    run.text, run.font.size, run.font.bold = text, Pt(size), bold
    run.font.color.rgb = RGBColor.from_string(color)


def page(title):
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    words(slide, 0.8, 0.6, 11.8, title, 32, bold=True)
    return slide


cover = deck.slides.add_slide(deck.slide_layouts[6])
block(cover, 0, 0, 13.34, 7.5, NIGHT)
for n, high in enumerate((1.9, 2.9, 4.2)):
    block(cover, 8.6 + 1.35 * n, 7.5 - high, 1.05, high, SAND if n == 2 else BLUE)
words(cover, 0.85, 2.3, 7.4, SAID["title"], 50, PAPER, bold=True)
words(cover, 0.9, 5.1 if SAID["east"] == "" else 4.4, 7, SAID["when"], 22, "B9C6DA")

result = page(SAID["result"])
for n, (figure, what) in enumerate(SAID["figures"]):
    block(result, 0.9 + 4.05 * n, 2.0, 0.7, 0.07, SAND if n else BLUE)
    words(result, 0.8 + 4.05 * n, 2.15, 3.9, figure, 60, bold=True)
    words(result, 0.8 + 4.05 * n, 3.35, 3.6, what, 20, GREY)
block(result, 0.9, 5.2, 7.13, 0.75, BLUE)
block(result, 8.03, 5.2, 4.37, 0.75, SAND)
words(result, 1.05, 5.3, 6, SAID["online"], 20, PAPER, bold=True)
words(result, 8.18, 5.3, 4, SAID["stores"], 20, bold=True)

trend = page(SAID["trend"])
data = CategoryChartData()
data.categories = [month for month, *_ in SAID["rows"]]
data.add_series(SAID["names"][0], [row[1] for row in SAID["rows"]])
data.add_series(SAID["names"][1], [row[2] for row in SAID["rows"]])
chart = trend.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(0.8), Inches(1.7), Inches(11.7), Inches(5.2), data).chart
chart.has_legend, chart.legend.position, chart.legend.include_in_layout = True, XL_LEGEND_POSITION.TOP, False
chart.value_axis.visible = chart.value_axis.has_major_gridlines = False
plot = chart.plots[0]
plot.gap_width, plot.overlap, plot.has_data_labels = 70, -8, True
for series, color in zip(plot.series, (BLUE, SAND), strict=True):
    series.format.fill.solid()
    series.format.fill.fore_color.rgb = RGBColor.from_string(color)
for part in (chart.legend, plot.data_labels, chart.category_axis.tick_labels):
    part.font.size, part.font.color.rgb = Pt(18), RGBColor.from_string(INK)

steps = page(SAID["steps"])
for n, (sign, month, what) in enumerate(SAID["plan"]):
    left = 0.9 + 4.05 * n
    block(steps, left, 2.0, 3.65, 3.9, "F3F5F9")
    workshop.shape(steps, workshop.icon(sign, f"#{BLUE}"), Inches(left + 0.35), Inches(2.4), Inches(0.75), Inches(0.75))
    words(steps, left + 0.25, 3.4, 3.2, month, 24, bold=True)
    words(steps, left + 0.25, 4.0, 3.2, what, 19, GREY)

deck.save(SAID["file"])
