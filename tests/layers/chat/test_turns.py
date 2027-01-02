"""A turn of the person's chat, whole, through the page: what the model is sent, what comes back and is kept,
what a failure leaves, and the lines the app adds to the turn."""
from __future__ import annotations

import asyncio
import dataclasses
import json
import os
import time
from pathlib import Path

import pytest
from harness.app import App, quiet_start
from harness.model import call, fail, say, think
from harness.turn import run_turn
from harness.wait import until

from mibo import toolcounts
from mibo.config.prompts import PersonaStyle, dm_style_guide
from mibo.engine import decision, dm, lookups, loop, prompt, schedule_tool
from mibo.model import abilities, turnctx, turns
from mibo.model.endpoints import chat_completions_url
from mibo.recall import pastchats
from mibo.text.textproc import USER_DATA_CLOSE, USER_DATA_OPEN, ReplyStyle

DAY = 86400.0


class _Later:
    """The time module, `ahead` seconds on: what the chat stamps on the lines it keeps."""

    def __init__(self, ahead: float) -> None:
        self.ahead = ahead

    def time(self) -> float:
        return time.time() + self.ahead

    def __getattr__(self, name: str):
        return getattr(time, name)


def _abilities(app, **rec) -> None:
    """The model's ability record, as the start's measure writes it."""
    url = chat_completions_url(app.model.url)
    path = app.home / "runtime" / abilities.FILE
    data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    data.setdefault("models", {})[abilities.key_of(url, "scripted")] = rec
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def _context(body: dict) -> str:
    """The last message's text: the turn's context and the person's words after it."""
    return body["messages"][-1]["content"]


def test_a_hello_is_one_plain_request_and_its_answer_is_said(turn):
    done = turn("hello", say("hey, you."))
    (body,) = done.asked()
    assert body["tool_choice"] == "auto" and body["tools"] and "response_format" not in body
    assert (done.status, done.reply) == (200, "hey, you.")
    # A model with no reasoning on record is not asked to reason.
    assert "reasoning_effort" not in body and (body.get("thinking") or {}).get("type") != "enabled"


def test_turns_go_as_role_and_content_and_a_pause_goes_in_the_turn_context(turn, monkeypatch):
    turn("see you tomorrow", say("bye"))
    # Only the chat's stamps move: on the harness clock two days on, the memory fold would see a new day and run.
    monkeypatch.setattr(dm, "time", _Later(2 * DAY))
    done = turn("back again", say("welcome back"))
    messages = done.asked()[0]["messages"]
    assert all(set(m) == {"role", "content"} for m in messages)
    assert "The message before this one came 2 days earlier." in _context(done.asked()[0])
    assert not any("earlier" in m["content"] for m in messages[1:-1])


def test_a_short_pause_is_not_said(turn):
    turn("one", say("ok"))
    done = turn("two", say("ok"))
    assert "[Pause]" not in _context(done.asked()[0])


def test_their_words_follow_the_end_of_its_last_reply_and_each_step_says_how_long_ago(turn, monkeypatch):
    turn("找找上次聊公园的记录", call(pastchats.NAME, query="公园"), say("找到了两条：银杏和小面。"))  # copy: voice
    # The chat's stamps alone, as above: two hours on the harness clock cross midnight late in the day.
    monkeypatch.setattr(dm, "time", _Later(2 * 3600))
    back = turn("你好", say("你好。\n\n这么晚还醒着——刚才说的银杏那条看了吗？")).asked()[0]  # copy: voice
    short = turn("哪一个", say("银杏那条。")).asked()[0]  # copy: voice
    # Back after two hours: the pause, then the end of its last reply, just before their words.
    assert _context(back).endswith(f"[Pause] The message before this one came 2 hours earlier.\n\n"
                                   f"{prompt._LAST_SAID_HEAD}找到了两条：银杏和小面。\n\n{USER_DATA_OPEN}你好{USER_DATA_CLOSE}")
    # A short answer comes right after the question it answers, past the steps and the lists of the context; the
    # steps of two hours back say so.
    assert _context(short).endswith(f"\n\n{prompt._LAST_SAID_HEAD}你好。 这么晚还醒着——刚才说的银杏那条看了吗？\n\n"
                                    f"{USER_DATA_OPEN}哪一个{USER_DATA_CLOSE}")
    # The search is in the history with its result, so no step line repeats it.
    assert "[Steps behind" not in _context(short) and "[Pause]" not in _context(short)
    assert [c["function"]["name"] for m in short["messages"] for c in m.get("tool_calls") or []] == [pastchats.NAME]
    # The turns before theirs are sent as the turn before sent them, byte for byte: the cached prefix holds.
    assert short["messages"][:len(back["messages"]) - 1] == back["messages"][:-1]


