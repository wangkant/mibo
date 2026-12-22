"""The chat record (mibo/recall/chatlog.py): each chat's lines in the runtime database for as long as the page lists the
chat, searched by recall, cited by what memory keeps, and reached by every forget; once, the page's copy of what it
lacked from before its first line."""
from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from harness.model import say
from harness.turn import run_turn

from mibo.app import workspace
from mibo.engine import pagechat
from mibo.recall import chatlog, pastchats
from mibo.store import db

CHAT = "private:page:c1"
OTHER = "private:page:c2"
DAY = 86400.0


def row(seq: int, text: str, t: float = 0.0, mine: bool = False) -> dict:
    """A line as the page's chat gives it: the person's, or the character's own."""
    return {"seq": seq, "t": t or time.time(), "user_id": "" if mine else "page:me",
            "name": "Mibo" if mine else "", "text": text, "self": mine}


def page_chat(runtime: Path, ident: str, conversation: str, said: list[tuple[str, str, float]]) -> None:
    """A chat the page lists, with its messages as the page keeps them: (role, words, time)."""
    chat = pagechat.PageChat(db.at(runtime), ident)
    chat.conversation = conversation
    for role, text, t in said:
        (message,) = chat.append([{"role": role, "text": text}])
        message["at"] = datetime.fromtimestamp(t).astimezone().isoformat(timespec="seconds")
    chat.save()


def search_at(runtime: Path, log: chatlog.ChatLog) -> dict:
    """What a search from no chat in particular reads (pastchats.scope), with memory off."""
    return {"log": log, "convs": sorted(log.private_chats("browser")), "here": "", "in_view": set(),
            "tz": timezone(timedelta(hours=8)), "lang": "zh", "runtime": runtime, "store": None}


def test_lines_are_appended_once_and_a_grown_line_is_read_at_its_newest(tmp_path: Path) -> None:
    log = chatlog.ChatLog(tmp_path)
    assert log.take(CHAT, [row(1, "hi"), row(2, "tea?")]) == 2
    assert log.take(CHAT, [row(1, "hi"), row(2, "tea?")]) == 0
    assert log.take(CHAT, [row(2, "tea? green")]) == 1
    assert [r["text"] for r in log.read(CHAT)] == ["hi", "tea? green"]
    # Opened again, it knows where it stopped.
    again = chatlog.ChatLog(tmp_path)
    assert again.take(CHAT, [row(2, "tea? green")]) == 0 and again.last_seq(CHAT) == 2


def test_a_chat_key_is_only_a_key(tmp_path: Path) -> None:
    log = chatlog.ChatLog(tmp_path)
    keys = ("../../evil", "a/b\\c", "C:\\x", "\x00", "private:page:../../..", "x'; DROP TABLE chatlog; --")
    for n, key in enumerate(keys, 1):
        log.take(key, [row(1, f"line {n}")])
    assert [log.read(key)[0]["text"] for key in keys] == [f"line {n}" for n in range(1, len(keys) + 1)]
    assert {p.name for p in tmp_path.iterdir()} <= {"mibo.db", "mibo.db-wal", "mibo.db-shm"}
    assert not (tmp_path.parent / "evil").exists()


def test_a_chat_keeps_every_line_whatever_its_age_and_however_many(tmp_path: Path) -> None:
    now = time.time()
    log = chatlog.ChatLog(tmp_path)
    assert log.take(CHAT, [row(1, "我养了一只叫年糕的橘猫", t=now - 400 * DAY)]) == 1
    assert log.take(CHAT, [row(n, f"第{n}句", t=now - 400 * DAY + n) for n in range(2, 6002)]) == 6000
    assert len(log.read(CHAT)) == 6001 and log.read(CHAT)[0]["text"] == "我养了一只叫年糕的橘猫"
    assert not hasattr(log, "prune"), "nothing removes a line by its age or by count"


