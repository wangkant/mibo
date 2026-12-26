"""A web search no engine took is never told as a search that found nothing: the model hears that the search could not be
made, on a computer with no connection and where every engine refuses alike, and on a site they name too. Only a search
that an engine or their own service answered with nothing says that nothing was found. The engines are ddgs's own;
the client that carries their requests is a stand-in, so nothing is reached."""
from __future__ import annotations

from collections import Counter
from types import SimpleNamespace
from urllib.parse import urlsplit

import primp
import pytest
from harness.model import call, say

from mibo.engine import mcp_offer, search
from mibo.web import fetch

ENCYCLOPEDIAS = ("wikipedia.org", "grokipedia.com")


@pytest.fixture
def engines(monkeypatch):
    """What each host answers a search engine's request with: `status` (None: it cannot be reached), an encyclopedia
    always with nothing; `asked` holds the hosts in order."""
    stand = SimpleNamespace(status=None, asked=[])

    class Client:
        def __init__(self, **options) -> None:
            pass

        def headers_update(self, headers) -> None:
            pass

        def request(self, method, url, **options):
            host = urlsplit(url).hostname
            stand.asked.append(host)
            if host.endswith(ENCYCLOPEDIAS):
                return SimpleNamespace(status_code=200, content=b"[]", text='["", [], [], []]')
            if stand.status is None:
                raise OSError("no route to host")
            return SimpleNamespace(status_code=stand.status, content=b"", text="<html><body><p>-</p></body></html>")

    monkeypatch.setattr(primp, "Client", Client)
    return stand


def _searched(turn, name: str = "web_search", **args) -> str:
    done = turn("What is the weather in Tokyo?", call(name, **(args or {"query": "weather Tokyo"})), say("Hm."))
    return done.result_of(done.calls()[0]["id"])


@pytest.mark.parametrize("status", [None, 403, 429])
def test_a_search_no_engine_took_is_not_told_as_one_that_found_nothing(turn, engines, status):
    engines.status = status
    got = _searched(turn)
    assert "The search could not be made" in got and "privacy/search-key" in got
    assert "Do not search again" in got and "found" not in got.lower()


def test_engines_that_cannot_be_reached_are_not_asked_twice(turn, engines):
    _searched(turn)
    # In the first try and in the last, which asks every engine.
    assert engines.asked and max(Counter(engines.asked).values()) <= 2


def test_a_search_that_was_answered_with_nothing_says_that_nothing_was_found(turn, engines):
    engines.status = 200
    got = _searched(turn)
    assert "Nothing was found for: weather Tokyo" in got and "could not be made" not in got


@pytest.mark.parametrize(("answers", "said"), [(True, "Nothing was found for"), (False, "The search could not be made")])
def test_their_own_search_service_that_answers_with_nothing_has_made_the_search(turn, engines, monkeypatch, answers, said):
    async def service(client, key, query, count):
        if not answers:
            raise OSError("the key is used up")
        return []
    monkeypatch.setitem(search.SEARCH_APIS, "brave", service)
    monkeypatch.setattr(search, "search_api", lambda home: ("brave", "k"))
    assert said in _searched(turn)


def test_a_site_whose_search_could_not_be_made_says_so_beside_why_its_page_was_not_read(turn, engines, monkeypatch):
    async def unread(agent, url, runtime):
        return [], "error"
    monkeypatch.setattr(fetch, "listed", unread)
    got = _searched(turn, "find_on_site", site="YouTube", words="baking")
    assert "own pages were not read" in got and "the web search within the site could not be made" in got


def test_the_note_after_a_search_leaves_a_skills_linked_sources_in_the_reply(turn, monkeypatch):
    async def rows(self, query, max_results=6):
        return [{"title": "Tokyo", "url": "https://weather.example/tokyo", "snippet": "12 degrees"}]
    monkeypatch.setattr(search.WebSearch, "_search_rows", rows)
    got = _searched(turn)
    assert "a [title](link) only where a skill or their message asks" in got and "no web addresses" not in got


def test_a_server_they_connected_is_named_when_no_search_can_be_made(turn, engines, monkeypatch):
    monkeypatch.setattr(mcp_offer, "servers", lambda: ["finder"])
    got = _searched(turn)
    assert "The search could not be made" in got and "A server they connected may hold it" in got and "finder" in got
