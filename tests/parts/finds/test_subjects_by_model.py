"""What a find is about and what a person's own word stands for are the model's labels (feed/labels.py): one call
after a sources round files the finds not labelled yet and the person's words not read yet into the subjects; the
answer is kept on the finds and beside the words, nothing is asked twice, an answer that is not the asked JSON
files nothing and leaves it to be asked again, and no call is made while finds are not kept or no model is set
up. A topic is read through the labels (subjects.bears). A stand-in answers for the model here."""
from __future__ import annotations

import asyncio
import json
import re

import pytest
from harness.finds import NOW, Shelf
from harness.reader import MODEL

from mibo.app import welcome
from mibo.feed import labels, profile, subjects
from mibo.feed import reactions as feed

PORK = "Braised pork: a recipe for the slow cooker"
HARBOUR = "Harbour notes"


class Labeller:
    """Stands in for the labelling call (profile.ask, kind "label"). `files`: by a thing's title or a word, the
    subject keys it is about; `answer`: words to give instead of the JSON. `asked`: each call's things and words."""

    def __init__(self, monkeypatch):
        self.files, self.answer, self.asked = {}, None, []
        monkeypatch.setattr(profile, "ask", self.ask)

    async def ask(self, runtime, home, values, kind, system, user, **told):
        assert kind == "label" and system.startswith(labels.LEAD)
        things = re.findall(r"^(\d+)\. \[\w+\] (.*)$", user, re.M)
        words = re.findall(r"^(\d+)\. \x1e(.*?)\x1f$", user, re.M)
        self.asked.append(([title for _, title in things], [word for _, word in words]))
        if self.answer is not None:
            return self.answer
        return json.dumps({"things": [{"n": int(n), "about": self.files.get(t, [])} for n, t in things],
                           "words": [{"n": int(n), "about": self.files.get(w, [])} for n, w in words]})


@pytest.fixture
def model(monkeypatch):
    return Labeller(monkeypatch)


@pytest.fixture
def shelf(model, noon_shelf, monkeypatch):
    """A home with finds kept for the person and a model set up."""
    welcome.save_app_settings(noon_shelf.runtime / "desktop", keep_finds=True)
    monkeypatch.setattr(profile, "values_of", lambda home: MODEL)
    return noon_shelf


def label(shelf: Shelf, at: float = NOW) -> int:
    return asyncio.run(labels.label(shelf.runtime, now=at))


def test_one_call_files_each_find_and_each_word_of_theirs_once(shelf, model):
    pork = shelf.add(PORK, site="kitchen.example")
    harbour = shelf.add(HARBOUR, site="harbour.example", text="Boats came and went.")
    feed.keep_topics(shelf.runtime, ["food", "围棋"])
    profile.like(shelf.runtime, "sourdough", NOW)
    model.files = {PORK: ["food", "nonsense", "food"], HARBOUR: [], "围棋": ["games"], "sourdough": ["food"]}
    assert label(shelf) == 1
    # The finds in the ranking's order; a subject's own name is no word to read; a key the taxonomy does not have
    # is left out.
    assert [(set(things), words) for things, words in model.asked] == [({PORK, HARBOUR}, ["围棋", "sourdough"])]
    assert [(item.subjects, item.labelled) for item in map(shelf.library.get, (pork.id, harbour.id))] == [
        (["food"], True), ([], True)]
    assert profile.said_subjects(shelf.runtime) == {"围棋": ["games"], "sourdough": ["food"]}
    # Within the gap nothing is asked; after it, nothing is left to ask.
    assert label(shelf, NOW + 60) == 0 and label(shelf, NOW + labels.LABEL_GAP_S) == 0
    assert len(model.asked) == 1


def test_a_few_new_finds_wait_for_a_full_call_or_three_hours_and_a_word_of_theirs_does_not(shelf, model):
    shelf.add(PORK, site="kitchen.example")
    assert label(shelf) == 0 and len(model.asked) == 1
    shelf.add(HARBOUR, site="harbour.example")
    later = NOW + 2 * labels.LABEL_GAP_S
    label(shelf, later)
    assert len(model.asked) == 1
    feed.keep_topics(shelf.runtime, ["围棋"])
    label(shelf, later)
    assert model.asked[1] == ([HARBOUR], ["围棋"])
    for n in range(labels.LABEL_MAX):
        shelf.add(f"Harbour notes, part {n}", site=f"harbour{n}.example")
    label(shelf, later + labels.LABEL_GAP_S)
    assert len(model.asked[2][0]) == labels.LABEL_MAX


def test_an_answer_that_is_not_the_asked_json_files_nothing_and_is_asked_again(shelf, model):
    pork = shelf.add(PORK, site="kitchen.example")
    model.answer = "Sure! Pork is food."
    assert label(shelf) == 0
    assert not shelf.library.get(pork.id).labelled
    model.answer = None
    model.files = {PORK: ["food"]}
    assert label(shelf, NOW + labels.LABEL_GAP_S) == 1
    assert shelf.library.get(pork.id).subjects == ["food"]


def test_nothing_is_asked_while_finds_are_not_kept_or_no_model_is_set_up(shelf, model, monkeypatch):
    shelf.add(PORK, site="kitchen.example")
    welcome.save_app_settings(shelf.runtime / "desktop", keep_finds=False)
    assert label(shelf) == 0
    welcome.save_app_settings(shelf.runtime / "desktop", keep_finds=True)
    monkeypatch.setattr(profile, "values_of", lambda home: {})
    assert label(shelf) == 0
    assert model.asked == []


def test_a_word_is_on_a_thing_on_every_subject_it_stands_for_or_that_says_it():
    said = {"ai 绘画": ["ai", "art"]}
    # A subject's own name: the thing is on it or on a finer one under it, whatever its words say.
    assert subjects.bears("Science", {"space"}, "", said)
    assert not subjects.bears("科学", set(), "科学 新闻", said)
    # A word of theirs: every subject the model read it as, or the word itself.
    assert subjects.bears("AI 绘画", {"ai", "art"}, "", said)
    assert not subjects.bears("AI 绘画", {"ai"}, "A new model", said)
    assert subjects.bears("AI 绘画", set(), "十款 AI绘画 工具", said)
    # A word not read yet is found as itself, a word of letters whole.
    assert subjects.bears("zarnak", set(), "The zarnak explained", said)
    assert not subjects.bears("zarn", set(), "The zarnak explained", said)


def test_forgetting_a_word_takes_what_it_was_read_as_with_it(shelf, model):
    profile.like(shelf.runtime, "sourdough", NOW)
    profile.like(shelf.runtime, "围棋", NOW)
    model.files = {"sourdough": ["food"], "围棋": ["games"]}
    label(shelf)
    profile.forget(shelf.runtime, ["sourdough"])
    assert profile.said_subjects(shelf.runtime) == {"围棋": ["games"]}
    assert "sourdough" not in (shelf.runtime / profile.FILE).read_text(encoding="utf-8")
