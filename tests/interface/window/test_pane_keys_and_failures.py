"""Where the keyboard goes as the person opens an address, changes tabs or presses F6 in the app's browser, what a page
that did not open is told as, and how far the site is fitted to the pane while a run has asked about it. The WebView2
controls and their events are stood in for; no window is made."""
from __future__ import annotations

import sys
import types

import pytest

from mibo.window import browser

ADDRESS = "https://tides.example/today"


class View:
    """A WebView2 control: `focus` lists who got the keyboard, in order."""

    def __init__(self, focus: list, name: object) -> None:
        self.Visible, self.ZoomFactor, self.focus, self.name = True, 1.0, focus, name

    ContainsFocus = property(lambda self: self.focus[-1:] == [self.name])

    def Focus(self) -> None:
        self.focus.append(self.name)

    def BringToFront(self) -> None:
        pass

    def Dispose(self) -> None:
        pass

    def EnsureCoreWebView2Async(self, environment) -> None:
        pass

    def Equals(self, other) -> bool:
        return other is self


class Core:
    DocumentTitle, CanGoBack, CanGoForward, IsMuted, IsDocumentPlayingAudio = "Tides", False, False, False, False

    def __init__(self) -> None:
        self.Source = ADDRESS

    def Navigate(self, address: str) -> None:
        self.Source = address

    def Reload(self) -> None:
        pass

    def Equals(self, other) -> bool:
        return other is self


@pytest.fixture
def pane(monkeypatch, tmp_path) -> browser.Pane:
    """The pane with no window: `focus` is where the keyboard went, in order ("app", or a tab's number), `told` what the
    app page heard."""
    monkeypatch.setattr(browser.Pane, "_watch_form", lambda self: None)
    # What asks WinForms or WebView2 itself: how long a page is read, its pages at rest, what sites asked.
    for own in ("_count", "_settle"):
        monkeypatch.setattr(browser.Pane, own, lambda self: None)
    for own in ("_check_secret", "_clear"):
        monkeypatch.setattr(browser.Pane, own, lambda self, of: None)
    focus: list = []
    controls = types.SimpleNamespace(Add=lambda view: None, Remove=lambda view: None)
    form = types.SimpleNamespace(browser=types.SimpleNamespace(webview=View(focus, "app")), _scale=1.0, Controls=controls)
    told: list = []
    made = browser.Pane(tmp_path, form, ui=lambda action: action(), tell=told.append, find=lambda url: "",
                        visit=lambda row: None, full=lambda core, on: None)
    made.told, made.focus = told, focus
    made._timer = types.SimpleNamespace(Start=lambda: None, Stop=lambda: None)
    return made


def _tab(pane: browser.Pane, page: bool = True) -> browser._Tab:
    """A new tab in front, with its page unless it is an empty one."""
    tab = pane._new_tab(False)
    if page:
        tab.view, tab.core, tab.url = View(pane.focus, tab.id), Core(), ADDRESS
    pane._switch(tab)
    return tab


def _heard(pane: browser.Pane, what: str) -> list:
    return [state[what] for state in pane.told if what in state]


def test_an_address_typed_and_entered_gives_the_page_the_keyboard(pane) -> None:
    tab = _tab(pane)
    pane.go("https://shore.example/")
    assert tab.core.Source == "https://shore.example/" and pane.focus == [tab.id]


def test_a_page_still_to_be_made_gets_the_keyboard_as_its_view_is(pane, monkeypatch) -> None:
    tab = _tab(pane, page=False)
    pane.go(ADDRESS)
    assert pane.focus == [], "its view is made once the app page says where it goes"
    made = View(pane.focus, tab.id)
    for event in ("CoreWebView2InitializationCompleted", "ZoomFactorChanged", "KeyDown"):
        setattr(made, event, 0)
    # WinForms' events take a handler with +=, which these numbers do too.
    for handler in ("_ready", "_zoomed", "_key"):
        monkeypatch.setattr(browser.Pane, handler, 0)
    monkeypatch.setattr(browser, "make_view", lambda folder, private: made)
    monkeypatch.setattr(browser, "_dark", lambda: False)
    monkeypatch.setitem(sys.modules, "System", types.ModuleType("System"))
    drawing = types.ModuleType("System.Drawing")
    drawing.ColorTranslator = types.SimpleNamespace(FromHtml=lambda color: color)
    monkeypatch.setitem(sys.modules, "System.Drawing", drawing)
    pane._make(tab)
    assert pane.focus == [tab.id]


def test_a_page_the_character_opens_leaves_the_keyboard_where_it_is(pane) -> None:
    tab = _tab(pane)
    pane.open("https://shore.example/")
    pane.front(tab.id)
    assert pane.focus == [] and _heard(pane, "focus") == []


