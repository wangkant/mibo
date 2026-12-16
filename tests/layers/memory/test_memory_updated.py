"""Every change memory makes is shown where it came from, and each can be undone: one “Memory updated” line per fold that
changed something, a row for each fact added, changed (from what to what) or no longer true, each with “Undo”, and the
line with “Manage”, as ChatGPT says "Memory updated" (openai.com/index/memory-and-new-controls-for-chatgpt/) and keeps
prior versions to restore. “Undo” undoes what that fold did and nothing else. A person.json from before is changed
once, after a copy of it is kept: the facts the old 30-day rule alone made past are true again, said with the same
line in the main chat. Memory is never full: past what it holds a fold keeps what they said all the same, what gives
way for it leaves for the trash, and no chat is told memory is full."""
from __future__ import annotations

import asyncio
import json
import time
from datetime import date, timedelta
from pathlib import Path

import pytest
from harness.model import say, text

from mibo.config.settings import AgentSettings
from mibo.engine import dm
from mibo.engine.agent import Agent
from mibo.feed import profile
from mibo.recall import consolidate, person
from mibo.store import paths

CHAT = "c1"


def _character(folder: Path) -> Agent:
    return Agent(AgentSettings(api_key="test-key", persona_name="小夏", lang="zh", persona="A friend.",
                               memory_file=str(folder / "memory.json")))


def _log(agent: Agent, texts: list[str], at: float) -> str:
    user, conv = dm.chat_key(CHAT)
    agent.chat_log.take(conv, [{"seq": n, "t": at - 60 * (len(texts) - n), "text": words, "user_id": user, "name": ""}
                               for n, words in enumerate(texts, 1)])
    return conv


def _judge(agent: Agent, answer) -> None:
    """The fold's model says answer(the payload it was sent)."""
    payload, sent = agent._person_payload, []

    def recorded(store, rows, now):
        out = payload(store, rows, now)
        sent.append(out[0])
        return out
    agent._person_payload = recorded

    async def ask(asked):
        return "{}", answer(sent[-1])
    agent._ask_fold = ask


def _told(agent: Agent) -> list[tuple[str, dict]]:
    told: list[tuple[str, dict]] = []
    agent.saved_told = lambda conversation, update: told.append((conversation, update))
    return told


def _active(agent: Agent) -> list[str]:
    return sorted(f["text"] for f in agent.person_store.facts())


async def test_one_fold_tells_one_line_with_a_row_for_each_add_change_and_end_each_undone_alone(tmp_path):
    agent = _character(tmp_path)
    now = time.time()
    store = agent.person_store
    store.put_fact("life", "job", "在上海一家银行做柜员", now - 86400, conv="c0")
    store.put_fact("health", "cold", "感冒了", now - 86400, conv="c0")
    _log(agent, ["我养了一只橘猫叫年糕", "我升职做客户经理了", "已经不咳嗽也不发烧了，全好了"], now - 600)

    def answer(payload: dict) -> dict:
        ids = {f["text"]: f["id"] for f in payload["facts"]}
        return {"facts": [
            {"op": "add", "kind": "people", "slot": "cat", "text": "养了一只橘猫叫年糕", "quote": "我养了一只橘猫叫年糕",
             "from": ["L1"]},
            {"op": "update", "id": ids["在上海一家银行做柜员"], "text": "在上海一家银行做客户经理",
             "quote": "我升职做客户经理了", "from": ["L2"]},
            {"op": "end", "id": ids["感冒了"], "from": ["L3"]}]}
    _judge(agent, answer)
    told = _told(agent)
    agent._maybe_fold_person(now)
    while agent._bg_tasks:
        await asyncio.gather(*list(agent._bg_tasks))
    assert _active(agent) == sorted(["在上海一家银行做客户经理", "养了一只橘猫叫年糕"])
    # One line, in the chat they said it in.
    [(conversation, update)] = told
    assert conversation == CHAT
    assert [(r["n"], r["op"], r["text"], r.get("was")) for r in update["saved"]] == [
        (0, "add", "养了一只橘猫叫年糕", None), (1, "change", "在上海一家银行做客户经理", ["在上海一家银行做柜员"]),
        (2, "end", "感冒了", None)]
    uid = update["update"]
    # “Undo” on the end: true again, and once only.
    assert agent._person_undo(uid, 2) and "感冒了" in _active(agent)
    assert not agent._person_undo(uid, 2)
    # On the change: the old words back, the new gone.
    assert agent._person_undo(uid, 1)
    assert _active(agent) == sorted(["养了一只橘猫叫年糕", "在上海一家银行做柜员", "感冒了"])
    # Not what the person rewrote since, nor a row the line does not have, nor another line.
    cat = next(f for f in store.facts() if f["text"] == "养了一只橘猫叫年糕")
    agent._person_edit(cat["id"], "养了一只叫年糕的橘猫")
    assert not agent._person_undo(uid, 0) and "养了一只叫年糕的橘猫" in _active(agent)
    assert not agent._person_undo(uid, 3)
    # A line whose changes are no longer kept (past 30 days) says so, not that the item is gone.
    with pytest.raises(ValueError, match="memory_undo_expired"):
        agent._person_undo("u0000000000", 0)


