"""The reason chip under every card's site: each thing brought carries one, and it says only what is true:
a picked topic when the thing is about it, a site when the person keeps opening things from it, else that
the find is new or where it is from. Its key is what a tap on the chip leans more or less of."""
from __future__ import annotations

from datetime import datetime, timezone

from harness.finds import NOW, Shelf

from mibo.feed import reactions as feed
from mibo.feed import recommend


def chips(shelf: Shelf, topics: list[str]) -> dict[str, dict]:
    """The chip each thing the feed brings would carry now, by title."""
    why = recommend.Why(shelf.runtime, topics, shelf.events(), shelf.clock.now, "en")
    return {item.title: why.of(shaped, item)["why"]
            for shaped, item in feed.ranked(shelf.library, shelf.events(), shelf.clock.now, topics, seed=1)}


def test_every_thing_brought_carries_a_reason(noon_shelf):
    for n in range(3):
        noon_shelf.add(f"Braised pork recipe {n}", site="kitchen.example", text="Slow cooking at home.")
        noon_shelf.add(f"Harbour notes {n}", site="harbour.example", text="Boats came and went.", hours_ago=80)
        noon_shelf.add(f"A short clip {n}", site="clips.example", kind="video", length=90, hours_ago=5)
    for topics in ([], ["food"], ["boats"]):
        shown = chips(noon_shelf, topics)
        assert len(shown) == 9 and all(chip["text"] for chip in shown.values()), shown


def test_a_picked_topic_is_named_only_when_the_thing_is_about_it(noon_shelf):
    # Filed as the model's labelling files them (feed/labels.py).
    noon_shelf.add("Braised pork: a recipe for the slow cooker", site="kitchen.example",
              text="Cooking the dish at home: the recipe, the kitchen tools, the chef's notes on cooking it.",
              subjects=["food"])
    noon_shelf.add("An evening with old friends", site="letters.example",
              text="We talked for hours after the restaurant closed, about school and the years since.",
              subjects=["relationships"])
    shown = chips(noon_shelf, ["food"])
    assert shown["Braised pork: a recipe for the slow cooker"]["key"] == "topic:food"
    assert shown["An evening with old friends"]["key"] != "topic:food", shown
    assert shown["An evening with old friends"]["text"]


def test_a_site_they_keep_opening_becomes_the_reason(noon_shelf):
    for n in range(recommend.OFTEN):
        item = noon_shelf.add(f"Harbour notes {n}", site="harbour.example", text="Boats came and went.")
        noon_shelf.react(item, "seen")
        noon_shelf.react(item, "open")
        noon_shelf.react(item, "play", play_s=200)
    noon_shelf.learn()
    noon_shelf.add("Harbour notes, the winter", site="harbour.example", text="Boats came and went.")
    chip = chips(noon_shelf, [])["Harbour notes, the winter"]
    assert chip["key"] == "origin:site:harbour.example" and "harbour.example" in chip["text"], chip


def test_with_nothing_to_go_on_a_find_says_it_is_new_or_where_it_is_from(noon_shelf):
    fresh = noon_shelf.add("Harbour notes", site="harbour.example", text="Boats came and went.", hours_ago=2)
    fresh.published = datetime.fromtimestamp(NOW - 3 * 3600, timezone.utc).isoformat()
    noon_shelf.library.add(fresh)
    noon_shelf.add("Letters from the coast", site="letters.example", text="Boats came and went.", hours_ago=80)
    shown = chips(noon_shelf, [])
    assert shown["Harbour notes"]["key"] == ""
    assert shown["Letters from the coast"]["key"] == "origin:site:letters.example"
    assert "letters.example" in shown["Letters from the coast"]["text"]
