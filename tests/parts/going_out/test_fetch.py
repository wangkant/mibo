"""What the guarded fetch hands back when it may fetch: the page after redirects between public pages, of the
types its caller takes; and where it stops (the redirect cap, an address too long). The refusals, and a compressed
page that arrives decoded, are floors (floors/boundary/test_safe_fetch.py)."""
from __future__ import annotations

from types import SimpleNamespace

from mibo.web import fetch as reading
from mibo.web.ingestion import MAX_URL_LENGTH, safe_fetch_url

PAGE = "<html><head><title>Shore Notes</title></head><body><p>Tide pools at dawn.</p></body></html>"


async def fetch(url: str, **taken):
    return await safe_fetch_url(url, timeout=5, max_wire_bytes=128 * 1024, max_decoded_bytes=128 * 1024, **taken)


async def test_only_the_types_the_caller_takes_are_kept(web) -> None:
    base = web.name("shore.example", "93.184.216.34")
    web.site.put("/page", PAGE)
    web.site.put("/blob", b"\x00\x01binary", "application/octet-stream")
    web.site.put("/bare", PAGE, "")
    html = {"allowed_content_types": ("text/html", "application/xhtml+xml"), "require_content_type": True}
    assert (await fetch(f"{base}/page", **html)).content == PAGE.encode()
    assert await fetch(f"{base}/blob", **html) is None
    assert await fetch(f"{base}/bare", **html) is None
    assert (await fetch(f"{base}/blob")).content == b"\x00\x01binary"


async def test_a_redirect_between_public_pages_is_followed_to_its_end(web) -> None:
    first = web.name("old.example", "93.184.216.34")
    second = web.name("new.example", "2606:4700::1111")
    web.site.put("/moved", "", status=301, headers={"Location": f"{second}/here"})
    web.site.put("/here", "", status=302, headers={"Location": "/page"})
    web.site.put("/page", PAGE)
    got = await fetch(f"{first}/moved")
    assert got.content == PAGE.encode() and got.url == f"{second}/page"
    assert web.site.log == ["GET /moved", "GET /here", "GET /page"]
    assert web.lookups == ["old.example", "new.example", "new.example"]


async def test_a_page_asked_for_by_its_etag_that_is_as_it_was_comes_back_as_304(web) -> None:
    base = web.name("shore.example", "93.184.216.34")
    web.site.put("/page", "", status=304)
    got = await fetch(f"{base}/page", headers={"If-None-Match": '"a1"'})
    assert (got.status_code, got.content) == (304, b"")
    # Not asked for: no page, as before.
    assert await fetch(f"{base}/page") is None


async def test_a_page_read_plainly_once_is_looked_at_again_by_code(web) -> None:
    base, words = web.name("shore.example", "93.184.216.34"), "The tide pools open at low water. " * 6
    page = f"<html><head><title>Shore</title></head><body><article><h1>Shore</h1><p>{words}</p></article></body></html>"
    web.site.put("/page", page, headers={"ETag": '"a1"'})
    first = await reading.for_chat(SimpleNamespace(visitor_keeper=None), f"{base}/page")
    assert first.etag == '"a1"'
    again = await reading.again(f"{base}/page", "")
    assert (again.status, again.text, again.etag) == (200, first.text, '"a1"')
    web.site.put("/page", "", status=304)
    assert (await reading.again(f"{base}/page", '"a1"')).status == 304
    # Down, or a script's shell: it cannot be read so now.
    web.site.put("/page", "busy", status=503)
    assert await reading.again(f"{base}/page", "") is None
    web.site.put("/page", '<html><body><div id="app"></div></body></html>')
    assert await reading.again(f"{base}/page", "") is None


async def test_redirects_stop_at_the_cap(web) -> None:
    base = web.name("loop.example", "93.184.216.34")
    web.site.put("/loop", "", status=302, headers={"Location": "/loop"})
    assert await fetch(f"{base}/loop", max_redirects=3) is None
    assert web.site.log == ["GET /loop"] * 4


async def test_an_address_longer_than_the_cap_is_never_looked_up(web) -> None:
    base = web.name("long.example", "93.184.216.34")
    web.site.put("/page", PAGE)
    assert await fetch(f"{base}/page?q={'a' * MAX_URL_LENGTH}") is None
    assert web.lookups == [] and web.site.log == []
