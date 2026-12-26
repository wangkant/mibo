"""What a person pastes to add a connector (mcp_tools.parse_snippet) is read as it stands in a README: another agent's own
add command, a command with its variables before it or broken over lines, JSON with comments; and a value named inside a
header ("Bearer ${NAME}"), a command line or an address is asked for, its place kept."""
from __future__ import annotations

import json
import time

import pytest

from mibo.connectors import mcp_tools

READ = {
    "claude mcp add --transport http notes https://notes.example/mcp": {"notes": {"url": "https://notes.example/mcp"}},
    'claude mcp add -t http pay https://pay.example/ --header "Authorization: Bearer k1"': {
        "pay": {"url": "https://pay.example/", "headers": {"Authorization": "Bearer k1"}}},
    "claude mcp add plans npx -y plans-mcp --port 1": {
        "plans": {"command": "npx", "args": ["-y", "plans-mcp", "--port", "1"]}},
    "claude mcp add dates \\\n  -e DATES_URL=https://d.example \\\n  -e DATES_KEY=k \\\n  -- npx -y dates-mcp": {
        "dates": {"command": "npx", "args": ["-y", "dates-mcp"], "env": {"DATES_URL": "https://d.example", "DATES_KEY": "k"}}},
    "claude mcp add --transport=sse old https://old.example/events": {
        "old": {"url": "https://old.example/events", "type": "sse"}},
    'claude mcp add shop -e SHOP_DB="Server=a; User=b" -- npx -y shop-mcp': {
        "shop": {"command": "npx", "args": ["-y", "shop-mcp"], "env": {"SHOP_DB": "Server=a; User=b"}}},
    '$ claude mcp add --transport http tax https://tax.example/ --header="X-Key: a b"': {
        "tax": {"url": "https://tax.example/", "headers": {"X-Key": "a b"}}},
    """claude mcp add-json maps '{"command": "uvx", "args": ["maps-mcp"], "env": {"K": "v"}}'""": {
        "maps": {"command": "uvx", "args": ["maps-mcp"], "env": {"K": "v"}}},
    """claude mcp add-json tide '{"type": "http", "url": "https://tide.example/mcp"}' --scope user""": {
        "tide": {"url": "https://tide.example/mcp"}},
    "codex mcp add ctx --env K=v -- npx -y ctx-mcp": {"ctx": {"command": "npx", "args": ["-y", "ctx-mcp"], "env": {"K": "v"}}},
    "codex mcp add hub --url https://hub.example/mcp --bearer-token-env-var HUB_TOKEN": {
        "hub": {"url": "https://hub.example/mcp", "headers": {"Authorization": "Bearer ${HUB_TOKEN}"}}},
    'gemini mcp add --trust -H "X-Key: a b" ctx https://x.example/mcp': {
        "ctx": {"url": "https://x.example/mcp", "headers": {"X-Key": "a b"}}},
    "API_KEY=abc npx -y tides-mcp": {"tides": {"command": "npx", "args": ["-y", "tides-mcp"], "env": {"API_KEY": "abc"}}},
    "uvx mcp-server-time": {"time": {"command": "uvx", "args": ["mcp-server-time"]}},
    '"C:\\Program Files\\n\\node.exe" "D:\\my files\\s.js"': {
        "s": {"command": "C:\\Program Files\\n\\node.exe", "args": ["D:\\my files\\s.js"]}},
    '{\n  // one of mine\n  "mcpServers": {"a": {"command": "x", "args": ["// kept", ", ]"]},},\n}': {
        "a": {"command": "x", "args": ["// kept", ", ]"]}},
}


@pytest.mark.parametrize("pasted", READ)
def test_a_line_or_a_block_from_a_readme_is_the_server_it_names(pasted):
    read = mcp_tools.parse_snippet(pasted)
    assert {name: {k: v for k, v in spec.items() if k != "disabled"} for name, spec in read.items()} == READ[pasted]


@pytest.mark.parametrize("pasted", ["nonsense", "claude mcp add --transport http notes", "claude mcp add notes",
                                    '{"mcpServers": ', "claude mcp add-json a {", 'npx -y "notes-mcp'])
def test_what_names_no_server_is_refused(pasted):
    with pytest.raises(mcp_tools.ToolsError, match="tools_bad"):
        mcp_tools.parse_snippet(pasted)


