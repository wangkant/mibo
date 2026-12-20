"""What a preference asks of the finds and the remarks comes from the typed fields the model fills beside its words,
as the kind of source of a dislike does (consolidate._PERSON_RULES, person.typed_fields; Anthropic tool use takes
structured input through input_schema): whether a form asks for short or long things and for video or text, whether
a dislike is of a length or a medium, whether a manner asks for fewer messages, the last day of a like said for now.
No word of theirs is read for it: the same words without the fields tell the profile none of that."""
from __future__ import annotations

import json
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from harness.character import character

from mibo.engine import dm
from mibo.engine.agent import Agent
from mibo.engine.loop import ChatLookups
from mibo.feed import profile, today
from mibo.recall import memory, memtool, person
from mibo.store import paths
from mibo.text.clock import env_tz

CONV = dm.chat_key("c1")[1]
DAY = 86400
F1 = ("这周想多看点F1", "F1，这周想多看点")  # copy: voice
FORM = "短视频就好，五分钟以内"  # copy: voice


def _character(folder: Path, answer: dict | None = None) -> Agent:
    """The character with the judge's model saying `answer`."""
    agent = character(folder)

    async def ask(asked):
        return "{}", answer
    agent._ask_fold = ask
    return agent


async def _filed(folder: Path, words: str, kind: str, text: str = "", **typed) -> dict:
    """The profile once the judge filed `words` written on the memory page as one fact of `kind`."""
    agent = _character(folder, {"facts": [{"op": "add", "kind": kind, "slot": "", "text": text or words,
                                           "quote": words, "from": ["L1"], **typed}]})
    assert await agent._person_keep(CONV, [words], "page") == ("", 1)
    return profile.load(memory.today_runtime(agent), False)


def _today() -> date:
    return datetime.fromtimestamp(time.time(), env_tz()).date()


def _day_end(day: date) -> float:
    """When the local day `day` ends, in the zone the prompt and the fold count days in."""
    return datetime.combine(day + timedelta(days=1), datetime.min.time(), env_tz()).timestamp()


@pytest.mark.parametrize(("typed", "form"), [
    ({"short": True, "media": "video"}, (True, "video")),
    ({"short": False}, (False, None)),
    # The same words with no field, or with a value outside the field's own: nothing of length or medium.
    ({}, None),
    ({"short": "yes", "media": "短视频"}, None)])  # copy: voice
async def test_a_form_reaches_the_profile_by_its_typed_fields_and_not_by_its_words(tmp_path, typed, form):
    words = "短视频就好，五分钟以内"  # copy: voice
    kept = (await _filed(tmp_path, words, "form", **typed))["form"]
    assert ((kept["short"], kept["kind"]) if kept else None) == form


@pytest.mark.parametrize(("words", "typed", "form", "avoided"), [
    ("太长的视频我不看", {"short": False}, (True, None), []),  # copy: voice
    ("不想看图文", {"media": "text"}, (None, "video"), []),  # copy: voice
    # Of neither: a topic the ranking avoids, its thing the first clause the model wrote.
    ("恐怖片我一部都不看", {}, None, ["恐怖片"])])  # copy: voice
async def test_a_dislike_of_a_length_or_a_medium_asks_for_the_other_and_one_of_neither_is_a_topic(
        tmp_path, words, typed, form, avoided):
    text = "恐怖片，一部都不看" if not typed else ""  # copy: voice
    kept = await _filed(tmp_path, words, "dislike", text=text, **typed)
    assert ((kept["form"]["short"], kept["form"]["kind"]) if kept["form"] else None) == form
    assert [r["topic"] for r in kept["rules"] if r.get("kind") == "topic"] == avoided


@pytest.mark.parametrize("fewer", [True, False])
async def test_asking_for_fewer_messages_slows_the_remarks_by_the_typed_field_alone(tmp_path, fewer):
    words = "我忙的时候少给我发消息"  # copy: voice
    kept = await _filed(tmp_path, words, "manner", **({"fewer": True} if fewer else {}))
    assert kept["fewer"] is fewer and [p["text"] for p in kept["pinned"]] == [words]


