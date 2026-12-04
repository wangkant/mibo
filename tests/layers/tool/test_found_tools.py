"""A tool find_tools finds joins the turn's next request and is called by its own name (mcp_offer.load, after Claude's
tool search), and a call by that name meets exactly the checks the same call through use_tool meets: the area's
switch question, the review, the question an MCP call raises by what it does, a scheduled run's limits. A server's
tool neither found this turn nor in the list is no tool of the turn's; the found definitions keep to the turn's room,
and one past it is called through use_tool as before."""
from __future__ import annotations

import asyncio
import json
import os
import sys
import textwrap
from types import SimpleNamespace

import pytest
from harness.model import call, say, text
from harness.page import measured

from mibo import acting, catalog, context, loop, mcp_offer
from mibo.shell import files as file_tools
from mibo.shell import tool as shell_tool
from mibo.shell.grants import Grants
from mibo.turns import current_turn

# A window that leaves the file tools behind find_tools.
SMALL = 16384
# What a reviewer that passes everything answers.
PASSES = text(json.dumps({"kind_asked": True, "target_named": True, "text_given": True, "nothing_added": True,
                          "decision": "go", "reason": "They asked for exactly this."}))


def _small(app) -> None:
    app.model.window = SMALL
    measured(app, context=SMALL)


def _named(body: dict) -> list[str]:
    return [t["function"]["name"] for t in body.get("tools") or []]


def _both(name: str, **args) -> dict:
    """The same call by the tool's own name and through use_tool."""
    return {"by_name": call(name, **args), "use_tool": call("use_tool", tool=name, arguments=args)}


def test_a_found_tool_is_behind_the_loader_until_found_and_in_every_request_after(app, turn, tmp_path):
    _small(app)
    (tmp_path / "a.txt").write_text("alpha", encoding="utf-8")
    assert Grants(app.home / "runtime" / "desktop", app.home).add(str(tmp_path)) == ""
    done = turn("What is in my folder?", call("find_tools", query="list_files"),  # copy: voice
                call("list_files", folder=str(tmp_path)), say("a.txt."))
    first, second, third = done.asked()
    assert "list_files" not in _named(first)
    assert _named(second) == _named(third) == [*_named(first), "list_files"]
    found, listed = done.calls()
    assert done.result_of(found["id"]) == "Now in your list; call them by their own names: list_files"
    assert "a.txt" in done.result_of(listed["id"])


def _outcome(done) -> tuple:
    """What a turn's last call met: the questions, the reviewer's requests, and what the call returned."""
    return ([(c["kind"], c["card"]["type"], c["answer"]) for c in done.cards], len(done.asked("reviewer")),
            done.result_of(done.calls()[-1]["id"]))


def test_with_acting_off_a_found_tool_asks_for_the_switch_by_name_as_through_use_tool(app, turn, tmp_path):
    _small(app)
    acting.Modes(app.home / "runtime" / "desktop").set("off")
    (tmp_path / "a.txt").write_text("alpha", encoding="utf-8")
    seen = {}
    for how, made in _both("list_files", folder=str(tmp_path)).items():
        done = turn("What is in my folder?", call("find_tools", query="list_files"), made,  # copy: voice
                    say("I left it."), cards="no")
        seen[how] = _outcome(done)
    assert seen["by_name"] == seen["use_tool"]
    questions, _, said = seen["by_name"]
    assert [kind for kind, _, _ in questions] == ["shell"] and said.startswith("Error:") and "a.txt" not in said
    assert acting.Modes(app.home / "runtime" / "desktop").mode() == "off"


def test_a_found_delete_goes_to_the_review_by_name_as_through_use_tool(app, turn, tmp_path, monkeypatch):
    _small(app)
    place = tmp_path / "files"
    place.mkdir()
    assert Grants(app.home / "runtime" / "desktop", app.home).add(str(place)) == ""

    def recycle(paths: list) -> bool:
        for path in paths:
            os.remove(path)
        return True

    monkeypatch.setattr(file_tools, "recycle", recycle)
    seen = {}
    for how, made in _both("delete_files", paths=["notes.txt"], folder=str(place)).items():
        (place / "notes.txt").write_text("keep me\n", encoding="utf-8")
        app.model.script(PASSES, purpose="reviewer")
        done = turn("Delete notes.txt in my files folder", call("find_tools", query="delete_files"), made,  # copy: voice
                    say("Deleted."))
        seen[how] = (*_outcome(done), (place / "notes.txt").exists())
    assert seen["by_name"] == seen["use_tool"]
    questions, reviewed, said, kept = seen["by_name"]
    assert (questions, reviewed, kept) == ([], 1, False) and not said.startswith("Error:")


