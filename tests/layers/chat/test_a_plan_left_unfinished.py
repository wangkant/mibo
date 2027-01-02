"""A plan a reply leaves unfinished (update_plan) goes on with the chat: the next turns read the whole list, not one line of
it, after a stop and through a compaction too, as Claude Code's task list lasts through compactions; and in a long turn the
plan is said again once it has gone unchanged for some rounds, as dsh's todo reminder does, never a finished one."""
from __future__ import annotations

import json
import threading

import pytest
from harness.character import agent_of
from harness.ended import Ended, told
from harness.model import call, fail, hang, say
from harness.page import measured
from harness.wait import until

from mibo.engine import compaction
from mibo.engine.prompt import _PLAN_HEAD
from mibo.shell import tool as shell_tool
from mibo.text.channels import chat_key

PLAN = [{"step": "Sort the photos", "status": "completed"}, {"step": "Rename the videos", "status": "in_progress"},
        {"step": "Empty the old folder", "status": "pending"}]
DONE = [{**step, "status": "completed"} for step in PLAN]
NOTE = "Your plan has stayed the same"
# About 50 characters of an everyday chat, to fill a small window.
LINE = "We walked in the park this afternoon and saw the ginkgo leaves turning gold in the wind. "


def _said(body: dict) -> str:
    return json.dumps(body["messages"], ensure_ascii=False)


def _carries(body: dict) -> bool:
    said = _said(body)
    return (_PLAN_HEAD.strip() in said and "2. [in_progress] Rename the videos" in said
            and "3. [pending] Empty the old folder" in said)


def test_the_next_turns_read_the_whole_unfinished_plan_until_a_reply_finishes_it(turn):
    turn("Tidy my downloads", call("update_plan", steps=PLAN), say("The photos are sorted."))
    assert _carries(turn("Go on", say("Renaming the videos.")).asked()[0])
    # A turn that did not touch it still passes it on.
    assert _carries(turn("How far along is it?", say("Two steps are left.")).asked()[0])
    turn("Finish it", call("update_plan", steps=DONE), say("Everything is tidy."))
    assert _PLAN_HEAD.strip() not in _said(turn("Thanks", say("You are welcome.")).asked()[0])


def test_a_stopped_turn_keeps_its_plan_for_the_next(app, turn):
    app.model.script(call("update_plan", steps=PLAN), hang())
    answer = {}
    sent = threading.Thread(target=lambda: answer.update(reply=app.post(
        "/api/chat", {"text": "Tidy my downloads", "chat": "main", "attachments": [], "mark": "tidy"})), daemon=True)
    sent.start()
    until(lambda: len(app.model.asked()) == 2, 10, 0.02, "the reply past its plan")
    assert app.post("/api/chat/stop", {"chat": "main", "mark": "tidy"}).json() == {"stopped": True}
    sent.join(30)
    assert _carries(turn("Go on", say("Renaming the videos.")).asked()[0])


def test_a_plan_the_app_closed_on_goes_on_when_they_continue(app, tmp_path):
    ended = Ended(app, tmp_path)
    try:
        ended.asked("Tidy my downloads", call("update_plan", steps=PLAN))
        said = told(ended.killed())
        assert _PLAN_HEAD.strip() in said and "3. [pending] Empty the old folder" in said
    finally:
        ended.closed()


def test_the_plan_lasts_through_a_compaction(app, turn):
    app.model.window = 16384
    measured(app, context=16384)
    app.model.script(fail(500), purpose="fold")
    app.model.script(*[say("Threads:\n- a walk in the park\nTheir words:\n- (none)\nMood: calm")] * 10, purpose="compact")
    turn("Tidy my downloads", call("update_plan", steps=PLAN), say("The photos are sorted."))
    agent = agent_of(app)
    for n in range(40):
        turn(f"{n}: {LINE * 12}", say(f"{n}: {LINE * 12}"))
        until(lambda: app.model.asked("compact") or not agent._compacting, 15, what="the reply's compaction")
        if app.model.asked("compact"):
            break
    until(lambda: not agent._compacting, 15, what="the compaction's end")
    head = agent.dm_history[chat_key(app.workspace._main.conversation)[0]][0]
    assert head["role"] == "checkpoint" and head["plan"] == PLAN
    # The page's summary row keeps it too, for a start that builds the chat from the page's copy.
    assert compaction.page_mark(agent.memory_file.parent, app.workspace._main.conversation)["plan"] == PLAN
    assert _carries(turn("Go on", say("Renaming the videos.")).asked()[0])


def test_a_plan_unchanged_for_some_rounds_is_said_again_and_a_finished_one_never(turn, monkeypatch):
    monkeypatch.setattr(shell_tool, "PLAN_REMIND", 2)
    done = turn("Tidy my downloads", call("update_plan", steps=PLAN), call("schedule_list"), call("schedule_list"),
                say("Still at it."))
    asked = [_said(body) for body in done.asked()]
    assert [NOTE in said for said in asked] == [False, False, False, True]
    assert "2. [in_progress] Rename the videos" in asked[3].split(NOTE)[1]
    done = turn("Once more", call("update_plan", steps=DONE), call("schedule_list"), call("schedule_list"),
                say("All done."))
    assert not any(NOTE in _said(body) for body in done.asked())


@pytest.mark.parametrize("steps", [PLAN, DONE], ids=["unfinished", "finished"])
def test_the_plan_is_kept_with_the_reply_only_while_unfinished(app, turn, steps):
    turn("Tidy my downloads", call("update_plan", steps=steps), say("On it."))
    last = agent_of(app).dm_history[chat_key(app.workspace._main.conversation)[0]][-1]
    assert last.get("plan") == (PLAN if steps is PLAN else None)