async def test_a_fold_past_what_memory_holds_keeps_what_they_said_and_tells_only_what_changed(tmp_path, monkeypatch):
    monkeypatch.setattr(person, "FRONT_MAX", 2)
    monkeypatch.setattr(person, "KEPT_MAX", 2)
    agent = _character(tmp_path)
    now = time.time()
    store = agent.person_store
    store.put_fact("life", "job", "在上海一家银行做柜员", now - 2 * 86400, conv="c0")  # copy: voice
    store.put_fact("people", "cat", "养了一只橘猫叫年糕", now - 86400, conv="c0")  # copy: voice
    told = _told(agent)
    _log(agent, ["我对芒果过敏"], now - 600)  # copy: voice
    _judge(agent, lambda payload: {"facts": [
        {"op": "add", "kind": "health", "slot": "", "text": "对芒果过敏", "quote": "我对芒果过敏", "from": ["L1"]}]})  # copy: voice
    agent._maybe_fold_person(now)
    while agent._bg_tasks:
        await asyncio.gather(*list(agent._bg_tasks))
    # Kept; the fact said longest ago left memory for the trash, which is no change of theirs to tell.
    assert _active(agent) == sorted(["对芒果过敏", "养了一只橘猫叫年糕"])  # copy: voice
    [(conversation, update)] = told
    assert conversation == CHAT and [(r["op"], r["text"]) for r in update["saved"]] == [("add", "对芒果过敏")]  # copy: voice
    [faded] = [t for t in store.data["trash"] if t["why"] == person.FADED]
    assert faded["item"]["text"] == "在上海一家银行做柜员"  # copy: voice
    # “Undo” of the add needs no room, and brings nothing back by itself.
    assert agent._person_undo(update["update"], 0) and _active(agent) == ["养了一只橘猫叫年糕"]  # copy: voice


async def test_an_added_fact_and_plan_go_with_their_undo(tmp_path):
    agent = _character(tmp_path)
    now = time.time()
    _log(agent, ["我对芒果过敏", "下周三面试"], now - 600)
    _judge(agent, lambda payload: {
        "facts": [{"op": "add", "kind": "health", "text": "对芒果过敏", "quote": "我对芒果过敏", "from": ["L1"]}],
        "plans": [{"op": "add", "text": "下周三面试", "due": _ahead(7), "quote": "下周三面试", "from": ["L2"]}]})
    told = _told(agent)
    agent._maybe_fold_person(now)
    while agent._bg_tasks:
        await asyncio.gather(*list(agent._bg_tasks))
    [(_conversation, update)] = told
    assert [r["op"] for r in update["saved"]] == ["add", "add"]
    assert agent._person_undo(update["update"], 0) and agent._person_undo(update["update"], 1)
    assert agent.person_store.facts() == [] and agent.person_store.plans() == []


def _ahead(days: int) -> str:
    """The day `days` from today, as the model writes it."""
    return (date.today() + timedelta(days=days)).isoformat()