@pytest.mark.parametrize("last", [2, None, -10])
async def test_a_like_said_for_now_is_a_wish_until_the_end_of_the_last_day_the_model_gave(tmp_path, last):
    day = _today() + timedelta(days=last or 0)
    kept = await _filed(tmp_path, F1[0], "like", text=F1[1], **({"until": day.isoformat()} if last else {}))
    if last == 2:
        assert [(x["topic"], x["until"]) for x in kept["likes"]] == [("F1", _day_end(day))]
        assert kept["walk_words"] == []
    else:
        # Without a last day, or with one before the day they said it (no day the model counted): a lasting like,
        # and a search word.
        assert [(x["topic"], "until" in x) for x in kept["likes"]] == [("F1", False)]
        assert kept["walk_words"] == ["F1"]


def test_a_like_whose_last_day_is_over_tells_the_profile_nothing_when_told_again(tmp_path):
    agent = _character(tmp_path)
    over = (_today() - timedelta(days=3)).isoformat()
    row, _old = agent.person_store.put_fact("like", "", F1[1], time.time() - 7 * DAY, fields={"last_day": over})
    assert row["last_day"] == over
    agent._tell_profile([row], time.time())
    assert profile.load(memory.today_runtime(agent), False)["likes"] == []


async def test_a_like_kept_in_the_turn_with_a_day_ahead_is_a_wish_until_that_day_and_no_plan(tmp_path):
    agent = _character(tmp_path)
    lookups = ChatLookups(None, "c1")
    lookups.history = [{"role": "user", "content": F1[0], "name": "them", "t": time.time(), "seq": 1}]
    last = _today() + timedelta(days=3)
    told = await memtool.use(agent, {"action": "add", "kind": "like", "words": F1[1], "quote": F1[0],
                                     "day": last.isoformat()}, lookups)
    assert told.startswith("(kept:"), told
    assert agent.person_store.plans() == []
    assert [(f["kind"], f["last_day"]) for f in agent.person_store.facts()] == [("like", last.isoformat())]
    likes = profile.load(memory.today_runtime(agent), False)["likes"]
    assert [(x["topic"], x["until"]) for x in likes] == [("F1", _day_end(last))]


def test_a_forget_takes_from_the_profile_what_says_most_of_the_fact_in_other_words(tmp_path):
    # No verb is read off a fact for its thing, so a rule kept in other words goes as a chat line saying it does.
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    now = time.time()
    profile.dislike(runtime, "tarta de durián", "topic", now, words="no quiero más tarta de durián")
    profile.like(runtime, "barcos pequeños", now, words="me encanta navegar en barcos pequeños")
    fact = "Detesta la tarta de durián"
    assert profile.forget(runtime, [fact, person.topic_of(fact)], [fact]) == ["tarta de durián"]
    kept = profile.load(runtime, False)
    assert kept["rules"] == [] and [x["topic"] for x in kept["likes"]] == ["barcos pequeños"]


def test_a_forget_takes_their_words_from_the_lookup_file_walks_left(tmp_path):
    # Nothing writes wonder.json now, but one walks left still holds their typed words until a forget scrubs them.
    runtime = tmp_path / "runtime"
    left = runtime / today.LOOKUP_FILE
    left.parent.mkdir(parents=True)
    left.write_text(json.dumps({"queue": [{"w": "tarta de durián", "at": 1, "asked": True}], "done": [
        {"w": "tarta de durián receta", "at": 2, "kept": 1, "ids": ["a"], "read": 3, "missed": [], "typed": True},
        {"w": "barcos pequeños", "at": 3, "kept": 0, "ids": [], "read": 2, "missed": [["Web", "none"]]}]}),
        encoding="utf-8")
    assert profile.forget(runtime, ["tarta de durián"]) == ["tarta de durián", "tarta de durián receta"]
    assert json.loads(left.read_text(encoding="utf-8")) == {"queue": [], "done": [
        {"w": "barcos pequeños", "at": 3, "kept": 0, "ids": [], "read": 2, "missed": [["Web", "none"]]}]}


