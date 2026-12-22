"""What a message costs in a chat that holds years (engine/pagechat.py, engine/compaction.py, feed/recommend.py): a save
writes the messages that changed, wherever and however they did, and nothing else; the summary row is looked up by its
key; and the finds a chat showed are found without reading it to its first message."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from harness.finds import NOW

from mibo.engine import compaction, pagechat
from mibo.feed import reactions as feed
from mibo.feed import recommend
from mibo.store import db

DAY = 86400


@pytest.fixture
def store(tmp_path):
    return db.at(tmp_path)


def _kept(store: db.Db) -> dict[int, dict]:
    return {seq: json.loads(body) for seq, body in
            store.read("SELECT seq, body FROM page_messages WHERE kind = 'message' ORDER BY seq")}


def _opened(store: db.Db) -> pagechat.PageChat:
    """The chat as the app opens it from the database."""
    (row,) = store.read("SELECT conversation, title, at, seq FROM page_chats")
    return pagechat.PageChat(store, "main", row, store.read(
        "SELECT seq, body FROM page_messages WHERE kind = 'message' ORDER BY seq"))


def _written(chat: pagechat.PageChat) -> list[int]:
    """The numbers of the messages a save writes."""
    seen: list[str] = []
    chat.store._conn.set_trace_callback(seen.append)
    try:
        chat.save()
    finally:
        chat.store._conn.set_trace_callback(None)
    rows = [line for line in seen if line.startswith("INSERT OR REPLACE INTO page_messages")]
    return [int(line.split("VALUES (")[1].split(",")[1]) for line in rows]


def _long(store: db.Db, count: int = 40) -> pagechat.PageChat:
    chat = pagechat.PageChat(store)
    chat.append([{"role": "assistant" if n % 2 else "user", "text": f"line {n}",
                  "trace": [{"tool": "command", "what": f"step {n}", "ok": True}],
                  "card": {"id": f"{n:016x}", "liked": False}} for n in range(count)])
    chat.save()
    return chat


def test_a_save_writes_each_message_that_changed_however_deep_and_no_other(store) -> None:
    _long(store)
    chat = _opened(store)
    assert _written(chat) == []
    chat.append([{"role": "user", "text": "one more"}])
    assert _written(chat) == [41]
    chat.history[3]["trace"][0]["undone"] = True
    chat.history[7]["card"]["liked"] = True
    chat.history[9]["failed"] = "interrupted"
    del chat.history[11]["card"]
    assert _written(chat) == [4, 8, 10, 12]
    # The same message changed again, and one put in another's place.
    chat.history[3]["trace"][0].pop("undone")
    chat.history[5] = {**chat.history[5], "text": "line, forgotten"}
    assert _written(chat) == [4, 6]
    assert _written(chat) == []
    assert list(_kept(store).values()) == chat.history == _opened(store).history


def test_a_message_more_does_not_put_every_message_into_words_again(store, monkeypatch) -> None:
    _long(store, 400)
    chat = _opened(store)
    written = []
    monkeypatch.setattr(pagechat, "json", SimpleNamespace(
        loads=json.loads, dumps=lambda value, **how: written.append(value["seq"]) or json.dumps(value, **how)))
    for n in range(3):
        chat.append([{"role": "user", "text": f"another {n}"}])
        chat.save()
    assert written == [401, 402, 403]


def test_a_save_masks_what_it_writes_and_names_the_pictures_of_what_left(store) -> None:
    _long(store, 4)
    chat = _opened(store)
    chat.append([{"role": "user", "text": "my password is hunter2-harbour", "attachments": [{"name": "a.png"}]}])
    assert _written(chat) == [5] and "hunter2-harbour" not in json.dumps(_kept(store))
    assert _written(chat) == []
    chat = _opened(store)
    chat.history = chat.history[:-1]
    assert chat.save() == {"a.png"} and list(_kept(store)) == [1, 2, 3, 4]


def _steps(store: db.Db, act) -> int:
    """How many hundreds of steps SQLite's machine takes for `act`."""
    ticks = []
    store._conn.set_progress_handler(lambda: ticks.append(1) and 0, 100)
    try:
        act()
    finally:
        store._conn.set_progress_handler(None, 0)
    return len(ticks)


def test_the_summary_row_is_found_by_its_key_in_a_chat_of_any_length(store, tmp_path) -> None:
    chat = _long(store, 3000)
    mark = {"text": "Earlier: tide pools.", "from": 1.0, "at": 2.0}
    compaction.write_page_mark(tmp_path, chat.conversation, mark)
    assert chat.summary() == compaction.page_mark(tmp_path, chat.conversation) == mark
    assert _steps(store, chat.summary) + _steps(
        store, lambda: compaction.page_mark(tmp_path, chat.conversation)) <= 2


def _iso(at: float) -> str:
    return datetime.fromtimestamp(at, timezone.utc).isoformat(timespec="seconds")


def test_the_finds_a_chat_showed_lately_are_found_and_the_years_before_them_not_read(noon_shelf, monkeypatch) -> None:
    store = db.at(noon_shelf.runtime)
    old, lately, last = (noon_shelf.add(title) for title in ("Old", "Lately", "Last"))
    chat = pagechat.PageChat(store)
    chat.append([{"role": "user", "text": "hi", "at": _iso(NOW - 400 * DAY + n * 3600)} for n in range(2000)])
    for item, ago in ((old, 4 * DAY), (lately, 2 * DAY), (last, 3600)):
        chat.append([{"role": "assistant", "text": "This one.", "card": {"id": item.id}, "at": _iso(NOW - ago)}])
        feed.remember(noon_shelf.runtime, item, "seen", NOW - ago, surface="chat")
        chat.append([{"role": "user", "text": "ok", "at": _iso(NOW - ago + 60 + n)} for n in range(70)])
    chat.save()
    read = []
    real = db.Db.read
    monkeypatch.setattr(db.Db, "read", lambda self, sql, args=(): (
        lambda rows: read.append(len(rows)) or rows if "page_messages" in sql else rows)(real(self, sql, args)))
    shown = recommend.chat_shown(noon_shelf.runtime, chat.conversation, NOW)
    assert [ident for ident, _ in shown] == [last.id, lately.id]
    assert sum(read) < 400
    # One that never showed a find is not read to its first message either.
    plain = pagechat.PageChat(store, "plain")
    plain.append([{"role": "user", "text": "hi", "at": _iso(NOW - 400 * DAY + n * 3600)} for n in range(2000)])
    plain.save()
    read.clear()
    assert recommend.chat_shown(noon_shelf.runtime, plain.conversation, NOW) == [] and sum(read) <= recommend.CHAT_PAGE
