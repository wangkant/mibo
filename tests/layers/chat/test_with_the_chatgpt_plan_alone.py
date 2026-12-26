"""What works by itself where the ChatGPT plan is the only model (mibo/model/chatgpt.py): scheduled tasks, checks and runs
they watch use it without the consent that background work needs, and one that meets the plan's limit says so in the chat
and on the phone. Auto-review runs on the plan and passes nothing where it cannot. The backup model answers in an outage,
never for the plan's own refusals. The other models are the account's."""
from __future__ import annotations

import asyncio
import contextlib
import os
import time
from pathlib import Path

import pytest
from harness.app import App, quiet_start
from harness.folders import granted
from harness.model import call, fail, say
from harness.phones import ADDRESSES
from harness.turn import run_turn
from harness.wait import until

from mibo.engine import character
from mibo.engine import schedule as sd
from mibo.model import abilities, chatgpt, spend
from mibo.panels import schedule
from mibo.safety import acting, review
from mibo.text import i18n

LIMIT = fail(429, {"error": {"code": "subscription_sharing_usage_limit_exceeded", "message": "limit"}})
REGION = fail(403, {"error": {"code": "unsupported_country_region_territory", "message": "Country, region, or territory not supported"}})
FARES = {"title": "Fares", "kind": "task", "request": "Look up the fares", "rule": {"repeat": "daily", "time": "08:00"}}


@pytest.fixture
def model_route() -> str:
    return "plan"


def words(key: str, **slots) -> str:
    return i18n.t(key, "en", **slots)


def tasks(app) -> list[dict]:
    return app.get("/api/schedule").json()["tasks"]


def ran(app) -> dict:
    """The one task once a run of it is over, its second try too."""
    return until(lambda: next((t for t in tasks(app) if t["runs"] and not t["running"] and t["runs"][0]["state"] != "retry"), None),
                 30, 0.05, "the run")


def said(app) -> str:
    return app.get("/api/chat/history").json()["messages"][-1]["text"]


@pytest.mark.parametrize(("refused", "why"), [(LIMIT, "model_plan_limit"), (REGION, "model_region")], ids=["limit", "region"])
def test_a_task_the_plan_refuses_says_why_in_the_chat_and_on_the_phone(app, phones, monkeypatch, refused, why):
    monkeypatch.setattr(sd, "RETRY_S", 0)
    monkeypatch.setattr(schedule, "TICK_S", 0.05)
    assert app.post("/api/phone", {"service": "ntfy", "address": ADDRESSES["ntfy"]}).status_code == 200
    phones.taken.clear()
    app.post("/api/schedule", {"action": "create", "fields": {**FARES, "phone": True}})
    app.model.script(refused, refused)
    app.post("/api/schedule", {"action": "run", "id": tasks(app)[0]["id"]})
    assert ran(app)["runs"][0]["state"] == "failed"
    line = f"{words('panels.schedule.lines.failed', title='Fares')} {words(f'chat.{why}')}"
    assert said(app).startswith(line)
    ((_to, title, text, _sent),) = until(lambda: phones.taken, 10, 0.05, "the message")
    assert title == "Fares" and words(f"chat.{why}") in text


def test_a_run_they_watch_that_meets_the_limit_says_so(app, turn, tmp_path):
    granted(app, tmp_path)
    turn("Every evening write a short note of the day into my notes folder", call(
        "schedule_create", title="Note", kind="task", request="Write a short note of the day into the notes folder",
        when="every evening", rule={"repeat": "daily", "time": "20:00"},
        scope={"area": "commands", "site": str(tmp_path), "act": "write a note of the day"}), say("It is made."))
    app.model.script(LIMIT)
    app.post("/api/schedule", {"action": "once", "id": tasks(app)[0]["id"]}, own_page=True)
    ran(app)
    assert said(app).startswith(f"{words('panels.schedule.lines.trialFailed', title='Note')} {words('chat.model_plan_limit')}")
    assert not tasks(app)[0]["tried"]


def test_what_they_scheduled_runs_where_background_use_was_turned_down(app):
    spend.allow_plan(app.workspace.runtime(), False)
    app.post("/api/schedule", {"action": "create", "fields": FARES})
    app.model.script(say("Found one for 80."))
    app.post("/api/schedule", {"action": "run", "id": tasks(app)[0]["id"]})
    task = ran(app)
    assert task["runs"][0]["state"] == "done" and said(app) == "Found one for 80."
    # Its use is told in tokens: what a plan includes has no price.
    assert task["use"]["tokens"] > 0 and not task["use"].get("cost")


