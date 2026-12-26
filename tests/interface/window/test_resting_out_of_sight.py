"""Pages at rest while out of sight: the app window's and the pet's compact chat. WebView2's own steps (winforms.rest and
wake) are stood in for and noted in order; nothing is drawn."""
from __future__ import annotations

import sys
import threading
import types

import pytest

from mibo.window import app as window
from mibo.window import petchat, winforms


class Shown:
    """The app window as pywebview gives it: its form's WebView, and what is asked of it, noted in `log`."""

    def __init__(self, log: list, name: str = "main") -> None:
        self.log = log
        self.native = types.SimpleNamespace(browser=types.SimpleNamespace(webview=name))
        # pywebview's own script is in the page (events.loaded), unless a test clears it.
        self.events = types.SimpleNamespace(loaded=threading.Event())
        self.events.loaded.set()

    def run_js(self, script: str) -> None:
        self.log.append(("told", self.native.browser.webview, script))

    def show(self) -> None:
        self.log.append(("show",))

    def hide(self) -> None:
        self.log.append(("hide",))

    def restore(self) -> None:
        self.log.append(("restore",))


@pytest.fixture
def log(monkeypatch) -> list:
    """What was done, in order: WebView2's rest and wake run on the window's thread, here at once."""
    done: list = []
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(winforms, "on_thread", lambda form, action: action())
    monkeypatch.setattr(winforms, "rest", lambda view: done.append(("rest", view)))
    monkeypatch.setattr(winforms, "wake", lambda view: done.append(("wake", view)))
    return done


def _settled() -> None:
    """The threads that tell a page or let it rest have finished."""
    for thread in threading.enumerate():
        if thread.name in ("mibo-tell", "mibo-rest"):
            thread.join(5)


def _app(log: list, tmp_path) -> window.AppWindow:
    app = window.AppWindow("http://127.0.0.1:1/", storage=tmp_path)
    app._window = Shown(log)
    app._tray = object()
    app.opened = True
    return app


def test_a_window_put_away_rests_its_page_once_the_page_came_up(log, tmp_path) -> None:
    app = _app(log, tmp_path)
    assert app.hide() is True
    assert log == [("hide",)], "a page still loading is left to load and draw its bar"
    app.frame_seen()
    _settled()
    assert log == [("hide",)], "nor one that has only its bar"
    app.page_drawn()
    _settled()
    assert log == [("hide",), ("rest", "main")]
    assert app.show() is True
    assert log[2:] == [("wake", "main"), ("show",)], "the page wakes before the window shows"


def test_a_window_opened_on_settings_before_its_chat_was_ever_drawn_rests_its_page_too(log, tmp_path) -> None:
    app = _app(log, tmp_path)
    app.hide()
    app.frame_seen()
    app.open_at("settings")
    _settled()
    app.hide()
    _settled()
    assert log[-2:] == [("rest", "main"), ("hide",)]


def test_a_page_pywebview_has_not_finished_loading_does_not_rest_and_hears_what_it_is_told(log, tmp_path) -> None:
    # A page suspended before pywebview's script is in never finishes it: every script for it then waits out
    # pywebview's twenty seconds and is lost.
    app = _app(log, tmp_path)
    app._window.events.loaded.clear()
    app.hide()
    app.page_drawn()
    _settled()
    assert log == [("hide",)]
    app._tell(app._window, "early()")
    _settled()
    assert log[1:] == [("told", "main", "early()")], "told at once, not kept for a wake"
    app._window.events.loaded.set()
    app._page_loaded()
    assert log[2:] == [("rest", "main")]


def test_what_the_page_is_told_at_rest_is_told_in_order_when_it_wakes(log, tmp_path) -> None:
    app = _app(log, tmp_path)
    pet = Shown(log, "pet")
    app.page_drawn()
    app.hide()
    for script in ("a()", "b()", "a()"):
        app._tell(app._window, script)
    app._tell(pet, "petLook()")
    _settled()
    assert [entry for entry in log if entry[0] == "told"] == [("told", "pet", "petLook()")], \
        "only the page at rest waits"
    app.show()
    _settled()
    assert [entry[2] for entry in log if entry[:2] == ("told", "main")] == ["b()", "a()"], \
        "each once, where it was told last"


def test_a_minimized_window_rests_its_page_until_it_is_back(log, tmp_path) -> None:
    app = _app(log, tmp_path)
    app.page_drawn()
    app._sized(True)()
    app._sized(True)()
    assert log == [("rest", "main")] and app.attended() is False
    app._sized(False, True)()
    assert [entry for entry in log if entry[0] != "told"] == [("rest", "main"), ("wake", "main")]
    assert app.attended() is True


# -- the pet's compact chat ------------------------------------------------------------------

class Form:
    def __init__(self, log: list) -> None:
        self.log = log
        self.browser = types.SimpleNamespace(webview="compact")
        self.Opacity = 1.0
        self.hidden = threading.Event()

    def Hide(self) -> None:
        self.log.append(("hide",))
        self.hidden.set()


def _owner(log: list) -> types.SimpleNamespace:
    return types.SimpleNamespace(_on_pet=lambda action: action(), _tell=lambda view, script: None, _pet=object(),
                                 _leaving=False, _hushed=False, _compact=None)


def test_the_compact_chat_put_away_rests_before_it_hides(log) -> None:
    chat = petchat.Compact(_owner(log))
    chat.window = types.SimpleNamespace(native=Form(log))
    chat.out = True
    chat.away(fade=False)
    assert log == [("rest", "compact"), ("hide",)] and chat.out is False


def test_the_compact_chat_made_ahead_rests_until_it_is_asked_for(log, monkeypatch) -> None:
    owner, form = _owner(log), Form(log)
    monkeypatch.setattr(petchat, "WARM_S", 0)
    monkeypatch.setattr(petchat.Compact, "_make", lambda chat: setattr(chat, "window", types.SimpleNamespace(native=form)))
    petchat.warm(owner)
    assert form.hidden.wait(5)
    assert log == [("rest", "compact"), ("hide",)] and owner._compact.out is False


def test_the_compact_chat_loads_the_page_with_a_key_of_its_own(log, tmp_path, monkeypatch) -> None:
    loaded: list[str] = []
    made = types.SimpleNamespace(expose=lambda *calls: None, load_url=loaded.append, native=None,
                                 events=types.SimpleNamespace(loaded=threading.Event()))
    monkeypatch.setitem(sys.modules, "webview", types.SimpleNamespace(create_window=lambda *a, **kw: made))
    monkeypatch.setattr(winforms, "text_menus", lambda view: None)
    monkeypatch.setattr(winforms, "unheard", lambda view: None)
    monkeypatch.setattr(winforms, "own_pages", lambda view, origin, open_link: None)
    monkeypatch.setattr(petchat, "LOAD_S", 0)
    app = window.AppWindow("http://127.0.0.1:1/#token=t", storage=tmp_path)
    app._user32, app._on_pet = None, lambda action: None
    petchat.Compact(app)._make()
    assert loaded == [f"http://127.0.0.1:1/compact#token=t&press={app.compact_key}"]
    assert app.compact_key != app.frame_key and not app.is_own_page(app.compact_key)
