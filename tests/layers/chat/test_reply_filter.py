"""The person's own output filter (data/output_filter.json in the home) in a whole turn: what it takes out is not
said and not kept, and a reply it leaves nothing of is not said."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from harness.model import say


@pytest.fixture
def keeping_out(request):
    """A turn of an app whose home held the person's rule when its character was made: the file is found then."""
    def started(word: str):
        rules = Path(os.environ["AGENT_HOME"]) / "data" / "output_filter.json"
        rules.parent.mkdir(parents=True, exist_ok=True)
        rules.write_text(json.dumps([{"name": "kept out", "pattern": word}]), encoding="utf-8")
        return request.getfixturevalue("turn")
    return started


def test_a_word_the_filter_takes_out_is_not_said_and_not_kept(keeping_out):
    turn = keeping_out("plover")
    done = turn("where is it booked?", say("Booked at the plover inn."))
    assert done.reply == "Booked at the  inn." and "plover" not in json.dumps(done.messages)
    after = turn("thanks", say("Any time."))
    (body,) = after.asked()
    assert "Booked at the" in json.dumps(body["messages"]) and "plover" not in json.dumps(body["messages"])


def test_a_reply_the_filter_leaves_nothing_of_is_not_said(keeping_out):
    turn = keeping_out("plover")
    done = turn("one word, please", say("plover"))
    assert done.reply == "" and "plover" not in json.dumps(done.messages)