def test_a_forget_reaches_the_thing_a_fact_names_first_where_another_verb_said_it(tmp_path):
    agent = _character(tmp_path)
    runtime, now = memory.today_runtime(agent), time.time()
    runtime.mkdir(parents=True, exist_ok=True)
    fact, _old = agent.person_store.put_fact("dislike", "", "香菜，不喜欢", now)  # copy: voice
    # What it is about is its first clause, the thing as the model put it first; no verb is read off a fact.
    assert [person.topic_of(t) for t in (fact["text"], "不喜欢香菜", "can't stand cilantro")] == [  # copy: voice
        "香菜", "不喜欢香菜", "can't stand cilantro"]  # copy: voice
    profile.like(runtime, "海边散步", now, words="喜欢在海边散步")  # copy: voice
    profile.dislike(runtime, "香菜", "topic", now, words="我不爱吃香菜")  # copy: voice
    agent._forget_everywhere(CONV, [fact["text"]], [fact["text"]], now, chats=False)
    kept = profile.load(runtime, False)
    assert kept["rules"] == [] and [x["topic"] for x in kept["likes"]] == ["海边散步"]  # copy: voice


@pytest.mark.parametrize(("fact", "thing"), [
    ("香菜：不喜欢", "香菜"),  # copy: voice
    ("Cilantro: can't stand it", "Cilantro"),
    ("香菜、一点都不能吃", "香菜"),  # copy: voice
    ("Cilantro - can't stand it", "Cilantro"),
    ("香菜——一点都不能吃", "香菜"),  # copy: voice
    # A time, an address and a hyphenated word are not where a clause ends.
    ("Jogging at 6:30, every morning", "Jogging at 6:30"),
    ("https://example.com/feed, every morning", "https://example.com/feed"),
    ("Well-made pens", "Well-made pens"),
])
def test_the_thing_of_a_preference_ends_where_its_first_clause_does(fact, thing):
    assert person.topic_of(fact) == thing


def test_facts_made_one_or_put_back_keep_what_the_model_read_them_as(tmp_path):
    store = person.Person(tmp_path / person.FILE)
    store.load()
    now, last = time.time(), (_today() + timedelta(days=2)).isoformat()
    short, _old = store.put_fact("form", "", "短视频就好", now - 2 * DAY, fields={"short": True})  # copy: voice
    video, _old = store.put_fact("form", "media", "要视频，不要图文", now - DAY, fields={"media": "video"})  # copy: voice
    merged = store.merge([short, video], "短视频就好，不要图文", now)  # copy: voice
    assert (merged["short"], merged["media"]) == (True, "video")
    # What a like is about turns on its field: a wish for now made one with a lasting like is lasting.
    wish, _old = store.put_fact("like", "", F1[1], now - 2 * DAY, fields={"last_day": last})
    lasting, _old = store.put_fact("like", "sport.f1", "F1，每场正赛都看", now - DAY)  # copy: voice
    assert wish["last_day"] == last and "last_day" not in store.merge([wish, lasting], "F1，每场正赛都看，这周想多看点", now)  # copy: voice
    # Ended and put back in the same words.
    store.end_fact(merged, now)
    back, _old = store.restore(merged["id"], now)
    assert (back["short"], back["media"]) == (True, "video")


async def test_their_own_rewrite_keeps_none_of_the_typed_fields_the_words_before_had(tmp_path):
    agent = _character(tmp_path, {"facts": [{"op": "add", "kind": "form", "slot": "", "text": FORM, "quote": FORM,
                                             "from": ["L1"], "short": True, "media": "video"}]})
    assert await agent._person_keep(CONV, [FORM], "page") == ("", 1)
    (row,) = agent.person_store.facts()
    agent._person_edit(row["id"], "长文章就好，十分钟以上的也行")  # copy: voice
    edited = agent.person_store.get(row["id"])
    assert edited["kind"] == "form" and not {"short", "media"} & edited.keys()
    # Nothing of length or medium that the new words were not filed with reaches the profile.
    assert not profile.load(memory.today_runtime(agent), False)["form"]


