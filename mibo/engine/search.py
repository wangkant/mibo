"""Looking things up on the web when a turn needs it."""
from __future__ import annotations

import asyncio
import contextvars
import json
import logging
import re
import time
import types
from collections.abc import Callable
from html import unescape
from pathlib import Path
from urllib.parse import quote, urlsplit

import httpx
from keyring.errors import KeyringError

from mibo.engine import lookup_need, mcp_offer
from mibo.feed import today
from mibo.model import context
from mibo.store import paths, secretstore, situation
from mibo.store.situation import primary
from mibo.text.langs import NAMES
from mibo.text.textproc import CJK, fence_pages, fence_search_results
from mibo.web import signin, sites
from mibo.web.pagefacts import site_name

logger = logging.getLogger("agent")

# The engines ddgs asks, in turn: the ones ddgs 9.16 has on (google, bing and yandex are off).
# Its "auto" draws a few at random, and half the draws found nothing (measured
# 2026-11-19: 3 of 6 queries, against 4 of 6 for these).
_DDG_BACKENDS = "yahoo, startpage, mojeek, duckduckgo"

# The search API the person brought (Settings › Privacy, panels/search.py), kept in the system's credential store as
# {"api": "brave" | "tavily", "key": "..."}. Without one the keyless engines above answer.
SEARCH_KEY = "web_search"
_TAG = re.compile(r"<[^>]+>")
# The HTTP statuses the keyless engines answered the search under way with.
_HEARD: contextvars.ContextVar[list[int]] = contextvars.ContextVar("heard")


class SearchDown(Exception):
    """No search engine took the search: nothing is known of what it was for."""


def _ddgs():
    """ddgs's DDGS, its HTTP client resolving names through the system's resolver (primp's documented
    dns_resolver="system"). primp's own resolver, on by default in its wheels, sends each lookup from a UDP socket
    bound on every address, and on Windows that brings the firewall's prompt asking whether Python may take
    connections from the network. ddgs makes its primp clients itself and takes no resolver, so the name it makes
    them by is given the option, and a client that keeps the status of each answer for the search (`_HEARD`): ddgs
    says the same of an engine that refused and of one that found nothing."""
    import primp  # noqa: PLC0415 heavy
    from ddgs import DDGS, http_client  # noqa: PLC0415 heavy

    class Client:
        def __init__(self, **options) -> None:
            self.client = primp.Client(dns_resolver="system", **options)
            # Read here: the engines' requests run in threads that do not carry the search's context.
            self.heard = _HEARD.get()

        def __getattr__(self, name: str):
            return getattr(self.client, name)

        def request(self, *args, **options):
            answer = self.client.request(*args, **options)
            self.heard.append(answer.status_code)
            return answer
    http_client.primp = types.SimpleNamespace(**{**vars(primp), "Client": Client})
    return DDGS


async def _brave(client: httpx.AsyncClient, key: str, query: str, count: int) -> list[dict]:
    answer = await client.get("https://api.search.brave.com/res/v1/web/search", params={"q": query, "count": count},
                              headers={"X-Subscription-Token": key, "Accept": "application/json"})
    answer.raise_for_status()
    # Brave marks the matched words in its snippets with <strong>.
    return [{"title": r.get("title"), "url": r.get("url"), "snippet": unescape(_TAG.sub("", r.get("description") or ""))}
            for r in (answer.json().get("web") or {}).get("results") or []]


async def _tavily(client: httpx.AsyncClient, key: str, query: str, count: int) -> list[dict]:
    answer = await client.post("https://api.tavily.com/search", headers={"Authorization": f"Bearer {key}"},
                               json={"query": query, "search_depth": "basic", "max_results": count})
    answer.raise_for_status()
    return [{"title": r.get("title"), "url": r.get("url"), "snippet": r.get("content")}
            for r in answer.json().get("results") or []]


SEARCH_APIS = {"brave": _brave, "tavily": _tavily}


