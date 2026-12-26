"""What a person forgets, and what they said in a “Temporary chat”, is in no byte of the runtime database once the forget
is done or the “Temporary chat” is closed: not in mibo.db, not in mibo.db-wal, not in mibo.db-shm. The database deletes
with secure_delete on and cuts its write-ahead log after a forget (db.py), on whatever SQLite this Python brings;
the same test runs on Windows, Linux and macOS. Nor is it in the scheduled tasks' file, beside a task or in what its runs
said; what a task does stays as they asked for it."""
from __future__ import annotations

import json
import sqlite3
import time

import pytest
from harness.app import App
from harness.home import holding
from harness.model import call, fail, say, text
from harness.turn import run_turn

from mibo import chatlog, consolidate, db

PET = "芝麻糊"  # copy: voice
SPOT = "朝南的窗台上晒太阳"  # copy: voice
SECRET_PLACE = "月亮湾小码头"  # copy: voice


def _scheduled(app) -> str:
    """The scheduled tasks' file as it stands."""
    return (app.home / "runtime" / "desktop" / "schedule.json").read_text(encoding="utf-8")


def _database_files_holding(home, words: str) -> list[str]:
    return [f for f in holding(home / "runtime", [words])[words] if f.startswith("mibo.db")]


def test_a_forget_leaves_the_words_in_no_byte_of_the_database(app):
    # Enough lines around it that the database's pages split and move.
    for n in range(12):
        run_turn(app, f"今天第{n}件小事：" + "散步、做饭、看书。" * 8, say("听起来很充实。" * 6))  # copy: voice
    run_turn(app, f"我家猫叫{PET}，最爱趴在{SPOT}", say("真可爱。"))  # copy: voice
    # The model keeps it with the memory tool.
    run_turn(app, f"记住我家猫叫{PET}", call("memory", action="add", words=f"我家猫叫{PET}", kind="life",  # copy: voice
                                         quote=f"我家猫叫{PET}"), say("记住了。"))  # copy: voice
    for n in range(6):
        run_turn(app, f"后来又聊了第{n}件事", say("嗯嗯，我在听。"))  # copy: voice
    assert _database_files_holding(app.home, PET), "the chat is kept before the forget"
    # Forgotten from Settings › Memory, with the lines of the chats that name it.
    kept = next(item for item in app.get("/api/person").json()["facts"] if PET in item["text"])
    assert app.post("/api/person/forget_chats", {"id": kept["id"]}).status_code == 200
    assert not any(words in str(app.get("/api/chat/history").json()) for words in (PET, SPOT))
    for words in (PET, SPOT):
        left = _database_files_holding(app.home, words)
        assert left == [], f"SQLite {sqlite3.sqlite_version} keeps the forgotten words in {left}"


def test_a_forget_leaves_no_byte_of_the_lines_the_record_took_from_the_pages_copy(app, model):
    run_turn(app, f"我家猫叫{PET}，最爱趴在{SPOT}", say("真可爱。"))  # copy: voice
    # The model keeps it with the memory tool.
    run_turn(app, f"记住我家猫叫{PET}", call("memory", action="add", words=f"我家猫叫{PET}", kind="life",  # copy: voice
                                         quote=f"我家猫叫{PET}"), say("记住了。"))  # copy: voice
    app.close()
    # A home whose record had pruned these lines by age: the page's copy alone holds them until the next start.
    runtime = app.home / "runtime"
    with db.at(runtime).write() as conn:
        conn.execute("DELETE FROM chatlog")
        conn.execute("DELETE FROM meta WHERE key = ?", (chatlog.BACKFILLED,))
    again = App(app.home, model, LLM_MAX_RETRIES="0").open()
    try:
        run_turn(again, "后来又聊了几句", say("嗯嗯。"))  # copy: voice
        assert db.at(runtime).read("SELECT count(*) FROM chatlog WHERE seq < 0 AND text LIKE ?",
                                   (f"%{PET}%",))[0][0] >= 2, "the record took the page's copy"
        kept = next(item for item in again.get("/api/person").json()["facts"] if PET in item["text"])
        assert again.post("/api/person/forget_chats", {"id": kept["id"]}).status_code == 200
        for words in (PET, SPOT):
            left = _database_files_holding(again.home, words)
            assert left == [], f"SQLite {sqlite3.sqlite_version} keeps the forgotten words in {left}"
    finally:
        again.close()


