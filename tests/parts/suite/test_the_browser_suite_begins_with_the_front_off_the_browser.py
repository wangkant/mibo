"""Each page of tools/hostile_moves.py opens while another program has the front (tools/outside.py aside): a Chromium browser
answers a page's own confirm() and prompt() with Cancel where the page is not in its window activated last, and the test's own
blank window of it left in front was that one."""
from __future__ import annotations

import sys

import pytest

if sys.platform != "win32":
    pytest.skip("the browser suite works windows of Windows", allow_module_level=True)

import outside

from mibo.system import win32

BROWSER, DESKTOP, NOTEPAD = r"C:\Browser\chrome.exe", 65552, r"C:\Windows\notepad.exe"


@pytest.fixture
def screen(monkeypatch):
    """The window in front by its program; what was pressed and given the front."""
    state = {"front": BROWSER, "given": [], "keys": []}
    monkeypatch.setattr(outside, "program", lambda name: BROWSER.upper() if name == "chrome" else "")
    monkeypatch.setattr(win32, "foreground", lambda: 7)
    monkeypatch.setattr(win32, "pid_of", lambda hwnd: 70)
    monkeypatch.setattr(win32, "exe_of", lambda pid: state["front"])
    monkeypatch.setattr(win32.user32, "GetShellWindow", lambda: DESKTOP)
    monkeypatch.setattr(win32, "chord", state["keys"].append)

    def give_back(hwnd):
        state["given"].append(hwnd)
        state["front"] = state.pop("then", NOTEPAD)
    monkeypatch.setattr(win32, "give_back", give_back)
    return state


def test_a_window_of_the_browser_in_front_gives_the_front_to_the_desktop(screen):
    outside.aside("chrome")
    assert screen["given"] == [DESKTOP] and screen["keys"] == []


def test_where_windows_holds_the_front_a_key_that_means_nothing_lets_it_go(screen):
    screen["then"] = BROWSER
    outside.aside("chrome")
    assert screen["given"] == [DESKTOP, DESKTOP] and screen["keys"] == [[outside.NO_KEY]]


def test_another_program_in_front_keeps_it(screen):
    screen["front"] = NOTEPAD
    outside.aside("chrome")
    assert screen["given"] == [] and screen["keys"] == []


def test_each_page_of_the_suite_opens_once_the_front_is_off_the_browser(monkeypatch):
    import hostile_moves
    done = []
    monkeypatch.setattr(outside, "aside", lambda name: done.append(("aside", name)))
    monkeypatch.setattr(outside.Outside, "open", lambda self, url: done.append(("open", url)))
    way = hostile_moves.Way.__new__(hostile_moves.Way)
    way.name = "edge"
    way.open("http://localhost/86")
    assert done == [("aside", "edge"), ("open", "http://localhost/86")]
