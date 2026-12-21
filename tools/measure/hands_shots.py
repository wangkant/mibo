"""Pictures of the marks of the character's hands (mibo/cues), made with no window on the screen.

    python tools/measure/hands_shots.py <folder>

The marks are drawn by the app's own code (cues.plan for where and how strong, cues.paint for the drawing) into
off-screen bitmaps and laid over a backdrop: a sample page a headless browser drew, for the app's browser, and a
plain drawn window, for another program. It writes hands-browser-<moment>-<light|dark>.png and
hands-desk-<moment>-<light|dark>.png, the moments being a click, typing, reading, and the still version shown
while the system's animations are off. Windows only (GDI+).
"""
from __future__ import annotations

import asyncio
import io
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from mibo.cues import paint
from mibo.cues.plan import Scene
from mibo.web import installed_browser

SCALE = 2.0
VIEW = (980, 620)
PAGE = """<!doctype html><html class="THEME"><meta charset="utf-8"><style>
:root { --bg:#f6f8f7; --card:#fff; --ink:#17201c; --sec:#5d6762; --line:#e3e7e5; --green:#0f6b4f; --sunk:#fff; }
.dark { --bg:#15181a; --card:#1e2224; --ink:#eceeed; --sec:#9aa3a0; --line:#2e3437; --green:#2f9a78; --sunk:#1b1f21; }
* { box-sizing:border-box; } html { background:var(--bg); }
body { margin:0; font:15px/1.4 "Segoe UI",system-ui,sans-serif; color:var(--ink); background:var(--bg); }
header { display:flex; align-items:center; gap:22px; padding:18px 36px; background:var(--card);
  border-bottom:1px solid var(--line); }
.brand { font-weight:700; font-size:17px; } .mark { display:inline-block; width:26px; height:26px; border-radius:7px;
  background:var(--green); vertical-align:-7px; margin-right:9px; }
#q { flex:1; max-width:420px; height:40px; border:1px solid var(--line); border-radius:20px; padding:0 18px;
  font:inherit; color:var(--ink); background:var(--sunk); outline:none; }
main { padding:26px 36px; } h1 { font-size:19px; margin:0 0 16px; }
.chips span { display:inline-block; padding:7px 15px; border:1px solid var(--line); border-radius:18px;
  margin-right:8px; background:var(--card); font-weight:600; font-size:13.5px; }
.chips .on { background:var(--green); border-color:var(--green); color:#fff; }
.grid { display:grid; grid-template-columns:1fr 1fr; gap:20px; margin-top:20px; }
.card { background:var(--card); border:1px solid var(--line); border-radius:14px; padding:16px; }
.pic { height:170px; border-radius:9px; background:linear-gradient(135deg,#dfe7fb,#cfe6dc); }
.dark .pic { background:linear-gradient(135deg,#27304a,#20382f); }
.name { font-weight:600; font-size:16px; margin:14px 0 4px; } .sub { color:var(--sec); font-size:13.5px; }
.row { display:flex; align-items:center; justify-content:space-between; margin-top:16px; }
.price { font-size:23px; font-weight:700; }
button { font:inherit; font-weight:600; color:#fff; background:var(--green); border:0; border-radius:19px;
  height:38px; padding:0 20px; }
</style><body><header><span class="brand"><span class="mark"></span>Example Shop</span>
<input id="q" value="27-inch 4K monitor"><span style="margin-left:auto;font-weight:600">Cart</span></header>
<main><h1>Results for “27-inch 4K monitor”</h1>
<div class="chips"><span class="on">Under $300</span><span class="on" id="chip">USB-C</span><span>IPS</span><span>144 Hz</span></div>
<div class="grid">
<div class="card"><div class="pic"></div><div class="name">27″ 4K IPS monitor</div><div class="sub">4.6 · 1,204 reviews · USB-C 65 W</div>
<div class="row"><span class="price">$279</span><button id="add">Add to cart</button></div></div>
<div class="card"><div class="pic"></div><div class="name">27″ 4K IPS, USB-C hub</div><div class="sub">4.4 · 856 reviews · USB-C 90 W</div>
<div class="row"><span class="price">$299</span><button>Add to cart</button></div></div>
</div></main>"""
BOX_JS = """(id) => { const e = document.getElementById(id), r = e.getBoundingClientRect();
  return [r.x, r.y, r.width, r.height, parseFloat(getComputedStyle(e).borderTopLeftRadius)]; }"""


def lay(backdrop: Image.Image, scene: Scene, now: float) -> Image.Image:
    """`backdrop` with the scene's sprites at `now` over it, each at its opacity, as the layer shows them."""
    out = backdrop.convert("RGBA")
    for sprite in scene.frame(now):
        bitmap = paint.draw(sprite)
        mark = bitmap.image()
        bitmap.close()
        if sprite.wide:
            mark = mark.crop((sprite.left, 0, sprite.left + sprite.wide, sprite.h))
        mark.putalpha(mark.getchannel("A").point([round(v * sprite.alpha) for v in range(256)]))
        out.alpha_composite(mark, (max(0, sprite.x + sprite.left), max(0, sprite.y)))
    return out.convert("RGB")


