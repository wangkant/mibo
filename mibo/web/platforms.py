"""The mainstream platforms the app knows (video, live, social, communities, reading and listening; not mail, shopping,
banks or search), each named by its registrable host as seeds.json and signin_sites.json key it. `reach` is "open"
when a visitor can read its lists and "signin" when only a signed-in person can; a chosen "signin" platform's feed is
read only after the person signed in and agreed on the page's notice.
"""
from __future__ import annotations

from typing import NamedTuple

from mibo.store import situation


class Platform(NamedTuple):
    key: str
    zh: str
    en: str
    reach: str
    # The Traditional Chinese name, where it is written otherwise.
    hant: str = ""

    def name(self, lang: str) -> str:
        """The brand as written for a reader of `lang`: in Chinese for Chinese, in Latin script otherwise."""
        if lang in ("zh-TW", "zh-Hant", "zh-HK"):
            return self.hant or self.zh
        return self.zh if str(lang).startswith("zh") else self.en


OPEN, SIGNIN = "open", "signin"

PLATFORMS = {p.key: p for p in (
    Platform("youtube.com", "YouTube", "YouTube", OPEN),
    Platform("tiktok.com", "TikTok", "TikTok", SIGNIN),
    Platform("instagram.com", "Instagram", "Instagram", SIGNIN),
    Platform("facebook.com", "Facebook", "Facebook", SIGNIN),
    Platform("x.com", "X", "X", SIGNIN),
    Platform("reddit.com", "Reddit", "Reddit", SIGNIN),
    Platform("pinterest.com", "Pinterest", "Pinterest", SIGNIN),
    Platform("linkedin.com", "领英", "LinkedIn", SIGNIN, "領英"),
    Platform("snapchat.com", "Snapchat", "Snapchat", SIGNIN),
    Platform("threads.com", "Threads", "Threads", SIGNIN),
    Platform("spotify.com", "Spotify", "Spotify", SIGNIN),
    Platform("quora.com", "Quora", "Quora", SIGNIN),
    Platform("twitch.tv", "Twitch", "Twitch", OPEN),
    Platform("wikipedia.org", "维基百科", "Wikipedia", OPEN, "維基百科"),
    Platform("github.com", "GitHub", "GitHub", OPEN),
    Platform("stackoverflow.com", "Stack Overflow", "Stack Overflow", OPEN),
    Platform("medium.com", "Medium", "Medium", OPEN),
    Platform("tumblr.com", "Tumblr", "Tumblr", OPEN),
    Platform("steampowered.com", "Steam", "Steam", OPEN),
    Platform("ted.com", "TED", "TED", OPEN),
    Platform("ycombinator.com", "Hacker News", "Hacker News", OPEN),
    Platform("producthunt.com", "Product Hunt", "Product Hunt", OPEN),
    Platform("huggingface.co", "Hugging Face", "Hugging Face", OPEN),
    Platform("dev.to", "DEV", "DEV", OPEN),
    Platform("bsky.app", "Bluesky", "Bluesky", OPEN),
    Platform("mastodon.social", "Mastodon", "Mastodon", OPEN),
    Platform("itch.io", "itch.io", "itch.io", OPEN),
    Platform("anilist.co", "AniList", "AniList", OPEN),
    Platform("apple.com", "Apple Music · Apple Podcasts", "Apple Music · Apple Podcasts", OPEN),
    Platform("webtoons.com", "WEBTOON", "WEBTOON", OPEN),
    Platform("goodreads.com", "Goodreads", "Goodreads", OPEN),
    Platform("myanimelist.net", "MyAnimeList", "MyAnimeList", OPEN),
    Platform("lemmy.world", "Lemmy", "Lemmy", OPEN),
    Platform("odysee.com", "Odysee", "Odysee", OPEN),
    Platform("sepiasearch.org", "PeerTube", "PeerTube", OPEN),
    # Chinese, mainland.
    Platform("douyin.com", "抖音", "Douyin", SIGNIN),
    Platform("bilibili.com", "哔哩哔哩", "Bilibili", OPEN, "嗶哩嗶哩"),
    Platform("kuaishou.com", "快手", "Kuaishou", SIGNIN),
    Platform("weibo.com", "微博", "Weibo", SIGNIN),
    Platform("xiaohongshu.com", "小红书", "Xiaohongshu", SIGNIN, "小紅書"),
    Platform("qq.com", "腾讯视频", "Tencent Video", OPEN, "騰訊視頻"),
    Platform("iqiyi.com", "爱奇艺", "iQIYI", OPEN, "愛奇藝"),
    Platform("youku.com", "优酷", "Youku", OPEN, "優酷"),
    Platform("zhihu.com", "知乎", "Zhihu", OPEN),
    Platform("toutiao.com", "今日头条", "Toutiao", OPEN, "今日頭條"),
    Platform("baidu.com", "百度贴吧", "Baidu Tieba", OPEN, "百度貼吧"),
    Platform("163.com", "网易云音乐", "NetEase Cloud Music", OPEN, "網易雲音樂"),
    Platform("mgtv.com", "芒果 TV", "Mango TV", OPEN),
    Platform("cctv.com", "央视网", "CCTV", OPEN, "央視網"),
    Platform("douban.com", "豆瓣", "Douban", OPEN),
    Platform("douyu.com", "斗鱼", "Douyu", OPEN, "鬥魚"),
    Platform("acfun.cn", "AcFun", "AcFun", OPEN),
    Platform("okjike.com", "即刻", "Jike", SIGNIN),
    Platform("pearvideo.com", "梨视频", "Pear Video", OPEN, "梨視頻"),
    Platform("juejin.cn", "稀土掘金", "Juejin", OPEN),
    Platform("csdn.net", "CSDN", "CSDN", OPEN),
    Platform("v2ex.com", "V2EX", "V2EX", OPEN),
    Platform("jjwxc.net", "晋江文学城", "Jinjiang Literature City", OPEN, "晉江文學城"),
    Platform("bgm.tv", "Bangumi 番组计划", "Bangumi", OPEN, "Bangumi 番組計劃"),
    # Chinese, Taiwan.
    Platform("ptt.cc", "PTT", "PTT", OPEN),
    Platform("gamer.com.tw", "巴哈姆特", "Bahamut", OPEN),
    # Japanese.
    Platform("nicovideo.jp", "Niconico", "Niconico", OPEN),
    Platform("hatena.ne.jp", "Hatena", "Hatena", OPEN),
    Platform("qiita.com", "Qiita", "Qiita", OPEN),
    Platform("zenn.dev", "Zenn", "Zenn", OPEN),
    # Korean: CHZZK is Naver's, on chzzk.naver.com.
    Platform("naver.com", "CHZZK", "CHZZK", OPEN),
    Platform("sooplive.co.kr", "SOOP", "SOOP", OPEN),
    # Russian, French, German, Spanish.
    Platform("rutube.ru", "Rutube", "Rutube", OPEN),
    Platform("habr.com", "Habr", "Habr", OPEN),
    Platform("france.tv", "France.tv", "France.tv", OPEN),
    Platform("ardmediathek.de", "ARD Mediathek", "ARD Mediathek", OPEN),
    Platform("rtve.es", "RTVE Play", "RTVE Play", OPEN),
    Platform("meneame.net", "Menéame", "Menéame", OPEN),
)}

