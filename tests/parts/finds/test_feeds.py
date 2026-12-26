"""Feeds read into finds: what a person sees from a feed (titles, links, covers, times,
authors) survives broken markup, odd dates and a declared Chinese encoding, the
parser reads only the bytes it is handed, never an address or a file named in them, and
a site that refuses a browser its feed is asked once more under the app's own name."""
from __future__ import annotations

import asyncio
import http.server
import threading
from datetime import datetime
from pathlib import Path

import httpx
import pytest

from mibo.feed.sources import base, custom
from mibo.feed.sources.base import read_feed
from mibo.web.feeds import parse_feed
from mibo.web.sites import TOKEN

FEEDS = Path(__file__).resolve().parents[2] / "data" / "feeds"
BASE = "https://harbour.example/feed.xml"


def _feed(name: str) -> bytes:
    return (FEEDS / name).read_bytes()


def test_a_clean_feed_gives_each_entry_with_its_link_cover_time_and_author() -> None:
    lamp, ferry = parse_feed(_feed("clean.xml"), BASE, site="Harbour Notes")
    assert lamp.item.title == "The lighthouse gets a new lamp"
    assert lamp.item.url == "https://harbour.example/lighthouse"
    assert lamp.item.site == "Harbour Notes"
    assert "forty years" in lamp.item.description
    assert lamp.picture == "https://img.harbour.example/lamp.jpg"
    assert lamp.item.author == "Ada Keeper"
    assert datetime.fromisoformat(lamp.item.published) == datetime.fromisoformat("2026-11-18T09:30:00+01:00")
    # A relative link and a picture found only in the text are read against the feed and the entry.
    assert ferry.item.url == "https://harbour.example/ferry"
    assert ferry.picture == "https://harbour.example/img/ferry.png"


def test_a_feed_with_a_stray_ampersand_still_gives_its_entries() -> None:
    finds = parse_feed(_feed("stray-ampersand.xml"), "https://towngown.example/rss")
    assert [f.item.title for f in finds] == ["Bread & butter: the market returns", "Choir practice moves to Tuesday"]
    assert finds[0].item.url.startswith("https://towngown.example/market?day=sat")


def test_dates_written_in_odd_forms_are_read_as_times() -> None:
    spaced, broken = parse_feed(_feed("odd-date.xml"), "https://techwire.example/rss")
    assert datetime.fromisoformat(spaced.item.published) == datetime.fromisoformat("2026-11-18T18:18:30+08:00")
    assert datetime.fromisoformat(broken.item.published) == datetime.fromisoformat("2026-11-18T04:15:00+00:00")


def test_a_feed_in_gbk_reads_as_chinese_whatever_its_header_says() -> None:
    for header in ("text/xml", "application/rss+xml", ""):
        [snow] = parse_feed(_feed("gbk.xml"), "https://jiangnan.example/rss", content_type=header)
        assert snow.item.title == "西湖迎来初雪"
        assert snow.item.description == "今晨西湖下起了今年第一场雪。"


def test_a_feed_a_browser_tab_has_decoded_reads_by_the_charset_given_over_the_one_declared() -> None:
    decoded = _feed("gbk.xml").decode("gbk").encode("utf-8")
    [snow] = parse_feed(decoded, "https://jiangnan.example/rss", content_type="application/xml; charset=utf-8")
    assert snow.item.title == "西湖迎来初雪"


def test_a_fetched_feed_is_read_from_its_bytes_and_its_final_address() -> None:
    async def run() -> list:
        def answer(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/old":
                return httpx.Response(301, headers={"location": "https://jiangnan.example/rss"})
            return httpx.Response(200, content=_feed("gbk.xml"), headers={"content-type": "text/xml"})

        async with httpx.AsyncClient(transport=httpx.MockTransport(answer), follow_redirects=True) as http:
            return await read_feed(http, "https://jiangnan.example/old", site="江南日报")

    [snow] = asyncio.run(run())
    assert (snow.item.title, snow.item.site, snow.item.author) == ("西湖迎来初雪", "江南日报", "记者 王明")


@pytest.mark.parametrize("refusal", [httpx.Response(403), httpx.Response(406),
                                     httpx.Response(200, html="<html><body>Checking your browser</body></html>")],
                         ids=["forbidden", "not acceptable", "a page of checks"])
def test_a_feed_that_refuses_a_browser_is_read_under_the_app_s_own_name(refusal) -> None:
    asked: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request.headers["user-agent"])
        return refusal if "Mozilla" in asked[-1] else httpx.Response(200, content=_feed("clean.xml"))

    async def run(url: str) -> list:
        async with base.client(httpx.MockTransport(answer)) as http:
            return await read_feed(http, url)

    assert asyncio.run(run("https://jiangnan.example/rss"))
    assert len(asked) == 2 and asked[1] == TOKEN


