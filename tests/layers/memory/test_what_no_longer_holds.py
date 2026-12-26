"""What is kept is told as it stands today: a like said for now ends with its last day, what happened on one day is over
and is not called untrue, a birthday on 29 February comes round every year, and the talk's summary says when it was
written. With health details off a plan about their health is neither read nor asked after. A plan the message names is
read however far ahead it is, and one wished luck with in the morning is still asked after in the evening."""
from __future__ import annotations

import time
from datetime import date, datetime, timedelta, timezone

import pytest
from harness.character import character

from mibo.engine import dm
from mibo.recall import person, personview
from mibo.text import channels

DAY = 86400.0
UTC = timezone.utc


def _store(folder) -> person.Person:
    return person.Person(folder / person.FILE)


def _block(store: person.Person, message: str, now: float, budget: float = 2000) -> str:
    return personview.recall_block(store, message, now, UTC, "en", budget)[0]


def _on(now: float, days: int) -> str:
    return (datetime.fromtimestamp(now, UTC).date() + timedelta(days=days)).isoformat()


def test_a_birthday_on_a_leap_day_comes_back_every_year(tmp_path):
    store = _store(tmp_path)
    plan = store.put_plan("Birthday", "2028-02-29", 0.0, yearly=True)
    due = []
    for year in (2028, 2029, 2030, 2031, 2032):
        assert store.tidy(datetime(year, 3, 20, tzinfo=UTC).timestamp(), UTC)
        due.append(plan["due"])
    assert due == ["2029-02-28", "2030-02-28", "2031-02-28", "2032-02-29", "2033-02-28"]


def test_a_like_said_for_now_is_no_longer_read_after_its_last_day(tmp_path):
    store, now = _store(tmp_path), time.time()
    row, _old = store.put_fact("like", "", "Spicy food this week", now - 5 * DAY, fields={"last_day": _on(now, -1)})
    assert "What else you know of them" not in _block(store, "What should I cook?", now)
    assert "no longer true since" in _block(store, "Do I like spicy food?", now)
    assert store.tidy(now, UTC) and row["status"] == "past"
    # Until its last day is over it holds.
    row, _old = store.put_fact("like", "", "Soup today", now, fields={"last_day": _on(now, 0)})
    assert "Soup today" in _block(store, "What should I cook?", now)


def test_what_happened_on_a_day_is_over_and_not_untrue(tmp_path):
    store, now = _store(tmp_path), time.time()
    day = _on(now, -30)
    store.put_fact("life", "tooth", "Had a wisdom tooth out", now - 30 * DAY, day=day)
    store.put_fact("life", "home", "Lives in Porto", now - 90 * DAY)
    store.tidy(now, UTC)
    store.end_fact(next(f for f in store.facts() if f["text"] == "Lives in Porto"), now)
    block = _block(store, "When did I have the wisdom tooth out, and did I live in Porto?", now)
    assert f'"Had a wisdom tooth out" (life, of {day}, over by now)' in block
    assert f'"Lives in Porto" (life, no longer true since {_on(now, 0)})' in block
    assert f"of {day}, over by now" in personview.kept_found(store, "tooth", "en", now, UTC, 5)[0]
    # One they said never happened is untrue, its day or not.
    row, _old = store.put_fact("life", "arm", "Broke an arm", now, day=_on(now, 0))
    store.end_fact(row, now)
    assert '"Broke an arm" (life, no longer true since' in _block(store, "Did I break an arm? Broke it?", now)


def test_the_talks_summary_says_when_it_was_written(tmp_path):
    store, now = _store(tmp_path), time.time()
    store.data["talk"].update(summary="Preparing for the finals.", at=now - 60 * DAY)
    assert f"What you two have talked about (as of {_on(now, -60)}):" in _block(store, "hello", now)


