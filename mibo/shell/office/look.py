"""Pictures of a deck's slides or a document's pages as the app's panel draws them (fileview.js), for the model to
check what it made before giving it to the person, as Anthropic's pptx skill renders a deck's slides into a grid of
thumbnails and looks at them (github.com/anthropics/skills, skills/pptx/scripts/thumbnail.py).

No office program is started. The installed browser draws the panel's own viewer, headless, on a profile of its own
(web/installed_browser.py) with every request it would make refused, so what the model sees is what the person sees
when they open the card. Slides go three to a row, PER_PICTURE to a picture; a document's pages six to a picture.
Anything that fails leaves no picture: the file was made all the same, and the model is told it was not looked at.
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import time
from pathlib import Path

from mibo.web import installed_browser

logger = logging.getLogger("mibo.shell")

STATIC = Path(__file__).resolve().parents[2] / "static" / "welcome"
# Slides or pages in one picture, and the most pictures of one file [own choice: twelve slides at 380 pixels wide
# stay readable in a picture a model takes whole; a long deck is looked at in its first 48].
PER_PICTURE = {"deck": 12, "pages": 6}
MOST_PICTURES = 4
WIDTH = 1200
# How long the drawing may take, the browser's start with it [own choice].
DRAW_S = 45
QUALITY = 70
KINDS = {".pptx": "deck", ".docx": "pages"}
# The drawings begun and not yet ended, the ones past their time and still closing their browser among them.
_drawing: set[asyncio.Task] = set()
# How long a drawing cut off at its time may go on closing and still keep the render profile to itself; one that
# has not ended by then (a driver that never answers) no longer stands in the way of the next [own choice].
CLOSING_S = 60
# When each drawing was cut off (time.monotonic), until it ends.
_cut: dict[asyncio.Task, float] = {}

_PAGE = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline';
script-src 'unsafe-inline'; font-src data:">
<style>%(css)s
html,body{margin:0;background:#e9e9ec}
#out{width:%(width)dpx;box-sizing:border-box;padding:16px}
.fv-deck,.fv-pages{display:grid!important;grid-template-columns:repeat(3,1fr);gap:16px!important;margin:0!important;
padding:0!important;background:none!important}
.fv-slide-wrap{grid-template-columns:22px 1fr!important}
</style></head><body><div id="out"></div>
<script>
window.paKit = {
  el(tag, className = "", text = "") {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text) node.textContent = text;
    return node;
  },
  button(className, text) {
    const node = document.createElement("button");
    node.className = className;
    node.textContent = text;
    return node;
  },
};
window.paI18n = { words: () => ({}), t: () => "" };
</script>
<script>%(viewer)s</script>
<script>
const view = %(view)s;
const out = document.getElementById("out");
if (%(kind)s === "deck") out.append(window.paFileView.deck(view));
else window.paFileView.pages(view, out, () => {});
</script></body></html>"""


def page(kind: str, view: dict) -> str:
    """The viewer's page for one file's preview, nothing in it fetched: the app's own styles and fileview.js inline,
    the preview as JSON (every "<" escaped, so no text in it ends the script)."""
    css = "\n".join((STATIC / name).read_text(encoding="utf-8") for name in ("app.css", "fileview.css"))
    viewer = (STATIC / "fileview.js").read_text(encoding="utf-8")
    data = json.dumps(view, ensure_ascii=False).replace("<", "\\u003c")
    return _PAGE % {"css": css, "width": WIDTH, "viewer": viewer, "view": data, "kind": json.dumps(kind)}


def preview(path: str) -> tuple[str, dict] | None:
    """(kind, the panel's preview) of a deck or a Word document; None for any other file."""
    kind = KINDS.get(os.path.splitext(path)[1].lower())
    if not kind:
        return None
    from mibo.shell.office import preview_deck, preview_doc  # noqa: PLC0415 start
    with open(path, "rb") as f:
        data = f.read()
    return kind, (preview_deck.deck(data) if kind == "deck" else preview_doc.document(data))


async def _draw(home: Path, kind: str, html: str) -> list[str]:
    browser = installed_browser.Browser(home / "runtime" / "render", headless=True)
    context = await browser.start()
    try:
        await context.route("**/*", lambda route: route.abort())
        tab = await context.new_page()
        await tab.set_viewport_size({"width": WIDTH + 32, "height": 900})
        await tab.set_content(html, wait_until="load")
        await tab.evaluate("document.fonts.ready.then(() => true)")
        boxes = await tab.evaluate("""() => [...document.querySelectorAll('.fv-slide-wrap, .fv-page')].map((n) => {
            const r = n.getBoundingClientRect();
            return [r.left, r.top + scrollY, r.width, r.height];
        })""")
        step = PER_PICTURE[kind]
        shots = []
        for at in range(0, min(len(boxes), step * MOST_PICTURES), step):
            group = boxes[at:at + step]
            top = min(b[1] for b in group) - 8
            bottom = max(b[1] + b[3] for b in group) + 8
            shot = await tab.screenshot(type="jpeg", quality=QUALITY, full_page=True,
                                        clip={"x": 0, "y": max(top, 0), "width": WIDTH + 32, "height": bottom - top})
            shots.append(base64.b64encode(shot).decode("ascii"))
        return shots
    finally:
        await browser.stop()


def _drawn(task: asyncio.Task) -> None:
    """A drawing has ended, in time or cancelled after it: off the list, and what it raised is taken so the loop
    does not report it as never retrieved."""
    _drawing.discard(task)
    _cut.pop(task, None)
    if not task.cancelled():
        task.exception()


async def pictures(home, path: str) -> list[str]:
    """Pictures of the deck's slides or the document's pages at `path` as base64 JPEG, a dozen slides or six pages
    each; [] for any other file and when they cannot be drawn."""
    try:
        found = await asyncio.to_thread(preview, path)
        if not found or not (found[1].get("slides") or found[1].get("blocks")):
            return []
        html = await asyncio.to_thread(page, *found)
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
        task = asyncio.ensure_future(_draw(Path(home), found[0], html))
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
