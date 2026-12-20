"""Finds kept for the person (feed/foryou.py): a find is kept only with a fact that is true of this person, the fact
is looked up again at every read and takes the find with it when it is gone, at most KEEP_MAX wait and no two
share a source or a topic, the store holds none of their words, and the switch is settled once. Which entry on
record a find is about is the model's reading; a stand-in answers for it here (harness.reader), and what is
checked is what the app does with the answer."""
from __future__ import annotations

import asyncio
import json

import pytest
from harness.finds import NOW, Shelf
from harness.reader import MODEL, FindReader

from mibo.app import welcome
from mibo.feed import foryou, profile, today
from mibo.recall import chatlog, person
from mibo.store import situation
from mibo.store.library import BROWSED, Item

CHAT = "private:browser:main"
FOOD = "Cooking the dish at home: the recipe, the kitchen tools, the chef's notes on cooking it."
PORK = "Braised pork: a recipe for the slow cooker"
BREAD = "Sourdough bread: a home recipe"
KEYS = "Mechanical keyboard switches compared"


@pytest.fixture
def reader(monkeypatch):
    return FindReader(monkeypatch)


@pytest.fixture
def shelf(reader, noon_shelf):
    return noon_shelf


def kept(shelf: Shelf, lang: str = "en", values: dict = MODEL) -> dict[str, dict]:
    """A round as the app runs one (foryou.look), then what waits for the person, by title."""
    asyncio.run(foryou.look(shelf.runtime, shelf.runtime.parent, values, shelf.clock.now, lang))
    return waiting(shelf, lang)


def waiting(shelf: Shelf, lang: str = "en") -> dict[str, dict]:
    return {row["item"].title: row for row in foryou.waiting(shelf.runtime, shelf.clock.now, lang)}


def said(shelf: Shelf, *lines: str, theirs: bool = True, seq: int = 1, read: bool = True) -> None:
    """Lines in the person's chat with the character an hour ago: theirs, or the character's own; `read`: the fold
    has read them since."""
    rows = [{"seq": seq + n, "t": shelf.clock.now - 3600 + n, "user_id": "browser:main" if theirs else "",
             "name": "Kim" if theirs else "Mibo", "text": text, "self": not theirs} for n, text in enumerate(lines)]
    assert chatlog.ChatLog(shelf.runtime).take(CHAT, rows) == len(rows)
    if read:
        store = memory(shelf)
        upto = store.data["fold"].setdefault("upto", {})
        upto[CHAT] = max(int(upto.get(CHAT) or 0), seq + len(lines) - 1)
        store.save()


def memory(shelf: Shelf) -> person.Person:
    return person.Person(shelf.runtime / person.FILE)


def pairs(found: dict) -> dict:
    return {title: (row["fact"]["k"], row["anchor"]) for title, row in found.items()}


def test_a_ticked_topic_the_characters_own_liking_or_a_hot_list_keep_nothing(shelf, reader):
    from mibo.feed import reactions as feed
    feed.keep_topics(shelf.runtime, ["food"])
    hot = shelf.add(PORK, site="kitchen.example", text=FOOD, source="juejin-hot", love=3, subjects=["food"])
    shelf.library.change(hot.id, why="This one made me hungry.", fits=True)
    shelf.add("Harbour notes", site="harbour.example", text="Boats came and went.")
    reader.reads = {PORK: "food"}
    assert kept(shelf) == {}
    # Nothing on record of the person: no call is made.
    assert reader.asked == []
    # The same hot-list find once something the person said bears it out.
    profile.like(shelf.runtime, "food", shelf.clock.now)
    row = kept(shelf)[PORK]
    assert (row["fact"]["k"], row["anchor"]) == ("like", "food")


def test_a_find_a_walk_kept_on_their_typed_words_leaves_the_list_and_nothing_is_kept_on_those_words(shelf):
    typed = shelf.add("Feeding a starter through the winter", site="bakery.example")
    # What a walk left on disk: its record of the typed words and a find kept on them.
    (shelf.runtime / today.LOOKUP_FILE).parent.mkdir(parents=True, exist_ok=True)
    (shelf.runtime / today.LOOKUP_FILE).write_text(json.dumps({"queue": [], "done": [
        {"w": "sourdough starter", "at": shelf.clock.now, "kept": 1, "ids": [typed.id], "asked": True, "typed": True}]}),
        encoding="utf-8")
    (shelf.runtime / foryou.FILE).write_text(json.dumps({"looked": 0, "items": [
        {"id": typed.id, "kept_at": shelf.clock.now, "fact": {"k": "wonder", "ref": f"wonder:{shelf.clock.now}",
                                                               "at": shelf.clock.now}}], "dropped": {}, "read": {}}),
        encoding="utf-8")
    assert waiting(shelf) == {} and kept(shelf) == {}
    assert typed.id in json.loads((shelf.runtime / foryou.FILE).read_text(encoding="utf-8"))["dropped"]
    assert shelf.library.get(typed.id) is not None, "the find itself stays in the library"