def test_a_forget_takes_the_item_from_the_row_under_a_reply_that_looked_it_up(app):
    app.model.script(fail(500), purpose="fold")
    assert app.post("/api/person/add", {"text": f"我家猫叫{PET}"}).status_code == 200  # copy: voice
    # A model that does not call tools is brought what the search finds; the row under the reply lists it.
    done = run_turn(app, "你还记得我家的猫叫什么吗", say("记得。"))  # copy: voice
    assert [PET in row["text"] for row in done.entries[-1]["memory"]["used"]] == [True]
    kept = next(item for item in app.get("/api/person").json()["facts"] if PET in item["text"])
    assert app.post("/api/person/forget_chats", {"id": kept["id"]}).status_code == 200
    assert PET not in str(app.get("/api/chat/history").json())
    left = _database_files_holding(app.home, PET)
    assert left == [], f"SQLite {sqlite3.sqlite_version} keeps the forgotten words in {left}"


def test_a_forget_takes_the_item_from_the_memory_updated_line(app, monkeypatch):
    # The fold keeps the cat from the one line, and tells it in a “Memory updated” line under the reply.
    monkeypatch.setattr(consolidate, "PERSON_FOLD_LINES", 1)
    app.model.script(text(json.dumps({"facts": [
        {"op": "add", "kind": "people", "slot": "cat", "text": f"家猫叫{PET}", "quote": f"我家猫叫{PET}",  # copy: voice
         "from": ["L1"]}], "plans": [], "summary": "", "topics": []}, ensure_ascii=False)), purpose="fold")
    run_turn(app, f"我家猫叫{PET}", say("真可爱。"))  # copy: voice
    told = []
    for _ in range(500):
        told = [m for m in app.get("/api/chat/history").json()["messages"] if m["role"] == "memory"]
        if told:
            break
        time.sleep(0.02)
    assert [PET in row["text"] for m in told for row in m["saved"]] == [True]
    kept = next(item for item in app.get("/api/person").json()["facts"] if PET in item["text"])
    assert app.post("/api/person/forget_chats", {"id": kept["id"]}).status_code == 200
    assert PET not in str(app.get("/api/chat/history").json())
    left = _database_files_holding(app.home, PET)
    assert left == [], f"SQLite {sqlite3.sqlite_version} keeps the forgotten words in {left}"


@pytest.mark.parametrize("forget", ["forget", "forget_all"])
def test_a_forget_without_the_chats_or_of_everything_takes_the_item_from_every_memory_row(app, monkeypatch, forget):
    # Told in a “Memory updated” line, then listed under a reply that looked it up.
    due = consolidate.PERSON_FOLD_LINES
    monkeypatch.setattr(consolidate, "PERSON_FOLD_LINES", 1)
    app.model.script(text(json.dumps({"facts": [
        {"op": "add", "kind": "people", "slot": "cat", "text": f"家猫叫{PET}", "quote": f"我家猫叫{PET}",  # copy: voice
         "from": ["L1"]}], "plans": [], "summary": "", "topics": []}, ensure_ascii=False)), purpose="fold")
    run_turn(app, f"我家猫叫{PET}", say("真可爱。"))  # copy: voice
    for _ in range(500):
        if any(m["role"] == "memory" for m in app.get("/api/chat/history").json()["messages"]):
            break
        time.sleep(0.02)
    monkeypatch.setattr(consolidate, "PERSON_FOLD_LINES", due)
    done = run_turn(app, "你还记得我家的猫叫什么吗", say("记得。"))  # copy: voice
    assert [PET in row["text"] for row in done.entries[-1]["memory"]["used"]] == [True]
    kept = next(item for item in app.get("/api/person").json()["facts"] if PET in item["text"])
    assert app.post(f"/api/person/{forget}", {"id": kept["id"]}).status_code == 200
    # Their own line stays, as they chose; no memory row of the page names the item.
    messages = app.get("/api/chat/history").json()["messages"]
    assert [m for m in messages if m["role"] == "memory"] == []
    assert not [m for m in messages if PET in json.dumps(m.get("memory") or {}, ensure_ascii=False)]


