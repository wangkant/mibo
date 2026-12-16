"""World news and general reading: newspapers, magazines, Wikipedia's daily pages,
space agencies, sport and the open social networks' trending lists.

Most of these are feeds the publishers offer; the rest are public JSON a
visitor's browser reads, or a section page read the same way.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx

from mibo.feed.sources.base import PER_SOURCE, Source, get_json, local_to, read_feed, written_in
from mibo.web.feeds import Find, find, plain

# Query parameters that only tell the publisher where a click came from; dropped
# so the same story from two places is one item in the library.
_TRACKING = ("utm_", "at_", "maca")


def _clean(url: str) -> str:
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not k.startswith(_TRACKING)]
    return urlunsplit(parts._replace(query=urlencode(query)))


def _feed(key: str, name: str, about: str, group: str, url: str, *, site: str = "",
          default: str = "", link: Callable[[str], str] = _clean) -> Source:
    """A source that is one feed address, its links cleaned of tracking."""
    async def fetch(http: httpx.AsyncClient) -> list[Find]:
        found = (await read_feed(http, url, site=site or name))[:PER_SOURCE]
        for one in found:
            one.item.url = link(one.item.url)
            # NPR's feed sometimes names an image its page script never filled in.
            if one.picture.endswith("/undefined"):
                one.picture = ""
        return found

    return Source(key, name, about, group, fetch, default)


def _headline(text: str, limit: int = 100) -> str:
    """A post's first line, as its title."""
    line = next((part for part in text.splitlines() if part.strip()), "").strip()
    return line if len(line) <= limit else line[:limit].rsplit(" ", 1)[0] + "…"


# --- Wikipedia's daily feed: one request gives the featured article, the most
# read, on this day and in the news; each is its own source.

async def _wiki_day(http: httpx.AsyncClient, lang: str) -> dict:
    day = datetime.now(timezone.utc).strftime("%Y/%m/%d")
    # The client's Accept-Language picks the script variant of extracts and titles (MediaWiki LanguageConverter,
    # https://www.mediawiki.org/wiki/Writing_systems/Syntax).
    answer = await http.get(f"https://{lang}.wikipedia.org/api/rest_v1/feed/featured/{day}")
    answer.raise_for_status()
    return answer.json()


def _variant(http: httpx.AsyncClient) -> str:
    """The first Chinese variant the reader's Accept-Language names ("zh-tw"), or "" when it names none."""
    tags = (tag.split(";")[0].strip().lower() for tag in http.headers.get("Accept-Language", "").split(","))
    return next((tag for tag in tags if tag.startswith("zh-")), "")


def _wiki_page(page: dict, lang: str, *, title: str = "", text: str = "", variant: str = "") -> Find:
    url = page["content_urls"]["desktop"]["page"]
    # A variant path shows the page in that script; /wiki/ is converted by the reader's Accept-Language.
    if lang == "zh" and variant:
        url = url.replace("/wiki/", f"/{variant}/", 1)
    picture = (page.get("thumbnail") or {}).get("source", "")
    return find(url, title or page.get("displaytitle") or page["normalizedtitle"], site="Wikipedia",
                text=text or page.get("extract", ""), picture=picture)


def _wiki_featured(lang: str):
    async def fetch(http: httpx.AsyncClient) -> list[Find]:
        day = await _wiki_day(http, lang)
        return [_wiki_page(day["tfa"], lang, variant=_variant(http))] if "tfa" in day else []
    return fetch


def _wiki_mostread(lang: str):
    async def fetch(http: httpx.AsyncClient) -> list[Find]:
        articles = (await _wiki_day(http, lang))["mostread"]["articles"]
        return [_wiki_page(page, lang, variant=_variant(http))
                for page in sorted(articles, key=lambda a: a["rank"])[:PER_SOURCE]]
    return fetch