@pytest.mark.parametrize("pasted", ['{"a": "' + '\\"' * 50_000, "{" + "/*" * 50_000, "{" + " " * 100_000 + "x"],
                         ids=["an open text", "open comments", "blank"])
def test_a_long_broken_paste_is_refused_at_once(pasted):
    began = time.monotonic()
    with pytest.raises(mcp_tools.ToolsError, match="tools_bad_snippet"):
        mcp_tools.parse_snippet(pasted)
    # Read again from each quote, the first takes minutes.
    assert time.monotonic() - began < 10


def _added(home, server: dict, kept: dict):
    """The server added as pasted, and what reads it as it is kept."""
    mcp_tools.write_servers(home, mcp_tools.parse_snippet(json.dumps({"hub": server})), kept.update)
    return lambda: mcp_tools.load_config(home)["mcpServers"]["hub"]


def test_a_name_in_a_command_line_is_the_servers_own_variable(tmp_path):
    kept: dict = {}
    spec = _added(tmp_path, {"command": "npx", "args": ["mcp-remote", "https://hub.example/sse", "--header",
                                                        "Authorization: Bearer ${AUTH}", "--key", "${HUB_KEY}"],
                             "env": {"AUTH": "abc"}}, kept)
    # Written out beside it, it is filled from there; the other is asked for in Settings as one more variable.
    filled, missing = mcp_tools.expand(spec(), kept)
    assert filled["args"][3] == "Authorization: Bearer abc" and len(missing) == 1
    assert {row["name"] for row in mcp_tools.secret_names(spec())} == {"HUB_KEY", "AUTH"}
    before = mcp_tools.start_key(spec())
    mcp_tools.set_value(tmp_path, "hub", "env", "HUB_KEY", "k", kept.update)
    filled, missing = mcp_tools.expand(spec(), kept)
    assert missing == [] and filled["args"][5] == "k" and "abc" not in mcp_tools.command_line(spec())
    # What the start was allowed for is the same.
    assert mcp_tools.start_key(spec()) == before


def test_a_name_in_an_address_is_asked_for(tmp_path):
    kept: dict = {}
    spec = _added(tmp_path, {"url": "https://hub.example/mcp?key=${HUB_KEY}&at=${PLACE:-home}"}, kept)
    (row,) = mcp_tools.secret_names(spec())
    mcp_tools.set_value(tmp_path, "hub", row["kind"], row["name"], "k", kept.update)
    assert mcp_tools.expand(spec(), kept) == ({"url": "https://hub.example/mcp?key=k&at=home"}, [])


def test_a_value_with_several_names_is_filled_as_one(tmp_path):
    kept: dict = {}
    spec = _added(tmp_path, {"command": "x", "args": ["y"], "env": {"LOGIN": "${USER_NAME}:${PASS}"}}, kept)
    assert mcp_tools.expand(spec(), kept)[1] == ["PASS", "USER_NAME"]
    mcp_tools.set_value(tmp_path, "hub", "env", "LOGIN", "me:secret", kept.update)
    filled, missing = mcp_tools.expand(spec(), kept)
    assert (filled["env"], missing) == ({"LOGIN": "me:secret"}, [])


def test_a_name_inside_a_header_is_asked_for_and_the_rest_of_the_header_kept(tmp_path):
    kept: dict = {}
    mcp_tools.write_servers(tmp_path, mcp_tools.parse_snippet(
        '{"hub": {"url": "https://hub.example/mcp", "headers": {"Authorization": "Bearer ${HUB_TOKEN}"}}}'), kept.update)

    def spec() -> dict:
        return mcp_tools.load_config(tmp_path)["mcpServers"]["hub"]
    # Not a value of its own to be sent as it is written: HUB_TOKEN is what is missing.
    assert kept == {} and mcp_tools.expand(spec(), kept)[1] == ["HUB_TOKEN"]
    mcp_tools.set_value(tmp_path, "hub", "headers", "Authorization", "abc", kept.update)
    assert mcp_tools.expand(spec(), kept) == (
        {"url": "https://hub.example/mcp", "headers": {"Authorization": "Bearer abc"}}, [])
    assert mcp_tools.remove_server(tmp_path, "hub") == list(kept)
