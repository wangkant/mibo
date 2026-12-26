"""The chat's composer (chatcompose.js) with what is around it: text on the clipboard goes into the box as a quote
from the "+" menu, a file is sent with no words, a model chosen that lacks what the chat uses says so under the box,
a key typed while nothing takes text goes into the box, and a press on the composer's own edge puts the caret in it."""
from __future__ import annotations

import base64
import json
import re
import threading

import pytest
from harness.model import held, say
from harness.page import measured
from harness.wait import until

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


def test_what_can_work_now_is_in_the_open_menu_even_when_it_is_told_late(app, browser):
    page = _chat(app, browser)
    p = page.page
    late = []
    p.route(re.compile(r"/api/compose(\?.*)?$"), late.append)
    p.locator(".chat-attach:visible").click()
    rows = p.locator(".plus-menu:visible .plus-item")
    rows.first.wait_for()
    clip = rows.get_by_text(p.evaluate("() => paI18n.words('plus').clip"), exact=True)
    assert clip.count() == 0
    rows.first.focus()
    was = p.evaluate("() => document.activeElement.textContent")
    late[0].fulfill(json={"clipboard": "text"})
    clip.wait_for()
    assert p.evaluate("() => document.activeElement.textContent") == was and page.errors == []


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
    words = p.evaluate("() => ({ bar: paI18n.words('modelbar') })")
    # A message of theirs with a picture and a choice: this chat uses pictures and tools.
    p.evaluate("() => paPlus.of(document.querySelector('.chat-input')).put(['search_off'])")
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
    p.locator(".mb-menu:visible .mb-model", has_text="reef-1").click()
    # Read out, and there until it is closed.
    said = p.locator(".chat-refused[role=alert]:visible .chat-refused-text")
    said.wait_for()
    assert said.inner_text() == f"{words['bar']['lostPictures']} {words['bar']['lostTools']}"
    assert p.locator(".chat-hint.flash").count() == 0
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


# The key an input method takes, as WebKit sends it once the composition has ended: isComposing false, keyCode 229.
_TAKEN = """(node, key) => node.dispatchEvent(new KeyboardEvent("keydown",
  { key, keyCode: 229, bubbles: true, cancelable: true }))"""


def test_enter_that_picks_an_input_methods_word_sends_nothing_and_escape_stops_nothing(app, model, browser):
    page = _chat(app, browser)
    p = page.page
    gate = threading.Event()
    model.script(held(gate, say("Low tide at six.")))
    box = p.locator(".chat-input:visible")
    box.fill("潮汐")
    box.evaluate(_TAKEN, "Enter")
    assert box.input_value() == "潮汐" and p.locator(".chat-messages .me").count() == 0
    # The person's own Enter sends it.
    box.press("Enter")
    p.locator(".chat-send.stopping").wait_for()
    box.evaluate(_TAKEN, "Escape")
    gate.set()
    p.get_by_text("Low tide at six.").wait_for()
    assert p.locator(".chat-messages .me").count() == 1 and len(model.asked()) == 1
    assert page.errors == []


def test_enter_that_picks_an_input_methods_word_keeps_a_name_or_a_rule_being_typed(app, browser):
    page = _chat(app, browser)
    p = page.page
    sent = []

    def with_chat(route) -> None:
        answer = route.fetch().json()
        answer["chats"] = [{"id": "tides", "title": "Tide tables", "at": 0}, *answer["chats"]]
        route.fulfill(json=answer)

    p.route("**/api/chats", with_chat)
    page.reload()
    page.in_front()
    p.on("request", lambda request: sent.append(request.url) if request.method == "POST"
         and re.search(r"/api/(chats/rename|rules|remarks)$", request.url) else None)
    # A chat's name.
    p.locator(".side-chat[data-id='tides'] .side-chat-more").click()
    p.locator("#side-rename").click()
    name = p.locator(".side-chat[data-id='tides'] input")
    name.fill("潮汐")
    name.evaluate(_TAKEN, "Enter")
    name.evaluate(_TAKEN, "Escape")
    assert name.input_value() == "潮汐" and sent == []
    name.press("Escape")
    # A permission rule, and a name Mibo is not to mention.
    p.locator("#side-settings").click()
    p.locator('.setup-nav-item[data-part="privacy"]').click()
    p.locator('[data-item="guards"] select:enabled').wait_for(state="attached")
    p.locator('[data-item="rules"] summary').first.click()
    site = p.locator(".setup-shell-add:has(> select) > input")
    p.locator(".setup-shell-add:has(> select) > select").first.select_option("site")
    site.fill("github.com")
    word = p.locator(".setup-word-input")
    word.evaluate("(node) => { node.closest('details').open = true; node.value = '潮汐'; }")
    for field in (site, word):
        field.evaluate(_TAKEN, "Enter")
    page.settle()
    assert sent == [] and site.input_value() == "github.com" and word.input_value() == "潮汐"
    site.press("Enter")
    page.settle()
    assert len(sent) == 1 and page.errors == []


