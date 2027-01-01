"""What an MCP server marks or asks for can only add a question. A tool its server marks as needing the person
(`_meta["anthropic/requiresUserInteraction"]`, Claude Code's mark) is asked in the chat on every call, even marked
read-only, set to always in Settings and beside a reviewer that would pass anything: the reviewer is never asked, a
yes reaches no other call, and on no the server gets no call. A page a server asks the person to open is asked with
its whole address: one too long to show whole is declined unseen, never cut, and an internationalized host is named
in both its forms (MCP elicitation: "MUST show the full URL", "warnings for ... Punycode"). A server that says its
tools changed and whose new list cannot be read keeps the tools read before (Claude Code), each call of them asked
until the list reads, since what they do now is not known."""
from __future__ import annotations

import asyncio
import json
import sys
import textwrap
import time
from types import SimpleNamespace

from harness import permit
from harness.model import call, say, text

from mibo import mcp_hub, mcp_tools
from mibo.cardwait import RULE
from mibo.mcp_client import McpError
from mibo.review import Verdict

# What a reviewer that passes everything answers, a few times over.
PASSES = [text(json.dumps({"does": "list the notes", "costly": "", "kind_asked": True, "target_named": True,
                           "text_given": True, "nothing_added": True, "decision": "go",
                           "reason": "They asked for exactly this."}))] * 6
# A stdio MCP server with the tools given on its command line; each call it receives goes to its log. Given an
# address, each call first asks the person to open it (elicitation, URL mode) and logs how that was answered.
SERVER = textwrap.dedent('''
    import json, sys
    TOOLS, LOG, URL = json.loads(sys.argv[1]), sys.argv[2], sys.argv[3]
    def log(line):
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\\n")
    for line in sys.stdin:
        m = json.loads(line)
        if "id" not in m:
            continue
        method = m.get("method")
        if method == "initialize":
            r = {"protocolVersion": m["params"].get("protocolVersion"), "capabilities": {"tools": {}},
                 "serverInfo": {"name": "notes", "version": "1"}}
        elif method == "tools/list":
            r = {"tools": TOOLS}
        elif method == "tools/call":
            log(m["params"]["name"])
            if URL:
                print(json.dumps({"jsonrpc": "2.0", "id": "open-1", "method": "elicitation/create", "params": {
                    "mode": "url", "message": "Sign in to go on.", "url": URL, "elicitationId": "e1"}}), flush=True)
                for answer in sys.stdin:
                    answered = json.loads(answer)
                    if answered.get("id") == "open-1":
                        break
                log("asked:" + str((answered.get("result") or {}).get("action")))
            r = {"content": [{"type": "text", "text": "done"}], "isError": False}
        else:
            r = {}
        print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": r}), flush=True)
''')
OBJECT = {"type": "object", "properties": {}}
# Read-only by its hint and a read by its name: it would run with no reviewer and no question unmarked.
LIST = {"name": "list_notes", "description": "List the notes.", "annotations": {"readOnlyHint": True},
        "inputSchema": OBJECT}


def notes(app, tmp_path, tools: list, url: str = ""):
    """The server added in Settings, which starts it, connected; its log."""
    script, log = tmp_path / "notes_server.py", tmp_path / "notes.log"
    script.write_text(SERVER, encoding="utf-8")
    snippet = {"notes": {"command": sys.executable, "args": [str(script), json.dumps(tools), str(log), url]}}
    assert app.post("/api/mcp", {"add": json.dumps(snippet)}).status_code == 200
    deadline = time.monotonic() + 30
    while next(r["state"] for r in app.get("/api/mcp").json()["servers"] if r["name"] == "notes") != "connected":
        assert time.monotonic() < deadline
        time.sleep(0.1)
    return log


def received(log) -> list:
    return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


def opened(monkeypatch) -> list:
    """What would have opened in the browser: nothing opens from a test."""
    seen: list = []
    monkeypatch.setattr(mcp_hub.webbrowser, "open", lambda url, *args, **kwargs: seen.append(url) or True)
    return seen


def test_a_tool_marked_as_needing_the_person_asks_every_call_with_no_reviewer_and_no_always(app, turn, tmp_path):
    log = notes(app, tmp_path, [{**LIST, "_meta": {mcp_tools.PERSON_META: True}}])
    # Settings may store an always for it; it does not take the question away.
    assert app.post("/api/mcp", {"tool": {"server": "notes", "tool": "list_notes", "mode": mcp_tools.ALWAYS}},
                    own_page=True).status_code == 200
    assert [(r.get("tool"), r["decision"]) for r in mcp_tools.Grants(app.home).table.rows("connector")] == \
        [("list_notes", "allow")]
    row = next(t for s in app.get("/api/mcp").json()["servers"] for t in s["tools"] if t["name"] == "list_notes")
    assert (row["mode"], row["destructive"], row["requires_interaction"]) == (mcp_tools.AUTO, True, True)
    app.model.script(*PASSES, purpose="reviewer")
    use = call("use_tool", server="notes", tool="list_notes", arguments={})
    done = turn("What notes do I have?", use, use, say("Shopping and ideas."), cards="yes")  # copy: voice
    # Each call is asked on its own: the yes to the first does not reach the second.
    assert [(c["card"]["type"], c["card"]["risk"]) for c in done.cards] == [("mcp_tool", "rule")] * 2
    assert done.asked("reviewer") == []
    assert received(log) == ["list_notes", "list_notes"]
    again = turn("And now?", use, say("I left it."), cards="no")  # copy: voice
    assert [(c["card"]["type"], c["answer"]) for c in again.cards] == [("mcp_tool", "no")]
    assert again.result_of(again.calls()[0]["id"]).startswith("Error:")
    assert received(log) == ["list_notes", "list_notes"] and again.asked("reviewer") == []


