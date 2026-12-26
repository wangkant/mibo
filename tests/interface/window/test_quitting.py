"""Quitting the app (window/quitting.py): it closes at once, an update that waited is installed then, and the computer
shutting down is never held up. The window is stood in for."""
from __future__ import annotations

import sys
import types

from harness.wait import until

from mibo.window import app as window


def test_quitting_installs_what_waited_and_closes(tmp_path, monkeypatch):
    did: list = []
    made = window.AppWindow("http://127.0.0.1:1/", storage=tmp_path, quitting=lambda: did.append("quitting"))
    monkeypatch.setattr(made, "close", lambda: did.append("close"))
    made._quit_click(None, None)
    until(lambda: did == ["quitting", "close"], 5, 0.01, "what quitting did")


class Heard(list):
    """A .NET event: its handlers, in the order they were added."""

    def __iadd__(self, handler):
        self.append(handler)
        return self


def test_the_computer_shutting_down_takes_the_windows_refusal_back(tmp_path, monkeypatch):
    reasons = types.SimpleNamespace(WindowsShutDown="shut", UserClosing="user")
    monkeypatch.setitem(sys.modules, "System", types.ModuleType("System"))
    for name in ("System.Windows", "System.Windows.Forms"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    sys.modules["System.Windows.Forms"].CloseReason = reasons
    closing, made = Heard(), window.AppWindow("http://127.0.0.1:1/", storage=tmp_path)
    made._window = types.SimpleNamespace(native=types.SimpleNamespace(FormClosing=closing))
    made._let_session_end()
    held = {}
    for why in ("shut", "user"):
        # pywebview's own handler has refused by then (_closing).
        args = types.SimpleNamespace(CloseReason=why, Cancel=True)
        for handler in made._window.native.FormClosing:
            handler(None, args)
        held[why] = args.Cancel
    assert held == {"shut": False, "user": True}
