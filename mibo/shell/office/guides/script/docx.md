Write what its reader needs, and set it as a good printer would for that kind of paper. How is yours to decide.

## What good is

- Whole: every part with its real content, from them or from what you looked up, nothing made up. What only they know
  is a plain blank, such as `[phone number]`, and a judgement or a proposal of yours is marked as one. The length they asked for.
- Right for its kind and place: an official letter follows its conventions in black; a report may carry colour, a page that
  sums it up, and a cover that is designed: a picture, a field of colour, a drawing of the subject, not type on white.
- Built as Word builds it: headings, lists, captions and body in styles, whose looks you set once; page numbers and
  contents as fields; tables with a header row that repeats.
- Contents are there when it opens: the TOC field with its entries and page numbers already in it, which the pictures
  tell you.
- Figures as a table or as a chart of Word's own: `workshop.chart(paragraph, XL_CHART_TYPE..., CategoryChartData(...),
  width, height)`, styled as python-pptx's charts are; `workshop.describe(it, "...")` says what a picture or a chart shows.
- No heading and no line that leads to a table alone at the foot of a page, no table cut in two that fits on one, no page almost empty.

## Worth knowing

- For Chinese, Japanese or Korean set `w:eastAsia` of the run fonts beside the Latin one.
- A cover without header and page number is a section of its own, its header not linked to the next.
- What python-docx has no call for (fields, borders, shading) is in the XML, which is open to you.

present_files the document alone, and say in a sentence or two what it holds and what they still have to fill in.

## Changing
- Anything more, such as parts moved, tables, charts or pictures: open it with python-docx in run_python, keep its styles,
  headers and numbering, change runs and not whole paragraphs, and save it under a new name.
