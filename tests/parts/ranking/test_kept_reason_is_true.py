"""The sentence under a find kept for the person: the catalog's says the one fact it was kept on, in their
language, and the character's own is used only where it carries that fact's word, names nothing else on record
of them and speaks of no day; any other answer, and a home with no model, leaves the catalog's. The call is made
once when they look (a find asked for, the pet's mark pressed) and counted as "say". Which entry on record a find
is about is the model's reading, which a stand-in gives here (harness.reader)."""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path

import pytest
from harness.app import App, quiet_start
from harness.clock import Clock
from harness.finds import Shelf
from harness.model import text
from harness.reader import MODEL, Reader

from mibo import chatlog, foryou, person, profile, recommend, today
from mibo.library import BROWSED, Item, Library
from mibo.panels import feed
from mibo.panels.feedpage import Feed

NOW = 1_800_000_000
CHAT = "private:browser:main"
FOOD = "Cooking the dish at home: the recipe, the kitchen tools, the chef's notes on cooking it."
PORK = "Braised pork: a recipe for the slow cooker"
BREAD = "Sourdough bread: a home recipe"
KEYS = "Mechanical keyboard switches compared"
STARTER = "Feeding a starter through the winter"
ZARNAK = "The zarnak explained"


def said(shelf: Shelf, *lines: str) -> None:
    """Lines of the person's in their chat with the character, an hour ago, which the fold has read since."""
    rows = [{"seq": n, "t": shelf.clock.now - 3600 + n, "user_id": "browser:main", "name": "Kim", "text": line,
             "self": False} for n, line in enumerate(lines, 1)]
    assert chatlog.ChatLog(shelf.runtime).take(CHAT, rows) == len(rows)
    store = person.Person(shelf.runtime / person.FILE)
    store.data["fold"].setdefault("upto", {})[CHAT] = len(lines)
    store.save()


def wonder(shelf: Shelf, reader: Reader) -> None:
    item = shelf.add(STARTER, site="bakery.example")
    today.wondered(shelf.runtime, "sourdough starter", [item.id], shelf.clock.now, asked=True, typed=True)


def mentioned(shelf: Shelf, reader: Reader) -> None:
    shelf.add(KEYS, site="keys.example")
    said(shelf, "I finally bought a mechanical keyboard yesterday")
    reader.reads[KEYS] = "mechanical keyboard"


def like(shelf: Shelf, reader: Reader) -> None:
    shelf.add(PORK, site="kitchen.example", text=FOOD, subjects=["food"])
    profile.like(shelf.runtime, "food", shelf.clock.now)
    reader.reads[PORK] = "food"


def memory(shelf: Shelf, reader: Reader) -> None:
    shelf.add(PORK, site="kitchen.example", text=FOOD, subjects=["food"])
    store = person.Person(shelf.runtime / person.FILE)
    store.put_fact("like", "", "Enjoys cooking at home", shelf.clock.now, src="page")
    store.save()
    reader.reads[PORK] = "cooking at home"


def took(shelf: Shelf, reader: Reader) -> None:
    earlier = shelf.add(BREAD, site="bakery.example", text=FOOD, hours_ago=30, subjects=["food"])
    for action in ("seen", "open", "like"):
        shelf.react(earlier, action)
    shelf.add(PORK, site="kitchen.example", text=FOOD, subjects=["food"])


def read(shelf: Shelf, reader: Reader) -> None:
    shelf.library.add(Item(url="https://bakery.example/starter", site="bakery.example", title=BREAD,
                           description=FOOD, seen_at=NOW - 7200, via=BROWSED, subjects=["food"], labelled=True))
    shelf.add(PORK, site="kitchen.example", text=FOOD, subjects=["food"])


def told(shelf: Shelf, lang: str) -> dict:
    """A round, then what the one kept find says of why: {"reason", "why"}."""
    asyncio.run(foryou.look(shelf.runtime, shelf.runtime.parent, MODEL, shelf.clock.now, lang))
    why = recommend.Why(shelf.runtime, feed.load_topics(shelf.runtime), shelf.events(), shelf.clock.now, lang)
    (row,) = foryou.waiting(shelf.runtime, shelf.clock.now, lang, why.record)
    return why.kept(row["fact"], row["anchor"], row["shaped"], row["item"], "Mibo")


