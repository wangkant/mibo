"""The connector market (mibo/connectors/mcp_market.py). The official MCP Registry: it asks the registry's frozen API,
offers and installs only versions the registry marks active, so a server its publisher deprecated or deleted is never
offered, and it does not send a search the registry would refuse; a value its publisher fixed is set, not asked for. An
update goes forward only. The shipped list: every entry has its place and its words, and a search's words find what the
character may offer. Other apps' servers are read as each app writes them."""
from __future__ import annotations

import json
import sys
import time

import pytest

from mibo.connectors import mcp_market, mcp_tools
from mibo.skills.market import layout
from mibo.text.chatlangs import CODES
from mibo.web import ingestion, reach

OFFICIAL = "io.modelcontextprotocol.registry/official"


def _item(name: str, status: str) -> dict:
    """One registry answer as the registry writes it: server.json and the registry's own record of it."""
    return {"server": {"name": name, "description": "Weather for a place.", "version": "1.0.0",
                       "packages": [{"registryType": "npm", "identifier": "weather-mcp", "version": "1.0.0",
                                     "transport": {"type": "stdio"}}]},
            "_meta": {OFFICIAL: {"status": status, "isLatest": True}}}


ACTIVE, DEPRECATED, DELETED = "io.example/weather", "io.example/weather-old", "io.example/weather-gone"
ANSWERS = {ACTIVE: _item(ACTIVE, "active"), DEPRECATED: _item(DEPRECATED, "deprecated"),
           DELETED: _item(DELETED, "deleted")}


@pytest.fixture
def registry(monkeypatch) -> list[str]:
    """A stand-in registry behind the guarded fetch; returns the addresses asked."""
    asked: list[str] = []

    async def fetch(url, **_):
        asked.append(url)
        if "/versions/latest" in url:
            name = url.split("/servers/")[1].split("/versions")[0].replace("%2F", "/")
            body = ANSWERS[name]
        else:
            body = {"servers": list(ANSWERS.values()), "metadata": {"count": len(ANSWERS)}}
        return ingestion.SafeFetchResult(url, 200, {}, json.dumps(body).encode())

    async def answers(runtime, host):
        return True

    monkeypatch.setattr(ingestion, "safe_fetch_url", fetch)
    monkeypatch.setattr(reach, "answers", answers)
    return asked


async def test_a_registry_search_offers_only_active_servers_from_the_frozen_api(tmp_path, registry) -> None:
    found = await mcp_market.search(tmp_path, "weather-active-only")
    assert [one["id"] for one in found] == [ACTIVE]
    assert registry and all(url.startswith("https://registry.modelcontextprotocol.io/v0.1/") for url in registry)


async def test_a_deprecated_or_deleted_server_cannot_be_looked_up_to_install(tmp_path, registry) -> None:
    assert (await mcp_market.by_id(ACTIVE))["id"] == ACTIVE
    for name in (DEPRECATED, DELETED):
        with pytest.raises(mcp_tools.ToolsError, match="market_gone"):
            await mcp_market.by_id(name)
    assert all(url.startswith("https://registry.modelcontextprotocol.io/v0.1/") for url in registry)


async def test_a_search_too_short_for_the_registry_finds_nothing_and_asks_nothing(tmp_path, registry) -> None:
    assert await mcp_market.search(tmp_path, "ai") == []
    assert registry == []


@pytest.mark.parametrize(("latest", "pinned", "newer"), [
    ("1.9.0", "2.0.0-beta.1", False), ("2.0.0", "2.0.0-beta.1", True), ("2.0.0-beta.10", "2.0.0-beta.9", True),
    ("0.0.1a9", "0.0.1a8", True), ("0.0.1", "0.0.1a9", True), ("1.10.0", "1.9.9", True), ("1.0.0", "1.0", False),
    ("1.0rc1", "1.0", False), ("1.0.post1", "1.0", True), ("2026.12.18", "2026.11.18", True)])
def test_an_update_is_a_later_version_never_an_earlier_one(tmp_path, latest, pinned, newer) -> None:
    mcp_tools.write_servers(tmp_path, {"notes": {"command": "npx", "args": ["-y", f"notes-mcp@{pinned}"]}}, lambda v: None)
    mcp_tools.desktop_dir(tmp_path).mkdir(parents=True, exist_ok=True)
    mcp_market._latest_path(tmp_path).write_text(json.dumps({"npm:notes-mcp": {"version": latest, "at": time.time()}}))
    view = mcp_market.annotate({"servers": [{"name": "notes"}]}, tmp_path)
    assert (view["servers"][0]["latest"], view["updates"]) == ((latest, 1) if newer else ("", 0))


@pytest.mark.parametrize("word", ["notes-mcp@latest", "notes-mcp@^1.2", "notes-mcp"])
def test_a_tag_or_a_range_pins_no_version(tmp_path, word) -> None:
    mcp_tools.write_servers(tmp_path, {"notes": {"command": "npx", "args": ["-y", word]}}, lambda v: None)
    (row,) = mcp_market.annotate({"servers": [{"name": "notes"}]}, tmp_path)["servers"]
    assert row["unpinned"] and (row["version"], row["latest"]) == ("", "")


