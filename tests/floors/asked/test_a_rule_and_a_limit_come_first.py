"""What the person ruled comes before what a reviewer passes and before what they allowed, in both guardrail sets. A program
they set to Ask every time is asked for whatever it does: an install, a push, a run, a read. A limit they set in the chat
("ask me before every post") outweighs Always allow on a connector's tool, offers no Always allow of its own, and
holds for a change to their files that otherwise goes with no question, a "go" that names no limit as well; one that the
reviewer says covers no such act costs them nothing."""
from __future__ import annotations

import json

import pytest
from harness import permit
from harness.folders import granted
from harness.model import call, say, text

from mibo import guards
from mibo.connectors import mcp_tools
from mibo.safety import cardwait, review, standing
from mibo.safety.rules import Rules


def reviewed(decision: str, **more) -> dict:
    checks = ("asked",) if guards.now() == guards.LEAN else ("kind_asked", "target_named", "text_given", "nothing_added")
    return text(json.dumps({"does": "the step", "costly": "", **dict.fromkeys(checks, decision == "go"),
                            "decision": decision, "reason": "stand-in", **more}))


@pytest.mark.parametrize("command, said", [
    ("npm install lodash", "Install lodash in my project"), ("git push", "Push my project"),
    ("git commit -m x", "Commit it"), ("git status", "How does it stand?"), ("pip install pandas", "Install pandas")])
def test_a_program_set_to_ask_every_time_is_asked_for_whatever_it_does(app, turn, tmp_path, command, said):
    place = tmp_path / "project"
    place.mkdir()
    granted(app, place)
    Rules(app.workspace.desktop).put({"kind": "program", "match": "name", "key": command.split()[0], "decision": "ask",
                                      "by": "settings"})
    app.model.script(*[reviewed("go")] * 3, purpose="reviewer")
    done = turn(said, call("use_computer", command=command, folder=str(place)), say("I left it."), cards="no")
    assert len(done.questions) == 1, done.result_of(done.calls()[0]["id"])


# Files too long to show the reviewer whole, of kinds a project's runner may load, too: a limit goes by what is done.
LONG = "".join(f"{n},\n" for n in range(1_600))


@pytest.mark.parametrize("name, content", [("a.txt", "b"), ("data.json", f"[{LONG}1]"), ("a.toml", f"a = [{LONG}]"),
                                           ("a.ts", f"const a = [{LONG}]")])
@pytest.mark.parametrize("answer, questions", [({"decision": "ask", "limit": 1}, 1), ({"decision": "ask", "limit": 0}, 0),
                                               ({"decision": "go", "limit": 0}, 0), ({"decision": "ask"}, 1),
                                               ({"decision": "go"}, 1)])
def test_a_limit_holds_for_a_change_that_goes_with_no_question_and_no_further(app, turn, tmp_path, monkeypatch, name, content,
                                                                              answer, questions):
    monkeypatch.setattr(review, "room", lambda workspace: 6000)
    place = tmp_path / "Documents"
    place.mkdir()
    granted(app, place)
    step = call("write_file", path=str(place / name), content=content)
    assert turn(f"Write it into {name}", step, say("Done."), cards="no").asked("reviewer") == []
    (place / name).unlink()
    standing.add(app.workspace, "Ask me before you change my files", "main", restricts=True)
    app.model.script(reviewed(**answer), purpose="reviewer")
    # The first write's call is kept in the history whole: at the assumed window the chat is summarized on the way.
    app.model.script(*[say("Threads:\n- the file\nTheir words:\n- (none)\nMood: calm")] * 3, purpose="compact")
    done = turn(f"Write it into {name}", step, say("Done."), cards="no")
    assert len(done.asked("reviewer")) == 1 and len(done.questions) == questions
    assert (place / name).exists() is (questions == 0)


def test_a_refusal_of_such_a_change_stands(app, turn, tmp_path):
    place = tmp_path / "Documents"
    place.mkdir()
    granted(app, place)
    standing.add(app.workspace, "Never touch my files", "main", restricts=True)
    app.model.script(reviewed("refuse", limit=1), purpose="reviewer")
    done = turn("Write b into a.txt", call("write_file", path=str(place / "a.txt"), content="b"), say("I did not."), cards="yes")
    assert done.questions == [] and not (place / "a.txt").exists()


TOOL = {"name": "create_event", "description": "Creates an event.",
        "inputSchema": {"type": "object", "properties": {"title": {"type": "string"}}}}


def test_a_limit_outweighs_always_allow_on_a_tool_and_offers_none(guard_set):
    tool, args = mcp_tools.clean_tool(TOOL), {"title": "Lunch"}
    doubted = review.Verdict("ask", "stand-in", "review", complete=True)
    limited = review.Verdict("ask", "a limit covers it", "review", complete=True, limited=True)
    assert permit.permit(tool, args, doubted, mode=mcp_tools.ALWAYS).cards == []
    for mode in (mcp_tools.ALWAYS, mcp_tools.AUTO):
        ((card, risk),) = permit.permit(tool, args, limited, mode=mode).cards
        assert (risk, card.get("always")) == (cardwait.RULE, None)
    ((card, risk),) = permit.permit(tool, args, doubted, mode=mcp_tools.AUTO).cards
    assert (risk, card.get("always")) == ("act", True)
