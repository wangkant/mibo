"""What the person deletes or forgets of their finds is in no byte of the runtime database once it is done: the
pages read in the browser that versions before 0.6.0 had, cleared away at the first start without it (their visits, the
library items their reading made: app/pastbrowser.py), and the words of a “Not interested” said in the chat once what they named is forgotten. Not in mibo.db, not in
mibo.db-wal, not in mibo.db-shm (secure_delete, and the write-ahead log cut after a forget: db.py)."""
from __future__ import annotations

import json
import sqlite3
import time

import pytest
from harness.home import holding
from harness.model import call, say
from harness.turn import run_turn

from mibo import taste
from mibo.app import pastbrowser
from mibo.library import Item, Library
from mibo.panels import feed
from mibo.store import db

PAGE_TITLE = "Harbourlight pickling notes"
PAGE_PATH = "pickled-lanterns-7731"
PAGE_TEXT = "Brine the lanterns for nine nights under the harbour wall."
# What they said no to, and the fact kept of it: a long thing named after a verb, reached by most of its words said
# again; a short one named first, as the memory tool and the fold write a preference, reached as the thing it names.
DISLIKES = [("榴莲千层蛋糕", "不喜欢榴莲千层蛋糕"), ("香菜", "香菜，不喜欢")]  # copy: voice


def _database_files_holding(home, words: str) -> list[str]:
    return [f for f in holding(home / "runtime", [words])[words] if f.startswith("mibo.db")]


def _crowd(runtime, now: float) -> None:
    """Enough finds, visits and reactions around the one that goes that the database's pages split and move."""
    library = Library(runtime)
    for n in range(80):
        item = library.add(Item(url=f"https://crowd.example/a/{n}", title=f"Crowd find {n}",
                                description="filler " * 60, seen_at=int(now) - n * 60))
        feed.remember(runtime, item, "seen", now - n)


def test_the_pages_read_in_the_browser_that_is_gone_leave_no_byte(app, monkeypatch):
    monkeypatch.setattr(taste, "fit", lambda runtime, soon=False: None)
    runtime, now, url = app.home / "runtime", time.time(), f"https://shore.example/{PAGE_PATH}"
    _crowd(runtime, now)
    with db.at(runtime).write() as conn:
        conn.execute("CREATE TABLE browsed (n INTEGER PRIMARY KEY, at REAL NOT NULL, url TEXT NOT NULL, row TEXT NOT NULL)")
        conn.executemany("INSERT INTO browsed (at, url, row) VALUES (?,?,?)", [
            (now - n, f"{url}/{n}", json.dumps({"url": f"{url}/{n}", "title": PAGE_TITLE})) for n in range(80)])
    read = Library(runtime).add(Item(url=url, title=PAGE_TITLE, text=PAGE_TEXT, seen_at=int(now), via=pastbrowser.READ_THERE))
    feed.remember(runtime, read, "open", now - 300)
    _crowd(runtime, now - 86400)
    assert _database_files_holding(app.home, PAGE_TITLE), "the pages are kept before"
    pastbrowser.clear(runtime / "desktop", runtime)
    assert Library(runtime).get(read.id) is None and feed.of(runtime, read.id), "what it taught of their taste stays"
    for words in (PAGE_TITLE, PAGE_PATH, PAGE_TEXT):
        left = _database_files_holding(app.home, words)
        assert left == [], f"SQLite {sqlite3.sqlite_version} keeps the deleted page in {left}"


@pytest.mark.parametrize(("dislike", "words"), DISLIKES)
def test_the_words_of_a_no_leave_no_byte_once_what_they_named_is_forgotten(app, monkeypatch, dislike, words):
    monkeypatch.setattr(taste, "fit", lambda runtime, soon=False: None)
    runtime, now = app.home / "runtime", time.time()
    _crowd(runtime, now)
    item = Library(runtime).add(Item(url="https://bakery.example/cake/1", title="A layered cake", seen_at=int(now)))
    # “Not interested” in the chat, with the person's own words (chatfinds.ChatFinds._chat_finds).
    assert feed.remember(runtime, item, "skip", now, surface="chat",
                         said={"about": "topic", "words": f"我不爱吃{dislike}"})  # copy: voice
    _crowd(runtime, now - 86400)
    run_turn(app, f"我真的不喜欢{dislike}", say("记下了。"))  # copy: voice
    run_turn(app, f"记住我不喜欢{dislike}", call("memory", action="add", words=words,  # copy: voice
                                              kind="dislike", quote=f"我不喜欢{dislike}"),  # copy: voice
             say("记住了。"))  # copy: voice
    assert _database_files_holding(app.home, dislike), "the words are kept before the forget"
    # Forgotten from Settings › Memory, with the lines of the chats that name it.
    kept = next(fact for fact in app.get("/api/person").json()["facts"] if dislike in fact["text"])
    assert app.post("/api/person/forget_chats", {"id": kept["id"]}).status_code == 200
    assert feed.of(runtime, item.id), "the no itself stays; only the words go"
    left = _database_files_holding(app.home, dislike)
    assert left == [], f"SQLite {sqlite3.sqlite_version} keeps the forgotten words of a no in {left}"
