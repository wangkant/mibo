"""A standing rule said about a step the app had just asked ("以后这种不用问我") is kept as the person typed it, with
the app's own question of the turn before, which the reviewer reads beside it as what "this" stands for
(standing.asked_before)."""
from __future__ import annotations

import json
import os
import sys

import pytest
from harness.model import call, say, text

from mibo.safety import standing
from mibo.shell import files as file_tools

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="read.py reads commands with Windows PowerShell's parser")


def _verdict(decision: str) -> dict:
    """A whole reviewer answer, its four checks true only for a pass."""
    met = decision == "go"
    return text(json.dumps({"does": "删除文件", "costly": "", "kind_asked": met, "target_named": met,  # copy: voice
                            "text_given": met, "nothing_added": met, "decision": decision, "reason": "-"}))


def test_a_rule_said_about_this_keeps_the_question_it_followed_and_the_reviewer_reads_both(app, turn, tmp_path,
                                                                                           monkeypatch):
    work = tmp_path / "work"
    work.mkdir()
    for name in ("a.tmp", "b.tmp"):
        (work / name).write_text("-", encoding="utf-8")
    # The Recycle Bin is a stand-in that deletes in place.
    monkeypatch.setattr(file_tools, "recycle", lambda paths: [os.remove(path) for path in paths] or True)
    # Doubted and called again, the step is asked about in the chat.
    app.model.script(_verdict("ask"), _verdict("ask"), purpose="reviewer")
    delete = call("use_computer", command="Remove-Item a.tmp", folder=str(work))
    asked = turn("把 work 里的 a.tmp 删了", delete, delete, say("删掉了。"), cards="yes")  # copy: voice
    (question,) = [entry["text"] for entry in asked.questions]
    said = "以后这种不用问我"  # copy: voice
    kept = turn(said, call("settings", do="change", item="privacy/standing", value=f"add {said}"), say("好。"))
    assert kept.cards == [] and "Changed" in kept.result_of(kept.calls()[0]["id"])
    ((rule,),) = [standing.rules(app.workspace)]
    assert (rule["text"], rule["about"]) == (said, [" ".join(question.split())])
    # A turn with no question before it keeps a rule with none.
    other = "以后在 work 里跑脚本也不用问我"  # copy: voice
    later = turn(other, call("settings", do="change", item="privacy/standing", value=f"add {other}"), say("好。"))
    assert "Changed" in later.result_of(later.calls()[0]["id"]) and "about" not in standing.rules(app.workspace)[1]
    app.model.script(_verdict("go"), purpose="reviewer")
    done = turn("再整理一下", call("use_computer", command="Remove-Item b.tmp", folder=str(work)),  # copy: voice
                say("删掉了。"))  # copy: voice
    (request,) = done.asked("reviewer")
    sent = [json.loads(m["content"]) for m in request["messages"] if m["role"] == "user"]
    assert [m.get("about") for m in sent if m.get("role") == "standing_rule"] == [rule["about"], None]
    assert done.cards == [] and not (work / "b.tmp").exists()
