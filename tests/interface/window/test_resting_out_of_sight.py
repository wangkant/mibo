"""Pages at rest while out of sight: the app window's, the browser pane's tabs and the pet's compact chat. And the
pane's tabs the character works in out of sight: a call to a page still being made waits for it, one to a tab gone
hears so at once, the turn's card brings such a tab up, a link the character opens there stays there, and dismissing
the page open last leaves them open. WebView2's own steps (winforms.rest and wake, its controls and DevTools calls)
are stood in for and noted in order; nothing is drawn."""
from __future__ import annotations

import sys
import threading
import time
import types

import pytest

from mibo.web.tabs import PageClosed
from mibo.window import app as window
from mibo.window import browser, petchat, webview2, winforms


class Shown:
    """The app window as pywebview gives it: its form's WebView, and what is asked of it, noted in `log`."""

    def __init__(self, log: list, name: str = "main") -> None:
        self.log = log
        self.native = types.SimpleNamespace(browser=types.SimpleNamespace(webview=name))
        # pywebview's own script is in the page (events.loaded), unless a test clears it.
        self.events = types.SimpleNamespace(loaded=threading.Event())
        self.events.loaded.set()

    def evaluate_js(self, script: str) -> None:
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
    assert log == [("hide",), ("rest", "main")]
    assert app.show() is True
    assert log[2:] == [("wake", "main"), ("show",)], "the page wakes before the window shows"


def test_a_page_pywebview_has_not_finished_loading_does_not_rest_and_hears_what_it_is_told(log, tmp_path) -> None:
    # A page suspended before pywebview's script is in never finishes it: every script for it then waits out
    # pywebview's twenty seconds and is lost.
    app = _app(log, tmp_path)
    app._window.events.loaded.clear()
    app.hide()
    app.frame_seen()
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
    app.frame_seen()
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
    app.frame_seen()
    app._sized(True)()
    app._sized(True)()
    assert log == [("rest", "main")] and app.attended() is False
    app._sized(False, True)()
    assert [entry for entry in log if entry[0] != "told"] == [("rest", "main"), ("wake", "main")]
    assert app.attended() is True


def test_the_browser_pane_rests_and_wakes_with_the_window(log, tmp_path) -> None:
    app = _app(log, tmp_path)
    app._browser = types.SimpleNamespace(away=lambda on: log.append(("pane", on)))
    app.frame_seen()
    app.hide()
    app.show()
    assert log == [("rest", "main"), ("pane", True), ("hide",), ("wake", "main"), ("pane", False), ("show",)]


# -- the browser pane's tabs (browser.rests) ------------------------------------------------

NOW = 10_000.0


def _tab(**state) -> browser._Tab:
    tab = browser._Tab(1, False)
    tab.left = NOW
    for key, value in state.items():
        setattr(tab, key, value)
    return tab


def test_a_tab_in_use_stays_awake() -> None:
    assert browser.rests(_tab(), front=True, worked=False, away=False, quiet=False, now=NOW) is False
    assert browser.rests(_tab(), front=False, worked=False, away=False, quiet=False,
                         now=NOW + browser.IDLE_S - 1) is False, "a tab just left keeps going for a while"


def test_a_tab_out_of_the_front_for_some_minutes_rests() -> None:
    later = NOW + browser.IDLE_S
    assert browser.rests(_tab(), front=False, worked=False, away=False, quiet=False, now=later) is True
    assert browser.rests(_tab(), front=True, worked=False, away=False, quiet=False, now=later) is False


def test_while_the_window_is_away_every_tab_rests_but_one_the_character_works_out_of_sight() -> None:
    assert browser.rests(_tab(), front=True, worked=False, away=True, quiet=False, now=NOW) is True
    assert browser.rests(_tab(aside=True), front=False, worked=False, away=True, quiet=False, now=NOW) is False
    assert browser.rests(_tab(aside=True), front=False, worked=False, away=True, quiet=False,
                         now=NOW + browser.IDLE_S) is True, "left alone, it rests too"


@pytest.mark.parametrize("state, worked", [({"sound": True}, False), ({}, True), ({"used": NOW}, False)])
def test_sound_a_run_or_a_call_from_code_keeps_a_tab_awake(state, worked) -> None:
    tab = _tab(**state)
    assert browser.rests(tab, front=False, worked=worked, away=True, quiet=False, now=NOW + 1) is False


def test_quiet_rests_every_tab() -> None:
    assert browser.rests(_tab(sound=True), front=True, worked=True, away=False, quiet=True, now=NOW) is True


def test_a_new_tab_has_never_been_called_and_is_not_resting() -> None:
    tab = browser._Tab(1, False)
    assert tab.resting is False
    assert browser.rests(tab, front=False, worked=False, away=False, quiet=False, now=tab.left) is False


# -- the browser pane's tabs the character works in out of sight ------------------------------

ADDRESS = "https://tides.example/today"


class View:
    """A tab's WebView2 control: whether it shows, and whether it was brought over the app's page."""

    def __init__(self) -> None:
        self.Visible, self.raised, self.ZoomFactor = False, False, 1.0

    def BringToFront(self) -> None:
        self.raised = True

    def Equals(self, other) -> bool:
        return other is self


