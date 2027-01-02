"""A fault of the app's own in a turn. The blocks of the turn's context that are beside the message (their memory,
their earlier chats, the day; the finds are in recommend/test_finds_in_chat.py) are read from data kept over many
versions: when one cannot be built the turn is answered without it, as it is with memory paused, and the log says
where it failed. A fault anywhere else in the turn leaves the message unanswered with a line of its own, which
names the app; the line that names the key, the balance and the network is for a model that did not answer. Once the
turn has made calls, a failed answer is asked for once more from what was done, and failing that the turn is kept
with what was done (a scheduled run's failure is left to its own retry); a message sent again is read once, words
that waited and were then answered do not come back after a restart, and a step after a kept reply that fails leaves
the reply."""
from __future__ import annotations

import json
import os
import time
from datetime import date, timedelta
from pathlib import Path

import httpx2 as httpx
import openai
import pytest
from harness.app import App
from harness.character import agent_of
from harness.model import call, drop, fail, say
from harness.turn import run_turn
from harness.wait import until

from mibo import guards
from mibo.engine import dm, lookups, loop, schedule_tool, search
from mibo.engine.retrieval import Retrieval
from mibo.feed import today
from mibo.model import turnctx, turns
from mibo.model.llm import ProviderError, home_only
from mibo.panels.schedule import Board
from mibo.recall import pastchats
from mibo.recall.memory import Memory
from mibo.text import i18n

# "tomorrow at 9am", as the model gives its rule.
TOMORROW_NINE = {"repeat": "once", "at": f"{date.today() + timedelta(days=1)} 09:00"}


@pytest.fixture(autouse=True)
def no_wait(monkeypatch):
    """A service that failed mid-turn is not waited for, unless the test says so."""
    monkeypatch.setattr(loop, "UNREACHED_S", 0.0)


def _broken(*args, **kwargs):
    raise KeyError("src:ted-talks")


@pytest.mark.parametrize("what, owner, name", [
    ("memory", Retrieval, "_person_block"),
    ("past chats", Retrieval, "_past_block"),
    ("day", today, "Day"),
    ("day", today.Day, "fill"),
])
def test_a_block_beside_the_message_that_cannot_be_built_is_left_out_and_the_message_is_answered(
        turn, monkeypatch, caplog, what, owner, name):
    monkeypatch.setattr(owner, name, _broken)
    with caplog.at_level("WARNING", logger="agent"):
        done = turn("what shall we cook tonight?", say("Noodles."))
    assert done.status == 200 and done.reply == "Noodles."
    assert f"the turn's {what} could not be built" in caplog.text and "KeyError: 'src:ted-talks'" in caplog.text
    assert "the turn failed" not in caplog.text and "model call failed" not in caplog.text


def _failure(app, text: str) -> tuple:
    answer = app.post("/api/chat", {"text": text, "chat": "main", "attachments": []}, timeout=300)
    return answer.status_code, answer.json(), app.get("/api/chat/history").json()["messages"][-1].get("failed")


def test_a_fault_of_the_apps_own_is_reported_as_the_apps_and_a_model_that_fails_as_the_models(
        app, turn, monkeypatch, caplog):
    with monkeypatch.context() as broken, caplog.at_level("WARNING", logger="agent"):
        broken.setattr(turnctx, "lines", _broken)
        assert _failure(app, "hello") == (502, {"error": "app_failed"}, "app_failed")
    assert "the turn failed in the app: KeyError('src:ted-talks')" in caplog.text and "Traceback" in caplog.text
    assert "model call failed" not in caplog.text
    # The same message, sent again once the fault is gone, is answered.
    assert turn("hello", say("Hi.")).reply == "Hi."
    app.model.script(fail(500))
    assert _failure(app, "and now?") == (502, {"error": "model_down"}, "model_down")
    assert "model call failed" in caplog.text


_PLAN = call("update_plan", steps=[{"step": "pick a beach", "status": "in_progress"}])


def _said(body: dict) -> str:
    return json.dumps(body["messages"], ensure_ascii=False)


