"""The person's own search of their chats (/api/chats/search): every message of theirs and of the character's, every
step of a reply (what it did, the files it made or gave) and every chat's name that holds all the words typed, whatever
their case and wherever they stand, a word of one or two Chinese characters among them, the newest first, each with the
part that holds them. A “Temporary chat” is in no search, and neither is what the chat keeps and does not show; a chat
deleted leaves the chats' index with every byte of its words, and words forgotten leave the steps that held them."""
from __future__ import annotations

from harness.model import call, say
from harness.turn import run_turn

from mibo.engine import pagechat
from mibo.store import chatindex, db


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


def test_a_reply_is_found_by_what_it_did_and_the_files_it_made_or_gave(app):
    main = app.workspace.main_chat
    main.append([{"role": "user", "text": "Tidy the budget", "at": "2026-03-01T09:00:00+00:00"},
                 {"role": "assistant", "text": "Edited the sheet as asked.", "at": "2026-03-01T09:00:09+00:00", "trace": [
                     {"tool": "shell", "what": "Edited the sheet", "cmd": "edit_file", "out": "Changed the sheet.",
                      "status": "done", "code": "0", "file": "D:/work/budget-2026.xlsx"},
                     {"tool": "presented", "what": "20260301", "told": "summary-march.pdf"},
                     {"tool": "look", "what": "Read Quarterly figures"}]}])
    main.save()
    (row,) = _found(app, "BUDGET-2026")
    assert (row["chat"], row["seq"], row["step"]) == ("main", 2, "shell") and "mine" not in row
    assert row["text"] == "Edited the sheet · D:/work/budget-2026.xlsx"
    assert [r["step"] for r in _found(app, "summary-march")] == ["presented"]
    assert [r["step"] for r in _found(app, "quarterly figures")] == ["look"]
    # Not by its tool's name or its turn's token; a reply its own words find is listed once, by them.
    assert _found(app, "look") == [] and _found(app, "20260301") == []
    assert [(r["seq"], "step" in r) for r in _found(app, "sheet")] == [(2, False)]


def test_a_word_of_one_or_two_chinese_characters_is_found(app):
    _say(app.workspace.main_chat, ("user", "我家猫叫芝麻糊", "2026-01-05"), ("assistant", "好可爱的名字", "2026-01-05"))
    assert [row["seq"] for row in _found(app, "芝麻")] == [1]
    assert [row["seq"] for row in _found(app, "猫")] == [1]
    assert [row["seq"] for row in _found(app, "名字 可爱")] == [2]


def test_a_deleted_chat_leaves_the_index_with_every_byte_of_its_words(app):
    kept = app.workspace.room(app.post("/api/chats").json()["id"])
    _say(kept, ("user", "Zanzibar quokka ferry", "2026-02-01"))
    runtime = app.home / "runtime"
    assert [row["chat"] for row in _found(app, "quokka")] == [kept.id]
    assert app.post("/api/chats/delete", {"id": kept.id}).json() == {"ok": True}
    assert _found(app, "quokka") == []
    assert db.at(runtime).read("SELECT count(*) FROM search_docs WHERE owner = ?", (kept.id,)) == [(0,)]
    assert not [path.name for path in runtime.glob(db.FILE + "*") if not path.name.endswith("-shm")
                and chatindex.fold("Zanzibar quokka").encode() in path.read_bytes()]


def test_words_forgotten_leave_the_steps_a_reply_is_found_by(app):
    # Said in the chat first: a forget asks only for words kept or said.
    run_turn(app, "Which ferry goes to Moonbay pier?", say("The 9:40 one."))
    main = app.workspace.main_chat
    main.append([{"role": "assistant", "text": "Booked.", "at": "2026-03-01T09:00:00+00:00", "trace": [
        {"tool": "look", "what": "Read the Moonbay pier timetable"},
        {"tool": "shell", "what": "Saved the timetable", "cmd": "write_file", "out": "Saved.", "status": "done", "code": "0",
         "file": "D:/trips/moonbay-ferry.pdf"},
        {"tool": "presented", "what": "20260301", "told": "moonbay-ferry.pdf"}]}])
    main.save()
    assert [("step" in row) for row in _found(app, "moonbay")] == [False, True]
    run_turn(app, "Forget Moonbay, in the chats too", call("memory", action="forget", words="Moonbay", chats=True),
             say("Done."))
    # Their own message asking it stays, as a forget's does; no step of the reply holds the word.
    assert not [row for row in _found(app, "moonbay") if "step" in row]
    steps = next(m for m in main.history if m.get("text") == "Booked.")["trace"]
    assert "moonbay" not in " ".join(map(chatindex.step_words, steps)).lower() and steps[2]["what"] == "20260301"