def _year_page(title: str, year: int) -> bool:
    """A year's own article ("1991", "AD 79", "44 BC"), which says nothing about the event: its title's digits
    are the year's, with at most 3 more characters [own choice]."""
    digits = str(abs(year))
    return re.sub(r"\D", "", title) == digits and len(title) <= len(digits) + 3


def _wiki_onthisday(lang: str):
    async def fetch(http: httpx.AsyncClient) -> list[Find]:
        found: list[Find] = []
        seen: set[str] = set()
        for event in (await _wiki_day(http, lang))["onthisday"]:
            pages = [p for p in event["pages"] if not _year_page(p["normalizedtitle"], event["year"])] or event["pages"]
            if not pages or pages[0]["normalizedtitle"] in seen:
                continue
            seen.add(pages[0]["normalizedtitle"])
            found.append(_wiki_page(pages[0], lang, title=f"{event['year']}: {event['text']}", variant=_variant(http)))
        return found[:PER_SOURCE]
    return fetch


_BOLD_LINK = re.compile(r"""<b[^>]*>\s*<a[^>]+href=["']\./([^"'#]+)""")


async def _wiki_news(http: httpx.AsyncClient) -> list[Find]:
    found: list[Find] = []
    for story in (await _wiki_day(http, "en"))["news"]:
        # The bold link in a story is the article it is about.
        bold = _BOLD_LINK.search(story["story"])
        pages = [p for p in story["links"] if bold and p["title"] == bold.group(1)] or story["links"]
        found.append(_wiki_page(pages[0], "en", title=plain(story["story"]), text=pages[0].get("extract", "")))
    return found[:PER_SOURCE]


# --- The open social networks.

async def _mastodon_links(http: httpx.AsyncClient) -> list[Find]:
    links = await get_json(http, "https://mastodon.social/api/v1/trends/links", limit=PER_SOURCE)
    return [find(_clean(link["url"]), link["title"], site=link.get("provider_name", ""),
                 text=link.get("description", ""), author=link.get("author_name", ""),
                 published=link.get("published_at") or "", picture=link.get("image") or "")
            for link in links if link.get("title")][:PER_SOURCE]


async def _mastodon_posts(http: httpx.AsyncClient) -> list[Find]:
    found: list[Find] = []
    for status in await get_json(http, "https://mastodon.social/api/v1/trends/statuses", limit=PER_SOURCE * 2):
        # The first paragraph is the title; a post made only of pictures has none and is passed over.
        paragraphs = [plain(part) for part in re.split(r"</p>|<br\s*/?>", status["content"])]
        first = next((part for part in paragraphs if part), "")
        if not first:
            continue
        account = status["account"]
        images = [m for m in status.get("media_attachments", []) if m.get("type") == "image"]
        picture = images[0]["preview_url"] if images else ((status.get("card") or {}).get("image") or "")
        found.append(find(status["url"] or status["uri"], _headline(first), site="Mastodon", kind="post",
                          text=plain(status["content"]), author=account.get("display_name") or account["acct"],
                          published=status["created_at"], picture=picture))
    return found[:PER_SOURCE]


def _bluesky_picture(embed: dict) -> str:
    embed = embed.get("media", embed)          # a quote with media keeps the media one level down
    if embed.get("images"):
        return embed["images"][0].get("thumb", "")
    if embed.get("external"):
        return embed["external"].get("thumb", "")
    return embed.get("thumbnail", "")


async def _bluesky_hot(http: httpx.AsyncClient) -> list[Find]:
    feed = await get_json(http, "https://public.api.bsky.app/xrpc/app.bsky.feed.getFeed",
                          feed="at://did:plc:z72i7hdynmk6r22z27h6tvur/app.bsky.feed.generator/whats-hot",
                          limit=PER_SOURCE * 2)
    found: list[Find] = []
    for entry in feed["feed"]:
        post = entry["post"]
        text = post["record"].get("text", "")
        if not text.strip():
            continue
        author = post["author"]
        url = f"https://bsky.app/profile/{author['handle']}/post/{post['uri'].rsplit('/', 1)[-1]}"
        found.append(find(url, _headline(text), site="Bluesky", kind="post", text=text,
                          author=author.get("displayName") or author["handle"],
                          published=post["record"].get("createdAt", ""),
                          picture=_bluesky_picture(post.get("embed") or {})))
    return found[:PER_SOURCE]


