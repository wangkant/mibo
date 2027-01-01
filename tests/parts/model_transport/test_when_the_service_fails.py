"""What a failing model service costs the person, through the page against the scripted model (mibo/model/llm.py on the
official OpenAI SDK, mibo/model/transport.py): a rate-limited reply waits as long as the service says and then arrives; a
throttled, failing or erroring service is asked again on the OpenAI SDK's schedule, with or without a backup model,
and only one that keeps failing hands the reply to the backup, which keeps it a few seconds; a problem with the key or
the account is not tried on the backup, nor asked again. The error bodies are stand-ins built from each service's
public documentation (DeepSeek, Alibaba DashScope, Volcengine Ark, SiliconFlow, OpenRouter), not their servers."""
from __future__ import annotations

import asyncio
import contextvars
import email.utils
import os
import threading
import time
from pathlib import Path

import pytest
from harness.app import KEY, App, quiet_start
from harness.model import call, content_filter, drop, error_in_200, fail, failed_choice, hang, held, say
from harness.turn import run_turn
from harness.wait import until

from mibo.engine import lookups, loop
from mibo.model import llm, turns
from mibo.shell import written

RATE_LIMITED = {"error": {"message": "Rate limit reached for requests", "type": "rate_limit_error"}}


@pytest.fixture
def opened(model, monkeypatch):
    """open(**settings) -> the app on this test's home with the scripted model behind it; the one opened before
    is stopped first."""
    apps: list[App] = []

    def open_app(**settings) -> App:
        while apps:
            apps.pop().close()
        quiet_start(monkeypatch)
        apps.append(App(Path(os.environ["AGENT_HOME"]), model, **settings).open())
        return apps[-1]
    yield open_app
    while apps:
        apps.pop().close()


@pytest.fixture
def no_backoff(monkeypatch) -> None:
    """No wait before asking again where the service named none (ModelClient._retry_wait), for a test that does not
    measure it; a wait the service names is kept."""
    monkeypatch.setattr(llm, "_RETRY_FIRST_S", 0.0)


@pytest.fixture
def clock(monkeypatch) -> list[float]:
    """The clock a model's stay out is counted on (llm._now), moved forward by adding to [0]."""
    start, shift = time.time(), [0.0]
    monkeypatch.setattr(llm, "_now", lambda: start + shift[0])
    return shift


class Stopping(threading.Event):
    """llm._now, moved forward by adding to `shift`; as a gate for held(), it stops the clock where it stands when
    that answer is asked for, and lets the answer go at once."""

    def __init__(self, monkeypatch) -> None:
        super().__init__()
        self.shift, self.stood = 0.0, None
        monkeypatch.setattr(llm, "_now", lambda: (time.time() if self.stood is None else self.stood) + self.shift)

    def wait(self, timeout: float | None = None) -> bool:
        self.stood = time.time()
        return True


def stay(app, model: str = "scripted") -> float:
    """The seconds `model` is still kept out for; 0 or less when it is not."""
    return app.workspace.character.agent.models.unreachable_until.get(model, 0.0) - llm._now()


def replies(done) -> list[str]:
    """The model each reply request of a turn went to, in order."""
    return [body["model"] for body in done.asked()]


# A throttled service asked again once is the rate limit's test (below).
FAILURES = {"outage": lambda: fail(503), "dropped": drop, "error inside a 200": error_in_200,
            "a choice that failed mid-answer": failed_choice}
EVERY = {"throttled": lambda: fail(429, RATE_LIMITED, {"Retry-After": "1"}), **FAILURES}


@pytest.mark.parametrize("failure", list(FAILURES.values()), ids=list(FAILURES))
def test_with_a_backup_model_one_failure_is_asked_again_and_the_backup_is_not_asked(opened, no_backoff, failure):
    app = opened(LLM_MAX_RETRIES="2", LLM_FALLBACK_MODEL="backup")
    done = run_turn(app, "hello", failure(), say("Here I am."))
    assert done.status == 200 and done.reply == "Here I am."
    assert replies(done) == ["scripted", "scripted"]


