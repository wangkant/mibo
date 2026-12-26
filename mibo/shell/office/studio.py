"""Draws pages a script in the workshop asks for (shell/workshop.py): HTML or SVG of its own, or a deck or a document as the
app's panel shows it, to a PNG, a JPEG or a PDF, by the installed browser, headless and with no way to any network."""
from __future__ import annotations

import asyncio
import base64
import contextlib
from pathlib import Path

from mibo.shell.office import look
from mibo.web import installed_browser

# No page reaches anything: every request is refused (`draw`), and what is no request to a page's own reading (a socket, a
# call between browsers) finds a proxy where nothing listens, no name and no other way out.
CUT_OFF = ("--proxy-server=http://127.0.0.1:9", "--proxy-bypass-list=<-loopback>", "--host-resolver-rules=MAP * ~NOTFOUND",
           # The one switch by its name in today's browsers and in earlier ones, each of which passes over the other.
           "--webrtc-ip-handling-policy=disable_non_proxied_udp", "--force-webrtc-ip-handling-policy=disable_non_proxied_udp")
# The largest picture, in pixels on a side: past it a browser gives an empty one (Chromium's texture limit).
SIDE_MOST = 16384
DRAW_S = 60


class Studio:
    """One browser for all a script draws, started at its first page; `close` when the script has ended."""

    def __init__(self, home: Path) -> None:
        self.home = home
        self.lock = asyncio.Lock()
        self.browser: installed_browser.Browser | None = None
        self.context = None

    async def close(self) -> None:
        if self.browser is not None:
            await self.browser.stop()
            self.browser = None

    async def draw(self, asked: dict) -> bytes:
        async with self.lock:
            if self.browser is None:
                browser = installed_browser.Browser(self.home / "runtime" / "workshop", headless=True, more=CUT_OFF)
                self.context = await browser.start()
                self.browser = browser
                await self.context.route("**/*", lambda route: route.abort())
            return await asyncio.wait_for(self._draw(asked), DRAW_S)

    async def _draw(self, asked: dict) -> bytes:
        kind, to, scale = asked["kind"], asked["to"], float(asked["scale"])
        width, height = int(asked["width"]), int(asked["height"] or 0)
        if to not in (".png", ".jpg", ".jpeg", ".pdf"):
            raise ValueError(f"no {to or 'such'} file: .png, .jpg or .pdf")
        if max(width, height) * scale > SIDE_MOST:
            raise ValueError(f"more than {SIDE_MOST} pixels on a side")
        tab = await self.context.new_page()
        try:
            if "file" in asked:
                kind = look.KINDS[kind]
                shown = await asyncio.to_thread(look.view, kind, base64.b64decode(asked["file"]))
                if to == ".pdf":
                    return await look.printed(tab, kind, shown)
                return base64.b64decode((await look.shots(tab, kind, shown, [int(asked["page"])]))[0])
            html = asked["html"]
            await tab.set_viewport_size({"width": width, "height": height or 800})
            await tab.set_content(html if "<body" in html or "<html" in html else (
                f'<!DOCTYPE html><meta charset="utf-8"><style>body{{margin:0}}svg{{display:block}}</style>{html}'), wait_until="load")
            await tab.evaluate("document.fonts.ready.then(() => true)")
            if not height:
                height = await tab.evaluate("Math.ceil(document.documentElement.getBoundingClientRect().height)")
            if to == ".pdf":
                return await tab.pdf(width=f"{width}px", height=f"{height}px", print_background=True)
            return await capture(tab, width, height, scale, to)
        finally:
            with contextlib.suppress(Exception):
                await tab.close()


async def capture(tab, width: int, height: int, scale: float, to: str = ".png") -> bytes:
    session = await tab.context.new_cdp_session(tab)
    await session.send("Emulation.setDeviceMetricsOverride",
                       {"width": width, "height": height, "deviceScaleFactor": scale, "mobile": False})
    if to == ".png":
        await session.send("Emulation.setDefaultBackgroundColorOverride", {"color": {"r": 0, "g": 0, "b": 0, "a": 0}})
    shot = await session.send("Page.captureScreenshot", {"format": "png"} if to == ".png" else {"format": "jpeg", "quality": 85})
    return base64.b64decode(shot["data"])