async def _fold(agent: Agent, texts: list[str], at: float, answer) -> dict:
    """One fold over `texts`, logged after what the record holds, its model saying answer(payload); its told line."""
    user, conv = dm.chat_key(CHAT)
    start = agent.chat_log.last_seq(conv)
    agent.chat_log.take(conv, [{"seq": start + n, "t": at - 60 * (len(texts) - n), "text": words, "user_id": user,
                                "name": ""} for n, words in enumerate(texts, 1)])
    _judge(agent, answer)
    told = _told(agent)
    agent._maybe_fold_person(at + 600)
    while agent._bg_tasks:
        await asyncio.gather(*list(agent._bg_tasks))
    return told[-1][1]


async def test_an_undo_leaves_a_plan_the_person_rewrote_or_a_later_update_moved(tmp_path):
    agent = _character(tmp_path)
    now = time.time()
    added = await _fold(agent, ["下周三面试"], now, lambda payload: {  # copy: voice
        "plans": [{"op": "add", "text": "下周三面试", "due": _ahead(7), "quote": "下周三面试", "from": ["L1"]}]})  # copy: voice
    [plan] = agent.person_store.plans()
    agent._person_edit(plan["id"], "下周三下午三点去面试，带简历")  # copy: voice
    # Their own words are not the fold's to take back.
    assert not agent._person_undo(added["update"], 0)
    assert [p["text"] for p in agent.person_store.plans()] == ["下周三下午三点去面试，带简历"]  # copy: voice
    again = await _fold(agent, ["周五要去体检"], now + 3600, lambda payload: {  # copy: voice
        "plans": [{"op": "add", "text": "周五去体检", "due": _ahead(3), "quote": "周五要去体检", "from": ["L1"]}]})  # copy: voice
    checkup = next(p for p in agent.person_store.plans() if "体检" in p["text"])  # copy: voice
    await _fold(agent, ["体检改到下周一了"], now + 7200, lambda payload: {  # copy: voice
        "plans": [{"op": "move", "id": next(p["id"] for p in payload["plans"] if "体检" in p["text"]),  # copy: voice
                   "due": _ahead(5), "quote": "体检改到下周一了", "from": ["L1"]}]})  # copy: voice
    assert checkup["due"] != next(row for row in agent.person_store.data["updates"]
                                  if row["id"] == again["update"])["rows"][0]["due"]
    # Moved since by a later update: the add is not undone under it.
    assert not agent._person_undo(again["update"], 0) and checkup in agent.person_store.plans()
    # A plan that ended is told as done, not as no longer true: two days after the day it was moved to, whichever
    # weekday the test runs on.
    after = (date.fromisoformat(checkup["due"]) - date.fromtimestamp(now)).days + 2
    done = await _fold(agent, ["体检做完了"], now + after * 86400, lambda payload: {  # copy: voice
        "plans": [{"op": "done", "id": next(p["id"] for p in payload["plans"] if "体检" in p["text"]),  # copy: voice
                   "from": ["L1"]}]})
    assert [row["op"] for row in done["saved"]] == ["done"]


_MONTH = 30 * 86400


def _format_1_file(folder: Path) -> bytes:
    """A person.json of format 1, as the 30-day rule for `life` left it."""
    at = 1_760_000_000.0

    def fact(fid: str, text: str, until: float, **more) -> dict:
        return {"id": fid, "kind": "life", "slot": "", "text": text, "at": at, "born": at, "src": "fold", "imp": 3,
                "status": "past", "until": until, "why": "ended", "conv": "c0", "refs": [], "uses": 4, **more}
    raw = {"format": 1, "name": {"name": "", "call_me": ""}, "talk": {"summary": "", "at": 0, "topics": []},
           "never": [], "trash": [], "fold": {}, "use": {"on": True, "health": True},
           "facts": [
               fact("f1", "住在杭州", at + _MONTH + 0.4, slot="home.city"),
               fact("f2", "在周末学日语", at + _MONTH),
               fact("f3", "在银行做柜员", at + _MONTH, slot="job", why="replaced"),
               fact("f4", "01-02拔了智齿", at + _MONTH, day="2026-01-02"),
               fact("f5", "在学吉他", at + 3 * 86400),
               fact("f6", "养了一只橘猫", at + _MONTH, slot="pet"),
               fact("f7", "养了一只柯基", 0, slot="pet", status="active", why=""),
               fact("f8", "常去城西的咖啡店", at + _MONTH, kind="other"),
           ]}
    blob = json.dumps(raw, ensure_ascii=False, indent=2).encode("utf-8")
    (folder / person.FILE).write_bytes(blob)
    return blob


