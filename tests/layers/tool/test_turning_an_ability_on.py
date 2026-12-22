"""The question that turns acting on from the chat (/api/turnon/ask, panels/turnon.py): the person's yes sets the one
mode to automatic review, a no or no answer leaves it off and says which, an ability already on is not asked about,
and an ability the route does not know is refused. The card's question is a stand-in that answers at once. The
window tools (engine/surface.py) read the programs switch each time they are about to read a window."""
from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from mibo.engine import surface, turnon
from mibo.panels import turnon as route
from mibo.safety import cardwait
from mibo.safety.acting import Modes


def _modes(home: Path) -> Modes:
    return Modes(home / "runtime" / "desktop")


@pytest.fixture
def asked(monkeypatch):
    """The questions put in the chat; the test sets `answer` to what the person says."""
    seen = SimpleNamespace(cards=[], answer=None)

    async def ask(self, card, conversation, what, ended=None, *, yes=True, no=False, risk="act", typed=True,
                  always=None, alone=False):
        seen.cards.append((card["feature"], conversation, what["en"]))
        return seen.answer

    monkeypatch.setattr(cardwait.Card, "ask", ask)
    return seen


@pytest.fixture
def client(tmp_path):
    app = FastAPI()

    async def body(request):
        return await request.json()

    route.mount(app, SimpleNamespace(home=str(tmp_path)), body)
    return TestClient(app)


@pytest.mark.parametrize(("answer", "status", "mode"), [(True, "on", "auto"), (False, "declined", "off"),
                                                        (None, "unanswered", "off")])
def test_only_their_yes_turns_acting_on(client, asked, tmp_path, answer, status, mode):
    _modes(tmp_path).set("off")
    asked.answer = answer
    reply = client.post("/api/turnon/ask", json={"feature": "programs", "conversation": "main"})
    assert reply.status_code == 200 and reply.json() == {"status": status}
    assert _modes(tmp_path).mode() == mode
    assert asked.cards == [("programs", "main", turnon.card_of("programs")["en"]["title"])]


def test_an_ability_already_on_is_not_asked_about(client, asked, tmp_path):
    _modes(tmp_path).set("auto")
    reply = client.post("/api/turnon/ask", json={"feature": "computer", "conversation": "main"})
    assert reply.json() == {"status": "on"} and asked.cards == []


@pytest.mark.parametrize("payload", [{"feature": "camera", "conversation": "main"},
                                     {"feature": "programs", "conversation": 7}])
def test_an_unknown_ability_or_conversation_is_refused_without_asking(client, asked, tmp_path, payload):
    _modes(tmp_path).set("off")
    reply = client.post("/api/turnon/ask", json=payload)
    assert reply.status_code == 400 and reply.json() == {"error": "generic"}
    assert _modes(tmp_path).mode() == "off" and asked.cards == []


def test_the_window_tools_read_the_programs_switch_when_they_are_used(monkeypatch, tmp_path):
    asked = []

    async def use(agent, feature, folder, lookups):
        asked.append(feature)
        return "Error: reading other programs is off."

    monkeypatch.setattr(turnon, "use", use)
    monkeypatch.setattr(turnon, "off", lambda home: ["programs"])
    assert asyncio.run(surface._programs_on(None, tmp_path, None)) == "Error: reading other programs is off."
    monkeypatch.setattr(turnon, "off", lambda home: [])
    assert asyncio.run(surface._programs_on(None, tmp_path, None)) == "" and asked == ["programs"]
