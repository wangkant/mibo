"""In the lean set what the full set's web rules refused or asked by code reaches the reviewer as a fact, and its
verdict holds (design 3.3 and 3.4): an address the model composed after the turn read outside material. The reviewer is a stand-in that keeps what it was given."""
from __future__ import annotations

import json

from harness.model import call, say, text

from mibo import search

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