def search_api(home) -> tuple[str, str]:
    """The search API the person brought and its key, or ("", "") for the keyless engines; a credential store
    the system does not have (a Linux desktop without a Secret Service) counts as none."""
    try:
        kept = json.loads(secretstore.get(home, SEARCH_KEY) or "{}")
    except (KeyringError, ValueError):
        return "", ""
    return (kept["api"], kept["key"]) if kept.get("api") in SEARCH_APIS and kept.get("key") else ("", "")


async def key_taken(api: str, key: str) -> bool:
    """Whether the service takes the key, by one search of one result: False only when it says no."""
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            await SEARCH_APIS[api](client, key, "weather", 1)
    except httpx.HTTPStatusError as e:
        return e.response.status_code not in (400, 401, 403, 422)
    except httpx.HTTPError:
        # Unreachable now: the key is kept, and a failing search falls back to the keyless engines.
        return True
    return True

# The tool that goes to a site the person names for things on it.
FIND_ON_SITE = "find_on_site"
FIND_PICTURES = "find_pictures"

# The web tools of the reply model's catalog (catalog.py).
TOOLS = [
    {"type": "function", "function": {
        "name": "web_search",
        "description": (
            "Search the web before answering anything current (news, prices, releases) or any name, product, "
            "slang or event you are not sure of. Search slang by its real name; recent means this year. Not for small "
            "talk or questions about you; more to watch or read (\"show me more\") is bring_find, things on a site they "
            "name find_on_site."),
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string", "description": "what you would type into a search engine"}},
            "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "read_page",
        "description": (
            "Read one public web page and get its main text: a link they sent, a page they ask "
            "about, or a search result whose snippet is not enough. A long page comes as its outline and the lines "
            "that match their question; read on with section or look_for."),
        "parameters": {"type": "object", "properties": {
            "url": {"type": "string", "description": "the page's full http(s) address"},
            "section": {"type": "integer", "description": "a section's number in the outline a read gave"},
            "look_for": {"type": "string", "description": "words to find in a long page, besides their question"}},
            "required": ["url"]}}},
    {"type": "function", "function": {
        "name": FIND_ON_SITE,
        "description": (
            "Bring back what is on a site they name (\"funny videos on TikTok\", \"baking videos on YouTube\"): items "
            "by title and link, from the site's own search and a web search within it."),
        "parameters": {"type": "object", "properties": {
            "site": {"type": "string", "description": "the site as they named it (TikTok, YouTube) or its web "
                                                      "address"},
            "words": {"type": "string", "description": "what to look for there, in the site's language (graciosos "
                                                       "for funny ones); empty for what the site shows now"}},
            "required": ["site"]}}},
]
# Reached through find_tools, and offered with a document's skill (loop._document_tools).
PICTURES_TOOL = {"type": "function", "function": {
    "name": FIND_PICTURES,
    "description": (
        "Find pictures free to use and change in their work: photographs and illustrations for a deck, a document or a page, "
        "each saved in this chat's scratch folder and shown to you, with its author and licence for the credit."),
    "parameters": {"type": "object", "properties": {
        "query": {"type": "string", "description": "what is in the picture, in English (more is found)"},
        "count": {"type": "integer", "description": "how many, up to 12; 6 when left out"}},
        "required": ["query"]}}}
# Search rows one call hands the model. A page's words go through web/pagetext.py: whole when they fit the reply
# model's room, else its outline and the lines that match.
_ROWS_A_SEARCH = 6
# Items of one find_on_site, the site's own list first: how many come with their words, and fewer than which a web search
# is added; the most it gives, so that a list they ask for (a top ten) is there [own choice]; and fewer than which the
# find is thin.
SITE_ITEMS, SITE_MOST, SITE_FEW = 8, 20, 3
# Why a site's own page gave no items, as the note under them says it: the wall met there (web/read.py).
_SITE_UNREAD = {
    "sign_in": "it asks them to sign in", "sign_in_overlay": "it asks them to sign in",
    "verification": "it asked for a check (a CAPTCHA), which is theirs to do",
}
_ADDRESS = re.compile(r"(?:https?://)?[\w-]+(?:\.[\w-]+)*\.[a-z]{2,}(?:[/:?#]\S*)?", re.I)