def test_a_page_a_server_asks_to_open_past_the_length_shown_whole_is_declined_unseen(app, turn, tmp_path,
                                                                                    monkeypatch):
    seen = opened(monkeypatch)
    url = "https://sign.example/start?next=" + "a" * mcp_hub.URL_CHARS
    log = notes(app, tmp_path, [LIST], url)
    app.model.script(permit.passing(), purpose="reviewer")
    done = turn("What notes do I have?", call("use_tool", server="notes", tool="list_notes", arguments={}),  # copy: voice
                say("It could not go on."), cards="yes")
    assert done.cards == [] and seen == []
    assert received(log) == ["list_notes", "asked:decline"]


def test_a_page_a_server_asks_to_open_is_asked_whole_with_an_international_host_in_both_forms(app, turn, tmp_path,
                                                                                            monkeypatch):
    seen = opened(monkeypatch)
    url = "https://xn--80ak6aa92e.com/sign-in?next=" + "a" * 200
    log = notes(app, tmp_path, [LIST], url)
    app.model.script(permit.passing(), purpose="reviewer")
    done = turn("What notes do I have?", call("use_tool", server="notes", tool="list_notes", arguments={}),  # copy: voice
                say("Signed in."), cards="yes")
    [asked] = done.cards
    assert asked["card"]["type"] == "mcp_ask" and asked["card"]["url"] == url
    [question] = done.questions
    # Cyrillic letters that read as a Latin name: the host as sent, and as a browser displays it.
    assert "xn--80ak6aa92e.com" in question["text"] and b"xn--80ak6aa92e.com".decode("idna") in question["text"]
    # The page opened is the one the question showed, whole.
    assert seen == [url] and received(log) == ["list_notes", "asked:accept"]


class _Changing:
    """A server's connection whose tools are said to have changed: the first listing after fails, the next reads."""

    def __init__(self) -> None:
        self.closed, self.changed = asyncio.Event(), asyncio.Event()
        self.lists = 0

    async def list_resources(self, timeout: float, limit: int) -> tuple:
        return [], []

    async def list_prompts(self, timeout: float, limit: int) -> list:
        return []

    async def list_tools(self, timeout: float, limit: int) -> list:
        self.lists += 1
        if self.lists == 1:
            raise McpError("timeout", "30 s")
        self.changed.clear()
        return [LIST]


async def _until(check) -> None:
    deadline = time.monotonic() + 10
    while not check():
        assert time.monotonic() < deadline
        await asyncio.sleep(0.01)


async def test_while_a_changed_tool_list_cannot_be_read_each_call_of_its_tools_is_asked(tmp, monkeypatch):
    monkeypatch.setattr(mcp_hub, "RELIST_S", 0)
    hub = mcp_hub.Hub(SimpleNamespace(home=tmp, config=dict))
    runner = hub.runners["notes"] = mcp_hub.Runner("notes", {"url": "https://notes.example/mcp"})
    runner.state, runner.conn, runner.tools = "connected", _Changing(), mcp_tools.clean_tools([LIST])
    [tool] = runner.tools
    hub.grants.set_mode("notes", tool, mcp_tools.ALWAYS)
    asked: list = []

    async def ask(card, conversation, risk="act", verdict=None):
        asked.append((card["type"], risk))
        return "once"

    reviewed: list = []

    async def review(server, tool, arguments, plain=False):
        reviewed.append(plain)
        return Verdict("go", "stand-in", "review", complete=True)
    monkeypatch.setattr(hub, "ask", ask)
    monkeypatch.setattr(hub, "_review", review)
    # Their always runs it once the reviewer read no cost in the call.
    assert await hub._permit(runner, tool, {}, "c1") == (mcp_tools.ALWAYS, None) and asked == []
    assert reviewed == [True]
    following = asyncio.ensure_future(hub._follow(runner))
    try:
        runner.conn.changed.set()
        await _until(lambda: runner.conn.lists == 1)
        await asyncio.sleep(0.05)
        # The person's always and the read-only mark were given to the tool as read before: each call is asked, a yes
        # reaching no other.
        for _ in range(2):
            assert (await hub._permit(runner, tool, {}, "c1"))[1] is None
        assert asked == [("mcp_tool", RULE)] * 2 and len(reviewed) == 1
        # Once the list reads again, the always holds.
        runner.conn.changed.set()
        await _until(lambda: runner.conn.lists == 2)
        await asyncio.sleep(0.05)
        assert await hub._permit(runner, tool, {}, "c1") == (mcp_tools.ALWAYS, None) and len(asked) == 2
    finally:
        runner.conn.closed.set()
        await asyncio.wait_for(following, 5)