def test_a_value_the_publisher_set_is_shown_and_not_asked_for() -> None:
    item = _item(ACTIVE, "active")
    item["server"]["packages"][0]["environmentVariables"] = [
        {"name": "AUTH_MODE", "value": "device"}, {"name": "CITY", "isRequired": True},
        {"name": "HEADER", "value": "Bearer {token}", "variables": {"token": {"isSecret": True}}}]
    one = mcp_market.entry(item)
    (way,) = one["ways"]
    # One with a part of its own to fill is not fixed.
    assert [row["name"] for row in way["inputs"]] == ["CITY", "HEADER"]
    assert way["where"] == "AUTH_MODE=device npx -y weather-mcp@1.0.0"
    servers, _ = mcp_market.build(one, 0, {"env:CITY": "Oslo"}, "weather")
    assert servers["weather"]["env"] == {"AUTH_MODE": "device", "CITY": "Oslo"}


def test_a_token_in_a_header_is_kept_by_itself_so_that_a_new_one_replaces_it_alone(tmp_path) -> None:
    github = next(one for one in mcp_market.shipped()["servers"] if one["name"] == "github")
    servers, kept = mcp_market.build(github, 0, {"url:token": "first"}, "github")
    mcp_tools.write_servers(tmp_path, servers, kept.update)
    assert "first" not in mcp_tools.config_path(tmp_path).read_text(encoding="utf-8")

    def sent() -> str:
        return mcp_tools.expand(mcp_tools.load_config(tmp_path)["mcpServers"]["github"], kept)[0]["headers"]["Authorization"]
    assert sent() == "Bearer first"
    # In Settings the field is named by its header: the token alone, or typed after "Bearer".
    for typed in ("second", "Bearer third"):
        mcp_tools.set_value(tmp_path, "github", "headers", "Authorization", typed, kept.update)
        assert sent() == f"Bearer {typed.split()[-1]}"


def test_each_shipped_entry_has_its_place_its_words_and_a_name_of_its_own() -> None:
    entries, places = mcp_market.shipped()["servers"], layout()
    assert len({one["name"] for one in entries}) == len({one["id"] for one in entries}) == len(entries)
    for one in entries:
        assert one["category"] in places and (not one["sub"] or one["sub"] in places[one["category"]]), one["id"]
        # Each language of the interface its own words; a name that is the same everywhere is written once.
        labels = [row["label"] for way in one["ways"] for row in way["inputs"]]
        assert all(words.keys() == set(CODES) for words in (one["about"], *labels)) and one["title"]["en"], one["id"]
        for way in one["ways"]:
            assert way["kind"] == "remote" or way["version"], one["id"]


@pytest.mark.parametrize(("query", "first"), [("notion pages", "notion"), ("read my email", "zapier"),
                                              ("日历", "zapier"), ("train tickets", "12306")])
def test_a_searchs_words_find_what_may_be_connected(tmp_path, query, first) -> None:
    assert mcp_market.addable(tmp_path, query)[0]["name"] == first


@pytest.mark.parametrize("query", ["search the web", "read a file", "find files in a folder", "search and replace"])
def test_nothing_is_offered_for_what_the_app_does_itself_nor_for_a_common_word(tmp_path, query) -> None:
    assert mcp_market.addable(tmp_path, query) == []


def test_nothing_is_offered_that_is_there(tmp_path) -> None:
    mcp_tools.write_servers(tmp_path, {"pages": {"url": "https://mcp.notion.com/mcp"}}, lambda v: None)
    assert "notion" not in [one["name"] for one in mcp_market.addable(tmp_path, "notion")]


VS_CODE = """{
  // Kept by VS Code, which takes comments and a last comma.
  "servers": {"issues": {"type": "http", "url": "https://issues.example/mcp",
    "headers": {"Authorization": "Bearer ${input:token}"}},}
}"""
CODEX = """[mcp_servers.plans]
url = "https://plans.example/mcp"
bearer_token_env_var = "PLANS_TOKEN"
[mcp_servers.shapes]
command = "npx"
args = ["-y", "shapes-mcp"]
enabled = false
"""


@pytest.mark.parametrize(("app", "file", "written"), [
    ("VS Code", "mcp.json", VS_CODE),
    pytest.param("Codex", "config.toml", CODEX,
                 marks=pytest.mark.skipif(sys.version_info < (3, 11), reason="Python 3.10 has no TOML reader"))])
def test_servers_come_over_from_each_app_as_it_writes_them(tmp_path, monkeypatch, app, file, written) -> None:
    (tmp_path / file).write_text(written, encoding="utf-8")
    monkeypatch.setattr(mcp_market, "places", lambda: [(app, tmp_path / file)])
    home, kept = tmp_path / "home", {}
    home.mkdir()
    found = mcp_market.other_apps(home)
    assert found and all(not row["problem"] for row in found)
    mcp_market.import_from(home, [row["key"] for row in found], kept.update)
    servers = mcp_tools.load_config(home)["mcpServers"]
    # A value the other app filled in by itself is asked for here, what stood around it kept.
    named = "issues" if app == "VS Code" else "plans"
    (missing,) = mcp_tools.expand(servers[named], kept)[1]
    assert kept == {} and servers[named]["headers"]["Authorization"] == "Bearer ${" + missing + "}"
    if app == "Codex":
        assert servers["shapes"]["disabled"] is True and servers["shapes"]["args"] == ["-y", "shapes-mcp"]