@pytest.mark.parametrize("status", [404, 429, 500])
def test_a_feed_that_is_gone_or_busy_is_asked_for_once(status) -> None:
    asked: list[int] = []

    async def run() -> None:
        async with base.client(httpx.MockTransport(lambda request: asked.append(1) or httpx.Response(status))) as http:
            await read_feed(http, "https://jiangnan.example/rss")

    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(run())
    assert asked == [1]


def test_a_feed_of_their_own_that_refuses_a_browser_is_found_and_read(monkeypatch) -> None:
    asked: list[str] = []

    async def hops(http, url, headers) -> httpx.Response:
        asked.append(httpx.Headers(headers)["user-agent"])
        body = {"status_code": 403} if "Mozilla" in asked[-1] else {"status_code": 200, "content": _feed("clean.xml")}
        return httpx.Response(**body, request=httpx.Request("GET", url))

    async def public(url: str) -> bool:
        return True
    monkeypatch.setattr(custom, "_hops", hops)
    monkeypatch.setattr(custom, "public_address", public)

    async def run() -> tuple[list, list]:
        async with base.client() as http:
            found = await custom.discover(http, "https://jiangnan.example/rss")
            return found, await custom.source_for({**found[0], "key": "own-1"}).fetch(http)

    found, finds = asyncio.run(run())
    assert [entry["url"] for entry in found] == ["https://jiangnan.example/rss"] and finds and asked[1] == TOKEN


def test_a_redirect_that_names_no_address_is_no_feed(monkeypatch) -> None:
    async def target(url: str) -> tuple:
        return "jiangnan.example", "203.0.113.5", 443

    async def public(url: str) -> bool:
        return True
    monkeypatch.setattr(custom, "resolve_public_target", target)
    monkeypatch.setattr(custom, "public_address", public)
    monkeypatch.setattr(custom, "PinnedAsyncHTTPTransport",
                        lambda host, ip: httpx.MockTransport(lambda request: httpx.Response(302)))

    async def run() -> list:
        async with base.client() as http:
            return await custom.discover(http, "https://jiangnan.example/rss")
    assert asyncio.run(run()) == []


def test_an_atom_entry_without_a_title_is_titled_by_its_opening_words() -> None:
    # No declaration and no header: XML's own default, UTF-8, holds.
    atom = """<feed xmlns="http://www.w3.org/2005/Atom"><title>@ada</title>
<entry><id>https://social.example/@ada/1</id><link href="https://social.example/@ada/1"/>
<updated>2026-11-19T10:00:00Z</updated><content type="html">&lt;p&gt;潮水退了，海豹都躺在沙洲上。&lt;/p&gt;</content></entry>
</feed>""".encode()
    [post] = parse_feed(atom, "https://social.example/@ada.rss")
    assert post.item.title == "潮水退了，海豹都躺在沙洲上。"
    assert post.item.url == "https://social.example/@ada/1"


@pytest.mark.parametrize("body", [b"<!doctype html><html><head><title>Shop</title></head><body><p>Hello</p></body></html>",
                                  b""], ids=["a page", "an empty answer"])
def test_what_is_no_feed_is_refused(body) -> None:
    # An empty answer leaves feedparser with no version at all, which a read once met as an AttributeError.
    with pytest.raises(ValueError):
        parse_feed(body, "https://shop.example/", content_type="text/html")


@pytest.fixture
def listener():
    """A loopback server that records every request made to it."""
    asked: list[str] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            asked.append(self.path)
            body = _feed("clean.xml")
            self.send_response(200)
            self.send_header("Content-Type", "application/rss+xml")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args) -> None:
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}", asked
    server.shutdown()
    server.server_close()


def test_the_parser_opens_no_address_or_file_named_in_what_it_is_handed(listener, tmp_path) -> None:
    origin, asked = listener
    saved = tmp_path / "saved.xml"
    saved.write_bytes(_feed("clean.xml"))
    # Bytes that read as an address or a path are only bytes: no feed, nothing fetched or opened.
    for handed in (f"{origin}/feed".encode(), str(saved).encode()):
        with pytest.raises(ValueError):
            parse_feed(handed, BASE)
    # An external entity in a feed is not fetched either.
    entity = f"""<?xml version="1.0"?><!DOCTYPE rss [<!ENTITY far SYSTEM "{origin}/entity">]>
<rss version="2.0"><channel><title>T</title><item><title>&far;</title><link>https://a.example/1</link></item>
</channel></rss>""".encode()
    parse_feed(entity, BASE)
    assert asked == []
