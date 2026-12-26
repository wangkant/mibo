"""Writes mibo/data/site_names.json: {"sites": {host: [what people call a well-known site, or a service on a host of its own]},
"words": [those of the app's names for sites, in lower case, that are words of a language too], "pages": [the hosts where anyone
makes pages, forms or files]}. The names are from Wikidata (CC0: an item's official website and its labels in the chat's
languages); English Wiktionary says which are words. Left out are names no writing tells from the word, names of something better
known, adult sites and .onion addresses.
Run by hand when the list has aged: python tools/site_names.py"""
from __future__ import annotations

import csv
import io
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "mibo" / "data" / "site_names.json"
SERVICE = "https://query.wikidata.org/sparql"
DICTIONARY = "https://en.wiktionary.org/w/api.php"
# What a site one uses is listed as there: a website, a web or online service, a shop, a marketplace, a social network, a
# search engine, a travel, ticket or payment site, streaming, webmail, a phone's app and the like; or its business is such.
CLASSES = [
    "Q35127", "Q193424", "Q19967801", "Q4382945", "Q3390477", "Q330284", "Q484847", "Q3220391", "Q202833", "Q4182287",
    "Q114106", "Q186165", "Q189210", "Q327618", "Q559856", "Q59152282", "Q15590336", "Q615699", "Q986008", "Q1153191",
    "Q1194970", "Q1276157", "Q1340449", "Q3181044", "Q6576792", "Q7243180", "Q7247856", "Q17232649", "Q57590076",
    "Q118140435", "Q118710708", "Q2034224", "Q620615"]
# Companies, shops, airlines and brands, and those whose business is retail, whose site is one people use as such only where it is
# called by their name: its address names it (IKEA and ikea.com, not a holding and the site of its investors).
FIRMS = ["Q4830453", "Q6881511", "Q783794", "Q891723", "Q431289", "Q507619", "Q18043413", "Q46970", "Q1631129", "Q1058914", "Q210167",
         "Q658255", "Q2085381", "Q22687", "Q1616075"]
RETAIL = "Q126793"
# An adult site by what Wikidata says it is, in the English description or the name of its class, genre or industry.
ADULT = re.compile(r"porn|hentai|erotic|\bsex\b", re.I)
# "mul" is a name in every language.
LANGS = ("mul", "en", "zh", "zh-hans", "zh-cn", "zh-hant", "zh-tw", "ja", "ko", "es", "fr", "de", "pt-br", "ru")
# Wikipedias with an article on it, below which a site is not well known, a firm is not, and a firm other than a shop is not by its
# names in other scripts [own choice, all]: a country's own great sites have an article in a few languages alone.
KNOWN, KNOWN_FIRM, KNOWN_NATIVE = 2, 5, 15
# How many each question of the firms takes in, so that none runs out of the service's time.
FIRM_STEPS = ((KNOWN_FIRM, 6), (6, 8), (8, 11), (11, 16), (16, 30), (30, 9999))
SITES = """SELECT DISTINCT ?item ?url ?name ?n WHERE {{
  VALUES ?class {{ {classes} }}
  ?item {by} ?class ; wdt:P856 ?url ; wikibase:sitelinks ?n . FILTER(?n >= {known} && ?n < {below})
  {names} FILTER(lang(?name) IN ({langs}))
}}"""
# A site is also known by its other names in another script (楽天 for Rakuten).
LABELS = "?item rdfs:label ?name ."
NATIVE = "[^\\u0000-\\u024F]"
NAMES = f'{{ ?item rdfs:label ?name }} UNION {{ ?item skos:altLabel ?name FILTER(REGEX(?name, "{NATIVE}")) }}'
ABOUT = """SELECT DISTINCT ?item ?said WHERE {{ VALUES ?item {{ {items} }}
  {{ ?item schema:description ?said }} UNION {{ ?item (wdt:P31|wdt:P136|wdt:P452)/rdfs:label ?said }}
  FILTER(lang(?said) = "en")
}}"""
# All that bears one of the names.
NAMED = """SELECT DISTINCT ?name ?item ?n ?url WHERE {{
  VALUES ?name {{ {names} }} ?item rdfs:label ?name ; wikibase:sitelinks ?n . FILTER(?n >= {known})
  OPTIONAL {{ ?item wdt:P856 ?url }}
}}"""
# The categories Wiktionary files a word under: for a script with capitals any of a page in lower case, as a name is no such
# page; for one without, what a page is besides a name. A German noun has its capital in any place.
WORDS = {f"{lang} {kind}" for lang in ("English", "Spanish", "French", "German", "Portuguese", "Russian")
         for kind in ("lemmas", "non-lemma forms")} | {
    f"{lang} {kind}" for lang in ("Chinese", "Japanese", "Korean")
    for kind in ("nouns", "verbs", "adjectives", "adverbs", "interjections", "idioms", "phrases", "pronouns", "numerals", "proverbs")}