async def test_with_health_details_off_a_health_plan_is_neither_read_nor_asked_after(tmp_path):
    agent = character(tmp_path, "en")
    store, now = agent.person_store, time.time()
    today = date.today()
    plan = store.put_plan("Knee surgery", today.isoformat(), now, kind="health")

    def read() -> str:
        return (personview.recall_block(store, "What about my knee surgery?", now, None, "en", 2000)[0]
                + personview.kept_listing(store, now, None) + personview.kept_found(store, "knee", "en", now, None, 5)[0]
                + personview.kept_one(store, plan["id"], now, None))
    assert read().count("Knee surgery") == 4 and agent._follow_up_plan(today) is plan
    agent._person_settings(None, False)
    assert "Knee surgery" not in read() and agent._follow_up_plan(today) is None


def test_a_plan_the_message_names_is_read_however_far_ahead(tmp_path):
    store, now = _store(tmp_path), time.time()
    store.put_plan("Physics exam", _on(now, 60), now)
    store.put_plan("Dinner with Ana", _on(now, 2), now)
    assert "Physics exam" not in _block(store, "What a day", now)
    named = _block(store, "When is my physics exam?", now)
    assert "Physics exam" in named and "in 60 days" in named and "Dinner with Ana" in named


@pytest.mark.parametrize("reply, hour, days, asked", [
    ("Good luck with the math exam!", 8, 0, False), ("Ready for the math exam?", 8, 0, False),
    ("How did the math exam go?", 20, 0, True), ("How did the math exam go?", 9, -1, True),
    ("I hope the math exam went well.", 20, 0, False), ("How was your day?", 20, 0, False)])
def test_a_plan_is_asked_about_once_it_is_over_and_a_reply_asks(tmp_path, reply, hour, days, asked):
    store = _store(tmp_path)
    at = datetime(2026, 12, 10, hour, tzinfo=UTC)
    plan = store.put_plan("Math exam", (at.date() + timedelta(days=days)).isoformat(), at.timestamp() - DAY)
    assert bool(person.apply_turn(store, reply, at.timestamp(), UTC)) is asked
    assert plan["status"] == ("asked" if asked else "open")


def test_a_polite_question_in_japanese_has_no_question_mark(tmp_path):
    store = _store(tmp_path)
    at = datetime(2026, 12, 10, 20, tzinfo=UTC)
    store.put_plan("数学の試験", "2026-12-10", at.timestamp())
    assert person.apply_turn(store, "数学の試験、おつかれさまでした。", at.timestamp(), UTC) == []
    assert person.apply_turn(store, "数学の試験はいかがでしたか。", at.timestamp(), UTC)


def test_a_trip_is_not_over_on_its_first_day(tmp_path):
    store = _store(tmp_path)
    at = datetime(2026, 12, 10, 20, tzinfo=UTC)
    store.put_plan("Trip to Kyoto", "2026-12-10", at.timestamp(), until="2026-12-14")
    assert person.apply_turn(store, "How is the trip, is Kyoto cold?", at.timestamp(), UTC) == []
    assert person.apply_turn(store, "How was the trip to Kyoto?", at.timestamp() + 4 * DAY, UTC)


def test_while_nothing_is_kept_the_model_is_told_so(tmp_path):
    agent = character(tmp_path, "en")
    agent.person_store.put_fact("life", "", "Works in a bakery", time.time())
    said = [{"role": "user", "content": "Remember that I am vegetarian", "t": time.time(), "seq": 1}]

    def context(chat: str) -> str:
        return agent._build_dm_prompt(said, room=2000, window=100_000, pkey=dm.chat_key(chat)[1]).turn_context
    assert "Works in a bakery" in context("c1")
    agent._person_settings(False, None)
    assert "Memory is off in their settings" in context("c1") and "bakery" not in context("c1")
    agent._person_settings(True, None)
    temporary = context(f"{channels.PRIVATE_CHAT}c2")
    assert "This is a temporary chat" in temporary and "bakery" not in temporary
