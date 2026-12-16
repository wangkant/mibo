"""Public places on the Chinese-language internet: hot lists, rankings, feeds.

Every address here answers a visitor without a key, a sign-in or a cookie.
Places that refused a plain visitor when this was written (Weibo's hot search
sends one to a visitor check, Douyin answers empty, Qidian and SMZDM answer
with a script challenge, Bilibili's “Weekly Must-Reads” and its search with a risk-control
code) are not here, nor are those whose robots.txt turns programs away
(Hupu's boards).
"""
from __future__ import annotations

import contextlib
import html
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit, urlunsplit

import httpx

from mibo.feed.sources.base import PER_SOURCE, Source, get_json, get_text, local_to, read_feed, written_in
from mibo.web.feeds import Find, find, plain

# The places below date things in Beijing time.
_CST = timezone(timedelta(hours=8))


def _stamp(seconds: object) -> str:
    return datetime.fromtimestamp(int(seconds), _CST).isoformat() if seconds else ""


def _https(url: str) -> str:
    """Covers and pages that are written http:// or //, asked for over https."""
    url = (url or "").strip()
    if url.startswith("//"):
        return "https:" + url
    return "https://" + url[7:] if url.startswith("http://") else url


def _bare(url: str) -> str:
    """A link without its tracking query (utm_*, f=rss) or reply anchor, so a page keeps one address."""
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


def _feed(key: str, name: str, about: str, group: str, url: str, *, site: str,
          default: str = "", bare: bool = True, cut: str = "") -> Source:
    """A feed whose links are tidied: https, and no tracking query unless the query is the page (`bare=False`).
    `cut` is boilerplate the feed opens every summary with."""
    async def fetch(http: httpx.AsyncClient) -> list[Find]:
        found = (await read_feed(http, url, site=site))[:PER_SOURCE]
        for one in found:
            link = _https(one.item.url)
            one.item.url = _bare(link) if bare else link
            if cut:
                one.item.description = re.sub(cut, "", one.item.description).strip()
        return found

    return Source(key, name, about, group, fetch, default)


# ---------------------------------------------------------------- Bilibili

def _bili(video: dict) -> Find:
    desc = video.get("desc") or ""
    return find(f"https://www.bilibili.com/video/{video['bvid']}", video["title"], site="哔哩哔哩",
                text="" if desc.strip() == "-" else desc, author=(video.get("owner") or {}).get("name", ""),
                # Bilibili's image host cuts a cover to size when asked; the full one can pass half a megabyte.
                published=_stamp(video.get("pubdate")), picture=_https(video.get("pic", "")) + "@640w_360h_1c.jpg",
                length=video.get("duration") or None)


async def _bili_hot(http: httpx.AsyncClient, limit: int = PER_SOURCE) -> list[Find]:
    data = await get_json(http, "https://api.bilibili.com/x/web-interface/popular", ps=limit, pn=1)
    return [_bili(v) for v in data["data"]["list"]][:limit]


async def _bili_articles(http: httpx.AsyncClient) -> list[Find]:
    # The “Columns” ranking: Bilibili's written posts, one list whatever category is asked for.
    data = await get_json(http, "https://api.bilibili.com/x/article/rank/list", cid=1)
    if data.get("code") != 0:
        raise ValueError(f"Bilibili refused the ranking: {data.get('message')}")
    return [find(f"https://www.bilibili.com/read/cv{post['id']}", post["title"], site="哔哩哔哩专栏", kind="post",
                 text=post.get("summary", ""), author=(post.get("author") or {}).get("name", ""),
                 published=_stamp(post.get("publish_time")),
                 picture=_https(next(iter(post.get("image_urls") or []), "") or post.get("banner_url", "")))
            for post in data["data"]][:PER_SOURCE]


