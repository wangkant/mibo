"""The page's own scripts against the app: `browser` opens the app's pages in the headless browser of each test
file (harness/page.py), and closes them after the test. With no browser here, the tests skip, and CI
turns that skip into a failure (MIBO_REQUIRE_BROWSER)."""
from __future__ import annotations

import types

import pytest
from harness.page import Browser, NoBrowser


# Playwright's sync API keeps an event loop running while its browser is open: the browser closes with each
# file's last test, so the coroutine tests after it can start their own loop.
@pytest.fixture(scope="module")
def headless_browser():
    try:
        started = Browser()
    except (ImportError, NoBrowser) as missing:
        pytest.skip(f"no headless browser: {missing}")
    yield started
    started.close()


@pytest.fixture
def app_window(app):
    """The app as its own window has it: a stand-in window whose page holds the key "own" and whose small chat the key
    "small"; it notifies nobody. A page has a key by its address (#frame=, #press=) or in its sessionStorage."""
    app.app.state.window = types.SimpleNamespace(
        frame_key="own", compact_key="small", is_own_page=lambda key: key == "own", pane=None, pet=False, can_hide=True,
        frameless=False, maximized=False, front=True, figure=lambda: "mibo", take_goto=lambda: "", frame_seen=lambda: None,
        notify=lambda text: None, pet_look=lambda: None)
    return app.app.state.window


@pytest.fixture
def browser(headless_browser):
    yield headless_browser
    headless_browser.close_pages()
