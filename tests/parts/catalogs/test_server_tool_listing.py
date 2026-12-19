"""A server's tools as the app keeps them and the model meets them: a tool name only of the characters the MCP tools
specification gives, a server name with a dot spelled with an underscore in a function's name and read back to that
server alone (a search's row for it too), a tool a search loads described with all its kept description while the
list up front stays short, a server's mark that a tool needs the person kept in the tool's fingerprint, so it is never
always allowed, and what a server says it is for as its first sentence."""
from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace

from mibo.connectors import mcp_floor, mcp_hub, mcp_schema, mcp_tools
from mibo.engine import loop, mcp_offer

OBJECT = {"type": "object"}


def test_a_tool_name_holds_only_the_characters_the_specification_gives():
    assert mcp_tools.clean_tool({"name": "ns/send", "inputSchema": OBJECT}) is None
    assert mcp_tools.clean_tool({"name": "notes.list-all_2", "inputSchema": OBJECT})["name"] == "notes.list-all_2"


def test_a_server_name_with_a_dot_is_spelled_with_an_underscore_and_leads_back_to_it(monkeypatch):
    monkeypatch.setattr(mcp_offer, "offer_source", lambda: {"names": ["my.notes"], "servers": []})
    assert mcp_offer.qualified("my.notes", "list") == "mcp__my_notes__list"
    assert mcp_offer.split("mcp__my_notes__list") == ("my.notes", "list")
    assert mcp_offer.direct("mcp__my_notes__list") == ("my.notes", "list")
    assert mcp_offer.callable_by_name("my.notes", "list")
    row = {"name": "my.notes", "shown": [{"tool": "list", "title": "", "description": "List.", "parameters": OBJECT}]}
    assert [d["function"]["name"] for d in mcp_offer.definitions(row)] == ["mcp__my_notes__list"]


def test_two_servers_whose_names_spell_alike_never_meet(monkeypatch):
    monkeypatch.setattr(mcp_offer, "offer_source", lambda: {"names": ["my.notes", "my_notes"], "servers": []})
    # The name as written wins; the dotted one stays behind find_tools, where its own name reaches it.
    assert mcp_offer.split("mcp__my_notes__list") == ("my_notes", "list")
    assert mcp_offer.callable_by_name("my_notes", "list") and not mcp_offer.callable_by_name("my.notes", "list")


async def test_a_found_tool_of_a_server_whose_name_spells_like_anothers_is_called_on_its_own_server(monkeypatch):
    monkeypatch.setattr(mcp_offer, "offer_source", lambda: {"names": ["my.notes", "my_notes"], "servers": []})
    tool = {"tool": "list", "title": "", "description": "List.", "parameters": OBJECT}
    monkeypatch.setattr(mcp_offer, "_ask", lambda method, path, timeout, **sent: {
        "status": "ok", "tools": [{"server": "my.notes", **tool}], "servers": ["my.notes", "my_notes"]})
    called: list = []

    async def call(agent, server, name, arguments, lookups):
        called.append((server, name))
        return "done"
    monkeypatch.setattr(mcp_offer, "_call", call)
    lookups = loop.ChatLookups(None, "c1")
    found = await mcp_offer.use(None, {"name": mcp_offer.FIND, "arguments": json.dumps({"server": "my.notes"})},
                                lookups)
    [row] = json.loads(re.search(r"^\[\{.*\}\]$", found, re.M).group())
    assert row["server"] == "my.notes" and row["tool"] in found.split("third_party_tool_descriptions")[1]
    # Named as the row names it, with no server: it reaches the server the row came from.
    await mcp_offer.use(None, {"name": mcp_offer.USE, "arguments": json.dumps({"tool": row["tool"]})}, lookups)
    assert called == [("my.notes", "list")]


def _hub(tmp_path: Path, tools: list) -> mcp_hub.Hub:
    hub = mcp_hub.Hub(SimpleNamespace(home=tmp_path))
    runner = hub.runners["notes"] = mcp_hub.Runner("notes", {"url": "https://notes.example/mcp"})
    runner.state, runner.tools = "connected", mcp_tools.clean_tools(tools)
    return hub


def test_a_tool_a_search_loads_is_described_whole_and_the_list_up_front_stays_short(tmp_path):
    long = "Finds notes by their words. " + "x" * 2000
    hub = _hub(tmp_path, [{"name": "find_notes", "description": long, "inputSchema": OBJECT}])
    [shown] = hub.offer()["servers"][0]["shown"]
    assert len(shown["description"]) == mcp_schema.OFFER_DESCRIPTION_CHARS
    [found] = hub.find("find notes")["tools"]
    assert found["description"] == long[:mcp_tools.DESCRIPTION_CHARS]


def test_a_mark_that_a_tool_needs_the_person_is_part_of_it_and_is_never_always_allowed(tmp_path):
    plain = {"name": "list_notes", "description": "List the notes.", "annotations": {"readOnlyHint": True},
             "inputSchema": OBJECT}
    marked = mcp_tools.clean_tool({**plain, "_meta": {mcp_tools.PERSON_META: True}})
    unmarked = mcp_tools.clean_tool(plain)
    # Only a true mark counts, and taking it away changes the tool, which then asks again.
    assert mcp_tools.clean_tool({**plain, "_meta": {mcp_tools.PERSON_META: "true"}})["fp"] == unmarked["fp"]
    assert marked["fp"] != unmarked["fp"] and mcp_tools.needs_person(marked) and not mcp_tools.needs_person(unmarked)
    assert mcp_floor.asks_each_time(marked) and not mcp_floor.asks_each_time(unmarked)
    grants = mcp_tools.Grants(tmp_path)
    grants.set_mode("notes", marked, mcp_tools.ALWAYS)
    assert grants.mode("notes", marked) == (mcp_tools.AUTO, False)
    hub = _hub(tmp_path, [{**plain, "_meta": {mcp_tools.PERSON_META: True}}])
    [row] = hub.view()["servers"][0]["tools"]
    assert (row["requires_interaction"], row["destructive"]) == (True, True)


def test_what_a_server_says_it_is_for_is_its_first_sentence_with_or_without_a_space_after_it():
    assert mcp_hub._about("Keeps notes. Lists them too.") == "Keeps notes."
    # Ideographic full stops take no space after them.
    assert mcp_hub._about("保存笔记。也能列出。") == "保存笔记。"