GERMAN = {"German nouns", "German noun forms"}
# Services where anyone makes pages, forms or files for others to open: form builders, online surveys, file hosting, website
# builders, landing pages.
PAGES = ["Q137737872", "Q25112199", "Q1343205", "Q1625990", "Q113308943"]
OPENED = """SELECT DISTINCT ?url WHERE {{ VALUES ?class {{ {classes} }}
  ?item (wdt:P31|wdt:P366|wdt:P452) ?class ; wdt:P856 ?url ; wikibase:sitelinks ?n . FILTER(?n >= {known}) }}"""
# Those of them Wikidata does not say so of, or gives no host of its own [own choice].
OUR_PAGES = ["docs.google.com", "drive.google.com", "forms.google.com", "forms.gle", "script.google.com", "sites.google.com",
             "forms.office.com", "forms.microsoft.com", "forms.cloud.microsoft", "customervoice.microsoft.com", "sway.office.com",
             "sway.cloud.microsoft", "sharepoint.com", "onedrive.live.com", "1drv.ms", "docs.qq.com", "wj.qq.com", "wjx.cn", "wjx.top", "wjx.com",
             "jinshuju.net", "jinshuju.com", "mikecrm.com", "feishu.cn", "larksuite.com", "kdocs.cn", "shimo.im", "yuque.com", "pan.baidu.com",
             "alipan.com", "aliyundrive.com", "gist.github.com", "github.io", "gitlab.io", "pages.dev", "netlify.app", "vercel.app", "web.app",
             "notion.so", "notion.site", "airtable.com", "tally.so", "typeform.com", "jotform.com", "form.run", "formrun.com", "padlet.com",
             "canva.com", "canva.site", "linktr.ee", "carrd.co", "wixsite.com", "weebly.com", "forms.yandex.ru", "disk.yandex.ru", "form.naver.com",
             "naver.me", "forms.zohopublic.com", "lnk.bio", "pastebin.com", "telegra.ph", "smartsheet.com", "miro.com", "trello.com", "coda.io"]
# What a shop or a service is called where the rules below leave the name out, as a word seldom said or a thing's in another country,
# or where Wikidata does not say what its item is or gives another address of it [own choice].
OURS = {"dangdang.com": ["当当"], "suning.com": ["苏宁"], "yuque.com": ["语雀"], "anjuke.com": ["安居客"], "coupang.com": ["쿠팡"],
        "rakuten.co.jp": ["楽天"], "mercari.com": ["メルカリ"], "ozon.ru": ["Озон"], "leboncoin.fr": ["Leboncoin"],
        "amap.com": ["高德地图", "高德"], "map.qq.com": ["腾讯地图"], "map.baidu.com": ["百度地图"], "y.qq.com": ["QQ音乐", "QQ Music"],
        "docs.qq.com": ["腾讯文档"], "pan.baidu.com": ["百度网盘"], "alipan.com": ["阿里云盘"], "aliyundrive.com": ["阿里云盘"],
        "ximalaya.com": ["喜马拉雅"], "51job.com": ["前程无忧"], "lagou.com": ["拉勾"], "smzdm.com": ["什么值得买"], "yangkeduo.com": ["拼多多"],
        "jianshu.com": ["简书"], "juejin.cn": ["掘金"], "segmentfault.com": ["思否"], "youdao.com": ["有道词典", "有道"], "gitee.com": ["码云"],
        "wjx.cn": ["问卷星"], "jinshuju.net": ["金数据"], "target.com": ["Target"], "zoom.us": ["Zoom"], "vk.com": ["VK", "ВКонтакте"],
        "twitter.com": ["Twitter", "推特", "ツイッター", "Твиттер"], "notion.so": ["Notion"], "kakao.com": ["KakaoTalk", "카카오톡", "카카오"],
        "docs.google.com": ["Google Docs", "Google Sheets", "Google Slides", "Google 文档", "Google 表格", "Google ドキュメント",
                            "Google スプレッドシート", "Google 스프레드시트"],
        "drive.google.com": ["Google Drive", "Google 云端硬盘", "Google ドライブ", "Google 드라이브", "Google Диск"],
        "onedrive.live.com": ["OneDrive"], "bahn.de": ["Deutsche Bahn"], "market.yandex.ru": ["Яндекс Маркет", "Яндекс.Маркет", "Yandex Market"],
        "mercadolivre.com.br": ["Mercado Livre"],
        **{f"amazon.{end}": ["Amazon", "亚马逊", "アマゾン", "Амазон", "아마존"] for end in (
            "de", "co.uk", "fr", "it", "es", "nl", "pl", "se", "com.be", "ca", "com.mx", "com.br", "co.jp", "in", "com.au", "sg", "ae", "sa", "eg", "com.tr", "cn")},
        **{f"mercadolibre.{end}": ["Mercado Libre"] for end in ("com.mx", "com.ar", "com.co", "cl", "com.uy", "com.pe", "com.ve", "com.ec")},
        **{f"doctolib.{end}": ["Doctolib"] for end in ("fr", "de", "it")},
        **{f"idealo.{end}": ["Idealo"] for end in ("de", "fr", "it", "es", "at", "co.uk")},
        **{f"lidl.{end}": ["Lidl"] for end in ("de", "fr", "it", "es", "nl", "pl", "at", "ch", "be", "co.uk", "com")}}
