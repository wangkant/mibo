"""A public page read for a chat reply: fetched plainly first, read again in the signed-out headless visitor browser
when the fetch was refused, a script's shell, or lacked the list asked for. Nothing is clicked or sent; a check or
sign-in stops the read. trafilatura gets only the decoded page, so the app's guarded fetch is all that reaches the
network; the text comes in pagetext's lines (`## ` headings, `- ` items, `| --- |` tables).
"""
from __future__ import annotations

import asyncio
import logging
import re
import warnings
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, NamedTuple
from urllib.parse import urljoin

from mibo.web import read as reading
from mibo.web.ingestion import safe_fetch_url
from mibo.web.pagefacts import facts_from
from mibo.web.sites import TOKEN

logger = logging.getLogger("mibo.web")

# The plain fetch: its time, and how much of a page it takes (a long article's page runs to a few megabytes).
FETCH_S = 8.0
FETCH_MAX = 4 * 1024 * 1024
# The rendered read: all of it, and a screen scrolled for a list that shows fewer than LIST_ROWS rows.
RENDER_S = 12.0
# The visitor browser's start, waited for before the read's own time begins: it closes when idle, and a cold start
# on a busy computer ate the read's time, so a first read failed and a second one worked [Playwright's launch
# timeout, 30 s by default].
START_S = 30.0
LIST_SCREENS, LIST_ROWS = 1, 15
# Sites answer a browser's request more readily than a script's. A round adds the person's Accept-Language.
HEADERS = {"User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                          "Chrome/126.0 Safari/537.36")}
# A fetch is thin below SHELL characters of main text (a script's shell gives none or its noscript line; a short
# Chinese news story runs to 150); a list is lacking with fewer than LIST_LINKS links that carry words.
SHELL = 100
LIST_LINKS = 12
ROWS_SHOWN = 50
# The part of a page its head is read from.
HEAD_MAX = 1_500_000
_LINK = re.compile(r"<a\b[^>]*>(.*?)</a>", re.S | re.I)
_HREF = re.compile(r"<a\b[^>]*?\bhref\s*=\s*[\"']?([^\"'\s>]+)", re.I)
# The links a page read hands on (safety/given.py), at most.
LINKS_MOST = 400
_TAG = re.compile(r"<[^>]+>")
_HEADING = re.compile(r"^#{1,6} ", re.M)
_RULE = re.compile(r"^\|(?:\s*:?-+:?\s*\|)+$", re.M)


class _Head(HTMLParser):
    """The meta pairs, JSON-LD, title, canonical address and icons of a page, as pagefacts.facts_from reads them."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.meta: list[list[str]] = []
        self.ld: list[str] = []
        self.icons: list[str] = []
        self.title = self.canonical = ""
        self._in = ""

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): v or "" for k, v in attrs}
        if tag == "meta":
            key = (a.get("property") or a.get("name") or a.get("itemprop") or "").lower()
            if key and a.get("content"):
                self.meta.append([key, a["content"]])
        elif tag == "link":
            rel = a.get("rel", "").lower().split()
            if "canonical" in rel and not self.canonical:
                self.canonical = a.get("href", "")
            if ("icon" in rel or "apple-touch-icon" in rel) and a.get("href") and not a["href"].endswith(".svg"):
                self.icons.append(a["href"])
        elif tag == "title" and not self.title:
            self._in = "title"
        elif tag == "script" and a.get("type", "").lower() == "application/ld+json":
            self._in = "ld"
            self.ld.append("")

    def handle_endtag(self, tag):
        if tag in ("title", "script"):
            self._in = ""

    def handle_data(self, data):
        if self._in == "title":
            self.title += data
        elif self._in == "ld" and len(self.ld[-1]) < 200_000:
            self.ld[-1] += data


def _trafilatura():
    """trafilatura, imported without the warning its downloader (never used here) gives when no SOCKS library is
    installed."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        import trafilatura  # noqa: PLC0415 heavy
    return trafilatura


def _sniffed(content: bytes) -> str | None:
    """The charset a page's bytes show when nothing names one: UTF-8 when they are, else charset-normalizer's
    guess (trafilatura's detect_encoding), GB2312 and GBK read as GB18030."""
    from w3lib.encoding import resolve_encoding  # noqa: PLC0415 heavy
    guesses = _trafilatura().utils.detect_encoding(content)
    return resolve_encoding(guesses[0]) if guesses else None


def decoded(content: bytes, content_type: str = "") -> str:
    """A fetched page as text, in the charset its header names, else its own meta, else the one its bytes show."""
    from w3lib.encoding import html_to_unicode  # noqa: PLC0415 heavy
    return html_to_unicode(content_type or None, content, auto_detect_fun=_sniffed)[1]


def head(html: str, url: str) -> tuple[dict, list[str]]:
    """pagefacts.facts_from's fields from a fetched page's head (title, site, description, picture, player, kind),
    and the icons it names."""
    found = _Head()
    found.feed(html[:HEAD_MAX])
    facts = facts_from({"meta": found.meta, "ld": found.ld, "canonical": found.canonical,
                        "title": " ".join(found.title.split())}, url)
    return facts, found.icons


def main_text(html: str, wide: bool = False) -> str:
    """A page's main text as trafilatura finds it, its tables kept and its menus, footers and asides left out
    (more of the page with `wide`, for a list), in pagetext's lines."""
    text = _trafilatura().extract(html, include_tables=True, include_formatting=True, output_format="markdown",
                                  favor_recall=wide) or ""
    text = _HEADING.sub("## ", text)
    return _RULE.sub(lambda rule: "|" + " --- |" * (rule.group(0).count("|") - 1), text)


def links(html: str, base: str) -> list[str]:
    """The web addresses a page's links go to, made whole against its address."""
    out = [urljoin(base, unescape(href)) for href in _HREF.findall(html)]
    return list(dict.fromkeys(url for url in out if url.startswith(("http://", "https://"))))[:LINKS_MOST]


def thin(status: int, html: str, text: str, wants_list: bool) -> str:
    """Why a plain fetch is not the page as a person sees it ("" when it is): refused, a shell with little main
    text, or no list where one is asked for."""
    if status >= 400:
        return "refused"
    if len(text) < SHELL:
        return "shell"
    if wants_list and sum(1 for words in _LINK.findall(html) if len(_TAG.sub("", words).strip()) >= 4) < LIST_LINKS:
        return "no_list"
    return ""


def _page(content: bytes, content_type: str, url: str, wide: bool) -> tuple[str, str, str]:
    """(html, title, main text) of fetched bytes."""
    html = decoded(content, content_type)
    return html, head(html, url)[0]["title"], main_text(html, wide)


class Fetched(NamedTuple):
    status: int
    html: str
    title: str
    text: str
    url: str
    etag: str = ""


class Page(NamedTuple):
    """A page as the chat reads it (`for_chat`); `etag` is None when a browser drew it, which `again` cannot do."""
    title: str
    text: str
    url: str
    links: list[str]
    etag: str | None = None


async def plain(agent: Any, url: str, wide: bool = False, etag: str = "") -> Fetched | None:
    """A plain fetch's status, page, title, main text, final address and ETag; None when it failed or may not be made
    (every redirect hop is checked to be public). `wide` takes more of the page, for a list; with `etag`, a page still
    as it was then comes back as status 304 and no text."""
    result = await safe_fetch_url(
        url, timeout=FETCH_S, max_wire_bytes=FETCH_MAX, max_decoded_bytes=2 * FETCH_MAX,
        headers={**HEADERS, "User-Agent": f"{HEADERS['User-Agent']} {TOKEN}",
                 "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8", **({"If-None-Match": etag} if etag else {})},
        allowed_content_types=("text/html", "application/xhtml+xml"), require_content_type=True)
    if result is None:
        return None
    if result.status_code == 304:
        return Fetched(304, "", "", "", result.url, etag)
    html, title, text = await asyncio.to_thread(
        _page, result.content, str(result.headers.get("content-type") or ""), result.url, wide)
    return Fetched(result.status_code, html, title, text, result.url, str(result.headers.get("etag") or ""))


async def again(url: str, etag: str) -> Fetched | None:
    """A page `for_chat` once read by its plain fetch, as it is now, or of status 304 when its site says that nothing of it
    changed since `etag`; None when it cannot be read so now."""
    fetched = await plain(None, url, etag=etag)
    if fetched is None or reading.wall_at(fetched.url) or (fetched.status != 304 and len(fetched.text) < SHELL):
        return None
    return fetched


async def _warm(keeper: Any) -> None:
    """The visitor browser started, while the plain fetch runs, so a rendered read after it begins at once."""
    try:
        async with keeper.visitor.lock:
            await keeper.visitor._open()
    except Exception as exc:
        logger.info("[Agent] the visitor browser did not start: %s", type(exc).__name__)


def _rows(rows: list) -> str:
    """A list's rows as numbered lines: title, author, time and counts."""
    lines = []
    for row in rows[:ROWS_SHOWN]:
        counts = row.get("counts") if isinstance(row.get("counts"), dict) else {}
        bits = [" ".join(str(row.get(k) or "").split())[:200] for k in ("title", "author", "time")]
        bits.append(" ".join(f"{k} {v}" for k, v in list(counts.items())[:4]))
        if bits[0]:
            lines.append(f"{len(lines) + 1}. " + " | ".join(b for b in bits if b))
    return "\n".join(lines)


async def rendered(keeper: Any, url: str, wants_list: bool) -> tuple[str, str, str, list[str]] | None:
    """(title, text, final address, its rows' links) of `url` read in the visitor browser by RENDER_S; None for a
    wall, a private address or nothing read. A list asked for that shows few rows is scrolled a screen. A page
    the reader cannot tell is judged by the model of the agent the browser belongs to (read.read's `judge`)."""
    if not await keeper.public(url):
        return None
    until = asyncio.get_running_loop().time() + RENDER_S - 2
    ask = reading.asker(keeper.agent)

    async def judge(system: str, messages: list) -> str:
        # Within the read's own time: a page not judged by then reads as its structure showed.
        return await asyncio.wait_for(ask(system, messages), max(0.0, until + 1.5 - asyncio.get_running_loop().time()))
    async with keeper.visitor.tab() as tab:
        page = await reading.read(tab, url, within_s=until - asyncio.get_running_loop().time(), judge=judge)
        if wants_list and page.kind == "list" and len(page.rows) < LIST_ROWS and not page.wall:
            more = await reading.read(tab, url, here=True, screens=LIST_SCREENS,
                                      within_s=until - asyncio.get_running_loop().time())
            rows = {}
            reading.merge(rows, page.rows)
            reading.merge(rows, more.rows)
            page.rows = list(rows.values())
    if not await keeper.public(page.url):
        return None
    facts = facts_from(page.data, page.url)
    text = facts.get("text") or str(page.data.get("text") or "")
    if page.wall in ("verification", "sign_in", "error", "dead") or (page.wall and not page.rows and not text):
        logger.info("[Agent] read_page rendered: a %s wall (%s)", page.wall, page.evidence or "-")
        return None
    shown = page.kind == "list" or (page.kind != "item" and len(page.rows) >= 5)
    body = "\n\n".join(b for b in (_rows(page.rows) if shown else "", facts.get("description"), text) if b)
    if not body:
        return None
    return (facts.get("title") or str(page.data.get("title") or ""), body, page.url,
            [str(row["link"]) for row in page.rows if str(row.get("link") or "").startswith(("http://", "https://"))])


async def _drawn(keeper: Any, url: str, runtime: Path) -> reading.Page:
    async with keeper.visitor.tab() as tab:
        return await reading.read(tab, url, runtime=runtime, within_s=RENDER_S - 2)


async def listed(agent: Any, url: str, runtime: Path) -> tuple[list[dict], str]:
    """The rows of a site's list page as the visitor browser reads it, and why there are none: the wall it met, "error" when
    it was not read, or "" for a page that read."""
    keeper = agent.visitor_keeper
    if keeper is None or keeper.available() or not await keeper.public(url):
        return [], "error"
    try:
        await asyncio.wait_for(_warm(keeper), START_S)
        page = await asyncio.wait_for(_drawn(keeper, url, runtime), RENDER_S)
    except Exception as exc:
        logger.info("[Agent] a site's list was not read: %s", type(exc).__name__)
        return [], "error"
    return page.rows, page.wall


async def for_chat(agent: Any, url: str, wants_list: bool = False) -> Page | None:
    """A public page, or None when it cannot or may not be read: the plain fetch, else, when that is thin and a
    visitor browser is there (started while the fetch runs), the rendered read, and the fetch's text when that read is
    not to be had."""
    keeper = agent.visitor_keeper
    usable = keeper is not None and not keeper.available()
    if usable and keeper.visitor.context is None:
        agent._spawn(_warm(keeper))
    fetched = await plain(agent, url, wants_list)
    if fetched is not None and reading.wall_at(fetched.url):
        # Sent to a sign-in or a check: a browser is sent there too, and a wall is not got around.
        return None
    why = "failed" if fetched is None else thin(fetched.status, fetched.html, fetched.text, wants_list)
    kept = (None if fetched is None or fetched.status >= 400 or len(fetched.text) < SHELL
            else Page(fetched.title, fetched.text, fetched.url, links(fetched.html, fetched.url), fetched.etag))
    if not why or not usable:
        return kept
    try:
        await asyncio.wait_for(_warm(keeper), START_S)
        seen = await asyncio.wait_for(rendered(keeper, url, wants_list), RENDER_S)
    except asyncio.TimeoutError:
        seen = None
    except Exception as exc:
        # The browser itself failed: what the fetch brought stands.
        logger.warning("[Agent] the visitor browser could not read a page: %s", type(exc).__name__)
        seen = None
    logger.info("[Agent] read_page: plain fetch %s, rendered read %s", why, "used" if seen else "none")
    return Page(*seen) if seen else kept