def test_past_chat_search_finds_a_line_said_ninety_days_ago(tmp_path: Path) -> None:
    now = time.time()
    page_chat(tmp_path, "c1", "c1", [])
    log = chatlog.ChatLog(tmp_path)
    log.take("private:browser:c1", [row(1, "我在读石黑一雄的《克拉拉与太阳》", t=now - 90 * DAY),
                                    row(2, "这本很温柔。", t=now - 90 * DAY + 60, mine=True)])
    found, chats, _kept = pastchats.search(search_at(tmp_path, log), "克拉拉与太阳")
    assert "克拉拉与太阳" in found and "(90 days ago)" in found and chats


def test_a_past_chat_search_says_when_its_lines_are_past_the_time_or_the_words_asked(tmp_path: Path) -> None:
    now = time.time()
    page_chat(tmp_path, "c1", "c1", [])
    log = chatlog.ChatLog(tmp_path)
    log.take("private:browser:c1", [row(1, "我在读石黑一雄的《克拉拉与太阳》", t=now - 90 * DAY),
                                    row(2, "今天下雨了", t=now - DAY)])  # copy: voice
    at = search_at(tmp_path, log)
    # The day they named, as the model writes it.
    yesterday = (datetime.now(at["tz"]).date() - timedelta(days=1)).isoformat()
    # Nothing yesterday holds the words: the line from ninety days ago is said to be from another time.
    other_time, _, _ = pastchats.search(at, "克拉拉与太阳", yesterday)
    assert "克拉拉与太阳" in other_time and "these lines are from other times" in other_time
    assert "they asked about the time" not in other_time
    # Nothing at all holds them: yesterday's latest lines are said to be no match.
    no_match, _, _ = pastchats.search(at, "橘猫", yesterday)  # copy: voice
    assert "今天下雨了" in no_match and "these are the latest lines from then, not matches" in no_match  # copy: voice
    # Found where they asked: no such line.
    asked, _, _ = pastchats.search(at, "下雨", yesterday)  # copy: voice
    assert "今天下雨了" in asked and "Nothing said" not in asked and "they asked about the time" in asked  # copy: voice


def test_a_chat_deleted_on_the_page_leaves_no_line_in_the_record(app):
    chat = app.post("/api/chats").json()["id"]
    assert run_turn(app, "我在读《克拉拉与太阳》", say("好书。"), conversation=chat).status == 200
    log = chatlog.ChatLog(app.home / "runtime")
    (conv,) = [c for c in log.private_chats("browser") if log.read(c) and "克拉拉" in log.read(c)[0]["text"]]
    assert app.post("/api/chats/delete", {"id": chat}).json() == {"ok": True}
    assert log.read(conv) == [] and db.at(app.home / "runtime").read(
        "SELECT count(*) FROM chatlog WHERE conv = ?", (conv,)) == [(0,)]