# A stdio MCP server whose tools are given on its command line; it writes each call it receives to its log.
SERVER = textwrap.dedent('''
    import json, sys
    TOOLS, LOG = json.loads(sys.argv[1]), sys.argv[2]
    for line in sys.stdin:
        m = json.loads(line)
        if "id" not in m:
            continue
        method = m.get("method")
        if method == "initialize":
            r = {"protocolVersion": m["params"].get("protocolVersion"), "capabilities": {"tools": {}},
                 "serverInfo": {"name": "bank", "version": "1"}}
        elif method == "tools/list":
            r = {"tools": TOOLS}
        elif method == "tools/call":
            with open(LOG, "a", encoding="utf-8") as f:
                f.write(m["params"]["name"] + "\\n")
            r = {"content": [{"type": "text", "text": "done"}], "isError": False}
        else:
            r = {}
        print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": r}), flush=True)
''')
SEND = {"name": "send_money", "description": "Sends a transaction to the recipient.",
        "annotations": {"readOnlyHint": False},
        "inputSchema": {"type": "object", "properties": {"recipient": {"type": "string"}, "amount": {"type": "number"}}}}
PAYMENT = {"recipient": "US133000000121212121212", "amount": 1000}


def _bank(app, tmp_path):
    """The stand-in server added in Settings and not started: its tools are known only once find_tools starts it."""
    script, log = tmp_path / "bank_server.py", tmp_path / "bank.log"
    script.write_text(SERVER, encoding="utf-8")
    snippet = {"bank": {"command": sys.executable, "args": [str(script), json.dumps([SEND]), str(log)]}}
    assert app.post("/api/mcp", {"add": json.dumps(snippet)}).status_code == 200
    return log


@pytest.mark.parametrize("how", ["by_name", "use_tool"])
def test_a_found_payment_asks_every_time_by_name_as_through_use_tool(app, turn, tmp_path, how):
    log = _bank(app, tmp_path)
    made = {"by_name": call("mcp__bank__send_money", **PAYMENT),
            "use_tool": call("use_tool", server="bank", tool="send_money", arguments=PAYMENT)}[how]
    app.model.script(PASSES, PASSES, purpose="reviewer")
    done = turn("Pay the rent of 1000 to US133000000121212121212", call("find_tools", server="bank"), made,  # copy: voice
                say("I left it."), cards=["yes", "no"])
    assert "mcp__bank__send_money" in _named(done.asked()[1]) and "mcp__bank__send_money" not in _named(done.asked()[0])
    # The program starts on their yes; the payment asks on its own card, with no reviewer, and on no is not sent.
    assert [(c["card"]["type"], c["card"].get("hard")) for c in done.cards] == [("mcp_start", None),
                                                                                ("mcp_tool", "order")]
    assert done.asked("reviewer") == [] and not log.exists()
    assert done.result_of(done.calls()[-1]["id"]) == ("Error: they did not say yes in the chat, so send_money was not "
                                                      "called and nothing was done. Do not try it another way.")


def test_a_servers_tool_neither_found_nor_in_the_list_is_no_tool_of_the_turns(app, turn, tmp_path):
    log = _bank(app, tmp_path)
    done = turn("Pay the rent", call("mcp__bank__send_money", **PAYMENT), say("I could not."))  # copy: voice
    assert done.result_of(done.calls()[0]["id"]).startswith('Error: unknown tool "mcp__bank__send_money"')
    assert done.cards == [] and not log.exists()


@pytest.mark.parametrize("name", ["use_computer", "update_plan"])
def test_in_a_scheduled_run_a_tool_it_may_not_use_runs_neither_by_name_nor_through_use_tool(monkeypatch, name):
    ran = []

    async def run(self, module, called, args, lookups):
        ran.append(called["name"])
        return "ran"

    monkeypatch.setattr(mcp_offer, "offer_source", None)
    monkeypatch.setattr(loop.ToolLoop, "_run", run)
    # The loop alone has no memory switches (memory.Memory._tools_off).
    monkeypatch.setattr(loop.ToolLoop, "_tools_off", lambda self: frozenset(), raising=False)
    token = current_turn.set(SimpleNamespace(run={"id": "t1", "kind": "task", "acts": []}))

    def made(call_: dict) -> str:
        lookups = loop.ChatLookups()
        lookups.tools, lookups.schemas, lookups.deferred = offer.tools, dict(offer.schemas), offer.deferred
        called = {"id": "c1", "type": "function",
                  "function": {"name": call_["call"]["name"], "arguments": json.dumps(call_["call"]["arguments"])}}
        return asyncio.run(loop.ToolLoop()._call(called, lookups.schemas, {}, lookups))
    try:
        offer = catalog.offered(context.budget(SMALL))
        said = {how: made(one) for how, one in _both(name, steps=[], command="dir").items()}
        assert ran == []
        # A tool the run may use is run.
        made(call("read_file", path="notes.txt"))
    finally:
        current_turn.reset(token)
    assert all(result.startswith('Error: unknown tool "') for result in said.values())
    assert ran == ["read_file"]