def test_a_private_chat_leaves_no_byte_once_it_is_closed(app):
    run_turn(app, "先在主对话里说一句", say("好的。"))  # copy: voice
    chat = app.post("/api/chats", {"private": True}).json()["id"]
    run_turn(app, f"别告诉别人，我把钥匙藏在{SECRET_PLACE}", say(f"{SECRET_PLACE}，我不会记下来。"),  # copy: voice
             conversation=chat)
    # Shown while it is open, and kept in this process only.
    assert SECRET_PLACE in str(app.get(f"/api/chat/history?chat={chat}").json())
    assert _database_files_holding(app.home, SECRET_PLACE) == []
    assert app.post("/api/chats/delete", {"id": chat}).json() == {"ok": True}
    left = _database_files_holding(app.home, SECRET_PLACE)
    assert left == [], f"SQLite {sqlite3.sqlite_version} keeps a closed 无痕对话 in {left}"


TEA = {"title": "Tea", "when": "", "rule": {"repeat": "daily", "time": "08:00"}}


def test_a_task_made_in_a_private_chat_keeps_its_request_and_nothing_else_said_there(app):
    chat = app.post("/api/chats", {"private": True}).json()["id"]
    run_turn(app, f"别告诉别人，我把钥匙藏在{SECRET_PLACE}", say("我不会记下来。"), conversation=chat)  # copy: voice
    done = run_turn(app, "每天早上八点提醒我喝茶", call("schedule_create", **TEA, kind="remind", request="喝茶"),  # copy: voice
                    say("好的。"), conversation=chat)  # copy: voice
    # Its line comes in another chat, which stays: they are told.
    assert "comes in the main chat and stays there" in done.result_of(done.calls()[0]["id"])
    assert "喝茶" in _scheduled(app) and SECRET_PLACE not in _scheduled(app) and "提醒我" not in _scheduled(app)  # copy: voice
    assert app.post("/api/chats/delete", {"id": chat}).json() == {"ok": True}
    assert SECRET_PLACE not in _scheduled(app)


def test_a_forget_takes_the_words_from_what_the_tasks_keep_and_from_what_an_undo_would_bring_back(app):
    run_turn(app, f"记住我家猫叫{PET}", call("memory", action="add", words=f"我家猫叫{PET}", kind="life",  # copy: voice
                                         quote=f"我家猫叫{PET}"), say("记住了。"))  # copy: voice
    run_turn(app, "每天早上看看猫粮的价格", call("schedule_create", **TEA, kind="task", request="看看猫粮的价格"), say("好的。"))  # copy: voice
    (task,) = app.get("/api/schedule").json()["tasks"]
    assert PET not in _scheduled(app)
    app.model.script(say(f"猫粮降价了。我家猫叫{PET}，它会高兴的。"))  # copy: voice
    app.post("/api/schedule", {"action": "run", "id": task["id"]})
    for _ in range(500):
        if app.get("/api/schedule").json()["tasks"][0]["runs"]:
            break
        time.sleep(0.02)
    assert PET in _scheduled(app)
    done = run_turn(app, "猫粮不用看了", call("schedule_edit", id=task["id"], action="delete"), say("好的。"))  # copy: voice
    kept = next(item for item in app.get("/api/person").json()["facts"] if PET in item["text"])
    assert app.post("/api/person/forget_chats", {"id": kept["id"]}).status_code == 200
    (row,) = next(entry["schedule"] for entry in done.entries if entry.get("schedule"))
    assert app.post("/api/schedule/undo", {"id": row["id"], "reply": row["reply"]}).status_code == 200
    (back,) = app.get("/api/schedule").json()["tasks"]
    assert back["request"] == "看看猫粮的价格" and "猫粮降价了" in back["runs"][0]["text"]  # copy: voice
    assert PET not in _scheduled(app)
