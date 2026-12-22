"""The page chat's failure report through the model's wire, which the reply loop's rebuild leaves as it is, and what
the state then says of the model (Settings › Model shows it); the
rest of the page chat is in tests/interface/page_chat/ and its picture route is a floor in tests/floors/boundary/."""
from __future__ import annotations

import types

from harness.model import MODEL, fail, say
from harness.page import measured

from mibo.model import abilities
from mibo.model.endpoints import chat_completions_url
from mibo.panels import modelbar


def test_a_model_failure_is_reported_in_the_page_and_never_stored(app):
    """Every failure, not once per cooldown, and the casual excuse never becomes a message."""
    for _ in range(2):
        app.model.script(fail(500))
        answer = app.post("/api/chat", {"text": "hi"})
        assert answer.status_code == 502 and answer.json() == {"error": "chat_failed"}
        assert app.workspace.history()["messages"][-1]["failed"] == "chat_failed"
    app.model.script(say("hi back"))
    answer = app.post("/api/chat", {"text": "hi"}).json()
    assert answer["reply"] == "hi back"
    # The excuse never becomes a message; the unanswered ones stay marked.
    assert [(m["text"], m.get("failed")) for m in app.workspace.history()["messages"]] == [
        ("hi", "chat_failed"), ("hi", "chat_failed"), ("hi", None), ("hi back", None)]


def _problem(app) -> str:
    return app.get("/api/state").json()["modelProblem"]


def test_the_state_names_what_the_model_failed_with_until_it_answers_again(app):
    assert _problem(app) == ""
    app.model.script(fail(402))
    app.post("/api/chat", {"text": "hi"})
    assert _problem(app) == "no_balance"
    app.model.script(say("hi back"))
    app.post("/api/chat", {"text": "hi"})
    assert _problem(app) == ""


def test_a_problem_of_another_service_or_another_model_is_not_the_one_in_use(app):
    runtime = app.workspace.runtime()
    here = chat_completions_url(app.model.url)
    caller = types.SimpleNamespace(runtime=runtime)
    for kind, url, model, said in (("no_balance", "https://other.example/v1/chat/completions", "scripted", ""),
                                   ("not_found", here, "a-cheap-judge", ""), ("not_found", here, "scripted", "not_found"),
                                   ("key", here, "a-cheap-judge", "key")):
        abilities.note_problem(caller, kind, url, model)
        assert _problem(app) == said, (kind, url, model)
    # The judge's answer says nothing of a model the service does not offer; the key it was answered with does.
    abilities.answered(runtime, here, "scripted")
    abilities.note_problem(caller, "not_found", here, "scripted")
    abilities.answered(runtime, here, "a-cheap-judge")
    assert _problem(app) == "not_found"


def test_a_test_that_passes_in_settings_ends_what_was_held_against_the_model(app, key_accepted):
    measured(app, tools="", pictures="", json="", thinking="", error="no_balance")
    app.model.script(fail(402))
    app.post("/api/chat", {"text": "hi"})
    app.workspace.character.agent.models.unreachable = True
    assert app.post("/api/look/check").json() == {"ok": True, "error": ""}
    state = app.get("/api/state").json()
    assert (state["modelProblem"], state["modelUnreachable"]) == ("", False)
    # The check that got no answer is over too: the page no longer reads its reason as how the model stands.
    kept = abilities.measured(app.workspace.runtime(), chat_completions_url(app.model.url), MODEL)
    assert modelbar._view(kept)["answered"] is True
