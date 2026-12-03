"""Finds kept for the person (foryou.py): a find is kept only with a fact that is true of this person, the fact
is looked up again at every read and takes the find with it when it is gone, at most KEEP_MAX wait and no two
share a source or a topic, the store holds none of their words, and the switch is settled once."""
from __future__ import annotations

import json

import pytest
from harness.clock import Clock
from harness.finds import Shelf

from mibo import chatlog, foryou, person, profile, situation, today, welcome
from mibo.library import BROWSED, Item
from mibo.panels import feed

NOW = 1_800_000_000
CHAT = "private:browser:main"
# Words that make food the one subject a find's own words carry.
FOOD = "Cooking the dish at home: the recipe, the kitchen tools, the chef's notes on cooking it."
PORK = "Braised pork: a recipe for the slow cooker"
BREAD = "Sourdough bread: a home recipe"


@pytest.fixture
def shelf(tmp_path, monkeypatch):
    return Shelf(tmp_path / "runtime", Clock(monkeypatch, NOW), monkeypatch)


def kept(shelf: Shelf, lang: str = "en") -> dict[str, dict]:
    """A round, then what waits for the person, by title."""
    foryou.keep(shelf.runtime, shelf.clock.now, lang)
    return waiting(shelf, lang)


def waiting(shelf: Shelf, lang: str = "en") -> dict[str, dict]:
    return {row["item"].title: row for row in foryou.waiting(shelf.runtime, shelf.clock.now, lang)[0]}


def said(shelf: Shelf, *lines: str, theirs: bool = True, seq: int = 1) -> None:
    """Lines in the person's chat with the character an hour ago: theirs, or the character's own."""
    rows = [{"seq": seq + n, "t": shelf.clock.now - 3600 + n, "user_id": "browser:main" if theirs else "",
             "name": "Kim" if theirs else "Mibo", "text": text, "self": not theirs} for n, text in enumerate(lines)]
    assert chatlog.ChatLog(shelf.runtime).take(CHAT, rows) == len(rows)


def memory(shelf: Shelf) -> person.Person:
    return person.Person(shelf.runtime / person.FILE)


def test_a_ticked_topic_the_characters_own_liking_or_a_hot_list_keep_nothing(shelf):
    feed.keep_topics(shelf.runtime, ["food"])
    hot = shelf.add(PORK, site="kitchen.example", text=FOOD, source="juejin-hot", love=3)
    shelf.library.change(hot.id, why="This one made me hungry.", fits=True)
    shelf.add("Harbour notes", site="harbour.example", text="Boats came and went.")
    assert kept(shelf) == {}
    # The same hot-list find once something the person said bears it out.
    profile.like(shelf.runtime, "food", shelf.clock.now)
    row = kept(shelf)[PORK]
    assert (row["fact"]["k"], row["anchor"]) == ("like", "food")


def test_a_like_for_one_thing_keeps_the_find_that_says_it_not_every_find_on_its_subject(shelf):
    shelf.add(PORK, site="kitchen.example", text=FOOD)
    shelf.add("Pour-over coffee for beginners", site="brew.example", text="Water temperature and grind size.")
    profile.like(shelf.runtime, "coffee", shelf.clock.now)
    found = kept(shelf)
    assert {title: (row["fact"]["k"], row["anchor"]) for title, row in found.items()} == {
        "Pour-over coffee for beginners": ("like", "coffee")}


def test_a_walk_they_typed_the_words_for_keeps_what_it_found(shelf):
    typed = shelf.add("Feeding a starter through the winter", site="bakery.example")
    worded = shelf.add("Lanterns of the old harbour", site="harbour.example")
    today.wondered(shelf.runtime, "sourdough starter", [typed.id], shelf.clock.now, asked=True, typed=True)
    # A wish the reply model put into words is not the person's typing.
    today.wondered(shelf.runtime, "harbour lanterns", [worded.id], shelf.clock.now, asked=True)
    found = kept(shelf)
    assert list(found) == [typed.title]
    assert (found[typed.title]["fact"]["k"], found[typed.title]["anchor"]) == ("wonder", "sourdough starter")