def moments(boxes: dict, area: tuple) -> dict[str, tuple[Scene, float]]:
    """The scene and the moment of each picture: `boxes` are the button pressed and the field typed into, px."""
    click = Scene(scale=SCALE)
    bx, by, bw, bh = boxes["press"][:4]
    click.click(bx - 260 * SCALE, by - 150 * SCALE, None, 0.0)
    click.click(bx + bw / 2, by + bh / 2, boxes["press"], 1.0)
    typing = Scene(scale=SCALE)
    fx, fy, fw, fh = boxes["field"][:4]
    typing.click(fx + fw / 2, fy + fh / 2, boxes["field"], 0.0)
    typing.typing(boxes["field"], 0.3)
    reading = Scene(scale=SCALE)
    reading.click(bx - 40 * SCALE, by + 90 * SCALE, None, 0.0)
    reading.reading(area, 1.0)
    still = Scene(scale=SCALE, still=True)
    still.click(bx + bw / 2, by + bh / 2, boxes["press"], 0.0)
    # A click as its ripple opens, typing as the ink is half drawn, the band two thirds across.
    return {"click": (click, click._arrive + 0.12), "type": (typing, 0.3 + 0.3), "read": (reading, 1.0 + 0.36),
            "still": (still, 0.5)}


async def pages() -> dict[str, tuple[Image.Image, dict]]:
    """The sample page, light and dark, as a headless browser draws it, with its boxes in px."""
    from playwright.async_api import async_playwright
    found = {}
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(executable_path=str(installed_browser.find_browser() or "") or None,
                                           headless=True)
        for theme in ("light", "dark"):
            page = await browser.new_page(viewport={"width": VIEW[0], "height": VIEW[1]}, device_scale_factor=SCALE)
            await page.set_content(PAGE.replace("THEME", theme))
            boxes = {name: tuple(v * SCALE for v in await page.evaluate(BOX_JS, ident))
                     for name, ident in (("press", "add"), ("field", "q"))}
            found[theme] = (Image.open(io.BytesIO(await page.screenshot())), boxes)
            await page.close()
        await browser.close()
    return found


def window(theme: str) -> tuple[Image.Image, dict]:
    """A plain program window drawn here (a note being saved), with its boxes in px."""
    dark = theme == "dark"
    back, face, ink, sec, line = (("#101214", "#1f2225", "#eceeed", "#9aa3a0", "#34393d") if dark else
                                  ("#dfe3e8", "#ffffff", "#1a1a1c", "#68686f", "#d9dce0"))
    s = SCALE
    image = Image.new("RGB", (round(VIEW[0] * s), round(VIEW[1] * s)), back)
    d = ImageDraw.Draw(image)
    font = lambda size, bold=False: ImageFont.truetype("segoeuib.ttf" if bold else "segoeui.ttf", round(size * s))  # noqa: E731
    px = lambda *v: tuple(round(n * s) for n in v)  # noqa: E731
    d.rounded_rectangle(px(90, 60, 890, 560), round(9 * s), face, line, round(s))
    d.text(px(114, 78), "Notes", ink, font(13))
    d.line(px(90, 112, 890, 112), line, round(s))
    for n, word in enumerate(("File", "Edit", "View")):
        d.text(px(114 + n * 56, 124), word, sec, font(13))
    d.text(px(114, 176), "Title", sec, font(13))
    field = px(114, 200, 866, 240)
    d.rounded_rectangle(field, round(5 * s), face, line, round(s))
    d.text(px(126, 209), "Trip plan for March", ink, font(14))
    for n, words in enumerate(("Book the 9:40 train to Kyoto", "Reserve two nights near the river",
                               "Send the itinerary to the group")):
        d.text(px(126, 274 + n * 34), "•  " + words, ink, font(14))
    press = px(766, 500, 866, 536)
    d.rounded_rectangle(press, round(5 * s), "#3a4046" if dark else "#26282c")
    d.text(px(799, 508), "Save", "#ffffff", font(14, True))
    other = px(652, 500, 752, 536)
    d.rounded_rectangle(other, round(5 * s), face, line, round(s))
    d.text(px(679, 508), "Cancel", ink, font(14))
    as_box = lambda r: (r[0], r[1], r[2] - r[0], r[3] - r[1])  # noqa: E731
    return image, {"press": as_box(press), "field": as_box(field), "area": as_box(px(90, 60, 890, 560))}


def main() -> None:
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    full = (0, 0, round(VIEW[0] * SCALE), round(VIEW[1] * SCALE))
    for theme, (backdrop, boxes) in asyncio.run(pages()).items():
        for moment, (scene, now) in moments(boxes, full).items():
            lay(backdrop, scene, now).save(out / f"hands-browser-{moment}-{theme}.png")
    for theme in ("light", "dark"):
        backdrop, boxes = window(theme)
        for moment, (scene, now) in moments(boxes, boxes["area"]).items():
            lay(backdrop, scene, now).save(out / f"hands-desk-{moment}-{theme}.png")


if __name__ == "__main__":
    main()
