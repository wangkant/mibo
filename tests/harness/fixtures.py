"""The harness's fixtures, registered for the whole suite by the root conftest (pytest_plugins):
    model   the ScriptedModel, one server a session, emptied before and after each test; a request no script
            covers fails the test that made it
    app     the app on this test's home, served on 127.0.0.1 with the model behind it
    turn    turn(message, *rounds, cards="yes") -> TurnResult, one whole turn through the page
    site    the stand-in site, one server a session, emptied for each test; the app may reach it
    web     the stand-in public internet: names a test gives answer with public addresses that reach `site`
    workspace, client   the page's workspace on this test's home, and its app reached through TestClient
    phones  the messaging services a result is sent to a phone by, as one stand-in on 127.0.0.1
    key_accepted, own_window, guards_on_nothing, noon_shelf   stand-ins a test asks for by name"""
from __future__ import annotations

import functools
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from harness.app import KEY, TOKEN, App, quiet_start
from harness.finds import noon_shelf  # noqa: F401  registered here with the suite's other fixtures
from harness.model import ScriptedModel
from harness.phones import Phones
from harness.sites import PublicWeb, Site, reachable
from harness.turn import run_turn
from mibo.app import welcome
from mibo.config import setup_wizard as sw
from mibo.model import abilities, chatgpt, spend
from mibo.model.endpoints import chat_completions_url
from mibo.shell import guards


@pytest.fixture(scope="session")
def scripted_model_server():
    server = ScriptedModel()
    yield server
    server.close()


@pytest.fixture
def model_route(request) -> str:
    """How the scripted model is reached: "own", as a chat completions service, or "plan", as the ChatGPT plan is. The
    files conftest.BY_PLAN names run both ways; `--model-route plan` runs whatever is asked for by the plan."""
    return getattr(request, "param", None) or request.config.getoption("--model-route")


def on_the_plan(monkeypatch, server) -> None:
    """The scripted model reached as the ChatGPT plan is, its one endpoint behind the app's adapter (model/responses.py),
    for an account whose access token is the harness's key."""
    api = server.url
    for name, value in (("API", api), ("URL", api + "/responses"), ("token", lambda home, refused="": KEY)):
        monkeypatch.setattr(chatgpt, name, value)
    monkeypatch.setattr(server, "url", api + "/responses")


@pytest.fixture
def model(scripted_model_server, monkeypatch, model_route):
    scripted_model_server.reset()
    if model_route == "plan":
        on_the_plan(monkeypatch, scripted_model_server)
    yield scripted_model_server
    try:
        scripted_model_server.check()
    finally:
        scripted_model_server.reset()


@pytest.fixture
def app(model, monkeypatch, model_route):
    """The app as quiet_start leaves it (no probe of public sites, no browser found), and a failed model call is
    not retried, so a failure shows at once. By the plan, the person has allowed its use in the background."""
    quiet_start(monkeypatch)
    # Known from its first answer on to list no loaded model.
    monkeypatch.setattr(abilities, "_silent", {chat_completions_url(model.url)})
    served = App(Path(os.environ["AGENT_HOME"]), model, LLM_MAX_RETRIES="0").open()
    if model_route == "plan":
        spend.allow_plan(served.workspace.runtime(), True)
    yield served
    served.close()


@pytest.fixture
def turn(app):
    return functools.partial(run_turn, app)


@pytest.fixture(scope="session")
def stand_in_site(tmp_path_factory):
    server = Site(tmp_path_factory.mktemp("site"))
    yield server
    server.close()


@pytest.fixture
def site(stand_in_site, monkeypatch):
    stand_in_site.reset()
    reachable(monkeypatch, stand_in_site)
    return stand_in_site


@pytest.fixture
def web(site, monkeypatch):
    """Held lookups are let go when the test ends; a test that holds one starts no app, whose stop would wait."""
    public = PublicWeb(monkeypatch, site)
    yield public
    public.release()


@pytest.fixture
def phones(monkeypatch):
    stand_in = Phones(monkeypatch)
    yield stand_in
    stand_in.close()


@pytest.fixture
def workspace():
    """The page's workspace on this test's own home."""
    value = welcome.Workspace(Path(os.environ["AGENT_HOME"]))
    yield value
    value.close()


@pytest.fixture
def client(workspace):
    """The page's app without its lifespan: no character loops, no probe of public sites, no teardown wait."""
    return TestClient(welcome.create_app(workspace.home, TOKEN, workspace=workspace), base_url="http://127.0.0.1",
                      client=("127.0.0.1", 50000))


@pytest.fixture
def key_accepted(monkeypatch):
    """Every key the page checks is taken by its service."""
    monkeypatch.setattr(sw, "probe_key", lambda *a, **kw: sw.Probe("http://127.0.0.1", 200, ""))


@pytest.fixture
def own_window(client):
    """`client`'s page is the one its own window shows (the key "own")."""
    client.app.state.window = SimpleNamespace(frame_key="own", is_own_page=lambda key: key == "own")


@pytest.fixture
def guards_on_nothing(monkeypatch):
    """The guards' pass only reads their record: no place on this computer gets a guard."""
    monkeypatch.setattr(guards.Keeper, "keep", lambda self: self.read())
