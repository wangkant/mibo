"""The chats' full-text index (mibo/store/chatindex.py): a word is found wherever it stands in a text, whatever its case,
width or composition, a Chinese, Japanese or Korean word of one or two characters among them; a text that leaves takes its rows
with it and, once the database is scrubbed, every byte of its words; a database from before the index builds it at its
first open, a backup carries none of it and a restore builds it again."""
from __future__ import annotations

import sqlite3
import time
import unicodedata
from pathlib import Path

import pytest

from mibo.engine import pagechat
from mibo.recall import chatlog
from mibo.store import chatindex, db

CONV = "private:browser:c1"


def _log(folder: Path, *texts: str) -> chatlog.ChatLog:
    log = chatlog.ChatLog(folder)
    now = time.time()
    log.take(CONV, [{"seq": n, "t": now - 100 + n, "user_id": "browser:c1", "name": "", "text": text}
                    for n, text in enumerate(texts, 1)])
    return log


def _lines(folder: Path, words: str, every: bool = True) -> list[int]:
    terms = [chatindex.fold(word) for word in words.split()]
    return [seq for _kind, _owner, seq, _part in chatindex.find(db.at(folder), (chatindex.LINE,), [CONV], terms, every)]


def _holding(folder: Path, words: str) -> list[str]:
    return [path.name for path in folder.glob(db.FILE + "*") if words.encode() in path.read_bytes()]


@pytest.mark.parametrize("words, seqs", [
    ("猫", [1]), ("芝麻", [1]), ("麻糊", [1]), ("雨", [2]), ("芝麻糊", [1]), ("ねこ", [3]), ("책", [3]),
    ("ＲＩＳＯＴＴＯ", [4]), ("straße", [4]), ("saffron 猫", [1]), ("café", [5]), ("MENÜ", [5]), ("人々", [5])])
def test_a_word_is_found_wherever_it_stands_whatever_its_case_or_width(tmp_path, words, seqs):
    # The last as a Mac names a file: its accents apart from their letters (NFD).
    _log(tmp_path, "我家猫叫芝麻糊 saffron", "今天下雨", "ねこと책", "STRASSE Saffron Risotto",
         "人々の声 " + unicodedata.normalize("NFD", "Café-Menü.pdf"))
    assert _lines(tmp_path, words) == seqs


def test_any_word_finds_the_newest_first_and_a_short_one_no_table_reaches_is_left_to_the_check(tmp_path):
    _log(tmp_path, "saffron 猫", "saffron", "猫", "My talk on AI")
    assert _lines(tmp_path, "saffron 猫", every=False) == [3, 2, 1]
    # Two letters: every line, for the search's own check to sort out.
    assert _lines(tmp_path, "ai") == [4, 3, 2, 1]


def test_a_line_that_leaves_takes_its_rows_and_every_byte_of_its_words(tmp_path):
    log = _log(tmp_path, *[f"walk {n} " * 40 for n in range(60)], "Zanzibar quokka 芝麻糊", "Good night")
    assert _lines(tmp_path, "quokka") == [61] and _holding(tmp_path, "zanzibar quokka")
    assert log.forget(CONV, lambda row: "quokka" in row["text"].lower()) == 1
    assert _lines(tmp_path, "quokka") == [] and _lines(tmp_path, "芝麻") == []
    assert _holding(tmp_path, "zanzibar quokka") == [] and _holding(tmp_path, "芝麻糊") == []
    # Words a forget leaves are found by those words alone.
    log.forget(CONV, lambda row: row["text"].replace("Good", "Calm") if "Good" in row["text"] else False)
    assert _lines(tmp_path, "good") == [] and _lines(tmp_path, "calm night") == [62]


def test_a_page_chat_keeps_its_rows_as_it_is_saved_and_deleted(tmp_path):
    store = db.at(tmp_path)
    chat = pagechat.PageChat(store, "c9")
    chat.title = "Lisbon trip"
    chat.append([{"role": "user", "text": "Which tram goes up?"},
                 {"role": "assistant", "text": "The 28.", "trace": [{"tool": "look", "what": "Read the tram map"}]}])
    chat.save()

    def rows() -> list[tuple]:
        return store.read("SELECT kind, seq, part FROM search_docs WHERE owner = 'c9' ORDER BY kind, seq")
    assert rows() == [(chatindex.TITLE, 0, 0), (chatindex.MESSAGE, 1, 0), (chatindex.MESSAGE, 2, 0), (chatindex.STEP, 2, 0)]
    chat.history = chat.history[:1]
    chat.title = ""
    chat.save()
    assert rows() == [(chatindex.MESSAGE, 1, 0)]
    chat.delete()
    assert rows() == []


def test_a_database_from_before_the_index_builds_it_once_at_its_first_open(tmp_path):
    _log(tmp_path, "Saffron risotto")
    with db.at(tmp_path).write() as conn:
        for table in chatindex.TABLES:
            conn.execute(f"DROP TABLE {table}")
        conn.execute("DELETE FROM meta WHERE key = ?", (chatindex.BUILT,))
    db.close(tmp_path)
    assert _lines(tmp_path, "risotto") == [1]
    assert db.at(tmp_path).read("SELECT value FROM meta WHERE key = ?", (chatindex.BUILT,)) == [(chatindex.VERSION,)]


def test_a_backup_carries_none_of_the_index_and_a_restore_builds_it_again(tmp_path):
    home, there = tmp_path / "home", tmp_path / "there"
    store = db.at(home)
    chat = pagechat.PageChat(store, "c9")
    chat.append([{"role": "user", "text": "Quokka ferry times"}])
    chat.save()
    _log(home, "Quokka ferry times")
    archive = tmp_path / "backup.db"
    assert db.snapshot(home, archive)
    copy = sqlite3.connect(archive)
    tables = {name for name, in copy.execute("SELECT name FROM sqlite_master")}
    copy.close()
    assert not tables & set(chatindex.TABLES) and b"quokka" not in archive.read_bytes()
    _log(there, "Something else")
    db.take_back(there, archive)
    found = chatindex.find(db.at(there), chatindex.PAGE, ["c9"], ["quokka"], True)
    assert [(kind, owner, seq) for kind, owner, seq, _part in found] == [(chatindex.MESSAGE, "c9", 1)]
    # The record stayed as it was, and so did its rows.
    assert _lines(there, "something") == [1]
