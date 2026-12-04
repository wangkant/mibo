"""A call is checked before it runs: the fields its action needs (catalog.NEEDS), fields that cannot go together, a
tool the person switched off for the message, and, in a batch the model sent at once, an earlier call of the batch
that failed or was turned down."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

from harness.model import call, fail, say

from mibo import catalog, findtool, loop, mcp_offer, memtool, search, surface
from mibo.sources import live


def test_a_memory_change_with_no_words_asks_nothing_and_ends_nothing(app, turn):
    app.model.script(fail(500), purpose="fold")
    assert app.post("/api/person/add", {"text": "在一家银行做柜员"}).status_code == 200  # copy: voice
    (fact,) = app.get("/api/person").json()["facts"]
    done = turn("帮我想想下周怎么安排", call(memtool.NAME, action="change", id=fact["id"]),  # copy: voice
                call("schedule_edit", id="t1", action="update"), say("好。"))  # copy: voice
    changed, edited = (done.result_of(c["id"]) for c in done.calls())
    assert changed == "Error: invalid arguments: words is required for change"
    assert edited == "Error: invalid arguments: update needs one of title, request, condition, when, rule"
    assert done.questions == [] and done.cards == []
    assert app.get("/api/person").json()["facts"] == [fact]


def test_bring_find_with_two_ways_to_a_card_says_so_and_brings_none(app, site, turn):
    page = f"{site.url}/og"
    done = turn("找个视频看看", call("read_page", url=page),  # copy: voice
                call(findtool.NAME, pick="none", url=page, later=True), say("好。"))  # copy: voice
    both = done.result_of(done.calls()[1]["id"])
    assert both == "Error: invalid arguments: later and url and pick cannot go together; give one of them"
    assert all("card" not in entry for entry in done.entries)


def test_a_type_step_with_no_text_is_an_argument_error_before_the_page_is_reached(monkeypatch):
    async def page(home, conversation, ident):
        return SimpleNamespace(kind="page", id="p1", title="Form")
    monkeypatch.setattr(surface, "_place_of", page)
    steps = [{"do": "click", "what": "open the form", "ref": 2}, {"do": "type", "what": "the name field", "ref": 3}]
    said = asyncio.run(surface.act(SimpleNamespace(), {"steps": steps}, loop.ChatLookups(None, "c1")))
    assert said == "Error: invalid arguments: text is required for type (step 2); nothing was done"


def test_with_web_search_off_no_search_runs_up_front_by_use_tool_or_before_the_first_request(app, turn, monkeypatch):
    searched, listed = [], []

    async def rows(query, count):
        searched.append(query)
        return []

    async def hot(agent, wanted, lang, home):
        listed.append(wanted.page)
        return "1. a hot topic"
    monkeypatch.setattr(app.workspace.character.agent, "_search_rows", rows)
    monkeypatch.setattr(live, "rows", hot)
    done = turn("微博热搜有什么", call("web_search", query="weibo hot"),  # copy: voice
                call(mcp_offer.USE, tool="web_search", arguments={"query": "weibo hot"}),
                call(search.FIND_ON_SITE, site="weibo.com", query="hot"), say("没有查。"),  # copy: voice
                choices=["search_off"])
    off = [done.result_of(c["id"]) for c in done.calls()]
    assert off == [loop.OFF.format(name=name) for name in ("web_search", "web_search", search.FIND_ON_SITE)]
    assert searched == [] and listed == []
    # The list sent is the same as on any message: the choice does not change the cached head.
    assert "web_search" in [t["function"]["name"] for t in done.asked()[0]["tools"]]


def _plan(step: str) -> dict:
    return call("update_plan", steps=[{"step": step, "status": "in_progress"}])


def test_after_a_failed_call_of_a_batch_its_later_calls_wait_and_its_reads_still_run(app, site, turn):
    page = f"{site.url}/og"
    done = turn("Plan it after reading", [call("read_page"), _plan("write it up"), call("read_page", url=page),
                                          _plan("send it")], say("The first read failed."))
    failed, planned, read, sent = (done.result_of(c["id"]) for c in done.calls())
    assert failed == "Error: invalid arguments: url is required"
    assert planned == sent == loop.NOT_RUN.format(name="read_page")
    assert "tide pools" in read and site.log.count("GET /og") == 1
    assert not any(step["tool"] == "plan" for step in done.trace)


def test_a_no_to_one_call_of_a_batch_holds_its_later_calls(app, turn):
    app.model.script(fail(500), purpose="fold")
    assert app.post("/api/person/add", {"text": "在一家银行做柜员"}).status_code == 200  # copy: voice
    (fact,) = app.get("/api/person").json()["facts"]
    done = turn("帮我想想下周怎么安排", [call(memtool.NAME, action="change", id=fact["id"],  # copy: voice
                                          words="在一家保险公司做理赔专员"), _plan("next week")],  # copy: voice
                say("好。"), cards="no")  # copy: voice
    changed, planned = (done.result_of(c["id"]) for c in done.calls())
    assert changed == f"(nothing changed: {memtool.REFUSED['no']})" and len(done.cards) == 1
    assert planned == loop.NOT_RUN.format(name=memtool.NAME)
    assert app.get("/api/person").json()["facts"] == [fact]


def test_every_read_and_load_is_a_tool_the_app_has_and_the_file_listing_and_search_are_reads():
    names = {t["function"]["name"] for t in catalog.definitions(frozenset())}
    assert names >= catalog.READS | catalog.LOADS
    assert {"list_files", "search_files"} <= catalog.READS and mcp_offer.FIND not in catalog.LOADS


def test_two_calls_sent_together_under_one_id_each_get_their_own_result(app, site, turn):
    one = {"call": {"name": "read_page", "arguments": {"url": f"{site.url}/og"}, "id": "same"}}
    two = {"call": {"name": "read_page", "arguments": {}, "id": "same"}}
    done = turn("Read both", [one, two], say("Read."))
    first, second = (done.result_of(c["id"]) for c in done.calls())
    assert "tide pools" in first and second == "Error: invalid arguments: url is required"
    assert done.reply == "Read."


def test_with_web_search_off_a_wish_is_not_handed_to_a_walk(app, turn):
    done = turn("找个视频看看", call(findtool.NAME, later=True, wish="private words"), say("好。"),  # copy: voice
                choices=["search_off"])
    assert done.result_of(done.calls()[0]["id"]) == loop.OFF.format(name="bring_find later")


def test_an_action_the_schedule_route_does_not_have_is_refused_and_not_answered_as_done(app):
    assert app.post("/api/schedule", {"action": "pause", "id": "t1"}).status_code == 400