def test_a_line_of_theirs_the_model_reads_a_find_as_about_keeps_it_on_the_words_of_that_line(shelf, reader):
    situation.set_value(shelf.runtime, "readable", ["en", "zh"])
    shelf.add(KEYS, site="keys.example")
    shelf.add("黑神话悟空二周目心得", site="jianpan.example")
    shelf.add("Obsidian 入门指南", site="notes.example")
    shelf.add("Lanterns of the old harbour", site="harbour.example")
    said(shelf, "I finally bought a mechanical keyboard yesterday", "最近在玩黑神话", "我在用Obsidian记课堂内容")
    # What the character said is not theirs, and is not on record to be read against.
    said(shelf, "The lanterns of the harbour are lovely this time of year.", theirs=False, seq=4)
    reader.reads = {KEYS: "mechanical keyboard", "黑神话悟空二周目心得": "黑神话", "Obsidian 入门指南": "obsidian",
                   "Lanterns of the old harbour": "lanterns of the harbour"}
    found = kept(shelf)
    assert pairs(found) == {KEYS: ("mentioned", "mechanical keyboard"), "黑神话悟空二周目心得": ("mentioned", "黑神话"),
                            "Obsidian 入门指南": ("mentioned", "Obsidian")}
    assert found["黑神话悟空二周目心得"]["fact"]["ref"] == f"chat:{CHAT}:2"


def test_an_answer_whose_words_are_not_the_entrys_own_keeps_nothing_and_a_find_read_once_is_not_asked_again(
        shelf, reader):
    shelf.add(KEYS, site="keys.example")
    said(shelf, "I finally bought a mechanical keyboard yesterday")
    reader.reads = {KEYS: ("C1", "gaming keyboard")}
    assert kept(shelf) == {}
    reader.reads = {KEYS: "mechanical keyboard"}
    assert kept(shelf) == {}
    assert reader.asked == [[KEYS]]


def test_a_line_a_health_detail_was_kept_from_is_no_reason(shelf, reader):
    sleep = "Insomnia remedies that work"
    shelf.add(sleep, site="sleep.example")
    shelf.add(KEYS, site="keys.example")
    said(shelf, "I finally bought a mechanical keyboard yesterday", "my insomnia remedies are not helping this week")
    # The fold filed the second line as their health: the model's kind, no word of it read.
    store = memory(shelf)
    store.put_fact("health", "sleep", "Insomnia remedies are not helping", shelf.clock.now - 3000, conv=CHAT, refs=[2])
    store.save()
    reader.reads = {sleep: "insomnia remedies", KEYS: "mechanical keyboard"}
    assert pairs(kept(shelf)) == {KEYS: ("mentioned", "mechanical keyboard")}


def test_a_line_the_fold_has_not_read_is_no_reason(shelf, reader):
    # What of it is their health is the fold's to say, and it has not said yet.
    shelf.add("Insomnia remedies that work", site="sleep.example")
    said(shelf, "my insomnia remedies are not helping this week", read=False)
    reader.reads = {"Insomnia remedies that work": "insomnia remedies"}
    assert kept(shelf) == {}
    assert reader.asked == []


def test_no_line_is_a_reason_while_their_health_details_are_not_kept(shelf, reader):
    # The fold keeps no health detail then, so none tells which line was about their health.
    shelf.add(KEYS, site="keys.example")
    said(shelf, "I finally bought a mechanical keyboard yesterday")
    store = memory(shelf)
    store.data["use"]["health"] = False
    store.save()
    reader.reads = {KEYS: "mechanical keyboard"}
    assert kept(shelf) == {}
    assert reader.asked == []


def test_lines_passed_over_unread_or_read_while_health_was_off_are_no_reason(shelf, reader):
    shelf.add(KEYS, site="keys.example")
    said(shelf, "I finally bought a mechanical keyboard yesterday")
    # Marked when memory or health details were turned on again (memory.Memory._person_settings).
    store = memory(shelf)
    store.data["fold"]["passed"] = {CHAT: 1}
    store.save()
    reader.reads = {KEYS: "mechanical keyboard"}
    assert kept(shelf) == {}