@pytest.mark.parametrize("failure", list(EVERY.values()), ids=list(EVERY))
def test_a_service_that_fails_every_try_hands_the_reply_to_the_backup_once_after_its_retries(opened, failure):
    app = opened(LLM_MAX_RETRIES="2", LLM_FALLBACK_MODEL="backup")
    began = time.monotonic()
    done = run_turn(app, "hello", failure(), failure(), failure(), say("From the backup."))
    assert done.status == 200 and done.reply == "From the backup."
    assert replies(done) == ["scripted", "scripted", "scripted", "backup"]
    # The SDK's waits (at most 0.5 s and 1 s, or the one second asked for, twice) and the turn itself: a slow
    # machine takes a couple of seconds for that.
    assert time.monotonic() - began < 7.0


def test_a_choice_that_failed_mid_answer_is_never_the_reply_and_is_handled_as_its_error_would_be(opened, no_backoff):
    app = opened(LLM_MAX_RETRIES="2", LLM_FALLBACK_MODEL="backup")
    # Only the finish reason "error": a 502, asked again; the partial words are not the reply.
    done = run_turn(app, "hello", failed_choice(None), say("Here I am."))
    assert done.reply == "Here I am." and replies(done) == ["scripted", "scripted"]
    # A rate limit on the choice: a 429, asked again too.
    done = run_turn(app, "and now?", failed_choice(429, "Rate limit exceeded"), say("Here again."))
    assert done.reply == "Here again." and replies(done) == ["scripted", "scripted"]
    # The account at fault on the choice: neither asked again nor tried on the backup, as a 402 at the top.
    done = run_turn(app, "again", failed_choice(402, "Insufficient credits"))
    assert done.reply == "" and replies(done) == ["scripted"]


@pytest.mark.slow
@pytest.mark.parametrize("backup", [{}, {"LLM_FALLBACK_MODEL": "backup"}], ids=["alone", "with a backup"])
def test_a_rate_limited_reply_waits_as_long_as_the_service_says_and_then_arrives(opened, backup):
    app = opened(LLM_MAX_RETRIES="2", **backup)
    began = time.monotonic()
    done = run_turn(app, "hello", fail(429, RATE_LIMITED, {"Retry-After": "2"}), say("Here I am."))
    assert done.status == 200 and done.reply == "Here I am."
    # Its own backoff would have asked again within two seconds, into the same limit; the backup is not asked.
    assert time.monotonic() - began >= 2.0
    assert replies(done) == ["scripted", "scripted"]


def test_a_limit_counted_by_the_minute_is_waited_out_and_the_chat_says_so(opened, no_backoff, monkeypatch):
    # OpenRouter's and DeepSeek's 429s name no time: more tries than an outage gets, for as long as such a limit lasts.
    app = opened(LLM_MAX_RETRIES="2")
    shown, real = [], lookups.ChatLookups.doing
    monkeypatch.setattr(lookups.ChatLookups, "doing",
                        lambda self, tool, *args, **kwargs: (shown.append(tool), real(self, tool, *args, **kwargs))[1])
    done = run_turn(app, "hello", *[fail(429, RATE_LIMITED)] * 6, say("Here I am."))
    assert done.reply == "Here I am." and len(replies(done)) == 7
    assert shown.count("limited") == 6 and shown[-1] == "write"
    # While a helper waits, the chat goes on naming the helper.
    shown.clear()
    done = run_turn(app, "Ask a helper", call("subagent", task="Find a beach.", name="Beaches"), fail(429, RATE_LIMITED),
                    say("The north shore."), say("Go north."))
    assert done.reply == "Go north." and "helper" in shown and "limited" not in shown