# "The Sun" and "El Mundo" are as common as their last word.
ARTICLE = re.compile(r"^(?:the|el|la|los|las|le|les|der|die|das|o|os|a|as)\s+", re.I)


def post(address: str, fields: dict, kind: str) -> bytes:
    """The answer, asked for again as late as a busy service says."""
    request = urllib.request.Request(address, data=urllib.parse.urlencode(fields).encode("utf-8"), headers={
        "Accept": kind, "User-Agent": "site-names-builder/1.0"})
    for _ in range(8):
        try:
            with urllib.request.urlopen(request, timeout=180) as answer:
                return answer.read()
        except urllib.error.HTTPError as error:
            if error.code not in (429, 500, 502, 503, 504):
                raise
            time.sleep(int(error.headers.get("Retry-After") or 20))
    raise SystemExit(f"{address} did not answer")


def asked(query: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO(post(SERVICE, {"query": query}, "text/csv").decode("utf-8"))))


def parted(every: list, size: int) -> list[list]:
    return [every[n:n + size] for n in range(0, len(every), size)]


def cased(name: str) -> bool:
    return name.lower() != name.upper()


def word_like(name: str) -> bool:
    """Whether a dictionary may have it as a word: one word, or a few characters of a script that parts none."""
    return re.fullmatch(r"[^\W\d_]+(?:['’-][^\W\d_]+)*", name) is not None if cased(name) else len(name) <= 4


def filed(names: list[str]) -> dict[str, set[str]]:
    """{a name, its article aside, and the same in lower case: the categories of WORDS and GERMAN of the dictionary's page}."""
    found: dict[str, set[str]] = {}
    bare = {word for name in names if word_like(word := ARTICLE.sub("", name))}
    titles = sorted(bare | {name.lower() for name in bare})
    for batch in parted(titles, 50):
        going: dict | None = {}
        while going is not None:
            page = json.loads(post(DICTIONARY, {
                "action": "query", "format": "json", "formatversion": 2, "titles": "|".join(batch), "prop": "categories",
                "cllimit": "max", "clcategories": "|".join(f"Category:{one}" for one in sorted(WORDS | GERMAN)), **going},
                "application/json"))
            for one in page["query"]["pages"]:
                found.setdefault(one["title"], set()).update(c["title"].partition(":")[2] for c in one.get("categories") or ())
            going = page.get("continue")
    return found


def better_known(names: dict[str, dict[str, int]]) -> set[str]:
    """Of `names` ({name: {a site's host: how many Wikipedias know it}}) those of something more of them know."""
    from mibo.store.situation import site_of
    lost: set[str] = set()
    for batch in parted(sorted(names), 50):
        rows = asked(NAMED.format(known=KNOWN, names=" ".join(
            f"{json.dumps(name, ensure_ascii=False)}@{lang}" for name in batch for lang in LANGS)))
        own = {row["item"] for row in rows if row["url"] and site_of(row["url"]) in names[row["name"]]}
        lost |= {row["name"] for row in rows if row["item"] not in own and int(row["n"]) > max(names[row["name"]].values())}
    return lost


def _label(name: str) -> str:
    return re.sub(r"[\W_]+", "", name).casefold()