async def _acfun_rank(http: httpx.AsyncClient) -> list[Find]:
    data = await get_json(http, "https://www.acfun.cn/rest/pc-direct/rank/channel", channelId="", subChannelId="",
                          rankLimit=PER_SOURCE, rankPeriod="DAY")
    if data.get("result") != 0:
        raise ValueError(f"AcFun refused the ranking: {data.get('error_msg')}")
    return [find(f"https://www.acfun.cn/v/ac{video['contentId']}", video["contentTitle"], site="AcFun", kind="video",
                 text=video.get("contentDesc", ""), author=video.get("userName", ""),
                 published=_stamp(int(video.get("contributeTime") or 0) // 1000), picture=_https(video.get("coverUrl", "")),
                 length=int(video.get("durationMillis") or 0) // 1000 or None)
            for video in data["rankList"]][:PER_SOURCE]


async def _bili_precious(http: httpx.AsyncClient) -> list[Find]:
    data = await get_json(http, "https://api.bilibili.com/x/web-interface/popular/precious")
    return [_bili(v) for v in data["data"]["list"]][:PER_SOURCE]


def _bili_rank(rid: int):
    async def fetch(http: httpx.AsyncClient, limit: int = PER_SOURCE) -> list[Find]:
        data = await get_json(http, "https://api.bilibili.com/x/web-interface/ranking/v2", rid=rid, type="all")
        return [_bili(v) for v in data["data"]["list"]][:limit]
    return fetch


# Bilibili's current partition ids. The old ones (36, 188, ...) still answer, with lists frozen in early 2025.
_BILI_PARTITIONS = (
    ("tech", 1012, "Tech", "tech and gadget videos"),
    ("knowledge", 1010, "Knowledge", "science, history, finance and explainers"),
    ("game", 1008, "Games", "game videos and esports"),
    ("anime", 1005, "Anime", "animation, fan works and ACG culture"),
    ("music", 1003, "Music", "covers, originals and performances"),
    ("film", 1001, "Film & TV", "film and TV commentary and edits"),
    ("food", 1020, "Food", "cooking, tasting and food trips"),
    ("sports", 1018, "Sports", "sports, fitness and match highlights"),
    # Checked signed out on 2026-11-19 (1009, news, answers -400): interests the other zh sources barely bring.
    ("ai", 1011, "AI", "AI explainers and tools"),
    ("cars", 1013, "Cars", "cars, EVs and driving"),
    ("fitness", 1017, "Fitness", "workouts and training"),
    ("travel", 1022, "Travel", "travel vlogs and trips"),
    ("animals", 1024, "Animals", "pets, wildlife and animal videos"),
    ("parenting", 1025, "Parenting", "parenting, pregnancy and kids"),
    ("health", 1026, "Health", "health, sleep and mind"),
)


# ---------------------------------------------------------------- communities

async def _v2ex_hot(http: httpx.AsyncClient, limit: int = PER_SOURCE) -> list[Find]:
    topics = await get_json(http, "https://www.v2ex.com/api/topics/hot.json")
    return [find(t["url"], t["title"], site="V2EX", kind="post", text=t.get("content", ""),
                 author=t["member"]["username"], published=_stamp(t.get("created")))
            for t in topics][:limit]


async def _zhihu_hot(http: httpx.AsyncClient, limit: int = PER_SOURCE) -> list[Find]:
    # api.zhihu.com answers a visitor; www.zhihu.com's hot list asks for a sign-in.
    data = await get_json(http, "https://api.zhihu.com/topstory/hot-list", limit=limit)
    found = []
    for card in data["data"]:
        question = card["target"]
        thumbs = [c.get("thumbnail", "") for c in card.get("children") or [] if c.get("thumbnail")]
        # A bare thumbnail is the original upload; the _720w name is the same picture made smaller.
        picture = re.sub(r"\.(png|jpe?g)$", "_720w.jpg", thumbs[0]) if thumbs else ""
        found.append(find(f"https://www.zhihu.com/question/{question['id']}", question["title"], site="知乎",
                          kind="post", text=question.get("excerpt", ""), published=_stamp(question.get("created")),
                          picture=picture))
    return found[:limit]


_IMG_SRC = re.compile(r'<img[^>]+src="([^"]+)"')
_TIEBA = re.compile(r'<li class="topic-top-item"><img src="([^"]*)".*?<a href="([^"]+)"[^>]*class="topic-text">([^<]+)</a>'
                    r'.*?<p class="topic-top-item-desc">([^<]*)</p>', re.S)


async def _tieba_hot(http: httpx.AsyncClient, limit: int = PER_SOURCE) -> list[Find]:
    # Tieba's hot topics page: each topic with its line and picture, readable signed out.
    page = await get_text(http, "https://tieba.baidu.com/hottopic/browse/topicList", res_type=1)
    return [find(html.unescape(url), title, site="百度贴吧", kind="page", text=about, picture=html.unescape(cover))
            for cover, url, title, about in _TIEBA.findall(page)][:limit]


# ---------------------------------------------------------------- hot lists

async def _baidu_hot(http: httpx.AsyncClient, limit: int = PER_SOURCE) -> list[Find]:
    data = await get_json(http, "https://top.baidu.com/api/board", platform="pc", tab="realtime")
    card = data["data"]["cards"][0]
    return [find(entry["url"], entry["word"], site="百度热搜", kind="page", text=entry.get("desc", ""),
                 picture=entry.get("img", ""))
            for entry in card.get("topContent", []) + card["content"]][:limit]


async def _toutiao_hot(http: httpx.AsyncClient, limit: int = PER_SOURCE) -> list[Find]:
    data = await get_json(http, "https://www.toutiao.com/hot-event/hot-board/", origin="toutiao_pc")
    return [find(_bare(entry["Url"]), entry["Title"], site="今日头条", picture=(entry.get("Image") or {}).get("url", ""))
            for entry in data["data"]][:limit]


# ---------------------------------------------------------------- tech and science sites

async def _sspai(http: httpx.AsyncClient) -> list[Find]:
    # The site's own front-page list: the feed has no covers.
    data = await get_json(http, "https://sspai.com/api/v1/article/index/page/get", limit=PER_SOURCE, offset=0)
    # Banners are full-size photographs; the image host shrinks one when asked.
    return [find(f"https://sspai.com/post/{post['id']}", post["title"], site="少数派", text=post.get("summary", ""),
                 author=post["author"]["nickname"], published=_stamp(post.get("released_time")),
                 picture=f"https://cdnfile.sspai.com/{post['banner']}?imageMogr2/thumbnail/640x" if post.get("banner") else "")
            for post in data["data"]][:PER_SOURCE]


async def _huxiu(http: httpx.AsyncClient) -> list[Find]:
    # Huxiu's feed address no longer answers; this is the list its article page loads.
    answer = await http.post("https://api-article.huxiu.com/web/article/articleList",
                             data={"platform": "www", "pagesize": str(PER_SOURCE)})
    answer.raise_for_status()
    return [find(f"https://www.huxiu.com/article/{post['aid']}.html", post["title"], site="虎嗅",
                 text=post.get("summary", ""), author=(post.get("user_info") or {}).get("username", ""),
                 # pic_path is the cut-down cover; the original can be megabytes.
                 published=_stamp(post.get("dateline")), picture=post.get("pic_path", ""))
            for post in answer.json()["data"]["dataList"]][:PER_SOURCE]


async def _guokr(http: httpx.AsyncClient) -> list[Find]:
    posts = await get_json(http, "https://www.guokr.com/beta/proxy/science_api/articles",
                           retrieve_type="by_category", page=1)
    # No covers: Guokr's image host turns away requests from outside its own pages.
    return [find(f"https://www.guokr.com/article/{post['id']}/", post["title"], site="果壳",
                 text=post.get("summary", ""), author=(post.get("author") or {}).get("nickname", ""),
                 published=post.get("date_published", ""))
            for post in posts][:PER_SOURCE]


async def _jiqizhixin(http: httpx.AsyncClient) -> list[Find]:
    # The feed address now redirects to a page about data services; the article list is open.
    data = await get_json(http, "https://www.jiqizhixin.com/api/article_library/articles.json",
                          sort="time", page=1, per=PER_SOURCE)
    found = []
    for post in data["articles"]:
        when = post.get("publishedAt", "")
        with contextlib.suppress(ValueError):
            when = datetime.strptime(when, "%Y/%m/%d %H:%M").replace(tzinfo=_CST).isoformat()
        found.append(find(f"https://www.jiqizhixin.com/articles/{post['slug']}", post["title"], site="机器之心",
                          text=post.get("content", ""), author=post.get("author", ""), published=when,
                          picture=post.get("coverImageUrl", "")))
    return found[:PER_SOURCE]


# ---------------------------------------------------------------- news

async def _thepaper(http: httpx.AsyncClient) -> list[Find]:
    data = await get_json(http, "https://cache.thepaper.cn/contentapi/wwwIndex/rightSidebar")
    found = []
    for news in data["data"]["hotNews"]:
        picture = news.get("pic", "")
        found.append(find(f"https://www.thepaper.cn/newsDetail_forward_{news['contId']}", news["name"],
                          site="澎湃新闻", author=(news.get("nodeInfo") or {}).get("name", ""),
                          published=_stamp((news.get("pubTimeLong") or 0) // 1000),
                          # Lead stories carry a generic banner instead of their own picture.
                          picture="" if "/client/" in picture else picture))
    return found[:PER_SOURCE]


_XINHUA = re.compile(r"""<a href=['"](https://www\.news\.cn/[\w/]+/(\d{4})(\d{2})(\d{2})/[0-9a-f]{32}/c\.html)['"]"""
                     r"""[^>]*>([^<]{6,})</a>""")


async def _xinhua(http: httpx.AsyncClient) -> list[Find]:
    # The old feed addresses stopped in 2022; the front page lists today's stories in order.
    page = await get_text(http, "https://www.news.cn/")
    found, seen = [], set()
    for url, year, month, day, title in _XINHUA.findall(page):
        if url not in seen:
            seen.add(url)
            found.append(find(url, title, site="新华网", published=f"{year}-{month}-{day}"))
    return found[:PER_SOURCE]


# ---------------------------------------------------------------- books

_BOOK = re.compile(r'<h2 class="clearfix">\s*<a class="fleft" href="([^"]+)">([^<]+)</a>'
                   r'.*?<p class="subject-abstract color-gray">(.*?)</p>(?:.*?<span class="font-small fleft">([\d.]+)</span>)?',
                   re.S)


async def _douban_new_books(http: httpx.AsyncClient) -> list[Find]:
    page = await get_text(http, "https://book.douban.com/latest")
    found = []
    for block in page.split('<li class="media clearfix">')[1:]:
        book = _BOOK.search(block)
        if not book:
            continue
        url, title, facts, score = book.groups()
        cover = _IMG_SRC.search(block)
        found.append(find(url, title, site="豆瓣读书", text=plain(facts) + (f" · ★ {score}" if score else ""),
                          # The list shows the small cover; the same picture comes larger under /m/.
                          picture=cover.group(1).replace("/subject/s/", "/subject/m/") if cover else ""))
    return found[:PER_SOURCE]


_JJWXC_AUTHOR = re.compile(r'<a title="([^"]*)"\s+href="oneauthor\.php\?authorid=\d+"')
_JJWXC_BOOK = re.compile(r'<a title="([^"]*)"[^>]*?href="onebook\.php\?novelid=(\d+)"\s+rel="([^"]*)"', re.S)


async def _jjwxc(http: httpx.AsyncClient) -> list[Find]:
    # orderstr 5 is the monthly list; the all-time one (7) barely moves.
    answer = await http.get("https://www.jjwxc.net/topten.php", params={"orderstr": 5})
    answer.raise_for_status()
    page = answer.content.decode("gb18030", "replace")
    found = []
    for row in page.split('<tr bgcolor="#eefaee" onMouseOver')[1:]:
        book, author = _JJWXC_BOOK.search(row), _JJWXC_AUTHOR.search(row)
        if book:
            found.append(find(f"https://www.jjwxc.net/onebook.php?novelid={book.group(2)}", book.group(1),
                              site="晋江文学城", text=book.group(3).replace("<br>", " "),
                              author=author.group(1) if author else ""))
    return found[:PER_SOURCE]


# Chinese places that tech.py, world.py and culture.py already list (IT Home, ifanr, QbitAI,
# OSChina, InfoQ, cnBeta, Solidot, Juejin, Ruan Yifeng, BBC/New York Times/RFI Chinese, Douban Now Showing and film and book reviews, GCORES, Yystv)
# are left to them so a person does not see one place twice.
SOURCES: list[Source] = [
    # video
    Source("bili-hot", "Bilibili Popular", "what is popular on Bilibili right now",
           "video", _bili_hot, default="zh"),
    Source("bili-rank", "Bilibili Ranking", "Bilibili's all-site top videos of the last days",
           "video", _bili_rank(0)),
    *[Source(f"bili-rank-{slug}", f"Bilibili Ranking: {name}", f"top {about} on Bilibili",
             "video", _bili_rank(rid), default="zh" if slug == "knowledge" else "")
      for slug, rid, name, about in _BILI_PARTITIONS],
    Source("bili-precious", "Bilibili Must-Watch", "the classics Bilibili says every newcomer should see",
           "video", _bili_precious),
    Source("acfun-rank", "AcFun Daily Ranking", "AcFun's most watched videos today: anime, games and fun",
           "video", _acfun_rank),
    # communities
    Source("bili-articles", "Bilibili Articles", "Bilibili's most read written posts",
           "community", _bili_articles),
    Source("tieba-hot", "Tieba Hot Topics", "the topics Baidu Tieba is talking about: games, shows and life",
           "community", _tieba_hot),
    Source("zhihu-hot", "Zhihu Hot", "the questions everyone on Zhihu is answering",
           "community", _zhihu_hot, default="zh"),
    Source("v2ex-hot", "V2EX Hot", "today's most-discussed V2EX topics",
           "community", _v2ex_hot),
    _feed("v2ex-tech", "V2EX Tech", "new topics in V2EX's tech tab",
          "community", "https://www.v2ex.com/feed/tab/tech.xml", site="V2EX 技术"),
    _feed("v2ex-creative", "V2EX Creative", "things people made and share on V2EX",
          "community", "https://www.v2ex.com/feed/tab/creative.xml", site="V2EX 创意"),
    _feed("v2ex-play", "V2EX Fun", "games, gadgets and fun on V2EX",
          "community", "https://www.v2ex.com/feed/tab/play.xml", site="V2EX 好玩"),
    _feed("v2ex-jobs", "V2EX Jobs", "job posts on V2EX",
          "community", "https://www.v2ex.com/feed/tab/jobs.xml", site="V2EX 酷工作"),
    # hot lists
    Source("baidu-hot", "Baidu Hot Searches", "what China is searching for now",
           "news", _baidu_hot, default="zh"),
    Source("toutiao-hot", "Toutiao Hot", "Toutiao's trending news events",
           "news", _toutiao_hot),
    # news
    Source("thepaper-hot", "The Paper", "The Paper's most-read stories",
           "news", _thepaper, default="zh"),
    Source("xinhua-home", "Xinhua", "the stories on Xinhua's front page",
           "news", _xinhua),
    # China News Service's channel feeds: written news on the subjects the hot lists leave thin.
    _feed("chinanews-culture", "China News: Culture", "culture, history, heritage, books and the arts",
          "culture", "https://www.chinanews.com.cn/rss/culture.xml", site="中新网·文化"),
    _feed("chinanews-life", "China News: Living", "everyday life: food, travel, health and shopping",
          "news", "https://www.chinanews.com.cn/rss/life.xml", site="中新网·生活"),
    _feed("chinanews-sports", "China News: Sports", "football, basketball, the Olympics and fitness",
          "news", "https://www.chinanews.com.cn/rss/sports.xml", site="中新网·体育"),
    _feed("chinanews-finance", "China News: Finance", "the economy, markets, companies and money",
          "news", "https://www.chinanews.com.cn/rss/finance.xml", site="中新网·财经"),
    _feed("chinanews-edu", "China News: Education", "schools, universities, exams and parenting",
          "news", "https://www.chinanews.com.cn/rss/edu.xml", site="中新网·教育"),
    _feed("chinanews-photo", "China News: Photos", "the day in pictures: places, scenery and events",
          "news", "https://www.chinanews.com.cn/rss/photo.xml", site="中新网·图片"),
    _feed("initium", "Initium Media", "long-form reporting from Initium (some paywalled)",
          "news", "https://theinitium.com/rss/", site="端传媒"),
    _feed("ft-chinese", "FT Chinese", "Financial Times stories in Chinese",
          "news", "https://www.ftchinese.com/rss/news", site="FT中文网"),
    # tech
    Source("sspai", "SSPAI", "apps, tools and better digital living",
           "tech", _sspai, default="zh"),
    _feed("36kr", "36Kr", "startups, funding and the business of tech",
          "tech", "https://www.36kr.com/feed", site="36氪"),
    Source("huxiu", "Huxiu", "commentary on business and technology",
           "tech", _huxiu),
    Source("jiqizhixin", "Synced", "AI research and industry news",
           "tech", _jiqizhixin),
    _feed("leiphone", "Leiphone", "AI, chips and the industry around them",
          "tech", "https://www.leiphone.com/feed", site="雷峰网"),
    _feed("tmtpost", "TMTPost", "business and markets in tech",
          "tech", "https://www.tmtpost.com/rss.xml", site="钛媒体"),
    _feed("appinn", "Appinn", "small, useful software and how to use it",
          "tech", "https://www.appinn.com/feed/", site="小众软件"),
    _feed("cnblogs", "Cnblogs", "posts from the cnblogs front page",
          "tech", "https://feed.cnblogs.com/blog/sitehome/rss", site="博客园"),
    _feed("codingnow", "Cloud Wind's Blog", "a game engine programmer's notes",
          "tech", "https://blog.codingnow.com/atom.xml", site="云风的 BLOG"),
    _feed("zhangxinxu", "Zhang Xinxu's Blog", "front-end CSS and JS in depth",
          "tech", "https://www.zhangxinxu.com/wordpress/feed/", cut=r"^by zhangxinxu from \S+ 本文可全文转载.*?商用请联系授权。", site="张鑫旭的博客"),
    # science
    Source("guokr", "Guokr", "popular science, explained with care",
           "science", _guokr, default="zh"),
    # culture
    Source("douban-new-books", "Douban: New Books", "new books worth a look",
           "culture", _douban_new_books),
    Source("jjwxc-rank", "Jinjiang Monthly Ranking", "Jinjiang's top novels this month",
           "culture", _jjwxc),
]

SOURCES = written_in("zh", SOURCES)
# Mainland platforms and press; Zaobao is Singapore's paper, Initium began in Hong Kong, FT Chinese is global.
SOURCES = local_to("CN", SOURCES, {s.key for s in SOURCES} - {"initium", "ft-chinese"})
SOURCES = local_to("HK", SOURCES, {"initium"})