def test_a_limit_that_outlasts_a_minute_ends_the_wait(opened, no_backoff, clock, monkeypatch):
    app = opened(LLM_MAX_RETRIES="2")
    monkeypatch.setattr(llm, "_now", lambda: clock.__setitem__(0, clock[0] + 20) or 1_800_000_000 + clock[0])
    # Each look at the clock is twenty seconds on.
    done = run_turn(app, "hello", *[fail(429, RATE_LIMITED)] * 5)
    assert done.reply == "" and len(replies(done)) == 5


def test_a_limit_by_the_minute_that_gemini_words_as_a_spent_account_is_waited_out(opened):
    app = opened(LLM_MAX_RETRIES="2")
    body = [{"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": (
        "You exceeded your current quota, please check your plan and billing details. For more information on this error, "
        "head to: https://ai.google.dev/gemini-api/docs/rate-limits."), "details": [
            {"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": []},
            {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "1.2s"}]}}]
    began = time.monotonic()
    done = run_turn(app, "hello", fail(429, body), say("Here I am."))
    assert done.reply == "Here I am." and time.monotonic() - began >= 1.2


def test_a_free_allowance_that_comes_back_tomorrow_is_not_waited_for(opened):
    # OpenRouter's own limits name when they end in X-RateLimit-Reset, milliseconds since 1970, and in a body sent
    # inside a 200 in its metadata (openrouter.ai/docs/api/reference/errors-and-debugging).
    app = opened(LLM_MAX_RETRIES="2", LLM_FALLBACK_MODEL="backup")
    reset = {"X-RateLimit-Reset": str(int((time.time() + 7200) * 1000))}
    spent = {"message": "Rate limit exceeded: free-models-per-day", "code": 429}
    done = run_turn(app, "hello", fail(429, {"error": spent}, reset), say("From the backup."))
    assert replies(done) == ["scripted", "backup"] and stay(app) == pytest.approx(7200, abs=5)
    again = opened(LLM_MAX_RETRIES="2", LLM_FALLBACK_MODEL="backup")
    done = run_turn(again, "hello", fail(200, {"error": {**spent, "metadata": {"headers": reset}}}), say("From the backup."))
    assert replies(done) == ["scripted", "backup"] and stay(again) == pytest.approx(7200, abs=5)


def test_a_throttled_service_asking_for_more_than_two_minutes_hands_over_at_once(opened):
    # The SDK waits no longer than two minutes for a Retry-After; a longer one is not waited.
    app = opened(LLM_MAX_RETRIES="2", LLM_FALLBACK_MODEL="backup")
    done = run_turn(app, "hello", fail(429, RATE_LIMITED, {"Retry-After": "600"}), say("From the backup."))
    assert replies(done) == ["scripted", "backup"]
    # And the backup keeps the replies for as long as the service asked.
    assert replies(run_turn(app, "still?", say("Still the backup."))) == ["backup"]


def test_a_retry_after_given_as_a_date_is_read_as_the_seconds_until_it(opened):
    # Ten minutes ahead, past the two minutes the SDK waits: the backup at once, the model kept out until then.
    app = opened(LLM_MAX_RETRIES="2", LLM_FALLBACK_MODEL="backup")
    later = email.utils.formatdate(time.time() + 600, usegmt=True)
    done = run_turn(app, "hello", fail(429, RATE_LIMITED, {"Retry-After": later}), say("From the backup."))
    assert replies(done) == ["scripted", "backup"]
    assert stay(app) == pytest.approx(600, abs=5)


def test_the_turns_time_cuts_the_retries_short(opened, monkeypatch):
    # A turn with no tool time (lookups.WITHIN_S) has one and a half answer-waits, 6 s at LLM_TIMEOUT_S 4: after one
    # wait less than a whole one is left, so the backup answers now, with 2 s for a slow machine to take the turn in.
    monkeypatch.setattr(lookups, "WITHIN_S", 0)
    backed = opened(LLM_MAX_RETRIES="2", LLM_FALLBACK_MODEL="backup", LLM_TIMEOUT_S="4")
    began = time.monotonic()
    done = run_turn(backed, "hello", hang(), say("From the backup."))
    assert done.reply == "From the backup." and replies(done) == ["scripted", "backup"]
    assert time.monotonic() - began < 8.0


