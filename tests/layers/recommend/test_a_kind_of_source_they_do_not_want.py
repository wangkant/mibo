"""A kind of source the person does not want ("no news sites", "no small sites") is kept as what it is: the reply
model names it in memory's source_class, the fact carries it beside their words, and the profile keeps it as a rule
of its own, apart from a named source and a topic. The ranking reads it at once on every catalogue source the kind
marks, as it reads a source they named; a kind the catalogue cannot tell marks no source and is read with their words
where a find is judged or picked, and the result
the model reads says which of the two it was. A topic rule an earlier version made of such words stays a topic."""
from __future__ import annotations

import json
import time

import pytest
from harness.character import agent_of
from harness.clock import Clock
from harness.finds import Shelf
from harness.model import call, fail, say

from mibo.engine import loop
from mibo.feed import profile, roam
from mibo.recall import memtool, person

NEWS = "我不喜欢新闻网站"  # copy: voice
SMALL = "我不喜欢小网站的"  # copy: voice
SEEDS = range(8)


@pytest.fixture
def shelf(app, monkeypatch):
    """The app's home with finds from two news outlets of the catalogue, the freshest, and from three sources of
    other kinds; no fold runs behind the turns."""
    app.model.script(*[fail(500)] * 8, purpose="fold")
    shelf = Shelf(app.home / "runtime", Clock(monkeypatch, time.time()), monkeypatch)
    shelf.news = [shelf.add(f"Election night, live {n}", site="bbc.example", source=key, hours_ago=0.2,
                            text="Results as they come in, seat by seat.")
                  for n, key in enumerate(("bbc-world", "guardian-world", "bbc-world"))]
    shelf.others = [shelf.add(title, site=site, source=key, hours_ago=3, text=text) for title, site, key, text in (
        ("A new proof about prime gaps", "quanta.example", "quanta-all", "Mathematicians close in on twin primes."),
        ("Show HN: a tiny text editor", "hn.example", "hn-top", "Written in a weekend, in four hundred lines."),
        ("Lobsters: a history of make", "lobsters.example", "lobsters-hot", "Why the tool has lasted fifty years."))]
    return shelf


def _last(shelf: Shelf, things: list) -> bool:
    """Whether `things` are the last of what the feed brings, for every seed."""
    ids = {item.id for item in things}
    return all({item.id for item in shelf.ranked(seed=seed)[-len(ids):]} == ids for seed in SEEDS)


def _rules(shelf: Shelf) -> list[dict]:
    return [{k: r.get(k) for k in ("kind", "key", "topic", "words")} for r in profile.load(shelf.runtime, False)["rules"]]


def test_a_kind_of_source_named_in_the_call_is_kept_as_one_and_its_sources_go_last(app, turn, shelf):
    assert not _last(shelf, shelf.news), "the news is the freshest and comes first before anything is said"
    done = turn(NEWS, call("memory", action="add", kind="dislike", source_class="news", quote=NEWS,
                           words="不喜欢新闻网站"), say("好。"))  # copy: voice
    said = done.result_of(done.calls()[0]["id"])
    count = len(profile.in_class("news"))
    assert said.startswith("(kept: [") and f"Recommendations: applied now. The {count} sources" in said
    store = agent_of(app).person_store
    assert [(f["kind"], f.get("source_class"), f["text"]) for f in store.facts()] == [
        ("dislike", "news", "不喜欢新闻网站")]  # copy: voice
    # A rule of its own with their words: no topic made of the words, no source named one by one.
    assert _rules(shelf) == [{"kind": "source_class", "key": "news", "topic": None, "words": "不喜欢新闻网站"}]  # copy: voice
    assert {"bbc-world", "guardian-world"} <= profile.hidden_sources(shelf.runtime)
    assert not {"quanta-all", "hn-top", "lobsters-hot"} & profile.hidden_sources(shelf.runtime)
    assert _last(shelf, shelf.news)
    assert "Does not want things from news outlets (their words: 不喜欢新闻网站)" in profile.told(shelf.runtime)  # copy: voice


