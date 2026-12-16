"""Technology, programming, AI and science: the places people who build things read."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx

from mibo.feed.sources.base import PER_SOURCE, Source, get_json, local_to, read_feed, written_in
from mibo.web.feeds import Find, find, plain

# A post that opens with its own <style> block reads as CSS once the tags are gone.
_CSS = re.compile(r"^(?:/\*|[.#]?[A-Za-z][\w-]*(?:[.#:\[][^{}\s]*)?(?:\s+[.#]?[A-Za-z][^{}\s]*)*\s*\{)")
# Upgraded to https: these sites serve it, their feeds still say http.
_PLAIN_HTTP = ("http://bair.berkeley.edu/", "http://www.ruanyifeng.com/")


def _tidy(found: list[Find], *, bare: bool, cut: str, covers: bool) -> list[Find]:
    """Tracking parameters off links (the whole query when `bare`), `cut` out of
    each summary."""
    for each in found:
        item = each.item
        if item.url.startswith(_PLAIN_HTTP):
            item.url = "https://" + item.url[len("http://"):]
        parts = urlsplit(item.url)
        if bare or "utm_" in parts.query:
            kept = [] if bare else [(k, v) for k, v in parse_qsl(parts.query) if not k.startswith("utm_")]
            item.url = urlunsplit(parts._replace(query=urlencode(kept)))
        if _CSS.match(item.description):
            item.description = ""
        if cut:
            item.description = re.sub(cut, "", item.description).strip()
        if not covers:
            each.picture = ""
    return found


def _feed(key: str, name: str, about: str, url: str, *, group: str = "tech",
          default: str = "", bare: bool = False, cut: str = "", covers: bool = True) -> Source:
    """A source that is one feed. `bare` drops a query the feed appends to every link;
    `cut` is boilerplate the feed puts in every summary; `covers` is False where the
    first image is a site icon."""
    async def fetch(http: httpx.AsyncClient) -> list[Find]:
        found = _newest(await read_feed(http, url, site=name))[:PER_SOURCE]
        return _tidy(found, bare=bare, cut=cut, covers=covers)

    return Source(key, name, about, group, fetch, default)


def _newest(found: list[Find]) -> list[Find]:
    """Newest first, for the few feeds (Product Hunt) that mix old entries in;
    left as the feed has them when a date will not read."""
    try:
        when = [datetime.fromisoformat(f.item.published) for f in found]
    except ValueError:
        return found
    return [f for _, f in sorted(zip(when, found), key=lambda pair: pair[0], reverse=True)]


def _iso(seconds: int) -> str:
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat()


# Hacker News

async def _hn_top(http: httpx.AsyncClient, limit: int = PER_SOURCE) -> list[Find]:
    # The official list gives the front page's order; one search gives every story on it.
    ranks = await get_json(http, "https://hacker-news.firebaseio.com/v0/topstories.json")
    found = await get_json(http, "https://hn.algolia.com/api/v1/search", tags="front_page", hitsPerPage=60)
    place = {story_id: n for n, story_id in enumerate(ranks)}
    hits = sorted(found["hits"], key=lambda hit: place.get(int(hit["objectID"]), len(place)))
    return [_hn(hit) for hit in hits[:limit]]


async def _hn_show(http: httpx.AsyncClient) -> list[Find]:
    found = await get_json(http, "https://hn.algolia.com/api/v1/search_by_date", tags="show_hn",
                           numericFilters="points>20", hitsPerPage=PER_SOURCE)
    return [_hn(hit) for hit in found["hits"]]


def _hn(hit: dict) -> Find:
    thread = f"https://news.ycombinator.com/item?id={hit['objectID']}"
    talk = f"{hit.get('points') or 0} points · {hit.get('num_comments') or 0} comments"
    text = plain(hit.get("story_text"))
    return find(hit.get("url") or thread, hit["title"], site="Hacker News", kind="article" if hit.get("url") else "post",
                text=f"{text} ({talk})" if text else talk, author=hit.get("author") or "",
                published=hit.get("created_at") or "")


# Programming communities

async def _lobsters(http: httpx.AsyncClient) -> list[Find]:
    stories = await get_json(http, "https://lobste.rs/hottest.json")
    found = []
    for story in stories[:PER_SOURCE]:
        tags = " ".join(f"#{tag}" for tag in story.get("tags") or [])
        found.append(find(story.get("url") or story["comments_url"], story["title"], site="Lobsters",
                          kind="article" if story.get("url") else "post",
                          text=story.get("description_plain") or tags, author=str(story.get("submitter_user") or ""),
                          published=story.get("created_at") or ""))
    return found


async def _devto(http: httpx.AsyncClient) -> list[Find]:
    articles = await get_json(http, "https://dev.to/api/articles", top=1, per_page=PER_SOURCE)
    return [find(a["url"], a["title"], site="DEV", text=a.get("description") or "",
                 author=(a.get("user") or {}).get("name") or "", published=a.get("published_at") or "",
                 picture=a.get("cover_image") or a.get("social_image") or "")
            for a in articles]


async def _stackoverflow(http: httpx.AsyncClient) -> list[Find]:
    # "week" ranks by this week's votes and answers; "hot" is mostly fresh, unanswered posts.
    found = await get_json(http, "https://api.stackexchange.com/2.3/questions", order="desc", sort="week",
                           site="stackoverflow", pagesize=PER_SOURCE, filter="withbody")
    return [find(q["link"], q["title"], site="Stack Overflow", kind="post", text=q.get("body") or "",
                 author=(q.get("owner") or {}).get("display_name") or "", published=_iso(q["creation_date"]))
            for q in found["items"]]


async def _juejin(http: httpx.AsyncClient, limit: int = PER_SOURCE) -> list[Find]:
    found = await get_json(http, "https://api.juejin.cn/content_api/v1/content/article_rank",
                           category_id=1, type="hot")
    picks = []
    for entry in found["data"][:limit]:
        content, counter = entry["content"], entry.get("content_counter") or {}
        picks.append(find(f"https://juejin.cn/post/{content['content_id']}", content["title"], site="掘金",
                          text=content.get("brief") or f"{counter.get('view', 0)} views · {counter.get('like', 0)} likes",
                          author=(entry.get("author") or {}).get("name") or ""))
    return picks


# Hugging Face

async def _hf_papers(http: httpx.AsyncClient) -> list[Find]:
    papers = await get_json(http, "https://huggingface.co/api/daily_papers", limit=50)
    papers.sort(key=lambda entry: -(entry.get("paper") or {}).get("upvotes", 0))
    found = []
    for entry in papers[:PER_SOURCE]:
        paper = entry["paper"]
        names = [a.get("name", "") for a in paper.get("authors") or []]
        author = ", ".join(names[:3]) + (" et al." if len(names) > 3 else "")
        found.append(find(f"https://huggingface.co/papers/{paper['id']}", paper["title"], site="Hugging Face",
                          text=paper.get("summary") or "", author=author, published=paper.get("publishedAt") or "",
                          picture=entry.get("thumbnail") or ""))
    return found


async def _hf_models(http: httpx.AsyncClient) -> list[Find]:
    models = await get_json(http, "https://huggingface.co/api/models", sort="trendingScore", limit=PER_SOURCE)
    found = []
    for model in models:
        ident = model["id"]
        line = " · ".join(bit for bit in (model.get("pipeline_tag") or "", f"{model.get('likes', 0):,} likes",
                                          f"{model.get('downloads', 0):,} downloads") if bit)
        found.append(find(f"https://huggingface.co/{ident}", ident, site="Hugging Face", kind="page", text=line,
                          author=ident.split("/")[0], published=model.get("createdAt") or "",
                          picture=f"https://cdn-thumbnails.huggingface.co/social-thumbnails/models/{ident}.png"))
    return found


async def _hf_spaces(http: httpx.AsyncClient) -> list[Find]:
    # The card holds a Space's own title and one-line description.
    spaces = await get_json(http, "https://huggingface.co/api/spaces", sort="trendingScore", limit=PER_SOURCE,
                            **{"expand[]": ["cardData", "likes", "createdAt", "author"]})
    found = []
    for space in spaces:
        ident, card = space["id"], space.get("cardData") or {}
        found.append(find(f"https://huggingface.co/spaces/{ident}", card.get("title") or ident, site="Hugging Face",
                          kind="page", text=card.get("short_description") or f"{space.get('likes', 0):,} likes",
                          author=space.get("author") or ident.split("/")[0], published=space.get("createdAt") or "",
                          picture=f"https://cdn-thumbnails.huggingface.co/social-thumbnails/spaces/{ident}.png"))
    return found


# Preprints

_ANNOUNCE = re.compile(r"^arXiv:\S+\s+Announce Type:\s*(\S+)\s+Abstract:\s*")


def _arxiv(subject: str, name: str, about: str) -> Source:
    """Today's new papers in one arXiv subject, from its daily listing. The listing
    is empty on days arXiv does not announce (weekends), so a round then brings nothing."""
    url = f"https://rss.arxiv.org/rss/{subject}"

    async def fetch(http: httpx.AsyncClient) -> list[Find]:
        found = await read_feed(http, url, site="arXiv")
        fresh = []
        for each in found:
            announce = _ANNOUNCE.match(each.item.description)
            # Cross-lists and new versions repeat papers already seen in other subjects or days.
            if announce and announce.group(1) != "new":
                continue
            each.item.description = each.item.description[announce.end():] if announce else each.item.description
            fresh.append(each)
        return fresh[:PER_SOURCE]

    return Source(f"arxiv-{subject.lower().replace('.', '-')}", name, about, "science", fetch)


def _biorxiv(subject: str, name: str, about: str) -> Source:
    """The newest bioRxiv preprints in one subject, from its open API."""
    async def fetch(http: httpx.AsyncClient) -> list[Find]:
        today = datetime.now(timezone.utc).date()
        span = f"https://api.biorxiv.org/details/biorxiv/{today - timedelta(days=3)}/{today}"
        first = await get_json(http, f"{span}/0", category=subject)
        total = int(first["messages"][0].get("total") or 0)
        # The API lists oldest first, a page at a time; the newest are on the last page.
        papers = first["collection"]
        if total > len(papers):
            papers = (await get_json(http, f"{span}/{max(0, total - 30)}", category=subject))["collection"]
        found = []
        for paper in reversed(papers):
            if str(paper.get("version")) != "1":
                continue
            names = [n.strip() for n in (paper.get("authors") or "").split(";") if n.strip()]
            author = ", ".join(names[:3]) + (" et al." if len(names) > 3 else "")
            found.append(find(f"https://www.biorxiv.org/content/{paper['doi']}v1", paper["title"], site="bioRxiv",
                              text=paper.get("abstract") or "", author=author, published=paper.get("date") or ""))
        return found[:PER_SOURCE]

    return Source(f"biorxiv-{subject}", name, about, "science", fetch)


SOURCES: list[Source] = [
    # Where builders talk
    Source("hn-top", "Hacker News",
           "The Hacker News front page, in its order", "tech", _hn_top, "en"),
    Source("hn-show", "Show HN",
           "Projects people just showed on Hacker News", "tech", _hn_show),
    Source("lobsters-hot", "Lobsters",
           "The hottest links on Lobsters, a programming community", "tech", _lobsters),
    Source("devto-top", "DEV Community",
           "Today's most liked posts on dev.to", "tech", _devto),
    Source("so-week", "Stack Overflow",
           "This week's hottest programming questions", "tech", _stackoverflow),
    _feed("ph-today", "Product Hunt",
          "New products launched on Product Hunt", "https://www.producthunt.com/feed",
          cut=r"\s*Discussion \| Link$"),
    Source("juejin-hot", "Juejin",
           "The hot list of Juejin, a Chinese developer community", "tech", _juejin),
    _feed("oschina-news", "OSCHINA",
          "Open-source and developer news from OSCHINA", "https://www.oschina.net/news/rss"),
    _feed("infoqcn-news", "InfoQ China",
          "Software engineering articles from InfoQ China", "https://www.infoq.cn/feed",
          cut=r"^点击查看原文>$"),
    _feed("ruanyf-weekly", "Ruan Yifeng's weekly",
          "Ruan Yifeng's blog and his weekly tech digest",
          "https://www.ruanyifeng.com/blog/atom.xml"),

    # AI
    Source("hf-papers", "Hugging Face Daily Papers",
           "AI papers the community upvoted today", "science", _hf_papers),
    Source("hf-models", "Hugging Face trending models",
           "Open models trending on Hugging Face", "tech", _hf_models),
    Source("hf-spaces", "Hugging Face trending Spaces",
           "AI demos and apps trending on Hugging Face", "tech", _hf_spaces),
    _feed("openai-news", "OpenAI News",
          "Announcements and research from OpenAI", "https://openai.com/news/rss.xml"),
    _feed("deepmind-blog", "Google DeepMind Blog",
          "Research and models from Google DeepMind",
          "https://deepmind.google/blog/rss.xml"),
    _feed("google-research", "Google Research Blog",
          "Research news from Google Research", "https://research.google/blog/rss/"),
    _feed("msr-blog", "Microsoft Research Blog",
          "Research stories and podcasts from Microsoft Research",
          "https://www.microsoft.com/en-us/research/feed/"),
    _feed("hf-blog", "Hugging Face Blog",
          "Guides and releases from Hugging Face", "https://huggingface.co/blog/feed.xml"),
    _feed("bair-blog", "Berkeley AI Research Blog",
          "Research written up by Berkeley AI Research",
          "https://bair.berkeley.edu/blog/feed.xml"),
    _feed("simonw-blog", "Simon Willison's Weblog",
          "Daily notes on LLMs and tools from Simon Willison",
          "https://simonwillison.net/atom/everything/"),
    _feed("qbitai-news", "QbitAI",
          "AI news from QbitAI", "https://www.qbitai.com/feed"),
    _feed("kexue-blog", "Scientific Spaces",
          "Su Jianlin's deep dives into machine learning math", "https://kexue.fm/feed"),

    # arXiv
    _arxiv("cs.AI", "arXiv: Artificial Intelligence",
           "Today's new cs.AI papers"),
    _arxiv("cs.CL", "arXiv: Computation and Language",
           "Today's new NLP and language-model papers"),
    _arxiv("cs.CV", "arXiv: Computer Vision",
           "Today's new computer-vision papers"),
    _arxiv("cs.LG", "arXiv: Machine Learning",
           "Today's new cs.LG papers"),
    _arxiv("stat.ML", "arXiv: Statistical ML",
           "Today's new stat.ML papers"),
    _arxiv("q-bio", "arXiv: Quantitative Biology",
           "Today's new q-bio papers"),

    # Tech press
    _feed("verge-all", "The Verge",
          "Tech news and reviews from The Verge",
          "https://www.theverge.com/rss/index.xml"),
    _feed("ars-all", "Ars Technica",
          "In-depth tech and science news from Ars Technica",
          "https://feeds.arstechnica.com/arstechnica/index", default="en"),
    _feed("techcrunch-all", "TechCrunch",
          "Startup and tech industry news", "https://techcrunch.com/feed/"),
    _feed("wired-all", "Wired",
          "Stories on technology and culture from Wired", "https://www.wired.com/feed/rss"),
    _feed("mittr-all", "MIT Technology Review",
          "Emerging technology, explained by MIT Technology Review",
          "https://www.technologyreview.com/feed/"),
    _feed("ieee-spectrum", "IEEE Spectrum",
          "Engineering and technology news from IEEE Spectrum",
          "https://spectrum.ieee.org/feeds/feed.rss"),
    _feed("techmeme-top", "Techmeme",
          "The tech stories everyone is linking to", "https://www.techmeme.com/feed.xml"),
    _feed("register-all", "The Register",
          "IT, security and industry news from The Register",
          "https://www.theregister.com/headlines.atom"),
    _feed("slashdot-main", "Slashdot",
          "News for nerds, from Slashdot",
          "https://rss.slashdot.org/Slashdot/slashdotMain", covers=False),
    _feed("hackaday-blog", "Hackaday",
          "Hardware hacks and builds from Hackaday", "https://hackaday.com/blog/feed/"),
    _feed("ithome-news", "IT Home",
          "Tech and gadget news from IT Home", "https://www.ithome.com/rss/", default="zh"),
    _feed("solidot-news", "Solidot",
          "Short tech and science news from Solidot", "https://www.solidot.org/index.rss"),
    _feed("cnbeta-news", "cnBeta",
          "Tech news from cnBeta", "https://www.cnbeta.com.tw/backend.php"),
    _feed("ifanr-news", "ifanr",
          "Products and tech life from ifanr", "https://www.ifanr.com/feed"),

    # Engineering
    _feed("infoq-all", "InfoQ",
          "Software architecture and engineering talks from InfoQ",
          "https://feed.infoq.com/"),
    _feed("smashing-mag", "Smashing Magazine",
          "Web design and front-end articles", "https://www.smashingmagazine.com/feed/"),
    _feed("lwn-headlines", "LWN.net",
          "Linux and free-software news from LWN", "https://lwn.net/headlines/rss"),
    _feed("phoronix-news", "Phoronix",
          "Linux hardware, drivers and benchmarks", "https://www.phoronix.com/rss.php"),
    _feed("pragmatic-engineer", "The Pragmatic Engineer",
          "Gergely Orosz on how software teams work",
          "https://newsletter.pragmaticengineer.com/feed"),
    _feed("fowler-blog", "Martin Fowler",
          "Articles on software design from martinfowler.com",
          "https://martinfowler.com/feed.atom"),
    _feed("cloudflare-blog", "Cloudflare Blog",
          "How the internet works, from Cloudflare's engineers",
          "https://blog.cloudflare.com/rss/"),
    _feed("github-blog", "The GitHub Blog",
          "Product news and engineering from GitHub", "https://github.blog/feed/"),
    _feed("python-insider", "Python Insider",
          "Releases and news from the Python core team",
          "https://blog.python.org/feeds/posts/default"),
    _feed("rust-blog", "Rust Blog",
          "Releases and news from the Rust project", "https://blog.rust-lang.org/feed.xml"),
    _feed("go-blog", "The Go Blog",
          "Posts from the Go team", "https://go.dev/blog/feed.atom"),
    _feed("k8s-blog", "Kubernetes Blog",
          "Releases and how-tos from the Kubernetes project",
          "https://kubernetes.io/feed.xml"),

    # Science
    _feed("quanta-all", "Quanta Magazine",
          "Math, physics, biology and computer science, explained",
          "https://www.quantamagazine.org/feed/", group="science"),
    _feed("nature-journal", "Nature",
          "Research and news from the journal Nature",
          "https://www.nature.com/nature.rss", group="science",
          cut=r"^Nature, Published online: [^;]*; doi:\S+\s*"),
    _feed("science-news", "Science News",
          "News from the journal Science",
          "https://www.science.org/rss/news_current.xml", group="science", bare=True),
    _feed("newscientist-all", "New Scientist",
          "Science and technology news from New Scientist",
          "https://www.newscientist.com/feed/home/", group="science"),
    _feed("sciam-all", "Scientific American",
          "Science stories from Scientific American",
          "https://www.scientificamerican.com/platform/syndication/rss/", group="science"),
    _feed("physorg-all", "Phys.org",
          "Research news across physics, space, biology and tech",
          "https://phys.org/rss-feed/", group="science"),
    _feed("sciencedaily-top", "ScienceDaily",
          "Top research news from ScienceDaily",
          "https://www.sciencedaily.com/rss/top/science.xml", group="science"),
    _biorxiv("bioinformatics", "bioRxiv: Bioinformatics",
             "The newest bioinformatics preprints"),
    _biorxiv("genomics", "bioRxiv: Genomics",
             "The newest genomics preprints"),
    _biorxiv("neuroscience", "bioRxiv: Neuroscience",
             "The newest neuroscience preprints"),
]

SOURCES = written_in("zh", SOURCES, {"juejin-hot", "oschina-news", "infoqcn-news", "ruanyf-weekly", "qbitai-news",
                                     "kexue-blog", "ithome-news", "solidot-news", "cnbeta-news", "ifanr-news"})
# The Chinese-language ones are mainland sites; the rest are read worldwide.
SOURCES = local_to("CN", SOURCES, {s.key for s in SOURCES if s.lang == "zh"})