def test_the_person_s_own_change_of_tab_takes_the_keyboard_with_it(pane) -> None:
    first, second = _tab(pane), _tab(pane)
    pane.do("tab_select", first.id)
    pane.do("tab_next")
    pane.do("tab_prev")
    assert pane.focus == [first.id, second.id, first.id]
    # A tab behind closed changes nothing in front; the one in front closed gives its place, and the keyboard, on.
    pane.do("tab_close", second.id)
    third = _tab(pane)
    assert len(pane.focus) == 3
    pane.do("tab_close", third.id)
    assert pane.focus[3:] == [first.id]
    # An empty tab has its address to type in.
    empty = _tab(pane, page=False)
    pane.do("tab_select", first.id)
    pane.do("tab_select", empty.id)
    assert pane.focus[4:] == [first.id, "app"] and _heard(pane, "focus") == ["address"]


@pytest.mark.parametrize("how", ["tab_new", "private"])
def test_a_new_tab_asked_for_in_the_site_has_the_keyboard_in_its_address(pane, how) -> None:
    _tab(pane).view.Focus()
    pane.do(how)
    assert pane.focus[-1] == "app" and _heard(pane, "focus") == ["address"]


def test_a_tab_brought_back_or_opened_by_the_person_s_press_in_the_site_has_the_keyboard(pane, monkeypatch) -> None:
    first, closed = _tab(pane), _tab(pane)
    pane.do("tab_close", closed.id)
    pane.do("tab_reopen")
    # Made once the app page says where it goes: the keyboard is owed to it till then.
    assert pane._tab is not first and pane._tab.enter
    monkeypatch.setattr(browser.Pane, "_make", lambda self, tab: None)
    pane._new_window(first.core, types.SimpleNamespace(Uri="https://shore.example/", IsUserInitiated=True,
                                                       GetDeferral=lambda: None))
    assert pane._tab.opener is first and pane._tab.enter


def test_a_tab_whose_page_did_not_open_gives_the_keyboard_to_what_is_said_of_it(pane) -> None:
    failed = _tab(pane)
    pane._completed(failed.core, _ended("Timeout"))
    _tab(pane)
    pane.do("tab_select", failed.id)
    # Its own view lies under the app's page, where no key is seen to do anything.
    assert pane.focus == ["app"] and _heard(pane, "focus") == ["failed"]


def test_a_page_loaded_again_after_it_did_not_open_has_the_keyboard_and_gives_it_back_if_it_fails(pane) -> None:
    tab = _tab(pane)
    pane.do("reload")
    assert pane.focus == [], "a page that is open keeps the keyboard where it is"
    pane._completed(tab.core, _ended("Timeout"))
    pane.do("reload")
    assert pane.focus == [tab.id]
    pane._completed(tab.core, _ended("Timeout"))
    assert pane.focus == [tab.id, "app"] and _heard(pane, "focus") == ["failed"]


def test_f6_leaves_the_site_for_the_chat_and_comes_back(pane, monkeypatch) -> None:
    tab = _tab(pane)
    forms = types.ModuleType("System.Windows.Forms")
    forms.Keys = types.SimpleNamespace(T=1, W=2, Tab=3, L=4, F6=5, D0=6, NumPad0=7)
    for name, module in (("System", types.ModuleType("System")), ("System.Windows", types.ModuleType("System.Windows")),
                         ("System.Windows.Forms", forms)):
        monkeypatch.setitem(sys.modules, name, module)
    pressed = types.SimpleNamespace(KeyCode=forms.Keys.F6, Control=False, Shift=False, Alt=False, Handled=False)
    pane._key(tab.view, pressed)
    assert pressed.Handled and pane.focus == ["app"] and _heard(pane, "focus") == ["chat"]
    pane.do("focus")
    assert pane.focus == ["app", tab.id]


def _ended(status: str, code: int = 0, good: bool = False) -> types.SimpleNamespace:
    return types.SimpleNamespace(IsSuccess=good, HttpStatusCode=code, WebErrorStatus=status)


@pytest.mark.parametrize("status, code, told", [
    ("HostNameNotResolved", 0, "notFound"), ("Timeout", 0, "noAnswer"), ("CannotConnect", 0, "noAnswer"),
    ("Unknown", 0, "other"),
    # Stopped, or given over to a download: the page before it is still there.
    ("OperationCanceled", 0, ""), ("ConnectionAborted", 0, ""),
    # The engine's own warning stays.
    ("CertificateExpired", 0, ""),
    # The site's own page for what it does not have.
    ("Unknown", 404, "")])
