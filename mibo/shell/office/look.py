"""Pictures of a deck's slides, a document's pages or a workbook's sheets as the app's panel draws them (fileview.js,
deckview.js), and of an SVG as the reply shows it (madepictures.js), for the model to see what it made and better it before
it gives it to the person.

The installed browser draws them headless, every request refused; a failure tells the model it was not looked at."""
from __future__ import annotations

import asyncio
import base64
import io
import json
import logging
import os
import re
import time
import zipfile
from pathlib import Path

from PIL import Image, UnidentifiedImageError

from mibo.shell import office
from mibo.shell import pictures as seen_pictures
from mibo.store.media import OUTSIDE_FORMATS
from mibo.web import installed_browser

logger = logging.getLogger("mibo.shell")

STATIC = Path(__file__).resolve().parents[2] / "static" / "welcome"
RENDERER = STATIC / "vendor" / "pptx-renderer" / "pptx-renderer.js"
# One picture's width, about the widest a model takes whole, and by kind how many slides or pages stand beside and under
# one another in it: the words on each can still be read [own choice].
WIDTH = 1560
LAID = {"deck": (2, 3), "pages": (3, 1), "sheets": (1, 1), "svg": (1, 1)}
# The most pictures of one file at a time; the rest are asked for by their numbers.
MOST_PICTURES = 6
# The highest part of a sheet one picture shows [own choice].
SHEET_HIGH = 1500
# How long the drawing may take, the browser's start with it [own choice].
DRAW_S = 60
QUALITY = 80
# How wide the page a single drawing or one or two slides or pages stand on is.
ALONE = 1200
KINDS = {".pptx": "deck", ".docx": "pages", ".xlsx": "sheets", ".svg": "svg"}
# The drawings begun and not yet ended, the ones past their time and still closing their browser among them.
_drawing: set[asyncio.Task] = set()
# How long a drawing cut off at its time may go on closing and still keep the render profile to itself; one that
# has not ended by then (a driver that never answers) no longer stands in the way of the next [own choice].
CLOSING_S = 60
# When each drawing was cut off (time.monotonic), until it ends.
_cut: dict[asyncio.Task, float] = {}

