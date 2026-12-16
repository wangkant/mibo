"""Places the character reads for its owner without anyone signing in.

A source is one public place (a site's hot list, a feed, an open API) and a
function that reads what is there now. Each module beside this one lists its
own in `SOURCES`; the package gathers them into one catalogue, each round
reads some of it (see `weights`), and what they bring goes into the library
with the walks' finds.
"""
from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace

import httpx

from mibo.web.feeds import Find, parse_feed
from mibo.web.fetch import HEADERS

# Seconds one source has to answer; a slow one is skipped until the next round.
TIMEOUT_S = 15
# A connection that takes this long has failed: shorter than TIMEOUT_S, so the failure is seen and recorded.
CONNECT_S = 8
# What one source may bring in one round.
PER_SOURCE = 12
GROUPS = ("news", "tech", "video", "community", "science", "culture", "own")


@dataclass(frozen=True)
class Source:
    key: str                    # lower case, unique: "hackernews"
    name: str                   # the source's name, in English
    about: str                  # one line for the model on what comes from it
    group: str                  # one of GROUPS
    fetch: Callable[[httpx.AsyncClient], Awaitable[list[Find]]]
    # Whose first rounds lean on it: readers of this language (a primary code, or zh-Hant), "all", or "".
    default: str = ""
    # The language what it brings is written in; "" for the person's own feeds.
    lang: str = "en"
    # The country or area whose platform or local press it is ("CN", "JP", "US"...); "" when global.
    region: str = ""
    # The platform it reads, by its key in web/platforms.py ("bilibili.com"); "" for a site that is not one.
    platform: str = ""


def written_in(lang: str, sources: list[Source], keys: set[str] | None = None) -> list[Source]:
    """`sources` with those in `keys` (all of them when None) marked as written in `lang`."""
    return [replace(s, lang=lang) if keys is None or s.key in keys else s for s in sources]


def local_to(region: str, sources: list[Source], keys: set[str] | None = None) -> list[Source]:
    """`sources` with those in `keys` (all of them when None) marked as local to `region`."""
    return [replace(s, region=region) if keys is None or s.key in keys else s for s in sources]


def client(transport: httpx.AsyncBaseTransport | None = None,
           mounts: dict[str, httpx.AsyncBaseTransport] | None = None,
           headers: dict[str, str] | None = None) -> httpx.AsyncClient:
    """The sources' client; a round passes the transport that records reachability and the person's
    Accept-Language (`situation.client_options`)."""
    return httpx.AsyncClient(timeout=httpx.Timeout(TIMEOUT_S, connect=CONNECT_S), headers={**HEADERS, **(headers or {})},
                             follow_redirects=True, transport=transport, mounts=mounts)


async def get_text(http: httpx.AsyncClient, url: str, **params) -> str:
    answer = await http.get(url, params=params or None)
    answer.raise_for_status()
    return answer.text


async def get_json(http: httpx.AsyncClient, url: str, **params):
    answer = await http.get(url, params=params or None)
    answer.raise_for_status()
    return answer.json()


async def feed_finds(answer: httpx.Response, *, site: str = "",
                     text: Callable[[dict], str] | None = None) -> list[Find]:
    """The finds in a fetched feed, parsed off the event loop: a large feed takes feedparser a second."""
    return await asyncio.to_thread(parse_feed, answer.content, str(answer.url), site=site,
                                   content_type=answer.headers.get("content-type", ""), text=text)


async def read_feed(http: httpx.AsyncClient, url: str, *, site: str = "",
                    text: Callable[[dict], str] | None = None, **params) -> list[Find]:
    """The finds of the feed at `url`, read through the sources' client."""
    answer = await http.get(url, params=params or None)
    answer.raise_for_status()
    return await feed_finds(answer, site=site, text=text)


def feed_source(key: str, name: str, about: str, group: str, url: str, *,
                site: str = "", default: str = "") -> Source:
    """A source that is one feed address."""
    async def fetch(http: httpx.AsyncClient) -> list[Find]:
        return (await read_feed(http, url, site=site or name))[:PER_SOURCE]

    return Source(key, name, about, group, fetch, default)