_PASTE = """(box, text) => {
  const data = new DataTransfer();
  data.setData("text/plain", text);
  const paste = new ClipboardEvent("paste", { clipboardData: data, bubbles: true, cancelable: true });
  box.dispatchEvent(paste);
  return paste.defaultPrevented;
}"""


def test_text_pasted_past_what_a_message_holds_is_attached_as_a_file_and_reaches_the_model(app, model, browser):
    page = _chat(app, browser)
    p = page.page
    box = p.locator(".chat-input:visible")
    box.fill("Sum this up: ")
    room = 8000 - len("Sum this up: ")
    # As long as fits, the paste is the browser's own.
    assert box.evaluate(_PASTE, "x" * room) is False and p.locator(".chat-tray .att").count() == 0
    contract = "The tenant pays on the first. " + "x" * room
    assert box.evaluate(_PASTE, contract) is True
    p.locator(".chat-tray .att:not(.pa-shimmer)").wait_for()
    assert p.locator(".chat-tray .att-name").inner_text() == p.evaluate("() => paI18n.words('plus').clipName")
    assert box.input_value() == "Sum this up: "
    model.script(say("Rent is due on the first."))
    box.press("Enter")
    p.get_by_text("Rent is due on the first.").wait_for()
    (asked,) = model.asked()
    assert "The tenant pays on the first." in json.dumps(asked["body"]["messages"][-1], ensure_ascii=False)
    assert page.errors == []


def test_words_too_long_for_a_message_are_told_before_they_go_and_stay_in_the_box(app, model, browser):
    page = _chat(app, browser)
    p = page.page
    box = p.locator(".chat-input:visible")
    page.type("x" * 8001)
    told = p.locator(".chat-refused:visible")
    assert told.locator(".chat-refused-text").inner_text() == p.evaluate("() => paI18n.words('chat').invalid_message")
    assert told.get_attribute("role") == "alert"
    assert box.input_value() == "x" * 8001 and p.locator(".chat-messages .me").count() == 0
    assert app.get("/api/chat/history").json()["messages"] == [] and model.asked() == []
    # Counted as the service counts them: a character past the basic plane is one.
    model.script(say("Quite a tune."))
    page.type("\U0001d11e" * 8000)
    p.get_by_text("Quite a tune.").wait_for()
    assert told.count() == 0 and page.errors == []


SEND = """() => { const style = getComputedStyle(document.querySelector(".chat-send")), ink = document.createElement("i");
  ink.style.background = "var(--pa-primary)";
  document.body.append(ink);
  const same = style.backgroundColor === getComputedStyle(ink).backgroundColor;
  ink.remove();
  return [same, style.opacity]; }"""


def test_send_is_ink_with_something_to_send_and_pressed_with_nothing_gives_the_box_the_keys_and_sends_nothing(app, browser):
    page = _chat(app, browser)
    p = page.page
    page.in_front()
    send = p.locator(".chat-send:visible")
    assert send.is_enabled() and p.evaluate(SEND) == [False, "1"]
    p.locator("#side-main").focus()
    assert not p.evaluate(FOCUSED)
    send.click()
    assert p.evaluate(FOCUSED) and p.locator(".chat-messages .me").count() == 0
    # Spaces alone are nothing written too.
    p.locator(".chat-input:visible").fill("   ")
    send.click()
    assert p.evaluate(FOCUSED) and p.locator(".chat-input:visible").input_value() == "   " and p.evaluate(SEND) == [False, "1"]
    p.locator(".chat-input:visible").fill("Hello")
    p.mouse.move(0, 0)
    until(lambda: p.evaluate(SEND) == [True, "1"], 5, 0.05, "the button in ink")
    page.settle()
    assert app.get("/api/chat/history").json()["messages"] == [] and page.errors == []


def test_send_waits_in_its_own_ink_while_a_file_is_being_read(app, browser):
    page = _chat(app, browser)
    p = page.page
    p.evaluate("""() => { const real = Blob.prototype.arrayBuffer;
      Blob.prototype.arrayBuffer = function () { return new Promise((done) => (window.read = () => done(real.call(this)))); }; }""")
    p.locator(".chat-compose input[type=file]").set_input_files(
        files=[{"name": "tides.txt", "mimeType": "text/plain", "buffer": b"low water at six"}])
    p.locator(".chat-tray .att.pa-shimmer").wait_for()
    until(lambda: p.evaluate(SEND) == [True, "0.86"], 5, 0.05, "the button in its ink")
    assert p.locator(".chat-send:visible").is_disabled()
    p.evaluate("() => window.read()")
    p.locator(".chat-tray .att:not(.pa-shimmer)").wait_for()
    assert p.locator(".chat-send:visible").is_enabled() and page.errors == []


def test_the_box_is_named_by_the_sentence_it_shows(app, browser):
    page = _chat(app, browser)
    box = page.page.locator(".chat-input:visible")
    assert box.get_attribute("aria-label") == box.get_attribute("placeholder") != ""
    assert page.page.get_by_role("textbox", name=box.get_attribute("placeholder"), exact=True).count() == 1
    assert page.errors == []