async def test_the_question_after_a_plan_of_theirs_waits_for_the_consent_as_all_it_says_unasked_does(app, monkeypatch):
    asked, mind = [], app.workspace.character

    async def follow_up(now, chats):
        asked.append(now)
    monkeypatch.setattr(mind.agent, "follow_up", follow_up)
    monkeypatch.setattr(character, "FOLLOW_UP_EVERY_S", 0.01)
    for allowed in (False, True):
        spend.allow_plan(app.workspace.runtime(), allowed)
        with contextlib.suppress(asyncio.TimeoutError):
            await asyncio.wait_for(mind._follow_up_loop(), 0.5)
        assert bool(asked) is allowed


async def test_an_act_whose_review_meets_the_limit_is_not_passed(app):
    # Twice for each reading (review._read).
    app.model.script(*[LIMIT] * 4, purpose="reviewer")
    asked, tally = [{"text": "Build the project", "at": time.time()}], review.Tally()
    action = {"kind": "command", "where": "D:/notes", "target": [], "text": "python build.py", "effects": []}
    first, second = [await review.decide("commands", asked, action, ask=acting.reviewer(app.workspace), attended=True,
                                         tally=tally, turn=("chat", "turn")) for _ in range(2)]
    # Said to be unreached and asked for once more, then put to the person.
    assert first.down == "again" and second.decision == "ask"
    assert {r["path"] for r in app.model.asked("reviewer")} == {"/v1/responses"}


@pytest.fixture
def backed(model, monkeypatch):
    """The app on the plan, with a backup model at a service of its own."""
    quiet_start(monkeypatch)
    served = App(Path(os.environ["AGENT_HOME"]), model, LLM_MAX_RETRIES="0", LLM_FALLBACK_MODEL="spare",
                 LLM_FALLBACK_BASE_URL=chatgpt.API, LLM_FALLBACK_API_KEY="sk-spare").open()
    yield served
    served.close()


def test_the_backup_model_answers_in_an_outage_and_never_for_the_plans_refusals(backed):
    assert run_turn(backed, "hello", fail(503), say("From the spare.")).reply == "From the spare."
    assert [(r["path"], r["key"] == "sk-spare", r["body"]["model"]) for r in backed.model.asked()] == [
        ("/v1/responses", False, "scripted"), ("/v1/chat/completions", True, "spare")]
    backed.workspace.character.agent.models.unreachable_until.clear()
    for refused, code in ((LIMIT, "model_plan_limit"), (REGION, "model_region")):
        run_turn(backed, "and now?", refused)
        assert backed.model.asked()[-1]["path"] == "/v1/responses"
        kept = [m for m in backed.get("/api/chat/history").json()["messages"] if m["role"] == "user"][-1]
        assert kept["failed"] == code


def test_openais_api_as_the_backup_needs_a_key_of_its_own(app):
    answer = app.post("/api/tuning", {"values": {"LLM_FALLBACK_MODEL": "spare", "LLM_FALLBACK_BASE_URL": chatgpt.API}})
    assert answer.json()["error"] == "tuning_key_needed"


def test_the_models_to_choose_from_are_the_accounts_and_one_answers_in_the_chat(app, turn):
    listed = app.get("/api/modelbar/models").json()
    assert listed["models"] == ["gpt-6.2-sol"] and listed["facts"]["gpt-6.2-sol"]["name"] == "GPT-6.2 Sol"
    assert app.post("/api/tuning", {"values": {"LLM_DM_MODEL": "gpt-6.2-sol"}}).status_code == 200
    # The one that answers in the chat, beside the main one.
    assert app.get("/api/modelbar").json()["replies"] == "gpt-6.2-sol"
    assert turn("hello", say("Hi.")).asked()[-1]["model"] == "gpt-6.2-sol"
    app.model.script(say("OK"), purpose="probe")
    chosen = app.post("/api/modelbar/model", {"model": "scripted", "chat": True}).json()
    assert chosen["model"] == chosen["replies"] == "scripted"
    assert abilities.recent(app.workspace.runtime(), chatgpt.URL)[0] == "scripted"