def test_the_record_takes_the_pages_copy_of_what_it_lacked_once_and_numbered_below_one(tmp_path: Path) -> None:
    now = time.time()
    first = now - 30 * DAY
    # A chat the record pruned: three old lines on the page alone, then the line the record starts with, which the
    # page stamped a second before the record did.
    page_chat(tmp_path, "c1", "c1", [("user", "我在杭州读研", now - 90 * DAY), ("assistant", "研几了？", now - 90 * DAY + 60),
                                     ("user", "研二", now - 90 * DAY + 120), ("user", "今天下雨了", first - 0.5),
                                     ("assistant", "带伞了吗", first + 60)])
    # A chat the record never had, and one whose record has every line.
    page_chat(tmp_path, "c2", "c2", [("user", "我养了一只橘猫", now - 200 * DAY), ("assistant", "叫什么？", now - 200 * DAY + 5)])
    page_chat(tmp_path, "c3", "c3", [("user", "你好", now - 100)])
    log = chatlog.ChatLog(tmp_path)
    log.take("private:browser:c1", [row(1, "今天下雨了", t=first), row(2, "带伞了吗", t=first + 60, mine=True)])
    log.take("private:browser:c3", [row(1, "你好", t=now - 99.5)])
    # A record of a chat the page no longer lists gets nothing.
    log.take("private:browser:gone", [row(1, "删掉的对话", t=now - 50)])
    assert log.backfill("Mibo", "you") == 5
    c1 = log.read("private:browser:c1")
    assert [(r["seq"], r["text"], bool(r.get("self"))) for r in c1] == [
        (-3, "我在杭州读研", False), (-2, "研几了？", True), (-1, "研二", False), (1, "今天下雨了", False),
        (2, "带伞了吗", True)]
    assert [r["text"] for r in log.read("private:browser:c2")] == ["我养了一只橘猫", "叫什么？"]
    assert [r["seq"] for r in log.read("private:browser:c3")] == [1]
    assert [r["text"] for r in log.read("private:browser:gone")] == ["删掉的对话"]
    # No fold reads them and no kept item cites them; past-chat search does.
    assert [r["seq"] for r in log.since("private:browser:c1", 0, 40)] == [1, 2]
    assert log.unread({"private:browser:c2": 0})["lines"] == 0 and chatlog.refs_of({"refs": [-3, -1]}) == []
    assert "我在杭州读研" in pastchats.search(search_at(tmp_path, log), "杭州 读研")[0]
    # Once: a later start takes nothing, whatever the page holds.
    page_chat(tmp_path, "c4", "c4", [("user", "后来的对话", now - 10 * DAY)])
    assert log.backfill("Mibo", "you") == 0 and log.read("private:browser:c4") == []
    # A new line of a chat that had only the page's copy is numbered from 1.
    assert log.take("private:browser:c2", [row(1, "它叫年糕")]) == 1
    assert [r["seq"] for r in log.read("private:browser:c2")] == [-2, -1, 1]


def test_after_a_restore_the_record_takes_the_pages_copy_again_and_a_chat_that_has_it_stays(tmp_path: Path) -> None:
    now, runtime = time.time(), tmp_path / "runtime"
    page_chat(runtime, "c1", "c1", [("user", "我在杭州读研", now - 90 * DAY)])
    log = chatlog.ChatLog(runtime)
    assert log.backfill("Mibo", "you") == 1
    page_chat(runtime, "c2", "c2", [("user", "我养了一只橘猫", now - 200 * DAY)])
    assert db.snapshot(runtime, tmp_path / "copy.db")
    db.take_back(runtime, tmp_path / "copy.db")
    assert log.backfill("Mibo", "you") == 1 and log.backfill("Mibo", "you") == 0
    assert [(r["seq"], r["text"]) for conv in ("c1", "c2") for r in log.read(f"private:browser:{conv}")] == [
        (-1, "我在杭州读研"), (-1, "我养了一只橘猫")]


def test_a_newer_backup_restored_after_an_older_one_adds_what_was_said_between(tmp_path: Path) -> None:
    now, runtime = time.time(), tmp_path / "runtime"
    first, then = ("user", "我在杭州读研", now - 90 * DAY), ("assistant", "杭州冬天很湿", now - 89 * DAY)
    page_chat(runtime, "c1", "c1", [first])
    log = chatlog.ChatLog(runtime)
    assert log.backfill("Mibo", "you") == 1
    newer = tmp_path / "newer"
    page_chat(newer, "c1", "c1", [first, then, ("user", "我搬到上海了", now - DAY)])
    assert db.snapshot(newer, tmp_path / "newer.db")
    db.take_back(runtime, tmp_path / "newer.db")
    log.take("private:browser:c1", [row(905, "今天下雨", now)])
    assert log.backfill("Mibo", "you") == 2
    assert [(r["seq"], r["text"]) for r in log.read("private:browser:c1")] == [
        (-3, "我在杭州读研"), (-2, "杭州冬天很湿"), (-1, "我搬到上海了"), (905, "今天下雨")]