def test_after_a_hand_over_the_next_turn_tries_the_model_again_within_seconds(opened, no_backoff, clock):
    app = opened(LLM_MAX_RETRIES="2", LLM_FALLBACK_MODEL="backup")
    done = run_turn(app, "hello", fail(503), fail(503), fail(503), say("From the backup."))
    assert replies(done) == ["scripted", "scripted", "scripted", "backup"]
    # A fast failure is kept out for the settings' cooldown, LiteLLM's five seconds.
    assert 3.0 < stay(app) <= 5.0
    clock[0] += 5.1
    assert replies(run_turn(app, "and now?", say("Back."))) == ["scripted"]


def test_a_model_that_hung_is_kept_out_as_long_as_the_hang_and_its_backup_answers_in_the_turn(opened, monkeypatch):
    # No retries: the one hang hands the turn over; a cooldown shorter than the hang.
    app = opened(LLM_MAX_RETRIES="0", LLM_FALLBACK_MODEL="backup", LLM_TIMEOUT_S="2", LLM_FALLBACK_DURATION_S="1")
    clock = Stopping(monkeypatch)
    began = time.monotonic()
    # The clock stops as the backup is asked, just after the stay was set: what is read below is the whole stay.
    done = run_turn(app, "hello", hang(), held(clock, say("From the backup.")))
    assert done.reply == "From the backup." and replies(done) == ["scripted", "backup"]
    # Inside the turn's answer budget, one and a half waits of two seconds, and the turn itself.
    assert time.monotonic() - began < 4.0
    kept = stay(app)
    assert kept >= 1.5
    # Before the stay runs out the backup is asked at once; after it, the model first again.
    assert replies(run_turn(app, "still?", say("Still the backup."))) == ["backup"]
    clock.shift += kept + 0.1
    assert replies(run_turn(app, "and now?", say("Back."))) == ["scripted"]


def test_each_hand_over_with_no_answer_between_keeps_the_model_out_longer_up_to_the_cap(opened, clock):
    app = opened(LLM_MAX_RETRIES="0", LLM_FALLBACK_MODEL="backup")
    kept = []
    for _ in range(9):
        clock[0] += 200
        done = run_turn(app, "hello", fail(503), say("From the backup."))
        assert replies(done) == ["scripted", "backup"]
        kept.append(stay(app))
    # gRPC's connection backoff: times 1.6 from the five-second cooldown, at most 120 seconds.
    assert kept == pytest.approx([5, 8, 12.8, 20.48, 32.768, 52.43, 83.89, 120, 120], abs=0.5)
    # An answer from it starts it over.
    clock[0] += 200
    assert replies(run_turn(app, "and now?", say("Back."))) == ["scripted"]
    clock[0] += 1
    run_turn(app, "again", fail(503), say("From the backup."))
    assert stay(app) == pytest.approx(5, abs=0.5)


def test_with_no_backup_a_failing_model_is_asked_again_on_the_next_turn(opened):
    app = opened(LLM_MAX_RETRIES="0")
    for _ in range(3):
        assert replies(run_turn(app, "hello", fail(503))) == ["scripted"]
    assert replies(run_turn(app, "and now?", say("Here I am."))) == ["scripted"]


# Each service's documented answer when the account, not the request, is at fault.
ACCOUNT = {
    "DeepSeek 402": (402, {"error": {"message": "Insufficient Balance", "type": "unknown_error", "param": None,
                                     "code": "invalid_request_error"}}),
    "DashScope arrears": (403, {"error": {"message": "Access denied, please make sure your account is in good "
                                                     "standing.", "type": "Arrearage", "param": None,
                                          "code": "Arrearage"}, "request_id": "0a1b"}),
    "DashScope quota as a 429": (429, {"error": {"message": "You exceeded your current quota, please check your plan "
                                                            "and billing details.", "type": "insufficient_quota",
                                                 "param": None, "code": "insufficient_quota"}}),
    "Volcengine overdue": (403, {"error": {"code": "AccountOverdueError", "message": "The request failed because "
                                           "your account has an overdue balance. Request id: 0a1b", "param": "",
                                           "type": "Forbidden"}}),
    "a wrong key": (401, {"error": {"message": "Incorrect API key provided.", "type": "invalid_request_error",
                                    "code": "invalid_api_key"}}),
}


