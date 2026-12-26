"""How large the app window is: no larger than its screen when it opens (native.fit_screen), and at the text size they
chose."""
from __future__ import annotations

import contextlib
import os
import subprocess
import sys
from pathlib import Path

import pytest

from mibo import consoles
from mibo.window import native
from mibo.window.app import SIZE

ROOT = Path(consoles.__file__).parents[1]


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


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' text size")
def test_the_text_size_is_what_windows_keeps_and_1_until_it_is_first_changed(monkeypatch):
    import winreg
    seen = []
    monkeypatch.setattr(winreg, "OpenKey", lambda hive, name: seen.append((hive, name)) or contextlib.nullcontext("key"))
    monkeypatch.setattr(winreg, "QueryValueEx", lambda key, name: (225, winreg.REG_DWORD))
    assert native.text_size() == 2.25 and seen == [(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Accessibility")]

    def unset(key, name):
        raise FileNotFoundError(name)
    monkeypatch.setattr(winreg, "QueryValueEx", unset)
    assert native.text_size() == 1.0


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
# At a text size of 200 % it has the room of the same page: twice the size.
native.text_size = lambda: 2.0
form.Size = Size(300, 200)
native.fit_screen(types.SimpleNamespace(native=form))
print(form.Width == 600, form.Height == 400)
form.Dispose()
"""


@pytest.mark.skipif(sys.platform != "win32", reason="a WinForms form")
def test_a_form_asked_larger_than_any_screen_is_laid_inside_its_screen_before_it_shows():
    # In its own process, as the window's: .NET is loaded there and nowhere in the tests. The form is never shown.
    done = subprocess.run([sys.executable, "-c", FORM], capture_output=True, text=True, timeout=120, check=True,
                          cwd=ROOT, env={**os.environ, "PYTHONPATH": str(ROOT)}, creationflags=consoles.NO_WINDOW)
    assert done.stdout.split() == ["True"] * 4, done.stdout + done.stderr
