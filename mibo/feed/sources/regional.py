"""Local press, tech sites and forums for readers beyond Chinese and English:
Japanese, Korean, Traditional Chinese (Taiwan and Hong Kong), Russian,
Portuguese (Brazil), Spanish, French and German.

Each source says the language it is written in and the region whose press or
platform it is ("" when it serves the whole language), so a round can lean on
what is local to the person and readable by them. Every one is a public feed
or Wikipedia's public daily feed.
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx

from mibo.feed.sources.base import PER_SOURCE, Source, read_feed
from mibo.web.feeds import Find, find

# Query parameters that only tell the publisher where a click came from (utm_ on Habr and
# Qiita, at_ on the BBC); dropped so the same story from two places is one item.
_TRACKING = ("utm_", "at_")


def _clean(url: str) -> str:
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not k.startswith(_TRACKING)]
    return urlunsplit(parts._replace(query=urlencode(query)))


def _folha(url: str) -> str:
    """Folha's feed wraps each story in a click counter: ".../rss091/*https://www1.folha...". """
    return _clean(url.split("*", 1)[1] if "*https://" in url else url)


def _feed(key: str, name: str, about: str, group: str, url: str, lang: str,
          region: str = "", *, site: str = "", default: str = "", link: Callable[[str], str] = _clean) -> Source:
    """One feed address. `site` names the outlet; without it each link keeps its own site,
    as for a bookmark or vote list that points elsewhere."""
    async def fetch(http: httpx.AsyncClient) -> list[Find]:
        found = (await read_feed(http, url, site=site))[:PER_SOURCE]
        for one in found:
            one.item.url = link(one.item.url)
        return found

    return Source(key, name, about, group, fetch, default, lang, region)


def _wiki_mostread(wiki: str):
    """What one Wikipedia's readers read most yesterday."""
    async def fetch(http: httpx.AsyncClient) -> list[Find]:
        day = datetime.now(timezone.utc).strftime("%Y/%m/%d")
        answer = await http.get(f"https://{wiki}.wikipedia.org/api/rest_v1/feed/featured/{day}",
                                headers={"Accept-Language": wiki})
        answer.raise_for_status()
        return [find(page["content_urls"]["desktop"]["page"], page.get("displaytitle") or page["normalizedtitle"],
                     site="Wikipedia", text=page.get("extract", ""),
                     picture=(page.get("thumbnail") or {}).get("source", ""))
                for page in sorted(answer.json()["mostread"]["articles"], key=lambda a: a["rank"])[:PER_SOURCE]]
    return fetch


def _wiki(key: str, name: str, about: str, wiki: str, region: str = "") -> Source:
    return Source(key, name, about, "culture", _wiki_mostread(wiki), "", wiki, region)


