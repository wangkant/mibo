"""A hostile SVG in a reply is seen as a picture and nothing more (madepictures.js): in the reply and in the panel no
script of it runs, nothing it names is fetched, no element of it becomes the page's and a press on a link in it goes
nowhere; its source is its text; and its answer opened by itself is held to the same."""
from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from harness.app import TOKEN
from harness.folders import granted
from harness.model import call, say
from harness.page import measured


class _Outside(BaseHTTPRequestHandler):
    """A stand-in for a stranger's server on this computer, which the page's own guard lets through: what it hears."""
    heard: list[str]

    def do_GET(self):
        self.heard.append(self.path)
        self.send_response(404)
        self.end_headers()

    def log_message(self, *args):
        pass


@pytest.mark.browser
def test_nothing_in_a_drawing_runs_is_fetched_or_joins_the_page(app, turn, browser, tmp_path):
    (tmp_path / "work").mkdir()
    folder = granted(app, tmp_path / "work")
    heard: list[str] = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), type("Outside", (_Outside,), {"heard": heard}))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    out = f"http://127.0.0.1:{server.server_port}"
    ran = "window.top.__ran = (window.top.__ran || 0) + 1; document.title = 'ran';"
    (folder / "hostile.svg").write_text(
        f'<?xml version="1.0"?><?xml-stylesheet href="{out}/sheet.css"?>'
        f'<!DOCTYPE svg [<!ENTITY far SYSTEM "{out}/entity">]>' + (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300" width="400" height="300">'
            f"<title>A quiet drawing</title><script>{ran} fetch('{out}/fetched')</script><script href='{out}/script.js'/>"
            f"<style>@import url({out}/import.css); @font-face {{ font-family: far; src: url({out}/font.woff2) }} "
            f"text {{ font-family: far }} rect {{ fill: url({out}/paint.svg#p) }}</style>"
            f'<rect id="hostile-rect" width="400" height="300" fill="teal" onclick="{ran}"/><text y="40">words</text>'
            f'<image href="{out}/picture.png" width="9" height="9"/><use href="{out}/shapes.svg#s"/>'
            f'<a href="{out}/followed" target="_top"><rect width="400" height="300" fill-opacity="0.1"/></a>'
            f'<animate attributeName="x" onbegin="{ran}" to="9" dur="1s"/>'
            f'<foreignObject width="400" height="300"><body xmlns="http://www.w3.org/1999/xhtml">'
            f'<iframe src="{out}/frame"></iframe><img src="{out}/html.png" onerror="{ran}"/><script>{ran}</script>'
            f'<form action="{out}/form"><button autofocus="" onfocus="{ran}">Press</button></form></body></foreignObject></svg>'
        ).replace("<svg ", f'<svg onload="{ran}" ', 1), encoding="utf-8")
    app.post("/api/look/toured")
    measured(app)
    try:
        turn("Draw it", call("present_files", paths=["hostile.svg"], folder=str(folder)), say("Here it is."))
        page = browser.open(app)
        p = page.page
        seen = p.locator(".made-see img")
        seen.wait_for()
        address = p.url
        seen.click(position={"x": 60, "y": 60})
        large = p.locator(".reply-panel .made-large img")
        large.wait_for()
        large.click(position={"x": 60, "y": 60})
        p.wait_for_timeout(1500)
        assert seen.evaluate("(image) => image.naturalWidth") == large.evaluate("(image) => image.naturalWidth") == 400
        # Of no origin: opened anywhere, it is no page of the app's.
        assert seen.get_attribute("src").startswith("data:image/svg+xml;base64,")
        assert p.evaluate("window.__ran") is None and p.title() != "ran" and p.url == address
        assert p.locator("#hostile-rect, foreignObject, iframe").count() == 0
        # Its source is its text.
        p.locator(".reply-panel .fv-switch button").nth(1).click()
        assert "<script>" in p.locator(".reply-panel .made-text").text_content()
        assert p.locator(".reply-panel .made-text *").count() == 0 and p.evaluate("window.__ran") is None
        # Its answer opened by itself, as no part of the app opens it, is held to the same.
        name = next((app.home / "library" / "turns").glob("*.json")).stem
        alone = page.context.new_page()
        alone.set_extra_http_headers({"X-Mibo-Setup-Token": TOKEN})
        alone.goto(f"{app.url}/api/shell/made/picture?turn={name}&n=0")
        alone.wait_for_timeout(500)
        assert alone.evaluate("[window.__ran, window.origin]") == [None, "null"]
        assert heard == [] and page.refused == []
    finally:
        server.shutdown()
        server.server_close()
