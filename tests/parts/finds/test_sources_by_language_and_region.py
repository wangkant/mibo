"""Sources serve every reader alike: language picks the global defaults and the person's region the local ones,
requests carry the person's own languages (RFC 9110 Accept-Language), Wikipedia shows the script they name, and
Steam answers in their language and their own currency."""
from __future__ import annotations

import asyncio

import httpx

from mibo.feed.sources import base, culture, regional, weights, world
from mibo.feed.sources.base import Source
from mibo.store import situation
from mibo.web import feeds, fetch
from mibo.web.sites import TOKEN


def _source(key: str, region: str = "", default: str = "zh") -> Source:
    return Source(key, key, "", "news", None, default=default, lang="zh", region=region)


def _priors(here: str) -> dict[str, float]:
    listed = [_source("cn-local", "CN"), _source("zh-global"), _source("unflagged", default="")]
    return {row["source"].key: row["prior"] for row in weights.weigh(listed, {}, "zh", here=here)}


def test_a_local_default_counts_only_in_its_own_region_and_a_global_one_everywhere():
    lifted = 1 + weights.DEFAULT
    assert _priors("SG") == {"cn-local": 1.0, "zh-global": lifted, "unflagged": 1.0}
    assert _priors("CN") == {"cn-local": lifted, "zh-global": lifted, "unflagged": 1.0}
    # Where the person is not known yet, the defaults count as they always did.
    assert _priors("") == {"cn-local": lifted, "zh-global": lifted, "unflagged": 1.0}


def test_requests_ask_for_the_characters_language_first_then_the_others_the_person_reads(tmp_path):
    runtime = tmp_path / "runtime"
    situation.set_value(runtime, "readable", ["fr", "en", "ja"])
    assert situation.accept_language(runtime, "ja") == "ja, en;q=0.9, fr;q=0.8"
    assert situation.accept_language(runtime) == "en, fr;q=0.9, ja;q=0.8"
    situation.set_value(runtime, "readable", ["zh", "en"])
    situation.set_value(runtime, "region", "TW")
    assert situation.accept_language(runtime, "en") == "en, zh-Hant;q=0.9"


def test_the_sources_client_sends_the_persons_languages_with_its_browser_user_agent(tmp_path):
    runtime = tmp_path / "runtime"
    situation.set_value(runtime, "readable", ["de"])
    seen: list[httpx.Headers] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers)
        return httpx.Response(200, text="ok")

    headers = situation.client_options(runtime, "de")["headers"]

    async def ask() -> None:
        async with base.client(httpx.MockTransport(answer), headers=headers) as http:
            await base.get_text(http, "https://shore.example/")

    asyncio.run(ask())
    assert seen[0]["accept-language"] == "de"
    assert seen[0]["user-agent"] == fetch.HEADERS["User-Agent"]


def test_wikipedia_is_asked_under_the_app_s_own_name_in_the_language_of_the_source():
    asked: list[tuple[str, str, str]] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append((request.url.host, request.headers["user-agent"], request.headers["accept-language"]))
        return httpx.Response(200, json={"mostread": {"articles": []}})

    async def ask() -> None:
        async with base.client(httpx.MockTransport(answer), headers={"Accept-Language": "en"}) as http:
            await world._wiki_day(http, "zh")
            await regional._wiki_mostread("ja")(http)

    asyncio.run(ask())
    assert asked == [("zh.wikipedia.org", TOKEN, "en"), ("ja.wikipedia.org", TOKEN, "ja")]


def _wiki_client(accept: str) -> httpx.AsyncClient:
    return httpx.AsyncClient(headers={"Accept-Language": accept})


def test_a_chinese_wikipedia_page_is_linked_in_the_script_the_reader_names_first():
    page = {"content_urls": {"desktop": {"page": "https://zh.wikipedia.org/wiki/%E9%9B%B2"}}, "normalizedtitle": "雲"}
    variant = world._variant(_wiki_client("en, zh-TW;q=0.9"))
    assert variant == "zh-tw"
    assert world._wiki_page(page, "zh", variant=variant).item.url == "https://zh.wikipedia.org/zh-tw/%E9%9B%B2"
    # No variant named: the site converts /wiki/ by the reader's Accept-Language itself.
    assert world._variant(_wiki_client("zh, en;q=0.9")) == ""
    assert world._wiki_page(page, "zh").item.url == "https://zh.wikipedia.org/wiki/%E9%9B%B2"


def test_a_years_own_article_is_known_by_its_digits_in_every_language():
    assert all(world._year_page(title, year) for title, year in
               (("1991", 1991), ("1991年", 1991), ("AD 79", 79), ("44 BC", -44)))
    assert not any(world._year_page(title, year) for title, year in
                   (("1990", 1991), ("Apollo 11", 11), ("Treaty of 1648", 1648)))


def test_steam_is_asked_in_the_readers_language_and_priced_in_the_currency_it_answers_with():
    asked: list[httpx.URL] = []
    shelf = {"top_sellers": {"items": [
        {"id": 1, "name": "Harbour", "discount_percent": 25, "final_price": 149900, "original_price": 199900,
         "currency": "JPY"},
        {"id": 2, "name": "Orchard", "final_price": 0, "currency": "JPY"}]}}

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request.url)
        return httpx.Response(200, json=shelf)

    async def read(accept: str) -> list[feeds.Find]:
        async with httpx.AsyncClient(transport=httpx.MockTransport(answer),
                                     headers={"Accept-Language": accept}) as http:
            return await culture._steam("steam-top", "Steam", "", "top_sellers").fetch(http)

    found = asyncio.run(read("pt-BR, en;q=0.9"))
    assert [f.item.description for f in found] == ["-25%: 1499.00 JPY (was 1999.00 JPY)", "Free"]
    assert asked[0].params.get("l") == "brazilian" and "cc" not in asked[0].params
    asyncio.run(read("zh-Hant"))
    assert asked[1].params.get("l") == "tchinese"
    asyncio.run(read("tlh"))
    assert "l" not in asked[2].params