def test_the_same_wish_kept_as_a_topic_is_one_and_the_kind_named_later_marks_the_fact_kept(app, turn, shelf):
    done = turn(NEWS, call("memory", action="add", kind="dislike", quote=NEWS, words="不喜欢新闻网站"),
                say("好。"))  # copy: voice
    said = done.result_of(done.calls()[0]["id"])
    assert said.startswith("(kept: [") and "Recommendations:" not in said
    assert [r["kind"] for r in _rules(shelf)] == ["topic"] and profile.hidden_sources(shelf.runtime) == set()
    assert not _last(shelf, shelf.news)
    # Said again, the model naming the kind: the fact kept is marked with it, and the topic stays beside the rule.
    again = turn(NEWS, call("memory", action="add", kind="dislike", source_class="news", quote=NEWS,
                            words="不喜欢新闻网站"), say("好。"))  # copy: voice
    said = again.result_of(again.calls()[0]["id"])
    assert said.startswith("(kept already: nothing changed) Recommendations: applied now.")
    agent = agent_of(app)
    kept = json.loads(agent.memory_file.with_name(person.FILE).read_text(encoding="utf-8"))
    assert [f.get("source_class") for f in agent.person_store.facts()] == ["news"]
    assert [f.get("source_class") for f in kept["facts"] if f.get("status") == "active"] == ["news"]
    assert [(r["kind"], r["key"]) for r in _rules(shelf)] == [("topic", None), ("source_class", "news")]
    assert _last(shelf, shelf.news)


def test_a_kind_the_catalogue_cannot_tell_is_kept_and_read_where_finds_are_judged(turn, shelf):
    before = [[item.id for item in shelf.ranked(seed=seed)] for seed in SEEDS]
    done = turn(SMALL, call("memory", action="add", kind="dislike", source_class="other", quote=SMALL,
                            words="不喜欢小网站的"), say("好。"))  # copy: voice
    said = done.result_of(done.calls()[0]["id"])
    assert said.startswith("(kept: [") and "Recommendations: counted from now." in said and "applied now" not in said
    # The judging of a find and the picking of one read their words first.
    assert "不喜欢小网站的" in roam.knowing(shelf.runtime, time.time())  # copy: voice
    assert _rules(shelf) == [{"kind": "source_class", "key": "other", "topic": None, "words": "不喜欢小网站的"}]  # copy: voice
    assert profile.hidden_sources(shelf.runtime) == set() and profile.avoided(shelf.runtime) == []
    assert [[item.id for item in shelf.ranked(seed=seed)] for seed in SEEDS] == before


@pytest.mark.parametrize("args, error", [
    ({"action": "add", "kind": "dislike", "source_class": "small_sites"},
     "Error: invalid arguments: source_class must be one of news, community, platforms, other"),
    ({"action": "add", "kind": "dislike", "source_class": 3}, "Error: invalid arguments: source_class must be a string"),
])
def test_a_kind_of_source_outside_the_set_is_an_argument_error(args, error):
    assert loop.invalid(json.dumps(args), memtool.TOOL["function"]["parameters"]) == ({}, error)


@pytest.mark.parametrize("args", [
    {"action": "add", "kind": "like", "source_class": "news"},
    {"action": "read", "source_class": "news"},
])
async def test_a_kind_of_source_goes_only_with_a_dislike_being_added(args):
    assert await memtool.use(None, {**args, "words": "新闻网站", "quote": NEWS}, None) == (  # copy: voice
        "Error: invalid arguments: source_class goes only with add and kind dislike")


def test_a_topic_an_earlier_version_made_of_such_words_stays_a_topic_beside_the_kind_said_now(app, turn, shelf):
    """profile.json as 0.3.0 wrote it for the same words: a topic rule, still read and ranked as one, and not
    taken out or turned into a kind of source when they say it again with the kind."""
    path = shelf.runtime / profile.FILE
    path.write_text(json.dumps({"rules": [{"kind": "topic", "topic": "小网站的", "by": "chat",  # copy: voice
                                           "words": "不喜欢小网站的", "at": 1.0}]}, ensure_ascii=False),  # copy: voice
                    encoding="utf-8")
    titled = shelf.add("小网站的 roundup of the week", site="tiny.example", hours_ago=0.1)  # copy: voice
    assert profile.avoided(shelf.runtime) == ["小网站的"] and _last(shelf, [titled])  # copy: voice
    turn(SMALL, call("memory", action="add", kind="dislike", source_class="other", quote=SMALL,
                     words="不喜欢小网站的"), say("好。"))  # copy: voice
    assert [(r["kind"], r["key"]) for r in _rules(shelf)] == [("topic", None), ("source_class", "other")]
    assert profile.avoided(shelf.runtime) == ["小网站的"] and _last(shelf, [titled])  # copy: voice


def test_the_same_words_kept_under_another_kind_replace_the_kind_they_had(shelf):
    profile.dislike_sources(shelf.runtime, "news", 1.0, words="不看这些")  # copy: voice
    profile.dislike_sources(shelf.runtime, "community", 2.0, words="不看这些")  # copy: voice
    assert [rule["key"] for rule in _rules(shelf)] == ["community"]