@pytest.mark.parametrize("fact, reason, chip, key", [
    (wonder, "You asked Mibo to look into “sourdough starter”", "You asked about sourdough starter", ""),
    (mentioned, "You mentioned “mechanical keyboard” in a chat", "You mentioned mechanical keyboard", ""),
    (like, "You said you like food", "Because you mentioned food", "like:food"),
    (memory, "Relates to what Mibo remembers of you: cooking at home", "Remembered: cooking at home", "subj:food"),
    (took, f"You liked “{BREAD}”, also on Food", "Topic: Food", "subj:food"),
    (read, f"You read “{BREAD}”, also on Food, in the built-in browser", f"You read {BREAD}", "subj:food"),
])
def test_the_catalogs_sentence_and_chip_say_the_fact_a_find_was_kept_on(fact, reason, chip, key, tmp_path, monkeypatch):
    shelf = Shelf(tmp_path / "runtime", Clock(monkeypatch, NOW), monkeypatch)
    fact(shelf, Reader(monkeypatch))
    assert told(shelf, "en") == {"reason": reason, "why": {"text": chip, "key": key, "lean": None}}


@pytest.mark.parametrize("fact, reason, chip", [
    (like, "你表示过喜欢「food」", "你提到过：food"),
    (memory, "与Mibo对你的记忆相关：cooking at home", "记忆：cooking at home"),
    (read, f"你在内置浏览器中阅读过同属「美食」主题的《{BREAD}》", f"你读过：{BREAD}"),
])
def test_the_same_in_chinese(fact, reason, chip, tmp_path, monkeypatch):
    shelf = Shelf(tmp_path / "runtime", Clock(monkeypatch, NOW), monkeypatch)
    fact(shelf, Reader(monkeypatch))
    got = told(shelf, "zh")
    assert (got["reason"], got["why"]["text"]) == (reason, chip)


@pytest.fixture
def page(model, monkeypatch, request):
    """The app and the shelf of its home, finds kept for the person: one on a word of theirs, one on a like,
    one on a walk they sent out, one on another word of theirs. `request.param`: the model's name, "" for none,
    and then only the walk's find is kept: which entry a find is about is the model's reading."""
    quiet_start(monkeypatch)
    clock = Clock(monkeypatch, NOW)
    name = getattr(request, "param", "scripted")
    served = App(Path(os.environ["AGENT_HOME"]), model, LLM_MODEL=name).open()
    shelf = Shelf(served.home / "runtime", clock, monkeypatch)
    reader = Reader(monkeypatch)
    # The walk is put on record here, not ended in this app: nothing is told to its chat.
    monkeypatch.setitem(today._told, "tell", None)
    wonder(shelf, reader)
    like(shelf, reader)
    shelf.add(KEYS, site="keys.example")
    shelf.add(ZARNAK, site="words.example")
    said(shelf, "I finally bought a mechanical keyboard yesterday", "someone showed me a zarnak this week")
    reader.reads.update({KEYS: "mechanical keyboard", ZARNAK: "zarnak"})
    assert served.post("/api/foryou", {"on": True}).json()["count"] == (4 if name else 1)
    yield served, shelf
    served.close()


def cards(served: App) -> dict[str, dict]:
    """The finds kept for the person by title, each with its sentence (the character's where written) and whether
    the character's can still be asked for, as the pet's card and the chat say them (panels/feedpage.Feed)."""
    return {row["item"].title: {"id": row["id"], "title": row["item"].title, "reason": line or told["reason"], "more": more, "why": told["why"]}
            for row, told, line, more, _topic in Feed(served.workspace)._waiting()}


def look(served: App) -> dict[str, str]:
    """The character's sentences on what waits, written now for those that have none (recommend.Teller)."""
    return asyncio.run(served.workspace.teller.lines())


def shown_reason(served: App, ident: str) -> str:
    """Why a find was shown, as its showing kept it and the reply model is told it (recommend.chat_finds)."""
    runtime = served.home / "runtime"
    events = feed.events(runtime)
    (seen,) = [event for event in events if event[1] == ident and event[2] == "seen"]
    item = Library(runtime).get(ident)
    why = recommend.Why(runtime, feed.load_topics(runtime), events, NOW, "en")
    return why.told(seen[5]["why"], item, feed.shape(item, {}), "Mibo", lambda other: "")


