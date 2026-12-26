"""The picture check asks where the circle of one drawn picture is (abilities._measure_pictures): its right place shows
that the model sees and how it points. Any other answer leaves that open, and a red square's colour is asked: a model
that names it sees, one that says "none" does not, anything else is not settled."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from mibo.model import abilities


@pytest.mark.parametrize(("said", "measured"), [("Red.", "yes"), ("The square is red", "yes"), ("none", "no"),
                                                ("bored", "unstable"), ("", "")])
def test_the_colour_a_model_names_decides_whether_it_sees(monkeypatch, said, measured):
    async def plain(caller, url, key, payload):
        return {"choices": [{"message": {"content": said}}]}

    monkeypatch.setattr(abilities, "_plain", plain)
    caller = SimpleNamespace(quirks=set(), remember_refusal=lambda *told: None)
    assert asyncio.run(abilities._measure_colour(caller, "https://api.here.example/v1", "k", "m")) == measured


@pytest.mark.parametrize(("said", "refused", "found"), [
    (['{"x": 896, "y": 560}'], False, {"pictures": "yes", "pointing": "px"}),
    (['{"x": 700, "y": 700}'], False, {"pictures": "yes", "pointing": "norm"}),
    (['{"x": 10, "y": 10}', "red"], False, {"pictures": "yes", "pointing": "none"}),
    (["I see no picture.", "none"], False, {"pictures": "no"}),
    (["Words alone."], True, {"pictures": "no"})])
def test_one_picture_is_shown_and_a_second_only_where_the_first_leaves_it_open(monkeypatch, said, refused, found):
    left, url = list(said), "https://api.here.example/v1"

    async def plain(caller, url, key, payload):
        if refused:
            caller.quirks.add(("images", url, "m"))
        return {"choices": [{"message": {"content": left.pop(0)}}]}

    monkeypatch.setattr(abilities, "_plain", plain)
    caller = SimpleNamespace(quirks=set(), remember_refusal=lambda *told: None)
    assert asyncio.run(abilities._measure_pictures(caller, url, "k", "m")) == found and left == []
