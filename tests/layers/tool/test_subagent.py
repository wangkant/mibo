"""subagent: a helper the reply model starts does its task in a context of its own and its report is the call's result
(engine/subagent.py). It works under the turn's system prompt with only the task to read, is offered no helper of its own,
and one that only reads is offered the reads alone and runs beside the round's other reads, while any other runs
alone. It meets the turn's gates: its step that needs the person's yes is asked in this chat, and a no given to it
holds for the rest of the turn."""
from __future__ import annotations

import asyncio
import json
import time

import pytest
from harness.folders import granted, recycle_in_place
from harness.model import call, say, text
from harness.page import measured

from mibo.engine import subagent
from mibo.engine.lookups import ChatLookups, within_s
from mibo.model import context, turns

# A reviewer that gives no answer, twice: the step is then asked of the person.
NO_REVIEW = (text("no decision"), text("no decision"))


@pytest.fixture
def folder(app, tmp_path, monkeypatch):
    """A folder granted to change in, holding old.txt; the Recycle Bin is a stand-in that deletes in place."""
    place = tmp_path / "work"
    place.mkdir()
    (place / "old.txt").write_text("old\n", encoding="utf-8")
    granted(app, place)
    recycle_in_place(monkeypatch)
    return place


def _named(body: dict) -> list[str]:
    return [t["function"]["name"] for t in body.get("tools") or []]


def test_a_helper_works_on_its_task_alone_and_its_report_is_the_result(app, turn, folder):
    task = f"List the files in {folder} and report their names."
    done = turn("看看 work 文件夹里有什么，派个子agent去", call(subagent.NAME, task=task, name="看文件夹"),  # copy: voice
                call("list_files", folder=str(folder)), say("The folder holds old.txt."), say("里面只有 old.txt。"))
    first, helper = done.asked()[:2]
    assert len(done.asked()) == 4
    # The turn's own system prompt, then the helper's part, and the task as its one message.
    assert helper["messages"][0]["content"] == first["messages"][0]["content"] + subagent.HELPER
    assert helper["messages"][1:] == [{"role": "user", "content": task}]
    # Not offered to it, up front or through find_tools, nor the chat's find card.
    for name in (subagent.NAME, "bring_find"):
        assert name not in _named(helper) and f"- {name}:" not in json.dumps(helper["tools"], ensure_ascii=False)
    started = next(c for c in done.calls() if c["name"] == subagent.NAME)
    assert done.result_of(started["id"]) == subagent.REPORT.format(name="看文件夹", report="The folder holds old.txt.")
    # Its steps are the turn's, under the reply.
    assert {"tool": "helper", "what": "看文件夹", "out": "", "status": "done"} in done.trace
    assert done.reply == "里面只有 old.txt。"


@pytest.mark.parametrize(("reads_only", "at_once"), [(True, 2), (False, 1)], ids=["reading", "acting"])
def test_helpers_that_only_read_run_side_by_side_and_others_one_after_another(app, turn, monkeypatch, reads_only,
                                                                              at_once):
    running, most = [0], [0]
    real = subagent.use

    async def counted(agent, args, lookups):
        running[0] += 1
        most[0] = max(most[0], running[0])
        # Long enough for a helper started beside it to have started too.
        await asyncio.sleep(0.3)
        try:
            return await real(agent, args, lookups)
        finally:
            running[0] -= 1
    monkeypatch.setattr(subagent, "use", counted)
    both = [call(subagent.NAME, task="Find the weather in Tokyo.", name="东京", reads_only=reads_only),
            call(subagent.NAME, task="Find the weather in Osaka.", name="大阪", reads_only=reads_only)]
    done = turn("东京和大阪天气怎么样", both, say("Sunny."), say("Sunny."), say("都是晴天。"))  # copy: voice
    assert most[0] == at_once
    helpers = done.asked()[1:3]
    if reads_only:
        assert all(set(_named(body)) <= {"web_search", "read_page", "pages_they_read", "search_past_chats", "look",
                                         "read_file", "list_files", "search_files"} for body in helpers)
    helped = [step["what"] for step in done.trace if step["tool"] == "helper"]
    # Helpers side by side are traced as each ends; one after another, in the model's order.
    assert (sorted(helped) if reads_only else helped) == ["东京", "大阪"]


