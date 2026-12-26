"""Settings › Connectors: adding servers by pasted JSON or one command line, no secret value ever sent back to
the page, a local program started by the press that adds it and waiting for the person's leave otherwise, per-tool modes,
removing, the press that only the app's own page may give, and the presses that carry on by themselves: an install to its
sign-in or to the runtime it lacks, an update to the start of a program already allowed."""
from __future__ import annotations

import asyncio
import json
import re
import sys
import time

import mcp_standin
import pytest
from fastapi.testclient import TestClient
from harness.wait import until

from mibo.app import welcome
from mibo.connectors import mcp_hub, mcp_market, mcp_tools, runtimes
from mibo.connectors.mcp_client import McpError
from mibo.store import settingsfile

TOKEN = "test-local-capability"
HEADERS = {welcome.TOKEN_HEADER: TOKEN}
STANDIN = mcp_standin.__file__


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    home = tmp_path / "home"
    settingsfile.write(home, {"LLM_API_KEY": "sk-model", "PERSONA_NAME": "Nova"})
    value = welcome.Workspace(home)
    yield value
    value.close()


@pytest.fixture
def client(workspace):
    with TestClient(welcome.create_app(workspace.home, TOKEN, workspace=workspace),
                    base_url="http://127.0.0.1") as value:
        yield value


def post(client, payload, path="mcp"):
    return client.post(f"/api/{path}", headers=HEADERS, json=payload)


def _row(client, name):
    return next(s for s in client.get("/api/mcp", headers=HEADERS).json()["servers"] if s["name"] == name)


def _until(client, name, *states):
    return until(lambda: (row := _row(client, name))["state"] in states and row, seconds=30, step=0.2,
                 what=f"{name} {' or '.join(states)}")


def test_a_pasted_block_or_command_adds_servers_and_secrets_stay_home(client, workspace):
    assert client.get("/api/mcp").status_code == 403
    assert client.get("/api/mcp", headers=HEADERS).json()["servers"] == []
    # Off as pasted (mcp_hub._startable): its secret is kept the same way, and nothing waits on a connection to it.
    snippet = json.dumps({"mcpServers": {"remote": {"url": "http://127.0.0.1:9/mcp", "disabled": True,
                                                    "headers": {"Authorization": "Bearer hdr-secret"}}}})
    response = post(client, {"add": snippet})
    assert response.status_code == 200 and "hdr-secret" not in response.text
    response = post(client, {"add": json.dumps({"stand": {"command": sys.executable, "args": [STANDIN],
                                                          "env": {"API_KEY": "env-secret"}}})})
    assert response.status_code == 200 and "env-secret" not in response.text
    view = client.get("/api/mcp", headers=HEADERS)
    assert "env-secret" not in view.text and "hdr-secret" not in view.text
    servers = {s["name"]: s for s in view.json()["servers"]}
    assert servers["stand"]["values"] == [{"kind": "env", "name": "API_KEY", "set": True}]
    assert servers["remote"]["values"] == [{"kind": "headers", "name": "Authorization", "set": True}]
    saved = mcp_tools.config_path(workspace.home).read_text(encoding="utf-8")
    assert "env-secret" not in saved and "env-secret" not in settingsfile.path(workspace.home).read_text(encoding="utf-8")
    from mibo.store import secretstore
    assert secretstore.get(workspace.home, "MIBO_MCP_STAND_API_KEY") == "env-secret"
    assert post(client, {"add": f'"{sys.executable}" "{STANDIN}"', "name": "stand"}).json() == \
        {"error": "tools_name_taken"}
    assert post(client, {"add": "nonsense"}).json() == {"error": "tools_bad_snippet"}
    # Their press on the app's own page is the yes to start it.
    assert _until(client, "stand", "connected", "failed")["state"] == "connected"


def test_a_value_written_out_in_the_file_by_hand_reads_as_filled_in(client, workspace):
    path = mcp_tools.config_path(workspace.home)
    path.write_text(json.dumps({"mcpServers": {"stand": {"command": sys.executable, "args": ["-c", "pass"], "disabled": True,
                                                         "env": {"PLACE": "here", "KEY": "${KEY}", "EMPTY": ""}}}}), encoding="utf-8")
    post(client, {"retry": "stand"})
    assert {value["name"]: value["set"] for value in _row(client, "stand")["values"]} == {"PLACE": True, "KEY": False, "EMPTY": False}


