"""Hot lists are read when the model reads their page: read_page of a list's own page answers with the list's rows
from its site's API, in the list's order; any other address, and a list page whose API gives nothing, is read as a
page. Nothing is read for a list before the model is first asked, whatever the message says. A keyless search asks in
the person's region and the chat's language. The API and the search engines are stand-ins: nothing is reached."""
from __future__ import annotations

import asyncio

import httpx
import pytest
from harness.character import agent_of
from harness.model import call, say

from mibo.engine import search
from mibo.feed import today
from mibo.feed.sources import live
from mibo.store import situation
from mibo.web import fetch

HOT = "https://www.zhihu.com/hot"
QUESTIONS = [(101, "Why do cats knock things off tables?", "Curiosity, play and attention."),
             (102, "Is a sourdough starter worth keeping?", "")]


@pytest.fixture
def api(monkeypatch):
    """Zhihu's hot list API as a stand-in, answering `status`; the addresses it was asked, in order."""
    asked: list = []
    answer = {"status": 200}

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        if answer["status"] != 200:
            return httpx.Response(answer["status"])
        return httpx.Response(200, json={"data": [
            {"target": {"id": ident, "title": title, "excerpt": excerpt}} for ident, title, excerpt in QUESTIONS]})

    monkeypatch.setattr(live, "client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    return asked, answer


def test_reading_a_hot_lists_page_gives_its_rows_from_the_sites_api_in_order(turn, api):
    asked, _ = api
    done = turn("知乎热榜上有什么", call("read_page", url=HOT), say("Two questions lead it."))  # copy: voice
    got = done.result_of(done.calls()[0]["id"])
    assert "Zhihu hot list (https://www.zhihu.com/hot), read just now, in its order:" in got
    assert "1. Why do cats knock things off tables? — Curiosity, play and attention." in got
    assert "2. Is a sourdough starter worth keeping?\n" in got
    assert asked == ["https://api.zhihu.com/topstory/hot-list?limit=30"]
    assert [s["url"] for s in done.sources] == [HOT]


def test_the_page_address_with_a_trailing_slash_is_the_same_list_and_another_address_is_none(api):
    asked, _ = api
    assert asyncio.run(live.read(HOT + "/")).startswith("Zhihu hot list")
    assert asyncio.run(live.read("https://www.zhihu.com/question/101")) is None
    assert len(asked) == 1


def test_any_other_page_is_read_as_a_page_and_the_api_is_not_asked(turn, site, api):
    asked, _ = api
    done = turn("What does this page say?", call("read_page", url=f"{site.url}/og"), say("Tide pools."))
    assert "tide pools" in done.result_of(done.calls()[0]["id"]) and asked == []


def test_a_list_page_whose_api_gives_nothing_is_read_as_its_page(turn, api, monkeypatch):
    asked, answer = api
    answer["status"] = 503
    read = []

    async def for_chat(agent, url, wants_list=False):
        read.append((url, wants_list))
        return fetch.Page("Zhihu", "The page itself, read plainly.", url, [])
    monkeypatch.setattr(fetch, "for_chat", for_chat)
    done = turn("知乎热榜上有什么", call("read_page", url=HOT), say("The page was read."))  # copy: voice
    assert "The page itself, read plainly." in done.result_of(done.calls()[0]["id"])
    assert len(asked) == 1 and read == [(HOT, False)]


def test_nothing_is_read_for_a_list_before_the_model_is_first_asked(turn, api):
    asked, _ = api
    done = turn("知乎热榜上有什么", say("Shall I read the list?"))  # copy: voice
    assert done.calls() == [] and asked == []


@pytest.mark.parametrize(("country", "lang", "query", "region"), [
    ("CN", "zh", "人工智能新闻", "cn-zh"),  # copy: voice
    ("CN", "zh", "rust async runtime", "wt-wt"),
    ("JP", "ja", "すし 東京", "jp-ja"),  # copy: voice
    ("BR", "pt-BR", "previsão do tempo", "br-pt"),
    ("DE", "en", "weather tomorrow", "de-en"),
    ("RU", "ru", "weather tomorrow", "ru-ru"),
    ("", "en", "weather tomorrow", "wt-wt"),
    ("FR", "", "météo", "wt-wt"),
])
def test_the_search_region_is_the_persons_country_and_the_chats_language(country, lang, query, region):
    assert search.ddg_region(country, lang, query) == region


def test_a_keyless_search_asks_in_the_region_the_app_holds_for_the_person(app, monkeypatch):
    agent = agent_of(app)
    situation.set_value(today.runtime_of(agent), "region", "FR")
    monkeypatch.setattr(agent, "chat_lang", "fr")
    regions = []

    class Engines:
        def text(self, query, region, max_results, backend):
            regions.append(region)
            return [{"title": "Météo", "href": "https://meteo.example/", "body": "Demain"}]
    monkeypatch.setattr(search, "_ddgs", lambda: Engines)
    assert asyncio.run(agent.web._web_search_ddg("météo demain", 3))[0]["title"] == "Météo"
    assert regions == ["fr-fr"]
