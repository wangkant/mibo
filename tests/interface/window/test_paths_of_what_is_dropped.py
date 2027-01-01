"""What is dropped on the app window from Explorer: each page loaded on Windows hears the drop through pywebview, which alone
is given the full paths, and tells its page the [name, path] pairs (chat.js "pa-dropped"). pywebview is stood in for: nothing
is drawn and nothing is dropped for real."""
from __future__ import annotations

import json
import types

from harness.window import Event, stand_in_webview

from mibo.window import app as window


def test_a_drop_with_full_paths_is_told_to_the_page_and_one_without_is_not(monkeypatch, tmp_path) -> None:
    webview = stand_in_webview(monkeypatch)
    app = window.AppWindow("http://127.0.0.1:1/#token=t", storage=tmp_path / "webview")
    app._create(webview, True)
    drops = Event()
    app._window.dom = types.SimpleNamespace(document=types.SimpleNamespace(events=types.SimpleNamespace(drop=drops)))
    told = []
    monkeypatch.setattr(app, "_tell", lambda view, script: told.append((view, script)))
    # Each page loaded hears drops anew: pywebview forgets a page's handlers when the next one loads.
    assert app._hear_drops in app._window.events.loaded.handlers
    app._hear_drops()
    (heard,) = drops.handlers
    folder = str(tmp_path / "Films")
    heard({"type": "drop", "dataTransfer": {"files": [{"name": "Films", "pywebviewFullPath": folder},
                                                      {"name": "shot.png"}]}})
    heard({"type": "drop", "dataTransfer": {"files": [{"name": "shot.png"}]}})
    (view, script), = told
    assert view is app._window
    assert script == f'document.dispatchEvent(new CustomEvent("pa-dropped", {{detail: {json.dumps([["Films", folder]])}}}))'