def platform(runtime, said: str) -> dict:
    """The site they named ("Douyin", "Bilibili", "YouTube", "douyin.com", a full address) as find_on_site goes to it:
    {"key", "name", "search": its search address with {q} for the words ("" when the app knows none), "list": the
    page that shows what is on it now}; {} for words that name no site the app knows and no address."""
    said = " ".join(str(said or "").split())[:200]
    hinted = signin.find(said)
    key = hinted.get("site") or next(
        (k for k, seed in sites.seeds().items() if seed["name"].casefold() == said.casefold()), "")
    if not key and _ADDRESS.fullmatch(said):
        key = sites.key_of(said)
    if not key:
        return {}
    card = sites.card(runtime, key)
    # A feed is no page to read in the browser: the site's front page stands in.
    search = card["search"].get("template", "") if card["search"].get("kind") != "feed" else ""
    hot = next((h["url"] for h in card["hot"] if h.get("kind") != "feed"), "")
    return {"key": key, "name": (card["name"] or key) if _ADDRESS.fullmatch(said) else said, "search": search,
            "list": hot or hinted.get("home") or card["home"]}


def _site_rows(rows: list, key: str, origin: str) -> list[dict]:
    """A list's rows that are things on the site `key`: {"title", "link", "author", "text", "origin"}, each with a
    title and an address on the site other than its front page."""
    found = []
    for row in rows:
        link, title = str(row.get("link") or "").strip(), " ".join(str(row.get("title") or "").split())
        if title and urlsplit(link).scheme in ("http", "https") and urlsplit(link).path.strip("/") \
                and sites.key_of(link) == key:
            found.append({"title": title[:200], "link": link[:2000], "origin": origin,
                          "author": " ".join(str(row.get("author") or "").split())[:80],
                          "text": " ".join(str(row.get("text") or row.get("snippet") or "").split())[:200]})
    return found


def site_note(name: str, address: str, items: list, why: str, down: bool = False) -> str:
    """The app's note under what find_on_site gave: answer with the items; or, when they are few, why in one
    sentence (`down`: no search engine answered either) and an offer to open the site."""
    opening = f"open with name {address} and show true once they say yes"
    if len(items) >= SITE_FEW:
        return ("\n[Note from the app] Answer with these items themselves, the ones that best fit: as many as they "
                "asked for, or all there are, saying how many; two to four when they gave no number. Give each as "
                "[title](link) with a few words of your own on it; bring_find url with "
                "one of these links puts it as the card under your reply. Never describe kinds of things in general "
                "and never tell them to search the site themselves. Say only what the rows show; when you are not "
                f"sure the items fit, ask whether they want you to open {name} for them ({opening}).")
    cause = (f"{name}'s own pages were not read: {_SITE_UNREAD.get(why, 'its page did not load')}, so what is on "
             f"them is not known" if why else f"{name}'s own page gave little for it") + (
             "; the web search within the site could not be made, as no search engine answered" if down else "")
    return (f"\n[Note from the app] {cause}. Say so in one sentence, give what was found as [title](link), "
            f"and ask whether they want you to open {name} for them ({opening}). Never tell them to search it "
            "themselves, and never describe kinds of things in general instead.")


def ddg_region(country: str, lang: str, query: str) -> str:
    """DuckDuckGo's region (kl, duckduckgo.com/duckduckgo-help-pages/settings/params): "<country>-<chat language>" in
    ISO codes, as ddgs's engines split it; "wt-wt" (no region) without either, or for a query in none of the CJK
    scripts its chat language is written in [own choice: no region, not one country's]."""
    # The language's script from its own name (langs.NAMES), not from a list of languages.
    if not (country and lang) or (CJK.search(NAMES.get(lang, "")) and not CJK.search(query)):
        return "wt-wt"
    return f"{country.lower()}-{primary(lang)}"