@pytest.mark.parametrize("status, body", list(ACCOUNT.values()), ids=list(ACCOUNT))
def test_a_key_or_account_problem_is_neither_asked_again_nor_tried_on_the_backup(opened, status, body):
    alone = opened(LLM_MAX_RETRIES="2")
    done = run_turn(alone, "hello", fail(status, body))
    assert done.status >= 400 and done.reply == "" and replies(done) == ["scripted"]
    # Opened second: a page takes its home's settings into the environment, and keeps them.
    backed = opened(LLM_MAX_RETRIES="2", LLM_FALLBACK_MODEL="backup")
    assert replies(run_turn(backed, "hello", fail(status, body))) == ["scripted"]


def test_a_backup_with_an_account_of_its_own_answers_while_the_models_account_is_at_fault(opened, model):
    app = opened(LLM_MAX_RETRIES="2", LLM_FALLBACK_MODEL="backup", LLM_FALLBACK_API_KEY="sk-backup-key",
                 LLM_FALLBACK_BASE_URL=model.url.replace("127.0.0.1", "localhost"))
    done = run_turn(app, "hello", fail(402, {"error": {"message": "Insufficient Balance"}}), say("From the backup."))
    assert done.reply == "From the backup." and replies(done) == ["scripted", "backup"]
    # Settings still says what is wrong with the model's own account.
    assert app.get("/api/state").json()["modelProblem"] == "no_balance"


# Rate limits and outages as each service words them: asked again, with a backup model set or not.
BUSY = {
    "Volcengine RPM": (429, {"error": {"code": "RateLimitExceeded.EndpointRPMExceeded", "message": "The request "
                                       "exceeds the RPM limit of the endpoint.", "param": "", "type": "TooManyRequests"}}),
    "DashScope throttling": (429, {"error": {"message": "Requests rate limit exceeded, please try again later.",
                                             "type": "Throttling.RateQuota", "code": "Throttling.RateQuota"}}),
    "SiliconFlow plain text": (429, "Request was rejected due to rate limiting"),
    "OpenRouter upstream": (429, {"error": {"message": "Provider returned error", "code": 429}}),
    "DeepSeek overloaded": (503, {"error": {"message": "Server Overloaded", "type": "server_error"}}),
    "an outage whose body speaks of capacity": (503, {"error": {"message": "insufficient capacity, try later"}}),
}


@pytest.mark.parametrize("status, body", list(BUSY.values()), ids=list(BUSY))
def test_a_busy_service_is_asked_again_with_or_without_a_backup(opened, no_backoff, status, body):
    alone = opened(LLM_MAX_RETRIES="2")
    done = run_turn(alone, "hello", fail(status, body), say("Here I am."))
    assert done.reply == "Here I am." and replies(done) == ["scripted", "scripted"]
    backed = opened(LLM_MAX_RETRIES="2", LLM_FALLBACK_MODEL="backup")
    assert replies(run_turn(backed, "hello", fail(status, body), say("Here I am."))) == ["scripted", "scripted"]


def test_a_request_the_service_refuses_gets_one_try_on_the_backup_in_its_own_error_shape(opened):
    # SiliconFlow answers with a code and message of its own rather than an `error` object.
    refused = fail(400, {"code": 20012, "message": "Model does not exist. Please check it carefully.", "data": None})
    app = opened(LLM_MAX_RETRIES="2", LLM_FALLBACK_MODEL="backup")
    # One answered turn first: a service still being asked whether it takes `thinking` reads any 400 as its no.
    run_turn(app, "hi", say("Hi."))
    done = run_turn(app, "hello", refused, say("From the backup."))
    assert done.reply == "From the backup." and replies(done) == ["scripted", "backup"]


