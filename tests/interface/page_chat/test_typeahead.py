"""What the chat box offers while the person types (typeahead.py, GET /api/chat/typeahead): their own earlier
messages from every kept chat, newest first and each once, and the words of the chat on screen, its names and file
names; nothing in a “Temporary chat” and nothing said in one, and nothing from an agent's own chat, where the model
writes what the agent is assigned. That no secret is offered is a floor (tests/floors/secrets)."""
from __future__ import annotations

import base64
import time

from harness.clock import Clock
from harness.model import say
from harness.turn import run_turn


def _offered(app, chat: str = "main") -> dict:
    return app.get(f"/api/chat/typeahead?chat={chat}").json()


def test_their_earlier_messages_are_offered_newest_first_each_once_from_every_kept_chat(app, monkeypatch):
    clock = Clock(monkeypatch, time.time())
    plain = app.post("/api/chats").json()["id"]
    for said, chat in [("Summarize the news", "main"), ("Plan a week of dinners", plain),
                       ("Summarize the news", "main"), ("What's the weather in Lisbon?\nAnd tomorrow?", plain)]:
        run_turn(app, said, say("Done."), conversation=chat)
        clock.move(60)
    lines = ["What's the weather in Lisbon?\nAnd tomorrow?", "Summarize the news", "Plan a week of dinners"]
    assert _offered(app)["lines"] == lines and _offered(app, plain)["lines"] == lines


def test_a_temporary_chat_is_offered_nothing_and_what_is_said_there_is_offered_nowhere(app):
    run_turn(app, "Book a table for two", say("Done."))
    temporary = app.post("/api/chats", {"private": True}).json()["id"]
    run_turn(app, "My locker tag says QZXV-4512", say("Noted."), conversation=temporary)
    assert _offered(app, temporary) == {"lines": [], "words": []}
    offered = _offered(app)
    assert offered["lines"] == ["Book a table for two"] and "QZXV-4512" not in offered["words"]


def test_an_agents_own_chat_gives_no_earlier_messages_but_its_words_finish_words_there(app):
    made = app.post("/api/agents", {"name": "Tidy", "task": "Keep the work folder tidy."}, own_page=True).json()
    chat = app.post("/api/agents/chat", {"id": made["id"]}).json()["chat"]["id"]
    run_turn(app, "Sort the invoices by month", say("Sorted."), conversation=chat)
    run_turn(app, "Book a table for two", say("Done."))
    assert _offered(app)["lines"] == _offered(app, chat)["lines"] == ["Book a table for two"]
    assert "invoices" in _offered(app, chat)["words"] and "invoices" not in _offered(app)["words"]


def test_the_chats_words_hold_its_names_and_file_names_and_no_numbers_or_runs_of_han(app):
    notes = {"kind": "file", "name": "notes-march.txt", "data": base64.b64encode(b"tide tables").decode()}
    run_turn(app, "Compare it with quarterly-report_v2.pdf", say("Marguerite sent 2024 figures; 报告在这里。"),
             attachments=[notes])
    words = _offered(app)["words"]
    assert {"quarterly-report_v2.pdf", "notes-march.txt", "Marguerite", "Compare", "figures"} <= set(words)
    assert words.index("Marguerite") < words.index("Compare"), "the newest words come first"
    assert "2024" not in words and not any("报告" in word for word in words)
    assert app.get("/api/chat/typeahead?chat=nowhere").status_code == 400