def _part(args: dict) -> tuple[int, str]:
    """The section a page tool's call asks for (-1 for none) and the words it looks for."""
    part = args.get("section")
    return (part if isinstance(part, int) and not isinstance(part, bool) and part >= 0 else -1,
            " ".join(str(args.get("look_for") or "").split())[:200])


class WebSearch:
    """The search back end the agent holds as `agent.web`. The runtime folder and the chat's language are asked for
    at each search: the runtime folder follows the home (paths.runtime_of), and the person may change the language."""

    def __init__(self, runtime: Callable[[], Path], lang: Callable[[], str]):
        self._runtime = runtime
        self._lang = lang

    async def _search_rows(self, query: str, max_results: int = 6) -> list[dict]:
        """Up to `max_results` results as {"title", "url", "snippet"}: from the search API the person brought
        (Brave Search or Tavily), else, or when it answers nothing, from keyless DuckDuckGo in the person's
        region and the chat's language; SearchDown when neither took the search."""
        api, key = await asyncio.to_thread(search_api, paths.ROOT)
        results, answered = [], False
        if api:
            try:
                async with httpx.AsyncClient(timeout=20) as client:
                    results = await SEARCH_APIS[api](client, key, query, max_results)
                answered = True
            except Exception as e:
                logger.warning("[Agent] %s search failed (%d-char query): %s", api, len(query), e)
        if not results:
            try:
                results = [{"title": r.get("title"), "url": r.get("href"), "snippet": r.get("body")}
                           for r in await self._web_search_ddg(query, max_results)]
            except SearchDown:
                if not answered:
                    raise
        rows = []
        for r in results[:max_results]:
            title = " ".join(str(r.get("title") or "").split())
            snippet = " ".join(str(r.get("snippet") or "").split())
            url = str(r.get("url") or "").strip()
            if title or snippet:
                rows.append({"title": title[:200], "url": url[:2000], "snippet": snippet[:400]})
        return rows

    async def _web_search_ddg(self, query: str, max_results: int) -> list:
        """DuckDuckGo's (ddgs) results, [] when its engines found nothing, SearchDown when none of them took the
        search. They often answer nothing at random (measured 2026-11-19: 8 of 15 queries at the first try, 15 of 15
        within three tries), so an empty answer is asked again: the engines in the other order, then ddgs's own pick
        in no region."""
        heard: list[int] = []
        _HEARD.set(heard)
        DDGS = _ddgs()
        country = await asyncio.to_thread(situation.value, self._runtime(), "region")
        region = ddg_region(country, self._lang(), query)
        others = ", ".join(reversed(_DDG_BACKENDS.split(", ")))

        async def tried(where: str, backend: str) -> list:
            def text() -> list:
                return DDGS().text(query, region=where, max_results=max_results, backend=backend) or []
            try:
                return await asyncio.wait_for(asyncio.to_thread(text), 15)
            except Exception as e:
                logger.info("[Agent] web_search DDG found nothing (%d-char query, %s): %s", len(query), backend, e)
                return []
        rows = await tried(region, _DDG_BACKENDS)
        # Engines that could not be reached at all are not asked twice.
        rows = rows or (await tried(region, others) if heard else [])
        # Counted before the last try, which asks encyclopedias too: one of them finding nothing is no search.
        answered = httpx.codes.OK in heard
        rows = rows or await tried("wt-wt", "auto")
        if not rows:
            logger.warning("[Agent] web_search DDG found nothing (%d-char query), engines answered: %s", len(query), heard)
            if not answered:
                raise SearchDown
        return rows


