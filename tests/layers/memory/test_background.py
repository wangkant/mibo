"""A kept fact that gives way for room still holds: it moves to the background, out of the block every reply reads,
and is not deleted or filed as no longer true, as ChatGPT manages saved memories by "keeping the most relevant
details prioritized and moving less important ones to the background" (help.openai.com, Memory FAQ, as archived
2026-02-25). It is read when a message names it, and by the memory tool with its state; said again or changed, it is
front. Past what memory holds the one least worth keeping leaves for the trash, where restore puts it back, and memory
is never full. What gives way goes by tiers: a background fact before a front one, a model's before their own entry,
health details and who they are last; within a tier, the least worth keeping on MemoryBank's forgetting curve, which a
fact said again falls along more slowly. A day of a model's writes pushes 20 older facts at most at each bound, so a
long text pasted as their message cannot push what they said out of reach or out of memory."""
from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from mibo.config.settings import AgentSettings
from mibo.engine.agent import Agent
from mibo.engine.loop import ChatLookups
from mibo.recall import memtool, person, personview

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
    monkeypatch.setattr(person, "FRONT_MAX", 4)


def _row(n: int, at: float, status: str = "active") -> dict:
    """A fact a fold kept at `at`, its words shared with no other."""
    return {"id": f"f{n:05d}", "kind": "other", "slot": "", "text": f"real{n:03d}x fact{n:03d}y", "at": at, "born": at,
            "src": "fold", "imp": 3, "status": status, "conv": "", "refs": []}


def test_room_is_made_by_the_fact_said_longest_ago_their_own_entry_after_a_models_and_health_and_who_last(tmp_path,
                                                                                                      small):
    store = _store(tmp_path)
    now = time.time()
    store.put_fact("health", "", "对芒果过敏", now - 400 * DAY)  # copy: voice
    store.put_fact("who", "", "叫林晓", now - 350 * DAY)  # copy: voice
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
    # A front that holds only health details and who they are still takes a new fact: the one of them said longest
    # ago moves, and nothing is refused.
    store.data["facts"] = [f for f in store.data["facts"] if f["kind"] in person.STAY_KINDS]
    store.put_fact("health", "", "有哮喘", now)  # copy: voice
    store.put_fact("health", "", "对花生过敏", now)  # copy: voice
    tea, _old = store.put_fact("other", "", "喜欢喝茶", now)  # copy: voice
    assert tea["status"] == "active" and _texts(store.background()) == ["对芒果过敏"]


def test_a_fact_said_again_falls_along_the_forgetting_curve_more_slowly_than_one_said_once_since(tmp_path,
                                                                                               monkeypatch):
    monkeypatch.setattr(person, "FRONT_MAX", 2)
    store = _store(tmp_path)
    now = time.time()
    again, _old = store.put_fact("other", "", "养了一只橘猫", now - 60 * DAY)  # copy: voice
    store.put_fact("other", "", "养了一只橘猫", now - 59 * DAY)  # copy: voice
    once, _old = store.put_fact("other", "", "周末常去看展", now - 50 * DAY)  # copy: voice
    assert (person.times(again), person.times(once)) == (2, 1)
    store.put_fact("other", "", "每天早上跑步", now)  # copy: voice
    assert _texts(store.background()) == ["周末常去看展"]
    # A line read again (the memory tool kept it in the turn, the fold reads it after the chat) is no new mention.
    store.put_fact("other", "", "养了一只橘猫", now - 59 * DAY)  # copy: voice
    assert person.times(again) == 2
    # Said again, the background fact is front, and counts once more.
    store.put_fact("other", "", "周末常去看展", now)  # copy: voice
    assert person.times(once) == 2 and once["status"] == "active"


