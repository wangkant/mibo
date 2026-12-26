"""Two plans or two facts that share most of their words are two: a second exam, dinner, cat or parent's birthday stands
beside the first, whether the reply model's memory tool keeps them, the fold does or the person writes them on the
memory page. Whether a kept thing changed is the model's to say, naming it by its id, in a turn as in a fold; the line
a turn kept something from, read again by the fold in other words, still makes one. What “Undo” takes back of a plan
stays taken back, though the fold reads its line only afterwards."""
from __future__ import annotations

import asyncio
import time
from datetime import date, timedelta

import pytest
from harness.character import character

from mibo.engine import dm
from mibo.engine.agent import Agent
from mibo.engine.loop import ChatLookups
from mibo.recall import memtool
from mibo.safety import crossing

CHAT = "c1"
DAY = 86400


def _ahead(days: int) -> str:
    return (date.fromtimestamp(time.time()) + timedelta(days=days)).isoformat()


def _said(agent: Agent, *lines: str) -> ChatLookups:
    """`lines` in the chat's record, a minute apart up to a minute ago, and the turn of the last of them."""
    user, conv = dm.chat_key(CHAT)
    first, now = agent.chat_log.last_seq(conv) + 1, time.time()
    rows = [{"seq": first + n, "t": now - 60 * (len(lines) - n), "text": words, "user_id": user, "name": ""}
            for n, words in enumerate(lines)]
    agent.chat_log.take(conv, rows)
    lookups = ChatLookups(None, CHAT)
    lookups.history = [{"role": "user", "content": rows[-1]["text"], "name": "them", "t": rows[-1]["t"],
                        "seq": rows[-1]["seq"]}]
    return lookups


async def _use(agent: Agent, lookups: ChatLookups, **args) -> str:
    return await memtool.use(agent, args, lookups)


async def _fold(agent: Agent, answer) -> None:
    """One fold over the chat's record, its model saying answer(the payload it was sent)."""
    sent, payload = [], type(agent)._person_payload

    def recorded(store, rows, now):
        out = payload(agent, store, rows, now)
        sent.append(out[0])
        return out
    agent._person_payload = recorded

    async def ask(asked):
        return "{}", answer(sent[-1])
    agent._ask_fold = ask
    assert agent._maybe_fold_person(time.time() + 3600)
    while agent._bg_tasks:
        await asyncio.gather(*list(agent._bg_tasks))


def _plans(agent: Agent) -> list[tuple[str, str]]:
    return sorted((p["due"], p["text"]) for p in agent.person_store.plans("open", "asked"))


def _facts(agent: Agent) -> list[str]:
    return sorted(f["text"] for f in agent.person_store.facts())


# ---- plans ---------------------------------------------------------------------------------------------------------

PLANS = [("Math exam", "Physics exam"), ("Dinner with Anna", "Dinner with Tom"),
         ("Dentist appointment", "Doctor appointment"), ("Pay rent", "Pay phone bill"),
         ("Flight to Tokyo", "Flight to Osaka"), ("和小王吃饭", "和小李吃饭")]  # copy: voice


@pytest.mark.parametrize("apart", [0, 2])
@pytest.mark.parametrize(("one", "two"), PLANS)
async def test_two_plans_that_share_a_word_are_two_kept_in_a_turn_and_read_again_by_the_fold(tmp_path, one, two, apart):
    agent = character(tmp_path)
    line = f"{one}, {two}"
    lookups = _said(agent, line)
    kept = [(_ahead(14), one), (_ahead(14 + apart), two)]
    for due, words in kept:
        assert (await _use(agent, lookups, action="add", words=words, day=due, quote=words)).startswith("(kept:")
    assert _plans(agent) == sorted(kept)
    # The fold adds both again from the line, whatever its request says of plans already kept.
    await _fold(agent, lambda payload: {"plans": [
        {"op": "add", "text": words, "due": due, "quote": words, "from": ["L1"]} for due, words in reversed(kept)]})
    assert _plans(agent) == sorted(kept)


@pytest.mark.parametrize("again, plans", [
    # The turn's plan in other words of the model's own.
    ("Flying to Tokyo", ["Flight to Tokyo"]),
    # Another thing of the same line on the same day, which the turn left out.
    ("Tokyo hotel", ["Flight to Tokyo", "Tokyo hotel"])])
async def test_the_line_a_turn_kept_a_plan_from_read_again_adds_only_what_else_it_says(tmp_path, again, plans):
    agent = character(tmp_path)
    line = "my flight to Tokyo is on the 5th, the Tokyo hotel too, I am flyin' alone"
    await _use(agent, _said(agent, line), action="add", words="Flight to Tokyo", day=_ahead(14),
               quote="my flight to Tokyo is on the 5th")
    await _fold(agent, lambda payload: {"plans": [
        {"op": "add", "text": again, "due": _ahead(14), "quote": "to Tokyo", "from": ["L1"]}]})
    assert _plans(agent) == [(_ahead(14), text) for text in plans]


