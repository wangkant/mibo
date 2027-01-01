"""The app window, with pywebview stood in for (harness/window.py): nothing is drawn, no pointer moves."""
from __future__ import annotations

import importlib.util
import signal
import sys
import threading
import types
from pathlib import Path
from types import SimpleNamespace

import pytest
from harness.wait import until
from harness.window import Event, stand_in_webview
from PIL import Image

from mibo.text import i18n
from mibo.window import app as window
from mibo.window import cocoa, native, notifier, qtwindow, winforms


@pytest.fixture
def webview(monkeypatch):
    """A stand-in pywebview: `module.person` is what the person does once the window is up."""
    return stand_in_webview(monkeypatch)


def _frame_watches() -> list[threading.Thread]:
    """The window's watches on whether its page drew the bar, taken while the window is up and they run."""
    return [thread for thread in threading.enumerate() if thread.name == "mibo-frame"]


def _ended(watches: list[threading.Thread]) -> bool:
    """Each watch finished within 5 seconds; False when none was running."""
    for thread in watches:
        thread.join(5)
    return bool(watches) and not any(thread.is_alive() for thread in watches)


def test_the_page_opens_in_a_private_window_with_the_app_icon(webview, tmp_path) -> None:
    seen = {}

    def person(shown) -> None:
        seen["front"] = app.show()
        seen["url"] = shown.url
        shown.press_close()

    webview.person = person
    app = window.AppWindow("http://127.0.0.1:1/#token=t", storage=tmp_path / "webview")
    assert app.run() is True and app.error == ""
    title, options = webview.created
    # Windows gets there by way of an empty first page; see AppWindow.run.
    assert (title, seen["url"]) == ("Mibo", app.page_url)
    # The address, and after it the key only this window's page is given.
    assert app.page_url == f"http://127.0.0.1:1/#token=t&frame={app.frame_key}" and len(app.frame_key) >= 16
    assert app.is_own_page(app.frame_key) and not app.is_own_page("") and not app.is_own_page("guess")
    assert options["text_select"] is True, "a link in the page can be copied"
    assert webview.started["private_mode"] is True
    assert webview.started["storage_path"] == str(tmp_path / "webview")
    assert Path(webview.started["icon"]) == window.icon() and window.icon().is_file()
    assert seen["front"] is True and webview.window.calls == ["show"]
    assert app.show() is False, "nothing to bring forward once it closed"


def test_a_second_start_restores_only_a_minimized_window(webview, tmp_path) -> None:
    def person(shown) -> None:
        shown.events.maximized.fire()
        app.show()
        shown.events.minimized.fire()
        app.show()
        shown.events.restored.fire()
        app.show()
        shown.press_close()

    webview.person = person
    app = window.AppWindow("http://127.0.0.1:1/", storage=tmp_path)
    # Its page rests while it is minimized, by WebView2, which is not here (test_resting_out_of_sight.py).
    app._match = lambda: None
    assert app.run() is True
    assert webview.window.calls == ["show", "restore", "show", "show"], "a maximized window stays maximized"


def test_a_second_start_while_the_window_opens_waits_and_brings_up_one_started_for_the_background(
        webview, tmp_path) -> None:
    app = window.AppWindow("http://127.0.0.1:1/", storage=tmp_path, start_hidden=True)
    hidden, brought = [], []
    app.hide = lambda: hidden.append(True)
    asking = threading.Thread(target=lambda: brought.append(app.bring()))

    def person(shown) -> None:
        asking.join(5)
        shown.press_close()
    webview.person = person
    create = webview.create_window

    def creating(*args, **options):
        # Asked for before there is a window at all.
        asking.start()
        asking.join(0.05)
        assert brought == []
        return create(*args, **options)
    webview.create_window = creating
    assert app.run() is True
    # On a Mac it waits in the Dock without a window to restore.
    assert brought == [True] and hidden == [] and webview.window.calls == [*["restore"] * (sys.platform != "darwin"), "show"]


def test_a_second_start_learns_that_no_window_came(webview, tmp_path) -> None:
    def start(func, **options):
        raise RuntimeError("no display")

    webview.start = start
    app = window.AppWindow("http://127.0.0.1:1/", storage=tmp_path)
    assert app.run() is False and app.bring() is False


def test_asked_to_close_before_it_exists_it_closes_once_it_does(webview, tmp_path) -> None:
    """The server died at once, or Ctrl+C came during the toolkit's own start."""
    webview.person = lambda shown: None
    app = window.AppWindow("http://127.0.0.1:1/", storage=tmp_path)
    app.close()
    assert app.run() is False and app.error == ""
    assert webview.window.calls == ["destroy"]