def test_a_new_value_and_a_merge_carry_how_many_times_the_thing_was_said(tmp_path):
    store = _store(tmp_path)
    now = time.time()
    store.put_fact("life", "home.city", "住在杭州", now - 3 * DAY)  # copy: voice
    store.put_fact("life", "home.city", "住在杭州", now - 2 * DAY)  # copy: voice
    moved, [before] = store.put_fact("life", "home.city", "搬到上海了", now - DAY)  # copy: voice
    assert before["status"] == "past" and person.times(moved) == 3
    play, _old = store.put_fact("like", "", "每周末打羽毛球", now - DAY)  # copy: voice
    hours, _old = store.put_fact("like", "", "打羽毛球一次两个小时", now)  # copy: voice
    assert person.times(store.merge([play, hours], "每周末打羽毛球，一次两个小时", now)) == 2  # copy: voice


def test_past_what_memory_holds_the_least_worth_keeping_leaves_for_the_trash_and_comes_back_by_restore(tmp_path,
                                                                                                     monkeypatch):
    monkeypatch.setattr(person, "FRONT_MAX", 3)
    monkeypatch.setattr(person, "KEPT_MAX", 5)
    store = _store(tmp_path)
    now = time.time()
    store.put_fact("health", "", "对芒果过敏", now - 400 * DAY)  # copy: voice
    store.put_fact("other", "", "在学吉他", now - 300 * DAY, src="page")  # copy: voice
    for n, words in enumerate(("养了一只橘猫", "周末常去看展", "每天早上跑步")):  # copy: voice
        store.put_fact("other", "", words, now - (200 - 10 * n) * DAY)
    assert _texts(store.background()) == ["养了一只橘猫", "周末常去看展"] and len(store.held()) == 5
    # One more: the newest front fact a model kept moves, and of the background the one said longest ago leaves.
    new, _old = store.put_fact("other", "", "最近在准备雅思", now)  # copy: voice
    assert new["status"] == "active" and len(store.held()) == 5 and "养了一只橘猫" not in _texts(store.held())
    [faded] = [t for t in store.data["trash"] if t["why"] == person.FADED]
    assert faded["item"]["text"] == "养了一只橘猫"
    # The page lists it with what can be put back; restored, it is theirs, front, as often said as it was, and the
    # least worth keeping gives way for it in turn.
    assert faded["id"] in [r["tid"] for r in personview.page_view(store)["trash"]]
    back, _old = store.restore(faded["id"], now)
    assert back["text"] == "养了一只橘猫" and back["status"] == "active" and back["born"] == faded["item"]["born"]
    assert len(store.held()) == 5 and "周末常去看展" not in _texts(store.held())
    # A forget reaches what left for the trash too.
    store.forget(lambda text: "看展" in text, now)
    assert not [t for t in store.data["trash"] if "看展" in t["item"]["text"]]


def test_a_day_of_a_models_writes_lets_twenty_facts_leave_memory_and_then_the_new_ones_leave_themselves(tmp_path,
                                                                                                    monkeypatch):
    monkeypatch.setattr(person, "FRONT_MAX", 10)
    monkeypatch.setattr(person, "KEPT_MAX", 30)
    store = _store(tmp_path)
    now = time.time()
    store.data["facts"] = [_row(n, now - 100 * DAY + n, "active" if n >= 20 else person.BACKGROUND) for n in range(30)]
    theirs = list(store.data["facts"])
    flood = [store.put_fact("other", "", f"spam{n:03d}x junk{n:03d}y", now + n)[0] for n in range(60)]
    held = store.held()
    assert sum(1 for f in theirs if any(f is g for g in held)) == 30 - person.MOVED_A_DAY
    assert all(any(f is g for g in held) for f in flood[:person.MOVED_A_DAY])
    assert not any(any(f is g for g in held) for f in flood[person.MOVED_A_DAY:])
    # Each is in the trash, to be put back, and memory holds what it may.
    assert sum(1 for t in store.data["trash"] if t["why"] == person.FADED) == 60 and len(held) == 30


def test_a_day_of_a_models_writes_moves_twenty_older_facts_and_then_the_new_ones_wait_in_the_background(tmp_path,
                                                                                                    monkeypatch):
    monkeypatch.setattr(person, "FRONT_MAX", 30)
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
