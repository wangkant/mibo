"""The app as the person's page reaches it: a home under tmp whose settings point the model at the ScriptedModel,
served by uvicorn on a free 127.0.0.1 port the way `mibo start --no-browser` serves it, with welcome.json
written so the app's own calls back to its page (schedules, programs) reach it. Requests carry the
token, and the window key when a route takes only the app's own page."""
from __future__ import annotations

import asyncio
import gc
import json
import sys
import threading
import time
import traceback

import httpx

from mibo.app import welcome
from mibo.feed.sources import catalog
from mibo.model import abilities
from mibo.recall import consolidate
from mibo.store import paths, settingsfile, situation
from mibo.store.storage import atomic_write_text
from mibo.web import installed_browser
from mibo.web.visitor import VisitorKeeper

TOKEN = "harness-local-capability"
KEY = "sk-harness-model-key"


class App:
    """`App(home, model).open()`; `get`/`post` call its API; `close()` stops it and everything it started."""

    def __init__(self, home, model, **settings) -> None:
        self.home, self.model = home, model
        home.mkdir(parents=True, exist_ok=True)
        settingsfile.write(home, {"LLM_BASE_URL": model.url, "LLM_API_KEY": KEY, "LLM_MODEL": "scripted",
                                  "PERSONA_NAME": "Mibo", "AGENT_LANG": "en",
                                  "UPDATE_CHECK_ENABLED": "false", **settings})
        paths.use_home(home)
        self.workspace = welcome.Workspace(home)
        self.app = welcome.create_app(home, TOKEN, workspace=self.workspace)
        self.server = welcome.page_server(self.app)
        self.url = ""
        self._thread: threading.Thread | None = None
        # One client for the app's life, so its requests share kept-alive connections: a connection a request
        # closes holds its port for minutes on Windows, and a run of every test on several workers used them up
        # (WinError 10048 on the next connect). It speaks no TLS, whose certificates take a tenth of a second to load.
        # A connection is given up well before the server closes it (uvicorn's timeout_keep_alive, 5 s, is httpx's too): a
        # request sent in that moment finds it gone.
        self._client = httpx.Client(trust_env=False, verify=False, limits=httpx.Limits(keepalive_expiry=2))

    def open(self) -> App:
        sock = welcome._listen(0)
        self.url = f"http://{welcome.PAGE_HOST}:{sock.getsockname()[1]}"
        atomic_write_text(self.home / "runtime" / "desktop" / "welcome.json",
                          json.dumps({"url": f"{self.url}/#token={TOKEN}"}))
        self._thread = threading.Thread(target=self.server.run, kwargs={"sockets": [sock]}, daemon=True)
        self._thread.start()
        while not self.server.started:
            assert self._thread.is_alive(), "the app did not start"
            self._thread.join(0.02)
        self._asked()
        return self

    def _asked(self, within: float = 5.0) -> None:
        """The question the start asks of the model is over, so it falls into nothing a test sets up or counts; not where
        the test has it wait for a page."""
        agent = self.workspace.character.agent
        deadline = time.monotonic() + within
        while (agent is not None and not welcome.PAGE_FIRST_S and time.monotonic() < deadline
               and any("_ask_models" in task.get_name() for task in [*agent._bg_tasks])):
            time.sleep(0.005)

    def close(self) -> None:
        self._client.close()
        self.server.should_exit = True
        self._thread.join(30)
        if self._thread.is_alive():
            # A slow machine with requests still closing: stopped without waiting for them.
            self.server.force_exit = True
            self._thread.join(30)
        if self._thread.is_alive():
            # Where each thread stands, so the one the app waits on can be read from the failure.
            stacks = "\n".join(f"-- {names.get(ident, ident)}\n" + "".join(traceback.format_stack(frame)[-12:])
                               for names in [{t.ident: t.name for t in threading.enumerate()}]
                               for ident, frame in sys._current_frames().items())
            # And each task its loop still waits for: a stopped server's loop ends only when every task it
            # cancelled has ended (asyncio.run), so the one that did not is named here.
            tasks = "\n".join(f"-- task {task.get_name()}: {task.get_coro()!r}\n"
                              + "".join(traceback.format_stack(frame)[-1] for frame in task.get_stack(limit=8))
                              for task in gc.get_objects() if isinstance(task, asyncio.Task) and not task.done())
            raise AssertionError("the app did not stop\n" + stacks + "\n" + tasks)

    def request(self, method: str, path: str, *, own_page: bool = False, timeout: float = 120, **sent) -> httpx.Response:
        headers = {welcome.TOKEN_HEADER: TOKEN}
        window = getattr(self.app.state, "window", None)
        if own_page and window is not None:
            headers["X-Mibo-Window"] = window.frame_key
        return self._client.request(method, self.url + path, headers=headers, timeout=timeout, **sent)

    def get(self, path: str, **sent) -> httpx.Response:
        return self.request("GET", path, **sent)

    def post(self, path: str, payload: dict | None = None, **sent) -> httpx.Response:
        return self.request("POST", path, json=payload or {}, **sent)


async def _no_probe(runtime, lang: str = "") -> None:
    """The first start's look at five public sites: none from a test (no network)."""
    await asyncio.sleep(0)


def _not_measured(home, values, url: str, model: str, first=None, names=()) -> asyncio.Future:
    """abilities.start_check as if the measure had ended and found nothing."""
    ended = asyncio.get_running_loop().create_future()
    ended.set_result({})
    return ended


def quiet_start(monkeypatch) -> None:
    """What every app in a test leaves out: the wait for a page before the model is asked and the connectors start (most
    open none), the first start's probe of public sites, the sources' round that
    starts by itself (twenty seconds in it would read public sites and take a scripted answer for its judgement; a
    test that wants a round asks for one), the measure of the model, which the start and any page that shows the model
    begin (the tests of it call abilities.check), the memory's fold of the day before, which a turn on either side of
    midnight begins, and the browser installed on this computer, which a thin page would start for a rendered read (the
    tests of rendered reads build their own keeper)."""
    due = consolidate.Consolidation._person_fold_due

    def fold_due(store, unread: dict, now: float) -> str:
        why = due(store, unread, now)
        return "" if why == "daily" else why
    monkeypatch.setattr(welcome, "PAGE_FIRST_S", 0)
    monkeypatch.setattr(situation, "probe", _no_probe)
    monkeypatch.setattr(catalog, "FIRST_ROUND_S", 24 * 3600)
    monkeypatch.setattr(abilities, "start_check", _not_measured)
    monkeypatch.setattr(consolidate.Consolidation, "_person_fold_due", staticmethod(fold_due))
    monkeypatch.setattr(VisitorKeeper, "available", lambda self: installed_browser.NO_BROWSER)
