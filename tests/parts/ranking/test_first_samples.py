"""The first run's sample finds (feed.first_round): every picked topic, every chosen platform with a find, video
and text and a couple off the topics are asked about; a near-duplicate of a thing asked gives way to another
subject; FIRST_PER_SOURCE from one site unless too few sites have something, never one site twice running, and
the round stops rather than break that; the same library gives the same round, and an empty one none. What an
answer would teach is the model's own (taste.Belief). What each find is about stands in for the model's labelling
(LABELS)."""
from __future__ import annotations

import math
from itertools import pairwise

import pytest
from harness.finds import Shelf

from mibo.feed import profile, taste
from mibo.feed import reactions as feed

SUMMARY = "A summary long enough to say what the story is about, and then some more of it."
OTHERS = ["Football match recap", "New laptop review", "Stars and galaxies through a telescope", "Stock market falls",
          "A painting exhibition", "A jazz concert tonight", "A new novel by an author", "Election results",
          "A classic film restored", "A cat and a dog"]
# What the model's labelling (feed/labels.py) says each title is about.
LABELS = {"Football match recap": "sports", "New laptop review": "gadgets",
          "Stars and galaxies through a telescope": "space", "Stock market falls": "finance",
          "A painting exhibition": "art", "A jazz concert tonight": "music", "A new novel by an author": "books",
          "Election results": "politics", "A classic film restored": "film", "A cat and a dog": "pets",
          "Braised pork recipe": "food", "A new video game release": "games"}


def first(shelf: Shelf, topics: list[str] = (), chosen: list[str] = ()) -> list[dict]:
    return feed.first_round(shelf.library, shelf.events(), shelf.clock.now, list(topics), list(chosen))


def label(title: str) -> tuple:
    return tuple(key for stem, key in LABELS.items() if title.startswith(stem))


def about(row: dict) -> tuple:
    return label(row["title"])


def test_every_picked_topic_chosen_platform_and_form_is_asked_about_and_some_outside_the_topics(noon_shelf):
    for n in range(3):
        for k, title in enumerate(OTHERS[:8]):
            noon_shelf.add(f"{title} {n}", site=f"site{k}.example", text=SUMMARY, hours_ago=0.5, subjects=label(title))
    # Older than everything else and one of each: nothing but the design asks for them.
    food = noon_shelf.add("Braised pork recipe", site="kitchen.example", text=SUMMARY, hours_ago=40, subjects=["food"])
    game = noon_shelf.add("A new video game release", site="arcade.example", text=SUMMARY, hours_ago=40,
                     subjects=["games"])
    room = noon_shelf.add("今晚的围棋直播", site="www.douyu.com", kind="video", text="直播", hours_ago=40)
    shown = first(noon_shelf, ["food", "games"], ["douyu.com"])
    ids = [row["id"] for row in shown]
    assert len(shown) == feed.FIRST_MAX and {food.id, game.id, room.id} <= set(ids)
    assert sum(1 for row in shown if not {"food", "games"} & set(about(row))) >= feed.FIRST_OUTSIDE
    # The picked topics lead: the round opens on what the person ticked.
    assert set(ids[:2]) == {food.id, game.id}


def test_a_near_duplicate_of_a_thing_asked_gives_way_to_another_subject(noon_shelf):
    for n in range(10):
        noon_shelf.add(f"Braised pork recipe {n}", site=f"kitchen{n}.example", text=SUMMARY, hours_ago=0.5,
                  subjects=["food"])
        noon_shelf.add(OTHERS[n], site=f"other{n}.example", text=SUMMARY, hours_ago=0.5, subjects=label(OTHERS[n]))
    shown = first(noon_shelf)
    assert len(shown) == feed.FIRST_MAX
    assert sum(1 for row in shown if "food" in about(row)) <= 1
    assert len({about(row) for row in shown}) >= feed.FIRST_MAX - 1


@pytest.mark.parametrize("sites, most", [(("kitchen", "pitch", "gadget", "harbour", "garden"), 2),
                                         (("kitchen", "pitch", "gadget"), 4)])
def test_two_from_a_site_at_most_unless_too_few_sites_have_something_and_never_one_site_twice_running(
        noon_shelf, sites, most):
    for n in range(5):
        for site in sites:
            noon_shelf.add(f"A story from the {site} number {n}", site=f"{site}.example", text=SUMMARY)
    shown = [row["site"] for row in first(noon_shelf)]
    # Five sites fill the round two each; three cannot, and then a site gives more.
    assert len(shown) == feed.FIRST_MAX and max(shown.count(s) for s in shown) == most, shown
    assert all(a != b for a, b in pairwise(shown)), shown


