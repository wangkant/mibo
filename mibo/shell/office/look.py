"""Pictures of a deck's slides or a document's pages as the app's panel draws them (fileview.js), for the model to
check what it made before giving it to the person, as Anthropic's pptx skill renders a deck's slides into a grid of
thumbnails and looks at them (github.com/anthropics/skills, skills/pptx/scripts/thumbnail.py).

No office program is started. The installed browser draws the panel's own viewer, headless, on a profile of its own
(installed_browser.py) with every request it would make refused, so what the model sees is what the person sees
when they open the card. Slides go three to a row, PER_PICTURE to a picture; a document's pages six to a picture.
Anything that fails leaves no picture: the file was made all the same, and the model is told it was not looked at.
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
from pathlib import Path

from . import preview_deck, preview_doc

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
    with open(path, "rb") as f:
        data = f.read()
    return kind, (preview_deck.deck(data) if kind == "deck" else preview_doc.document(data))


async def _draw(home: Path, kind: str, html: str) -> list[str]:
    from ... import installed_browser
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


async def pictures(home, path: str) -> list[str]:
    """Pictures of the deck's slides or the document's pages at `path` as base64 JPEG, a dozen slides or six pages
    each; [] for any other file and when they cannot be drawn."""
    try:
        found = await asyncio.to_thread(preview, path)
        if not found or not (found[1].get("slides") or found[1].get("blocks")):
            return []
        html = await asyncio.to_thread(page, *found)
        return await asyncio.wait_for(_draw(Path(home), found[0], html), DRAW_S)
    except Exception as error:  # a file, a browser or a driver of any make: the file stands without its pictures
        logger.warning("pictures of %s not drawn: %s", os.path.basename(path), error)
        return []