def test_a_400_whose_plain_text_echoes_account_words_is_still_the_requests_fault(opened):
    app = opened(LLM_MAX_RETRIES="2", LLM_FALLBACK_MODEL="backup")
    run_turn(app, "hi", say("Hi."))
    refused = fail(400, "invalid request: my bank balance is low")
    # Refused read as it comes and whole (ModelClient.post): then the backup's.
    done = run_turn(app, "my bank balance is low", refused, refused, say("From the backup."))
    assert replies(done) == ["scripted", "scripted", "backup"]


@pytest.mark.slow
def test_a_hanging_service_is_asked_again_before_the_backup_takes_the_turn(opened, no_backoff):
    app = opened(LLM_MAX_RETRIES="2", LLM_FALLBACK_MODEL="backup", LLM_TIMEOUT_S="1")
    began = time.monotonic()
    done = run_turn(app, "hello", hang(), hang(), hang(), say("From the backup."))
    assert done.reply == "From the backup." and replies(done) == ["scripted", "scripted", "scripted", "backup"]
    # Each hang waited out its whole second (the setting's least), inside the turn's tool time.
    assert 3.0 <= time.monotonic() - began < 8.0


def test_one_refused_request_leaves_the_model_in_and_a_throttled_one_sits_out_its_cooldown(opened, no_backoff, clock):
    # A cooldown long enough that the three turns inside it end before it does on a slow machine.
    app = opened(LLM_MAX_RETRIES="2", LLM_FALLBACK_MODEL="backup", LLM_RATE_LIMIT_COOLDOWN_S="8")
    run_turn(app, "hi", say("Hi."))
    refused = run_turn(app, "hello", fail(400, {"error": {"message": "Input data may contain inappropriate content."}}),
                       say("From the backup."))
    assert replies(refused) == ["scripted", "backup"]
    assert replies(run_turn(app, "and now?", say("Back."))) == ["scripted"]
    throttled = run_turn(app, "again", fail(429, RATE_LIMITED), fail(429, RATE_LIMITED), fail(429, RATE_LIMITED),
                         say("From the backup."))
    assert replies(throttled) == ["scripted", "scripted", "scripted", "backup"]
    assert replies(run_turn(app, "still?", say("Still the backup."))) == ["backup"]
    # The backup failing while the model sits out: the model gets its one try after all.
    assert replies(run_turn(app, "and?", fail(400), fail(400), say("Back early."))) == ["backup", "backup", "scripted"]
    clock[0] += 8.1
    assert replies(run_turn(app, "later", say("Back."))) == ["scripted"]


def test_a_backup_on_a_service_of_its_own_is_checked_when_the_app_starts(opened, model):
    opened(LLM_FALLBACK_MODEL="backup", LLM_FALLBACK_BASE_URL=model.url, LLM_FALLBACK_API_KEY="sk-backup-key")
    until(lambda: len(model.asked("probe")) >= 2, step=0.05, what="both models' probes")
    assert sorted((r["body"]["model"], r["key"]) for r in model.asked("probe")) == [
        ("backup", "sk-backup-key"), ("scripted", KEY)]


def test_a_request_with_a_window_picture_is_not_handed_to_a_backup_served_elsewhere(opened):
    app = opened(LLM_MAX_RETRIES="0", LLM_FALLBACK_MODEL="backup", LLM_FALLBACK_BASE_URL="http://backup.invalid/v1")
    agent, asked = app.workspace.character.agent, []

    async def call(model: str):
        asked.append(model)
        raise TimeoutError

    async def ask(home: bool) -> None:
        llm.home_only.set(home)
        with pytest.raises(TimeoutError):
            await agent.models.recovered(call, "scripted")
    asyncio.run(ask(True))
    assert asked == ["scripted"]
    asyncio.run(ask(False))
    # Kept out after that failure, the model is skipped for the backup first, which any other request may use.
    assert asked[1:] == ["backup", "scripted"]