def test_quit_while_the_window_still_opens_leaves_nothing_that_keeps_the_program_running(webview, tmp_path) -> None:
    """The program that stayed held its own files for up to a minute, and the next update could not replace them."""
    before = set(threading.enumerate())

    def start(func, **options):
        # As pywebview: it returns once the window is gone, whatever still waits for that window.
        ready = threading.Thread(target=func)
        ready.start()
        ready.join(1)
        app.close()

    webview.start = start
    app = window.AppWindow("http://127.0.0.1:1/", storage=tmp_path)
    assert app.run() is False
    left = set(threading.enumerate()) - before
    webview.window.events.shown.set()
    assert left and all(thread.daemon for thread in left), "it still waits, and a program that ends does not wait for it"


@pytest.mark.parametrize("system", ["win32", "darwin", "linux"])
def test_each_systems_icon_ships_with_the_package(monkeypatch, system) -> None:
    monkeypatch.setattr(sys, "platform", system)
    assert window.icon().is_file()


def test_the_macs_icon_keeps_the_dock_s_margin() -> None:
    """Apple's grid: the tile is 824 of a canvas of 1024, sharp at the size the Dock and Finder draw it at most."""
    with Image.open(window.ICON.with_name("app-mac.png")) as picture:
        assert picture.size == (1024, 1024) and picture.getchannel("A").getbbox() == (100, 100, 924, 924)


def test_quit_from_the_page_closes_the_window(webview, tmp_path) -> None:
    webview.person = lambda shown: app.close()
    app = window.AppWindow("http://127.0.0.1:1/", storage=tmp_path)
    assert app.run() is True
    assert webview.window.calls == ["destroy"]


def test_without_webview2_windows_gets_no_window(webview, tmp_path, monkeypatch) -> None:
    done = _frameless(monkeypatch, regions=True)
    webview.renderer = "mshtml"
    app = window.AppWindow("http://127.0.0.1:1/", storage=tmp_path)
    assert app.run() is False
    # The browser that takes over is told to draw no window bar.
    assert done["stripped"] == 1 and app.frameless is False
    assert "WebView2" in app.error and webview.window.calls == ["destroy"]
    assert webview.started["gui"] == "edgechromium"


def test_a_window_that_never_appears_counts_as_none(webview, tmp_path, monkeypatch) -> None:
    done = _frameless(monkeypatch, regions=True)
    monkeypatch.setattr(window, "SHOWN_WITHIN", 0.05)
    webview.shows = False
    app = window.AppWindow("http://127.0.0.1:1/", storage=tmp_path)
    assert app.run() is False and app.error
    assert done["stripped"] == 1 and app.frameless is False


def test_no_pywebview_means_no_window(tmp_path, monkeypatch) -> None:
    monkeypatch.setitem(sys.modules, "webview", None)
    app = window.AppWindow("http://127.0.0.1:1/", storage=tmp_path)
    assert app.run() is False and "webview" in app.error
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: None)
    assert window.available() is False


def test_linux_asks_for_qt_by_name_where_the_app_extra_installed_it(monkeypatch) -> None:
    """pywebview would try GTK first, and the tray and the rest of qtwindow.py are Qt's."""
    installed = {"qtpy"}
    monkeypatch.setattr(window.importlib.util, "find_spec", lambda name: object() if name in installed else None)
    monkeypatch.setattr(sys, "platform", "linux")
    assert window._toolkit() == "qt"
    installed.add("gi")
    assert window._toolkit() == "qt"
    installed.remove("qtpy")
    assert window._toolkit() is None
    installed.clear()
    assert window._toolkit() is None
    monkeypatch.setattr(sys, "platform", "darwin")
    installed.add("qtpy")
    assert window._toolkit() is None
    monkeypatch.setattr(sys, "platform", "win32")
    assert window._toolkit() == "edgechromium"


def test_a_toolkit_that_fails_to_start_is_reported_not_raised(webview, tmp_path) -> None:
    def start(func, **options):
        raise RuntimeError("no display")

    webview.start = start
    app = window.AppWindow("http://127.0.0.1:1/", storage=tmp_path)
    assert app.run() is False and "no display" in app.error


def test_ctrl_c_reaches_the_window_while_the_main_thread_is_elsewhere() -> None:
    stopped = threading.Event()
    before = signal.getsignal(signal.SIGINT)
    with window._interrupt(stopped.set):
        signal.raise_signal(signal.SIGINT)
        assert stopped.wait(5)
    assert signal.getsignal(signal.SIGINT) is before


