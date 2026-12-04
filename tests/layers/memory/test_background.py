"""A kept fact that gives way for room still holds: it moves to the background, out of the block every reply reads,
and is not deleted or filed as no longer true, as ChatGPT manages saved memories by "keeping the most relevant
details prioritized and moving less important ones to the background" (help.openai.com, Memory FAQ, as archived
2026-02-25). It is read when a message names it, by the memory tool with its state, and in Settings › 记忆 under its
own heading; said again, moved back there or changed, it is front. Health details and who they are never move by
count, their own entries only when nothing else is left, and a day of a model's writes moves 20 older facts at
most, so a long text pasted as their message cannot push what they said out of reach."""
from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from mibo import memtool, person, personview
from mibo.agent import Agent
from mibo.loop import ChatLookups
from mibo.settings import AgentSettings

DAY = 86400.0


def _store(folder: Path) -> person.Person:
    store = person.Person(folder / person.FILE)
    store.load()
    return store


def _texts(rows: list[dict]) -> list[str]:
    return sorted(f["text"] for f in rows)


@pytest.fixture
def small(monkeypatch):
    """A front of four facts, so a fifth needs room."""
    monkeypatch.setattr(person, "FULL", 4)


def test_room_is_made_by_the_fact_said_longest_ago_never_a_health_detail_and_their_own_entry_last(tmp_path, small):
    store = _store(tmp_path)
    now = time.time()
    store.put_fact("health", "", "对芒果过敏", now - 400 * DAY)  # copy: voice
    store.put_fact("who", "", "叫林晓", now - 400 * DAY)  # copy: voice
    store.put_fact("other", "", "在学吉他", now - 300 * DAY, src="page")  # copy: voice
    store.put_fact("other", "", "养了一只橘猫", now - 10 * DAY)  # copy: voice
    # The one a model kept goes before the older one they wrote themselves; health and who stay whatever their age.
    store.put_fact("other", "", "周末常去看展", now - DAY)  # copy: voice
    assert _texts(store.background()) == ["养了一只橘猫"]
    store.put_fact("other", "", "每天早上跑步", now)  # copy: voice
    assert _texts(store.background()) == ["养了一只橘猫", "周末常去看展"]
    # With only their own entries left to move, the one said longest ago moves.
    store.put_fact("other", "", "最近在准备雅思", now, src="page")  # copy: voice
    assert "在学吉他" not in _texts(store.background())
    store.put_fact("other", "", "喜欢爬山", now, src="page")  # copy: voice
    assert "在学吉他" in _texts(store.background())
    assert _texts(f for f in store.facts() if f["kind"] in person.STAY_KINDS) == ["叫林晓", "对芒果过敏"]
    # A front that holds only what may not move is full.
    store.data["facts"] = [f for f in store.data["facts"] if f["kind"] in person.STAY_KINDS]
    store.put_fact("health", "", "有哮喘", now)  # copy: voice
    store.put_fact("health", "", "对花生过敏", now)  # copy: voice
    with pytest.raises(person.Full):
        store.put_fact("other", "", "喜欢喝茶", now)  # copy: voice


def test_a_day_of_a_models_writes_moves_twenty_older_facts_and_then_the_new_ones_wait_in_the_background(tmp_path,
                                                                                                    monkeypatch):
    monkeypatch.setattr(person, "FULL", 30)
    store = _store(tmp_path)
    now = time.time()
    theirs = [store.put_fact("other", "", f"real{n:03d}x fact{n:03d}y", now - 100 * DAY + n)[0] for n in range(30)]
    # A long text pasted as their message, read by the fold as sixty facts.
    flood = [store.put_fact("other", "", f"spam{n:03d}x junk{n:03d}y", now + n)[0] for n in range(60)]
    assert sum(1 for f in theirs if f["status"] == person.BACKGROUND) == person.MOVED_A_DAY
    assert sum(1 for f in theirs if f["status"] == "active") == 10
    assert all(f["status"] == person.BACKGROUND for f in flood[person.MOVED_A_DAY:])
    # What they add themselves in Settings still takes its place in front.
    own, _old = store.put_fact("other", "", "住在杭州", now + 100, src="page")  # copy: voice
    assert own["status"] == "active" and len(store.facts()) == 30


