"""How large the person has the app's own page (Ctrl and +, − or the wheel), from one run to the next: the page runs in
WebView2's private mode, which forgets it (the site's view beside the chat keeps its own, panemenus.py). The keys are
read here: pywebview turns the engine's own off."""
from __future__ import annotations

import json
import threading
from pathlib import Path

from mibo.store.storage import atomic_write_text
from mibo.window.panemenus import ZOOM_STEPS

FILE = "window.json"
# [own choice] Past these the window's own controls can no longer be read or reached at its smallest size.
LEAST, MOST = 0.5, 3.0
# [own choice] A turn of the wheel is many steps: the last one is kept, this long after it.
PAUSE_S = 0.5


class PageZoom:
    """On the window's thread: the page of `view` at its kept size, and each size the person gives it kept."""

    def __init__(self, view, folder: Path) -> None:
        self._view, self._file = view, Path(folder) / FILE
        self._size = self._read()
        self._loading = False
        self._writing = threading.Timer(PAUSE_S, self._keep)
        self._one = threading.Lock()
        view.ZoomFactorChanged += self._changed
        view.KeyDown += self._key
        view.CoreWebView2.NavigationStarting += self._starting
        view.CoreWebView2.NavigationCompleted += self._loaded
        view.ZoomFactor = self._size

    def _read(self) -> float:
        try:
            size = float(json.loads(self._file.read_text(encoding="utf-8"))["zoom"])
        except (OSError, ValueError, KeyError, TypeError):
            return 1.0
        return min(MOST, max(LEAST, size))

    def _keep(self) -> None:
        # The size as it is now: a write that waited for another leaves the last one.
        with self._one:
            atomic_write_text(self._file, json.dumps({"zoom": self._size}))

    def _starting(self, sender, args) -> None:
        self._loading = True

    def _loaded(self, sender, args) -> None:
        # WebView2 gives a page that loads again the size set here last, not the one the person made of it.
        self._loading = False
        self._view.ZoomFactor = self._size

    def _changed(self, sender, args) -> None:
        size = round(float(self._view.ZoomFactor), 3)
        if self._loading or size == self._size:
            return
        self._size = size
        self._writing.cancel()
        self._writing = threading.Timer(PAUSE_S, self._keep)
        self._writing.start()

    def _key(self, sender, args) -> None:
        """Ctrl + and Ctrl − go a browser's step, Ctrl 0 back to 100 %."""
        from System.Windows.Forms import Keys  # noqa: PLC0415 platform
        if not args.Control or args.Alt:
            return
        steps = [step for step in ZOOM_STEPS if LEAST <= step <= MOST]
        if args.KeyCode in (Keys.D0, Keys.NumPad0):
            to = 1.0
        elif args.KeyCode in (Keys.Oemplus, Keys.Add):
            to = next((step for step in steps if step > self._size + 0.01), MOST)
        elif args.KeyCode in (Keys.OemMinus, Keys.Subtract):
            to = next((step for step in reversed(steps) if step < self._size - 0.01), LEAST)
        else:
            return
        args.Handled = True
        self._view.ZoomFactor = to
        # WebView2 tells of a size the person made with the wheel alone, not of one set here.
        self._changed(None, None)