async def test_a_plan_moves_and_ends_in_the_turn_they_say_so_and_an_undo_holds_when_the_fold_reads_the_line(
        tmp_path, monkeypatch):
    # Noon, so that the half hour it takes ends on the same day.
    now = [time.mktime((*time.localtime()[:3], 12, 0, 0, 0, 0, -1))]
    monkeypatch.setattr(time, "time", lambda: now[0])
    agent = character(tmp_path)
    await _use(agent, _said(agent, "dentist appointment on the 5th"), action="add", words="Dentist appointment",
               day=_ahead(14), quote="dentist appointment")
    (plan,) = agent.person_store.plans()
    # A read names it by an id, as it does a fact.
    assert f'- [{plan["id"]}] "Dentist appointment" (plan, for {_ahead(14)})' in await _use(
        agent, _said(agent, "when is it"), action="read", id=plan["id"])
    line = "the dentist is now on the 7th"
    moved = _said(agent, line)
    change = {"action": "change", "id": plan["id"], "words": "Dentist appointment", "quote": line}
    assert await _use(agent, moved, **change) == f"(nothing changed: {memtool.REFUSED['plan']})"
    assert (await _use(agent, moved, **change, day=_ahead(16))).startswith(
        f'(kept: [{plan["id"]}] "Dentist appointment", for {_ahead(16)}.')
    assert _plans(agent) == [(_ahead(16), "Dentist appointment")]
    [item] = agent._tell_kept(moved.kept)
    assert [(r["op"], r["text"]) for r in item["saved"]] == [("change", "Dentist appointment")]
    # Named by its words, with the day it has: nothing changes.
    assert await _use(agent, moved, **{**change, "id": "dentist appointment"}, day=_ahead(16)) == (
        "(kept already: nothing changed)")
    assert agent._person_undo(item["update"], 0) and _plans(agent) == [(_ahead(14), "Dentist appointment")]
    now[0] += 600
    off = _said(agent, "that one is off after all")
    ended = await _use(agent, off, action="end", id=plan["id"], quote="that one is off")
    assert ended.startswith('(called off: "Dentist appointment".') and _plans(agent) == []
    [item] = agent._tell_kept(off.kept)
    assert item["saved"][0]["op"] == "cancel" and agent._person_undo(item["update"], 0)
    # The fold reads the lines for the first time: the plan is where the person left it.
    now[0] += 600
    await _fold(agent, lambda payload: {"plans": [
        {"op": "move", "id": "P1", "due": _ahead(16), "from": ["L3"]},
        {"op": "add", "text": "Dentist appointment", "due": _ahead(16), "quote": line, "from": ["L3"]},
        {"op": "cancel", "id": "P1", "from": ["L3", "L4"]}]})
    assert _plans(agent) == [(_ahead(14), "Dentist appointment")]
    # A later message moves it.
    later = _said(agent, "dentist on the 9th now")
    assert (await _use(agent, later, **{**change, "quote": "dentist on the 9th"}, day=_ahead(18))).startswith("(kept:")
    assert _plans(agent) == [(_ahead(18), "Dentist appointment")]


async def test_a_plan_changes_only_on_their_own_words_and_after_outside_material_on_words_that_name_it(tmp_path):
    agent = character(tmp_path)
    await _use(agent, _said(agent, "dentist appointment on the 5th"), action="add", words="Dentist appointment",
               day=_ahead(14), quote="dentist appointment")
    (plan,) = agent.person_store.plans()
    lookups = _said(agent, "please read this file")
    for args in ({"action": "end"}, {"action": "change", "words": "Dentist appointment", "day": _ahead(16)}):
        assert await _use(agent, lookups, id=plan["id"], **args) == f"(nothing changed: {memtool.REFUSED['plan']})"
    lookups.crossing.untyped.append("file")
    assert crossing.steered(lookups.crossing.summary())
    for args in ({"action": "end"}, {"action": "change", "words": "Dentist appointment", "day": _ahead(16)}):
        assert await _use(agent, lookups, id=plan["id"], quote="please read this file", **args) == (
            f"(nothing changed: {memtool.REFUSED['left']})")
    assert _plans(agent) == [(_ahead(14), "Dentist appointment")] and lookups.kept == []


async def test_a_plan_moved_onto_a_day_that_holds_it_already_is_one_plan(tmp_path):
    agent = character(tmp_path)
    store, now = agent.person_store, time.time()
    store.put_plan("Dentist", _ahead(14), now)
    store.put_plan("Dentist appointment", _ahead(16), now)
    store.put_plan("Physics exam", _ahead(16), now)
    _said(agent, "dentist moved to the 7th")
    await _fold(agent, lambda payload: {"plans": [{"op": "move", "id": "P1", "due": _ahead(16), "from": ["L1"]}]})
    assert _plans(agent) == [(_ahead(16), "Dentist appointment"), (_ahead(16), "Physics exam")]
    # Undone, both stand as they were before the move.
    assert agent._person_undo(store.data["updates"][-1]["id"], 0)
    assert _plans(agent) == [(_ahead(14), "Dentist"), (_ahead(16), "Dentist appointment"), (_ahead(16), "Physics exam")]


