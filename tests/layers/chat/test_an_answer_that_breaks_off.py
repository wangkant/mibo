"""An answer that ends before it is done. Cut off at its length limit, it is gone on from where it stopped, so nothing is
written twice and nothing is lost; still cut after that, or when the service fails on the way, what was written is the
reply and the chat says it is not whole. A stream that ends before anything says so is a broken connection, not an
answer, and a service that never says so is taken at its word."""
from __future__ import annotations

import os
from pathlib import Path

import pytest
from harness.app import App, quiet_start
from harness.model import broken, call, cut, fail, say, text
from harness.turn import run_turn

from mibo.engine import loop
from mibo.model import llm

ONE = "The tide pools of the north shore fill at high water and empty again by the "
TWO = "evening, when the crabs come out. "
THREE = "Bring boots."
HEAD = "| Beach | High water | Low water |\n|---|---|---|\n"
LONG = " ".join(f"On day {n} the pools of the north shore fill at high water." for n in range(6)) + " On day "


@pytest.fixture
def again(model, monkeypatch):
    """The app, asking a failed model call once more, at once."""
    quiet_start(monkeypatch)
    monkeypatch.setattr(llm, "_RETRY_FIRST_S", 0.0)
    served = App(Path(os.environ["AGENT_HOME"]), model, LLM_MAX_RETRIES="1").open()
    yield served
    served.close()


def test_an_answer_cut_off_at_its_length_limit_is_gone_on_from_where_it_stopped(turn):
    done = turn("Tell me of the tide pools", cut(ONE), cut(TWO), say(THREE))
    assert (done.status, done.reply) == (200, ONE + TWO + THREE)
    assert "short" not in done.entries[-1]
    first, second, third = done.asked()
    # The same request goes on, so its beginning is read from the service's cache, with the room it had.
    assert second["messages"][:len(first["messages"])] == first["messages"]
    assert [m["content"] for m in third["messages"][len(first["messages"]):]] == [ONE, loop.GO_ON, TWO, loop.GO_ON]
    assert first["max_tokens"] == second["max_tokens"] == third["max_tokens"]


@pytest.mark.parametrize("more, reply", [
    ("empty again by the evening, when the crabs come out.", ONE + "evening, when the crabs come out."),
    ("evening.", ONE + "evening."),
], ids=["its last words again", "from where it stopped"])
def test_words_written_again_at_the_seam_are_said_once(turn, more, reply):
    assert turn("Tell me of the tide pools", cut(ONE), say(more)).reply == reply


def test_an_answer_begun_anew_takes_the_place_of_the_one_cut_off(turn):
    assert turn("Tell me of the tide pools", cut(LONG), say(LONG + "7 they stay dry.")).reply == LONG + "7 they stay dry."


def test_a_heading_written_again_over_the_rows_that_follow_costs_no_row(turn):
    done = turn("List the tides", cut(HEAD + "| North | 6:10 | 12:20 |\n"), say(HEAD + "| South | 6:40 | 12:50 |"))
    assert "| North | 6:10 | 12:20 |" in done.reply and done.reply.endswith("| South | 6:40 | 12:50 |")


def test_an_answer_cut_off_in_reasoning_written_into_it_has_no_words_to_go_on_from(turn):
    # A local model whose server reads no reasoning out of its words (Qwen3, DeepSeek-R1).
    done = turn("Tell me of the tide pools", cut("<think>The tides come first"), say("<think>So</think>" + THREE))
    assert done.reply == THREE and "short" not in done.entries[-1]
    first, again = done.asked()
    # Asked once more with more room, not to go on.
    assert again["messages"] == first["messages"] and again["max_tokens"] > first["max_tokens"]
    done = turn("And now?", cut("<think>The tides"), cut("<think>The tides come first, then"), say(THREE))
    assert done.reply == THREE and not any("<think>" in str(m["content"]) for m in done.asked()[-1]["messages"])


def test_an_answer_still_cut_after_three_more_is_marked_and_the_model_knows(app, turn):
    done = turn("Write it all down", *[cut(f"Part {n}. ") for n in range(4)])
    assert done.reply == "Part 0. Part 1. Part 2. Part 3." and done.entries[-1]["short"] is True
    after = turn("Continue", say("Part 4."))
    (kept,) = [m["content"] for m in after.asked()[0]["messages"] if m["role"] == "assistant"]
    assert kept.startswith(done.reply) and "length limit" in kept
    assert "short" not in after.entries[-1]


def test_what_was_written_stays_when_the_service_fails_on_the_way(turn):
    done = turn("Tell me of the tide pools", cut(ONE), fail(500))
    assert done.reply == ONE.strip() and done.entries[-1]["short"] is True


def test_an_answer_that_goes_on_with_a_call_is_a_step_like_any_other(turn):
    done = turn("Plan the weekend", cut("First I will write a "), [text("plan."), call("update_plan", steps=[
        {"step": "pick a beach", "status": "in_progress"}])], say("The beach is picked."))
    assert done.reply == "The beach is picked." and [step["tool"] for step in done.trace] == ["plan"]


def test_an_answer_of_an_endpoint_without_tool_calls_is_gone_on_from_too(turn):
    no_tools = {"error": {"message": "this model does not support tools"}}
    done = turn("Tell me of the tide pools", fail(400, no_tools), fail(400, no_tools), cut(ONE), say(TWO))
    assert done.reply == (ONE + TWO).strip()


def test_a_stream_that_ends_before_the_answer_does_is_asked_for_again(again):
    run_turn(again, "hi", say("Hi."))
    done = run_turn(again, "Tell me of the tide pools", broken("The tide pools of the"), say(ONE + "evening."))
    assert done.reply == ONE + "evening." and len(done.asked()) == 2


def test_a_service_that_never_says_an_answer_has_ended_is_taken_at_its_word(again):
    done = run_turn(again, "hello", broken("Hi."), broken("Hi there."))
    assert (done.status, done.reply) == (200, "Hi there.")
    assert run_turn(again, "and now?", broken("Still here.")).reply == "Still here."