def test_a_helpers_step_that_needs_their_yes_is_asked_in_the_chat_and_a_no_holds_for_the_turn(app, turn, folder):
    app.model.script(*NO_REVIEW, purpose="reviewer")
    delete = call("delete_files", paths=["old.txt"], folder=str(folder))
    done = turn("让子agent把 old.txt 删了", call(subagent.NAME, task=f"Delete old.txt in {folder}.", name="删文件"),  # copy: voice
                delete, say("They said no; old.txt stays."), delete, say("old.txt 留着。"), cards="no")
    # One question, asked of the person in this chat; the same step the turn makes after it is refused unasked.
    assert [(c["kind"], c["answer"]) for c in done.cards] == [("shell", "no")]
    assert (folder / "old.txt").exists()
    started = next(c for c in done.calls() if c["name"] == subagent.NAME)
    by_helper, by_turn = (c for c in done.calls() if c["name"] == "delete_files")
    assert subagent.REPORT.format(name="删文件", report="They said no; old.txt stays.") == done.result_of(started["id"])
    assert "already said no to this same step in this turn" in done.result_of(by_turn["id"])
    assert "already said no" not in done.result_of(by_helper["id"])
    assert [step["status"] for step in done.trace if step.get("tool") == "shell"] == ["declined", "declined"]


def test_a_result_too_large_for_the_window_names_a_helper_to_the_turn_and_none_to_a_helper(app, turn, tmp_path):
    app.model.window = 16384
    measured(app, context=16384)
    big = tmp_path / "big.txt"
    big.write_text("\n".join(f"{n:06d} " + "年度报告的一行内容" * 6 for n in range(1500)), encoding="utf-8")
    read = call("read_file", path=str(big))
    done = turn("让子agent读一下这个文件", call(subagent.NAME, task=f"Read {big} and report.", name="读文件",  # copy: voice
                                          reads_only=True),
                read, say("Numbered lines of a report."), read, say("是一份报告的逐行内容。"))
    by_helper, by_turn = (done.result_of(c["id"]) for c in done.calls() if c["name"] == "read_file")
    assert all("The whole result is in the file" in seen for seen in (by_helper, by_turn))
    assert context.SPILL_HELPER not in by_helper and context.SPILL_HELPER in by_turn


def test_the_reply_model_is_told_when_to_hand_work_on_and_what_to_do_when_a_tool_fails(app, turn):
    system = turn("What is two and two?", say("Four.")).asked()[0]["messages"][0]["content"]
    # A failed call: its error chooses the next way, an identical one waits for a change, and what is left is said.
    for line in ("let its error choose the next way", "repeat an identical call only after a relevant change",
                 "what was done and where, what was not and why"):
        assert line in system, line
    offered = subagent.TOOL["function"]["description"]
    for line in ("Handle straightforward work yourself.", "reuse a suitable one by name",
                 "a focused goal, the context it needs and a way to check its result",
                 "verify its report before using it", "The same permissions apply."):
        assert line in offered, line


async def test_the_time_a_helper_waits_on_the_person_or_a_command_is_not_the_turns_while_it_still_waits():
    lookups = ChatLookups()
    token = turns.chat_lookups.set(lookups)
    try:
        async def left() -> float:
            """What the turn has left, as its model calls read it."""
            return turns._time_left.get()()

        async def ended() -> float:
            lookups.merge(helper, "done")
            return await left()
        helper = lookups.helper("Builder", reads_only=False)
        helper.away_since = time.monotonic() - 600
        limit = within_s(lookups.sets) + 600
        assert await turns.within_turn_budget(left(), 1) > limit
        # Counted once when it ends.
        helper.away_s, helper.away_since = helper.away(), None
        assert limit < await turns.within_turn_budget(ended(), 1) < limit + 300
    finally:
        turns.chat_lookups.reset(token)


def test_a_step_of_the_turns_own_that_ends_while_a_helper_waits_does_not_count_the_helpers_time_twice():
    lookups = ChatLookups()
    helper = lookups.helper("Reader", reads_only=True)
    helper.away_since = lookups.away_since = time.monotonic() - 600
    # The turn's own read ends as every such step does.
    lookups.away_s, lookups.away_since = lookups.away(), None
    assert 1200 <= lookups.waited() < 1300
    helper.away_s, helper.away_since = helper.away(), None
    lookups.merge(helper, "done")
    assert 1200 <= lookups.waited() < 1300