def test_closing_goes_to_the_background_icon_when_there_is_one(webview, tmp_path) -> None:
    outcomes = []

    def person(shown) -> None:
        app._tray = object()  # the notification-area icon Windows gives
        hidden = []
        app.hide = lambda: hidden.append(True) or True
        outcomes.append(shown.press_close())
        outcomes.append(len(hidden))
        keep["on"] = False
        shown.press_close()
        until(lambda: "destroy" in shown.calls, 5, 0.01, "the app closed")
        outcomes.append(len(hidden))

    keep = {"on": True}
    webview.person = person
    app = window.AppWindow("http://127.0.0.1:1/", storage=tmp_path, background=lambda: keep["on"])
    assert app.run() is True
    assert outcomes == [False, 1, 1], "hidden while the switch is on, closed once it is off"


class _Tray:
    """The notification-area icon, which keeps what it was asked to say."""

    def __init__(self) -> None:
        self.said: list[str] = []

    def ShowBalloonTip(self, wait: int, title: str, text: str, icon) -> None:
        self.said.append(text)


def _closed_by_hand(app, monkeypatch) -> _Tray:
    """A window that stands as on Windows, its icon in the notification area; what runs on its thread runs here."""
    tray = _Tray()
    app._tray, app._tray_info = tray, None
    app.opened = True
    monkeypatch.setattr(app, "_on_ui", lambda action: action())
    return tray


@pytest.mark.parametrize("pet", [False, True])
def test_the_first_close_that_leaves_the_app_running_says_so_and_no_later_one_does(webview, tmp_path, monkeypatch, pet) -> None:
    told = ["Mibo is still running here."]
    app = window.AppWindow("http://127.0.0.1:1/", storage=tmp_path, background=lambda: True,
                           still=lambda: told.pop() if told else "")
    tray = _closed_by_hand(app, monkeypatch)
    gone = []
    monkeypatch.setattr(app, "hide", lambda: gone.append("hide"))
    monkeypatch.setattr(app, "_go_out", gone.append)
    app._pet = object() if pet else None
    for times in (1, 2):
        assert app._closing() is False
        until(lambda times=times: len(gone) == times, 5, 0.01, "the window gone")
        until(lambda: not any(thread.name == "mibo-pet" for thread in threading.enumerate()), 5, 0.01, "the pet settled")
    assert tray.said == ["Mibo is still running here."]


def test_a_window_hidden_as_the_app_starts_says_nothing(webview, tmp_path, monkeypatch) -> None:
    app = window.AppWindow("http://127.0.0.1:1/", storage=tmp_path, still=lambda: pytest.fail("told at a start"))
    tray = _closed_by_hand(app, monkeypatch)
    app._window = types.SimpleNamespace(hide=lambda: None)
    monkeypatch.setattr(app, "_away", lambda out: None)
    assert app.hide() is True and tray.said == []


def test_with_the_switch_off_closing_quits_the_pet_and_all(webview, tmp_path, monkeypatch) -> None:
    app = window.AppWindow("http://127.0.0.1:1/", storage=tmp_path, background=lambda: False,
                           still=lambda: pytest.fail("told while quitting"))
    _closed_by_hand(app, monkeypatch)
    app._pet, quit_ = object(), threading.Event()
    monkeypatch.setattr(app, "_go_out", lambda how: pytest.fail("kept running behind the pet"))
    monkeypatch.setattr(app, "close", quit_.set)
    assert app._closing() is False and quit_.wait(5)


@pytest.mark.parametrize(("in_front", "front", "shown"), [(True, False, 0), (True, True, 1), (False, False, 1)])
def test_a_reminder_is_shown_by_the_icon_with_the_window_in_front_too(
        webview, tmp_path, monkeypatch, in_front, front, shown) -> None:
    balloons = []

    def person(up) -> None:
        app._window.native = object()
        forms = SimpleNamespace(Form=SimpleNamespace(ActiveForm=app._window.native if in_front else None))
        monkeypatch.setitem(sys.modules, "System.Windows.Forms", forms)
        app._tray = SimpleNamespace(ShowBalloonTip=lambda *args: balloons.append(args[1:3]))
        app._tray_info, app._on_ui = None, lambda action: action()
        app.notify("Take the pill", front)
        app._tray = None
        up.press_close()
    webview.person = person
    app = window.AppWindow("http://127.0.0.1:1/", storage=tmp_path)
    assert app.run() is True and balloons == [("Mibo", "Take the pill")] * shown


