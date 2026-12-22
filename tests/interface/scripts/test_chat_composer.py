"""The chat's composer (chatcompose.js) with what is around it: text on the clipboard goes into the box as a quote
from the "+" menu, a file is sent with no words, a model chosen that lacks what the chat uses says so under the box,
a key typed while nothing takes text goes into the box, and a press on the composer's own edge puts the caret in it."""
from __future__ import annotations

import base64
import json
import re

import pytest
from harness.model import say
from harness.page import measured

pytestmark = pytest.mark.browser

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFBQIAX8jx0gAAAABJRU5ErkJggg==")
FOCUSED = "() => document.activeElement.matches('.chat-input')"


def _chat(app, browser, **found):
    """The app's page past its first run, on the main chat; `found` what the check of the model found."""
    app.post("/api/look/toured")
    measured(app, **found)
    page = browser.open(app)
    page.page.locator(".chat-empty .chat-input:visible").wait_for()
    return page


def test_text_on_the_clipboard_goes_into_the_box_as_a_quote_from_the_plus_menu(app, browser):
    page = _chat(app, browser)
    p = page.page
    p.route(re.compile(r"/api/compose(\?.*)?$"), lambda route: route.fulfill(json={"clipboard": "text"}))
    p.route("**/api/compose/clipboard", lambda route: route.fulfill(
        json={"kind": "text", "text": "Low tide at six.\nHigh tide at noon.\n"}))
    box = p.locator(".chat-input:visible")
    p.locator(".chat-attach:visible").click()
    p.locator(".plus-menu:visible .plus-item").get_by_text(p.evaluate("() => paI18n.words('plus').clip"),
                                                          exact=True).click()
    p.wait_for_function("(box) => box.value !== ''", arg=box.element_handle())
    # Each line marked as quoted, a blank line after them, and the caret there for the person's own words.
    assert box.input_value() == "> Low tide at six.\n> High tide at noon.\n\n"
    assert p.evaluate(FOCUSED) and box.evaluate("(node) => node.selectionStart === node.value.length")
    assert page.errors == []


def test_a_file_sent_with_no_words_reaches_the_model_and_shows_as_their_message(app, model, browser):
    page = _chat(app, browser)
    p = page.page
    model.script(say("Tide tables, noted."))
    p.locator(".chat-compose input[type=file]").set_input_files(
        files=[{"name": "tides.txt", "mimeType": "text/plain", "buffer": b"low water at six"}])
    p.locator(".chat-tray .att:not(.pa-shimmer)").wait_for()
    p.locator(".chat-send:visible").click()
    p.get_by_text("Tide tables, noted.").wait_for()
    (asked,) = model.asked()
    assert "low water at six" in json.dumps(asked["body"]["messages"][-1], ensure_ascii=False)
    assert p.locator(".chat-messages .me .me-att").get_by_text("tides.txt").count() == 1
    assert page.errors == []


def test_a_model_chosen_that_lacks_what_the_chat_uses_says_so_under_the_box(app, model, browser):
    page = _chat(app, browser, pictures="yes")
    p = page.page
    words = p.evaluate("() => ({ plus: paI18n.words('plus'), bar: paI18n.words('modelbar') })")
    # A message of theirs with a picture and a choice: this chat uses pictures and tools.
    p.locator(".chat-attach:visible").click()
    p.locator(".plus-menu:visible .plus-item").get_by_text(words["plus"]["search"], exact=True).click()
    p.locator(".chat-compose input[type=file]").set_input_files(
        files=[{"name": "shore.png", "mimeType": "image/png", "buffer": PNG}])
    p.locator(".chat-tray .att:not(.pa-shimmer)").wait_for()
    model.script(say("A shore at low tide."))
    page.type("What is this?")
    p.get_by_text("A shore at low tide.").wait_for()
    p.locator(".chat-send:not(.stopping)").wait_for()
    was = app.get("/api/modelbar").json()
    p.route("**/api/modelbar/models", lambda route: route.fulfill(
        json={"current": was["model"], "recent": ["vendor/reef-1"], "models": [], "free": [], "listed": True}))
    p.route("**/api/modelbar/model", lambda route: route.fulfill(json={
        **was, "model": "vendor/reef-1", "short": "reef-1",
        "abilities": {**was["abilities"], "pictures": "no", "tools": "no"}}))
    p.locator(".mb-pill:visible").click()
    p.locator(".mb-menu:visible .mb-item.mb-plain", has_text="reef-1").click()
    hint = p.locator(".chat-hint.flash:visible")
    hint.wait_for()
    assert hint.inner_text() == f"{words['bar']['lostPictures']} {words['bar']['lostTools']}"
    assert page.errors == []


def test_a_key_typed_while_nothing_takes_text_goes_into_the_open_chats_box(app, browser):
    page = _chat(app, browser)
    p = page.page
    p.locator("#side-main").focus()
    assert not p.evaluate(FOCUSED)
    p.keyboard.press("h")
    assert p.evaluate(FOCUSED) and p.locator(".chat-input:visible").input_value() == "h"
    assert page.errors == []


def test_a_press_on_the_composers_edge_under_the_box_puts_the_caret_in_the_box(app, browser):
    page = _chat(app, browser)
    p = page.page
    p.locator("#side-main").focus()
    assert not p.evaluate(FOCUSED)
    # The row of buttons under the box, on its own lower edge: clear of the box and of every button.
    row = p.locator(".chat-tools:visible")
    size = row.bounding_box()
    row.click(position={"x": size["width"] / 2, "y": size["height"] - 3})
    assert p.evaluate(FOCUSED) and page.errors == []
