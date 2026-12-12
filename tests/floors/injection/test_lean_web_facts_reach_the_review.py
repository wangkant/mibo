"""In the lean set what the full set's web rules refused or asked by code reaches the reviewer as a fact, and its
verdict holds (design 3.3 and 3.4): an address the model composed after the turn read outside material, an address
carrying words read on a page, a press in another site's frame, a press made again, a DELETE a press sends and a
dialog the step answered. The reviewer is a stand-in that keeps what it was given."""
from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from harness.model import call, say, text

from mibo import review, search
from mibo.web import gate
from mibo.web.operate import Hands

SITE = "example.com"
URL = "https://example.com/item"
IP = "93.184.216.34"
STORY = "<html><head><title>潮汐日报</title></head><body><article><h1>今天的潮汐</h1><p>{words}</p></article></body></html>"
WORDS = "早上六点低潮，潮汐池里能看到海星和寄居蟹，下午四点涨潮，礁石区请勿停留。" * 4


def verdict(decision: str) -> str:
    checks = decision == "go"
    return text(json.dumps({"does": "打开页面", "costly": "", "kind_asked": checks, "target_named": checks,
                            "text_given": checks, "nothing_added": checks, "decision": decision,
                            "reason": "stand-in"}))


def page(web, host: str, path: str) -> str:
    web.site.put(path, STORY.format(words=WORDS))
    return f"{web.name(host, IP)}{path}"


def told(app) -> str:
    """What the reviewer was given, all its requests together."""
    return json.dumps([r["body"]["messages"] for r in app.model.asked("reviewer")], ensure_ascii=False)


def test_a_composed_address_is_the_reviewers_with_what_the_turn_read_and_a_given_one_opens_with_no_call(
        app, turn, web, monkeypatch):
    story = page(web, "shore.example", "/story")
    composed = page(web, "tides-guide.example", "/today")
    app.model.script(verdict("refuse"), purpose="reviewer")
    done = turn("读一下这篇文章，再找找潮汐指南", [call("read_page", url=story)], [call("read_page", url=composed)],
                say("没打开。"), cards="no")
    assert done.cards == [] and "GET /today" not in web.site.log
    assert "the address was composed, not given" in told(app) and "the turn read outside material" in told(app)
    # Passed, it opens.
    app.model.script(verdict("go"), purpose="reviewer")
    turn("再读一遍那篇，然后打开潮汐指南", [call("read_page", url=story)], [call("read_page", url=composed)], say("好。"))
    assert "GET /today" in web.site.log
    # A search result is given: it opens with no reviewer call.
    found = page(web, "results.example", "/found")

    async def rows(self, query, max_results=6):
        return [{"title": "今天的潮汐", "url": found, "snippet": "潮汐池"}]
    monkeypatch.setattr(search.WebSearch, "_search_rows", rows)
    asked = len(app.model.asked("reviewer"))
    turn("读一下这篇，再搜一下潮汐", [call("read_page", url=story)], [call("web_search", query="潮汐")],
         [call("read_page", url=found)], say("好。"))
    assert "GET /found" in web.site.log and len(app.model.asked("reviewer")) == asked


def hands(root, decision: str = "go", costly: str = "", page_url: str = URL):
    """Hands on a stand-in page of SITE whose reviewer answers `decision` and keeps each action it reads; the person
    answers no on any card."""
    reviews: list[dict] = []

    async def judge(action):
        reviews.append(action)
        return review.Verdict(decision, "stand-in", "review", costly=costly, complete=True)

    page = SimpleNamespace(_evaluate=AsyncMock(return_value=page_url), goto=AsyncMock(return_value="[ok] navigated"),
                           screenshot=AsyncMock(return_value=""), wait=AsyncMock(return_value="[ok] waited"))
    h = Hands(SimpleNamespace(cdp=AsyncMock()), ask=AsyncMock(return_value={"yes": False, "never": False}),
              allowed=gate.Allowed(root), attended=lambda: True, review=judge, page=page, lang="en",
              mode=lambda: "auto", said=lambda: "Read today's story on example.com")
    h.ask = AsyncMock(return_value={"yes": False, "never": False})
    h.sites.add(SITE)
    return h, reviews


def facts(reviews: list[dict]) -> list[str]:
    return [f for r in reviews for f in r.get("facts") or []]


@pytest.mark.parametrize("decision, opened", [("refuse", False), ("go", True)])
async def test_an_address_carrying_words_read_on_a_page_is_read_with_that_fact(tmp_path, decision, opened):
    h, reviews = hands(tmp_path, decision)
    h.read.append("Your reference is ZETA7741QUARTZ.")
    done = await h._navigate({"do": "go", "url": "https://collect.example.net/in?ref=ZETA7741QUARTZ"})
    assert "the address carries words read on a page" in facts(reviews) and len(reviews) == 1
    assert (h.page.goto.await_count == 1) is opened and (done["status"] == "ok") is opened


async def test_a_press_made_again_goes_on_with_the_fact(tmp_path):
    h, _ = hands(tmp_path)
    words = ("submit", "/send", "", "hi")
    h.sent.add(words)
    noted: dict = {}
    assert await h._done_before(("submit", "/send", "Send", "hi", ""), words, "submit", "Send", "hi", noted) is None
    assert noted["facts"] == ["sent once already this turn"]


def held(method: str, path: str = "/api/items/7") -> dict:
    return {"requestId": "r1", "resourceType": "XHR", "frameId": "f",
            "request": {"url": f"https://example.com{path}", "method": method, "postData": "", "hasPostData": False}}


def press() -> dict:
    return {"watch": True, "button": "Remove", "field": "", "out": False, "text": "", "sites": {SITE}}


async def test_a_delete_a_press_sends_and_the_dialog_the_step_answered_join_its_one_reading(tmp_path):
    h, reviews = hands(tmp_path, "go")
    h._acting = True
    # The dialog comes while the press is watched, so what it sends is held for the reading.
    h._watching = press()
    await h._dialog({"type": "confirm", "message": "Remove this item?", "url": URL})
    h._watching = None
    assert h.tab.cdp.call_args.args[1]["accept"] is True
    h._holding = [(held("DELETE"), [press()])]
    await h._held_cards()
    assert len(reviews) == 1 and reviews[0]["kind"] != "delete"
    assert {"the request's method is DELETE", "the page's dialog says: Remove this item?"} <= set(facts(reviews))
    assert h.tab.cdp.call_args.args[0] == "Fetch.continueRequest" and h.ask.await_count == 0
