"""Douyin and TikTok: every form their links take is one video's address with its player, the person's words for
them name them, a video page gives its own facts, a feed's cards are kept as videos, and their walls are told
apart: by the page's structure where it shows one, by the page judge (a stand-in here) where only its words say.
The pages are trimmed copies of what a signed-out visitor's headless browser drew (samples/shortvideo)."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from mibo.safety import crossing
from mibo.web import installed_browser as web
from mibo.web import pagejudge, platforms, players, sites
from mibo.web import read as reading
from mibo.web.pagefacts import facts_from
from mibo.web.read import reader
from mibo.web.tabs import PlaywrightTab

SAMPLES = Path(__file__).parent / "samples" / "shortvideo"
DY, TT = "7680171480428890495", "7681450201478892807"
DY_VIDEO, DY_PLAYER = f"https://www.douyin.com/video/{DY}", f"https://open.douyin.com/player/video?vid={DY}&autoplay=0"
TT_VIDEO, TT_PLAYER = f"https://www.tiktok.com/@homosapienstv/video/{TT}", f"https://www.tiktok.com/player/v1/{TT}"

try:
    import playwright  # noqa: F401
    DRIVER = True
except ImportError:
    DRIVER = False
needs_browser = pytest.mark.skipif(not DRIVER or web.find_browser() is None,
                                   reason="needs Playwright and an installed Chromium-family browser")


@pytest.mark.parametrize(("link", "one", "player"), [
    (DY_VIDEO, DY_VIDEO, DY_PLAYER),
    (f"https://www.douyin.com/video/{DY}?previous_page=app_code_link", DY_VIDEO, DY_PLAYER),
    (f"https://www.douyin.com/?modal_id={DY}", DY_VIDEO, DY_PLAYER),
    (f"https://www.douyin.com/jingxuan?modal_id={DY}", DY_VIDEO, DY_PLAYER),
    (f"https://www.douyin.com/user/MS4wLjABAAAA?from_tab_name=main&modal_id={DY}", DY_VIDEO, DY_PLAYER),
    (f"https://www.douyin.com/note/{DY}", f"https://www.douyin.com/note/{DY}", ""),
    (f"https://www.iesdouyin.com/share/video/{DY}/?region=CN&mid=1", DY_VIDEO, DY_PLAYER),
    (f"https://www.iesdouyin.com/share/note/{DY}/", f"https://www.douyin.com/note/{DY}", ""),
    (f"https://m.douyin.com/share/video/{DY}", DY_VIDEO, DY_PLAYER),
    (TT_VIDEO, TT_VIDEO, TT_PLAYER),
    (f"{TT_VIDEO}?is_from_webapp=1&sender_device=pc", TT_VIDEO, TT_PLAYER),
    (f"https://m.tiktok.com/@homosapienstv/video/{TT}", TT_VIDEO, TT_PLAYER),
    (f"https://www.tiktok.com/@a.b_c/photo/{TT}", f"https://www.tiktok.com/@a.b_c/photo/{TT}", ""),
    (f"https://m.tiktok.com/v/{TT}.html", f"https://www.tiktok.com/@/video/{TT}", TT_PLAYER),
    (f"https://www.tiktok.com/embed/v2/{TT}", f"https://www.tiktok.com/@/video/{TT}", TT_PLAYER),
])
def test_every_form_of_a_link_is_one_address_with_its_player(link, one, player):
    key = "douyin.com" if "douyin" in link else "tiktok.com"
    assert players.canonical(link) == one and players.player_for(link) == player
    assert platforms.of_url(link) == sites.key_of(link) == key
    assert players.allowed(player) == player


@pytest.mark.parametrize("link", ["https://v.douyin.com/iRNBho6u/", "https://vm.tiktok.com/ZMh3abcde/",
                                  "https://vt.tiktok.com/ZSabcdefg/", "https://www.tiktok.com/t/ZTabcdefg/"])
def test_a_short_link_is_the_platform_and_read_where_it_redirects(link):
    # Its id is the redirect's, never guessed: no address of its own and no player until a read follows it.
    assert players.canonical(link) == players.player_for(link) == ""
    assert platforms.of_url(link) == sites.key_of(link) in ("douyin.com", "tiktok.com")


@pytest.mark.parametrize("link", [f"https://douyin.com.evil.example/video/{DY}", f"https://www.notdouyin.com/video/{DY}",
                                  f"https://notiktok.com/@a/video/{TT}", f"https://tiktok.com.evil.example/@a/video/{TT}",
                                  f"https://www.douyin.example/video/{DY}"])
def test_a_look_alike_host_is_neither(link):
    assert players.canonical(link) == players.player_for(link) == platforms.of_url(link) == ""
    assert not crossing.named(sites.key_of(link) or "x.example", "在抖音上点个赞 tiktok", site=True)


@pytest.mark.parametrize(("site", "said"), [
    ("douyin.com", "去抖音找点好玩的"), ("douyin.com", "open douyin"), ("douyin.com", "Douyin 上那个视频点个赞"),
    ("douyin.com", "抖音网页版登录一下"), ("www.iesdouyin.com", "抖音"), ("tiktok.com", "TikTok 上关注她"),
    ("tiktok.com", "tiktok"), ("tiktok.com", "用国际版抖音搜一下"), ("www.tiktok.com", "TIKTOK")])
def test_the_persons_words_name_the_platform(site, said):
    assert crossing.named(site, said, site=True)


def test_the_other_platform_is_not_named():
    assert not crossing.named("tiktok.com", "去抖音找点好玩的", site=True)
    assert not crossing.named("douyin.com", "TikTok 上关注她", site=True)


def _sample(name: str) -> dict:
    return json.loads((SAMPLES / name).read_text(encoding="utf-8"))


def test_a_douyin_video_page_gives_its_caption_author_cover_and_player():
    page = _sample("douyin-video.json")
    facts = facts_from(page["data"], page["url"])
    # The document's title without "- Douyin"; the author from its breadcrumb; the cover from its Lark preview meta.
    assert facts["title"] == "韩国🇰🇷便利店🏪沉浸式体验 #便利店 #冰杯 #韩国美食 #便利店美食 #马克定食"
    assert (facts["author"], facts["site"], facts["kind"], facts["embed"]) == ("Jonice111", "Douyin", "video", DY_PLAYER)
    assert facts["picture"].startswith("https://p3-pc-sign.douyinpic.com/image-cut-tos-priv/77e7dc43b9e6419fefea339fba619ee4")
    # Opened as a modal over “Featured”, the same video and player.
    over = facts_from(page["data"], f"https://www.douyin.com/jingxuan?modal_id={DY}")
    assert (over["embed"], over["author"]) == (DY_PLAYER, "Jonice111")


def test_a_tiktok_video_page_gives_its_caption_not_its_byline():
    page = _sample("tiktok-video.json")
    facts = facts_from(page["data"], page["url"])
    # og:title is "homosapiens on TikTok": who posted it; the caption is the description.
    assert facts["title"].startswith("¿Por qué las gallinas comen piedras a veces?")
    assert (facts["author"], facts["site"], facts["kind"], facts["embed"]) == ("homosapiens", "TikTok", "video", TT_PLAYER)


@pytest.fixture(scope="module")
def saved():
    """`saved(name)`: a saved page as reader.js reads it, and `saved.read(name, judge)`: the page read through read.read; each in a fresh page of one headless browser with
    every request refused. One browser for the file: closing it after a page that names pictures takes fifteen
    seconds now and then."""
    from playwright.async_api import async_playwright
    loop = asyncio.new_event_loop()
    driver = loop.run_until_complete(async_playwright().start())
    browser = loop.run_until_complete(driver.chromium.launch(executable_path=str(web.find_browser()), headless=True))

    async def opened(name: str, then):
        page = await browser.new_page(viewport={"width": 1280, "height": 900})
        try:
            await page.route("**/*", lambda route: route.abort())
            await page.set_content((SAMPLES / name).read_text(encoding="utf-8"))
            return await then(page)
        finally:
            await page.close()

    def look(name: str) -> dict:
        return loop.run_until_complete(opened(name, lambda page: page.evaluate(reader(), {})))

    def read(name: str, judge=None) -> reading.Page:
        return loop.run_until_complete(opened(name, lambda page: reading.read(
            PlaywrightTab(page), "https://saved.example/", here=True, judge=judge)))

    look.read = read
    yield look
    loop.run_until_complete(browser.close())
    loop.run_until_complete(driver.stop())
    loop.close()


def _judge(asks: str):
    """The person's model answering `asks` for every page, and the pages it was asked about."""
    asked = []

    async def ask(system, messages):
        asked.append(messages[-1]["content"])
        return json.dumps({"asks": asks, "say": "What the page needs."})
    ask.asked = asked
    return ask


