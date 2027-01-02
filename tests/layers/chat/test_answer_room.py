"""The answer's room a reply asks for (max_tokens) comes from the model's measured window (mibo/model/context.py), so the
request and the answer together fit it: a hello on a small model is answered, a large one asks as before, the window
an overflow error states is learned, and the person's CONTEXT_WINDOW setting wins."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from harness.app import App, quiet_start
from harness.character import agent_of
from harness.model import purpose_of, say, tokens

from mibo.model import abilities, context
from mibo.model.endpoints import chat_completions_url

THINKS = {"thinking": "yes", "thinking_detail": {"param": "reasoning_effort", "reasons": True}}


def _abilities(app, **rec) -> None:
    """The model's ability record, as the start's measure writes it."""
    url = chat_completions_url(app.model.url)
    path = app.home / "runtime" / abilities.FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"models": {abilities.key_of(url, "scripted"): {"url": url, "model": "scripted",
                                                                               **rec}}}), encoding="utf-8")


@pytest.mark.parametrize("window", [16384, 65536])
@pytest.mark.parametrize("thinks", [False, True])
def test_a_hello_asks_for_the_room_its_window_leaves_and_fits_it(app, turn, window, thinks):
    app.model.window = window
    _abilities(app, context=window, **(THINKS if thinks else {}))
    done = turn("hello", say("hey, you."))
    (body,) = done.asked()
    assert (done.status, done.reply) == (200, "hey, you.")
    assert body["max_tokens"] == context.budget(window, "standard" if thinks else "").answer
    assert tokens(body) + body["max_tokens"] <= window


def test_a_request_past_the_answers_reserve_asks_for_what_the_window_leaves(app, turn):
    # At 272k with thinking the request may pass W - O - S up to dsh's pressure line; the answer is lowered to fit.
    app.model.window = 272_000
    _abilities(app, context=272_000, tools="yes", **THINKS)
    agent = agent_of(app)
    url = chat_completions_url(app.model.url)
    plan = agent.models.budget(url, "scripted", ("standard", "reasoning_effort"))
    assert plan.window - plan.answer - plan.safety < plan.limit
    # The count takes the next request to be between the two, as the anchor of a last request that counted so makes it.
    ratio = context.ratio(agent.models, url, "scripted")
    fixed = ratio * context.estimate({"messages": [{"role": "system", "content": agent._dm_system()}],
                                      "tools": agent._offered_tools()})
    anchor = round((plan.window - plan.answer - plan.safety + plan.limit) / 2 - fixed)
    agent.models.learned.setdefault((url, "scripted"), {})["anchor"] = (anchor, 0.0)
    (body,) = turn("hello", say("hey.")).asked()
    counted = round(anchor + ratio * context.estimate({"messages": body["messages"], "tools": body["tools"]}))
    assert body["max_tokens"] == plan.fitted(counted) < plan.answer
    assert counted + body["max_tokens"] <= plan.window


def test_a_model_whose_window_nobody_states_is_given_the_assumed_windows_room(turn):
    (body,) = turn("hello", say("hey.")).asked()
    assert body["max_tokens"] == context.budget(context.ASSUMED).answer


def test_the_window_an_overflow_error_states_is_the_models_from_then_on(app, turn):
    # The host lists more than its server takes: the first request is refused, naming the window, and the same
    # request is fitted to that window and sent once more within the turn.
    app.model.window = 16384
    _abilities(app, context=65536)
    first = turn("hello", say("hey."))
    refused, again = first.asked()
    assert (first.status, first.reply) == (200, "hey.")
    assert refused["max_tokens"] == context.budget(65536).answer
    assert again["max_tokens"] == context.budget(16384).answer and tokens(again) + again["max_tokens"] <= 16384
    done = turn("hello again", say("hey."))
    assert done.status == 200 and done.asked()[0]["max_tokens"] == context.budget(16384).answer


def test_an_account_allowed_fewer_tokens_a_minute_than_a_chat_takes_is_asked_for_what_it_allows(app, turn, monkeypatch):
    # Groq's base plan: a model of 131,072 tokens, 8,000 of them a minute. Asked again as it is, no request ever passes.
    answer = app.model._answer

    def allowed(body, record):
        asked = tokens(body) + (body.get("max_tokens") or 0)
        if asked <= 8000:
            return answer(body, record)
        record["purpose"] = purpose_of(body)
        return 413, {"error": {"message": f"Request too large for model `scripted` in organization `org_1` service tier `on_demand` on "
                                          f"tokens per minute (TPM): Limit 8000, Requested {asked}, please reduce your message size "
                                          "and try again.", "type": "tokens", "code": "rate_limit_exceeded"}}, {}
    monkeypatch.setattr(app.model, "_answer", allowed)
    _abilities(app, context=131072)
    first = turn("hello", say("hey."))
    assert (first.status, first.reply) == (200, "hey.")
    then = turn("hello again", say("hey again."))
    (body,) = then.asked()
    assert then.reply == "hey again." and body["tools"] and tokens(body) + body["max_tokens"] <= 8000


@pytest.fixture
def set_window(model, monkeypatch):
    """The app with the person's CONTEXT_WINDOW set to 16384."""
    quiet_start(monkeypatch)
    served = App(Path(os.environ["AGENT_HOME"]), model, LLM_MAX_RETRIES="0", CONTEXT_WINDOW="16384").open()
    yield served
    served.close()


def test_the_window_the_person_sets_wins_over_the_hosts(set_window):
    from harness.turn import run_turn
    set_window.model.window = 16384
    _abilities(set_window, context=1_048_576)
    done = run_turn(set_window, "hello", say("hey."))
    assert done.status == 200 and done.asked()[0]["max_tokens"] == context.budget(16384).answer
