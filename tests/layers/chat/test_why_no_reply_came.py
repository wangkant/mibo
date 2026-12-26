"""Why a reply did not come, or could not be finished, is told as what it was: the service could not be reached, had an
outage, did not answer in time, refused the request, serves no one here, or gave an empty answer, with the service's own
sentence where the app's words do not say it all, and when it takes requests again where it says so. A key is never in
it. The bodies are worded as the services word them."""
from __future__ import annotations

import os
import time
from pathlib import Path

import pytest
from harness.app import KEY, App, quiet_start
from harness.model import call, drop, fail, hang, say
from harness.phones import ADDRESSES
from harness.turn import run_turn
from harness.wait import until

from mibo.engine import loop
from mibo.engine import schedule as sd
from mibo.model import abilities
from mibo.panels import schedule
from mibo.text import i18n

PLAN = call("update_plan", steps=[{"step": "pick a beach", "status": "in_progress"}])


def _kept(app) -> dict:
    return [m for m in app.get("/api/chat/history").json()["messages"] if m["role"] == "user"][-1]


def gemini(code: int, message: str, status: str, *details: dict) -> list[dict]:
    """An error as Gemini's compatible endpoint sends it, inside a list (discuss.ai.google.dev/t/82899)."""
    return [{"error": {"code": code, "message": message, "status": status, "details": list(details)}}]


REGION = "Country, region, or territory not supported"
SPENT = ("You exceeded your current quota, please check your plan and billing details. For more information on this error, "
         "head to: https://ai.google.dev/gemini-api/docs/rate-limits.")
CAUSES = {
    "no connection": (drop(), "model_unreached", ""),
    "an outage": (fail(503, {"error": {"message": "The server is overloaded, please try again later"}}), "model_down",
                  "The server is overloaded, please try again later"),
    "a refusal the app does not know": (fail(400, {"error": {"message": "Your organization must be verified to use this model."}}),
                                        "model_rejected", "Your organization must be verified to use this model."),
    "what a router passes on": (fail(400, {"error": {"message": "Provider returned error", "code": 400, "metadata": {
        "provider_name": "Example", "raw": '{"error": {"message": "messages: at most 64 are allowed"}}'}}}),
                                "model_rejected", "messages: at most 64 are allowed"),
    "a region OpenAI does not serve": (fail(403, {"error": {"code": "unsupported_country_region_territory", "message": REGION,
                                                            "param": None, "type": "request_forbidden"}}), "model_region", REGION),
    "a region Gemini does not serve": (fail(400, gemini(400, "User location is not supported for the API use.",
                                                        "FAILED_PRECONDITION")), "model_region",
                                       "User location is not supported for the API use."),
    "a key Gemini does not know": (fail(400, gemini(400, "API key not valid. Please pass a valid API key.", "INVALID_ARGUMENT")),
                                   "key_rejected", ""),
    "an outage of Gemini's": (fail(503, gemini(503, "The model is overloaded. Please try again later.", "UNAVAILABLE")),
                              "model_down", "The model is overloaded. Please try again later."),
    "a model the account may not use": (fail(403, {"error": {"message": "Project `p` does not have access to model `scripted`",
                                                             "code": "model_not_found"}}), "model_not_found",
                                        "Project `p` does not have access to model `scripted`"),
}


@pytest.mark.parametrize("failure, code, said", list(CAUSES.values()), ids=list(CAUSES))
def test_the_cause_is_named_with_the_services_own_sentence(app, failure, code, said):
    run_turn(app, "hi", say("Hi."))
    # Refused read as it comes and whole (ModelClient.post).
    twice = [failure] * (2 if code == "model_rejected" else 1)
    done = run_turn(app, "hello", *twice)
    assert done.reply == "" and done.status >= 400
    kept = _kept(app)
    assert (kept["failed"], (kept.get("why") or {}).get("said", "")) == (code, said)


def test_an_empty_answer_is_not_told_as_a_service_that_did_not_respond(app):
    done = run_turn(app, "hello", say(""), say(""))
    assert done.reply == "" and _kept(app)["failed"] == "model_empty"


def test_a_service_that_does_not_answer_in_time_is_told_as_that(model, monkeypatch):
    quiet_start(monkeypatch)
    served = App(Path(os.environ["AGENT_HOME"]), model, LLM_MAX_RETRIES="0", LLM_TIMEOUT_S="1").open()
    try:
        run_turn(served, "hello", hang())
        assert _kept(served)["failed"] == "timeout"
    finally:
        served.close()