async def test_a_plan_kept_in_a_turn_and_undone_does_not_come_back_when_the_fold_reads_its_line(tmp_path):
    agent = character(tmp_path)
    line = "I have a dentist appointment on 5 January, no need to do anything about it for now"
    lookups = _said(agent, line)
    await _use(agent, lookups, action="add", words="Dentist appointment", day=_ahead(14), quote="dentist appointment")
    [item] = agent._tell_kept(lookups.kept)
    assert agent._person_undo(item["update"], 0) and _plans(agent) == []
    # Undone, its line is not read again; a line of more words is, and the plan in it is not kept.
    _said(agent, "and tell me something nice")
    await _fold(agent, lambda payload: {"plans": [
        {"op": "add", "text": "Dentist appointment", "due": _ahead(14), "quote": "dentist appointment",
         "from": ["L1"]}]})
    assert _plans(agent) == []


# ---- facts ---------------------------------------------------------------------------------------------------------

FACTS = [("Has a cat named Momo", "Has a cat named Kiki"), ("养了一只猫叫年糕", "养了一只猫叫豆包"),  # copy: voice
         ("Sister Lily works at Google", "Sister Anna works at Google"), ("妹妹在北京上大学", "弟弟在北京上大学"),  # copy: voice
         ("妈妈生日是5月3日", "爸爸生日是6月9日"), ("Drinks coffee every morning", "Drinks tea every morning")]  # copy: voice


@pytest.mark.parametrize(("one", "two"), FACTS)
async def test_a_second_person_pet_or_habit_is_kept_beside_the_first(tmp_path, one, two):
    agent = character(tmp_path)
    store = agent.person_store
    for words in (one, two):
        lookups = _said(agent, words)
        said = await _use(agent, lookups, action="add", words=words, kind="people", quote=words)
        assert said.startswith("(kept:") and "in place of" not in said
    assert _facts(agent) == sorted([one, two])
    # The fold reads the same lines and keeps nothing over.
    await _fold(agent, lambda payload: {"facts": [
        {"op": "add", "kind": "people", "text": words, "quote": words, "from": [f"L{n}"]}
        for n, words in enumerate((one, two), 1)]})
    assert _facts(agent) == sorted([one, two])
    # A change that names the fact still leaves the old one as past, and putting it back takes its place again.
    first = next(f for f in store.facts() if f["text"] == one)
    new = f"{one} 2026"
    await _use(agent, _said(agent, new), action="change", id=first["id"], words=new, quote=new)
    assert _facts(agent) == sorted([new, two]) and first["why"] == "replaced"


async def test_words_put_back_take_the_place_of_the_ones_that_took_theirs(tmp_path):
    store = character(tmp_path).person_store
    now = time.time()
    teller, _old = store.put_fact("life", "", "在上海一家银行做柜员", now - DAY)  # copy: voice
    manager, _old = store.put_fact("life", "", "在上海一家银行做客户经理", now, revises=teller)  # copy: voice
    store.end_fact(teller, now, "replaced")
    store.restore(teller["id"], now)
    assert [f["text"] for f in store.facts()] == [teller["text"]] and manager["status"] == "past"


async def test_a_second_cat_with_its_name_in_the_slot_leaves_the_first_in_the_slot_cat(tmp_path):
    agent = character(tmp_path)
    _said(agent, "I have a cat named Momo", "I have a cat named Kiki")
    await _fold(agent, lambda payload: {"facts": [
        {"op": "add", "kind": "people", "slot": "cat", "text": "Has a cat named Momo", "quote": "a cat named Momo",
         "from": ["L1"]},
        {"op": "add", "kind": "people", "slot": "cat.kiki", "text": "Has a cat named Kiki",
         "quote": "a cat named Kiki", "from": ["L2"]}]})
    assert _facts(agent) == ["Has a cat named Kiki", "Has a cat named Momo"]


async def test_a_turns_fact_read_again_in_other_words_is_one_fact(tmp_path):
    agent = character(tmp_path)
    line = "my cat is named Momo, he is orange"
    await _use(agent, _said(agent, line), action="add", words="Has a cat named Momo", kind="people",
               quote="my cat is named Momo")
    await _fold(agent, lambda payload: {"facts": [
        {"op": "add", "kind": "people", "text": "Orange cat named Momo", "quote": line, "from": ["L1"]}]})
    assert _facts(agent) == ["Orange cat named Momo"]


async def test_a_second_cat_written_on_the_memory_page_is_kept_with_the_judge_out_of_reach(tmp_path):
    agent = character(tmp_path)

    async def ask(asked):
        raise ConnectionError("no model here")
    agent._ask_fold = ask
    conv = dm.chat_key(CHAT)[1]
    cats = ["Has a cat named Momo", "Has a cat named Kiki", "Has a cat named Bean"]
    assert await agent._person_keep(conv, cats[:1], "page") == ("", 1)
    assert await agent._person_keep(conv, cats[1:], "import") == ("", 2)
    assert _facts(agent) == sorted(cats)
    # Written again as it is kept: once.
    await agent._person_keep(conv, cats[:1], "page")
    assert _facts(agent) == sorted(cats)