def test_the_characters_sentence_is_used_only_where_it_says_the_fact_and_nothing_else_of_them(page):
    served, shelf = page
    before = cards(served)
    assert {title: card["reason"] for title, card in before.items()} == {
        STARTER: "You asked Mibo to look into “sourdough starter”", PORK: "You said you like food",
        KEYS: "You mentioned “mechanical keyboard” in a chat", ZARNAK: "You mentioned “zarnak” in a chat"}
    assert all(card["more"] and card["why"]["text"] for card in before.values())
    true = "You brought up a mechanical keyboard: this one sets the switches side by side."  # copy: voice
    served.model.script(text(json.dumps({"lines": [
        {"id": before[KEYS]["id"], "line": true},
        # Without the fact's word.
        {"id": before[PORK]["id"], "line": "A slow braise worth an evening."},
        # With a like of theirs that this find has nothing of.
        {"id": before[STARTER]["id"], "line": "For your sourdough starter, and you love food too."},
        # With a day nobody gave it.
        {"id": before[ZARNAK]["id"], "line": "You brought up a zarnak yesterday: here it is explained."},
        {"id": "0123456789abcdef", "line": "A zarnak for someone else."}]})))
    assert look(served) == {before[KEYS]["id"]: true}
    system, user = (m["content"] for m in served.model.asked()[0]["body"]["messages"])
    for word in ("sourdough starter", "food", "mechanical keyboard", "zarnak"):
        assert f"word: {word}\n" in user + "\n"
    # Their line itself is not sent, only the words of it the find was read as about.
    assert "bought" not in system + user
    after = cards(served)
    assert after[KEYS]["reason"] == true
    assert {title: after[title]["reason"] for title in (STARTER, PORK, ZARNAK)} == {
        title: before[title]["reason"] for title in (STARTER, PORK, ZARNAK)}
    assert not any(card["more"] for card in after.values())
    # Asked once: a second look is answered from what was written.
    assert look(served) == {before[KEYS]["id"]: true}
    assert len(served.model.asked()) == 1
    (month,) = profile.calls(shelf.runtime).values()
    assert month["say"]["calls"] == 1


def test_a_find_asked_for_in_the_chat_is_one_kept_for_them_said_with_its_sentence(page):
    served, _ = page
    before = cards(served)
    first = next(iter(before.values()))
    true = "You brought up a mechanical keyboard: this one sets the switches side by side."  # copy: voice
    served.model.script(text(json.dumps({"lines": [{"id": before[KEYS]["id"], "line": true}]})))
    said = served.post("/api/compose/recommend", {}).json()
    assert said["count"] == 1 and len(served.model.asked()) == 1
    (message,) = [m for m in said["messages"] if m.get("card")]
    reason = true if first["title"] == KEYS else first["reason"]
    assert (message["card"]["id"], message["text"]) == (first["id"], reason)
    # Said in the chat, it waits no longer, and its showing keeps the reason about them.
    assert first["title"] not in cards(served) and len(cards(served)) == 3
    assert shown_reason(served, first["id"]) == reason


def test_a_blank_answer_is_asked_for_again_at_the_next_look_and_only_once(page):
    served, _ = page
    served.model.script(text(""), text(""))
    before = len(served.model.requests)
    assert look(served) == {} and look(served) == {}
    # The second blank is kept as an answer: a third look asks nothing.
    assert look(served) == {} and len(served.model.requests) - before == 2


def test_an_answer_that_cannot_be_read_leaves_the_catalogs_sentences(page):
    served, _ = page
    before = cards(served)
    served.model.script(text("Here are four lovely sentences for you!"))
    assert look(served) == {}
    assert {title: card["reason"] for title, card in cards(served).items()} == {
        title: card["reason"] for title, card in before.items()}


def test_a_find_kept_on_what_is_remembered_of_them_is_not_asked_about(tmp_path, monkeypatch):
    shelf = Shelf(tmp_path / "runtime", Clock(monkeypatch, NOW), monkeypatch)
    memory(shelf, Reader(monkeypatch))
    asyncio.run(foryou.look(shelf.runtime, shelf.runtime.parent, MODEL, shelf.clock.now, "en"))
    record = foryou.Record(shelf.runtime, shelf.clock.now, "en")
    waiting = foryou.waiting(shelf.runtime, shelf.clock.now, "en", record)
    assert [row["fact"]["k"] for row in waiting] == ["memory"] and recommend.say_rows(record, waiting) == []


def test_a_word_of_two_parts_counts_where_the_sentence_writes_it_as_one():
    row = {"id": "a", "word": "机械键盘 轴体", "own": "五款热门轴体横向对比 机械键盘 轴体"}
    line = "你让我查的机械键盘轴体，这篇把五款放在一起比了。"  # copy: voice
    answer = json.dumps({"lines": [{"id": "a", "line": line}]}, ensure_ascii=False)
    assert recommend.checked(answer, [row], "zh", [], NOW) == {"a": line}


@pytest.mark.parametrize("page", [""], indirect=True)
def test_with_no_model_the_catalogs_sentences_stand_and_nothing_is_asked(page):
    served, _ = page
    shown = cards(served)
    assert list(shown) == [STARTER] and all(card["reason"] and not card["more"] for card in shown.values())
    assert look(served) == {}
    assert served.model.asked() == []
