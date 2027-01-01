"""What a server offers besides tools, and what it says of them (mcp_hub, mcp_offer, panels/tools.py): a server with
resources alone is connected, find_tools lists its resources and templates, and use_tool reads one with neither the
reviewer nor a question, its contents fenced as a third party's; the server's own instructions, whole, come fenced with
find_tools' answer or a call's result once its tools are in use, once a turn; its prompts are in the '/' list beside the
skills and run as /mcp__server__prompt with their arguments; and a server's own sign-in app takes a fixed callback port,
listened on for that sign-in alone and admitted as /signin/mcp is. A read ends with the person's turn, and a scheduled run
held to what they watched reads only what it was watched reading. The servers are the stand-in here; the model is
scripted."""
from __future__ import annotations

import asyncio
import json
import socket
from types import SimpleNamespace

import httpx
import mcp_standin
import pytest
from harness.model import call, say, text
from harness.wait import until

from mibo.connectors import mcp_hub, mcp_tools
from mibo.connectors.mcp_client import ToolResult
from mibo.store import secretstore
from mibo.text import i18n

LANGS = [path.stem for path in i18n.LOCALES.glob("*.json")]

RULE = "pass ids exactly as list_notes gave them"


def _verdict(decision: str) -> dict:
    return text(json.dumps({"does": "完成这一步", "costly": "", "kind_asked": True, "target_named": True,
                            "text_given": True, "nothing_added": True, "decision": decision,
                            "reason": "They asked for this."}))


@pytest.fixture
def served(app):
    """A stand-in with `options` added as "cloud", waiting until it is `state`."""
    servers = []

    def add(*options: str, state: str = "connected", oauth: dict | None = None):
        server = mcp_standin.serve(options)
        servers.append(server)
        spec = {"url": f"http://127.0.0.1:{server.server_address[1]}/mcp", **({"oauth": oauth} if oauth else {})}
        assert app.post("/api/mcp", {"add": json.dumps({"cloud": spec})}, own_page=True).status_code == 200
        until(lambda: _row(app)["state"] == state, 30, 0.1, f"cloud {state}")
        return server
    yield add
    for server in servers:
        server.shutdown()


def _row(app) -> dict:
    return next(r for r in app.get("/api/mcp").json()["servers"] if r["name"] == "cloud")


def test_a_server_of_resources_alone_is_connected_and_a_resource_read_asks_no_one(app, turn, served):
    served("--resources-only")
    read = call("use_tool", server="cloud", tool=mcp_tools.READ_RESOURCE, arguments={"uri": "notes://shopping"})
    done = turn("What is on my shopping list?", call("find_tools", server="cloud"), read,  # copy: voice
                say("Milk and eggs."), cards="no")
    found, got = (done.result_of(c["id"]) for c in done.calls())
    assert "[third_party_mcp_resources]" in found and "notes://shopping" in found and "notes://{name}" in found
    assert "ui://board" not in found
    assert "[third_party_tool_result]\nmilk; eggs\n" in got
    assert done.cards == [] and done.asked("reviewer") == []
    # A template filled in reads the same way; an address the server does not have is its own error.
    other = turn("And my ideas note?", call("use_tool", server="cloud", tool=mcp_tools.READ_RESOURCE,  # copy: voice
                                             arguments={"uri": "notes://ideas"}),
                 call("use_tool", server="cloud", tool=mcp_tools.READ_RESOURCE, arguments={"uri": "file:///x"}),
                 say("It is the ideas note."), cards="no")
    filled, missing = (other.result_of(c["id"]) for c in other.calls())
    assert "the note ideas" in filled and missing.startswith("Error:")


def test_the_servers_whole_instructions_come_once_its_tools_are_in_use(app, turn, served):
    served("--instructions")
    listed = turn("Hello", say("Hello."), cards="no")  # copy: voice
    assert RULE not in json.dumps(listed.asked(), ensure_ascii=False)
    found = turn("What can cloud do?", call("find_tools", server="cloud"), call("find_tools", server="cloud"),  # copy: voice
                 say("It keeps notes."), cards="no")
    first, second = (found.result_of(c["id"]) for c in found.calls())
    assert "[third_party_server_instructions]" in first and RULE in first
    assert RULE not in second
    # Its tools up front: the first call's result carries them, the second does not.
    app.model.script(_verdict("go"), _verdict("go"), purpose="reviewer")
    echo = call("mcp__cloud__echo", text="hi")
    called = turn("Echo hi twice with cloud", echo, echo, say("Done."), cards="no")  # copy: voice
    once, twice = (called.result_of(c["id"]) for c in called.calls())
    assert RULE in once and "[third_party_server_instructions]" in once and RULE not in twice