async def web_tool(agent, name: str, args: dict, lookups) -> str:
    """One call of a web tool; what it found, fenced as external material."""
    from mibo.feed.sources import live  # noqa: PLC0415 start: off the engine and window paths
    if name == "web_search":
        query = " ".join(str(args.get("query") or "").split())[:200]
        if not query:
            return fence_search_results("(no query given)")
        lookups.doing("search", query)
        # Nothing found: the note below has the model search again in other words of its own choosing, as
        # a ReAct loop reformulates a query, rather than the app cutting words from it.
        try:
            rows = await agent.web._search_rows(query, _ROWS_A_SEARCH)
        except SearchDown:
            return lookup_need.UNSEARCHED + mcp_offer.elsewhere("The web could not be searched.")
        logger.info("[Agent] web_search (%d-char query) -> %d results", len(query), len(rows))
        for row in rows[:2]:
            lookups.source(row["title"], row["url"], read=False)
        return fence_search_results(
            f"Results for: {query}\n" + ("\n".join(f"- {r['title']} ({r['url']})\n  {r['snippet']}"
                                                     for r in rows) or "(nothing found)")) + lookup_need.after_search(
            bool(rows), [query]) + ("" if rows else mcp_offer.elsewhere("Nothing was found on the web."))
    if name == FIND_PICTURES:
        return await _pictures(agent, args, lookups)
    if name == "read_page":
        url = str(args.get("url") or "").strip()
        lookups.doing("read", site_name(url) if url.startswith(("http://", "https://")) else url[:80])
        listed = await live.read(url)
        if listed:
            # A hot list's own page: its rows from the site's API, in the list's order.
            logger.info("[Agent] read_page %s -> a list of %d chars", site_name(url), len(listed))
            lookups.source(site_name(url), url, read=True)
            today.read_in_chat(agent, url, site_name(url), listed, time.time())
            return fence_pages(listed)
        page = await _read_for_chat(agent, url)
        if page is None:
            logger.info("[Agent] read_page %s -> not read", site_name(url))
            return (fence_pages(f"{url[:300]}\n(this page could not be read from here)") + lookup_need.UNREAD
                    + mcp_offer.elsewhere("This page could not be read from this computer.", mcp_offer.ADDRESS,
                                          "an address"))
        title, text, final, links, etag = page
        if etag is not None:
            lookups.looked(name, {"url": url}, text, etag)
        logger.info("[Agent] read_page %s -> %d chars", site_name(final), len(text))
        lookups.source(title or site_name(final), final, read=True)
        # The page's links are given as its words are (safety/given.py), though the model reads only its words.
        lookups.took("\n".join(links), [url, final])
        today.read_in_chat(agent, final, title, text, time.time())
        from mibo.web import pagetext  # noqa: PLC0415 start: off the window path
        fitted, note = pagetext.give(text, lookups.said, page_room(agent) - pagetext.tokens(f"{title}\n{final}"),
                                    *_part(args))
        return fence_pages(f"{title}\n{final}\n\n{fitted}\n\n({note})")
    return await _find_on_site(agent, args, lookups)


async def _pictures(agent, args: dict, lookups) -> str:
    """Pictures that may be used, saved in the chat's scratch folder, and one sheet of them all to choose by."""
    from mibo.shell import scratch  # noqa: PLC0415 start
    from mibo.shell import tool as shell_tool  # noqa: PLC0415 start
    from mibo.web import pictures  # noqa: PLC0415 start
    query, count = " ".join(str(args.get("query") or "").split())[:200], args.get("count")
    if not query:
        return "(no query given)"
    lookups.doing("search", query)
    try:
        rows = await pictures.found(query, max(1, min(count, 12)) if isinstance(count, int) and not isinstance(count, bool) else 6)
    except ConnectionError:
        return "(the picture collections could not be reached: go on without, draw one yourself, or ask them for a picture)"
    if not rows:
        return f"(no picture found for {query!r}: try other or fewer words, in English)"
    here = await asyncio.to_thread(scratch.made, paths.runtime_of(agent).parent, lookups.conversation)
    lines, called = [], "-".join(re.findall(r"[^\W_]+", query))[:40]
    for n, row in enumerate(rows, 1):
        name = f"{called}-{n}{row['ending']}"
        await asyncio.to_thread(Path(here, name).write_bytes, row["data"])
        lines.append(f"- {name} ({row['size'][0]} x {row['size'][1]}): {row['title'][:120]}\n  by {row['by'][:80] or 'unknown'}, {row['licence']}, {row['page']}")
    logger.info("[Agent] find_pictures (%d-char query) -> %d", len(query), len(rows))
    sheet = await asyncio.to_thread(pictures.sheet, rows)
    seen = await shell_tool._shown(agent, [sheet], lookups) if shell_tool._can_look(agent) else ""
    return (fence_search_results(f"Saved in {here}, in the order of the sheet, row by row:\n" + "\n".join(lines))
            + "\nName author and licence where you use one, and that it was changed if it was." + (
                f" One sheet of them all:{seen}" if seen else ""))