def test_an_answer_that_fails_after_a_call_is_asked_once_more_for_what_was_done(turn):
    done = turn("Plan the weekend", _PLAN, fail(500), say("I picked a beach; the rest is open."))
    assert (done.status, done.reply) == (200, "I picked a beach; the rest is open.")
    last = done.asked()[-1]
    assert "tools" not in last and loop.ANSWER_NOW in last["messages"][-1]["content"]
    assert "an error cut off your work on this message" in last["messages"][-1]["content"]
    # What its calls returned is with it.
    assert "Plan kept (0 of 1 done)" in _said(last)


def test_when_that_fails_too_the_turn_is_kept_with_what_was_done_and_its_words_wait_no_more(turn):
    done = turn("Plan the weekend", _PLAN, fail(500), fail(500))
    assert (done.status, done.reply) == (200, i18n.t("chat.unfinishedDone", "en"))
    assert [e["line"] for e in done.entries[-1]["activity"]] == ["update_plan"]
    after = turn("and the food?", say("Sandwiches."))
    said = _said(after.asked()[0])
    assert said.count("Plan the weekend") == 1 and "Plan the weekend\\nand the food?" not in said
    # Kept once as the turn's reply, its call's result kept with it.
    earlier = after.asked()[0]["messages"][:-1]
    assert sum("could not be finished" in str(m["content"]) for m in earlier) == 1 and "update_plan (ok)" in said
    assert "Plan kept (0 of 1 done)" in said and "their results are not with you now" not in said


def test_a_call_that_may_have_acted_is_kept_as_of_unknown_outcome(turn, monkeypatch):
    async def use(agent, called, lookups):
        raise OSError("disk full")

    monkeypatch.setattr(schedule_tool, "use", use)
    turn("pause my morning task", call("schedule_edit", id="t1", action="pause"), fail(500), fail(500))
    said = _said(turn("did it pause?", say("I cannot tell yet.")).asked()[0])
    assert "schedule_edit: t1 (outcome unknown)" in said


def test_a_scheduled_run_that_fails_after_its_calls_is_left_to_its_own_retry(app):
    # The Board runs it again later unless it acted (panels/schedule.py), so its turn makes no call of its own and
    # keeps nothing.
    (task,) = app.post("/api/schedule", {"action": "create", "fields": {
        "title": "Tides", "kind": "task", "request": "Look up what we said about tides",
        "when": "tomorrow at 9am", "rule": TOMORROW_NINE}}).json()["tasks"]
    app.model.script(call(pastchats.NAME, query="tides"), fail(500))
    app.post("/api/schedule", {"action": "run", "id": task["id"]})
    row = until(lambda: (r := app.get("/api/schedule").json()["tasks"][0])["runs"] and r, 30, 0.05, "the run")
    app.model.check()
    assert app.model.left() == 0 and row["runs"][0]["state"] == "retry" and row["retry"]
    held = agent_of(app).dm_history
    assert "could not be finished" not in json.dumps(held, ensure_ascii=False)


def test_a_scheduled_run_that_acted_and_failed_is_said_as_not_run_again(app, monkeypatch):
    board, failed = app.workspace.schedule, Board._failed

    async def acted(self, *args):
        self.acted.append({"inside": True, "site": "example.com", "does": "posted an update", "to": ""})
        await failed(self, *args)
    monkeypatch.setattr(Board, "_failed", acted)
    (task,) = app.post("/api/schedule", {"action": "create", "fields": {
        "title": "Tides", "kind": "task", "request": "Look up what we said about tides",
        "when": "tomorrow at 9am", "rule": TOMORROW_NINE}}).json()["tasks"]
    app.model.script(fail(500))
    app.post("/api/schedule", {"action": "run", "id": task["id"]})
    row = until(lambda: (r := app.get("/api/schedule").json()["tasks"][0])["runs"] and r, 30, 0.05, "the run")
    assert row["runs"][0]["state"] == "failed" and not row.get("retry")
    said = app.workspace.history()["messages"][-1]["text"]
    assert said.startswith(i18n.t("panels.schedule.lines.acted", board.ui(), title="Tides")) and "example.com" in said


