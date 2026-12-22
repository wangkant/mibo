"""The bar the page draws where the window has no title bar of its own (app.js renderFrame): its buttons are as high as
the bar, and it steps back while another window is in front, which window/app.py tells it."""
from __future__ import annotations

import pytest
from harness.model import say
from harness.page import measured

pytestmark = pytest.mark.browser

BAR = """() => { const colour = (of) => getComputedStyle(document.querySelector(of)).color;
  const box = document.getElementById("window-close").getBoundingClientRect();
  return { title: colour(".titlebar-title"), close: colour("#window-close"), high: box.height, top: box.top,
           bar: document.getElementById("titlebar").clientHeight }; }"""


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_the_window_s_buttons_fill_the_bar_which_steps_back_while_another_window_is_in_front(
        app, model, browser, scheme):
    app.post("/api/look/toured")
    measured(app)
    kept = app.post("/api/chats", {}).json()["id"]
    model.script(say("Low tide at six."))
    app.post("/api/chat", {"text": "When is low tide?", "chat": kept})
    page = browser.open(app)
    p = page.page
    p.emulate_media(color_scheme=scheme, reduced_motion="reduce")
    front = {"front": True}
    p.route("**/api/window", lambda route: route.fulfill(json={
        "frameless": True, "maximized": False, "figure": "mibo", "goto": f"chat/{kept}", **front}))
    p.evaluate("paFrame()")
    p.locator("body.frameless .titlebar-title").wait_for()
    at_front = p.evaluate(BAR)
    # The whole height of the bar takes the press, the pixels at the window's edge too.
    assert at_front["high"] == at_front["bar"] and at_front["top"] == 0
    front["front"] = False
    p.evaluate("paFrame()")
    p.locator("body.behind").wait_for()
    p.wait_for_function("() => document.getAnimations().every((motion) => motion.playState !== 'running')")
    behind = p.evaluate(BAR)
    assert behind["title"] != at_front["title"] and behind["close"] != at_front["close"]
    # Under the pointer a button of the window is as ever.
    p.locator("#window-minimize").hover()
    p.wait_for_function("() => document.getAnimations().every((motion) => motion.playState !== 'running')")
    ink = "() => getComputedStyle(document.querySelector('#window-minimize')).color"
    assert p.evaluate(ink) != behind["close"]
    front["front"] = True
    p.evaluate("paFrame()")
    p.locator("body:not(.behind)").wait_for()
    assert page.errors == []