SOURCES = [
    # Japanese, Japan.
    _feed("itmedia-news", "ITmedia NEWS",
          "Japanese tech and IT industry news", "tech",
          "https://rss.itmedia.co.jp/rss/2.0/news_bursts.xml", "ja", "JP", site="ITmedia NEWS", default="ja"),
    _feed("gigazine", "GIGAZINE",
          "Odd finds, science and tech from a Japanese web daily", "tech",
          "https://gigazine.net/news/rss_2.0/", "ja", "JP", site="GIGAZINE"),
    _feed("hatena-hot", "Hatena Bookmark: Hot",
          "The pages Japanese readers bookmark most right now", "community",
          "https://b.hatena.ne.jp/hotentry.rss", "ja", "JP", default="ja"),
    _feed("hatena-it", "Hatena Bookmark: Tech",
          "The tech pages Japanese readers bookmark most", "tech",
          "https://b.hatena.ne.jp/hotentry/it.rss", "ja", "JP"),
    _feed("zenn", "Zenn: Trending",
          "Trending articles by Japanese developers", "tech",
          "https://zenn.dev/feed", "ja", "JP", site="Zenn"),
    _feed("qiita-popular", "Qiita: Popular",
          "Popular posts on Japan's programming knowledge site", "tech",
          "https://qiita.com/popular-items/feed", "ja", "JP", site="Qiita"),
    _feed("yahoo-jp-topics", "Yahoo! News Japan: Top topics",
          "The main stories Yahoo! Japan's editors pick", "news",
          "https://news.yahoo.co.jp/rss/topics/top-picks.xml", "ja", "JP", site="Yahoo!ニュース", default="ja"),
    _feed("4gamer", "4Gamer.net",
          "Japanese video game news", "culture",
          "https://www.4gamer.net/rss/index.xml", "ja", "JP", site="4Gamer.net"),
    _wiki("wiki-ja-mostread", "Japanese Wikipedia: Most read",
          "What people read most on Japanese Wikipedia yesterday", "ja", "JP"),

    # Korean, South Korea.
    _feed("yonhap", "Yonhap News",
          "Korea's national news agency", "news",
          "https://www.yna.co.kr/rss/news.xml", "ko", "KR", site="연합뉴스", default="ko"),
    _feed("hani", "The Hankyoreh",
          "News from a progressive Korean daily", "news",
          "https://www.hani.co.kr/rss/", "ko", "KR", site="한겨레"),
    _feed("donga", "Dong-A Ilbo",
          "News from a conservative Korean daily", "news",
          "https://rss.donga.com/total.xml", "ko", "KR", site="동아일보"),
    _feed("zdnet-kr", "ZDNet Korea",
          "Korean IT and industry news", "tech",
          "https://feeds.feedburner.com/zdkorea", "ko", "KR", site="지디넷코리아", default="ko"),
    _feed("bloter", "Bloter",
          "Korean tech and startup news", "tech",
          "https://www.bloter.net/rss/allArticle.xml", "ko", "KR", site="블로터"),
    _feed("geeknews", "GeekNews",
          "Tech links Korean developers share and discuss", "community",
          "https://news.hada.io/rss/news", "ko", "KR", site="GeekNews", default="ko"),
    _feed("yozm-it", "Yozm IT",
          "Long reads on software work, from Korea", "tech",
          "https://yozm.wishket.com/magazine/feed/", "ko", "KR", site="요즘IT"),
    _feed("ruliweb-news", "Ruliweb: Game news",
          "Video game news from Korea's big gaming community", "culture",
          "https://bbs.ruliweb.com/news/rss", "ko", "KR", site="루리웹"),
    _feed("bbc-korean", "BBC News Korean",
          "The BBC's Korean service", "news",
          "https://feeds.bbci.co.uk/korean/rss.xml", "ko", site="BBC 코리아"),
    _wiki("wiki-ko-mostread", "Korean Wikipedia: Most read",
          "What people read most on Korean Wikipedia yesterday", "ko", "KR"),

    # Traditional Chinese, Taiwan.
    _feed("pts-news", "PTS News",
          "Taiwan's public broadcaster", "news",
          "https://news.pts.org.tw/xml/newsfeed.xml", "zh-Hant", "TW", site="公視新聞網", default="zh-Hant"),
    _feed("cna-world", "CNA: World",
          "International news from Taiwan's national news agency", "news",
          "https://feeds.feedburner.com/rsscna/intworld", "zh-Hant", "TW", site="中央社"),
    _feed("ltn-news", "Liberty Times",
          "Latest news from a major Taiwanese daily", "news",
          "https://news.ltn.com.tw/rss/all.xml", "zh-Hant", "TW", site="自由時報"),
    _feed("twreporter", "The Reporter",
          "Nonprofit in-depth reporting from Taiwan", "news",
          "https://www.twreporter.org/a/rss2.xml", "zh-Hant", "TW", site="報導者"),
    _feed("newslens", "The News Lens",
          "News and commentary from Taiwan", "news",
          "https://feeds.feedburner.com/TheNewsLens", "zh-Hant", "TW", site="關鍵評論網"),
    _feed("ithome-tw", "iThome",
          "Taiwan's IT news for engineers and IT staff", "tech",
          "https://www.ithome.com.tw/rss", "zh-Hant", "TW", site="iThome", default="zh-Hant"),
    _feed("inside-tw", "INSIDE",
          "Taiwanese tech, startups and internet trends", "tech",
          "https://www.inside.com.tw/feed/rss", "zh-Hant", "TW", site="INSIDE"),
    _feed("technews-tw", "TechNews",
          "Tech and science news from Taiwan", "tech",
          "https://technews.tw/feed/", "zh-Hant", "TW", site="科技新報"),
    _feed("gnn-gamer", "Bahamut GNN",
          "Game and anime news from Taiwan's biggest ACG community", "culture",
          "https://gnn.gamer.com.tw/rss.xml", "zh-Hant", "TW", site="巴哈姆特"),
    _feed("pansci", "PanSci",
          "Popular science from Taiwan", "science",
          "https://pansci.asia/feed", "zh-Hant", "TW", site="泛科學"),

    # Hong Kong.
    _feed("rthk-local", "RTHK: Local news",
          "Hong Kong's public broadcaster, local news", "news",
          "https://rthk.hk/rthk/news/rss/c_expressnews_clocal.xml", "zh-Hant", "HK", site="香港電台",
          default="zh-Hant"),
    _feed("stheadline", "Sing Tao Headline",
          "Latest news from a major Hong Kong daily", "news",
          "https://www.stheadline.com/rss", "zh-Hant", "HK", site="星島頭條"),
    _feed("inmediahk", "InMedia HK",
          "Independent, citizen-written news from Hong Kong", "news",
          "https://www.inmediahk.net/rss.xml", "zh-Hant", "HK", site="獨立媒體"),
    _feed("bastille-post", "Bastille Post",
          "Hong Kong news and current affairs", "news",
          "https://www.bastillepost.com/hongkong/feed", "zh-Hant", "HK", site="巴士的報"),
    _feed("unwire-hk", "unwire.hk",
          "Hong Kong gadget and tech news", "tech",
          "https://unwire.hk/feed/", "zh-Hant", "HK", site="unwire.hk"),
    _feed("hkfp", "Hong Kong Free Press",
          "Independent English-language news from Hong Kong", "news",
          "https://hongkongfp.com/feed/", "en", "HK", site="HKFP"),
    _feed("scmp-hk", "SCMP: Hong Kong",
          "Hong Kong news from the South China Morning Post", "news",
          "https://www.scmp.com/rss/2/feed", "en", "HK", site="SCMP"),

    # Russian.
    _feed("habr", "Habr: Best of the day",
          "The day's best posts on the big Russian-language IT community", "tech",
          "https://habr.com/ru/rss/best/daily/", "ru", "RU", site="Хабр", default="ru"),
    _feed("meduza", "Meduza",
          "Independent Russian-language news", "news",
          "https://meduza.io/rss/all", "ru", "RU", site="Медуза"),
    _feed("lenta", "Lenta.ru",
          "Russian news site", "news",
          "https://lenta.ru/rss", "ru", "RU", site="Лента.ру"),
    _feed("kommersant", "Kommersant",
          "News from a Russian business daily", "news",
          "https://www.kommersant.ru/RSS/news.xml", "ru", "RU", site="Коммерсантъ", default="ru"),
    _feed("tass", "TASS",
          "Russia's state news agency", "news",
          "https://tass.ru/rss/v2.xml", "ru", "RU", site="ТАСС"),
    _feed("nplus1", "N + 1",
          "Science news in Russian", "science",
          "https://nplus1.ru/rss", "ru", "RU", site="N + 1", default="ru"),
    _feed("3dnews", "3DNews",
          "Hardware, software and gadget news in Russian", "tech",
          "https://3dnews.ru/news/rss/", "ru", "RU", site="3DNews", default="ru"),
    _feed("postnauka", "PostNauka",
          "Scientists explain their fields, in Russian", "science",
          "https://postnauka.org/feed", "ru", "RU", site="ПостНаука"),
    _feed("bbc-russian", "BBC News Russian",
          "The BBC's Russian service", "news",
          "https://feeds.bbci.co.uk/russian/rss.xml", "ru", site="Русская служба BBC"),
    _wiki("wiki-ru-mostread", "Russian Wikipedia: Most read",
          "What people read most on Russian Wikipedia yesterday", "ru"),

    # Portuguese, Brazil.
    _feed("g1", "g1",
          "Brazil's biggest news site, from Globo", "news",
          "https://g1.globo.com/rss/g1/", "pt", "BR", site="g1", default="pt"),
    _feed("folha", "Folha de S.Paulo",
          "Latest news from a major Brazilian daily", "news",
          "https://feeds.folha.uol.com.br/emcimadahora/rss091.xml", "pt", "BR", site="Folha", default="pt",
          link=_folha),
    _feed("agencia-brasil", "Agência Brasil",
          "Brazil's public news agency", "news",
          "https://agenciabrasil.ebc.com.br/rss/ultimasnoticias/feed.xml", "pt", "BR", site="Agência Brasil"),
    _feed("nexo", "Nexo Jornal",
          "Explainers and context on the news in Brazil", "news",
          "https://www.nexojornal.com.br/rss.xml", "pt", "BR", site="Nexo"),
    _feed("bbc-brasil", "BBC News Brasil",
          "The BBC's Brazilian Portuguese service", "news",
          "https://feeds.bbci.co.uk/portuguese/rss.xml", "pt", "BR", site="BBC News Brasil"),
    _feed("tecnoblog", "Tecnoblog",
          "Brazilian tech news", "tech",
          "https://tecnoblog.net/feed/", "pt", "BR", site="Tecnoblog", default="pt"),
    _feed("canaltech", "Canaltech",
          "Tech, games and entertainment from Brazil", "tech",
          "https://canaltech.com.br/rss/", "pt", "BR", site="Canaltech"),
    _feed("olhar-digital", "Olhar Digital",
          "Brazilian tech and science news", "tech",
          "https://olhardigital.com.br/feed/", "pt", "BR", site="Olhar Digital"),
    _feed("pesquisa-fapesp", "Pesquisa FAPESP",
          "Science journalism from São Paulo's research foundation", "science",
          "https://revistapesquisa.fapesp.br/feed/", "pt", "BR", site="Pesquisa FAPESP"),
    _wiki("wiki-pt-mostread", "Portuguese Wikipedia: Most read",
          "What people read most on Portuguese Wikipedia yesterday", "pt"),

    # Spanish.
    _feed("el-pais", "El País",
          "Spain's largest daily", "news",
          "https://feeds.elpais.com/mrss-s/pages/ep/site/elpais.com/portada", "es", "ES", site="El País",
          default="es"),
    _feed("el-mundo", "El Mundo",
          "News from a major Spanish daily", "news",
          "https://e00-elmundo.uecdn.es/elmundo/rss/portada.xml", "es", "ES", site="El Mundo"),
    _feed("eldiario", "elDiario.es",
          "An independent Spanish online daily", "news",
          "https://www.eldiario.es/rss/", "es", "ES", site="elDiario.es"),
    _feed("20minutos", "20minutos",
          "Spanish news and everyday stories", "news",
          "https://www.20minutos.es/rss/", "es", "ES", site="20minutos"),
    _feed("xataka", "Xataka",
          "Tech news in Spanish", "tech",
          "https://www.xataka.com/feedburner.xml", "es", "ES", site="Xataka", default="es"),
    _feed("genbeta", "Genbeta",
          "Software, apps and the internet, in Spanish", "tech",
          "https://www.genbeta.com/feedburner.xml", "es", "ES", site="Genbeta"),
    _feed("meneame", "Menéame",
          "The links Spanish readers vote to the front page", "community",
          "https://www.meneame.net/rss", "es", "ES", default="es"),
    _feed("bbc-mundo", "BBC News Mundo",
          "The BBC's Spanish service, for Latin America and beyond", "news",
          "https://feeds.bbci.co.uk/mundo/rss.xml", "es", site="BBC News Mundo", default="es"),
    _wiki("wiki-es-mostread", "Spanish Wikipedia: Most read",
          "What people read most on Spanish Wikipedia yesterday", "es"),

    # French.
    _feed("le-monde", "Le Monde",
          "The front page of France's daily of record", "news",
          "https://www.lemonde.fr/rss/une.xml", "fr", "FR", site="Le Monde", default="fr"),
    _feed("franceinfo", "franceinfo",
          "France's public news service", "news",
          "https://www.francetvinfo.fr/titres.rss", "fr", "FR", site="franceinfo", default="fr"),
    _feed("france24-fr", "France 24 (French)",
          "International news in French", "news",
          "https://www.france24.com/fr/rss", "fr", site="France 24"),
    _feed("rfi-fr", "RFI (French)",
          "Radio France Internationale in French", "news",
          "https://www.rfi.fr/fr/rss", "fr", site="RFI"),
    _feed("numerama", "Numerama",
          "French tech, science and pop culture", "tech",
          "https://www.numerama.com/feed/", "fr", "FR", site="Numerama", default="fr"),
    _feed("next-ink", "Next",
          "French tech and digital-rights news", "tech",
          "https://next.ink/feed/", "fr", "FR", site="Next"),
    _feed("korben", "Korben",
          "A French blog of tech tips and finds", "tech",
          "https://korben.info/feed", "fr", "FR", site="Korben"),
    _feed("linuxfr", "LinuxFr.org",
          "News from the French-speaking free-software community", "community",
          "https://linuxfr.org/news.atom", "fr", "FR", site="LinuxFr.org"),
    _feed("conversation-fr", "The Conversation France",
          "Academics write about their research, in French", "science",
          "https://theconversation.com/fr/articles.atom", "fr", "FR", site="The Conversation"),
    _wiki("wiki-fr-mostread", "French Wikipedia: Most read",
          "What people read most on French Wikipedia yesterday", "fr"),

    # German.
    _feed("tagesschau", "tagesschau",
          "News from Germany's public broadcaster ARD", "news",
          "https://www.tagesschau.de/index~rss2.xml", "de", "DE", site="tagesschau", default="de"),
    _feed("spiegel", "Der Spiegel",
          "Headlines from Germany's news weekly", "news",
          "https://www.spiegel.de/schlagzeilen/index.rss", "de", "DE", site="Der Spiegel", default="de"),
    _feed("zeit", "Die Zeit",
          "News and long reads from a German weekly", "news",
          "https://newsfeed.zeit.de/index", "de", "DE", site="Zeit Online"),
    _feed("dw-de", "DW (German)",
          "Deutsche Welle's news in German", "news",
          "https://rss.dw.com/rdf/rss-de-all", "de", site="DW"),
    _feed("heise", "heise online",
          "Germany's main IT news site", "tech",
          "https://www.heise.de/rss/heise-atom.xml", "de", "DE", site="heise online", default="de"),
    _feed("golem", "Golem.de",
          "IT news for professionals, in German", "tech",
          "https://rss.golem.de/rss.php?feed=RSS2.0", "de", "DE", site="Golem.de"),
    _feed("t3n", "t3n",
          "German digital business and tech", "tech",
          "https://t3n.de/rss.xml", "de", "DE", site="t3n"),
    _feed("netzpolitik", "netzpolitik.org",
          "Digital rights and internet policy, in German", "tech",
          "https://netzpolitik.org/feed/", "de", "DE", site="netzpolitik.org"),
    _feed("spektrum", "Spektrum der Wissenschaft",
          "Science news from Germany's popular science magazine", "science",
          "https://www.spektrum.de/alias/rss/spektrum-de-rss-feed/996406", "de", "DE", site="Spektrum"),
    _wiki("wiki-de-mostread", "German Wikipedia: Most read",
          "What people read most on German Wikipedia yesterday", "de"),
]