_PAGE = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data: blob:; style-src 'unsafe-inline';
script-src 'unsafe-inline'; font-src data: blob:">
<style>%(css)s
html,body{margin:0;padding:0;display:block;height:auto;overflow:visible;background:#d6d6da}
#out{box-sizing:border-box;padding:12px;display:grid;grid-template-columns:repeat(%(columns)d,minmax(0,1fr));gap:12px;align-items:start}
.fv-pages{display:contents}
.fv-grid-wrap{max-height:none;width:max-content;overflow:visible;background:#fff}
</style></head><body><div id="out"></div>
<script>window.paI18n = { words: () => ({}), t: () => "" };</script>
%(scripts)s
<script>
const view = %(view)s, only = %(only)s, out = document.getElementById("out");
window.drawn = (async () => {
  if (%(kind)s === "deck") {
    const bytes = Uint8Array.from(atob(view), (c) => c.charCodeAt(0));
    return window.paDeck.draw(bytes.buffer, out, { only });
  }
  if (%(kind)s === "pages") {
    window.paFileView.pages(view, out, () => {});
    const all = [...out.querySelectorAll(".fv-page")];
    all.forEach((page, n) => only && !only.includes(n + 1) && page.remove());
    return { count: all.length };
  }
  view.sheets.forEach((sheet, n) => {
    if (only && !only.includes(n + 1)) return;
    const grid = window.paFileView.grid(sheet);
    out.append(grid);
    window.paFileView.overlay(sheet, grid);
  });
  return { count: view.sheets.length };
})();
</script></body></html>"""


# An SVG on white as the reply shows it: an <img>, in which no script of it runs and nothing is fetched.
_SVG_PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'">
<style>html,body{margin:0;background:#fff}
img{display:block;margin:16px;width:min(%(width)dpx - 32px,%(long)dpx * %(ratio)f);aspect-ratio:%(ratio)f}</style>
</head><body><img class="fv-page" src="data:image/svg+xml;base64,%(data)s"></body></html>"""


def numbered(asked: str) -> tuple[str, list[int]]:
    """(the file, the numbers of its slides, pages or sheets) that `asked` names, in any way they are written after it:
    "plan.pptx 3,5-7", "plan.pptx slides 1 – 3"; no number for all of them."""
    named = re.match(r"\s*(.*\.[A-Za-z0-9]{2,5})(?![A-Za-z0-9.])(.*)", asked, re.S)
    if not named:
        return asked.strip(), []
    ends = [sorted((int(first), int(last or first))) for first, last in re.findall(
        r"(\d{1,5})(?:\s*[-\u2010-\u2015\u2212~\uff5e\u301c\u5230\u81f3]\s*(\d{1,5}))?", named[2])]
    return named[1], [n for first, last in ends for n in range(first, min(last, first + 200) + 1)]


def view(kind: str, data: bytes):
    """What the page draws a file of `kind` (KINDS) from: a deck's own bytes, a document's or a workbook's preview."""
    with zipfile.ZipFile(io.BytesIO(data)) as package:
        if office.bulky(package):
            raise ValueError("it unpacks to far more than its size")
    if kind == "deck":
        return base64.b64encode(data).decode("ascii")
    from mibo.shell.office import preview_doc, preview_sheet  # noqa: PLC0415 start
    return preview_doc.document(data) if kind == "pages" else preview_sheet.workbook(data)


def drawing(path: str) -> dict | None:
    """What the page draws an SVG from: its size and its bytes; None for one the reply could not show either."""
    drawn = seen_pictures.drawn(path)
    return {**seen_pictures.measured(path), "data": base64.b64encode(drawn[0]).decode("ascii")} if drawn else None


def page(kind: str, shown, only: list[int] | None = None, columns: int = 0) -> str:
    """The page that draws `shown` (`view`), or its slides, pages or sheets numbered in `only`; nothing in it is fetched: the
    app's own styles and scripts are inline, what the file holds is JSON (every "<" escaped, so no text in it ends the script)."""
    if kind == "svg":
        return _SVG_PAGE % {"width": ALONE, "long": ALONE, "ratio": shown["w"] / shown["h"], "data": shown["data"]}
    sheets = ("deckview.css",) if kind == "deck" else ("tokens.css", "controls.css", "app.css", "fileview.css")
    scripts = (RENDERER, STATIC / "deckview.js") if kind == "deck" else (STATIC / "kit.js", STATIC / "fileview.js")
    return _PAGE % {"css": "\n".join((STATIC / name).read_text(encoding="utf-8") for name in sheets),
                    "scripts": "\n".join(f"<script>{path.read_text(encoding='utf-8')}</script>" for path in scripts),
                    "columns": columns or LAID[kind][0], "only": json.dumps(only), "kind": json.dumps(kind),
                    "view": json.dumps(shown, ensure_ascii=False).replace("<", "\\u003c")}


_PRINT = """
@page { margin: 0 }
html, body { background: none }
#out { display: block; padding: 0; -webkit-print-color-adjust: exact }
.slide-wrap { display: block; padding: 0; break-after: page }
.slide-wrap:last-child, .fv-page:last-child { break-after: auto }
.slide-no { display: none }
.slide, .fv-page { border-radius: 0; box-shadow: none; opacity: 1; break-after: page }
"""


async def printed(tab, kind: str, shown) -> bytes:
    """The PDF of a deck or a document, each slide or page on one of its own size."""
    await tab.set_content(page(kind, shown, columns=1).replace("</head>", f"<style>{_PRINT}</style></head>", 1), wait_until="load")
    known = await tab.evaluate("window.drawn")
    # A document's page is in points, a deck's slide in CSS pixels.
    w, h = (f"{shown['page']['w']}pt", f"{shown['page']['h']}pt") if kind == "pages" else (f"{known['width']}px", f"{known['height']}px")
    await tab.add_style_tag(content=f"@page {{ size: {w} {h} }} .slide, .fv-page {{ width: {w}; height: {h} }}")
    await tab.evaluate("new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))")
    return await tab.pdf(prefer_css_page_size=True, print_background=True)


async def shots(tab, kind: str, shown, only: list[int] | None = None) -> list[str]:
    """Pictures of the slides, pages or sheets numbered in `only`, or of all, as base64 JPEG: fewer to a picture, and so
    larger, where only one or two are asked for."""
    across, down = (1, 1) if only and len(only) <= 2 else LAID[kind]
    if kind == "pages" and only and len(only) == 2:
        across = 2
    await tab.set_viewport_size({"width": WIDTH if across > 1 or kind == "sheets" else ALONE, "height": 900})
    await tab.set_content(page(kind, shown, only, across), wait_until="load")
    known = await tab.evaluate("window.drawn")
    if known and known.get("failed"):
        logger.info("[Agent] parts of slides %s could not be drawn", sorted(set(known["failed"])))
    boxes = await tab.evaluate("""() => [...document.querySelectorAll('.slide-wrap, .fv-page, .fv-grid-wrap')].map((n) => {
        const r = n.getBoundingClientRect();
        return [r.left, r.top + scrollY, r.width, r.height];
    })""")
    found = []
    for at in range(0, len(boxes), across * down)[:MOST_PICTURES]:
        group = boxes[at:at + across * down]
        top = max(min(b[1] for b in group) - 8, 0)
        width = min(max(b[0] + b[2] for b in group) + 8, 2 * WIDTH)
        bottom = max(b[1] + b[3] for b in group) + 8
        shot = await tab.screenshot(type="jpeg", quality=QUALITY, full_page=True, clip={
            "x": 0, "y": top, "width": width, "height": min(bottom - top, SHEET_HIGH if kind == "sheets" else 4 * WIDTH)})
        found.append(base64.b64encode(shot).decode("ascii"))
    return found


async def _draw(home: Path, kind: str, shown, only: list[int] | None) -> list[str]:
    browser = installed_browser.Browser(home / "runtime" / "render", headless=True)
    context = await browser.start()
    try:
        await context.route("**/*", lambda route: route.abort())
        return await shots(await context.new_page(), kind, shown, only)
    finally:
        await browser.stop()


def picture(path: str) -> list[str]:
    """A picture file as one of these pictures: no wider than a model takes, over white where it is clear; [] for any other
    file."""
    try:
        with Image.open(path, formats=OUTSIDE_FORMATS) as opened:
            whole = opened.convert("RGBA")
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        return []
    whole.thumbnail((WIDTH, WIDTH))
    page, out = Image.new("RGB", whole.size, "white"), io.BytesIO()
    page.paste(whole, mask=whole.getchannel("A"))
    page.save(out, "JPEG", quality=QUALITY)
    return [base64.b64encode(out.getvalue()).decode("ascii")]


def _drawn(task: asyncio.Task) -> None:
    """A drawing has ended, in time or cancelled after it: off the list, and what it raised is taken so the loop
    does not report it as never retrieved."""
    _drawing.discard(task)
    _cut.pop(task, None)
    if not task.cancelled():
        task.exception()


async def pictures(home, path: str, only: list[int] | None = None) -> list[str]:
    """Pictures of the slides, pages or sheets of the file at `path`, or of an SVG (`shots`); [] for any other file and when
    they cannot be drawn."""
    kind = KINDS.get(os.path.splitext(path)[1].lower())
    if not kind:
        return []
    try:
        shown = await asyncio.to_thread(lambda: drawing(path) if kind == "svg" else view(kind, Path(path).read_bytes()))
        if not shown:
            return []
        # A drawing that ran out of time is left to close its browser behind the reply; until it has, the render
        # profile is its own, and a file made meanwhile goes without pictures. A task of another loop is none of
        # this one's (a loop that ended took its tasks with it). Nothing is awaited between this look and the
        # start below, so two files made at once cannot both find the profile free.
        loop = asyncio.get_running_loop()
        _drawing.difference_update([task for task in _drawing if task.done() or task.get_loop() is not loop])
        for task in [task for task in _drawing if time.monotonic() - _cut.get(task, float("inf")) > CLOSING_S]:
            # Cut off that long ago and never ended: given up on, said once, so it does not cost every later
            # file its pictures until the app starts again.
            _drawing.discard(task)
            logger.warning("a drawing cut off %s seconds ago has not ended: no longer waited for", CLOSING_S)
        for task in [task for task in _cut if task not in _drawing]:
            del _cut[task]
        if _drawing:
            logger.warning("pictures of %s not drawn: an earlier drawing is still closing", os.path.basename(path))
            return []
        task = asyncio.ensure_future(_draw(Path(home), kind, shown, only))
        _drawing.add(task)
        task.add_done_callback(_drawn)
        try:
            done, _ = await asyncio.wait({task}, timeout=DRAW_S)
        except asyncio.CancelledError:
            _cut[task] = time.monotonic()
            task.cancel()
            raise
        if not done:
            # Not awaited: wait_for would wait out the browser's whole closing, and a driver that never starts
            # for good, so the deadline was no bound on the write.
            _cut[task] = time.monotonic()
            task.cancel()
            logger.warning("pictures of %s not drawn: not done in %s seconds", os.path.basename(path), DRAW_S)
            return []
        if task.cancelled():
            # Ended from inside the browser's own start or stop: no picture, and not this write's cancelling.
            logger.warning("pictures of %s not drawn: the drawing was cut off", os.path.basename(path))
            return []
        return task.result()
    except Exception as error:  # a file, a browser or a driver of any make: the file stands without its pictures
        logger.warning("pictures of %s not drawn: %s", os.path.basename(path), error)
        return []