def _asked_yes(agent: Agent) -> None:
    async def yes(conversation: str, card: dict, risk: str) -> bool:
        return True
    agent.ask_in_chat = yes


@pytest.mark.parametrize("quoted", [False, True])
async def test_a_change_in_the_turn_keeps_the_typed_fields_the_memory_tool_cannot_name(tmp_path, quoted):
    # Asked in the chat and made on their yes, or standing on their line: the tool names no length or medium.
    agent = _character(tmp_path)
    _asked_yes(agent)
    store = agent.person_store
    row, _old = store.put_fact("form", "", FORM, time.time() - DAY, fields={"short": True, "media": "video"})
    line, words = "短视频就好，三分钟以内的那种", "短视频就好，三分钟以内"  # copy: voice
    lookups = ChatLookups(None, "c1")
    lookups.history = [{"role": "user", "content": line if quoted else "帮我整理记忆", "name": "them",  # copy: voice
                        "t": time.time(), "seq": 1}]
    told = await memtool.use(agent, {"action": "change", "id": row["id"], "words": words,
                                     **({"quote": line} if quoted else {})}, lookups)
    assert told.startswith("(kept:"), told
    (new,) = store.facts()
    assert (new["text"], new.get("short"), new.get("media")) == (words, True, "video")
    form = profile.load(memory.today_runtime(agent), False)["form"]
    assert (form["short"], form["kind"], form["words"]) == (True, "video", words)


def test_undoing_a_profile_line_taken_out_brings_back_what_it_asked_for(tmp_path):
    at, last = time.time() - DAY, _today() + timedelta(days=2)
    (tmp_path / person.FILE).write_text(json.dumps({"format": 1, "use": {"on": True, "health": True}}),
                                        encoding="utf-8")
    runtime = paths.runtime_dir()
    runtime.mkdir(parents=True, exist_ok=True)
    platforms = "视频平台的推荐都不要"  # copy: voice
    # Lines no fact holds: the change of format takes them out once, each with its “Undo”.
    (runtime / profile.FILE).write_text(json.dumps({
        "form": {"short": True, "kind": "video", "words": FORM, "at": at},
        "likes": [{"topic": "F1", "words": F1[1], "at": at, "until": _day_end(last)}],
        "rules": [{"kind": "source_class", "key": "platforms", "by": "chat", "words": platforms, "at": at}]},
        ensure_ascii=False), encoding="utf-8")
    agent = _character(tmp_path)
    store = agent.person_store
    uid = store.data["fold"]["tell"]
    rows = next(u["rows"] for u in store.data["updates"] if u["id"] == uid)
    assert sorted(r["text"] for r in rows) == sorted([FORM, F1[1], platforms])
    for n in range(len(rows)):
        assert agent._person_undo(uid, n)
    kept = profile.load(runtime, False)
    assert (kept["form"]["short"], kept["form"]["kind"]) == (True, "video")
    assert [(x["topic"], x["until"]) for x in kept["likes"]] == [("F1", _day_end(last))]
    assert [(r["kind"], r["key"]) for r in kept["rules"]] == [("source_class", "platforms")]


def test_a_plans_words_lose_its_own_day_written_in_them_and_keep_other_numbers(tmp_path):
    store = person.Person(tmp_path / person.FILE)
    store.load()
    now = time.time()
    assert store.put_plan("2026-12-12 去医院复查（12-12）", "2026-12-12", now)["text"] == "去医院复查"  # copy: voice
    assert store.put_plan("周末跑 10-15 公里，分 3-4 组", "2026-12-13", now)["text"] == "周末跑 10-15 公里，分 3-4 组"  # copy: voice
