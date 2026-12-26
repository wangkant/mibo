"""Pictures from the web that may be used in someone's work, each with its author and licence: from Openverse
(api.openverse.org, pictures under open licences from Flickr, museums, Wikimedia Commons and others) and, when that does
not answer or has none, Wikimedia Commons itself. Neither needs a key; only the words looked for are sent."""
from __future__ import annotations

import asyncio
import base64
import html
import io
import re
from typing import Any

import httpx
from PIL import Image, ImageOps, UnidentifiedImageError

from mibo.store.media import OUTSIDE_FORMATS
from mibo.web import ingestion
from mibo.web.sites import TOKEN

FETCH_S = 25
MOST_BYTES = 20_000_000
# The longest side kept: a full slide at twice its size on a screen [own choice].
SIDE = 2400
_COMMONS = {"action": "query", "generator": "search", "gsrnamespace": 6, "prop": "imageinfo", "iiprop": "url|extmetadata",
            "iiurlwidth": 1920, "iiextmetadatafilter": "LicenseShortName|LicenseUrl|Artist", "format": "json", "formatversion": 2}


async def _openverse(client: httpx.AsyncClient, query: str, count: int) -> list[dict]:
    answer = await client.get("https://api.openverse.org/v1/images/", params={
        "q": query, "page_size": count, "license_type": "commercial,modification"})
    answer.raise_for_status()
    return [{"title": r["title"], "url": _sized(r["url"]), "page": r["foreign_landing_url"], "by": r["creator"] or "",
             "licence": ("" if r["license"] in ("cc0", "pdm") else "CC ") + f"{r['license'].upper()} {r['license_version'] or ''}".strip(),
             "terms": r["license_url"]} for r in answer.json()["results"]]


def _sized(url: str) -> str:
    """A picture of Wikimedia's at a slide's width in place of the whole one, which may be hundreds of megapixels."""
    found = re.fullmatch(r"https://upload\.wikimedia\.org/wikipedia/commons/\w/\w\w/([^/?]+)", url)
    return f"https://commons.wikimedia.org/wiki/Special:FilePath/{found[1]}?width=1920" if found else url


async def _commons(client: httpx.AsyncClient, query: str, count: int) -> list[dict]:
    answer = await client.get("https://commons.wikimedia.org/w/api.php", params={
        **_COMMONS, "gsrsearch": f"{query} filetype:bitmap filew:>1000", "gsrlimit": count})
    answer.raise_for_status()
    rows = []
    for page in sorted((answer.json().get("query") or {}).get("pages") or [], key=lambda one: one["index"]):
        info = page["imageinfo"][0]
        said = {key: html.unescape(re.sub(r"<[^>]+>", "", str(value["value"]))).strip()
                for key, value in info["extmetadata"].items()}
        rows.append({"title": page["title"].removeprefix("File:"), "url": info.get("thumburl") or info["url"],
                     "page": info["descriptionurl"], "by": said.get("Artist", ""), "licence": said.get("LicenseShortName", ""),
                     "terms": said.get("LicenseUrl", "")})
    return [row for row in rows if row["licence"]]


async def _public(request: httpx.Request) -> None:
    """No address a listing gives, or one it leads to, is of this computer or its own network."""
    if request.url.scheme != "https" or ingestion.internal_host(request.url.host):
        raise httpx.UnsupportedProtocol(f"not a public address: {request.url.host}")


async def _picture(client: httpx.AsyncClient, row: dict) -> dict | None:
    """The row with the picture's own bytes, upright and no larger than SIDE; None when it does not come."""
    content = b""
    try:
        async with client.stream("GET", row["url"]) as answer:
            answer.raise_for_status()
            async for part in answer.aiter_bytes():
                content += part
                if len(content) > MOST_BYTES:
                    return None
    except httpx.HTTPError:
        return None

    def kept() -> dict[str, Any] | None:
        try:
            with Image.open(io.BytesIO(content), formats=OUTSIDE_FORMATS) as opened:
                upright = ImageOps.exif_transpose(opened)
                upright.thumbnail((SIDE, SIDE))
                clear = upright.mode in ("RGBA", "LA", "PA") or "transparency" in upright.info
                out = io.BytesIO()
                upright.convert("RGBA" if clear else "RGB").save(out, "PNG" if clear else "JPEG", quality=90)
                return {**row, "data": out.getvalue(), "ending": ".png" if clear else ".jpg", "size": upright.size}
        except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
            return None
    return await asyncio.to_thread(kept)


def sheet(rows: list[dict]) -> str:
    """The pictures side by side, four to a row, as one JPEG in base64."""
    wide, high = 380, 285
    page = Image.new("RGB", (4 * wide, -(-len(rows) // 4) * high), "white")
    for n, row in enumerate(rows):
        with Image.open(io.BytesIO(row["data"])) as one:
            small = one.convert("RGB")
        small.thumbnail((wide - 10, high - 10))
        page.paste(small, (n % 4 * wide, n // 4 * high))
    out = io.BytesIO()
    page.save(out, "JPEG", quality=80)
    return base64.b64encode(out.getvalue()).decode("ascii")


async def found(query: str, count: int) -> list[dict]:
    """Up to `count` pictures: {"title", "page", "by", "licence", "terms", "data", "ending", "size"}. ConnectionError when
    neither place answers."""
    answered = False
    async with httpx.AsyncClient(timeout=FETCH_S, headers={"User-Agent": TOKEN}, follow_redirects=True,
                                 event_hooks={"request": [_public]}) as client:
        for place in (_openverse, _commons):
            try:
                rows = await place(client, query, count)
            except (httpx.HTTPError, ValueError):
                continue
            answered = True
            came = [one for one in await asyncio.gather(*(_picture(client, row) for row in rows)) if one]
            if came:
                return came
    if not answered:
        raise ConnectionError
    return []
