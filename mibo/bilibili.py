"""A Bilibili link in a message: its title, uploader and description from the web view API, and the site's AI
summary of the video when it has one (WBI-signed). The reading of a message (ingestion.ContentIngestion) caches what
these return; third-party answers are untrusted."""
from __future__ import annotations

import hashlib
import logging
import time
from urllib.parse import urlencode

import httpx

logger = logging.getLogger("agent")

# The order WBI signing takes the two keys' characters in.
_WBI_MIXIN_KEY_ENC_TAB = (
    46, 47, 18, 2, 53, 8, 23, 32, 15, 50, 10, 31, 58, 3, 45, 35,
    27, 43, 5, 49, 33, 9, 42, 19, 29, 28, 14, 39, 12, 38, 41, 13,
    37, 48, 7, 16, 24, 55, 40, 61, 26, 17, 0, 1, 60, 51, 30, 4,
    22, 25, 54, 21, 56, 59, 6, 63, 57, 62, 11, 36, 20, 34, 44, 52,
)
HEADERS = {"User-Agent": "Mozilla/5.0"}


def cap_cache(cache: dict, cap: int = 200, drop: int = 50) -> None:
    """Past `cap` entries, the `drop` oldest go."""
    if len(cache) > cap:
        for k in list(cache)[:drop]:
            cache.pop(k, None)


def wbi_sign(params: dict, img_key: str, sub_key: str) -> dict:
    """`params` with WBI signing applied: wts and w_rid appended."""
    orig = img_key + sub_key
    mixin = "".join(orig[i] for i in _WBI_MIXIN_KEY_ENC_TAB if i < len(orig))[:32]
    signed = dict(sorted({**params, "wts": int(time.time())}.items()))
    signed = {k: "".join(c for c in str(v) if c not in "!'()*") for k, v in signed.items()}
    signed["w_rid"] = hashlib.md5((urlencode(signed) + mixin).encode()).hexdigest()
    return signed


def format_line(info: dict, title_fallback: str = "") -> str:
    """The `[bilibili-video] "title" — by <up>, ...` line fed to the model."""
    title = info.get("title") or title_fallback
    up = info.get("up", "")
    summary = (info.get("summary", "") or "").strip().replace("\n", " ")
    desc = (info.get("desc", "") or "").strip().replace("\n", " ")[:80]
    line = f"[bilibili-video] \"{title}\""
    if up:
        line += f" — by {up}"
    if summary:
        line += f", AI summary: {summary[:200]}"
    elif desc:
        line += f", description: {desc}"
    return line


def _summary_line(result: dict) -> str:
    """The AI summary and up to five outline titles of a conclusion/get `model_result`, in 300 characters."""
    line = (result.get("summary") or "").strip()
    titles = [t[:30] for t in ((sec.get("title") or "").strip() for sec in (result.get("outline") or [])[:5]) if t]
    if titles:
        line += (" | outline:" if line else "outline:") + " / ".join(titles)
    return line[:300]


async def view(bvid: str) -> tuple[dict, int, int]:
    """(title, uploader and description, the video's cid, the uploader's mid) from the web view API;
    ({}, 0, 0) on failure."""
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            r = await client.get("https://api.bilibili.com/x/web-interface/view",
                                 params={"bvid": bvid}, headers=HEADERS)
            r.raise_for_status()
            data = r.json()
            if data.get("code") == 0:
                d = data.get("data") or {}
                # "owner" is Bilibili's field for the uploader.
                owner = d.get("owner") or {}
                info = {"title": (d.get("title") or "")[:80], "up": (owner.get("name") or "")[:30],
                        "desc": (d.get("desc") or "")[:200]}
                return info, int(d.get("cid") or 0), int(owner.get("mid") or 0)
    except Exception as e:
        logger.debug("[Agent] Bili view API failed (%s): %s", bvid, e)
    return {}, 0, 0


async def wbi_keys() -> tuple[str, str]:
    """(img_key, sub_key) for WBI signing from the nav API; ('', '') on failure."""
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            r = await client.get("https://api.bilibili.com/x/web-interface/nav", headers=HEADERS)
            wbi_img = (r.json().get("data") or {}).get("wbi_img") or {}
            img_key = (wbi_img.get("img_url", "") or "").rsplit("/", 1)[-1].split(".")[0]
            sub_key = (wbi_img.get("sub_url", "") or "").rsplit("/", 1)[-1].split(".")[0]
            if img_key and sub_key:
                return img_key, sub_key
    except Exception as e:
        logger.debug("[Agent] WBI keys fetch failed: %s", e)
    return ("", "")


async def summary(bvid: str, cid: int, up_mid: int, img_key: str, sub_key: str) -> str:
    """Bilibili AI summary via view/conclusion/get, or ""."""
    params = wbi_sign({"bvid": bvid, "cid": cid, "up_mid": up_mid}, img_key, sub_key)
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            r = await client.get("https://api.bilibili.com/x/web-interface/view/conclusion/get", params=params,
                                 headers={**HEADERS, "Referer": f"https://www.bilibili.com/video/{bvid}"})
            r.raise_for_status()
            data = r.json()
            if data.get("code") != 0:
                logger.debug("[Agent] bili summary %s: code=%s msg=%s",
                             bvid, data.get("code"), data.get("message"))
                return ""
            result = (data.get("data") or {}).get("model_result") or {}
            if not result.get("result_type"):
                return ""
            line = _summary_line(result)
            if line:
                logger.info("[Agent] bili summary %s: %s", bvid, line[:80])
            return line
    except Exception as e:
        logger.debug("[Agent] bili summary failed (%s): %s", bvid, e)
    return ""
