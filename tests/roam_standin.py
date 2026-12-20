"""Small sites for the page-reading tests: pages describing themselves in the
standard ways (or not at all), walls, a redirect and a subrequest to an
internal address, and a site's hot list, search and items."""
from __future__ import annotations

import io
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

ARTICLE = "<p>" + "</p><p>".join(
    f"Paragraph {n} of the story about tide pools, long enough to count as reading matter for anyone."
    for n in range(20)) + "</p>"
NAV = "<nav>" + " ".join(f"<a href='/n{n}'>Menu entry {n}</a>" for n in range(30)) + "</nav>"


def picture(width: int = 1600, height: int = 900) -> bytes:
    from PIL import Image
    out = io.BytesIO()
    Image.new("RGB", (width, height), (40, 120, 200)).save(out, "PNG")
    return out.getvalue()


def ld(value: dict) -> str:
    return f'<script type="application/ld+json">{json.dumps(value)}</script>'


class Recorder:
    """A loopback server under another name that only notes who reached it (macOS has no 127.0.0.2)."""

    def __init__(self, host: str = "localhost") -> None:
        self.hits: list[str] = []
        hits = self.hits

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args) -> None:
                pass

            def do_GET(self) -> None:
                hits.append(self.path)
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(b"<title>secret</title><p>internal</p>")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://{host}:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


