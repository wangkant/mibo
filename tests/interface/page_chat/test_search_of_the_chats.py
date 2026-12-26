"""The person's own search of their chats (/api/chats/search): every message of theirs and of the character's, and every
chat's name, that holds all the words typed, whatever their case and wherever they stand, the newest first, each with
the part that holds them. A “Temporary chat” is in no search, and neither is what the chat keeps and does not show."""
from __future__ import annotations

from mibo.engine import pagechat


def _say(room, *said: tuple[str, str, str]) -> None:
    room.append([{"role": role, "text": text, "at": f"{day}T09:00:00+00:00"} for role, text, day in said])
    room.save()


def _found(app, words: str) -> list[dict]:
    return app.post("/api/chats/search", {"words": words}).json()["found"]


def test_messages_that_hold_every_word_come_newest_first_with_the_part_that_holds_them(app):
    main = app.workspace.main_chat
    long = "Here is the plan. " + "Walk along the river. " * 60 + "Dinner: **Saffron** risotto for two."
    _say(main, ("user", "Do we have saffron?", "2026-01-05"), ("assistant", long, "2026-03-02"),
         ("memory", "saffron", "2026-03-03"), ("user", "Good night", "2026-03-04"))
    answer, asked = _found(app, "saffron")
    assert (asked["text"], asked["mine"], asked["seq"], asked["chat"]) == ("Do we have saffron?", True, 1, "main")
    assert "Dinner: Saffron risotto for two." in answer["text"] and "mine" not in answer and answer["seq"] == 2
    assert len(answer["text"]) <= pagechat.FOUND_CHARS and answer["text"].startswith("…")
    # Every word, in any order.
    assert [row["seq"] for row in _found(app, "risotto  SAFFRON")] == [2]
    assert _found(app, "saffron rice") == [] and _found(app, "  ") == []


def test_a_chat_is_found_by_its_name_and_a_temporary_one_by_nothing(app):
    kept, private = (app.workspace.room(app.post("/api/chats", {"private": on}).json()["id"]) for on in (False, True))
    kept.title = "Lisbon trip"
    _say(kept, ("user", "Which tram goes up the hill?", "2026-02-01"))
    private.append([{"role": "user", "text": "A tram in Lisbon"}])
    (row,) = _found(app, "lisbon")
    assert (row["chat"], row["title"], row["seq"], row["text"]) == (kept.id, "Lisbon trip", 0, "")
    assert [found["chat"] for found in _found(app, "tram")] == [kept.id]


def test_more_than_a_list_holds_is_said(app):
    _say(app.workspace.main_chat, *[("user", f"day {n}", "2026-02-01") for n in range(pagechat.FOUND_MOST + 1)])
    value = app.post("/api/chats/search", {"words": "day"}).json()
    assert len(value["found"]) == pagechat.FOUND_MOST and value["more"] is True
