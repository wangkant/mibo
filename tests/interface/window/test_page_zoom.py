"""The size the person gives the app's own page (window/pagezoom.py) is there at the next start and after the page loads
again, and Ctrl with +, − and 0 changes it; with a stand-in for the page's WebView2, and for WebKit's and Qt's page."""
from __future__ import annotations

import json
import sys
import types

import pytest
from harness.window import Event

from mibo.window import pagezoom


class View:
    """A WebView2 as far as its size goes: one set here is the page's own from then on and told to nobody; one the person
    makes lasts until the page loads again, and is told."""

    def __init__(self) -> None:
        self.ZoomFactorChanged, self.KeyDown = Event(), Event()
        self.CoreWebView2 = types.SimpleNamespace(NavigationStarting=Event(), NavigationCompleted=Event())
        self._size = self._set = 1.0

    def _tell(self, event, args=None) -> None:
        for handler in event.handlers:
            handler(self, args)

    @property
    def ZoomFactor(self) -> float:
        return self._size

    @ZoomFactor.setter
    def ZoomFactor(self, size: float) -> None:
        self._set = self._size = size

    def person(self, size: float) -> None:
        changed, self._size = size != self._size, size
        if changed:
            self._tell(self.ZoomFactorChanged)

    def load(self) -> None:
        self._tell(self.CoreWebView2.NavigationStarting)
        self.person(self._set)
        self._tell(self.CoreWebView2.NavigationCompleted)


@pytest.fixture
def kept(tmp_path, monkeypatch):
    monkeypatch.setattr(pagezoom, "PAUSE_S", 0)
    return tmp_path / pagezoom.FILE


def _said(kept) -> float:
    return json.loads(kept.read_text(encoding="utf-8"))["zoom"]


def test_the_page_keeps_the_size_the_person_gave_it_at_the_next_start_and_when_it_loads_again(kept):
    view = View()
    zoom = pagezoom.PageZoom(view, kept.parent)
    assert view.ZoomFactor == 1.0 and not kept.exists()
    for size in (1.25, 1.5):
        view.person(size)
        zoom._writing.join()
        assert _said(kept) == size
    written = zoom._writing
    view.load()
    assert view.ZoomFactor == 1.5 and zoom._writing is written, "the load's own steps are no choice of theirs"
    later = View()
    pagezoom.PageZoom(later, kept.parent)
    assert later.ZoomFactor == 1.5


def test_ctrl_and_plus_minus_or_0_change_the_size_as_a_browser_does(kept, monkeypatch):
    keys = types.SimpleNamespace(D0="0", NumPad0="pad 0", Oemplus="+", Add="pad +", OemMinus="-", Subtract="pad -")
    for name, module in (("System", {}), ("System.Windows", {}), ("System.Windows.Forms", {"Keys": keys})):
        monkeypatch.setitem(sys.modules, name, types.SimpleNamespace(**module))
    kept.write_text('{"zoom": 1.5}', encoding="utf-8")
    view = View()
    zoom = pagezoom.PageZoom(view, kept.parent)

    def press(key: str, control: bool = True, alt: bool = False) -> bool:
        pressed = types.SimpleNamespace(Control=control, Alt=alt, KeyCode=key, Handled=False)
        view._tell(view.KeyDown, pressed)
        return pressed.Handled
    for other in (("0", False), ("1",), ("+", False), ("+", True, True)):
        assert not press(*other) and view.ZoomFactor == 1.5
    for key, size in (("+", 1.75), ("pad +", 2.0), ("-", 1.75), ("pad -", 1.5), ("-", 1.25), ("0", 1.0)):
        assert press(key) and view.ZoomFactor == size
    for _ in range(9):
        press("+")
    assert view.ZoomFactor == 3.0, "no larger than its controls can be reached at"
    press("0")
    zoom._writing.join()
    assert _said(kept) == 1.0


def test_elsewhere_too_its_size_goes_a_browser_s_steps_and_is_kept(kept):
    given = []
    size = pagezoom.KeptSize(kept.parent, given.append)
    for way in (1, 1, -1, 0, -1):
        size.step(way)
    assert given == [1.1, 1.25, 1.1, 1.0, 0.9]
    size._writing.join()
    assert _said(kept) == 0.9
    later = []
    pagezoom.KeptSize(kept.parent, later.append).again()
    assert later == [0.9]


@pytest.mark.parametrize("text, size", [("", 1.0), ("[]", 1.0), ('{"zoom": "wide"}', 1.0), ('{"zoom": 0.1}', 0.5),
                                        ('{"zoom": 9}', 3.0)])
def test_a_size_that_cannot_be_read_or_used_never_leaves_the_page_out_of_reach(kept, text, size):
    kept.write_text(text, encoding="utf-8")
    view = View()
    pagezoom.PageZoom(view, kept.parent)
    assert view.ZoomFactor == size