def test_a_line_that_says_a_kept_health_detail_again_or_a_health_plan_was_kept_from_is_no_reason(shelf, reader):
    sleep, clinic = "Insomnia remedies that work", "Sleep clinics compared"
    for title, site in ((sleep, "sleep.example"), (clinic, "clinic.example"), (KEYS, "keys.example")):
        shelf.add(title, site=site)
    said(shelf, "I finally bought a mechanical keyboard yesterday", "ugh, my insomnia keeps coming back",
         "seeing the sleep clinic next friday")
    store = memory(shelf)
    # Kept from a chat long gone; and a plan the fold filed as their health from the third line, in other words.
    store.put_fact("health", "sleep", "Insomnia keeps coming back", NOW - 40 * 86400, conv="private:browser:old",
                   refs=[7])
    store.put_plan("Appointment with Dr. Lee", "2027-01-22", NOW - 3000, conv=CHAT, refs=[3], kind="health")
    store.save()
    reader.reads = {sleep: "insomnia", clinic: "sleep clinic", KEYS: "mechanical keyboard"}
    assert pairs(kept(shelf)) == {KEYS: ("mentioned", "mechanical keyboard")}


def test_a_line_whose_health_detail_is_gone_or_one_forgotten_since_is_no_reason(shelf, reader):
    sleep, desk = "Insomnia remedies that work", "Standing desks compared"
    for title, site in ((sleep, "sleep.example"), (desk, "desk.example"), (KEYS, "keys.example")):
        shelf.add(title, site=site)
    said(shelf, "I finally bought a mechanical keyboard yesterday", "ugh, my insomnia keeps coming back",
         "the standing desk arrived today")
    store = memory(shelf)
    # The model read a health detail from the second line, refused or forgotten since with the chat left as it is:
    # the line's number stays. The third was forgotten by its words after it was said: a fold reads no such line.
    store.health_said([(CHAT, 2)])
    store.tomb("the standing desk arrived today", shelf.clock.now)
    store.save()
    reader.reads = {sleep: "insomnia", desk: "standing desk", KEYS: "mechanical keyboard"}
    assert pairs(kept(shelf)) == {KEYS: ("mentioned", "mechanical keyboard")}


def test_what_is_remembered_of_them_keeps_a_find_on_the_words_remembered(shelf, reader):
    shelf.add(PORK, site="kitchen.example", text=FOOD)
    store = memory(shelf)
    store.put_fact("health", "", "Allergic to peanuts in any dish or recipe", shelf.clock.now, src="page")
    store.put_fact("dislike", "", "Dislikes cooking shows", shelf.clock.now, src="page")
    store.save()
    reader.reads = {PORK: "cooking"}
    assert kept(shelf) == {}
    fact, _ = store.put_fact("like", "", "Enjoys cooking at home", shelf.clock.now, src="page")
    store.save()
    reader.reads = {PORK: "cooking at home"}
    row = kept(shelf)[PORK]
    assert (row["fact"]["k"], row["fact"]["ref"], row["anchor"]) == ("memory", f"fact:{fact['id']}", "cooking at home")
    # Memory turned off: what is kept of them is read by nothing.
    store.data["use"]["on"] = False
    store.save()
    assert waiting(shelf) == {}


def test_an_earlier_find_they_liked_keeps_one_on_its_subject_and_a_bare_open_does_not(shelf):
    earlier = shelf.add(BREAD, site="bakery.example", text=FOOD, hours_ago=30, subjects=["food"])
    shelf.react(earlier, "seen")
    shelf.react(earlier, "open")
    shelf.add(PORK, site="kitchen.example", text=FOOD, subjects=["food"])
    assert kept(shelf) == {}
    shelf.react(earlier, "like")
    row = kept(shelf)[PORK]
    assert (row["fact"]["k"], row["fact"]["ref"], row["anchor"]) == ("took", f"item:{earlier.id}", BREAD)
    shelf.react(earlier, "unlike")
    assert waiting(shelf) == {}


