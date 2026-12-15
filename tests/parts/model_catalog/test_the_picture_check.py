"""The picture check shows a red square and asks its colour (abilities._measure_pictures): a model that names it
sees, one that says "none" does not, anything else is not settled."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from mibo import abilities


@pytest.mark.parametrize(("said", "measured"), [("Red.", "yes"), ("The square is red", "yes"), ("none", "no"),
                                                ("bored", "unstable"), ("", "")])
def test_the_colour_a_model_names_decides_whether_it_sees(monkeypatch, said, measured):
    async def plain(caller, url, key, payload):
        return {"choices": [{"message": {"content": said}}]}

    monkeypatch.setattr(abilities, "_plain", plain)
    caller = SimpleNamespace(_api_quirks=set(), _remember_refusal=lambda *told: None)
    assert asyncio.run(abilities._measure_pictures(caller, "https://api.here.example/v1", "k", "m")) == measured