# --- Pages and APIs that are not feeds.

def _alt(entry: dict) -> str:
    # The feed's summary is the comic itself; its title attribute is the joke's second half.
    match = re.search(r'title="([^"]*)"', entry.get("summary", ""))
    return match.group(1) if match else ""


async def _xkcd(http: httpx.AsyncClient) -> list[Find]:
    return (await read_feed(http, "https://xkcd.com/atom.xml", site="xkcd", text=_alt))[:PER_SOURCE]


_PARAGRAPH = re.compile(r"<p[^>]*>(.*?)</p>", re.S)


def _story(entry: dict) -> str:
    # NASA's feed carries the whole page, menus and blurbs first; the longest paragraph is the story's own.
    page = next((part.value for part in entry.get("content", [])), "")
    return max((plain(p, 2000) for p in _PARAGRAPH.findall(page)), key=len, default="")


async def _nasa(http: httpx.AsyncClient) -> list[Find]:
    return (await read_feed(http, "https://www.nasa.gov/feed/", site="NASA", text=_story))[:PER_SOURCE]


async def _espn(http: httpx.AsyncClient) -> list[Find]:
    news = await get_json(http, "https://now.core.api.espn.com/v1/sports/news", limit=PER_SOURCE * 2)
    found: list[Find] = []
    for story in news["headlines"]:
        web = (story.get("links") or {}).get("web", {}).get("href", "")
        if not web.startswith("https://") or story["type"] not in ("Story", "HeadlineNews"):
            continue
        images = story.get("images") or []
        found.append(find(web, story["headline"], site="ESPN", text=story.get("description", ""),
                          author=story.get("byline") or "", published=story.get("published", ""),
                          picture=images[0]["url"] if images else ""))
    return found[:PER_SOURCE]


def _bbc_simplified(url: str) -> str:
    # The Chinese feed links each story's traditional page; the same story has a simplified one.
    return re.sub(r"/trad$", "/simp", _clean(url))