@pytest.mark.parametrize(("to", "shown"), [("chat", 0), ("chat/a1", 1)])
def test_what_the_small_chat_in_front_shows_is_not_notified_too(webview, tmp_path, monkeypatch, to, shown) -> None:
    balloons = []

    def person(up) -> None:
        app._window.native, app._compact = object(), SimpleNamespace(out=True, window=SimpleNamespace(native=object(), destroy=lambda: None))
        monkeypatch.setitem(sys.modules, "System.Windows.Forms",
                            SimpleNamespace(Form=SimpleNamespace(ActiveForm=app._compact.window.native)))
        app._tray = SimpleNamespace(ShowBalloonTip=lambda *args: balloons.append(args[2]))
        app._tray_info, app._on_ui = None, lambda action: action()
        app.hidden = True
        # The person is at the app with its window away, until the small chat goes too.
        assert app.attended() is True
        app.notify("Mibo asks", to=to)
        app._compact.out = False
        assert app.attended() is False
        app._tray, app.hidden = None, False
        up.press_close()
    webview.person = person
    app = window.AppWindow("http://127.0.0.1:1/", storage=tmp_path)
    assert app.run() is True and len(balloons) == shown


def test_a_tasks_notification_has_its_title_and_a_press_opens_the_chat_it_was_said_in(webview, tmp_path, monkeypatch) -> None:
    balloons, opened = [], []

    def person(up) -> None:
        app._window.native = object()
        monkeypatch.setitem(sys.modules, "System.Windows.Forms", SimpleNamespace(Form=SimpleNamespace(ActiveForm=None)))
        app._tray = SimpleNamespace(ShowBalloonTip=lambda *args: balloons.append(args[1:3]))
        app._tray_info, app._on_ui = None, lambda action: action()
        app.open_at, app.show = opened.append, lambda: opened.append("as it was")
        app.notify("Fares\nfell.", False, "Travel", "chat/a1")
        app._told_click(None, None)
        # The line about a new version names no chat: the window comes up as it was.
        app.notify("Mibo 0.6 is available")
        app._told_click(None, None)
        app._tray = None
        up.press_close()
    webview.person = person
    app = window.AppWindow("http://127.0.0.1:1/", storage=tmp_path)
    assert app.run() is True
    assert balloons == [("Mibo · Travel", "Fares fell."), ("Mibo", "Mibo 0.6 is available")]
    assert opened == ["chat/a1", "as it was"]


# -- with no notification-area icon (macOS, Linux) --------------------------------

@pytest.mark.parametrize("system", ["darwin", "linux"])
def test_a_reminder_and_what_closing_ends_are_told_by_the_systems_own_notification(
        webview, tmp_path, monkeypatch, system) -> None:
    monkeypatch.setattr(sys, "platform", system)
    monkeypatch.setattr(notifier.shutil, "which", lambda name: f"/usr/bin/{name}")
    ran, shown_by = [], []

    def run(argv, **options) -> None:
        shown_by.append(threading.current_thread())
        ran.append((argv, options.get("shell")))
    monkeypatch.setattr(notifier.subprocess, "run", run)
    text = "-e do shell script\n\"take the pill\"; $(id)"

    def person(shown) -> None:
        app.notify(text)
        shown.press_close()
    webview.person = person
    app = window.AppWindow("http://127.0.0.1:1/", storage=tmp_path, parting=lambda: "Only while Mibo is open.")
    assert app.run() is True
    until(lambda: len(ran) == 2, 5, 0.01, "both notifications")
    said = {argv[-1]: argv for argv, _shell in ran}
    assert set(said) == {'-e do shell script "take the pill"; $(id)', "Only while Mibo is open."}
    for argv, shell in ran:
        assert not shell and argv[-2] == "Mibo"
        # The words come after the point where the program stops reading options, and are in no script.
        if system == "darwin":
            assert argv[0] == "osascript" and argv[1:-2:2] == ["-e"] * 3 and not any("pill" in part for part in argv[:-1])
        else:
            assert argv[0] == "notify-send" and argv[-3] == "--"
    assert all(thread is not threading.main_thread() for thread in shown_by)


