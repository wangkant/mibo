"""What the character is told of services that are not connected (engine/mcp_offer.py): a server of theirs that is signed
out or failed is named as such, in the turn's context and by find_tools, never left out as if it were not theirs, and never
in the place of a connected one whose tool fits; and a search for a service of the connectors' list names it with the
page that adds it, which the settings tool opens."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from harness.model import call, say

from mibo.connectors import mcp_market
from mibo.engine import mcp_offer

SIGNED_OUT = {"names": ["notion", "clock"], "servers": [
    {"name": "notion", "about": "", "tools": 0, "state": "signin", "error": "oauth"},
    {"name": "clock", "about": "", "tools": 1, "tool_names": ["now"], "shown": []}]}


def test_a_server_signed_out_is_told_in_the_turns_context_and_a_connected_one_as_before():
    (told,) = mcp_offer.listing(SIGNED_OUT)
    assert "- notion: signed out; they sign in at abilities/tools" in told and "- clock: tools (1 tools): now" in told
    # Its tools up front, the connected one needs no line; the other still does.
    (told,) = mcp_offer.listing(SIGNED_OUT, frozenset({"clock"}))
    assert "notion" in told and "clock" not in told


@pytest.mark.parametrize(("theirs", "query", "found", "told"), [
    ("What is on my Notion page?", "read a page", {"tools": [], "unmatched": True}, True),
    ("Note the time in my Notion.", "current time", {"tools": [
        {"server": "clock", "tool": "now", "description": "The time.", "parameters": {}}]}, False)],
    ids=["no other tool fits", "a connected one does"])
async def test_a_search_that_names_a_server_signed_out_says_that_it_needs_them(monkeypatch, theirs, query, found, told):
    sent = []

    def page(method, path, timeout, json):
        sent.append(json["server"])
        return {"status": "ok", "servers": ["clock"], **found}
    monkeypatch.setattr(mcp_offer, "offer_source", lambda: SIGNED_OUT)
    monkeypatch.setattr(mcp_offer, "_ask", page)
    lookups = SimpleNamespace(deferred=[], tools=[], schemas={}, room=0.0, said=theirs, conversation="main",
                              doing=lambda *a: None, away=lambda: 0.0, away_s=0.0, away_since=None,
                              crossing=SimpleNamespace(saw=lambda *a: None))
    said = await mcp_offer._find({"query": query}, lookups)
    assert sent == [""] and ("notion needs them to sign in first" in said) is told
    assert ("mcp__clock__now" in said) is not told


@pytest.fixture
def opened(app, monkeypatch):
    """The places Settings was opened at, on a stand-in for the app's window."""
    places = []
    window = SimpleNamespace(frame_key="own", is_own_page=lambda key: key == "own", open_at=places.append)
    monkeypatch.setattr(app.app.state, "window", window, raising=False)
    return places


def test_a_service_not_connected_is_offered_and_its_page_opened(app, turn, opened):
    place = mcp_market.PLACE + "com.notion/mcp"
    done = turn("Add this to my Notion.", call("find_tools", query="notion"),  # copy: voice
                call("settings", do="open", item=place), say("Notion is not connected yet. Its page is open."))
    first, second = done.calls()
    assert f"Notion (Search, read and edit pages), item {place}" in done.result_of(first["id"])
    assert done.result_of(second["id"]).startswith("Opened ") and opened == [f"setup/{place}"]


@pytest.mark.parametrize("item", ["abilities/tools/market/com.nothing/mcp", "privacy/standing/market/com.notion/mcp"])
def test_no_other_place_is_opened_that_way(app, opened, item):
    assert app.post("/api/settings", {"do": "open", "item": item}).json() == {"status": "unknown"} and opened == []


def test_a_search_for_a_tool_by_its_name_offers_nothing(app, turn):
    done = turn("Keep a helper.", call("find_tools", query="keep_subagent"), say("Done."))  # copy: voice
    assert "the app can connect" not in done.result_of(done.calls()[0]["id"])
