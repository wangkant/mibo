"""How large the person has the app's own page (the wheel, or Ctrl and +, − or 0, Command on a Mac), from one run to the
next: the page runs in its engine's private mode, which forgets it. The keys are read here or in
the menu bar (cocoa.py): pywebview turns the engine's own off."""
from __future__ import annotations

import json
import threading
from collections.abc import Callable
from pathlib import Path

from mibo.store.storage import atomic_write_text

FILE = "window.json"
# The engine's own zoom steps (Chromium's).
ZOOM_STEPS = (0.25, 0.33, 0.5, 0.67, 0.75, 0.8, 0.9, 1.0, 1.1, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0, 4.0, 5.0)
# [own choice] Past these the window's own controls can no longer be read or reached at its smallest size.
LEAST, MOST = 0.5, 3.0
# [own choice] A turn of the wheel is many steps: the last one is kept, this long after it.
PAUSE_S = 0.5


class KeptSize:
    """The page's size as the person last gave it, in the home; `give` sets one on the page."""

    def __init__(self, folder: Path, give: Callable[[float], None]) -> None:
        self._file, self._give = Path(folder) / FILE, give
        self._size = self._read()
        self._writing = threading.Timer(PAUSE_S, self._keep)
        self._one = threading.Lock()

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

    def _taken(self, size: float) -> None:
        if size == self._size:
            return
        self._size = size
        self._writing.cancel()
        self._writing = threading.Timer(PAUSE_S, self._keep)
        self._writing.start()

    def again(self) -> None:
        """The kept size on a page just loaded."""
        self._give(self._size)

    def step(self, way: int) -> None:
        """A browser's step larger (1) or smaller (-1), or back to 100 % (0)."""
        steps = [step for step in ZOOM_STEPS if LEAST <= step <= MOST]
        if way > 0:
            to = next((step for step in steps if step > self._size + 0.01), MOST)
        elif way < 0:
            to = next((step for step in reversed(steps) if step < self._size - 0.01), LEAST)
        else:
            to = 1.0
        self._give(to)
        self._taken(to)


class PageZoom(KeptSize):
    """On the window's thread: the page of a WebView2, `view`, at its kept size, and each size the person gives it kept."""

    def __init__(self, view, folder: Path) -> None:
        super().__init__(folder, lambda size: setattr(view, "ZoomFactor", size))
        self._view, self._loading = view, False
        view.ZoomFactorChanged += self._changed
        view.KeyDown += self._key
        view.CoreWebView2.NavigationStarting += self._starting
        view.CoreWebView2.NavigationCompleted += self._loaded
        self.again()

    def _starting(self, sender, args) -> None:
        self._loading = True

    def _loaded(self, sender, args) -> None:
        # WebView2 gives a page that loads again the size set here last, not the one the person made of it.
        self._loading = False
        self.again()

    def _changed(self, sender, args) -> None:
        # WebView2 tells of a size the person made with the wheel alone, not of one set here.
        if not self._loading:
            self._taken(round(float(self._view.ZoomFactor), 3))

    def _key(self, sender, args) -> None:
        from System.Windows.Forms import Keys  # noqa: PLC0415 platform
        if not args.Control or args.Alt:
            return
        if args.KeyCode in (Keys.D0, Keys.NumPad0):
            way = 0
        elif args.KeyCode in (Keys.Oemplus, Keys.Add):
            way = 1
        elif args.KeyCode in (Keys.OemMinus, Keys.Subtract):
            way = -1
        else:
            return
        args.Handled = True
        self.step(way)