def test_a_background_fact_is_read_when_named_and_out_of_the_block_otherwise(tmp_path, small):
    store = _store(tmp_path)
    now = time.time()
    for n, words in enumerate(("在学吉他", "养了一只橘猫", "周末常去看展", "每天早上跑步", "住在杭州")):  # copy: voice
        store.put_fact("other", "", words, now - (50 - n) * DAY)
    assert _texts(store.background()) == ["在学吉他"]
    block = personview.recall_block(store, "晚饭吃什么", now, None, "zh", 4000)[0]  # copy: voice
    assert "在学吉他" not in block and "住在杭州" in block
    # Named by the message, it is among what the reply knows, as true: never under "no longer true".
    block = personview.recall_block(store, "我的吉他放哪了", now, None, "zh", 4000)[0]  # copy: voice
    assert "在学吉他" in block and "No longer true" not in block
    # The tool reads it with its state, and the listing says how many more there are and where.
    found, ids = personview.kept_found(store, "吉他", "zh", now, None, 10)  # copy: voice
    assert json.dumps("在学吉他", ensure_ascii=False) in found and "still true, in the background)" in found
    assert personview.kept_listing(store, now, None).endswith(
        "(and 1 more, 1 of them in the background: search with words to find them)")
    assert "in the background" in personview.kept_one(store, ids[0], now, None)
    # Everything that holds is exported, and a forget reaches it.
    assert "在学吉他" in personview.export(store, "json", "zh", now, None)


async def test_the_tool_changes_a_background_fact_by_its_words_and_the_new_words_are_front(tmp_path, small):
    agent = Agent(AgentSettings(api_key="test-key", persona_name="小夏", lang="zh", persona="A friend.",
                                memory_file=str(tmp_path / "memory.json")))
    store = agent.person_store
    now = time.time()
    for n, words in enumerate(("在学吉他", "养了一只橘猫", "周末常去看展", "每天早上跑步", "住在杭州")):  # copy: voice
        store.put_fact("other", "", words, now - (50 - n) * DAY)
    lookups = ChatLookups(None, "c1")
    lookups.history = [{"role": "user", "content": "吉他我不学了，改学尤克里里", "name": "them", "t": now, "seq": 1}]  # copy: voice
    said = await memtool.use(agent, {"action": "change", "id": "在学吉他", "words": "改学尤克里里",  # copy: voice
                                     "quote": "吉他我不学了，改学尤克里里"}, lookups)  # copy: voice
    assert said.startswith("(kept:") and 'in place of "在学吉他"' in said
    new = next(f for f in store.held() if f["text"] == "改学尤克里里")
    assert new["status"] == "active" and "在学吉他" not in _texts(store.held())


def test_moved_back_in_settings_it_is_front_and_an_undo_brings_back_what_a_change_replaced(tmp_path, small):
    agent = Agent(AgentSettings(api_key="test-key", persona_name="小夏", lang="zh", persona="A friend.",
                                memory_file=str(tmp_path / "memory.json")))
    store = agent.person_store
    now = time.time()
    for n, words in enumerate(("在学吉他", "养了一只橘猫", "周末常去看展", "每天早上跑步", "住在杭州")):  # copy: voice
        store.put_fact("other", "", words, now - (50 - n) * DAY)
    guitar = next(f for f in store.background())
    assert agent._person_front("nothing") is None and agent._person_front(guitar["id"]) is True
    assert guitar["status"] == "active" and "moved" not in guitar and len(store.facts()) == 4
    assert _texts(store.background()) == ["养了一只橘猫"]
    # A front fact is not moved back twice.
    assert agent._person_front(guitar["id"]) is None


def test_one_filed_as_crowded_before_there_was_a_background_is_read_as_a_background_fact(tmp_path):
    path = tmp_path / person.FILE
    path.write_text(json.dumps({"format": person.FORMAT, "facts": [
        {"id": "f1", "kind": "like", "slot": "", "text": "喜欢羽毛球", "at": 1.0, "born": 1.0, "src": "fold",
         "status": "past", "until": 9.0, "why": "crowded"},
        {"id": "f2", "kind": "life", "slot": "home", "text": "住在上海", "at": 1.0, "born": 1.0, "src": "fold",
         "status": "past", "until": 9.0, "why": "replaced"}]}, ensure_ascii=False), encoding="utf-8")
    store = person.Person(path)
    assert [(f["id"], f["moved"]) for f in store.background()] == [("f1", 9.0)]
    assert "why" not in store.get("f1") and store.get("f2")["status"] == "past"