def test_a_backup_that_refuses_tool_calls_does_the_task_with_calls_in_writing(opened):
    app = opened(LLM_MAX_RETRIES="0", LLM_FALLBACK_MODEL="backup")
    no_tools = {"error": {"message": "This model does not support tools."}}
    plan = ('<tool_call>{"name": "update_plan", "arguments": {"steps": [{"step": "pick a beach", '
            '"status": "in_progress"}]}}</tool_call>')
    done = run_turn(app, "plan a beach day", fail(503), fail(400, no_tools), fail(400, no_tools),
                    fail(400, no_tools), say(plan), say("Planned."))
    assert done.status == 200 and done.reply == "Planned."
    # The call the backup wrote was run: the turn's trace has it, and the two written rounds went to the backup.
    assert [s["tool"] for s in done.trace] == ["plan"]
    assert replies(done)[-2:] == ["backup", "backup"] and not any("tools" in b for b in done.asked()[-2:])


# What the service said was wrong, and the message the chat shows for it (workspace.PROBLEM_CODES).
NAMED = {
    "a wrong key": (*ACCOUNT["a wrong key"], "key_rejected"),
    "an unknown model": (404, {"error": {"message": "The model `scripted` does not exist or you do not have access "
                                                    "to it.", "type": "invalid_request_error",
                                         "code": "model_not_found"}}, "model_not_found"),
}


@pytest.mark.parametrize("status, body, code", list(NAMED.values()), ids=list(NAMED))
def test_a_problem_the_service_names_is_shown_as_that_problem_and_not_as_no_answer(opened, status, body, code):
    app = opened(LLM_MAX_RETRIES="0")
    done = run_turn(app, "hello", fail(status, body))
    assert done.status == 400 and done.reply == ""
    (said,) = [m for m in app.get("/api/chat/history").json()["messages"] if m["role"] == "user"]
    assert said["failed"] == code


def test_an_answer_the_services_review_withheld_is_told_as_withheld_and_goes_to_a_backup_once(opened):
    alone = opened(LLM_MAX_RETRIES="2")
    done = run_turn(alone, "hello", content_filter())
    assert done.status == 400 and done.reply == "" and replies(done) == ["scripted"]
    (said,) = [m for m in alone.get("/api/chat/history").json()["messages"] if m["role"] == "user"]
    assert said["failed"] == "model_refused"
    # Opened second: a page takes its home's settings into the environment, and keeps them.
    backed = opened(LLM_MAX_RETRIES="2", LLM_FALLBACK_MODEL="backup")
    done = run_turn(backed, "hello", content_filter(), say("From the backup."))
    assert done.reply == "From the backup." and replies(done) == ["scripted", "backup"]


def test_a_call_cut_off_at_the_answers_length_limit_is_told_to_be_split(opened):
    app = opened(LLM_MAX_RETRIES="0")
    # Cut again when asked once more with more room: the call that came is told why it cannot be read.
    cut = {"calls": [{"name": "write_file", "arguments": '{"path": "a.txt", "content": "ab'}], "finish": "length"}
    done = run_turn(app, "write it down", dict(cut), dict(cut), say("Too long for one call."))
    (result,) = [done.result_of(c["id"]) for c in done.calls()]
    assert result == loop.CUT and done.reply == "Too long for one call."


def test_a_written_call_that_cannot_be_read_is_asked_for_once_more_and_then_left_out_of_the_reply(opened):
    app = opened(LLM_MAX_RETRIES="0", TOOL_CALLS="written")
    broken = 'On it. <tool_call>{"name": "update_plan", "arguments": {"steps": [</tool_call>'
    whole = ('<tool_call>{"name": "update_plan", "arguments": {"steps": [{"step": "pick a beach", '
             '"status": "in_progress"}]}}</tool_call>')
    done = run_turn(app, "plan a beach day", say(broken), say(whole), say("Planned."))
    assert done.reply == "Planned." and [s["tool"] for s in done.trace] == ["plan"]
    assert done.asked()[1]["messages"][-1]["content"].endswith(written.UNREAD.format(reason="not valid JSON"))
    # Broken twice: the second is not asked for again, and its block is not said to them.
    done = run_turn(app, "and the day after", say(broken), say(broken))
    assert done.reply == "On it." and len(done.asked()) == 2