def test_a_word_of_the_title_in_a_line_of_theirs_keeps_a_find(shelf):
    situation.set_value(shelf.runtime, "readable", ["en", "zh"])
    shelf.add("Mechanical keyboard switches compared", site="keys.example")
    shelf.add("黑神话悟空二周目心得", site="jianpan.example")
    shelf.add("Obsidian 入门指南", site="notes.example")
    shelf.add("Lanterns of the old harbour", site="harbour.example")
    # A word of Latin letters is theirs too where Chinese is written around it with no space.
    said(shelf, "I finally bought a mechanical keyboard yesterday", "最近在玩黑神话", "我在用Obsidian记课堂内容")
    # What the character said is not theirs.
    said(shelf, "The lanterns of the harbour are lovely this time of year.", theirs=False, seq=4)
    found = kept(shelf)
    assert {title: (row["fact"]["k"], row["anchor"]) for title, row in found.items()} == {
        "Mechanical keyboard switches compared": ("mentioned", "Mechanical"),
        "黑神话悟空二周目心得": ("mentioned", "黑神话"), "Obsidian 入门指南": ("mentioned", "Obsidian")}
    assert found["黑神话悟空二周目心得"]["fact"]["ref"] == f"chat:{CHAT}:2"


def test_a_word_in_most_of_their_lines_is_no_reason(shelf):
    shelf.add("Project management basics", site="work.example")
    said(shelf, *(f"the project needs step {n} done" for n in range(10)))
    assert kept(shelf) == {}


def test_a_line_about_their_health_is_no_reason(shelf):
    shelf.add("Insomnia remedies that work", site="sleep.example")
    said(shelf, "my insomnia remedies are not helping this week")
    assert kept(shelf) == {}


def test_what_is_remembered_of_them_keeps_a_find_on_its_subject(shelf):
    shelf.add(PORK, site="kitchen.example", text=FOOD)
    store = memory(shelf)
    store.put_fact("health", "", "Allergic to peanuts in any dish or recipe", shelf.clock.now, src="page")
    store.put_fact("dislike", "", "Dislikes cooking shows", shelf.clock.now, src="page")
    store.save()
    assert kept(shelf) == {}
    fact, _ = store.put_fact("like", "", "Enjoys cooking at home", shelf.clock.now, src="page")
    store.save()
    row = kept(shelf)[PORK]
    assert (row["fact"]["k"], row["fact"]["ref"], row["anchor"]) == ("memory", f"fact:{fact['id']}", "Food")
    assert kept(shelf, "zh")[PORK]["anchor"] == "美食"
    # Memory turned off: what is kept of them is read by nothing.
    store.data["use"]["on"] = False
    store.save()
    assert waiting(shelf) == {}


def test_an_earlier_find_they_liked_keeps_one_on_its_subject_and_a_bare_open_does_not(shelf):
    earlier = shelf.add(BREAD, site="bakery.example", text=FOOD, hours_ago=30)
    shelf.react(earlier, "seen")
    shelf.react(earlier, "open")
    shelf.add(PORK, site="kitchen.example", text=FOOD)
    assert kept(shelf) == {}
    shelf.react(earlier, "like")
    row = kept(shelf)[PORK]
    assert (row["fact"]["k"], row["fact"]["ref"], row["anchor"]) == ("took", f"item:{earlier.id}", BREAD)
    shelf.react(earlier, "unlike")
    assert waiting(shelf) == {}


def test_a_page_they_read_in_the_apps_browser_keeps_a_find_on_its_subject_while_that_is_shared(shelf):
    page = shelf.library.add(Item(url="https://bakery.example/starter", site="bakery.example", title=BREAD,
                                  description=FOOD, seen_at=NOW - 7200, via=BROWSED))
    shelf.add(PORK, site="kitchen.example", text=FOOD)
    row = kept(shelf)[PORK]
    assert (row["fact"]["k"], row["fact"]["ref"], row["anchor"]) == ("read", f"item:{page.id}", BREAD)
    welcome.save_app_settings(shelf.runtime / "desktop", browsing_shared=False)
    assert waiting(shelf) == {}