def test_a_file_from_before_loads_and_is_changed_once_bringing_back_what_the_30_day_rule_alone_ended(tmp_path):
    blob = _format_1_file(tmp_path)
    before = person.Person(tmp_path / person.FILE)
    assert before.load()["format"] == 1 and len(before.facts(active=False)) == 8
    agent = _character(tmp_path)
    store = agent.person_store
    # Its copy is kept first, a daily one and a lasting one, and only the facts the rule alone made past are true again.
    assert (tmp_path / (person.FILE + ".bak")).read_bytes() == blob
    assert person.format_copy(tmp_path / person.FILE, 1).read_bytes() == blob
    assert store.data["format"] == person.FORMAT
    assert {f["id"]: f["status"] for f in store.data["facts"]} == {
        "f1": "active", "f2": "active", "f3": "past", "f4": "past", "f5": "past", "f6": "past", "f7": "active",
        "f8": "past"}
    assert "until" not in store.get("f1") and "uses" not in store.get("f1")
    # Told once, in the main chat, each row with “Undo”.
    told = _told(agent)
    main = dm.chat_key("main-chat")[1]
    agent._tell_migrated(main)
    agent._tell_migrated(main)
    [(conversation, update)] = told
    assert conversation == "main-chat"
    assert [(r["op"], r["text"]) for r in update["saved"]] == [("back", "住在杭州"), ("back", "在周末学日语")]
    assert agent._person_undo(update["update"], 0)
    assert store.get("f1")["status"] == "past" and store.get("f1")["until"] == 1_760_000_000.0 + _MONTH + 0.4
    # Started again: nothing is changed or told twice, and the lasting copy is not written over.
    again = _character(tmp_path)
    told = _told(again)
    again._tell_migrated(main)
    assert told == [] and again.person_store.get("f1")["status"] == "past"
    assert person.format_copy(tmp_path / person.FILE, 1).read_bytes() == blob
    # A forget leaves the forgotten words in no copy, the lasting one included.
    again._person_forget(dm.chat_key(main)[1], "f6")
    assert "橘猫" not in person.format_copy(tmp_path / person.FILE, 1).read_text(encoding="utf-8")


def test_the_change_of_format_takes_out_once_the_profile_lines_no_fact_holds_each_with_its_undo(tmp_path):
    at = 1_760_000_000.0
    raw = {"format": 1, "use": {"on": True, "health": True}, "facts": [
        {"id": "f1", "kind": "like", "slot": "", "text": "喜欢猫", "at": at, "born": at, "src": "fold", "imp": 3,  # copy: voice
         "status": "active", "conv": "c0", "refs": []}]}
    (tmp_path / person.FILE).write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    runtime = paths.runtime_dir()
    runtime.mkdir(parents=True, exist_ok=True)
    # Copies an edit left before edits untold the words they replaced, beside a copy a fact holds and lines Settings ›
    # “Recommendations” set by hand.
    (runtime / profile.FILE).write_text(json.dumps({
        "likes": [{"topic": "辣", "words": "喜欢吃辣", "at": at}, {"topic": "猫", "words": "喜欢猫", "at": at},  # copy: voice
                  {"topic": "F1", "words": "", "at": at}],
        "pinned": [{"field": "manner", "text": "叫我阿杰", "at": at}],  # copy: voice
        "rules": [{"kind": "topic", "topic": "足球", "by": "owner"}]}, ensure_ascii=False), encoding="utf-8")  # copy: voice
    agent = _character(tmp_path)
    assert sorted(profile.liked(runtime)) == sorted(["猫", "F1"]) and profile.manner_lines(runtime) == []  # copy: voice
    assert profile.avoided(runtime) == ["足球"]  # copy: voice
    told = _told(agent)
    agent._tell_migrated(dm.chat_key("main-chat")[1])
    [(_conversation, update)] = told
    rows = {r["text"]: r for r in update["saved"]}
    assert {(r["op"], text) for text, r in rows.items()} == {("end", "喜欢吃辣"), ("end", "叫我阿杰")}  # copy: voice
    # “Undo” keeps it as an item of theirs, which the profile is told again.
    assert agent._person_undo(update["update"], rows["喜欢吃辣"]["n"])  # copy: voice
    assert ("like", "喜欢吃辣") in [(f["kind"], f["text"]) for f in agent.person_store.facts()]  # copy: voice
    # Its thing is its first clause: no verb is read off it.
    assert "喜欢吃辣" in profile.liked(runtime)  # copy: voice
    # A forget takes the words from the line's row too.
    agent._forget_everywhere(dm.chat_key("main-chat")[1], ["阿杰"], [], time.time(), chats=False)  # copy: voice
    assert "阿杰" not in (tmp_path / person.FILE).read_text(encoding="utf-8")  # copy: voice


