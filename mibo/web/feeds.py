"""Reading RSS and Atom feeds into finds: the entries, their text, cover and date."""
from __future__ import annotations

import html
import io
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import TYPE_CHECKING
from urllib.parse import urljoin, urlsplit

from mibo.store.library import Item
from mibo.web.pagefacts import site_name
from mibo.web.players import player_for

if TYPE_CHECKING:
    import feedparser

_TAG = re.compile(r"<[^>]+>")
# A post's own stylesheet, script or comment reads as code once the tags are gone.
_HIDDEN = re.compile(r"<(style|script)\b.*?</\1\s*>|<!--.*?-->", re.S | re.I)
_IMG = re.compile(r"""<img[^>]+src=["']([^"']+)["']""", re.I)


@dataclass
class Find:
    """One thing a source brought: the item, and its cover's address when the source names one."""
    item: Item
    picture: str = ""


def plain(text: object, limit: int = 600) -> str:
    """Markup taken out of a summary, cut at `limit`."""
    words = " ".join(html.unescape(_TAG.sub(" ", _HIDDEN.sub(" ", str(text or "")))).split())
    return words[:limit]


# Image hosts that cut a picture to size when the address asks. Many feeds name
# the full original (often over the half megabyte a cover is read to), so the
# cover is asked for at card size instead: (host ends with, pattern, replacement).
_SMALLER = (
    ("brightspotcdn.com", re.compile(r"/resize/[^/]+/"), "/resize/640/"),                   # NPR
    ("nyt.com", re.compile(r"-(?:mediumSquareAt3X|superJumbo|jumbo)\.jpg$"), "-articleLarge.jpg"),
    ("365dm.com", re.compile(r"/\d+x\d+/"), "/768x432/"),                                   # Sky News
    ("apartmenttherapy.info", re.compile(r"/image/upload/+"), "/image/upload/f_jpg,q_auto:eco,c_fill,w_640/"),
    ("", re.compile(r"/master/pass/"), "/master/w_640,c_limit/"),                           # Condé Nast titles
)
_QUERY_SMALLER = (("natgeofe.com", "w=640"), ("ignimgs.com", "width=640"), ("polygonimages.com", "w=640"),
                  ("tmtpost.com", "imageView2/2/w/640"), ("b-cdn.net", "width=640"))


def smaller(picture: str) -> str:
    """The cover's address at card size, where its host can do that."""
    host = urlsplit(picture).hostname or ""
    for ending, pattern, replacement in _SMALLER:
        if host.endswith(ending):
            picture = pattern.sub(replacement, picture, count=1)
    for ending, query in _QUERY_SMALLER:
        if host.endswith(ending) and "?" not in picture:
            return f"{picture}?{query}"
    # Bilibili's image host takes the size after an @.
    if host.endswith("hdslb.com") and "@" not in urlsplit(picture).path:
        return picture + "@640w_360h_1c.jpg"
    # WordPress sites (and the Photon service in front of many) cut an upload to width; the others ignore it.
    if "/wp-content/uploads/" in picture and "?" not in picture:
        return f"{picture}?w=640"
    return picture


def secure(picture: str) -> str:
    """The address over https: a protocol-relative or http one is upgraded, as a browser does on a secure page."""
    if picture.startswith("//"):
        return "https:" + picture
    return "https://" + picture.removeprefix("http://") if picture.startswith("http://") else picture


def find(url: str, title: str, *, site: str = "", kind: str = "", text: str = "", author: str = "",
         published: str = "", picture: str = "", length: int | None = None) -> Find:
    """A find from its public facts. A YouTube or Bilibili address becomes a
    video with its player; `kind` is otherwise article, post or page."""
    player = player_for(url)
    picture = secure(picture)
    return Find(Item(url=url, site=site or site_name(url), kind="video" if player else (kind or "article"),
                     title=plain(title, 200), author=plain(author, 80), published=str(published or ""),
                     length=length, description=plain(text), embed=player),
                smaller(picture) if picture.startswith("https://") else "")


def feed_document(body: bytes, base_url: str, content_type: str = "") -> feedparser.FeedParserDict:
    """feedparser's reading of a fetched RSS or Atom document: broken markup, odd dates and the
    encoding the document declares included. It gets the bytes as a stream, so it never opens an
    address or a file itself. ValueError when the bytes are no feed."""
    # The answer's type and charset weigh in as RFC 3023 says; its address is the base of relative links.
    # The HTML is never shown, only taken down to text (`plain`), so feedparser need not clean it.
    # Imported here: it costs a fifth of a second, and no feed is read before the page is up.
    import feedparser  # noqa: PLC0415 heavy
    doc = feedparser.parse(io.BytesIO(body), resolve_relative_uris=False, sanitize_html=False,
                           response_headers={"content-location": base_url, "content-type": content_type})
    # An empty answer leaves no version at all, where one that is no feed has an empty one.
    if not doc.get("version"):
        raise ValueError(f"not a feed: {base_url}")
    return doc


def _picture(entry: dict) -> str:
    """The picture the entry names: an image media:content, else its thumbnail, else an image enclosure."""
    for media in entry.get("media_content", []):
        if media.get("url") and (media.get("medium") == "image" or media.get("type", "image").startswith("image")):
            return media["url"]
    for media in entry.get("media_thumbnail", []):
        if media.get("url"):
            return media["url"]
    for enclosure in entry.get("enclosures", []):
        if enclosure.get("href") and enclosure.get("type", "").startswith("image"):
            return enclosure["href"]
    return ""


def parse_feed(body: bytes, base_url: str, *, site: str = "", content_type: str = "",
               text: Callable[[dict], str] | None = None) -> list[Find]:
    """The entries of an RSS 2.0, RSS 1.0 or Atom document, in the feed's order. `text`
    picks an entry's description where a source knows better than the feed's own."""
    doc = feed_document(body, base_url, content_type)
    atom = doc.version.startswith("atom")
    found: list[Find] = []
    for entry in doc.entries:
        link = urljoin(base_url, entry.get("link") or entry.get("id") or "")
        # An RSS item's content:encoded is the story and its description often a stub; an Atom
        # summary is meant as one. feedparser also files a media caption as plain-text content and
        # an author's note as HTML beside the story, so the story is the longest HTML part.
        content = max((part.value for part in entry.get("content", []) if part.type == "text/html"),
                      key=len, default="")
        summary = entry.get("summary", "")
        words = (summary or content) if atom else (content or summary)
        # Mastodon and other short-post feeds give no title; the post's opening words stand in.
        title = entry.get("title") or plain(words, 100)
        if not link.startswith(("http://", "https://")) or not title:
            continue
        picture = _picture(entry)
        if not picture:
            # NPR opens some stories with a one-pixel tracking image; the picture is the first real one.
            shown = [src for src in _IMG.findall(words) if "/tracking/" not in src]
            picture = urljoin(link, html.unescape(shown[0])) if shown else ""
        when = entry.get("published_parsed") or entry.get("updated_parsed")
        published = (datetime(*when[:6], tzinfo=timezone.utc).isoformat() if when
                     else entry.get("published") or entry.get("updated", ""))
        found.append(find(link, title, site=site, text=text(entry) if text else words,
                          author=entry.get("author_detail", {}).get("name", ""), picture=picture,
                          published=published))
    return found
