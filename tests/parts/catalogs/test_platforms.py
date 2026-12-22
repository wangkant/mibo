"""The platforms the app knows (mibo/web/platforms.py): one key per platform shared with the sites' seeds and the
sign-in hints, every source of the catalogue on a known platform, a platform read without signing in only where a
source or a seeded hot list reads it, and each named as its reader writes it."""
from __future__ import annotations

import json

from mibo.feed.sources import catalog
from mibo.home import PACKAGE_DIR
from mibo.store import situation
from mibo.web import platforms

WEB = PACKAGE_DIR / "web"
SEEDS = json.loads((WEB / "seeds.json").read_text(encoding="utf-8"))["hosts"]
HINTS = json.loads((WEB / "signin_sites.json").read_text(encoding="utf-8"))["sites"]


def test_a_platform_is_named_by_its_registrable_host_as_the_seeds_and_the_sign_in_hints_name_it():
    for key, platform in platforms.PLATFORMS.items():
        assert platform.key == key and situation.site_of(f"https://www.{key}/") == key, key
        assert platform.reach in (platforms.OPEN, platforms.SIGNIN), key
    hinted = {row["site"] for row in HINTS if not row.get("mail")}
    assert {"douyin.com", "xiaohongshu.com", "bilibili.com", "tiktok.com", "x.com"} <= hinted & set(platforms.PLATFORMS)
    assert {"douyin.com", "kuaishou.com", "weibo.com", "instagram.com"} <= SEEDS.keys() & set(platforms.PLATFORMS)


def test_every_source_is_on_a_known_platform_and_an_open_platform_is_read_without_signing_in():
    sources = catalog.all_sources([])
    carried = {source.platform for source in sources.values() if source.platform}
    assert [key for key in carried if not platforms.known(key)] == []
    assert sources["bili-hot"].platform == "bilibili.com" and sources["youtube-science"].platform == "youtube.com"
    assert sources["tieba-hot"].platform == "baidu.com" and sources["bbc-world"].platform == ""
    listed = {key for key, seed in SEEDS.items() if seed.get("hot")}
    assert [p.key for p in platforms.PLATFORMS.values() if p.reach == platforms.OPEN
            and p.key not in carried | listed] == []


def test_a_platform_is_named_for_the_reader_and_found_by_an_address():
    assert platforms.PLATFORMS["bilibili.com"].name("zh-TW") == "嗶哩嗶哩"
    assert platforms.PLATFORMS["bilibili.com"].name("de") == "Bilibili"
    assert platforms.of_url("https://v.qq.com/x/cover/abc.html") == "qq.com" and platforms.of_url("https://evil.example/") == ""