# The platform of each catalogue source from before `Source.platform`, by the start of its key.
PREFIXES = {
    "bili-": "bilibili.com", "bilibili-": "bilibili.com", "acfun-": "acfun.cn", "youtube-": "youtube.com",
    "zhihu-": "zhihu.com", "tieba-": "baidu.com", "douban-": "douban.com", "v2ex-": "v2ex.com",
    "toutiao-": "toutiao.com", "netease-": "163.com", "juejin-": "juejin.cn", "jjwxc-": "jjwxc.net",
    "bangumi-": "bgm.tv", "hn-": "ycombinator.com", "so-": "stackoverflow.com", "ph-": "producthunt.com",
    "hf-": "huggingface.co", "devto-": "dev.to", "mastodon-": "mastodon.social", "bluesky-": "bsky.app",
    "medium-": "medium.com", "steam-": "steampowered.com", "itch-": "itch.io", "anilist-": "anilist.co",
    "wiki-": "wikipedia.org", "hatena-": "hatena.ne.jp", "qiita-": "qiita.com", "zenn": "zenn.dev",
    "gnn-": "gamer.com.tw", "habr": "habr.com", "meneame": "meneame.net",
}


def known(key: str) -> bool:
    return key in PLATFORMS


def of_source(key: str) -> str:
    """The platform a catalogue source's key names by PREFIXES, or ""."""
    return next((platform for prefix, platform in PREFIXES.items() if key.startswith(prefix)), "")


def of_url(url: str) -> str:
    """The platform an address is on, or ""."""
    key = situation.site_of(url)
    return key if key in PLATFORMS else ""
