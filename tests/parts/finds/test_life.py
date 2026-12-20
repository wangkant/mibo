"""The character's life: what it does now, and the finds it keeps."""
from __future__ import annotations

import json

import pytest
from harness.clock import Clock

from mibo.feed import life
from mibo.store.library import KEPT, Item, Library

NOW = 1_800_000_000


@pytest.fixture(autouse=True)
def clock_at_now(monkeypatch):
    Clock(monkeypatch, NOW)


# ------------------------------------------------------------------ now ----

def test_the_now_line_follows_what_is_true():
    assert life.home(now=NOW)["now"]["state"] == "home"
    answering = life.home(answering=True, now=NOW)["now"]
    assert (answering["state"], answering["since"]) == ("answering", NOW)


def test_an_outing_file_a_walk_left_out_keeps_the_character_at_home(app):
    library = app.home / "runtime" / "library"
    library.mkdir(parents=True, exist_ok=True)
    (library / "outing.json").write_text(json.dumps(
        {"state": "out", "site": "Bilibili", "since": NOW - 100, "last_end": NOW - 60, "last_count": 3}),
        encoding="utf-8")
    assert app.get("/api/home").json()["now"]["state"] == "home"
    assert (library / "outing.json").is_file(), "the file stays as it was"


def test_keeping_a_find_and_taking_it_back(tmp_path):
    library = Library(tmp_path)
    made = [library.add(Item(url=f"https://example.test/{n}", seen_at=NOW - n)) for n in range(5)]
    assert life.mark(library, made[3].id, "keep").state == KEPT
    assert life.mark(library, made[3].id, "keep", kept=False).state == ""
    assert life.mark(library, "0" * 16, "keep") is None


# ---------------------------------------------------------------- cards ----

def test_a_card_keeps_only_listed_players_and_library_pictures():
    base = {"kind": "video", "title": "T", "url": "https://example.test/v", "length": 61,
            "embed": "https://www.youtube-nocookie.com/embed/abc", "picture": "/api/library/picture/" + "a" * 16}
    assert life.clean_card(base)["embed"] == base["embed"]
    assert life.clean_card(base)["picture"] == base["picture"]
    assert life.clean_card({**base, "embed": "https://evil.test/embed"})["embed"] == ""
    assert life.clean_card({**base, "embed": "http://www.youtube.com/embed/abc"})["embed"] == ""
    assert life.clean_card({**base, "picture": "https://evil.test/x.jpg"})["picture"] == ""
    assert life.clean_card({**base, "kind": "hologram", "length": True}) | {} == {
        **life.clean_card(base), "kind": "page", "length": None}
    assert life.clean_card({**base, "url": "javascript:alert(1)"}) is None
    assert life.clean_card("not a card") is None