class Core:
    """A tab's page once its WebView2 is ready, and the addresses it was sent to."""

    def __init__(self) -> None:
        self.IsSuspended = False
        self.went: list[str] = []

    def Navigate(self, address: str) -> None:
        self.went.append(address)

    def Equals(self, other) -> bool:
        return other is self


@pytest.fixture
def pane(monkeypatch, tmp_path) -> browser.Pane:
    """The pane with no window, never placed: its form's thread is the caller's, its timers and the pages' memory
    levels (WinForms, WebView2) are left out, and what it tells the app page is kept in `told`."""
    monkeypatch.setattr(browser.Pane, "_watch_form", lambda self: None)
    monkeypatch.setattr(browser.Pane, "_settle", lambda self: None)
    told: list = []
    made = browser.Pane(tmp_path, types.SimpleNamespace(), ui=lambda action: action(), tell=told.append,
                        find=lambda url: "", visit=lambda row: None, full=lambda core, on: None)
    made.told = told
    return made


def _aside(pane: browser.Pane, ident: int, core: Core | None = None) -> browser._Tab:
    """A tab the character opened out of sight (Pane.place_page): its WebView2 made, with `core` once its page is
    ready, None while it is still being made."""
    tab = browser._Tab(ident, False)
    tab.aside, tab.url, tab.view, tab.core = True, ADDRESS, View(), core
    pane._tabs.append(tab)
    return tab


def test_a_call_waits_for_a_page_still_being_made_and_hears_at_once_of_a_tab_gone(pane, monkeypatch) -> None:
    sent = []

    def devtools(core, method, params, box, done, session="") -> None:
        sent.append((core, method))
        box["result"] = {}
        done.set()
    monkeypatch.setattr(webview2, "_devtools", devtools)
    coming, core = _aside(pane, 1), Core()
    threading.Timer(0.3, setattr, (coming, "core", core)).start()
    assert pane.cdp("Page.enable", tab=1, timeout=5) == {} and sent == [(core, "Page.enable")]
    began = time.monotonic()
    with pytest.raises(PageClosed):
        pane.cdp("Page.enable", tab=2, timeout=5)
    # A tab that closes while a call waits for its page (the person closed it, or its page could not start).
    leaving = _aside(pane, 3)
    threading.Timer(0.3, pane._tabs.remove, (leaving,)).start()
    with pytest.raises(PageClosed):
        pane.cdp("Page.enable", tab=3, timeout=5)
    assert time.monotonic() - began < 2, "a tab gone is told at once, not waited out"
    assert sent == [(core, "Page.enable")]


def test_the_turns_card_brings_up_a_tab_out_of_sight_whose_page_is_still_coming(pane) -> None:
    # The pane was never shown in this run and the page has not come up yet.
    tab = _aside(pane, 4)
    assert pane.front(4) is True
    assert [(t["id"], t["front"], t["aside"]) for t in pane.tabs()] == [(4, True, False)]
    assert tab.view.Visible and tab.view.raised, "over the app's page, which then places it beside the chat"
    opened = next(state for state in pane.told if state.get("open"))
    assert opened["url"] == ADDRESS and opened["tab"] == 4
    assert pane.front(5) is False, "a tab gone: the card says so"


def test_a_link_the_character_opens_in_a_tab_out_of_sight_opens_there_and_brings_nothing_up(pane) -> None:
    tab = _aside(pane, 6, Core())
    asked = types.SimpleNamespace(Handled=False, Uri="https://tides.example/week", IsUserInitiated=True)
    pane._new_window(tab.core, asked)
    assert asked.Handled and tab.core.went == ["https://tides.example/week"]
    assert [(t["id"], t["front"]) for t in pane.tabs()] == [(6, False)]
    assert not any(state.get("open") for state in pane.told)


def test_dismissing_the_page_open_last_leaves_the_tabs_out_of_sight_open(pane) -> None:
    # After a restart the chip offers the page open last; its × is the pane's close, with nothing in front.
    _aside(pane, 8, Core())
    pane._kept["last"] = {"url": "https://tides.example/", "title": "Tides"}
    pane.do("close")
    assert [t["id"] for t in pane.tabs()] == [8] and pane._kept["last"] == {}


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
                                 _leaving=False, _compact=None)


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
    monkeypatch.setattr(winforms, "own_pages", lambda view, origin, open_link: None)
    monkeypatch.setattr(petchat, "LOAD_S", 0)
    app = window.AppWindow("http://127.0.0.1:1/#token=t", storage=tmp_path)
    app._user32, app._on_pet = None, lambda action: None
    petchat.Compact(app)._make()
    assert loaded == [f"http://127.0.0.1:1/compact#token=t&press={app.compact_key}"]
    assert app.compact_key != app.frame_key and not app.is_own_page(app.compact_key)


def test_no_part_of_the_pane_hides_another_parts_method() -> None:
    # The pane's resting `_settle` once hid the reading time's, so no page read in the app's browser was counted.
    named: dict[str, str] = {}
    for part in browser.Pane.__mro__[1:-1]:
        for name, value in vars(part).items():
            if callable(value) and not name.startswith("__"):
                assert name not in named and name not in vars(browser.Pane), (name, part.__name__, named.get(name))
                named[name] = part.__name__