def test_a_program_that_came_another_way_or_whose_command_changed_asks_once(client, workspace, own_window):
    own = {**HEADERS, "X-Mibo-Window": "own"}
    spec = {"command": sys.executable, "args": [STANDIN], "env": {"NOTES_KEY": "${NOTES_KEY}"}}
    # Added by the service's token alone: not a press of theirs.
    post(client, {"add": json.dumps({"stand": spec})})
    _until(client, "stand", "waiting")
    client.post("/api/mcp", headers=own, json={"start": "stand", "answer": "once"})
    row = _until(client, "stand", "failed", "connected")
    assert (row["error"], row["always_start"]) == ("missing_value", True)
    # The value they give it on the same page keeps the start; one given elsewhere does not.
    given = {"server": "stand", "kind": "env", "name": "NOTES_KEY", "value": "v-1"}
    client.post("/api/mcp", headers=own, json={"value": given})
    assert _until(client, "stand", "connected")["always_start"] is True
    path = mcp_tools.config_path(workspace.home)
    config = json.loads(path.read_text(encoding="utf-8"))
    config["mcpServers"]["stand"]["args"] = [STANDIN, "--banner"]
    path.write_text(json.dumps(config), encoding="utf-8")
    post(client, {"retry": "stand"})
    assert _until(client, "stand", "waiting")["always_start"] is False
    # What waits for a start is no yes to give by adding a value.
    client.post("/api/mcp", headers=own, json={"value": {**given, "name": "OTHER"}})
    assert _until(client, "stand", "waiting")["always_start"] is False


def test_allowing_the_start_takes_the_apps_own_page(client, workspace, own_window):
    post(client, {"add": f'"{sys.executable}" "{STANDIN}"', "name": "stand"})
    _until(client, "stand", "waiting")
    # Not from the character service's token alone when the app has a window that names its own page.
    assert post(client, {"start": "stand", "answer": "once"}).json() == {"error": "local_only"}
    allowed = client.post("/api/mcp", headers={**HEADERS, "X-Mibo-Window": "own"},
                          json={"start": "stand", "answer": "once"})
    assert allowed.status_code == 200
    row = _until(client, "stand", "connected", "failed")
    assert row["state"] == "connected" and {t["name"] for t in row["tools"]} >= {"echo", "add"}
    echo = next(t for t in row["tools"] if t["name"] == "echo")
    assert echo["mode"] == "auto" and echo["description"] == "Say the text back."
    view = post(client, {"tool": {"server": "stand", "tool": "echo", "mode": "never"}}).json()
    assert next(t for t in view["servers"][0]["tools"] if t["name"] == "echo")["mode"] == "never"
    assert post(client, {"tool": {"server": "stand", "tool": "nope", "mode": "always"}}).json() == \
        {"error": "tools_unknown_tool"}
    # Never: the character's search does not find it at all, even in the server's whole list.
    found = client.post("/api/mcp/find", headers=HEADERS, json={"query": "", "server": "stand"}).json()
    assert found["status"] == "ok" and "echo" not in {t["tool"] for t in found["tools"]} and found["tools"]
    removed = post(client, {"remove": "stand"}).json()
    assert removed["servers"] == []


OWN = {**HEADERS, "X-Mibo-Window": "own"}


def _entry(monkeypatch, **way) -> str:
    """One market entry with one way to run it, as mcp_market.entry gives them; its id."""
    one = {"id": "example/plans", "name": "plans", "title": {"zh": "", "en": "Plans"}, "sync": "",
           "ways": [{"kind": "remote", "transport": "streamable-http", "url": "https://plans.example/mcp", "headers": [],
                     "inputs": [], "fixed": {}, "signin": True, **way}]}

    async def by_id(ident):
        return one
    monkeypatch.setattr(mcp_market, "by_id", by_id)
    return one["id"]


@pytest.mark.parametrize(("sent", "headers", "asked"), [(True, OWN, 1), (False, OWN, 0), (True, HEADERS, 0)],
                         ids=["the button said sign in", "it did not", "not the app's own page"])
def test_an_install_goes_on_to_the_sign_in_its_button_named(client, own_window, monkeypatch, sent, headers, asked):
    async def refused(self, timeout):
        raise McpError("oauth", "401")
    signed = []
    monkeypatch.setattr(mcp_hub.Connection, "open", refused)
    monkeypatch.setattr(mcp_hub.Hub, "sign_in", lambda self, name, callback, lang: signed.append((name, callback, lang)))
    answer = client.post("/api/mcp/market", headers=headers,
                         json={"install": _entry(monkeypatch), "signin": sent, "lang": "fr"})
    assert answer.status_code == 200
    _until(client, "plans", "signin")
    until(lambda: len(signed) == asked, seconds=5, step=0.05, what="the sign-in")
    assert all(name == "plans" and callback.endswith("/signin/mcp") and lang == "fr" for name, callback, lang in signed)


