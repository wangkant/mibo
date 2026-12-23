"""How large the app window is: no larger than its screen when it opens (native.fit_screen), and with a web page in
front as wide as the sidebar, the chat and the page need (paneplace.roomed), which the page asks through its route."""
from __future__ import annotations

import os
import subprocess
import sys
import types
from pathlib import Path

import pytest
from harness.app import TOKEN

from mibo import consoles
from mibo.app import welcome
from mibo.panels import runtime
from mibo.window import native, paneplace
from mibo.window.app import SIZE

ROOT = Path(consoles.__file__).parents[1]
OWN = {welcome.TOKEN_HEADER: TOKEN, runtime.WINDOW_HEADER: "its-key"}
# What the page asks at 100% (browse.js): the sidebar, a site at a desktop layout's width and the
# chat at its widest; and the sidebar, the chat at its least and the least a page keeps.
WIDE, LEAST = 264 + 1024 + 480, 264 + 380 + 600


@pytest.mark.parametrize("area, grown", [
    # 1920 x 1080 at 150%, and 1366 x 768: more than the share, so the chat keeps its place beside the page.
    ((1280, 672), (1244, 672)),
    ((1366, 720), (1244, 720)),
    # 1920 x 1080 at 125%: the share of the screen, the whole of its height.
    ((1536, 816), (1382, 816)),
    ((1920, 1032), (1728, 1032)),
    # Room for all the page asks: no wider than that, and a page's shape.
    ((2560, 1392), (1768, 1105)),
])
def test_a_window_grows_for_a_page_to_hold_the_chat_beside_it(area, grown):
    start = (min(SIZE[0], area[0]), min(SIZE[1], area[1]))
    assert paneplace.roomed(start, WIDE, LEAST, area, None) == grown
    assert grown[0] >= LEAST, "the three columns fit"


def test_a_screen_too_small_for_the_three_columns_is_filled_and_no_more():
    assert paneplace.roomed((1024, 600), WIDE, LEAST, (1024, 720), None) == (1024, 600)
    assert paneplace.roomed((900, 600), WIDE, LEAST, (1024, 720), None) == (1024, 640)


def test_a_window_already_larger_keeps_its_size():
    assert paneplace.roomed((1800, 1100), WIDE, LEAST, (2560, 1392), None) == (1800, 1100)
    assert paneplace.roomed((2560, 1392), WIDE, LEAST, (2560, 1392), None) == (2560, 1392)
    # Larger than its screen: it is not made smaller.
    assert paneplace.roomed((1400, 900), WIDE, LEAST, (1280, 672), None) == (1400, 900)


def test_the_size_the_person_gave_it_is_used_instead_of_the_page_s():
    assert paneplace.roomed((1200, 820), WIDE, LEAST, (1920, 1032), (1500, 900)) == (1500, 900)
    # Kept on a larger screen: the screen's, not past it.
    assert paneplace.roomed((1200, 672), WIDE, LEAST, (1280, 672), (1500, 900)) == (1280, 672)
    # A size kept narrower than the window is now does not shrink it.
    assert paneplace.roomed((1400, 900), WIDE, LEAST, (1920, 1032), (1300, 800)) == (1400, 900)


def test_a_size_kept_while_the_sidebar_folded_for_a_page_still_holds_the_chat():
    assert paneplace.roomed((1200, 820), WIDE, LEAST, (1920, 1032), (1100, 760)) == (1244, 820)
    # The person put the chat away: their size as it is.
    assert paneplace.roomed((1000, 700), 264 + 1024, 0, (1920, 1032), (1100, 760)) == (1100, 760)


def test_a_person_who_put_the_chat_away_is_given_the_site_s_width():
    assert paneplace.roomed((1200, 672), 264 + 1024, 0, (1280, 672), None) == (1200, 672)
    assert paneplace.roomed((1200, 820), 264 + 1024, 0, (1920, 1032), None) == (1288, 820)


