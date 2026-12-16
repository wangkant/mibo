"""Nothing the character found comes to the person unasked: with finds waiting, the first run done and a day gone
by, looking at the main chat, new finds coming in and the pet's own look bring no find; asked for, one comes (the
pet's menu at once, the chat's + menu with its sentence as the message). A find an older version brought unasked
still reaches the model in their next message as an aside, apart from what they were talking about, while a card
their message answers is named as what they reply to."""
from __future__ import annotations

import json
import time

import pytest
from harness.clock import Clock
from harness.finds import Shelf
from harness.model import say

from mibo.app import welcome
from mibo.feed import life
from mibo.text.textproc import USER_DATA_OPEN

LINE = "A ride across the high passes, filmed the whole way."


@pytest.fixture
def waiting(app, monkeypatch):
    """The app past its first run with two finds on the shelf, a day after they came. The clock stands on a whole
    second: an event is kept to the millisecond, and one rounded up past a clock that stands still would count
    as not yet made."""
    clock = Clock(monkeypatch, int(time.time()))
    welcome.save_app_settings(app.workspace.desktop, toured=True)
    shelf = Shelf(app.home / "runtime", clock, monkeypatch)
    shelf.finds = [shelf.add("Riding the high passes", site="video.example", kind="video", length=1200),
                   shelf.add("A field guide to moss", site="moss.example")]
    clock.move(86400)
    return shelf


def _said(app) -> str:
    """Their last message as the last reply request carried it, without the turn context."""
    body = [r["body"] for r in app.model.requests if r.get("purpose") == "reply"][-1]
    last = next(m for m in reversed(body["messages"]) if m["role"] == "user")["content"]
    return last[last.index(USER_DATA_OPEN):]


def test_a_look_at_the_main_chat_new_finds_or_the_pets_look_bring_nothing(app, waiting):
    for _ in range(2):
        assert app.get("/api/chat/history").status_code == 200
    # The first run ending is one of the moments something new is looked for (workspace.found).
    assert app.post("/api/look/toured").status_code == 200
    assert app.get("/api/feed/next").json() == {"item": None}
    # No find in the chat, and no call asked of the model for one (the pick is a "reply" to the scripted model).
    assert app.workspace._main.shared() == [] and app.model.asked() == []
    assert waiting.events() == []


def test_a_find_asked_for_comes_on_the_card_at_once_and_in_the_chat_with_its_sentence(app, waiting):
    ids = {find.id for find in waiting.finds}
    app.model.script(say(""))
    first = app.get("/api/feed/next?now=true").json()["item"]
    assert first["id"] in ids
    assert app.post("/api/feed/react", {"id": first["id"], "action": "seen", "surface": "card"}).status_code == 200
    (other,) = ids - {first["id"]}
    app.model.script(say(json.dumps({"id": other, "line": LINE, "tie": "", "from": ""})))
    assert app.post("/api/compose/recommend").json()["count"] == 1
    (brought,) = app.workspace._main.shared()
    assert (brought["card"]["id"], brought["text"]) == (other, LINE) and "unasked" not in brought


def test_a_find_once_brought_unasked_is_still_an_aside_and_a_card_they_answer_what_they_reply_to(app, turn, waiting):
    room = app.workspace._main
    turn("compare the two phones' battery life", say("The Pixel lasts about two hours longer."))
    room.append([life.said(waiting.finds[0]) | {"text": LINE, "unasked": True}])
    turn("put the result above in a table", say("| phone | hours |"))
    said = _said(app)
    assert "[aside" in said and LINE in said and "[reply" not in said
    room.append([life.said(waiting.finds[1]) | {"unasked": True}])
    app.model.script(say("About twenty minutes."))
    assert app.post("/api/chat", {"text": "how long is it?", "reply_to": waiting.finds[1].id}).status_code == 200
    said = _said(app)
    assert "[aside" not in said and said.count("[reply Mibo:") == 1 and "A field guide to moss" in said