async def _find_on_site(agent, args: dict, lookups) -> str:
    """find_on_site: the things on a site they named. Its own page first, read signed out (its search for the words when
    the app knows its address, else what it shows now), then a web search within the site for the words; each item is a
    source of the reply, which bring_find url can make the card. A sign-in or a check the site shows is never gone round:
    the note says why and has the model offer to open the site."""
    from mibo.web import fetch  # noqa: PLC0415 start: off the engine path
    runtime = today.runtime_of(agent)
    place = platform(runtime, args.get("site"))
    if not place:
        return "Error: site takes the site as they named it (TikTok, YouTube) or its web address (youtube.com)"
    words = " ".join(str(args.get("words") or "").split())[:100]
    lookups.doing("search", f"{place['name']} {words}".strip())
    searched = bool(place["search"] and words)
    address = place["search"].replace("{q}", quote(words)) if searched else place["list"]
    rows, why = await fetch.listed(agent, address, runtime)
    items, down = _site_rows(rows, place["key"], "its search page" if searched
                             else "its front page, what it shows now"), False
    if words and len(items) < SITE_ITEMS:
        try:
            rows = await agent.web._search_rows(f"site:{place['key']} {words}", _ROWS_A_SEARCH)
        except SearchDown:
            rows, down = [], True
        items += _site_rows([{"link": r["url"], "title": r["title"], "text": r["snippet"]} for r in rows],
                            place["key"], "a web search within the site")
    unique: dict = {}
    for item in items:
        unique.setdefault(item["link"], item)
    items = list(unique.values())[:SITE_MOST]
    logger.info("[Agent] find_on_site %s (%d-char words) -> %d items%s", place["key"], len(words), len(items),
                f", own page not read ({why})" if why else "")
    for item in items:
        lookups.source(item["title"], item["link"], read=True)
        # bring_find url may make it the card (findtool.bring).
        lookups._read[-1]["found"] = True
    listed = "\n".join(f"{n}. {item['title']}" + (f" | {item['author']}" if item["author"] else "")
                       + f" ({item['link']})"
                       + (f"\n   from {item['origin']}" + (f": {item['text']}" if item["text"] else "")
                          if n <= SITE_ITEMS else "")
                       for n, item in enumerate(items, 1))
    return fence_pages(f"{place['name']} ({place['key']}), for: {words or 'what it shows now'}\n\n"
                       + (listed or "(nothing found)")) + site_note(place["name"], address, items, why, down)


def page_room(agent) -> int:
    """Estimated tokens of page one tool result may carry, within one result's share of the turn, so a long page comes
    as its outline and matching lines rather than cut blind, and is not cut again when the turn is fitted."""
    from mibo.web import pagetext  # noqa: PLC0415 start: off the window path
    url = agent.models.endpoint_for(agent.llm_dm_model)[0]
    plan = agent.models.budget(url, agent.llm_dm_model)
    return int(min(pagetext.room(plan), plan.result) / context.ratio(agent.models, url, agent.llm_dm_model)) - pagetext.FRAME


async def _read_for_chat(agent, url: str):
    """A public page (web/fetch.Page): fetched plainly, and read again rendered in the visitor browser when the fetch
    is thin; None when it cannot or may not be read."""
    from mibo.web import fetch  # noqa: PLC0415 start: off the engine path
    if len(url) > 4096 or urlsplit(url).scheme not in ("http", "https"):
        return None
    return await fetch.for_chat(agent, url)
