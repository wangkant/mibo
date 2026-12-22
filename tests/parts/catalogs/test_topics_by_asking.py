"""The topics recommendations lean to, changed by asking the character (engine/appmap.py, recs/topics): the list given
replaces the one kept, the platforms and an agreement to read a feed stay as they were, and nothing is asked."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from harness.app import TOKEN

from mibo.app import welcome
from mibo.engine import appmap
from mibo.feed import reactions as feed
from mibo.safety import cardwait

HEADERS = {welcome.TOKEN_HEADER: TOKEN}


@pytest.fixture
def client(workspace, monkeypatch):
    async def ask(*args, **options):
        raise AssertionError("a topic was asked about")
    monkeypatch.setattr(cardwait.Card, "ask", ask)
    client = TestClient(welcome.create_app(workspace.home, TOKEN, workspace=workspace), base_url="http://127.0.0.1")
    client.app.state.sources = SimpleNamespace(ask=lambda **kw: None)
    return client


def change(client, value: str) -> str:
    return client.post("/api/settings", headers=HEADERS, json={"conversation": "main", "do": "change", "item": "recs/topics",
                                                               "value": value}).json()["status"]


def test_the_topics_are_replaced_by_the_list_asked_for_and_nothing_else_moves(client, workspace):
    runtime = workspace.home / "runtime"
    feed.agree(runtime)
    feed.keep_platforms(runtime, ["bilibili.com"])
    assert change(client, "tide pools, 做饭、space travel") == "changed"
    assert feed.load_topics(runtime) == ["tide pools", "做饭", "space travel"]
    assert feed.load_platforms(runtime) == ["bilibili.com"] and feed.agreed(runtime)
    assert change(client, "tide pools") == "changed" and feed.load_topics(runtime) == ["tide pools"]
    assert change(client, "tide pools") == "same" and change(client, " ") == "invalid"
    assert change(client, "none") == "changed" and feed.load_topics(runtime) == []


def test_the_topics_have_no_page_to_open(client):
    assert appmap.BY_ID["recs/topics"].page in appmap.OWN
    listed = client.post("/api/settings", headers=HEADERS, json={"conversation": "main", "do": "list", "item": "recs"}).json()
    assert "recs/topics" in [row["id"] for row in listed["items"]]