def test_a_key_is_never_in_what_the_chat_shows(app):
    run_turn(app, "hi", say("Hi."))
    failure = fail(503, {"error": {"message": f"upstream auth cache is down for {KEY}"}})
    run_turn(app, "hello", failure)
    assert KEY not in app.get("/api/chat/history").text
    run_turn(app, "again", fail(401, {"error": {"message": f"Incorrect API key provided: {KEY[:9]}***key"}}))
    assert _kept(app)["failed"] == "key_rejected" and "why" not in _kept(app)


def test_a_limit_is_told_with_when_it_ends(app):
    began = time.time()
    run_turn(app, "hello", fail(429, {"error": {"message": "Rate limit exceeded: free-models-per-day", "code": 429}},
                                {"X-RateLimit-Reset": str(int((began + 7200) * 1000))}))
    kept = _kept(app)
    assert kept["failed"] == "model_limited" and kept["why"]["until"] == pytest.approx(began + 7200, abs=5)
    run_turn(app, "again", fail(429, {"error": {"message": "Too many requests"}}, {"Retry-After": "600"}))
    assert _kept(app)["why"]["until"] == pytest.approx(time.time() + 600, abs=5)
    # Gemini words a limit by the day as a spent account, and says when to come back in the error's details.
    back = {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "7200s"}
    run_turn(app, "again", fail(429, gemini(429, SPENT, "RESOURCE_EXHAUSTED", back)))
    kept = _kept(app)
    assert (kept["failed"], kept["why"]["said"]) == ("model_limited", SPENT)
    assert kept["why"]["until"] == pytest.approx(time.time() + 7200, abs=5)
    # Sent again and answered, nothing of it is left.
    failed = _kept(app)["seq"]
    app.model.script(say("Here."))
    app.post("/api/chat", {"text": "again", "chat": "main", "attachments": [], "retry": failed}, timeout=60)
    assert "failed" not in _kept(app) and "why" not in _kept(app)


def test_a_task_that_could_not_be_finished_says_why(app, monkeypatch):
    # A service that failed mid-turn is not waited for.
    monkeypatch.setattr(loop, "UNREACHED_S", 0.0)
    done = run_turn(app, "Plan the weekend", PLAN, fail(402, {"error": {"message": "Insufficient Balance"}}))
    said = done.entries[-1]
    assert [step["tool"] for step in said["trace"]] == ["plan"] and said["why"]["code"] == "model_no_balance"
    done = run_turn(app, "And the food", PLAN, fail(503, {"error": {"message": "Server Overloaded"}}),
                    fail(503, {"error": {"message": "Server Overloaded"}}))
    assert done.entries[-1]["why"] == {"code": "model_down", "said": "Server Overloaded"}


@pytest.mark.parametrize("failure, why", [
    (fail(403, {"message": "Sorry, your account balance is insufficient"}), "modelbar.problems.no_balance"),
    (fail(403, {"error": {"code": "unsupported_country_region_territory", "message": REGION}}), "modelbar.problems.region"),
    (fail(404, {"error": {"code": "ModelNotOpen", "message": "Your account has not activated the model."}}), "modelbar.problems.inactive"),
    (fail(404, {"error": {"message": "No endpoints found matching your data policy"}}), "modelbar.problems.privacy"),
    (None, "chat.model_window_small")], ids=["balance", "region", "inactive", "privacy", "window"])
def test_a_scheduled_task_says_what_the_person_can_mend_in_the_chat_and_on_the_phone(app, phones, monkeypatch, failure, why):
    monkeypatch.setattr(sd, "RETRY_S", 0)
    monkeypatch.setattr(schedule, "TICK_S", 0.05)
    assert app.post("/api/phone", {"service": "ntfy", "address": ADDRESSES["ntfy"]}).status_code == 200
    phones.taken.clear()
    app.post("/api/schedule", {"action": "create", "fields": {
        "title": "Fares", "kind": "task", "request": "Look up the fares", "phone": True, "rule": {"repeat": "daily", "time": "08:00"}}})
    if failure:
        app.model.script(failure, failure)
    else:
        async def small(url, model):
            return 4096
        monkeypatch.setattr(abilities, "_served_window", small)
    app.post("/api/schedule", {"action": "run", "id": app.get("/api/schedule").json()["tasks"][0]["id"]})
    ((_to, _title, text, _sent),) = until(lambda: phones.taken, 30, 0.05, "the message")
    line = f"{i18n.t('panels.schedule.lines.failed', 'en', title='Fares')} {i18n.t(why, 'en')}"
    # Of a service that says why the sentence follows, in the chat and on the phone alike.
    assert app.get("/api/chat/history").json()["messages"][-1]["text"].startswith(line) and i18n.t(why, "en") in text
