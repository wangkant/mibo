"""The start gives the page the way: the model's and the connectors' libraries, which take longer to load than the page
does, wait until it has drawn its chat, or a while where no page comes; and pywebview no longer hears each request of
the window's page."""
from __future__ import annotations

import json
import os
import sys
import threading
import types
from pathlib import Path

import pytest
from harness.app import App, quiet_start
from harness.model import fail
from harness.wait import until

from mibo.app import chatroutes, welcome
from mibo.connectors import mcp_hub, mcp_tools
from mibo.model import abilities
from mibo.window import winforms

START_CHECK = abilities.start_check


@pytest.fixture
def started(monkeypatch) -> list:
    """What waits for the page, as it starts: a connector, and the measuring of a model nothing is kept for, where a test has it
    measured (START_CHECK)."""
    seen: list = []

    async def session(self, runner, spec) -> tuple:
        seen.append("connectors")
        return "exited", "", None

    async def measure(caller, url: str, key: str, model: str) -> dict:
        seen.append("measured")
        return {"tools": "yes"}

    quiet_start(monkeypatch)
    monkeypatch.setattr(abilities, "checks", {})
    monkeypatch.setattr(abilities, "_measure", measure)
    monkeypatch.setattr(mcp_hub.Hub, "_session", session)
    monkeypatch.setattr(chatroutes, "DRAWN_S", 0)
    config = mcp_tools.config_path(Path(os.environ["AGENT_HOME"]))
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(json.dumps({"mcpServers": {"notes": {"url": "https://notes.example/mcp"}}}), encoding="utf-8")
    return seen


def test_the_model_is_measured_and_the_connectors_start_once_a_page_has_its_chat(started, model, monkeypatch) -> None:
    monkeypatch.setattr(welcome, "PAGE_FIRST_S", 600)
    monkeypatch.setattr(abilities, "start_check", START_CHECK)
    app = App(Path(os.environ["AGENT_HOME"]), model).open()
    try:
        for path in ("/", "/api/state", "/api/chat/history?after=0"):
            assert app.get(path).status_code == 200
        assert app.get("/api/modelbar").json()["checking"] is True
        # A task due as the app starts may need a connector: it is known, and waited for as one that is starting.
        assert [runner.state for runner in app.app.state.mcp.runners.values()] == ["starting"]
        usage = threading.Thread(target=lambda: started.append(app.get("/api/usage").json()["balance"]))
        usage.start()
        assert started == [] and model.asked("probe") == []
        assert app.get("/api/chat/history?most=60").status_code == 200
        until(lambda: len(started) == 3, what="what waited for the page started")
        # The measure stands for the question the start asks of a model.
        assert {"connectors", "measured", None} == set(started) and model.asked("probe") == []
    finally:
        app.close()


def test_a_model_found_out_of_reach_is_told_to_the_page_that_is_open(started, model, monkeypatch) -> None:
    monkeypatch.setattr(welcome, "PAGE_FIRST_S", 600)
    model.script(fail(401), purpose="probe")
    app = App(Path(os.environ["AGENT_HOME"]), model).open()
    told: list = []
    app.workspace.chat_changed = lambda: told.append(app.workspace.history()["unreachable"])
    try:
        assert "unreachable" not in app.get("/api/chat/history?most=60").json()
        until(lambda: told, what="the page was told")
        assert app.get("/api/state").json()["modelUnreachable"] is True and set(told) == {True}
    finally:
        app.close()


def test_with_no_page_they_start_after_a_while(started, model, monkeypatch) -> None:
    monkeypatch.setattr(welcome, "PAGE_FIRST_S", 0.2)
    app = App(Path(os.environ["AGENT_HOME"]), model).open()
    try:
        until(lambda: started and model.asked("probe"), what="what waited for a page started without one")
    finally:
        app.close()


class Heard:
    """A .NET event: its handlers, added and taken off as pythonnet does."""

    def __init__(self, *handlers) -> None:
        self.handlers = list(handlers)

    def __isub__(self, handler):
        self.handlers.remove(handler)
        return self


@pytest.mark.parametrize("known", [True, False], ids=["as it is", "in another version"])
def test_pywebview_stops_hearing_the_requests_of_the_windows_page(monkeypatch, known) -> None:
    core_module = types.ModuleType("Microsoft.Web.WebView2.Core")
    core_module.CoreWebView2WebResourceContext = types.SimpleNamespace(All="all")
    for name in ("Microsoft", "Microsoft.Web", "Microsoft.Web.WebView2"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    monkeypatch.setitem(sys.modules, core_module.__name__, core_module)
    monkeypatch.setattr(winforms, "on_thread", lambda form, action: action())
    browser = types.SimpleNamespace(on_web_resource_request=object(), on_web_resource_response=object())
    filters = [("*", "all")]
    core = types.SimpleNamespace(WebResourceRequested=Heard(browser.on_web_resource_request),
                                 WebResourceResponseReceived=Heard(browser.on_web_resource_response),
                                 RemoveWebResourceRequestedFilter=lambda *one: filters.remove(one))
    browser.webview = types.SimpleNamespace(CoreWebView2=core)
    if not known:
        del browser.on_web_resource_request
    winforms.unheard(types.SimpleNamespace(native=types.SimpleNamespace(browser=browser)))
    # A version that names its handlers otherwise keeps them, and the window opens all the same.
    left = [len(held) for held in (core.WebResourceRequested.handlers, core.WebResourceResponseReceived.handlers, filters)]
    assert left == ([0, 0, 0] if known else [1, 1, 1])