def test_the_samples_stop_rather_than_show_one_site_twice_running(noon_shelf):
    for n in range(5):
        noon_shelf.add(f"A story from the kitchen number {n}", site="kitchen.example", text=SUMMARY)
    noon_shelf.add("A story from the pitch", site="pitch.example", text=SUMMARY)
    assert [row["site"] for row in first(noon_shelf)] == ["kitchen.example", "pitch.example", "kitchen.example"]
    noon_shelf.add("A story from the harbour", site="harbour.example", text=SUMMARY)
    sites = [row["site"] for row in first(noon_shelf)]
    assert len(sites) == 5 and not any(a == b for a, b in pairwise(sites))


def test_the_same_library_gives_the_same_samples_and_an_empty_one_none(noon_shelf):
    assert first(noon_shelf, ["food"]) == []
    for n in range(4):
        for k, title in enumerate(OTHERS):
            noon_shelf.add(f"{title} {n}", site=f"site{k}.example", text=SUMMARY, hours_ago=n + k / 10,
                      subjects=label(title))
    assert [row["id"] for row in first(noon_shelf, ["food"])] == [row["id"] for row in first(noon_shelf, ["food"])]


def test_what_the_person_already_answered_is_asked_about_less_on_a_second_run(noon_shelf):
    made = [noon_shelf.add(f"Braised pork recipe {n}", site=f"kitchen{n}.example", text=SUMMARY, hours_ago=0.5,
                      subjects=["food"]) for n in range(10)]
    for n in range(10):
        noon_shelf.add(OTHERS[n], site=f"other{n}.example", text=SUMMARY, hours_ago=0.6, subjects=label(OTHERS[n]))
    # Fresher, so the first run opens on one.
    assert "food" in about(first(noon_shelf)[0])
    for item in made[:6]:
        noon_shelf.react(item, "seen", surface="first")
        noon_shelf.react(item, "like", surface="first")
    noon_shelf.learn()
    assert not any("food" in about(row) for row in first(noon_shelf)[:feed.FIRST_MAX - 1])


def test_a_hidden_source_and_a_topic_said_no_to_are_never_asked_about(noon_shelf):
    wire = [noon_shelf.add(f"A painting exhibition {n}", site=f"wire{n}.example", text=SUMMARY, source="art-wire",
                      subjects=["art"]) for n in range(3)]
    noon_shelf.react(wire[0], "seen")
    noon_shelf.react(wire[0], "hide_source")
    profile.edit(noon_shelf.runtime, {"rules": [{"kind": "topic", "topic": "football"}]})
    for n in range(4):
        noon_shelf.add(f"Football match recap {n}", site=f"pitch{n}.example", text=SUMMARY, hours_ago=0.1,
                  subjects=["sports"])
    noon_shelf.add("Braised pork recipe", site="kitchen.example", text=SUMMARY, subjects=["food"])
    assert [row["title"] for row in first(noon_shelf)] == ["Braised pork recipe"]


def test_an_answer_counted_ahead_adds_its_fisher_weight_to_each_feature_it_has():
    belief = taste.Belief({"m": {"a": 1.0}, "q": {"a": 4.0}}, lambda k: (0.0, 2.0))
    x = {"a": 1.0, "b": 0.5}
    p, var = belief.chance(x)
    assert p == pytest.approx(1 / (1 + math.exp(-1))) and var == pytest.approx(1 / 4 + 0.25 / 2)
    c = p * taste.LIKE[1] + (1 - p) * taste.SKIP[1]
    assert belief.gain(x) == pytest.approx(0.5 * math.log1p(c * p * (1 - p) * var))
    before = belief.gain({"b": 1.0}), belief.gain({"c": 1.0})
    belief.asked(x)
    assert belief.q == pytest.approx({"a": 4 + c * p * (1 - p), "b": 2 + c * p * (1 - p) * 0.25})
    # The mean holds (no answer is known yet); what shares a feature with the thing asked teaches less.
    assert belief.chance(x)[0] == p
    assert belief.gain({"b": 1.0}) < before[0] and belief.gain({"c": 1.0}) == before[1]