def test_a_fact_that_is_gone_takes_the_find_with_it_and_it_is_not_kept_again(shelf):
    shelf.add(PORK, site="kitchen.example", text=FOOD)
    shelf.add("Mechanical keyboard switches compared", site="keys.example")
    profile.like(shelf.runtime, "food", shelf.clock.now)
    said(shelf, "I finally bought a mechanical keyboard yesterday")
    assert len(kept(shelf)) == 2
    profile.edit(shelf.runtime, {"likes": []})
    assert list(waiting(shelf)) == ["Mechanical keyboard switches compared"]
    assert chatlog.ChatLog(shelf.runtime).forget(CHAT, lambda row: True) == 1
    assert waiting(shelf) == {}
    # Said again, the like does not bring back a find that was taken out.
    profile.like(shelf.runtime, "food", shelf.clock.now)
    assert kept(shelf) == {}


def test_at_most_a_few_wait_and_no_two_share_a_source_or_a_topic(shelf):
    words = ("zarnak", "quillon", "brimtide", "velloret", "ospindle", "tarkwell", "mirrowen", "calbeck")
    for n, word in enumerate(words):
        shelf.add(f"The {word} explained", site=f"site{n}.example")
    shelf.add("A zarnak in the wild", site="site0.example")
    shelf.add(PORK, site="kitchen.example", text=FOOD)
    shelf.add(BREAD, site="bakery.example", text=FOOD)
    profile.like(shelf.runtime, "food", shelf.clock.now)
    said(shelf, *(f"someone showed me a {word} this week" for word in words))
    rows = list(kept(shelf).values())
    assert len(rows) == foryou.KEEP_MAX
    assert len({row["item"].site for row in rows}) == len(rows)
    assert sum(row["fact"]["k"] == "like" for row in rows) <= 1, "one find on food at a time"


def test_the_store_holds_none_of_their_words_and_a_find_leaves_once_shown(shelf):
    pork = shelf.add(PORK, site="kitchen.example", text=FOOD)
    shelf.add("Mechanical keyboard switches compared", site="keys.example")
    profile.like(shelf.runtime, "food", shelf.clock.now, words="I love braised dishes")
    said(shelf, "I finally bought a mechanical keyboard yesterday")
    assert len(kept(shelf)) == 2
    stored = (shelf.runtime / foryou.FILE).read_text(encoding="utf-8").casefold()
    for words in ("food", "braised", "keyboard", "mechanical", "bought"):
        assert words not in stored
    assert set(json.loads(stored)) == {"looked", "items", "dropped"}
    # Kept since they last looked: both; after a look none is new, and both still wait.
    assert foryou.waiting(shelf.runtime, shelf.clock.now, "en")[1] == 2
    foryou.looked(shelf.runtime, shelf.clock.move(60))
    rows, new = foryou.waiting(shelf.runtime, shelf.clock.now, "en")
    assert (len(rows), new) == (2, 0)
    shelf.react(pork, "seen", surface="kept")
    assert list(waiting(shelf)) == ["Mechanical keyboard switches compared"]


def test_the_switch_is_settled_once_on_where_finds_came_before_off_on_a_new_install(tmp_path):
    fresh, used = tmp_path / "fresh", tmp_path / "used"
    welcome.settle_keeping(fresh)
    assert not foryou.on(fresh)
    welcome.save_app_settings(used, toured=True)
    welcome.settle_keeping(used)
    assert foryou.on(used)
    # Set once: the first run ending, or the person's own choice, is not undone at the next start.
    welcome.save_app_settings(fresh, toured=True)
    welcome.save_app_settings(used, keep_finds=False)
    for desktop in (fresh, used):
        welcome.settle_keeping(desktop)
        assert not foryou.on(desktop)