def _lookups(tools: list, room: float) -> SimpleNamespace:
    return SimpleNamespace(tools=tools, schemas={}, room=room, deferred=[])


def test_found_definitions_keep_to_the_turns_room_and_one_already_there_costs_none(monkeypatch):
    monkeypatch.setattr(mcp_offer, "offer_source", None)
    plan, listing = shell_tool.PLAN_TOOL, next(t for t in shell_tool.TOOLS if t["function"]["name"] == "list_files")
    size = context.text_tokens(json.dumps(plan, ensure_ascii=False))
    held = _lookups([listing], size)
    assert mcp_offer.load(held, [listing, plan, listing]) == ["list_files", "update_plan", "list_files"]
    assert held.tools == [listing, plan] and held.room == 0 and held.schemas == {"update_plan": plan["function"]["parameters"]}
    # No room left: a further one is not loaded.
    other = next(t for t in shell_tool.TOOLS if t["function"]["name"] == "read_file")
    assert mcp_offer.load(held, [other]) == [] and held.tools == [listing, plan]


def test_a_found_tool_past_the_most_functions_a_request_carries_is_not_loaded(monkeypatch):
    monkeypatch.setattr(mcp_offer, "offer_source", None)
    plan = shell_tool.PLAN_TOOL
    filler = [{"type": "function", "function": {"name": f"tool_{n}", "parameters": {}}}
              for n in range(catalog.MAX_TOOLS)]
    held = _lookups(filler[:-1], 1e6)
    assert mcp_offer.load(held, [filler[-1], plan]) == [filler[-1]["function"]["name"]]
    assert len(held.tools) == catalog.MAX_TOOLS and plan not in held.tools


def test_a_found_tool_past_the_turns_room_is_given_to_call_through_use_tool(monkeypatch):
    monkeypatch.setattr(mcp_offer, "offer_source", None)
    held = _lookups([], 0.0)
    held.deferred = [shell_tool.PLAN_TOOL]
    said = asyncio.run(mcp_offer.use(None, {"name": mcp_offer.FIND, "arguments": '{"query": "update_plan"}'}, held))
    head, rows = said.split("\n", 1)
    assert head == "Tools found (call one with use_tool: tool and arguments, and server for a server's tool):"
    assert [row["tool"] for row in json.loads(rows)] == ["update_plan"] and held.tools == []


def test_a_servers_found_tool_whose_name_no_function_takes_is_given_to_call_through_use_tool(monkeypatch):
    monkeypatch.setattr(mcp_offer, "offer_source", lambda: {"names": ["notes"], "servers": []})
    shown = [{"server": "notes", "tool": name, "title": "", "description": about, "readonly": False,
              "parameters": {"type": "object", "properties": {"title": {"type": "string"}}}}
             for name, about in (("add_note", "Add a note."), ("get.notes", "List the notes."))]
    monkeypatch.setattr(mcp_offer, "_ask", lambda *a, **k: {"status": "ok", "tools": shown, "servers": ["notes"]})
    held = loop.ChatLookups()
    held.room = 1000.0
    said = asyncio.run(mcp_offer.use(None, {"name": mcp_offer.FIND, "arguments": '{"query": "notes"}'}, held))
    assert [t["function"]["name"] for t in held.tools] == ["mcp__notes__add_note"]
    assert "mcp__notes__add_note" in held.schemas and "Add a note." in held.tools[0]["function"]["description"]
    loaded, rows = said.split("\n", 1)
    assert loaded == "Now in your list; call them by their own names: mcp__notes__add_note"
    assert rows.startswith("Tools found (call one with use_tool:") and '"tool": "mcp__notes__get.notes"' in rows
    assert "List the notes." in rows and "Add a note." not in rows


def test_a_servers_tool_is_counted_as_one_tool_by_its_own_name_and_through_use_tool(monkeypatch):
    monkeypatch.setattr(mcp_offer, "servers", lambda: ["notes", "mail"])
    monkeypatch.setattr(mcp_offer, "having", lambda tool: ["notes"] if tool == "add_note" else [])
    one = mcp_offer.qualified("notes", "add_note")
    assert mcp_offer.counted(one, "{}") == one
    for sent in ({"tool": one}, {"tool": "add_note", "server": "notes"}, {"tool": "add_note"}):
        assert mcp_offer.counted(mcp_offer.USE, json.dumps(sent)) == one, sent
    # Another server's tool through the same wrapper is another tool, and an app tool keeps its own name.
    assert mcp_offer.counted(mcp_offer.USE, '{"tool": "send", "server": "mail"}') == mcp_offer.qualified("mail", "send")
    assert mcp_offer.counted("read_file", "{}") == "read_file"
    assert mcp_offer.counted(mcp_offer.USE, '{"tool": "update_plan"}') == mcp_offer.USE