@pytest.mark.parametrize("status", [401, 402])
def test_a_key_or_an_account_that_fails_after_a_call_gets_no_further_call(turn, status):
    done = turn("Plan the weekend", _PLAN, fail(status))
    assert len(done.asked()) == 2 and done.reply == i18n.t("chat.unfinishedDone", "en")


def test_a_message_sent_again_reaches_the_model_once(app):
    app.model.script(fail(500))
    assert _failure(app, "Book a table for two") == (502, {"error": "model_down"}, "model_down")
    failed = app.get("/api/chat/history").json()["messages"][-1]["seq"]
    app.model.script(say("Booked."))
    seen = len(app.model.requests)
    answer = app.post("/api/chat", {"text": "Book a table for two", "chat": "main", "attachments": [],
                                    "retry": failed}, timeout=300)
    assert answer.json()["reply"] == "Booked."
    (body,) = [r["body"] for r in app.model.requests[seen:] if r.get("purpose") == "reply"]
    assert _said(body).count("Book a table for two") == 1


def test_words_that_waited_and_were_answered_do_not_come_back_after_a_restart(app, model):
    app.model.script(fail(500))
    assert _failure(app, "Book a table for two")[0] == 502
    app.model.script(say("Booked."))
    answer = app.post("/api/chat", {"text": "For eight tonight", "chat": "main", "attachments": []}, timeout=300)
    assert answer.json()["reply"] == "Booked."
    app.close()
    (kept,) = app.home.rglob("recent.json")
    assert not any(entry.get("unanswered") for entry in json.loads(kept.read_text(encoding="utf-8"))["convs"].values())
    again = App(Path(os.environ["AGENT_HOME"]), model, LLM_MAX_RETRIES="0").open()
    try:
        done = run_turn(again, "Thanks", say("Enjoy."))
        newest = done.asked()[0]["messages"][-1]["content"]
        assert "Thanks" in json.dumps(newest) and "Book a table" not in json.dumps(newest)
    finally:
        again.close()


