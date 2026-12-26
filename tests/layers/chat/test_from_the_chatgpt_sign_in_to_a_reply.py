"""The whole way of the ChatGPT plan through the running app, with a stand-in for auth.openai.com and one for the plan's endpoint
(harness/plan.py, harness/model.py): the button, the browser's return, the test, replies, a renewal, a session ended at OpenAI
and the next sign-in, a start after that, and the sign-out. No token is left in a file of the home or in the log."""
from __future__ import annotations

import logging
import os
import time
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import ProxyHandler, build_opener

import pytest
from harness import plan
from harness.app import App, quiet_start
from harness.model import fail, say
from harness.turn import run_turn

from mibo.model import chatgpt
from mibo.panels import signin
from mibo.store import secretstore
from mibo.text import i18n


@pytest.fixture
def model_route() -> str:
    # The way itself is under test: no token stands ready.
    return "own"


@pytest.fixture
def auth(model, monkeypatch):
    server = plan.OpenAI()
    plan.point(monkeypatch, server, model.url)
    yield server
    server.close()


@pytest.fixture
def app(model, auth, monkeypatch):
    quiet_start(monkeypatch)
    monkeypatch.setattr(signin, "open_browser", lambda url: True)
    served = App(Path(os.environ["AGENT_HOME"]), model, LLM_BASE_URL="", LLM_API_KEY="", LLM_MODEL="", LLM_MAX_RETRIES="0").open()
    yield served
    served.close()


def signed_in(app, auth) -> bool:
    """The button pressed, and the browser, which logs nothing here, come back from OpenAI's page to the app's own address."""
    asked = app.post("/api/signin/start", {"provider": "chatgpt", "form": {"name": "Mira", "lang": "en"}}).json()
    app.model.script(say("OK"), purpose="probe")
    back = f"{app.url}{signin.PLAN_CALLBACK_PATH}?{urlencode(auth.approve(asked['url']))}"
    with build_opener(ProxyHandler({})).open(back, timeout=30) as page:
        return page.status == 200 and app.get("/api/signin").json()["state"] == "done"


def replied(app, words: str) -> str:
    """The reply `words`, and the token its request went with."""
    assert run_turn(app, "hello", say(words)).reply == words
    return app.model.requests[-1]["key"]


def test_from_the_button_to_replies_a_renewal_an_ended_session_and_the_sign_out(app, auth, caplog):
    caplog.set_level(logging.DEBUG)
    assert not app.get("/api/state").json()["configured"]
    assert signed_in(app, auth)
    first = replied(app, "Hi.")
    assert first in auth.live
    kept = chatgpt._read(app.home)
    chatgpt._write(app.home, {**kept, "tokens": {**kept["tokens"], "until": time.time() + 60}})
    second = replied(app, "Still here.")
    assert second in auth.live and second != first
    # Ended at OpenAI: the token is refused, and no new one is given for it.
    auth.refresh.clear()
    run_turn(app, "and now?", fail(401, {"detail": "Unauthorized"}))
    asked = [m for m in app.get("/api/chat/history").json()["messages"] if m["role"] == "user"][-1]
    assert asked["failed"] == "model_signed_out" and "Settings" in i18n.t("chat.model_signed_out", "en")
    assert app.get("/api/signin/plan").json()["email"] is None
    assert signed_in(app, auth) and auth.asked[-1]["client_id"] == "oaiapp_1"
    # As the next start reads it.
    secretstore.forget()
    assert replied(app, "Back again.") in auth.live
    told = app.post("/api/signin/plan/out").json()
    assert told["ended"] is True and auth.refresh == {} and not app.get("/api/state").json()["configured"]
    for path in (p for p in app.home.rglob("*") if p.is_file()):
        held = path.read_bytes()
        assert b"access-" not in held and b"refresh-" not in held, path
    for secret in ("access-", "refresh-", "code-0"):
        assert secret not in caplog.text
