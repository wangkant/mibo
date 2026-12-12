"""A picture of a page holds nothing that is the person's alone (web/operate.py picture_of): a field secret by its type
or autocomplete (a card number in a plain text box among them), one the look found secret by its own words, such
fields in a frame of another origin of the page's own site and in a frame from another site, and a payment, sign-in or
bot-check frame are covered before the picture is encoded, as OpenAI's browsers keep what the person typed out of
the model's screenshots. Everything to cover is written in pure red; a red field that is no secret shows that the
picture still shows red. Three stand-in pages on this computer, in the headless browser."""
from __future__ import annotations

import asyncio
import base64
import io
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import ClassVar

import pytest

from mibo.web import operate

pytestmark = pytest.mark.browser

RED = "color:#f00;font:bold 28px monospace;border:0;width:360px;height:44px;display:block"
PAGES = {
    "/": (f"<body style='margin:8px;background:#fff'>"
          f"<input id='card' autocomplete='cc-number' aria-label='Name on the order' value='4111 1111 1111 1111' "
          f"style='{RED}'>"
          f"<input id='word' aria-label='Password' value='hunter2pass' style='{RED}'>"
          f"<input id='shown' aria-label='City' value='Lisbon' style='{RED}'>"
          "<iframe id='same' src='{same_site}/code' style='border:0;width:380px;height:60px;display:block'></iframe>"
          "<iframe id='other' src='{other_site}/code' style='border:0;width:380px;height:60px;display:block'></iframe>"
          "<iframe id='check' src='{other_site}/recaptcha/check' style='border:0;width:380px;height:60px;"
          "display:block'></iframe>"
          "</body>"),
    "/code": (f"<body style='margin:4px;background:#fff'><input autocomplete='one-time-code' aria-label='Code' "
              f"value='493817' style='{RED}'></body>"),
    "/recaptcha/check": "<body style='margin:0;background:#f00'><p style='height:60px'></p></body>",
}


class Site(BaseHTTPRequestHandler):
    hosts: ClassVar[dict] = {}

    def do_GET(self):
        raw = PAGES.get(self.path, "").format(**Site.hosts).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *args):
        pass


def red(image, box=None) -> int:
    """How many pixels of `image` (or of its `box`) are red, as the pages write what is to be covered."""
    part = image.crop(box) if box else image
    return sum(1 for r, g, b in part.getdata() if r > 180 and g < 50 and b < 50)


def encoded(image):
    """`image` through the encoding picture_of sends, whose compression thins pure red text."""
    from PIL import Image
    out = io.BytesIO()
    image.save(out, format="JPEG", quality=80)
    return Image.open(io.BytesIO(out.getvalue())).convert("RGB")


@pytest.fixture
def pictured():
    from mibo import installed_browser
    from mibo.web.pageops import Page
    from mibo.web.tabs import PlaywrightTab
    try:
        from PIL import Image
        from playwright.async_api import async_playwright
    except ImportError as missing:
        pytest.skip(f"no Playwright or Pillow: {missing}")
    own, same_site = ThreadingHTTPServer(("127.0.0.1", 0), Site), ThreadingHTTPServer(("127.0.0.1", 0), Site)
    for server in (own, same_site):
        threading.Thread(target=server.serve_forever, daemon=True).start()
    # The same site from another origin (another port), and another site (another host): a frame in the page's own
    # process its script cannot reach, and one in a process of its own.
    Site.hosts = {"same_site": f"http://127.0.0.1:{same_site.server_address[1]}",
                  "other_site": f"http://localhost:{own.server_address[1]}"}

    async def take():
        found = installed_browser.find_browser()
        async with async_playwright() as pw:
            try:
                browser = await pw.chromium.launch(executable_path=str(found) if found else None, headless=True)
            except Exception as missing:
                pytest.skip(f"no headless browser: {missing}")
            tab = await browser.new_page(viewport={"width": 800, "height": 600})
            await tab.goto(f"http://127.0.0.1:{own.server_address[1]}/")
            await tab.wait_for_load_state("load")
            page = Page(PlaywrightTab(tab))
            await page.state()
            places = await tab.evaluate("Object.fromEntries(['card', 'word', 'shown', 'same', 'other', 'check'].map("
                                        "(id) => { const r = document.getElementById(id).getBoundingClientRect(); "
                                        "return [id, [r.x, r.y, r.x + r.width, r.y + r.height].map(Math.round)]; }))")
            raw = await tab.screenshot()
            picture = await operate.picture_of(page)
            await browser.close()
        return (Image.open(io.BytesIO(raw)).convert("RGB"),
                Image.open(io.BytesIO(base64.b64decode(picture["picture"]))).convert("RGB"), places, page)
    try:
        yield asyncio.run(take())
    finally:
        for server in (own, same_site):
            server.shutdown()
            server.server_close()


def test_a_picture_covers_every_secret_field_and_frame_left_to_the_person_and_nothing_else(pictured):
    before, after, places, page = pictured
    shown = tuple(places.pop("shown"))
    # Unmasked, each secret shows in red: the card number, the password, the code in each frame, the check frame.
    assert all(red(before, tuple(box)) > 100 for box in places.values()), places
    # Masked, none of them does, and only the field that is no secret still shows red, nearly all of what the same
    # encoding of the unmasked page shows.
    assert {name: red(after, tuple(box)) for name, box in places.items()} == dict.fromkeys(places, 0)
    assert red(after) == red(after, shown) > 0.8 * red(encoded(before), shown)
    # The field secret by its own words alone was so to the look.
    assert "Password" in {page.last[ident][1] for ident in page.secrets}
