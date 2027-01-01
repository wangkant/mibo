"""A reply that finished (window.notify with `away`, app/chatroutes.py) is told by the system's notification only while the
app is not the one in front, on every system: Windows' icon, Qt's tray, macOS' own notifications and GTK's notifier. Its
words come on one line, cut where every notification is, and a press on it opens the chat it was said in. A reminder
is still shown over the app (macOS, Qt). Codex notifies only when its view is not focused (tui notifications.rs)."""
from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest
from harness.window import stand_in_webview

from mibo.window import app as window
from mibo.window import cocoa, notifier

REPLY = "Here are the fares:\n\n" + "Lisbon 40 euros. " * 20


@pytest.fixture
def webview(monkeypatch):
    return stand_in_webview(monkeypatch)


def _opened(monkeypatch, tmp_path, webview, person) -> window.AppWindow:
    """The window, with `person(app)` done while it is up."""
    app = window.AppWindow("http://127.0.0.1:1/", storage=tmp_path)

    def up(shown) -> None:
        person(app)
        shown.press_close()
    webview.person = up
    assert app.run() is True
    return app


@pytest.mark.parametrize("in_front", [True, False])
def test_on_windows_the_icon_tells_it_only_with_another_window_in_front_and_a_press_opens_its_chat(
        webview, tmp_path, monkeypatch, in_front) -> None:
    balloons, opened = [], []

    def person(app) -> None:
        app._window.native = object()
        monkeypatch.setitem(sys.modules, "System.Windows.Forms",
                            SimpleNamespace(Form=SimpleNamespace(ActiveForm=app._window.native if in_front else None)))
        app._tray = SimpleNamespace(ShowBalloonTip=lambda *args: balloons.append(args[1:3]))
        app._tray_info, app._on_ui = None, lambda action: action()
        app.open_at = opened.append
        app.notify(REPLY, to="chat/a1", away=True)
        app._told_click(None, None)
        app._tray = None
    _opened(monkeypatch, tmp_path, webview, person)
    if in_front:
        assert balloons == []
    else:
        ((head, words),) = balloons
        assert head == "Mibo" and words == " ".join(REPLY.split())[:200] and "\n" not in words
        assert opened == ["chat/a1"]


@pytest.mark.parametrize("active", [True, False])
def test_in_a_qt_tray_a_reply_waits_for_the_app_to_be_left_and_a_reminder_does_not(
        webview, tmp_path, monkeypatch, active) -> None:
    said = []

    def person(app) -> None:
        app._window.native = SimpleNamespace(isActiveWindow=lambda: active)
        app._qt, app._on_ui = True, lambda action: action()
        app._tray = SimpleNamespace(say=lambda head, words: said.append(words))
        app.notify("Lisbon, 40 euros.", to="chat", away=True)
        app.notify("Take the pill")
        app._tray, app._qt = None, False
    _opened(monkeypatch, tmp_path, webview, person)
    assert said == (["Take the pill"] if active else ["Lisbon, 40 euros.", "Take the pill"])


@pytest.mark.parametrize("active", [True, False])
def test_on_a_mac_a_reply_is_told_only_while_another_app_is_in_front(webview, tmp_path, monkeypatch, active) -> None:
    told, asked, queued = [], [], []
    monkeypatch.setattr(cocoa, "active", lambda: asked.append("front?") or active)

    def person(app) -> None:
        app._dock, app._notices = True, SimpleNamespace(tell=lambda head, words, to: told.append((words, to)))
        app._on_ui = queued.append
        app.notify("Lisbon, 40 euros.", to="chat/a1", away=True)
        app.notify("Take the pill", True)
        # AppKit is asked what is in front on its own thread, not on the one that told.
        assert asked == []
        for action in queued:
            action()
        del app._on_ui
        app._dock, app._notices = False, None
    _opened(monkeypatch, tmp_path, webview, person)
    reminder = ("Take the pill", "")
    assert told == ([reminder] if active else [reminder, ("Lisbon, 40 euros.", "chat/a1")])


@pytest.mark.parametrize("attended", [True, False])
def test_with_gtk_alone_a_reply_is_told_once_the_window_is_put_away(webview, tmp_path, monkeypatch, attended) -> None:
    told = []
    monkeypatch.setattr(notifier, "tell", lambda head, words: told.append(words))

    def person(app) -> None:
        was = app._dock, app._minimized, app.hidden
        app._dock, app._minimized, app.hidden = False, False, not attended
        assert app.attended() is attended
        app.notify("Lisbon, 40 euros.", to="chat", away=True)
        app._dock, app._minimized, app.hidden = was
    _opened(monkeypatch, tmp_path, webview, person)
    assert told == ([] if attended else ["Lisbon, 40 euros."])