def test_an_install_that_goes_on_reads_as_starting_until_its_sign_in_is_open(client, own_window, monkeypatch):
    """The page asks again only while a row is under way, so it is never told "sign in" by what will sign in itself."""
    async def refused(self, timeout):
        await asyncio.sleep(1.5)
        raise McpError("oauth", "401")
    monkeypatch.setattr(mcp_hub.Connection, "open", refused)
    monkeypatch.setattr(mcp_hub.Hub, "sign_in", lambda self, name, *_: self._set(self.runners[name], "signing_in"))
    view = mcp_hub.Hub.view

    def overtaken(self) -> dict:
        # The sign-in opens while the page is being answered.
        seen = view(self)
        if any(row["state"] == "signin" for row in seen["servers"]):
            until(lambda: self.runners["plans"].state == "signing_in", seconds=5, step=0.01, what="the sign-in opened")
            time.sleep(0.2)
        return seen
    monkeypatch.setattr(mcp_hub.Hub, "view", overtaken)
    client.post("/api/mcp/market", headers=OWN, json={"install": _entry(monkeypatch), "signin": True})
    states = []
    until(lambda: states.append(_row(client, "plans")["state"]) or states[-1] == "signing_in", seconds=15, step=0.01,
          what="the sign-in")
    assert set(states) == {"starting", "signing_in"}


@pytest.mark.parametrize(("headers", "asked"), [(OWN, ["node"]), (HEADERS, [])], ids=["own page", "another page"])
def test_an_install_fetches_the_runtime_this_computer_lacks(client, own_window, monkeypatch, headers, asked):
    fetched = []

    async def install(home, name):
        fetched.append(name)
    monkeypatch.setattr(runtimes, "install", install)
    monkeypatch.setattr(mcp_hub, "find_program", lambda *a, **kw: "")
    ident = _entry(monkeypatch, kind="npm", transport="stdio", package="plans-mcp", version="1.0.0", args=[], signin=False)
    assert client.post("/api/mcp/market", headers=headers, json={"install": ident}).status_code == 200
    assert _until(client, "plans", "failed")["error"] == "not_found"
    until(lambda: fetched == asked, seconds=5, step=0.05, what="the download")


@pytest.mark.parametrize(("allowed", "headers", "goes_on"), [(True, OWN, True), (True, HEADERS, False), (False, OWN, False)],
                         ids=["allowed before", "not the app's own page", "never allowed"])
def test_an_update_of_a_program_allowed_to_start_needs_no_second_yes(client, workspace, own_window, monkeypatch, allowed,
                                                                      headers, goes_on):
    hub = client.app.state.mcp
    post(client, {"add": json.dumps({"plans": {"command": "npx", "args": ["-y", "plans-mcp@1.0.0"], "disabled": True,
                                               "env": {"PLANS_KEY": "k"}}})})
    spec = mcp_tools.load_config(workspace.home)["mcpServers"]["plans"]
    if allowed:
        hub.grants.allow_start("plans", spec)
    mcp_market._latest_path(workspace.home).write_text(json.dumps({"npm:plans-mcp": {"version": "1.1.0", "at": 4e9}}))
    answer = client.post("/api/mcp/market", headers=headers, json={"update": "plans"}).json()
    (row,) = answer["view"]["servers"]
    assert (row["version"], row["latest"], row["always_start"]) == ("1.1.0", "", goes_on)
    # The value given for the old version goes with it to the new one.
    assert [value["set"] for value in row["values"]] == [goes_on]


def test_every_error_code_is_named_in_the_connectors_words():
    """The section's words are the setup_tools namespace; every language has every key (test_locales.py)."""
    from mibo.panels import tools
    from mibo.text import i18n

    assert set(tools.ERRORS) <= set(i18n.catalog("en")["setup_tools"]["errors"])
    page = (welcome.ASSETS / "app.html").read_text(encoding="utf-8")
    assert "/assets/setup/tools.js" in page and "/assets/toolcard.js" in page


def test_both_sign_in_result_pages_link_only_stylesheets_the_app_serves(client):
    """A connector's sign-in page once linked two stylesheets no route served and showed unstyled."""
    from mibo.panels import signin, tools

    for page in (tools.return_page("zh", ""), tools.return_page("en", "denied"), signin.page("en", "signin_timeout")):
        links = re.findall(r'<link rel="stylesheet" href="([^"]+)"', page)
        assert links and all(client.get(link).status_code == 200 for link in links)
    assert '<html lang="zh-CN">' in tools.return_page("zh", "")
