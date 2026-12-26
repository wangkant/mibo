"""What a reply did before the app ended, quit or killed in the middle of it, is never done a second time by the app's own
offer: at the next start it stands under the message with its undo, in place of “Send again”, and the model is told each
step and call by what it was given, one under way as of unknown outcome."""
from __future__ import annotations

import os

import pytest
from harness.ended import Ended, messages, post_office, reviewed, send, sent_as_told, told
from harness.folders import granted
from harness.model import call

ENDS = pytest.mark.parametrize("how", ["quit", "killed"])


@pytest.fixture
def ended(app, tmp_path):
    value = Ended(app, tmp_path)
    yield value
    value.closed()


@ENDS
def test_what_it_sent_is_told_and_a_send_under_way_as_of_unknown_outcome(ended, tmp_path, how):
    taken = post_office(ended.app, tmp_path)
    reviewed(ended.app, "go", "go")
    ended.asked("Send my notes to the customers", send("invoice 1"), send("slow invoice 2"),
                until_=lambda: taken() == ["invoice 1", "slow invoice 2"])
    app = getattr(ended, how)()
    asked, reply = messages(app)
    assert "failed" not in asked and "pending" not in asked
    assert [(step["tool"], step["status"]) for step in reply["trace"]] == [("mcp", "done"), ("mcp", "no_answer")]
    known = told(app)
    assert known.count("Send my notes to the customers") == 1
    assert sent_as_told("invoice 1", "ok") in known and sent_as_told("slow invoice 2", "outcome unknown") in known
    assert taken() == ["invoice 1", "slow invoice 2"]


@ENDS
def test_what_it_changed_is_told_with_its_undo(ended, tmp_path, how):
    (tmp_path / "work").mkdir()
    work = granted(ended.app, tmp_path / "work")
    ended.asked("Write my two notes", call("write_file", path="first.txt", content="one", folder=str(work)))
    app = getattr(ended, how)()
    asked, reply = messages(app)
    assert "failed" not in asked and reply["why"] == {"code": "interrupted"}
    known = told(app)
    assert "the app closed in the middle of your work on this message" in known and "write_file: first.txt (ok)" in known
    turn = next(step["what"] for step in reply["trace"] if step["tool"] == "changes")
    assert app.post("/api/shell/undo", {"turn": turn}, own_page=True).json()["left"] == [] and os.listdir(work) == []