def test_a_servers_prompt_is_listed_under_slash_and_runs_with_its_arguments(app, turn, served):
    served("--prompts")
    (prompt,) = [c for c in app.get("/api/commands").json()["commands"] if c["kind"] == "mcp"]
    assert prompt["label"] == "/cloud:review" and prompt["command"] == "/mcp__cloud__review"
    assert [(a["name"], a["required"]) for a in prompt["arguments"]] == [("number", True), ("focus", False)]
    done = turn("/mcp__cloud__review 42 the tests", say("Reviewing."), cards="no")
    sent = json.dumps(done.asked()[0], ensure_ascii=False)
    assert "[third_party_mcp_prompt]\\nuser: Review change 42 for the tests.\\n" in sent
    assert "The person typed /mcp__cloud__review" in sent
    # The call log names it in the page's own words, in every language.
    (logged,) = [row for row in app.get("/api/mcp/log").json()["rows"] if row["outcome"] == "prompt"]
    assert logged["tool"] == "review" and all("prompt" in i18n.catalog(code)["setup_tools"]["outcome"] for code in LANGS)
    bare = turn("/mcp__cloud__review", say("Which change?"), cards="no")
    told = json.dumps(bare.asked()[0], ensure_ascii=False)
    assert "without number" in told and "Review change" not in told


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_a_registered_sign_in_app_is_saved_and_its_own_callback_port_listened_on_while_signing_in(app, served,
                                                                                                  monkeypatch):
    port = _free_port()
    served("--auth", state="signin", oauth={"callbackPort": port})
    assert _row(app)["oauth"] == {"client_id": "", "secret": False, "port": port}
    saved = app.post("/api/mcp", {"oauth": {"server": "cloud", "client_id": "my-app", "client_secret": "s3cret",
                                            "callback_port": port}}, own_page=True)
    assert saved.status_code == 200
    until(lambda: _row(app)["state"] == "signin", 30, 0.1, "cloud waiting for a sign-in again")
    assert _row(app)["oauth"] == {"client_id": "my-app", "secret": True, "port": port}
    key = mcp_tools.secret_key("cloud", "env", mcp_tools.OAUTH_SECRET)
    assert "s3cret" not in mcp_tools.config_path(app.home).read_text(encoding="utf-8")
    assert secretstore.get(app.home, key) == "s3cret"
    assert app.post("/api/mcp", {"signin": "cloud", "lang": "en"}, own_page=True).status_code == 200
    def back(host: str, state: str = "other"):
        return httpx.get(f"http://127.0.0.1:{port}/callback", params={"code": "c", "state": state},
                         headers={"host": f"{host}:{port}"}, trust_env=False)
    # A browser at another name than the one the redirect gives (a page rebound to this address) is not admitted, as on
    # /signin/mcp; a state no sign-in carries is turned away.
    assert back("127.0.0.1").status_code == 403
    turned = back("localhost")
    assert turned.status_code == 400 and "<p>" in turned.text
    # Once the sign-in it was opened for has ended, the port is closed.
    hub = app.app.state.mcp

    async def returned(code, state, iss):
        return "en", ""
    monkeypatch.setattr(hub, "returned", returned)
    assert back("localhost", "live").status_code == 200
    with pytest.raises(httpx.ConnectError):
        back("localhost")
    assert app.post("/api/mcp", {"signin_cancel": "cloud"}).status_code == 200
    bad = app.post("/api/mcp", {"oauth": {"server": "cloud", "client_id": "my-app", "callback_port": 70000}},
                   own_page=True)
    assert bad.status_code >= 400 and "tools_bad_port" in bad.text


def _reading(tmp_path, read_resource, workspace=None):
    hub = mcp_hub.Hub(workspace or SimpleNamespace(home=tmp_path))
    runner = mcp_hub.Runner("notes", {"url": "https://notes.example/mcp"})
    runner.conn, runner.state = SimpleNamespace(read_resource=read_resource, closed=asyncio.Event()), "connected"
    return hub, runner


async def test_a_resource_read_ends_with_the_persons_turn(tmp_path, monkeypatch):
    monkeypatch.setattr(mcp_hub, "TICK_S", 0.01)
    ended = []

    async def read_resource(uri, timeout):
        try:
            await asyncio.Event().wait()
        finally:
            ended.append(uri)
    hub, runner = _reading(tmp_path, read_resource)
    looks = iter([True, True, False])
    monkeypatch.setattr(hub, "turn_on", lambda conversation: next(looks))
    assert await hub._read(runner, {"uri": "notes://shopping"}, "c1") == {"status": "failed", "error": "closed"}
    await asyncio.sleep(0)
    assert ended == ["notes://shopping"]


async def test_a_held_scheduled_run_reads_only_the_resources_it_was_watched_reading(tmp_path):
    read = []

    async def read_resource(uri, timeout):
        read.append(uri)
        return ToolResult("milk; eggs")
    board = SimpleNamespace(running=True, bounds=[], deeds=[], waits=[])
    board.limit, board.hold = (lambda: board.bounds), board.waits.append
    hub, runner = _reading(tmp_path, read_resource, SimpleNamespace(home=tmp_path, schedule=board, config=dict))
    assert (await hub._read(runner, {"uri": "notes://shopping"}, "c1"))["status"] == "refused"
    assert read == [] and board.waits
    board.bounds = [{"area": "tools", "does": "read", "place": "notes", "act": mcp_tools.READ_RESOURCE, "to": []}]
    assert (await hub._read(runner, {"uri": "notes://shopping"}, "c1"))["status"] == "done"
    # What it read is kept with the run's acts, of which a later run's limit is made.
    assert read == ["notes://shopping"] and board.deeds == board.bounds