def test_a_page_that_did_not_open_is_told_with_its_reason(pane, status, code, told) -> None:
    tab = _tab(pane)
    pane._completed(tab.core, _ended(status, code))
    assert _heard(pane, "failed")[-1] == told
    # Another tab in front does not say it; back in front this one does; opened after all, it does no more.
    _tab(pane)
    assert _heard(pane, "failed")[-1] == ""
    pane.do("tab_select", tab.id)
    assert _heard(pane, "failed")[-1] == told
    pane._completed(tab.core, _ended("Unknown", 200, good=True))
    assert _heard(pane, "failed")[-1] == ""


def _starts(monkeypatch, pane, tab, address: str, by_person: bool = False) -> None:
    core = types.ModuleType("Microsoft.Web.WebView2.Core")
    core.CoreWebView2NavigationKind = types.SimpleNamespace(Reload="reload", BackOrForward="back")
    for name in ("Microsoft", "Microsoft.Web", "Microsoft.Web.WebView2"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    monkeypatch.setitem(sys.modules, core.__name__, core)
    pane._starting(tab.core, types.SimpleNamespace(Uri=address, IsUserInitiated=by_person, IsRedirected=False, NavigationKind="new", Cancel=False))


def test_the_engines_own_second_try_leaves_what_is_said_of_the_page(pane, monkeypatch) -> None:
    tab = _tab(pane)
    pane._completed(tab.core, _ended("Unknown"))
    # Chromium loads its error page again by itself a second later, and gives that up without a new page.
    _starts(monkeypatch, pane, tab, ADDRESS)
    pane._completed(tab.core, _ended("ConnectionAborted"))
    assert "" not in _heard(pane, "failed")[-2:] and tab.failed == "other"
    # Another address, or the same one the person asks for again, begins anew.
    for address, asked in (("https://shore.example/", False), (ADDRESS, True)):
        tab.failed = "other"
        _starts(monkeypatch, pane, tab, address, asked)
        assert tab.failed == "" and _heard(pane, "failed")[-1] == ""


def test_the_keyboard_in_a_page_that_did_not_open_goes_to_what_is_said_of_it(pane) -> None:
    tab = _tab(pane)
    pane._completed(tab.core, _ended("HostNameNotResolved"))
    assert _heard(pane, "focus") == [], "it was elsewhere"
    tab.view.Focus()
    pane._completed(tab.core, _ended("HostNameNotResolved"))
    assert pane.focus[-1] == "app" and _heard(pane, "focus") == ["failed"]


@pytest.mark.parametrize("end, after", [("paused", "stopped"), ("cap", "stopped"), ("handover", "stopped"),
                                        ("waiting", "waiting"), ("asked", "asked")])
def test_stop_ends_a_run_left_to_the_person_but_not_a_question_and_a_reload_tells_it_again(pane, monkeypatch, end, after):
    for name in ("_watch_input", "_unwatch_input", "_zoom", "_tell_downloads", "_tell_prompt"):
        monkeypatch.setattr(browser.Pane, name, lambda self: None)
    monkeypatch.setattr(browser.Pane, "cdp", lambda self, *args, **options: {})
    _tab(pane)
    pane.operate("buy it")
    pane.op_card({"id": "c1", "kind": "order"}, "Place the order")
    pane.op_end(end, "")
    pane.told.clear()
    pane.do("loaded")
    assert [run["end"] for run in _heard(pane, "operating")] == [end]
    pane.do("op_stop")
    assert _heard(pane, "operating")[-1]["end"] == after
    # What goes on from a run left to the person keeps its steps; from one stopped, nothing does.
    pane.operate("another", go_on=True)
    assert pane.op["task"] == ("another" if after == "stopped" else "buy it")


def test_a_site_asked_about_keeps_its_desktop_layout_until_the_run_has_ended(pane, monkeypatch) -> None:
    for name in ("_watch_input", "_unwatch_input"):
        monkeypatch.setattr(browser.Pane, name, lambda self: None)
    monkeypatch.setattr(browser.Pane, "cdp", lambda self, *args, **options: {})
    pane._box = types.SimpleNamespace(Width=555)
    pane.operate("buy it")
    assert pane._fit_factor() == 0.67
    pane.op_card({"id": "c1", "kind": "order"}, "Place the order")
    fitted = pane._fit_factor()
    assert fitted == pytest.approx(555 / 1024)
    pane.op_answered("done", "Placed the order")
    assert pane._fit_factor() == fitted, "between the yes and the press nothing moves"
    pane.op_card({"id": "c2", "kind": "order"}, "Pay")
    pane.op_end("waiting", "")
    assert pane._fit_factor() == fitted
    pane.operate("buy it", go_on=True)
    assert pane._fit_factor() == fitted
    pane.op_end("done", "")
    assert pane._fit_factor() == 0.67