def test_a_step_after_the_reply_that_fails_leaves_the_reply_said_and_kept(turn, app, monkeypatch, caplog):
    def broken(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(Memory, "_person_turn", broken)
    with caplog.at_level("WARNING", logger="agent"):
        done = turn("what shall we cook tonight?", say("Noodles."))
    assert (done.status, done.reply) == (200, "Noodles.")
    assert "after the reply, the person's store failed" in caplog.text and "OSError: disk full" in caplog.text
    assert not app.get("/api/chat/history").json()["messages"][-2].get("failed")


def test_a_follow_up_that_failed_is_tried_once_more_that_day_and_one_that_was_asked_is_not():
    import asyncio as aio
    from collections import defaultdict
    from datetime import timezone
    from types import SimpleNamespace

    from mibo.engine import followup
    asked: list[str] = []
    answers = [RuntimeError("down"), RuntimeError("down"), "How did the interview go?"]

    async def chat(history, pkey, follow_up):
        asked.append(follow_up)
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def agent() -> SimpleNamespace:
        store = SimpleNamespace(on=True, data={"followed_day": ""}, mark_asked=lambda plan, now: None)
        return SimpleNamespace(
            enabled=True, person_store=store, _prompt_tz=lambda: timezone.utc, turn_locks=defaultdict(aio.Lock),
            _follow_up_plan=lambda today, evening=True: {"due": "2026-12-03", "text": "an interview"},
            last_dm_activity_at={}, _save_person=lambda: None, _wake=lambda pkey: None, dm_history={},
            llm_timeout_s=60.0, _chat_dm=chat, _next_seq=lambda pkey: 1, _follow_failed=None,
            output_filter=SimpleNamespace(apply=lambda reply: reply),
            _commit_dm_history=lambda user_id, pkey, rows: None, holding=lambda: False)

    one = agent()
    run = lambda: aio.run(followup.FollowUp.follow_up(one, 1_800_000_000.0, ["main"]))  # noqa: E731
    # Two failed tries spend the day; a third tick asks nothing.
    assert run() is None and one.person_store.data["followed_day"] == ""
    assert run() is None and one.person_store.data["followed_day"] != ""
    assert run() is None and len(asked) == 2
    # Asked: the day is spent at once.
    other = agent()
    said = aio.run(followup.FollowUp.follow_up(other, 1_800_000_000.0, ["main"]))
    assert said[1] == "How did the interview go?" and other.person_store.data["followed_day"] != ""
    # None while a conversation deleted on the page waits for its undo (workspace.delete_talk): its turns may hold it.
    held = agent()
    held.holding = lambda: True
    assert aio.run(followup.FollowUp.follow_up(held, 1_800_000_000.0, ["main"])) is None and len(asked) == 3


def test_a_service_out_of_reach_mid_turn_is_asked_again_until_it_answers_and_the_turn_goes_on(turn, monkeypatch):
    monkeypatch.setattr(loop, "UNREACHED_S", 120.0)
    monkeypatch.setattr(loop, "_RETRY_FIRST_S", 0.0)
    shown, real = [], loop.ChatLookups.doing
    monkeypatch.setattr(loop.ChatLookups, "doing",
                        lambda self, tool, *args, **kwargs: (shown.append(tool), real(self, tool, *args, **kwargs))[1])
    done = turn("Plan the weekend", _PLAN, drop(), fail(503), drop(), call("update_plan", steps=[
        {"step": "pick a beach", "status": "completed"}]), say("The beach is picked."))
    assert (done.status, done.reply) == (200, "The beach is picked.")
    # The same request each time, the call's result in it, and the waiting row says what is waited for.
    asked = done.asked()
    assert all(b["tools"] and "Plan kept" in _said(b) for b in asked[1:])
    assert shown.count("reconnect") == 3


def test_a_service_out_of_reach_before_any_call_is_not_waited_for(app, monkeypatch):
    monkeypatch.setattr(loop, "UNREACHED_S", 120.0)
    monkeypatch.setattr(loop, "_RETRY_FIRST_S", 0.0)
    app.model.script(fail(503))
    assert _failure(app, "hello") == (502, {"error": "model_down"}, "model_down")


def test_only_a_service_out_of_reach_is_worth_the_wait():
    asked = httpx.Request("POST", "http://127.0.0.1/v1")

    def status(code: int) -> openai.APIStatusError:
        return openai.APIStatusError("no", response=httpx.Response(code, request=asked), body=None)
    assert all(map(loop._unreached, [openai.APIConnectionError(request=asked), status(502),
                                     ProviderError({"error": {"code": 503}})]))
    # A relay that answers an empty account with a 500 is not one that comes back.
    spent = ProviderError({"error": {"code": 500, "message": "insufficient quota"}})
    assert not any(map(loop._unreached, [openai.APITimeoutError(request=asked), status(401), status(429), spent,
                                         ProviderError({"error": {"message": "?"}}), ValueError()]))


def test_the_last_call_of_a_turn_that_holds_a_windows_picture_stays_with_its_service(app, turn, monkeypatch):
    held, agent = [], agent_of(app)
    real = agent.models.ask

    async def ask(*args, **kwargs):
        held.append(home_only.get())
        return await real(*args, **kwargs)
    monkeypatch.setattr(agent.models, "ask", ask)

    async def use(agent, called, lookups):
        lookups.pictures.append("data:image/jpeg;base64,/9j/4AAQ")
        return "(looked)"
    monkeypatch.setattr(schedule_tool, "use", use)
    turn("What is on it?", call("schedule_list"), fail(500), say("A chart."))
    turn("And the plan?", _PLAN, fail(500), say("One step."))
    assert held == [True, False] and home_only.get() is False


@pytest.mark.parametrize("placed", [guards.FULL, guards.LEAN])
def test_a_scheduled_run_near_its_limit_answers_from_what_it_has(app, monkeypatch, placed):
    monkeypatch.setattr(guards, "resolve", lambda *args, **kwargs: placed)

    async def searched(agent, name, args, lookups):
        # An hour of reading.
        lookups.most -= 3600
        return "High water is at 06:12."
    monkeypatch.setattr(search, "web_tool", searched)
    (task,) = app.post("/api/schedule", {"action": "create", "fields": {
        "title": "Tides", "kind": "task", "request": "Look up the tides of every harbour",
        "when": "tomorrow at 9am", "rule": TOMORROW_NINE}}).json()["tasks"]
    app.model.script(call("web_search", query="tides"), say("High water is at 06:12; the rest is not read."))
    app.post("/api/schedule", {"action": "run", "id": task["id"]})
    row = until(lambda: (r := app.get("/api/schedule").json()["tasks"][0])["runs"] and r, 30, 0.05, "the run")
    app.model.check()
    assert row["runs"][0]["state"] == "done"
    last = app.model.asked()[-1]["body"]
    assert (last["tool_choice"], last["messages"][-1]["content"]) == ("none", loop.ANSWER_NOW)


@pytest.fixture
def run_with_left(app, monkeypatch):
    """Runs a task whose first call leaves its loop `share` of a whole call's time, with a model that begins its answer
    just within a whole call's (`silent`: from its second call on, in none) and is asked again after a failure as the
    app asks; its row once the run is recorded, and the time each call was given, as a share of a whole call's."""
    agent, turn, given = agent_of(app), [], []
    whole, post = agent.llm_timeout_s, agent.models.post
    monkeypatch.setattr(agent.models, "max_retries", 2)

    def run(share: float, silent: bool = False) -> tuple[dict, list[float]]:
        async def searched(agent, name, args, lookups):
            lookups.most = time.monotonic() - lookups.began + share * whole
            turn.append(lookups)
            return "High water is at 06:12."

        async def slow(*args, timeout, **how):
            given.append(round(timeout / whole, 1))
            if timeout >= whole and not (silent and turn):
                return await post(*args, timeout=timeout, **how)
            # The time it was given goes by.
            turn[0].most -= timeout
            raise openai.APITimeoutError(request=httpx.Request("POST", "http://127.0.0.1/v1"))
        monkeypatch.setattr(search, "web_tool", searched)
        monkeypatch.setattr(agent.models, "post", slow)
        (task,) = app.post("/api/schedule", {"action": "create", "fields": {
            "title": "Tides", "kind": "task", "request": "Look up the tides of every harbour",
            "when": "tomorrow at 9am", "rule": TOMORROW_NINE}}).json()["tasks"]
        app.post("/api/schedule", {"action": "run", "id": task["id"]})
        row = until(lambda: (r := app.get("/api/schedule").json()["tasks"][0])["runs"] and r, 30, 0.05, "the run")
        return row, given
    return run


@pytest.mark.parametrize("placed", [guards.FULL, guards.LEAN])
def test_a_scheduled_run_whose_time_ends_within_a_model_call_answers_from_what_it_has(
        app, run_with_left, monkeypatch, placed):
    monkeypatch.setattr(guards, "resolve", lambda *args, **kwargs: placed)
    app.model.script(call("web_search", query="tides"), say("High water is at 06:12; the rest is not read."))
    row, given = run_with_left(0.5)
    app.model.check()
    assert row["runs"][0]["state"] == "done" and row["runs"][0]["text"].startswith("High water is at 06:12")
    # The call cut short is not tried again in the time kept for the last one.
    assert given == [1.0, 0.5, 1.0]
    last = app.model.asked()[-1]["body"]
    assert (last["tool_choice"], last["messages"][-1]["content"]) == ("none", loop.ANSWER_NOW)
    assert "High water is at 06:12." in _said(last)


def test_a_scheduled_run_whose_model_is_silent_for_a_whole_call_is_left_to_its_own_retry(app, run_with_left):
    app.model.script(call("web_search", query="tides"))
    row, given = run_with_left(1.1, silent=True)
    app.model.check()
    assert row["runs"][0]["state"] == "retry" and row["retry"] and set(given) == {1.0}


def test_a_scheduled_run_leaves_the_time_of_one_answer_before_its_board_ends_it(app):
    agent = agent_of(app)

    def most(run: dict | None) -> float:
        token = turns.current_turn.set(turns.Turn((), run))
        try:
            return agent._turn_lookups("c", []).most
        finally:
            turns.current_turn.reset(token)
    assert most(None) == lookups.UNBOUNDED_S and most({"id": "t1"}) == dm.RUN_S - agent.llm_timeout_s < dm.RUN_S