def test_with_no_retry_count_set_the_persons_reply_is_asked_five_times_more_before_the_backup(opened, no_backoff):
    # dsh's five retries (retry-policy.ts), not the SDK's two: a short outage does not end in a failed reply.
    app = opened(LLM_FALLBACK_MODEL="backup")
    done = run_turn(app, "hello", *[fail(503) for _ in range(5)], say("Here I am."))
    assert done.reply == "Here I am." and replies(done) == ["scripted"] * 6
    done = run_turn(app, "and now?", *[fail(529) for _ in range(6)], say("From the backup."))
    assert done.reply == "From the backup." and replies(done) == ["scripted"] * 6 + ["backup"]


def _waits(client: llm.ModelClient, label: str, tries: int, run: dict | None = None, left: float = 1000.0,
           backed: bool = False) -> list:
    """The waits `client` would take after each of `tries` failures in a row of a call for `label`, in a turn with
    `left` seconds of its budget, a scheduled task's run when `run` is given, with a backup to go to when `backed`."""
    def inside() -> list:
        turns.current_turn.set(turns.Turn(run=run))
        turns._time_left.set(lambda: left)
        with llm.purpose(label):
            return [client._retry_wait(RuntimeError("503"), n, llm._now(), False, backed) for n in range(1, tries + 1)]
    return contextvars.copy_context().run(inside)


@pytest.mark.parametrize("set_count", [None, 1])
def test_each_call_has_its_own_retries_and_longest_wait_unless_a_count_is_set(tmp_path, set_count):
    client = llm.ModelClient("http://127.0.0.1:9/v1", KEY, "scripted", fallback_model="", fallback_base_url="",
                             fallback_api_key="", fallback_thinking=False, timeout_s=10, max_retries=set_count,
                             rate_limit_cooldown_s=5, fallback_duration_s=5, context_window=0, runtime=tmp_path,
                             count=lambda *_: None)
    reply, inner = _waits(client, "reply", 6), _waits(client, "memory", 3)
    run = _waits(client, "reply", 40, run={"id": "t1", "kind": "task"})
    if set_count is not None:
        # LLM_MAX_RETRIES holds for every call.
        assert all(len([w for w in waits if w is not None]) == set_count for waits in (reply, inner, run))
        return
    assert None not in reply[:5] and reply[5] is None
    assert None not in inner[:2] and inner[2] is None
    # A scheduled run keeps asking through an outage, at most ten seconds apart, while its time allows a whole answer.
    assert None not in run and 7.5 <= max(run) <= 10.0
    assert _waits(client, "reply", 1, run={"id": "t1", "kind": "task"}, left=10.1) == [None]
    # The SDK's own schedule for the rest: at most eight seconds.
    assert max(_waits(client, "other", 2)) <= 1.0


@pytest.mark.parametrize("backed, run", [(True, {"id": "t1", "kind": "task"}),
                                         (False, {"id": "t1", "kind": "task", "trial": True})])
def test_a_run_with_a_backup_or_watched_by_the_person_is_asked_again_as_a_reply_is(tmp_path, backed, run):
    # dsh's always mode lets downstream recovery go first, and Claude Code's watchdog is for unattended sessions.
    client = llm.ModelClient("http://127.0.0.1:9/v1", KEY, "scripted", fallback_model="", fallback_base_url="",
                             fallback_api_key="", fallback_thinking=False, timeout_s=10, max_retries=None,
                             rate_limit_cooldown_s=5, fallback_duration_s=5, context_window=0, runtime=tmp_path,
                             count=lambda *_: None)
    waits = _waits(client, "reply", 6, run=run, backed=backed)
    assert None not in waits[:5] and waits[5] is None