def main() -> None:
    from mibo.engine.resolve import PLACES
    from mibo.store.situation import site_of
    from mibo.web import sites as kept
    from mibo.web.platforms import PLATFORMS

    langs = ", ".join(f'"{lang}"' for lang in LANGS)
    rows = [row for classes in parted(CLASSES, 4) for row in asked(SITES.format(
        classes=" ".join(f"wd:{one}" for one in classes), by="wdt:P31|wdt:P452", known=KNOWN, below=9999, names=NAMES, langs=langs))]
    items = sorted({row["item"].rpartition("/")[2] for row in rows})
    adult = {row["item"] for batch in parted(items, 200) for row in asked(ABOUT.format(
        items=" ".join(f"wd:{one}" for one in batch))) if ADULT.search(row["said"])}
    firms = [{**row, "shop": one == RETAIL} for one in (*FIRMS, RETAIL) for known, below in FIRM_STEPS for row in asked(SITES.format(
        classes=f"wd:{one}", by="wdt:P452" if one == RETAIL else "wdt:P31", known=known, below=below, names=LABELS, langs=langs))]

    def by_address(row: dict) -> bool:
        site = site_of(row["url"])
        return _label(row["name"]) in (_label(site), _label(site.partition(".")[0]))
    named = {row["item"] for row in firms if by_address(row)}
    rows += [row for row in firms if row["item"] in named and (by_address(row) or (
        re.search(NATIVE, row["name"]) and (row["shop"] or int(row["n"]) >= KNOWN_NATIVE)))]
    names: dict[str, dict[str, int]] = {}
    for row in rows:
        parts, site = urllib.parse.urlsplit(row["url"]), site_of(row["url"])
        # The name of a page is not the site's, and one of a part of a site is that part's; a country's own front page is its whole site.
        if row["item"] in adult or site.endswith(".onion") or parts.path.strip("/") or parts.query:
            continue
        host = (parts.hostname or "").removeprefix("www.").rstrip(".")
        site = site if re.fullmatch(rf"(?:[a-z]{{2}}\.)?{re.escape(site)}", host) else host
        name = re.sub(r"\s*\(.*?\)$", "", row["name"]).strip()
        # Its address names it without a list. "当当网" is said "当当" too.
        for one in {name, re.sub(r"(?<=..)[网網]$", "", name)}:
            if len(one) >= (3 if one.isascii() else 2) and one.casefold() != site:
                names.setdefault(one, {})[site] = max(int(row["n"]), names.get(one, {}).get(site, 0))
    listed = [*(seed["name"] for seed in kept.seeds().values()), *(row["name"] for row in json.loads(
        PLACES.read_text(encoding="utf-8"))), *(name for one in PLATFORMS.values() for name in (one.zh, one.en)),
              *(name for called in OURS.values() for name in called)]
    pages, better = filed([*names, *listed]), better_known(names)
    # "WhatsApp", unless the site writes itself as the word too ("MelOn" and "Melon"): no word has a capital inside.
    plain = {name.casefold() for name in [*names, *listed] if not re.search(r"[a-z][A-Z]", name)}

    def word(name: str) -> bool:
        bare = ARTICLE.sub("", name)
        return (not cased(name) or name.casefold() in plain) and bool(
            pages.get(bare.lower() if cased(name) else bare, set()) & WORDS)

    def tells(name: str) -> bool:
        """Whether some writing of the name is the site's alone."""
        noun = pages.get(name, set()) & GERMAN and name.casefold() in plain
        return name not in better and not noun and (not word(name) or (cased(name) and name != name.lower()))
    sites: dict[str, list[str]] = {}
    for name in sorted(filter(tells, names)):
        for site in names[name]:
            sites.setdefault(site, []).append(name)
    for site, called in OURS.items():
        sites[site] = sorted({*sites.get(site, ()), *called})
    words = {name.casefold() for name in [*listed, *(name for called in sites.values() for name in called)]
             if cased(name) and word(name)}
    served = {re.sub(r"^www\.", "", urllib.parse.urlsplit(row["url"]).hostname or "") for row in asked(OPENED.format(
        classes=" ".join(f"wd:{one}" for one in PAGES), known=KNOWN)) if not urllib.parse.urlsplit(row["url"]).path.strip("/")}
    OUT.write_text(json.dumps({"sites": {site: sites[site] for site in sorted(sites)}, "words": sorted(words), "pages": sorted({*served, *OUR_PAGES})},
                              ensure_ascii=False, indent=0) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(sites)} sites; of their names {len(words)} are words; {len(adult)} adult sites and {len(better)} names of other things left out")


if __name__ == "__main__":
    main()