SOURCES: list[Source] = [
    # News in English.
    _feed("bbc-world", "BBC News: World",
          "World news from the BBC", "news",
          "https://feeds.bbci.co.uk/news/world/rss.xml", site="BBC", default="en"),
    _feed("guardian-world", "The Guardian: World",
          "World news from The Guardian", "news",
          "https://www.theguardian.com/world/rss", site="The Guardian"),
    _feed("npr-news", "NPR News",
          "Top stories from America's public radio", "news",
          "https://feeds.npr.org/1001/rss.xml", site="NPR", default="en"),
    _feed("nyt-home", "The New York Times",
          "The front page of The New York Times", "news",
          "https://rss.nytimes.com/services/xml/rss/nyt/HomePage.xml"),
    _feed("aljazeera-news", "Al Jazeera",
          "News from Al Jazeera English, strong on the Middle East and Global South", "news",
          "https://www.aljazeera.com/xml/rss/all.xml"),
    _feed("economist-latest", "The Economist",
          "The latest from The Economist", "news",
          "https://www.economist.com/latest/rss.xml"),
    _feed("dw-en", "DW News",
          "Deutsche Welle in English: Germany, Europe and the world", "news",
          "https://rss.dw.com/xml/rss-en-all", site="DW"),
    _feed("france24-en", "France 24",
          "France 24 in English: news from a French view", "news",
          "https://www.france24.com/en/rss"),
    _feed("skynews-world", "Sky News: World",
          "World stories from Sky News", "news",
          "https://feeds.skynews.com/feeds/rss/world.xml", site="Sky News"),
    _feed("abc-au-news", "ABC News Australia",
          "Just in from the Australian Broadcasting Corporation", "news",
          "https://www.abc.net.au/news/feed/51120/rss.xml", site="ABC News"),
    _feed("scmp-news", "South China Morning Post",
          "Hong Kong, China and Asia from the SCMP, in English", "news",
          "https://www.scmp.com/rss/91/feed", site="SCMP"),
    _feed("un-news-en", "UN News",
          "Global news from the United Nations", "news",
          "https://news.un.org/feed/subscribe/en/news/all/rss.xml", site="UN News"),
    _feed("propublica", "ProPublica",
          "Investigative journalism in the public interest", "news",
          "https://www.propublica.org/feeds/propublica/main"),
    _feed("conversation-global", "The Conversation",
          "News explained by academics and researchers", "news",
          "https://theconversation.com/global/articles.atom"),
    _feed("pew-research", "Pew Research Center",
          "Survey findings on politics, religion, technology and society",
          "news", "https://www.pewresearch.org/feed/", site="Pew Research"),
    Source("wiki-en-news", "Wikipedia: In the news",
           "The stories on English Wikipedia's front page", "news", _wiki_news),

    # News in Chinese and Japanese.
    _feed("bbc-zh", "BBC News Chinese",
          "BBC's Chinese service", "news",
          "https://feeds.bbci.co.uk/zhongwen/simp/rss.xml", site="BBC 中文", link=_bbc_simplified),
    _feed("nyt-cn", "The New York Times Chinese",
          "The New York Times in Chinese", "news",
          "https://cn.nytimes.com/rss/", site="纽约时报中文网"),
    _feed("dw-zh", "DW Chinese",
          "Deutsche Welle's Chinese service", "news",
          "https://rss.dw.com/xml/rss-chi-all", site="德国之声"),
    _feed("rfi-zh", "RFI Chinese",
          "Radio France Internationale in Chinese", "news",
          "https://www.rfi.fr/cn/rss", site="法广"),
    _feed("un-news-zh", "UN News Chinese",
          "The United Nations' news in Chinese", "news",
          "https://news.un.org/feed/subscribe/zh/news/all/rss.xml", site="联合国新闻"),
    _feed("nhk-news", "NHK News (Japanese)",
          "Japan's public broadcaster, in Japanese", "news",
          "https://www.nhk.or.jp/rss/news/cat0.xml", site="NHK"),

    # Sport.
    Source("espn-top", "ESPN", "Top sports headlines from ESPN", "news", _espn),
    _feed("bbc-sport", "BBC Sport",
          "Football, cricket, tennis and more from the BBC", "news",
          "https://feeds.bbci.co.uk/sport/rss.xml", site="BBC Sport"),

    # Magazines and long reads.
    _feed("atlantic", "The Atlantic",
          "Essays and reporting from The Atlantic", "culture",
          "https://www.theatlantic.com/feed/all/"),
    _feed("newyorker", "The New Yorker",
          "Reporting, criticism and fiction from The New Yorker", "culture",
          "https://www.newyorker.com/feed/everything"),
    _feed("vox", "Vox",
          "Explainers on politics, policy and culture", "news",
          "https://www.vox.com/rss/index.xml"),
    _feed("guardian-longread", "The Guardian: The Long Read",
          "The Guardian's weekly in-depth stories", "culture",
          "https://www.theguardian.com/news/series/the-long-read/rss", site="The Guardian"),
    _feed("longreads", "Longreads",
          "Long-form stories, picked and published", "culture",
          "https://longreads.com/feed/"),
    _feed("aeon", "Aeon",
          "Essays and short films on ideas, science and culture", "culture",
          "https://aeon.co/feed.rss"),
    _feed("marginalian", "The Marginalian",
          "Maria Popova on books, art and how to live", "culture",
          "https://www.themarginalian.org/feed/"),
    _feed("kottke", "Kottke.org",
          "Jason Kottke's links to the best of the web", "culture",
          "https://feeds.kottke.org/main", site="kottke.org"),
    _feed("atlas-obscura", "Atlas Obscura",
          "The world's hidden wonders and curious places", "culture",
          "https://www.atlasobscura.com/feeds/latest", default="en"),
    _feed("smithsonian", "Smithsonian Magazine",
          "History, science, art and travel", "culture",
          "https://www.smithsonianmag.com/rss/latest_articles/", site="Smithsonian"),
    _feed("publicdomainreview", "The Public Domain Review",
          "Essays on curious art and books from the public domain", "culture",
          "https://publicdomainreview.org/rss.xml"),
    _feed("pudding", "The Pudding",
          "Visual essays that explain culture with data", "culture",
          "https://pudding.cool/feed/index.xml"),
    Source("xkcd", "xkcd",
           "Randall Munroe's comic about romance, sarcasm, math and language",
           "culture", _xkcd, "en"),

    # Science, data and space.
    _feed("nautilus", "Nautilus",
          "Science told through stories", "science",
          "https://nautil.us/feed/"),
    _feed("owid", "Our World in Data",
          "Research and charts on the world's largest problems", "science",
          "https://ourworldindata.org/atom.xml"),
    _feed("flowingdata", "FlowingData",
          "Data visualisation and statistics, by Nathan Yau", "science",
          "https://flowingdata.com/feed/"),
    Source("nasa", "NASA",
           "NASA news and the Astronomy Picture of the Day", "science", _nasa, "en"),
    _feed("esa-top", "ESA",
          "Top news from the European Space Agency", "science",
          "https://www.esa.int/rssfeed/TopNews"),

    # Wikipedia's daily pages.
    Source("wiki-en-featured", "Wikipedia: Today's featured article",
           "The article English Wikipedia features today", "culture",
           _wiki_featured("en")),
    Source("wiki-en-mostread", "Wikipedia: Most read",
           "What people read most on English Wikipedia yesterday", "culture",
           _wiki_mostread("en")),
    Source("wiki-en-onthisday", "Wikipedia: On this day",
           "What happened on this date in history", "culture",
           _wiki_onthisday("en")),
    Source("wiki-zh-featured", "Chinese Wikipedia: Featured article",
           "The article Chinese Wikipedia features today", "culture",
           _wiki_featured("zh")),
    Source("wiki-zh-mostread", "Chinese Wikipedia: Most read",
           "What people read most on Chinese Wikipedia yesterday", "culture",
           _wiki_mostread("zh")),
    Source("wiki-zh-onthisday", "Chinese Wikipedia: On this day",
           "This date in history, from Chinese Wikipedia", "culture",
           _wiki_onthisday("zh")),

    # The open social networks.
    Source("mastodon-links", "Mastodon: Trending links",
           "The news stories most shared on mastodon.social", "community",
           _mastodon_links),
    Source("mastodon-posts", "Mastodon: Trending posts",
           "The posts most boosted on mastodon.social", "community",
           _mastodon_posts),
    Source("bluesky-hot", "Bluesky: What's Hot",
           "The posts rising fastest across Bluesky", "community", _bluesky_hot, "en"),
]

SOURCES = written_in("ja", written_in("zh", SOURCES, {"bbc-zh", "nyt-cn", "dw-zh", "rfi-zh", "un-news-zh",
                                                    "wiki-zh-featured", "wiki-zh-mostread", "wiki-zh-onthisday"}),
                   {"nhk-news"})
# National press local to one place; world services in any language stay global.
SOURCES = local_to("US", SOURCES, {"npr-news", "propublica", "espn-top"})
SOURCES = local_to("JP", local_to("HK", local_to("AU", SOURCES, {"abc-au-news"}),
                                           {"scmp-news"}), {"nhk-news"})