@pytest.mark.parametrize("area, at", [
    # 1920 x 1080 at 150%: as high as the screen's work area, above the taskbar.
    ((0, 0, 1280, 672), (40, 0, 1200, 672)),
    ((0, 0, 2560, 1392), (680, 286, 1200, 820)),
    # A second screen at the left, and one smaller than the window both ways.
    ((-1920, 40, 1920, 1040), (-1560, 150, 1200, 820)),
    ((0, 0, 1024, 728), (0, 0, 1024, 728)),
])
def test_a_window_opens_in_the_middle_of_its_screen_and_no_larger(area, at):
    assert native.fitted(SIZE, area) == at


FORM = """
import clr, types
clr.AddReference('System.Windows.Forms'); clr.AddReference('System.Drawing')
from System.Drawing import Size
from System.Windows.Forms import Form, Screen
from mibo.window import native
# As pywebview makes it: the handle first, then a size, here one no screen holds. Never shown.
form = Form()
handle = form.Handle
form.Size = Size(9000, 9000)
native.fit_screen(types.SimpleNamespace(native=form))
area, at = Screen.FromHandle(handle).WorkingArea, form.Bounds
print(area.Contains(at), at.Width > 0 and at.Height > 0)
form.Dispose()
"""


@pytest.mark.skipif(sys.platform != "win32", reason="a WinForms form")
def test_a_form_asked_larger_than_any_screen_is_laid_inside_its_screen_before_it_shows():
    # In its own process, as the window's: .NET is loaded there and nowhere in the tests. The form is never shown.
    done = subprocess.run([sys.executable, "-c", FORM], capture_output=True, text=True, timeout=120, check=True,
                          cwd=ROOT, env={**os.environ, "PYTHONPATH": str(ROOT)}, creationflags=consoles.NO_WINDOW)
    assert done.stdout.split() == ["True", "True"], done.stdout + done.stderr



ROOM = """
import clr, sys
clr.AddReference('System.Windows.Forms'); clr.AddReference('System.Drawing')
from System.Drawing import Point, Rectangle, Size
from System.Windows.Forms import Form, Screen
from mibo.window import paneplace
class Window(Form):
    _scale = 1.0
form = Window()
handle = form.Handle
form.Bounds = Rectangle(Point(0, 0), Size(600, 500))
pane = paneplace.PlacedPane()
pane.form, pane._full, pane._roomed, pane._kept = form, False, None, {'size': None}
pane._room(900, 700, 1.0)
frame, area = form.Width - form.ClientSize.Width, Screen.FromControl(form).WorkingArea
print((form.Width, form.Height) == paneplace.roomed((600, 500), 900 + frame, 700 + frame, (area.Width, area.Height), None))
print(form.Width > 600)
pane._room(0, 0, 1.0)
print((form.Width, form.Height) == (600, 500))
form.Dispose()
"""


@pytest.mark.skipif(sys.platform != "win32", reason="a WinForms form")
def test_the_window_grows_when_a_page_comes_to_the_front_and_goes_back_after_it():
    done = subprocess.run([sys.executable, "-c", ROOM], capture_output=True, text=True, timeout=120, check=True,
                          cwd=ROOT, env={**os.environ, "PYTHONPATH": str(ROOT)}, creationflags=consoles.NO_WINDOW)
    assert done.stdout.split() == ["True", "True", "True"], done.stdout + done.stderr


def test_the_page_asks_for_its_room_from_its_own_window_alone(client):
    asked = []
    client.app.state.window = types.SimpleNamespace(
        is_own_page=lambda key: key == "its-key", browse_room=lambda *sizes: asked.append(sizes) or True)
    room = {"wide": WIDE, "least": LEAST, "scale": 1.25}
    assert client.post("/api/browser/room", json=room, headers=OWN).json() == {"ok": True}
    assert asked == [(float(WIDE), float(LEAST), 1.25)]
    assert client.post("/api/browser/room", json={"wide": 0, "least": 0, "scale": 1}, headers=OWN).json() == {"ok": True}
    for wrong in ({"wide": WIDE, "scale": 1}, {**room, "least": -1}, {**room, "least": "980"}, {**room, "scale": 0}):
        assert client.post("/api/browser/room", json=wrong, headers=OWN).status_code == 400, wrong
    assert client.post("/api/browser/room", json=room, headers={welcome.TOKEN_HEADER: TOKEN}).status_code == 400
    assert len(asked) == 2
