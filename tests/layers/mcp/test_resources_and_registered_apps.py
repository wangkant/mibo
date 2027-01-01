"""The client's reach past tools (mcp_client, mcp_tools): a server's resources, templates and prompts read on the
official SDK, its whole instructions kept, a server of resources alone never asked for tools; and a sign-in app the
person registered with a service, read from another agent's add command or JSON, its secret kept in the credential
store and only its reference in mcp.json. The server is the stand-in program."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import mcp_standin
import pytest

from mibo.connectors import mcp_tools
from mibo.connectors.mcp_client import Connection, KeptTokens, McpError
from mibo.store import secretstore

STANDIN = str(Path(__file__).resolve().parents[2] / "mcp_standin.py")
STDIO = {"command": sys.executable, "args": [STANDIN]}


async def _open(spec: dict, folder: Path) -> Connection:
    conn = Connection(spec, folder=folder)
    await conn.open(30)
    return conn


def _env_writer(home: Path):
    return lambda values: secretstore.put_many(home, values)



async def test_the_client_reads_resources_and_prompts_and_keeps_the_whole_instructions(tmp_path: Path) -> None:
    conn = await _open({**STDIO, "args": [STANDIN, "--resources", "--prompts", "--instructions"]}, tmp_path)
    try:
        assert conn.offers == {"tools", "resources", "prompts"}
        # Claude Code's 4,096 characters, not a first sentence: the rule at the end reaches the model.
        assert conn.instructions == mcp_standin.INSTRUCTIONS and len(conn.instructions) > 600
        resources, templates = await conn.list_resources(10, 50)
        # MCP Apps' page is not offered (Claude Code leaves ui:// resources out of its list).
        assert [r["uri"] for r in mcp_tools.clean_resources(resources)] == ["notes://shopping"]
        assert mcp_tools.clean_resources(templates, "uriTemplate")[0]["uriTemplate"] == "notes://{name}"
        assert (await conn.read_resource("notes://shopping", 10)).text == "milk; eggs"
        assert (await conn.read_resource("notes://ideas", 10)).text == "the note ideas"
        assert (await conn.read_resource("file:///etc/passwd", 10)).is_error
        prompts = mcp_tools.clean_prompts(await conn.list_prompts(10, 50))
        assert prompts[0]["name"] == "review" and [a["required"] for a in prompts[0]["arguments"]] == [True, False]
        assert await conn.get_prompt("review", {"number": "42"}, 10) == "user: Review change 42 for everything."
        with pytest.raises(McpError):
            await conn.get_prompt("review", {}, 10)
    finally:
        await conn.close()
    # A server that declares only resources is never asked for tools, which it does not have.
    alone = await _open({**STDIO, "args": [STANDIN, "--resources-only"]}, tmp_path)
    try:
        assert alone.offers == {"resources"} and await alone.list_tools(10, 50) == []
        assert await alone.list_prompts(10, 50) == []
    finally:
        await alone.close()


def test_a_registered_sign_in_app_is_read_from_the_snippet_and_its_secret_kept_in_the_store(tmp_path: Path) -> None:
    line = ("claude mcp add --transport http --client-id my-app --client-secret --callback-port 8080 "
            "cloud https://mcp.example.com/mcp")
    assert mcp_tools.parse_snippet(line)["cloud"]["oauth"] == {"clientId": "my-app", "callbackPort": 8080}
    with pytest.raises(mcp_tools.ToolsError, match="tools_bad_port"):
        mcp_tools.parse_snippet(json.dumps({"url": "https://x.example/mcp", "oauth": {"callbackPort": 70000}}))
    snippet = {"cloud": {"url": "https://mcp.example.com/mcp", "oauth": {"clientId": "my-app", "clientSecret": "s3cret"}}}
    mcp_tools.write_servers(tmp_path, mcp_tools.parse_snippet(json.dumps(snippet)), _env_writer(tmp_path))
    key = mcp_tools.secret_key("cloud", "env", mcp_tools.OAUTH_SECRET)
    assert "s3cret" not in mcp_tools.config_path(tmp_path).read_text(encoding="utf-8")
    assert secretstore.get(tmp_path, key) == "s3cret"
    spec = mcp_tools.load_config(tmp_path)["mcpServers"]["cloud"]
    assert spec["oauth"] == {"clientId": "my-app", "clientSecret": "${" + key + "}"} and key in mcp_tools.refs(spec)
    assert mcp_tools.expand(spec, {key: "s3cret"})[0]["oauth"]["clientSecret"] == "s3cret"
    # From Settings: an empty secret keeps the saved one; dropping the client ID drops the secret too.
    mcp_tools.set_oauth(tmp_path, "cloud", "other-app", "", 9000, _env_writer(tmp_path))
    assert mcp_tools.load_config(tmp_path)["mcpServers"]["cloud"]["oauth"] == {
        "clientId": "other-app", "clientSecret": "${" + key + "}", "callbackPort": 9000}
    assert mcp_tools.remove_server(tmp_path, "cloud") == [key]
    mcp_tools.write_servers(tmp_path, mcp_tools.parse_snippet(json.dumps(snippet)), _env_writer(tmp_path))
    mcp_tools.set_oauth(tmp_path, "cloud", "", "", 0, _env_writer(tmp_path))
    assert "oauth" not in mcp_tools.load_config(tmp_path)["mcpServers"]["cloud"] and not secretstore.get(tmp_path, key)


async def test_a_sign_in_app_entered_after_an_automatic_registration_keeps_that_sign_ins_callback(tmp_path: Path) -> None:
    made = "http://localhost:9/signin/mcp"
    secretstore.put(tmp_path, "MIBO_OAUTH_cloud", json.dumps({
        "tokens": {"access_token": "a", "token_type": "Bearer"},
        "client": {"client_id": "mibo-1", "redirect_uris": [made]}}))
    store = KeptTokens(tmp_path, "cloud", client={"client_id": "my-app", "client_secret": ""})
    info = await store.get_client_info()
    assert info.client_id == "my-app" and [str(u) for u in info.redirect_uris] == [made]
    assert info.token_endpoint_auth_method == "none"