def test_the_copy_from_before_the_change_keeps_its_own_content_less_what_is_forgotten(tmp_path):
    at = 1_760_000_000.0

    def fact(fid: str, text: str, **more) -> dict:
        return {"id": fid, "kind": "life", "slot": "", "text": text, "at": at, "born": at, "src": "fold", "imp": 3,
                "status": "active", "conv": "c0", "refs": [], **more}
    raw = {"format": 1, "use": {"on": True, "health": True}, "facts": [
        fact("f1", "住在杭州", status="past", until=at + _MONTH, why="ended"),  # copy: voice
        fact("f2", "养了一只橘猫", kind="people"), fact("f3", "在学吉他", kind="other")]}  # copy: voice
    (tmp_path / person.FILE).write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    agent = _character(tmp_path)
    assert agent.person_store.get("f1")["status"] == "active"
    agent._person_forget(dm.chat_key(CHAT)[1], "f2")
    copy = json.loads(person.format_copy(tmp_path / person.FILE, 1).read_text(encoding="utf-8"))
    # As it was before the change (f1 still past), less the forgotten item and its words.
    assert copy["format"] == 1 and {f["id"]: f["status"] for f in copy["facts"]} == {"f1": "past", "f3": "active"}
    assert "橘猫" not in json.dumps(copy, ensure_ascii=False)  # copy: voice
    agent._person_forget_all()
    assert not person.format_copy(tmp_path / person.FILE, 1).exists()


def test_of_two_facts_the_30_day_rule_ended_in_one_slot_the_later_comes_back(tmp_path):
    at = 1_760_000_000.0
    raw = {"format": 1, "use": {"on": True, "health": True}, "facts": [
        {"id": f, "kind": "life", "slot": "job", "text": text, "at": when, "born": when, "src": "fold", "imp": 3,
         "status": "past", "until": when + _MONTH, "why": "ended", "conv": "c0", "refs": []}
        for f, text, when in (("f1", "在字节实习", at), ("f2", "在腾讯实习", at + 60 * 86400))]}  # copy: voice
    (tmp_path / person.FILE).write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    store = _character(tmp_path).person_store
    assert {f["id"]: f["status"] for f in store.data["facts"]} == {"f1": "past", "f2": "active"}


# ---- through the page ------------------------------------------------------------------------------------------

def test_the_line_is_in_the_chat_and_its_undo_is_kept_there(app, turn, monkeypatch):
    monkeypatch.setattr(consolidate, "PERSON_FOLD_LINES", 1)
    app.model.script(text(json.dumps({"facts": [
        {"op": "add", "kind": "people", "slot": "dog", "text": "Has a corgi named Doudou",
         "quote": "I have a corgi named Doudou", "from": ["L1"]}], "plans": [], "summary": "", "topics": []})),
        purpose="fold")
    assert turn("I have a corgi named Doudou.", say("Cute!")).status == 200
    line = None
    for _ in range(500):
        line = next((m for m in app.get("/api/chat/history").json()["messages"] if m["role"] == "memory"), None)
        if line:
            break
        time.sleep(0.02)
    assert line and [(r["op"], r["text"]) for r in line["saved"]] == [("add", "Has a corgi named Doudou")]
    undone = app.post("/api/person/undo", {"id": line["update"], "row": 0})
    assert undone.status_code == 200 and undone.json()["facts"] == []
    line = next(m for m in app.get("/api/chat/history").json()["messages"] if m["role"] == "memory")
    assert line["saved"][0]["undone"] is True
    again = app.post("/api/person/undo", {"id": line["update"], "row": 0})
    assert again.status_code == 400 and again.json()["error"] == "activity_changed"