def test_a_picture_it_cannot_see_is_named_as_unseen(turn):
    bare = turn("[image]", say("I can't see that one; can you type what it shows?"))
    notes = [line for line in _context(bare.asked()[0]).splitlines() if "**can't see**" in line]
    assert len(notes) == 1 and "PASS" not in notes[0]
    asked = turn("what is this [image]", say("I can't see the picture."))
    assert "a picture ([image]) that you can't see" in _context(asked.asked()[0])
    assert "a bare [image]" in asked.asked()[0]["messages"][0]["content"]


def test_a_model_measured_to_think_is_asked_to_at_the_standard_level_and_its_reasoning_goes_back(app, turn):
    _abilities(app, thinking="yes", context=400_000, thinking_detail={"param": "reasoning_effort", "reasons": True})
    done = turn("what is 17 times 23?", [think("17 x 23 = 391"), say("391.")])
    (body,) = done.asked()
    assert body["reasoning_effort"] == "medium"
    # Room for the answer from the context window (an eighth, at most 32768), and the thinking on top.
    assert body["max_tokens"] == 32768 + abilities.LEVELS["standard"][1]
    assert done.reply == "391."


def test_what_was_said_during_an_outage_waits_whole_for_the_next_turn(turn):
    lines = [f"line {n} of what happened" for n in range(5)]
    failed = [turn(line, fail(500)) for line in lines]
    assert [t.status for t in failed] == [502] * 5 and all(t.reply == "" for t in failed)
    done = turn("hello?", say("sorry, I'm back"))
    assert "\n".join([*lines, "hello?"]) in _context(done.asked()[0])
    assert done.reply == "sorry, I'm back"


def test_an_answer_with_no_words_is_asked_again_without_tools_and_the_turn_ends_in_words(turn):
    done = turn("hello", say(""), say("Hello again."))
    first, second = done.asked()
    assert first["tools"] and "tools" not in second
    assert (done.status, done.reply) == (200, "Hello again.")
    # No words twice: the failure line, and their words wait for the next turn.
    silent = turn("are you there?", say(""), say(""))
    assert (silent.status, silent.reply) == (502, "")
    assert "are you there?\nstill there?" in _context(turn("still there?", say("Yes.")).asked()[0])


@pytest.fixture
def hurried(model, monkeypatch):
    """The app with one second for a model answer and the least tool time two rounds need, where schedule_edit
    stands in for a command that runs past the turn's whole time, and a search of past chats never ends either."""
    quiet_start(monkeypatch)
    monkeypatch.setattr(lookups, "WITHIN_S", 6.0)
    real = schedule_tool.use

    async def use(agent, called, lookups):
        if called["name"] == "schedule_edit":
            await asyncio.Event().wait()
        return await real(agent, called, lookups)

    async def search(agent, args, lookups):
        await asyncio.Event().wait()

    monkeypatch.setattr(schedule_tool, "use", use)
    monkeypatch.setattr(pastchats, "use", search)
    served = App(Path(os.environ["AGENT_HOME"]), model, LLM_MAX_RETRIES="0", LLM_TIMEOUT_S="1").open()
    yield served
    served.close()


def test_out_of_time_with_nothing_done_the_failure_line_is_said_and_the_words_wait(hurried):
    late = run_turn(hurried, "what did we say of the park", call(pastchats.NAME, query="park"))
    assert (late.status, late.reply) == (502, "")
    # The chat is free again, and the words come with the next turn.
    done = run_turn(hurried, "hello?", say("Sorry, that took too long."))
    assert "what did we say of the park\nhello?" in _context(done.asked()[0])
    assert done.reply == "Sorry, that took too long."


def test_out_of_time_in_its_first_act_the_reply_says_that_it_may_have_been_done(hurried):
    done = run_turn(hurried, "pause my morning task", call("schedule_edit", id="t1", action="pause"),
                    say("The pause may have been made; I can check."))
    assert (done.status, done.reply) == (200, "The pause may have been made; I can check.")
    assert loop.OUTCOME_UNKNOWN in json.dumps(done.asked()[-1]["messages"], ensure_ascii=False)


