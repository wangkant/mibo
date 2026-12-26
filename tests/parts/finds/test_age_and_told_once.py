"""A find is as old as its source says it is, not as the moment it was found: an old article read today stands behind
today's, is not called new, and the model is told its age. And a story several sources tell is brought once: the
person shown or turning down one telling is not brought another, while a series, and a telling behind a sign-in, are
left as they were."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest
from harness.finds import NOW

from mibo.feed import life, recommend, taste
from mibo.feed import reactions as feed
from mibo.feed.sources import judge
from mibo.store.library import DISMISSED, Item

DAY = 86400
SEEDS = range(8)


def iso(ago: float) -> str:
    return (datetime.fromtimestamp(NOW, timezone.utc) - timedelta(seconds=ago)).isoformat()


def out(shelf, title: str, ago: float | None, **about) -> Item:
    """A find just made of something published `ago` seconds ago (None: its source says no time)."""
    item = shelf.add(title, hours_ago=0.1, **about)
    item.published = "" if ago is None else iso(ago)
    return shelf.library.add(item)


@pytest.mark.parametrize("said, moment", [
    ("2026-12-22T12:05:54.924-06:00", datetime(2026, 12, 22, 18, 5, 54, 924000, tzinfo=timezone.utc)),
    ("2026-12-22T18:05:54Z", datetime(2026, 12, 22, 18, 5, 54, tzinfo=timezone.utc)),
    ("2026-12-22 18:05:54", datetime(2026, 12, 22, 18, 5, 54, tzinfo=timezone.utc)),
    ("Tue, 22 Dec 2026 10:00:00 +0800", datetime(2026, 12, 22, 2, tzinfo=timezone.utc)),
    ("2026-12-18", datetime(2026, 12, 18, tzinfo=timezone.utc)),
    # Before 1970, as an old song on a chart: Windows' own clock functions refuse such a time.
    ("1957-12-02T00:00:00Z", datetime(1957, 12, 2, tzinfo=timezone.utc)),
    ("1957-12-02", datetime(1957, 12, 2, tzinfo=timezone.utc)),
    # A month or a year alone names no day.
    ("2026-12", None), ("2026", None),
    ("3 hours ago", None), ("2026年12月", None), ("", None)])
def test_a_source_s_date_is_read_in_the_forms_sources_give_it(said, moment):
    found = datetime(2026, 12, 23, tzinfo=timezone.utc).timestamp()
    item = Item(url="https://shore.example/", published=said, seen_at=int(found))
    assert item.came_out() == (moment and moment.timestamp())
    assert item.age(found) == (found - moment.timestamp() if moment else 0)
    # A day alone stays one: no hour is made up for it.
    assert item.dated() == ("" if moment is None else said if len(said) == 10 else moment.isoformat(timespec="seconds"))


def test_a_time_hours_ahead_is_the_moment_it_was_found_and_one_days_ahead_is_no_publishing():
    # As feeds that give their own local time as GMT say it.
    item = Item(url="https://shore.example/", published=iso(-8 * 3600), seen_at=NOW)
    assert item.came_out() == NOW and item.age(NOW + 60) == 60
    # When a film is to be shown, as public television's pages give it.
    film = Item(url="https://shore.example/", published=iso(-16 * DAY), seen_at=NOW)
    assert film.came_out() is None and film.dated() == "" and not recommend.recent(film, NOW)


def test_the_day_a_source_names_is_the_day_shown():
    # Found at one in the morning in Shanghai, five in the afternoon the day before in UTC.
    found = int(datetime(2026, 12, 23, 17, tzinfo=timezone.utc).timestamp())
    assert Item(url="https://shore.example/", published="2026-12-24", seen_at=found).dated() == "2026-12-24"


def test_one_find_from_before_1970_leaves_the_others_to_be_brought(noon_shelf):
    song, story = out(noon_shelf, "A song for the winter", 69 * 365 * DAY), out(noon_shelf, "The harbour in winter", 3600)
    assert {item.id for item in noon_shelf.ranked()} == {song.id, story.id}


def test_an_article_from_years_ago_stands_behind_a_fresh_one(noon_shelf):
    old, fresh = (out(noon_shelf, title, ago, site=site) for title, ago, site in (
        ("A field guide to moss", 900 * DAY, "moss.example"), ("The harbour in winter", 3600, "harbour.example")))
    first = [noon_shelf.ranked(seed=seed)[0].id for seed in SEEDS]
    assert first.count(fresh.id) >= len(SEEDS) - 1, first
    snap = taste.Reader(noon_shelf.runtime).snapshot(old, feed.shape(old, {}), NOW)
    assert snap["fresh"] == 0


def test_only_what_came_out_lately_is_called_new(noon_shelf):
    finds = {name: out(noon_shelf, f"{name} notes from the coast", ago, site=f"{name}.example")
             for name, ago in (("fresh", 5 * 3600), ("old", 400 * DAY), ("undated", None))}
    why = recommend.Why(noon_shelf.runtime, [], [], NOW, "en")
    chips = {name: why.of(feed.shape(item, {}), item)["why"]["text"] for name, item in finds.items()}
    assert chips == {"fresh": "New", "old": "From old.example", "undated": "From undated.example"}
    for name, item in finds.items():
        noon_shelf.react(item, "seen")
        (event,) = feed.of(noon_shelf.runtime, item.id)
        said = why.told(event[5]["why"], item, feed.shape(item, {}), "Mibo", lambda ident: "")
        assert ("something recent" in said) is (name == "fresh") and item.site in said, (name, said)


def test_the_model_is_told_when_a_find_came_out(noon_shelf):
    old, undated = out(noon_shelf, "A field guide to moss", 3 * DAY), out(noon_shelf, "The harbour in winter", None)
    rows = [(feed.shape(item, {}), item) for item in (old, undated)]
    _, user = recommend.prompt(noon_shelf.runtime, "Mibo", "Kind.", "en", [], rows, NOW)
    assert user.count("published: 3 days ago") == 1 == user.count("published:")
    assert judge.page_rows([old, undated], 80, NOW).count("published: 3 days ago\n") == 1
    assert recommend.published(out(noon_shelf, "The first tide tables", 69 * 366 * DAY), NOW) == "69 years ago"


TOLD = ("FTC sues Roblox for allegedly deceiving parents about child safety",
        "FTC Sues Roblox For Allegedly Misleading Parents About Child Safety")


@pytest.mark.parametrize("first, second", [
    TOLD, ("美收緊晶片管制 分析：衝擊恐擴大波及設備商及美國盟友", "美收緊晶片管制，衝擊恐擴大波及設備商及美國盟友"),
    ("愿与愁", "愿与愁")])
def test_a_story_shown_from_one_source_is_not_brought_from_another(noon_shelf, first, second):
    here, there = noon_shelf.add(first, source="verge"), noon_shelf.add(second, source="slashdot")
    # Before either is shown one of them waits, not both.
    assert len(noon_shelf.ranked()) == 1
    noon_shelf.react(here, "seen")
    assert noon_shelf.ranked() == []
    noon_shelf.react(here, "skip")
    assert there.id not in {item.id for item in noon_shelf.ranked()}


def test_two_songs_of_one_name_by_two_singers_are_two(noon_shelf):
    def song(source: str, singer: str) -> Item:
        item = noon_shelf.add("我不难过", source=source, site=f"{source}.example")
        item.author = singer
        return noon_shelf.library.add(item)
    first, again, other = song("one-chart", "孙燕姿"), song("other-chart", "孙燕姿"), song("new-songs", "李荣浩")
    noon_shelf.react(first, "seen")
    assert noon_shelf.ranked() == [other], again.id


def test_a_story_they_dismissed_in_the_chat_is_not_brought_again(noon_shelf):
    here, _ = (noon_shelf.add(title, source=source) for title, source in zip(TOLD, ("verge", "slashdot")))
    noon_shelf.library.change(here.id, state=DISMISSED)
    assert noon_shelf.ranked() == []


@pytest.mark.parametrize("titles", [
    ("Python 3.16.0 alpha 2 is now available", "Python 3.16.0 alpha 3 is now available"),
    ("Security updates for the week of Monday", "Security updates for the week of Friday")])
def test_the_next_of_a_series_is_another_thing(noon_shelf, titles):
    first, then = (noon_shelf.add(title, source="releases") for title in titles)
    noon_shelf.react(first, "seen")
    assert noon_shelf.ranked() == [then]


def test_a_number_tells_two_stories_apart(noon_shelf):
    first, then = (noon_shelf.add(f"The results of the winter draw number {n}", source=f"paper{n}") for n in (7193, 7194))
    noon_shelf.react(first, "seen")
    assert noon_shelf.ranked() == [then]


def test_a_card_in_the_chat_and_on_the_pet_carries_the_date(noon_shelf):
    old = out(noon_shelf, "A field guide to moss", 900 * DAY)
    said = {feed.shape(old, {})["published"], life.said(old)["card"]["published"]}
    assert said == {iso(900 * DAY)} and "at" not in json.dumps(sorted(life.said(old)["card"]))