def test_a_page_they_read_in_the_apps_browser_keeps_a_find_on_its_subject_while_that_is_shared(shelf):
    page = shelf.library.add(Item(url="https://bakery.example/starter", site="bakery.example", title=BREAD,
                                  description=FOOD, seen_at=NOW - 7200, via=BROWSED, subjects=["food"],
                                  labelled=True))
    shelf.add(PORK, site="kitchen.example", text=FOOD, subjects=["food"])
    row = kept(shelf)[PORK]
    assert (row["fact"]["k"], row["fact"]["ref"], row["anchor"]) == ("read", f"item:{page.id}", BREAD)
    welcome.save_app_settings(shelf.runtime / "desktop", browsing_shared=False)
    assert waiting(shelf) == {}


def test_without_a_model_or_when_its_call_fails_finds_are_kept_on_the_other_facts_and_read_next_time(
        shelf, reader):
    earlier = shelf.add(BREAD, site="bakery.example", text=FOOD, hours_ago=30, subjects=["food"])
    shelf.react(earlier, "seen")
    shelf.react(earlier, "like")
    shelf.add(PORK, site="kitchen.example", text=FOOD, subjects=["food"])
    shelf.add(KEYS, site="keys.example")
    said(shelf, "I finally bought a mechanical keyboard yesterday")
    reader.reads = {KEYS: "mechanical keyboard"}
    assert list(kept(shelf, values={})) == [PORK]
    assert reader.asked == []
    reader.fails = True
    assert list(kept(shelf)) == [PORK]
    reader.fails = False
    assert pairs(kept(shelf)) == {PORK: ("took", BREAD), KEYS: ("mentioned", "mechanical keyboard")}
    assert reader.asked == [[KEYS]]


def test_a_fact_that_is_gone_takes_the_find_with_it_and_it_is_not_kept_again(shelf, reader):
    shelf.add(PORK, site="kitchen.example", text=FOOD)
    shelf.add(KEYS, site="keys.example")
    profile.like(shelf.runtime, "food", shelf.clock.now)
    said(shelf, "I finally bought a mechanical keyboard yesterday")
    reader.reads = {PORK: "food", KEYS: "mechanical keyboard"}
    assert len(kept(shelf)) == 2
    profile.edit(shelf.runtime, {"likes": []})
    assert list(waiting(shelf)) == [KEYS]
    assert chatlog.ChatLog(shelf.runtime).forget(CHAT, lambda row: True) == 1
    assert waiting(shelf) == {}
    # Said again, the like does not bring back a find that was taken out.
    profile.like(shelf.runtime, "food", shelf.clock.now)
    assert kept(shelf) == {}


def test_at_most_a_few_wait_and_no_two_share_a_source_or_a_topic(shelf, reader):
    words = ("zarnak", "quillon", "brimtide", "velloret", "ospindle", "tarkwell", "mirrowen", "calbeck")
    for n, word in enumerate(words):
        shelf.add(f"The {word} explained", site=f"site{n}.example")
    shelf.add("A zarnak in the wild", site="site0.example")
    shelf.add(PORK, site="kitchen.example", text=FOOD, subjects=["food"])
    shelf.add(BREAD, site="bakery.example", text=FOOD, subjects=["food"])
    profile.like(shelf.runtime, "food", shelf.clock.now)
    said(shelf, *(f"someone showed me a {word} this week" for word in words))
    reader.reads = {f"The {word} explained": word for word in words} | {
        "A zarnak in the wild": "zarnak", PORK: "food", BREAD: "food"}
    rows = list(kept(shelf).values())
    assert len(rows) == foryou.KEEP_MAX
    assert len({row["item"].site for row in rows}) == len(rows)
    assert sum(row["item"].title in (PORK, BREAD) for row in rows) <= 1, "one find on food at a time"


def test_the_store_holds_none_of_their_words_and_a_find_leaves_once_shown(shelf, reader):
    pork = shelf.add(PORK, site="kitchen.example", text=FOOD)
    shelf.add(KEYS, site="keys.example")
    profile.like(shelf.runtime, "food", shelf.clock.now, words="I love braised dishes")
    said(shelf, "I finally bought a mechanical keyboard yesterday")
    reader.reads = {PORK: "food", KEYS: "mechanical keyboard"}
    assert len(kept(shelf)) == 2
    stored = (shelf.runtime / foryou.FILE).read_text(encoding="utf-8").casefold()
    for words in ("food", "braised", "keyboard", "mechanical", "bought"):
        assert words not in stored
    assert set(json.loads(stored)) == {"looked", "items", "dropped", "read"}
    shelf.react(pork, "seen", surface="kept")
    assert list(waiting(shelf)) == [KEYS]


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