def test_with_no_notifier_or_nothing_that_ends_nothing_is_run(webview, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(notifier.shutil, "which", lambda name: None)
    monkeypatch.setattr(notifier.subprocess, "run", lambda argv, **options: pytest.fail(str(argv)))
    app = window.AppWindow("http://127.0.0.1:1/", storage=tmp_path)
    webview.person = lambda shown: (app.notify("x"), shown.press_close())
    assert app.run() is True and notifier.command("Mibo", "x") == []


@pytest.fixture
def no_qt(monkeypatch):
    """A Linux with GTK alone: no tray, whatever this computer has."""
    find = importlib.util.find_spec
    monkeypatch.setattr(window.importlib.util, "find_spec", lambda name: None if name == "qtpy" else find(name))


def test_a_start_at_sign_in_waits_minimized_where_there_is_no_icon(webview, tmp_path, monkeypatch, no_qt) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(winforms, "on_thread", lambda form, action: pytest.fail("WebView2's own resting"))
    monkeypatch.setattr(cocoa, "text_menus", lambda: pytest.fail("macOS' own menu"))

    def person(shown) -> None:
        app.frame_seen()
        shown.events.minimized.fire()
        assert app.attended() is False
        # A second start.
        assert app.show() is True
        shown.press_close()
    webview.person = person
    app = window.AppWindow("http://127.0.0.1:1/", storage=tmp_path, start_hidden=True)
    assert app.run() is True and webview.created[1]["minimized"] is True and webview.window.calls == ["restore", "show"]


def test_the_page_is_told_by_a_script_its_policy_lets_run(webview, tmp_path) -> None:
    """pywebview's evaluate_js wraps the script in eval, which the page's policy refuses in WebKit and in Qt."""
    told = []

    def person(shown) -> None:
        shown.run_js = told.append
        shown.evaluate_js = lambda script: pytest.fail(f"eval of {script}")
        app.chats_changed()
        until(lambda: told, 5, 0.01, "the page told")
        shown.press_close()
    webview.person = person
    app = window.AppWindow("http://127.0.0.1:1/", storage=tmp_path)
    assert app.run() is True and told == ["window.paChats && paChats()"]


# -- in the Dock (macOS) ----------------------------------------------------------

@pytest.fixture
def mac(webview, monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(winforms, "on_thread", lambda form, action: pytest.fail("Windows' own thread"))
    monkeypatch.setattr(winforms, "rest", lambda view: pytest.fail("WebView2's own resting"))
    return webview


def test_on_a_mac_closing_leaves_the_app_in_the_dock_and_its_icon_brings_the_window_back(mac, tmp_path, monkeypatch) -> None:
    told = []
    monkeypatch.setattr(notifier, "tell", lambda title, words: told.append(words))

    def person(shown) -> None:
        assert app.can_hide and shown.press_close() is False
        assert (app.hidden, app.attended(), shown.calls) == (True, False, ["put away"])
        reopen, leave = mac.mac
        reopen()
        assert (app.hidden, app.attended(), shown.calls) == (False, True, ["put away", "show"])
        # Command-Q, the Dock's Quit and a log-out: the app ends though closing would keep it.
        leave()
        assert told == ["Only while Mibo is open."] and app._leaving
        assert app.show() is False
        shown.destroy()
    mac.person = person
    app = window.AppWindow("http://127.0.0.1:1/", storage=tmp_path, background=lambda: True,
                           parting=lambda: "Only while Mibo is open.", still=lambda: pytest.fail("every Mac app stays so"))
    assert app.run() is True


def test_on_a_mac_with_the_switch_off_closing_ends_the_app(mac, tmp_path) -> None:
    app = window.AppWindow("http://127.0.0.1:1/", storage=tmp_path, background=lambda: False)
    assert app.run() is True and mac.window.calls == [] and app._leaving


def test_on_a_mac_a_start_at_sign_in_opens_no_window_until_asked(mac, tmp_path) -> None:
    def person(shown) -> None:
        assert (app.hidden, app.attended()) == (True, False)
        assert app.bring() is True and app.attended() is True, "the person is there once the window shows"
        shown.press_close()
    mac.person = person
    app = window.AppWindow("http://127.0.0.1:1/", storage=tmp_path, start_hidden=True)
    assert app.run() is True
    assert (mac.created[1]["hidden"], mac.created[1]["minimized"]) == (True, False)
    assert mac.window.calls == ["put away", "show"]


def test_the_macs_menu_bar_is_in_the_apps_language_and_follows_it(mac, tmp_path, monkeypatch) -> None:
    spoken = ["de"]
    monkeypatch.setattr(i18n, "lang", lambda values=None: spoken[0])
    went = []

    def person(shown) -> None:
        words, does = mac.menu
        assert (words["closeWindow"], words["quit"]) == ("Fenster schließen", "Mibo beenden")
        shown.run_js = went.append
        does["settings"]()
        until(lambda: went, 5, 0.01, "the page told where to go")
        assert app.take_goto() == "setup"
        for item, size in (("zoomIn", 1.1), ("zoomOut", 1.0), ("zoomOut", 0.9), ("actualSize", 1.0)):
            does[item]()
            assert mac.zoom == size
        spoken[0] = "fr"
        # Another language in Settings loads the page again.
        app.frame_seen()
        assert mac.menu[0]["quit"] == "Quitter Mibo"
        shown.press_close()
    mac.person = person
    app = window.AppWindow("http://127.0.0.1:1/", storage=tmp_path / "webview")
    assert app.run() is True
    assert mac.started["localization"]["global.saveFile"] == "Speichern unter"
    app._zoom._writing.join()


def test_the_installed_mac_app_tells_by_notifications_of_its_own(mac, tmp_path, monkeypatch) -> None:
    said, opened = [], []

    def notices(press):
        opened.append(press)
        return SimpleNamespace(tell=lambda *told: said.append(told), ask=lambda: said.append("asked"))
    monkeypatch.setattr(cocoa, "notices", notices)
    monkeypatch.setattr(notifier, "tell", lambda title, words: pytest.fail("Script Editor's"))

    def person(shown) -> None:
        [press] = opened
        for title, to, head in (("", "", "Mibo"), ("Pills", "chat/a1", "Mibo · Pills")):
            app.hide()
            app.notify("Take\nthe pill", False, title, to)
            press(said[-1][2])
            assert said.pop() == (head, "Take the pill", to) and app.hidden is False and app.take_goto() == to
        # The first task set has macOS ask while the person is there.
        app.expect_notices()
        assert said == ["asked"]
        shown.press_close()
    mac.person = person
    app = window.AppWindow("http://127.0.0.1:1/", storage=tmp_path)
    assert app.run() is True


# -- in the tray (Linux) ----------------------------------------------------------

class QtTray:
    """The tray icon as qtwindow.Tray has it: what it offers and what it said."""

    def __init__(self, opened, pressed) -> None:
        self.opened, self.pressed, self.entries, self.said, self.gone = opened, pressed, [], [], False

    def offer(self, entries) -> None:
        self.entries = entries

    def say(self, title: str, text: str) -> None:
        self.said.append((title, text))

    def drop(self) -> None:
        self.gone = True


@pytest.fixture
def linux(webview, monkeypatch):
    """Linux with Qt, whose desktop has a tray unless `webview.has_tray` is unset; `webview.fronted` and `minimized` count
    what was asked of the window, and `webview.waits` holds what is to be done later."""
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(window, "_toolkit", lambda: "qt")
    monkeypatch.setattr(winforms, "on_thread", lambda form, action: pytest.fail("Windows' own thread"))
    monkeypatch.setattr(native, "strip_title_bar", lambda shown: pytest.fail("Windows' own title bar"))
    monkeypatch.setattr(notifier, "tell", lambda title, words: webview.outside.append(words))
    webview.has_tray, webview.fronted, webview.minimized, webview.outside, webview.tray = True, 0, 0, [], None
    webview.waits = []

    def tray(icon, title, opened, pressed):
        webview.tray = QtTray(opened, pressed) if webview.has_tray else None
        return webview.tray

    def front(shown) -> None:
        webview.fronted += 1

    def minimize() -> None:
        webview.minimized += 1
    create = webview.create_window

    def creating(*args, **options):
        made = create(*args, **options)
        made.native = SimpleNamespace(webview=SimpleNamespace(setZoomFactor=lambda size: None), showMinimized=minimize)
        return made
    webview.create_window = creating
    for name, stand_in in (("tray", tray), ("front", front), ("before_start", lambda: None), ("speak", lambda lang: None),
                           ("fit_screen", lambda shown: None), ("pdf_viewer", lambda shown: None),
                           ("text_menu", lambda shown, words: None),
                           ("size_keys", lambda shown, size: None), ("on_thread", lambda shown, action: action()),
                           ("later", lambda ms, action: webview.waits.append(action))):
        monkeypatch.setattr(qtwindow, name, stand_in)
    return webview


def test_on_linux_closing_leaves_the_app_in_the_tray_which_opens_and_quits_it(linux, tmp_path) -> None:
    told = ["Mibo is still running here."]

    def person(shown) -> None:
        tray = linux.tray
        assert [label for label, _does in tray.entries] == ["Open Mibo", "Settings", "Quit"]
        for _twice in range(2):
            assert shown.press_close() is False and app.hidden is True
            tray.opened()
            assert app.hidden is False
        # A window already open behind others comes in front of them too.
        assert linux.fronted == 2 and tray.said == [("Mibo", "Mibo is still running here.")]
        app.notify("Take\nthe pill", False, "Pills", "chat/a1")
        assert tray.said[1:] == [("Mibo · Pills", "Take the pill")] and linux.outside == []
        tray.pressed()
        assert app.take_goto() == "chat/a1"
        tray.entries[1][1]()
        assert app.take_goto() == "settings"
        tray.entries[2][1]()
        assert tray.gone is False
    linux.person = person
    app = window.AppWindow("http://127.0.0.1:1/", storage=tmp_path, background=lambda: True,
                           still=lambda: told.pop() if told else "", parting=lambda: pytest.fail("said by its icon"))
    assert app.run() is True and linux.tray.gone is True
    assert linux.window.calls == ["hide", "show", "hide", "show", "show", "show", "destroy"]


def test_on_linux_a_start_at_sign_in_waits_in_the_tray_or_minimized_without_one(linux, tmp_path) -> None:
    def person(shown) -> None:
        assert (app.hidden, linux.minimized, len(linux.waits)) == (True, 0, not linux.has_tray)
        if not linux.has_tray:
            for _look in range(window.TRAY_TRIES):
                assert app.hidden and linux.minimized == 0
                linux.waits.pop()()
            assert (app.hidden, linux.minimized, linux.waits) == (False, 1, [])
        assert app.show() is True and app.hidden is False
        shown.press_close()
    linux.person = person
    for linux.has_tray in (True, False):
        app = window.AppWindow("http://127.0.0.1:1/", storage=tmp_path, start_hidden=True)
        assert app.run() is True and linux.created[1]["hidden"] is True


def test_on_linux_a_tray_that_comes_up_after_the_app_is_used_from_then_on(linux, tmp_path) -> None:
    """At sign-in the desktop starts its panel and the app side by side."""
    linux.has_tray = False

    def person(shown) -> None:
        linux.waits.pop()()
        assert app.can_hide is False and len(linux.waits) == 1
        linux.has_tray = True
        linux.waits.pop()()
        assert app.can_hide and linux.waits == [] and (app.hidden, linux.minimized) == (True, 0)
        assert [label for label, _does in linux.tray.entries] == ["Open Mibo", "Settings", "Quit"]
        linux.tray.opened()
        assert shown.press_close() is False and app.hidden
        app.close()
    linux.person = person
    app = window.AppWindow("http://127.0.0.1:1/", storage=tmp_path, background=lambda: True, start_hidden=True)
    assert app.run() is True


def test_on_a_linux_desktop_without_a_tray_closing_ends_the_app_and_says_what_ends(linux, tmp_path) -> None:
    linux.has_tray = False
    app = window.AppWindow("http://127.0.0.1:1/", storage=tmp_path, background=lambda: True,
                           parting=lambda: "Only while Mibo is open.")
    assert app.run() is True and app.can_hide is False and linux.outside == ["Only while Mibo is open."]


@pytest.mark.parametrize(("given", "place"), [
    ("/Users/me/Desktop/report.docx", "/Users/me/Desktop/report.docx"), (("/home/me/report.docx",), "/home/me/report.docx"),
    (None, ""), ((), "")])
def test_the_place_picked_to_save_is_read_whole_on_every_system(tmp_path, webview, given, place) -> None:
    webview.FileDialog = SimpleNamespace(SAVE=1)
    app = window.AppWindow("http://127.0.0.1:1/", storage=tmp_path)
    # pywebview gives the path alone on macOS, a tuple elsewhere, nothing when cancelled.
    app._window = SimpleNamespace(create_file_dialog=lambda kind, save_filename: given)
    assert app.pick_save("report.docx") == place


# -- the title bar the page draws on Windows --------------------------------------

def _frameless(monkeypatch, *, regions: bool):
    """Windows, with the native steps stood in for; what the two on the window were asked to do."""
    done = {"stripped": 0, "undone": 0}

    def strip(shown):
        done["stripped"] += 1
        return object(), lambda: done.__setitem__("undone", done["undone"] + 1)

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(native, "own_process", lambda: None)
    monkeypatch.setattr(native, "strip_title_bar", strip)
    monkeypatch.setattr(winforms, "text_menus", lambda shown: regions)
    return done


def test_on_windows_the_title_bar_goes_before_the_window_shows(webview, tmp_path, monkeypatch) -> None:
    done = _frameless(monkeypatch, regions=True)
    seen = {}

    def person(shown) -> None:
        app.frame_seen()
        seen["frameless"] = app.frameless
        shown.press_close()

    webview.person = person
    app = window.AppWindow("http://127.0.0.1:1/", storage=tmp_path)
    assert app.run() is True
    assert seen == {"frameless": True} and done == {"stripped": 1, "undone": 0}


def test_a_webview_whose_page_cannot_move_the_window_keeps_the_title_bar(webview, tmp_path, monkeypatch) -> None:
    done = _frameless(monkeypatch, regions=False)
    seen = {}

    def person(shown) -> None:
        seen["frameless"] = app.frameless
        shown.press_close()

    webview.person = person
    app = window.AppWindow("http://127.0.0.1:1/", storage=tmp_path)
    assert app.run() is True
    assert seen == {"frameless": False} and done == {"stripped": 1, "undone": 1}


@pytest.mark.parametrize("asks, undone", [(True, 0), (False, 1)])
def test_a_page_that_never_draws_the_bar_gives_the_window_its_own_back(webview, tmp_path, monkeypatch,
                                                                         asks, undone) -> None:
    done = _frameless(monkeypatch, regions=True)
    monkeypatch.setattr(window, "PAGE_WITHIN", 1.0)
    seen = {}

    def person(shown) -> None:
        watches = _frame_watches()
        if asks:
            app.frame_seen()
        seen["watched"] = _ended(watches)
        seen["frameless"] = app.frameless
        shown.press_close()

    webview.person = person
    app = window.AppWindow("http://127.0.0.1:1/", storage=tmp_path)
    assert app.run() is True
    assert seen == {"watched": True, "frameless": asks} and done["undone"] == undone


def test_elsewhere_the_window_keeps_its_title_bar(webview, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(native, "strip_title_bar", lambda shown: pytest.fail("only Windows drops the title bar"))
    app = window.AppWindow("http://127.0.0.1:1/", storage=tmp_path)
    assert app.run() is True and app.frameless is False
    assert app.control("minimize") is False, "nothing to do once it closed"


def test_the_pages_buttons_do_what_a_title_bars_do(webview, tmp_path) -> None:
    seen = {}

    def person(shown) -> None:
        seen["before"] = [app.control(action) for action in ("minimize", "maximize", "restore")]
        seen["calls"] = list(shown.calls)
        seen["unknown"] = app.control("format-disk")
        shown.events.maximized.fire()
        seen["maximized"] = app.maximized
        shown.events.restored.fire()
        seen["restored"] = app.maximized
        # Close goes the way the system's button does: here nothing asks, so it closes.
        seen["close"] = app.control("close")

    webview.person = person
    app = window.AppWindow("http://127.0.0.1:1/", storage=tmp_path)
    assert app.control("close") is False, "no window yet"
    assert app.run() is True
    assert seen == {"before": [True, True, True], "calls": ["minimize", "maximize", "restore"],
                    "unknown": False, "maximized": True, "restored": False, "close": True}
    assert webview.window.calls[-1] == "destroy"


def test_a_window_closed_before_its_page_asked_is_left_alone(webview, tmp_path, monkeypatch) -> None:
    done = _frameless(monkeypatch, regions=True)
    monkeypatch.setattr(window, "PAGE_WITHIN", 1.0)
    watches: list = []

    def person(shown) -> None:
        watches.extend(_frame_watches())
        shown.press_close()

    webview.person = person
    app = window.AppWindow("http://127.0.0.1:1/", storage=tmp_path)
    assert app.run() is True
    assert _ended(watches)
    assert done["undone"] == 0, "nothing is done to a window that is gone"


def test_the_page_is_told_when_the_window_comes_to_the_front_and_when_another_does(webview, tmp_path, monkeypatch) -> None:
    _frameless(monkeypatch, regions=True)
    app = window.AppWindow("http://127.0.0.1:1/", storage=tmp_path)
    form = types.SimpleNamespace(Activated=Event(), Deactivate=Event())
    monkeypatch.setattr(app, "_on_ui", lambda action: action())
    heard = []

    def person(shown) -> None:
        monkeypatch.setattr(app, "_tell", lambda view, script: heard.append((app.front, script)))
        for event in (form.Deactivate, form.Activated):
            for handler in event.handlers:
                handler(form, None)
        shown.press_close()

    webview.person = person
    create = webview.create_window

    def creating(*args, **options):
        shown = create(*args, **options)
        shown.native = form
        return shown
    webview.create_window = creating
    assert app.front is True and app.run() is True
    assert heard == [(False, "window.paFrame && paFrame()"), (True, "window.paFrame && paFrame()")]


def test_a_link_that_leaves_the_app_opens_in_the_persons_default_browser(monkeypatch, tmp_path) -> None:
    opened = []
    monkeypatch.setattr(window.webbrowser, "open", opened.append)
    window.AppWindow("http://127.0.0.1:1/", storage=tmp_path).open_link("https://shore.example/tides")
    until(lambda: opened == ["https://shore.example/tides"], 5, 0.01, "the link")
