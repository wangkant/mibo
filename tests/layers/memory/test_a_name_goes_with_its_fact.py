"""What the person is called is what a kept fact says: undone, ended, rewritten or forgotten, the name leaves every reply
with the fact, and the name before it is back when its own fact is. A person.json from before facts carried their name
reads the same, and its name goes and comes the same way."""
from __future__ import annotations

import json
import time

import pytest
from harness.character import character

from mibo.engine import dm
from mibo.recall import person, personview

CONV = dm.chat_key("c1")[1]
DAY = 86400


def _called(store: person.Person) -> str:
    """Who the block every reply carries says it is talking to."""
    block, _ids = personview.recall_block(store, "hello", time.time(), None, "en", 4000)
    return block.split("What you know about ", 1)[1].split(",", 1)[0]


NOBODY = "the person you are talking to"


@pytest.fixture
def agent(tmp_path):
    return character(tmp_path)


def _tom(store: person.Person, **more) -> dict:
    row, old = store.put_fact("who", "call_me", "Wants to be called Tom", time.time(), src="turn", name="Tom", **more)
    row["told"] = store.told([{"op": "change" if old else "add", "id": row["id"], "was": [f["id"] for f in old]}],
                             time.time())
    return row


def test_undoing_ending_or_forgetting_the_fact_takes_the_name_out_of_the_replies(agent):
    store = agent.person_store
    for take in (lambda row: agent._person_undo(row["told"], 0), lambda row: store.end_fact(row, time.time()),
                 lambda row: agent._person_forget(CONV, row["id"])):
        row = _tom(store)
        assert (store.name(), _called(store)) == ("Tom", "Tom")
        take(row)
        assert (store.name(), _called(store)) == ("", NOBODY)
        store.data.update(facts=[], never=[])


def test_the_name_before_is_back_with_its_own_fact(agent):
    store = agent.person_store
    store.put_fact("who", "name", "My name is Alexandra Kim", time.time() - 2 * DAY, name="Alexandra Kim")
    alex, _old = store.put_fact("who", "call_me", "Call me Alex", time.time() - DAY, name="Alex")
    row = _tom(store)
    assert store.name() == "Tom" and alex["status"] == "past"
    assert agent._person_undo(row["told"], 0) and store.name() == "Alex"
    # Ended, the full name is left; put back from the memory page, it is the name again.
    store.end_fact(alex, time.time())
    assert store.name() == "Alexandra Kim"
    store.restore(alex["id"], time.time())
    assert store.name() == "Alex"


def test_new_words_with_no_name_of_their_own_keep_only_the_name_they_say(agent):
    store = agent.person_store
    row = _tom(store)
    agent._person_edit(row["id"], "Tom is what I like to be called")
    assert store.name() == "Tom"
    agent._person_edit(row["id"], "Prefers a nickname of their own")
    assert store.name() == ""
    # The words before, put back, bring the name back.
    tid = next(t["id"] for t in store.data["trash"] if t["item"]["text"].startswith("Tom is"))
    store.restore(tid, time.time())
    assert store.name() == "Tom"
    # A change with no name beside it.
    held = store.facts()[0]
    store.put_fact("who", "call_me", "Wants no nickname now", time.time(), src="turn", revises=held)
    assert store.name() == ""


def test_two_facts_made_one_by_the_tidy_keep_the_name(agent):
    store = agent.person_store
    row = _tom(store)
    other, _old = store.put_fact("who", "nick", "Tom to friends and family", time.time())
    merged = store.merge([row, other], "Wants to be called Tom by friends and family", time.time())
    assert store.name() == "Tom"
    store.end_fact(merged, time.time())
    assert store.name() == ""


def test_a_forgotten_name_leaves_the_facts_that_say_it_in_other_words(agent):
    store = agent.person_store
    row, _old = store.put_fact("who", "call_me", "Uses the short form with friends", time.time(), name="Tomasz")
    _tom(store, revises=row)
    store.end_fact(row, time.time(), "replaced")
    agent._forget_everywhere(CONV, ["Tomasz"], ["Tomasz"], time.time(), chats=False)
    assert store.name() == "Tom" and "Tomasz" not in store.path.read_text(encoding="utf-8")
    agent._forget_everywhere(CONV, ["Tom"], ["Tom"], time.time(), chats=False)
    assert store.name() == "" and '"Tom"' not in store.path.read_text(encoding="utf-8")


def test_a_file_from_before_facts_carried_their_name_keeps_it_until_its_fact_goes(tmp_path):
    at = time.time() - DAY
    raw = {"format": person.FORMAT, "name": {"name": "Alexandra Kim", "call_me": "Alex"}, "facts": [
        {"id": f, "kind": "who", "slot": slot, "text": text, "at": at, "born": at, "src": "fold", "imp": 3,
         "status": "active", "conv": "c0", "refs": []}
        for f, slot, text in (("f1", "name", "My name is Alexandra Kim"), ("f2", "nickname", "Call me Alex"))]}
    (tmp_path / person.FILE).write_text(json.dumps(raw), encoding="utf-8")
    agent = character(tmp_path)
    store = agent.person_store
    assert store.name() == "Alex"
    row = _tom(store)
    assert store.name() == "Tom"
    assert agent._person_undo(row["told"], 0) and store.name() == "Alex"
    store.end_fact(store.get("f2"), time.time())
    assert store.name() == "Alexandra Kim"
    store.end_fact(store.get("f1"), time.time())
    assert store.name() == ""