class Site:
    def __init__(self, inside: str = "") -> None:
        self.inside = inside
        self.loads: list[str] = []
        self.cover = picture()
        self.videos = {f"BV1aa41167{n:02d}": f"Stand-in video {n}" for n in range(10)}
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def page(self, path: str, query: dict) -> tuple[int, str, str, dict]:
        """(status, content type, body, headers) for a GET."""
        html = "text/html; charset=utf-8"
        cover = f'<meta property="og:image" content="{self.url}/cover.png">'
        if path == "/og":
            return 200, html, (
                "<html><head><title>Tab title</title>"
                '<meta property="og:title" content="Tide pools at dawn">'
                '<meta property="og:site_name" content="Shore Notes">'
                '<meta property="og:type" content="article">'
                '<meta property="og:description" content="What lives in a tide pool.">'
                f"{cover}</head><body>{NAV}<article><h1>Tide pools</h1>{ARTICLE}</article></body></html>"), {}
        if path == "/ld":
            return 200, html, ("<html><head><title>A clip</title>" + ld({
                "@context": "https://schema.org", "@type": "VideoObject", "name": "Making bread by hand",
                "description": "Flour, water, time.", "thumbnailUrl": [f"{self.url}/cover.png"],
                "duration": "PT3M20S", "uploadDate": "2026-11-01", "author": {"@type": "Person", "name": "Ana"},
                "embedUrl": "https://player.vimeo.com/video/123"}) + "</head><body><main><p>Short.</p></main>"
                "</body></html>"), {}
        if path == "/both":
            return 200, html, (
                '<html><head><title>x</title><meta property="og:title" content="Harbour reopens">'
                '<meta property="og:site_name" content="Port Daily">' + ld({"@graph": [
                    {"@type": "WebSite", "name": "ignored"},
                    {"@type": "NewsArticle", "headline": "Harbour reopens after storm",
                     "author": [{"name": "Lee Chen"}], "datePublished": "2026-11-17T08:00:00Z",
                     "publisher": {"@type": "Organization", "name": "Port Daily Group"}}]})
                + f"</head><body><article>{ARTICLE}</article></body></html>"), {}
        if path == "/none":
            return 200, html, (
                f"<html><head><title>Plain page</title></head><body>{NAV}<div id='x'>{ARTICLE}</div>"
                "<footer><p>Copyright and many links in the footer that are not the reading.</p></footer>"
                "</body></html>"), {}
        if path == "/redirect":
            return 302, html, "", {"Location": f"{self.inside}/secret"}
        if path == "/hop":
            return 302, html, "", {"Location": "/og"}
        if path == "/sub":
            return 200, html, (
                f'<html><head><title>With a picture</title></head><body><p>Hello.</p>'
                f'<img src="{self.inside}/pixel.png"></body></html>'), {}
        if path == "/login":
            return 200, html, ('<html><head><title>Sign in</title></head><body><form>'
                               '<input type="password"></form></body></html>'), {}
        if path == "/check":
            return 200, html, ('<html><head><title>Just a moment...</title></head><body>'
                               '<iframe src="https://challenges.cloudflare.com/x"></iframe></body></html>'), {}
        if path == "/paid":
            return 200, html, ('<html><head><meta property="og:title" content="Members only">' + ld(
                {"@type": "NewsArticle", "headline": "Members only", "isAccessibleForFree": False})
                + "</head><body><p>Subscribe.</p></body></html>"), {}
        if path == "/file":
            return 200, "application/zip", "PK", {"Content-Disposition": "attachment; filename=a.zip"}
        if path == "/said":
            # A check said in words alone, longer than a page reader.js calls empty: no widget, no frame.
            return 200, html, ("<html><head><title>Security check</title></head><body><h1>Verify you are human</h1>"
                               "<p>" + "We noticed unusual traffic from your network. Please wait while we check "
                               "your browser before you go on. " * 3 + "</p></body></html>"), {}
        # A site's lists: a hot list its page fetches and draws, a search drawn by the server, and the items
        # they lead to, which declare no picture of their own (the row's is the cover).
        if path == "/hot":
            return 200, html, ("<html><head><title>Popular</title></head><body><h1>Popular now</h1>"
                               "<div id='list'></div><script>fetch('/api/hot').then(r => r.json()).then(d => {"
                               "document.getElementById('list').innerHTML = d.rows.map(r => "
                               "`<div class=\"card\"><a href=\"/item/${r.id}\"><img src=\"/cover.png\"></a>"
                               "<h3><a href=\"/item/${r.id}\">${r.title}</a></h3><span class=\"by\">Uploader A</span>"
                               "</div>`).join(''); });</script></body></html>"), {}
        if path == "/find":
            words = (query.get("q") or [""])[0]
            cards = "".join(f'<div class="result"><a href="/item/{ident}"><img src="{self.url}/cover.png"></a>'
                            f'<h3><a href="/item/{ident}">{words} {title}</a></h3><span>Uploader A</span></div>'
                            for ident, title in list(self.videos.items())[:6])
            return 200, html, (f"<html><head><title>{words} - search</title></head><body><h1>Results</h1>"
                               f"{cards}</body></html>"), {}
        if path.startswith("/item/"):
            ident = path.split("/")[2]
            return 200, html, (f'<html><head><title>{self.videos.get(ident, "?")}</title>'
                               f'<meta property="og:title" content="{self.videos.get(ident, "?")}">'
                               + ld({"@type": "VideoObject", "name": self.videos.get(ident, "?"),
                                     "description": "A video description.", "duration": "PT2M5S",
                                     "uploadDate": "2026-11-12", "author": {"@type": "Person", "name": "Uploader A"}})
                               + "</head><body><p>video page</p></body></html>"), {}
        return 404, html, "<title>gone</title>", {}

    def _handler(self):
        site = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args) -> None:
                pass

            def do_GET(self) -> None:
                url = urlsplit(self.path)
                site.loads.append(url.path)
                if url.path == "/cover.png":
                    self._send(200, "image/png", site.cover)
                    return
                if url.path == "/api/hot":
                    rows = [{"id": ident, "title": title} for ident, title in site.videos.items()]
                    self._send(200, "application/json", json.dumps({"rows": rows}).encode())
                    return
                status, kind, body, headers = site.page(url.path, parse_qs(url.query))
                self._send(status, kind, body.encode("utf-8"), headers)

            def _send(self, status: int, kind: str, body: bytes, headers: dict | None = None) -> None:
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                for name, value in (headers or {}).items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(body)

        return Handler
