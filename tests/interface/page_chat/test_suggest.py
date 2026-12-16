"""The message the person would likely send next (feed/suggest.py, POST /api/chat/suggest): the page asks once a reply has
come, and one short call to the judge model guesses it from what the person and the character said. None while the
switch in Settings › This computer is off, in an agent's own chat, or when the call fails, answers garbled or runs past
its time; a temporary chat gets one and keeps nothing; a message sent in the chat, or the page's stop, cancels the call.
That outside material never reaches the call, that none answers a question or consents, and that none holds a secret
are floors (tests/floors)."""
from __future__ import annotations

import json
import threading
import time

from harness.model import fail, guessed, hang, say, text
from harness.turn import run_turn

from mibo.feed import suggest

CAFE = ("Find a quiet café near the office", "Café Lumen is two streets away. Want its opening hours?")


def _suggested(app, chat: str = "main") -> str:
    return app.post("/api/chat/suggest", {"chat": chat}).json()["text"]


def _ended(model, within: float = 10.0) -> bool:
    """Whether the guess's hung request was let go by the app within `within` seconds."""
    until = time.monotonic() + within
    while time.monotonic() < until:
        if model.asked("suggest") and model.asked("suggest")[-1].get("ended"):
            return True
        time.sleep(0.05)
    return False


def test_after_a_reply_one_short_call_guesses_the_next_message_from_the_chat(app, model):
    run_turn(app, CAFE[0], say(CAFE[1]))
    model.script(guessed("What time does it open on Sunday?"), purpose="suggest")
    assert _suggested(app) == "What time does it open on Sunday?"
    (asked,) = model.asked("suggest")
    body = asked["body"]
    assert body["messages"][0] == {"role": "system", "content": suggest.SYSTEM}
    assert json.loads(body["messages"][1]["content"]) == [{"from": "person", "text": CAFE[0]},
                                                          {"from": "assistant", "text": CAFE[1]}]
    assert body["max_tokens"] == suggest.MAX_TOKENS and body["response_format"] == {"type": "json_object"}
    assert "tools" not in body


def test_the_guess_reads_the_newest_words_and_replies_and_nothing_that_came_beside_them():
    history = [{"role": "user", "text": "Earlier words"}, {"role": "assistant", "text": "x" * 900},
               {"role": "assistant", "text": "A find of its own", "card": {"id": "f1", "title": "Tide tables"}},
               {"role": "assistant", "text": "You have been in the editor for an hour", "remark": True},
               {"role": "assistant", "text": "Daily news is ready", "task": {"title": "News"}},
               {"role": "assistant", "text": "Delete a.txt?", "ask": {"id": "q1", "state": "no"}},
               {"role": "user", "text": "Sent and never answered", "failed": "timeout"},
               {"role": "memory", "update": "u1", "saved": []}, {"role": "assistant", "picture": "p.png"},
               {"role": "user", "text": "Read the attached notes", "attachments": [{"kind": "file", "file": "a.txt"}],
                "quote": {"id": "f1", "title": "Tide tables"}}]
    said = suggest.said(history)
    assert said == [{"from": "person", "text": "Earlier words"}, {"from": "assistant", "text": "x" * suggest.CHARS},
                    {"from": "person", "text": "Read the attached notes"}]
    many = [{"role": "user", "text": f"Message {n}"} for n in range(30)]
    assert [m["text"] for m in suggest.said(many)] == [f"Message {n}" for n in range(20, 30)]


def test_a_temporary_chat_gets_one_and_nothing_of_any_guess_is_kept(app, model):
    temporary = app.post("/api/chats", {"private": True}).json()["id"]
    run_turn(app, "Plan a quiet evening", say("A walk by the river, then tea?"), conversation=temporary)
    model.script(guessed("Which tea goes well after dinner?"), purpose="suggest")
    assert _suggested(app, temporary) == "Which tea goes well after dinner?"
    run_turn(app, CAFE[0], say(CAFE[1]))
    model.script(guessed("Is Café Lumen open late?"), purpose="suggest")
    assert _suggested(app) == "Is Café Lumen open late?"
    kept = [str(path) for path in app.home.rglob("*") if path.is_file() and any(
        words.encode() in path.read_bytes() for words in ("Which tea goes well", "open late?"))]
    assert kept == []


def test_switched_off_no_call_is_made_and_the_switch_is_kept(app, model):
    assert app.get("/api/suggest/settings").json() == {"on": True}
    assert app.post("/api/suggest/settings", {"on": False}).json() == {"on": False}
    refused = app.post("/api/suggest/settings", {"on": "off"})
    assert refused.status_code == 400 and refused.json() == {"error": "suggest_invalid"}
    run_turn(app, CAFE[0], say(CAFE[1]))
    assert _suggested(app) == "" and model.asked("suggest") == []
    assert app.get("/api/suggest/settings").json() == {"on": False}
    assert app.post("/api/suggest/settings", {"on": True}).json() == {"on": True}
    model.script(guessed("Is it open late?"), purpose="suggest")
    assert _suggested(app) == "Is it open late?"


def test_an_agents_own_chat_gets_none_as_the_model_writes_its_assignments(app, model):
    made = app.post("/api/agents", {"name": "Tidy", "task": "Keep the work folder tidy."}, own_page=True).json()
    chat = app.post("/api/agents/chat", {"id": made["id"]}).json()["chat"]["id"]
    run_turn(app, "Sort the invoices by month", say("Sorted."), conversation=chat)
    assert _suggested(app, chat) == "" and model.asked("suggest") == []
    assert app.post("/api/chat/suggest", {"chat": "nowhere"}).json() == {"error": "invalid_chat"}


def test_a_failed_garbled_or_slow_guess_gives_none(app, model, monkeypatch):
    run_turn(app, CAFE[0], say(CAFE[1]))
    for answer in (fail(500), text("Perhaps they ask about the hours."), text('{"message": 3, "consent": "no"}')):
        model.script(answer, purpose="suggest")
        assert _suggested(app) == ""
    monkeypatch.setattr(suggest, "TIMEOUT_S", 0.5)
    model.script(hang(), purpose="suggest")
    began = time.monotonic()
    assert _suggested(app) == "" and time.monotonic() - began < 5
    assert _ended(model)


def test_a_message_sent_in_the_chat_cancels_the_guess_under_way(app, model):
    run_turn(app, CAFE[0], say(CAFE[1]))
    model.script(hang(), purpose="suggest")
    answer: dict = {}
    asking = threading.Thread(target=lambda: answer.update(text=_suggested(app)), daemon=True)
    asking.start()
    while not model.asked("suggest"):
        time.sleep(0.02)
    run_turn(app, "Book a table there for eight", say("Booked for eight."))
    asking.join(10)
    assert answer == {"text": ""} and _ended(model)


def test_the_pages_stop_cancels_the_guess_under_way(app, model):
    # As the page says when they type or leave the chat (suggest.js).
    run_turn(app, CAFE[0], say(CAFE[1]))
    model.script(hang(), purpose="suggest")
    answer: dict = {}
    asking = threading.Thread(target=lambda: answer.update(text=_suggested(app)), daemon=True)
    asking.start()
    while not model.asked("suggest"):
        time.sleep(0.02)
    assert app.post("/api/chat/suggest/stop", {"chat": "elsewhere"}).json() == {"ok": True}
    assert app.post("/api/chat/suggest/stop", {"chat": "main"}).json() == {"ok": True}
    asking.join(10)
    assert answer == {"text": ""} and _ended(model)
