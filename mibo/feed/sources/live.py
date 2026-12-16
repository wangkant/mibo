"""Hot lists and rankings whose own page the catalogue reads through the site's public API (china.py, tech.py).

The model decides when a list is wanted and which page holds it, as Claude's web fetch tool and ChatGPT search leave
the fetch to the model. When read_page is given one of these pages (engine/search.py), the list comes from that API, in the
list's own order, instead of from the page; every other address is read as any page.
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from functools import partial
from typing import Any

from mibo.feed.sources import china, tech
from mibo.feed.sources.base import client

logger = logging.getLogger("mibo.sources")

# Rows handed over, and the time the API may take.
ROWS = 30
API_S = 6.0


@dataclass(frozen=True)
class Live:
    name: str
    page: str                                # the list's own page
    fetch: Callable[[Any], Awaitable[list]]  # the source's reader of it


LISTS = (
    Live("Zhihu hot list", "https://www.zhihu.com/hot", partial(china._zhihu_hot, limit=ROWS)),
    Live("Bilibili ranking", "https://www.bilibili.com/v/popular/rank/all", partial(china._bili_rank(0), limit=ROWS)),
    Live("Bilibili popular", "https://www.bilibili.com/v/popular/all", partial(china._bili_hot, limit=ROWS)),
    Live("Tieba hot topics", "https://tieba.baidu.com/hottopic/browse/topicList",
         partial(china._tieba_hot, limit=ROWS)),
    Live("Baidu hot search", "https://top.baidu.com/board?tab=realtime", partial(china._baidu_hot, limit=ROWS)),
    Live("Toutiao hot list", "https://www.toutiao.com/", partial(china._toutiao_hot, limit=ROWS)),
    Live("V2EX hot", "https://www.v2ex.com/?tab=hot", partial(china._v2ex_hot, limit=ROWS)),
    Live("Juejin hot list", "https://juejin.cn/hot/articles", partial(tech._juejin, limit=ROWS)),
    Live("Hacker News", "https://news.ycombinator.com/", partial(tech._hn_top, limit=ROWS)),
    Live("Hugging Face trending models", "https://huggingface.co/models?sort=trending", tech._hf_models),
    Live("Product Hunt", "https://www.producthunt.com/", next(s.fetch for s in tech.SOURCES if s.key == "ph-today")),
    Live("Lobsters", "https://lobste.rs/", tech._lobsters),
)


async def read(url: str) -> str | None:
    """The list whose own page `url` is (a trailing "/" aside) as numbered lines under its name, read now from its
    API; None for any other address, or when the API gave nothing in time."""
    live = next((one for one in LISTS if url.rstrip("/") == one.page.rstrip("/")), None)
    if live is None:
        return None
    try:
        async with client() as http:
            found = await asyncio.wait_for(live.fetch(http), API_S)
    except Exception as exc:
        logger.info("[Agent] live list %s not read: %s", live.name, type(exc).__name__)
        return None
    lines = []
    for n, one in enumerate(found[:ROWS], 1):
        about = " ".join(one.item.description.split())[:80]
        lines.append(f"{n}. {one.item.title}" + (f" — {about}" if about else ""))
    return f"{live.name} ({live.page}), read just now, in its order:\n" + "\n".join(lines) if lines else None
