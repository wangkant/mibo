"""The app keeps one taskbar button, its window's: the small chat beside the figure fades in and out without WinForms putting the
taskbar button of the window it was made as back on it. Over stand-ins for Windows' calls."""
from __future__ import annotations

import threading
import types

from mibo.window import native, petchat, winforms
from mibo.window.native import GWL_EXSTYLE, WS_EX_APPWINDOW, WS_EX_LAYERED, WS_EX_TOOLWINDOW

CHAT = 9


class User32:
    """Each window's extended style and opacity; the small chat is dressed as a panel (petchat.Compact._make)."""

    def __init__(self) -> None:
        self.ex = {CHAT: WS_EX_TOOLWINDOW}
        self.alpha: dict[int, int] = {}

    def GetWindowLongW(self, hwnd: int, index: int) -> int:
        assert index == GWL_EXSTYLE
        return self.ex[hwnd]

    def SetWindowLongW(self, hwnd: int, index: int, value: int) -> None:
        assert index == GWL_EXSTYLE
        self.ex[hwnd] = value

    def SetLayeredWindowAttributes(self, hwnd: int, key: int, alpha: int, flags: int) -> None:
        assert flags == native.LWA_ALPHA
        self.alpha[hwnd] = alpha

    def SetWindowPos(self, *args) -> None:
        pass

    def GetForegroundWindow(self) -> int:
        return 0

    def SetForegroundWindow(self, hwnd: int) -> None:
        pass


def test_a_window_turns_see_through_and_back_with_its_other_styles_kept() -> None:
    user32 = User32()
    native.opacity(user32, CHAT, 0.5)
    assert user32.ex[CHAT] == WS_EX_TOOLWINDOW | WS_EX_LAYERED and user32.alpha[CHAT] == 128
    native.opacity(user32, CHAT, 0)
    assert user32.alpha[CHAT] == 0
    native.opacity(user32, CHAT, 1)
    assert user32.ex[CHAT] == WS_EX_TOOLWINDOW, "opaque again, no longer layered, still off the taskbar"


class Form:
    """The small chat's form. WinForms' Form.Opacity puts back the styles the form was made with, WS_EX_APPWINDOW among them,
    each time it turns see-through or opaque: it must not be touched."""

    def __init__(self) -> None:
        self.browser = types.SimpleNamespace(webview=types.SimpleNamespace(Focus=lambda: None))

    def __setattr__(self, name: str, value) -> None:
        assert name != "Opacity", "Form.Opacity gives the small chat a taskbar button"
        super().__setattr__(name, value)

    def Show(self) -> None:
        pass

    def Activate(self) -> None:
        pass

    def Hide(self) -> None:
        pass


def test_the_small_chat_fades_in_and_out_as_a_panel_off_the_taskbar(monkeypatch) -> None:
    user32 = User32()
    owner = types.SimpleNamespace(_pet=object(), _attached=False, _hushed=False, _user32=user32, _pet_scale=1.0,
                                  _on_pet=lambda action: action(), _tell=lambda view, script: None)
    monkeypatch.setattr(petchat, "_motion", lambda: True)
    monkeypatch.setattr(petchat.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(winforms, "wake", lambda view: None)
    monkeypatch.setattr(winforms, "rest", lambda view: None)
    chat = petchat.Compact(owner)
    monkeypatch.setattr(chat, "_spot", lambda: (10, 20, 380, 520, 1))
    chat.window = types.SimpleNamespace(native=Form(), evaluate_js=lambda script: None,
                                        events=types.SimpleNamespace(loaded=threading.Event()))
    chat.hwnd = CHAT
    chat.show()
    assert chat.out and user32.ex[CHAT] == WS_EX_TOOLWINDOW
    chat.away()
    assert not chat.out and user32.alpha[CHAT] == 0 and not user32.ex[CHAT] & WS_EX_APPWINDOW