def test_out_of_time_after_calls_were_made_the_reply_says_what_was_done(hurried):
    done = run_turn(hurried, "show my tasks, then pause the morning one", call("schedule_list"),
                    call("schedule_edit", id="t1", action="pause"), say("I listed them; the pause did not finish."))
    assert (done.status, done.reply) == (200, "I listed them; the pause did not finish.")
    last = done.asked()[-1]
    # The last call reads what the first call returned, and that the second may have been done.
    said = json.dumps(last["messages"], ensure_ascii=False)
    assert "tools" not in last and "ran out" in _context(last) and "[called schedule_list" in said
    assert loop.OUTCOME_UNKNOWN in said


def test_the_page_waits_past_every_limit_the_turn_sets_itself(hurried):
    # One second a model call and six of tool time (`hurried`): the tools' time and the answer's, then the one last
    # call that says what was done once those ran out.
    inner = lookups.WITHIN_S + 1 * turns._TURN_BUDGET_CALLS + 1
    assert turns.budget_s(1.0) == inner
    assert hurried.get("/api/state").json()["turnS"] == hurried.workspace.turn_s() > inner


def test_an_empty_task_list_says_it_is_the_apps_own_and_shows_nothing_of_their_accounts(turn):
    done = turn("is anyone posting to my account for me", call("schedule_list"), say("No task of mine does."))
    sent = json.dumps(done.asked()[-1]["messages"], ensure_ascii=False)
    assert "this app keeps no scheduled tasks" in sent and "takes a look at the account itself" in sent


def test_each_tools_calls_are_counted_on_this_computer_by_name_and_never_by_what_they_carried(app, turn):
    turn("show my tasks twice", call("schedule_list"), call("schedule_list"), call("schedule_edit", id=7),
         call("no_such_tool"), say("Here they are."))
    path = app.home / "runtime" / toolcounts.FILE
    until(path.is_file, 5, 0.1, "the counts")
    (day,) = json.loads(path.read_text(encoding="utf-8"))["days"].values()
    (tools,) = day.values()
    assert tools["schedule_list"]["calls"] == 2 and tools["schedule_list"]["repeated"] == 1
    assert tools["schedule_edit"]["invalid"] == 1 and tools["(unknown)"]["unknown"] == 1
    assert "show my tasks" not in path.read_text(encoding="utf-8")


def test_no_card_comes_before_a_reply(app, turn):
    done = turn("can you help me write a cover letter?", say("Sure. Who is it for?"))
    assert done.reply == "Sure. Who is it for?" and not done.cards
    assert all("skill_offer" not in entry for entry in done.entries)
    assert app.post("/api/skills/offer", {}).status_code == 404


def test_a_line_a_module_adds_reaches_the_turn_context(turn, monkeypatch):
    monkeypatch.setattr(turnctx, "_PROVIDERS", [])
    turnctx.register(lambda said, chat, window: [f"[Weather] Rain all day where they are ({len(said)} characters said)."])
    done = turn("hi", say("hi"))
    # Last in the turn context, just before the person's words.
    assert _context(done.asked()[0]).endswith("[Weather] Rain all day where they are (2 characters said).\n\n"
                                              f"{USER_DATA_OPEN}hi{USER_DATA_CLOSE}")


@pytest.mark.parametrize("raw,is_pass", [
    ("PASS", True), ("pass.", True), (" PASS ", True), ("**PASS**", True),
    ("Pass auf dich auf", False), ("pass lol, my voice is cursed", False), ("Pass, not for me", False),
    ("pass the salt", False),
])
def test_only_the_bare_word_pass_lets_a_follow_up_say_nothing(raw, is_pass):
    assert decision.is_pass_sentinel(raw) is is_pass


def test_a_cards_emoji_choice_and_length_reach_the_guide():
    style = PersonaStyle()
    assert "- No emoji, no kaomoji" in dm_style_guide(style, ReplyStyle())
    assert "stay under" not in dm_style_guide(style, ReplyStyle())
    emoji = dm_style_guide(style, ReplyStyle(allow_emoji=True))
    assert "- Emoji only as this character uses them" in emoji and "- No emoji" not in emoji
    short = dm_style_guide(style, dataclasses.replace(ReplyStyle(), max_chars=120))
    assert ("In small talk stay under 120 characters; code, lists and the answer to a real question are not "
            "counted") in short


def test_a_message_sent_to_operate_the_computer_tells_the_model_to_do_it_with_the_computers_tools():
    assert prompt._choices_note() == ""
    token = turns.current_turn.set(turns.Turn(["computer"]))
    try:
        note = prompt._choices_note()
    finally:
        turns.current_turn.reset(token)
    assert note.startswith("[Asked for with their last message] They chose \"operate the computer\" for it")
    assert "do it with those tools in this reply" in note