def test_recall_finds_lines_across_chats_by_words_and_by_time(tmp_path: Path) -> None:
    now = time.time()
    log = chatlog.ChatLog(tmp_path)
    log.take(CHAT, [row(1, "I adopted a cat named Miso", now - 5 * DAY),
                    row(2, "nice weather today", now - 4 * DAY, mine=True),
                    row(3, "Miso knocked over my plant", now - DAY)])
    log.take(OTHER, [row(1, "我下周去杭州出差", now - 3600)])
    # As recall/pastchats.py asks: the lines of every chat in one list, each with its chat.
    rows = [dict(r, conv=conv) for conv in (CHAT, OTHER) for r in log.read(conv)]
    assert [(r["conv"], r["seq"]) for r in log.search("", "Miso the cat", lang="en", rows=rows)][:1] == [(CHAT, 1)]
    assert [(r["conv"], r["seq"]) for r in log.search("", "杭州", lang="zh", rows=rows)] == [(OTHER, 1)]
    assert [r["text"] for r in log.search("", "", since=now - 2 * DAY, rows=rows)] \
        == ["我下周去杭州出差", "Miso knocked over my plant"]
    assert [r["seq"] for r in log.search(CHAT, "Miso", skip=[1])] == [3]
    assert log.search(CHAT, "a") == []
    assert len(log.search("", "", limit=999, rows=rows * 40)) <= chatlog.SEARCH_MAX


def test_a_forgotten_newest_line_is_not_logged_again(tmp_path: Path) -> None:
    log = chatlog.ChatLog(tmp_path)
    log.take(CHAT, [row(1, "hi"), row(2, "my secret")])
    assert log.forget(CHAT, lambda r: "secret" in r["text"]) == 1
    assert [r["text"] for r in log.read(CHAT)] == ["hi"]
    assert not any(b"secret" in p.read_bytes() for p in tmp_path.glob("mibo.db*"))
    # Opened again, it does not log it again from the chat's window.
    again = chatlog.ChatLog(tmp_path)
    assert again.take(CHAT, [row(1, "hi"), row(2, "my secret")]) == 0
    assert [r["text"] for r in again.read(CHAT)] == ["hi"]


def test_a_forget_that_keeps_a_lines_place_gives_it_the_words_it_is_handed(tmp_path: Path) -> None:
    log = chatlog.ChatLog(tmp_path)
    log.take(CHAT, [row(1, "my cat Miso is sick"), row(2, "get well soon", mine=True), row(3, "thanks")])
    assert log.forget(CHAT, lambda r: "[forgotten]" if "Miso" in r["text"] else False) == 1
    assert [r["text"] for r in log.read(CHAT)] == ["[forgotten]", "get well soon", "thanks"]
    assert log.drop(CHAT) and log.read(CHAT) == [] and not log.drop(CHAT)


def test_what_memory_cites_is_read_as_a_few_line_numbers() -> None:
    assert chatlog.refs_of({"refs": [3, "4", -1, True, 3, 5, 6, 7, 8, 9, 10]}) == [3, 5, 6, 7, 8, 9]
    assert chatlog.refs_of({}) == [] == chatlog.refs_of({"refs": "1,2"}) == chatlog.refs_of(None)


def test_a_program_steps_programs_and_task_are_kept_for_the_page_and_masked(tmp_path: Path) -> None:
    chat = pagechat.PageChat(db.at(tmp_path), "steps")
    chat.append([{"role": "user", "text": "my password is Hx7kq29zP, type it into Notepad"}])
    step = {"tool": "desk", "what": "Notepad: type Hx7kq29zP", "program": ["Notepad"], "task": "type Hx7kq29zP",
            "status": "done"}
    (reply,) = chat.append([{"role": "assistant", "text": "Done.", "trace": workspace._trace({"trace": [step]})}])
    chat.save()
    (kept,) = reply["trace"]
    assert kept["program"] == ["Notepad"] and kept["task"].startswith("type ")
    assert "Hx7kq29zP" not in str(reply)