@needs_browser
def test_a_douyin_feed_is_read_as_a_list_of_its_videos_with_no_model(saved):
    data = saved("douyin-jingxuan.html")
    assert data["kind"] == "list" and not data["wall"]["kind"] and not data["wall"].get("suspect")
    assert DY_VIDEO in {players.canonical(row["link"]) for row in data["rows"]}
    # The card linked as a modal over “Featured” names its video's address.
    assert "https://www.douyin.com/video/7688942545711222025" in {players.canonical(row["link"]) for row in data["rows"]}


@needs_browser
def test_douyins_sign_in_box_is_a_sign_in_layer_by_its_phone_field(saved):
    wall = saved("douyin-search-signin.html")["wall"]
    # A fixed box holding a phone field: a sign-in, the person's. The code it texts to that number is no check.
    assert wall["kind"] == "sign_in_overlay" and not wall.get("suspect")


@needs_browser
def test_douyins_check_said_in_words_alone_is_the_page_judges_to_tell(saved, monkeypatch):
    monkeypatch.setattr(pagejudge, "_kept", type(pagejudge._kept)())
    monkeypatch.setattr(reading, "POLL_S", 0.01)
    wall = saved("douyin-check.html")["wall"]
    # No widget and no frame: the script calls it no check, and hands its words on.
    assert wall["kind"] == "empty" and wall["suspect"] and "请完成下列验证后继续" in wall["words"]
    # A read with the person's model has it judged; a read without one keeps what the structure showed.
    judge = _judge("check")
    page = saved.read("douyin-check.html", judge)
    assert (page.wall, page.evidence) == ("verification", reading.JUDGED) and len(judge.asked) == 1
    assert "请完成下列验证后继续" in judge.asked[0] and "验证码中间页" in judge.asked[0]
    assert saved.read("douyin-check.html").wall == "empty"


@needs_browser
def test_tiktoks_login_box_is_a_dialog_reported_and_the_page_judge_says_what_it_asks(saved, monkeypatch):
    monkeypatch.setattr(reading, "POLL_S", 0.01)
    found = saved("tiktok-login-box.html")["wall"]
    # A modal dialog of links, no field in it: no wall by structure, its words reported.
    assert found["kind"] == "" and found["prompt"].startswith("Skip Log in to TikTok") and found["suspect"]
    for asks, wall in (("account", "sign_in"), ("box", ""), ("readable", "")):
        monkeypatch.setattr(pagejudge, "_kept", type(pagejudge._kept)())
        judge = _judge(asks)
        assert saved.read("tiktok-login-box.html", judge).wall == wall, asks
        assert "Log in to TikTok" in judge.asked[0] and "a sign-in box lies over the page" in judge.asked[0]
    assert saved.read("tiktok-login-box.html").wall == ""
