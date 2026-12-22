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
from mibo.model import context, turns
from mibo.safety import given
from mibo.store import paths, secretstore, situation
from mibo.store.situation import primary
from mibo.text.langs import NAMES
from mibo.text.textproc import CJK, fence_pages, fence_search_results
from mibo.web import browsed, signin, sites

# Connecting a site they name: its sign-in in the app's browser, as the Connections page's “Sign in” (web/connect.py).
from mibo.web import connect as _connect
from mibo.web import read as reading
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
        "name": "read_with_their_session",
        "description": (
            "Read one address as they see it signed in, out of sight in the app's browser: their own feed or "
            "orders on a site (\"my Instagram home feed\"), which a web search never reaches. A sign-in the site asks for "
            "comes up for them and the read goes on after. Read only; public pages are read_page's."),
        "parameters": {"type": "object", "properties": {
            "url": {"type": "string", "description": "the full http(s) address, such as the site's home page"},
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
    {"type": "function", "function": {
        "name": "pages_they_read",
        "description": (
            "The pages they read lately in the app's browser, newest first, with how long they stayed: when "
            "they refer to something they read or watched there."),
        "parameters": {"type": "object", "properties": {
            "n": {"type": "integer", "description": "how many, up to 30"}}, "required": []}}},
]
# Search rows one call hands the model. A page's words go through web/pagetext.py: whole when they fit the reply
# model's room, else its outline and the lines that match.
_ROWS_A_SEARCH = 6
# What a read with the person's session can answer instead of a page.
_SESSION_ERRORS = {
    "off": "(they turned off letting you use their browsing; say so)",
    "no_app": "(the app window with its browser is not open)",
    "not_web": "(not a web address)",
    "sign_in_page": "(that is a sign-in page: never read)",
    "wall": "(that site showed a check or a sign-in lately; it is left alone for a while: do not read it another way)",
    "host_day_cap": "(enough reads of that site today: do not read it another way)",
    "sign_in": "(the site wants them to sign in again in the app's browser: tell them)",
    "verification": "(the site asked for a check (a CAPTCHA or a verification): that is theirs to do, in the "
                    "app's browser; tell them, and do not go round it)",
    "sign_in_overlay": "(the site covered the page with a sign-in: they need to sign in in the app's browser)",
    "error": "(the page did not load)",
    "dead": "(that page no longer exists on the site)",
    "empty": "(the page showed nothing to read)",
    "failed": "(the page could not be read)",
}
# After any page that was not read: an unread page answers nothing about what is on it.
NOT_READ = " Nothing of that page was read, so what they asked about it is not known."


def _page_words(page: dict, question: str, room: int, args: dict) -> str:
    """A page from the app's browser as the model reads it: title, address, then its rows, or its text through
    web/pagetext.py (whole when it fits `room` tokens, else the section `args` names or the outline and the lines
    that match `question` and `args`' look_for), with a note of what was given."""
    from mibo.web import pagetext  # noqa: PLC0415 start: off the window path
    rows = page.get("rows") or []
    listed = "\n".join(f"{n}. " + " | ".join(str(row.get(k)) for k in ("title", "author", "time") if row.get(k))
                       + (f" ({row['link']})" if row.get("link") else "")
                       for n, row in enumerate(rows[:30], 1))
    if listed:
        return f"{page.get('title', '')}\n{page['url']}\n\n{listed}"
    body = "\n\n".join(t for t in (page.get("description"), page.get("text")) if t)
    fitted, note = pagetext.give(body, question, room - pagetext.tokens(f"{page.get('title', '')}\n{page['url']}"),
                                *_part(args))
    return f"{page.get('title', '')}\n{page['url']}\n\n{fitted}\n\n({note})"


# Items of one find_on_site, the site's own list first: how many come with their words, and fewer than which a web search
# is added; the most it gives, so that a list they ask for (a top ten) is there [own choice]; and fewer than which the
# find is thin.
SITE_ITEMS, SITE_MOST, SITE_FEW = 8, 20, 3
# Why a site's own page gave no items, as the note under them says it.
_SITE_UNREAD = {
    "off": "they turned off letting you use the app's browser",
    "no_app": "the app window with its browser is not open",
    "chose": "they turned off your reading this site on your own",
    "host_day_cap": "it was read enough times today",
    "sign_in": "it asks them to sign in", "sign_in_overlay": "it asks them to sign in",
    "sign_in_page": "it asks them to sign in", "wall": "it showed a sign-in or a check lately",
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
        title, text, final, links = page
        logger.info("[Agent] read_page %s -> %d chars", site_name(final), len(text))
        lookups.source(title or site_name(final), final, read=True)
        # The page's links are given as its words are (safety/given.py), though the model reads only its words.
        lookups.took("\n".join(links), [url, final])
        today.read_in_chat(agent, final, title, text, time.time())
        from mibo.web import pagetext  # noqa: PLC0415 start: off the window path
        fitted, note = pagetext.give(text, lookups.said, page_room(agent) - pagetext.tokens(f"{title}\n{final}"),
                                    *_part(args))
        return fence_pages(f"{title}\n{final}\n\n{fitted}\n\n({note})")
    # The rest reach the app's own browser: their time is not the turn's.
    lookups.away_since = time.monotonic()
    try:
        return await _browser_tool(agent, name, args, lookups)
    finally:
        lookups.away_s, lookups.away_since = lookups.away(), None


async def _browser_tool(agent, name: str, args: dict, lookups) -> str:
    """The app's own browser: a page read signed in, the pages read lately, or a site's sign-in. Page words come
    back fenced as external material."""
    home = today.runtime_of(agent).parent
    if name == "read_with_their_session":
        url = str(args.get("url") or "").strip()
        if not url.startswith(("http://", "https://")):
            return "(give a full http(s) address)"
        if not signin.chose(home / "runtime" / "desktop", url, "task"):
            return "(they turned off your reading this site on your own; ask them, do not read it another way)"
        lookups.doing("read", site_name(url))
        page = await _read_signed(agent, home, url)
        if page.get("error") in (*signin.WAITED, "wall") and not turns.run_of():
            # A sign-in first: the page comes to the pane, they sign in, and it is read again.
            page = await signin.read_after(home, url, lookups.said, page)
        if page.get("error"):
            logger.info("[Agent] read_with_their_session %s -> %s", site_name(url), page["error"])
            return _SESSION_ERRORS.get(page["error"], f"(not read: {page['error']})") + NOT_READ
        lookups.source(page.get("title") or site_name(page["url"]), page["url"], read=True)
        return fence_pages(_page_words(page, lookups.said, page_room(agent), args))
    if name == FIND_ON_SITE:
        return await _find_on_site(agent, home, args, lookups)
    if name == "pages_they_read":
        lookups.doing("pages")
        rows = await asyncio.to_thread(browsed.recent_pages, home, max(1, min(int(args.get("n") or 15), 30)))
        if not rows:
            return "(no pages read lately in the app's browser, or sharing is off)"
        return fence_pages("\n".join(
            f"- {row.get('title') or row['url']} ({row['url']}) "
            f"{time.strftime('%m-%d %H:%M', time.localtime(row.get('at') or 0))}, {round(row.get('s') or 0)} s"
            + "".join(f"\n    · {r.get('title', '')}" for r in row.get("rows") or [])
            for row in rows))
    lookups.doing("operate", str(args.get("site") or "")[:80])
    place = _connect.place(str(args.get("site") or ""))
    if place and not signin.find(str(args.get("site") or "")):
        # An address it wrote, not a site the app knows by name: opened in the pane as any address it writes.
        refusal = await given.opens(agent, place["url"], lookups)
        if refusal:
            return refusal
    return await _connect.use(home, args, agent.chat_lang)


async def _read_signed(agent, home, url: str) -> dict:
    """`url` read with their session in the app's browser (browsed.read_signed_in). A page too bare for its
    structure to tell comes with its words ("suspect", signedread.Reader.read): the turn's model reads them
    (web/pagejudge.py), and a sign-in or a check it sees there is the read's error; the site is then left
    alone for a while, as after a wall the read itself met (browsed.Pace)."""
    page = await asyncio.to_thread(browsed.read_signed_in, home, url)
    seen = page.get("suspect")
    wall = await reading.judged(seen, reading.asker(agent)) if seen else ""
    if not wall:
        return {name: value for name, value in page.items() if name != "suspect"}
    browsed.Pace(home / "runtime" / "desktop").done(url, wall)
    return {"error": wall}


async def _find_on_site(agent, home, args: dict, lookups) -> str:
    """find_on_site: the things on a site they named. Its own page first, read in the app's browser with their
    session (its search for the words when the app knows its address, else what it shows now), then a web
    search within the site for the words; each item is a source of the reply, which bring_find url can make
    the card. A sign-in or a check the site shows is never gone round: the note says why and has the model
    offer to open the site."""
    place = platform(home / "runtime", args.get("site"))
    if not place:
        return "Error: site takes the site as they named it (TikTok, YouTube) or its web address (youtube.com)"
    words = " ".join(str(args.get("words") or "").split())[:100]
    lookups.doing("search", f"{place['name']} {words}".strip())
    searched = bool(place["search"] and words)
    address = place["search"].replace("{q}", quote(words)) if searched else place["list"]
    items, why, down = [], "chose", False
    if signin.chose(home / "runtime" / "desktop", address, "task"):
        page = await _read_signed(agent, home, address)
        why = page.get("error", "")
        items = _site_rows(page.get("rows") or [], place["key"], "its search page" if searched
                           else "its front page, what it shows now") if not why else []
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


async def _read_for_chat(agent, url: str) -> tuple[str, str, str, list[str]] | None:
    """(title, readable text, final address, its links) of a public page (web/fetch.py): fetched plainly, and
    read again rendered in the visitor browser when the fetch is thin; None when it cannot or may not be read."""
    from mibo.web import fetch  # noqa: PLC0415 start: off the engine path
    if len(url) > 4096 or urlsplit(url).scheme not in ("http", "https"):
        return None
    return await fetch.for_chat(agent, url)
