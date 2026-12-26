"""What is typed in the chat's box and not sent is there again when the page is made anew, as after an update
(chatdraft.js): the words, what they answer and the messages that waited behind a reply, which now wait for the
person's press. The attachments are not kept, and the box names them."""
from __future__ import annotations

import os
import threading
from pathlib import Path

import pytest
from harness.model import held, say
from harness.page import measured
from harness.wait import until

pytestmark = pytest.mark.browser


def _chat(app, browser, **how):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, **how)
    page.page.locator(".chat-input:visible").wait_for()
    return page


def _kept(app, box: str = "window") -> list[str]:
    return [m["text"] for m in app.get(f"/api/chat/draft?box={box}").json()["said"]]


def test_words_typed_and_not_sent_are_in_the_box_again(app, model, browser):
    page = _chat(app, browser)
    p = page.page
    box = p.locator(".chat-input:visible")
    box.fill("Dear landlord,\nthe tap in the kitchen")
    until(lambda: _kept(app) == ["Dear landlord,\nthe tap in the kitchen"], 10, 0.05, "the words kept")
    page.reload()
    p.wait_for_function("() => document.querySelector('.chat-input').value.startsWith('Dear landlord')")
    assert box.input_value() == "Dear landlord,\nthe tap in the kitchen"
    # Sent, nothing of them is left.
    model.script(say("Noted."))
    box.press("Enter")
    p.get_by_text("Noted.").wait_for()
    until(lambda: _kept(app) == [], 10, 0.05, "the words gone")
    page.reload()
    assert box.input_value() == "" and page.errors == []


def test_words_sent_are_not_in_the_box_of_a_page_loaded_again_at_once(app, model, browser):
    page = _chat(app, browser)
    p = page.page
    gate = threading.Event()
    box = p.locator(".chat-input:visible")
    box.fill("Delete the old folder")
    until(lambda: _kept(app) == ["Delete the old folder"], 10, 0.05, "the words kept")
    model.script(held(gate, say("It is gone.")))
    with p.expect_request(lambda request: request.url.endswith("/api/chat") and request.method == "POST"):
        box.press("Enter")
    p.reload()
    p.locator(".chat-messages .me", has_text="Delete the old folder").wait_for()
    assert box.input_value() == "" and _kept(app) == []
    gate.set()
    p.get_by_text("It is gone.").wait_for()
    assert page.errors == []


def test_what_waited_behind_a_reply_waits_for_a_press_and_is_not_sent_by_itself(app, model, browser):
    page = _chat(app, browser)
    p = page.page
    gate = threading.Event()
    model.script(held(gate, say("The report is written.")))
    page.type("Write the long report")
    p.locator(".chat-send.stopping").wait_for()
    page.type("And the bill?")
    p.locator(".chat-queue-row").wait_for()
    # Its words were kept from the box already, before they went to wait.
    until(lambda: [m["queued"] for m in app.get("/api/chat/draft").json()["said"]] == [True], 10, 0.05, "the waiting message kept")
    p.reload()
    row = p.locator(".chat-queue-row:visible")
    row.wait_for()
    assert p.evaluate("() => paI18n.words('chat').notSent") in row.inner_text()
    gate.set()
    p.get_by_text("The report is written.").wait_for()
    p.locator(".chat-send:not(.stopping)").wait_for()
    assert row.count() == 1 and len(model.asked()) == 1
    model.script(say("It is due on Friday."))
    row.get_by_role("button").first.click()
    p.get_by_text("It is due on Friday.").wait_for()
    assert row.count() == 0 and page.errors == []


def test_attachments_are_named_as_not_kept(app, browser):
    page = _chat(app, browser)
    p = page.page
    p.locator(".chat-compose input[type=file]").set_input_files(
        files=[{"name": "tides.txt", "mimeType": "text/plain", "buffer": b"low water at six"}])
    p.locator(".chat-tray .att:not(.pa-shimmer)").wait_for()
    p.locator(".chat-input:visible").fill("What does it say?")
    until(lambda: _kept(app) == ["What does it say?"], 10, 0.05, "the words kept")
    kept = app.get("/api/chat/draft").json()["said"]
    assert kept[0]["files"] == ["tides.txt"]
    for lang in ("en", "zh", "de"):
        for width in (1200, 400):
            for scheme in ("light", "dark"):
                # Said once: the words put back are kept without them.
                app.post("/api/chat/draft", {"box": "window", "said": kept})
                again = browser.open(app, lang=lang, width=width, height=700)
                again.page.emulate_media(color_scheme=scheme)
                said = again.page.locator(".chat-refused:visible")
                said.wait_for()
                assert "tides.txt" in said.inner_text() and again.page.locator(".chat-input:visible").input_value() == "What does it say?"
                assert again.missing_words(lang) == []
                if out := os.environ.get("OUT"):
                    again.page.screenshot(path=str(Path(out) / f"draft-{lang}-{width}-{scheme}.png"))
                assert again.errors == []
                until(lambda: app.get("/api/chat/draft").json()["said"][0]["files"] == [], 10, 0.05, "the words kept anew")
    said.get_by_role("button").click()
    assert said.count() == 0 and page.errors == []
    # Attachments alone leave no empty message to send.
    app.post("/api/chat/draft", {"box": "window", "said": [{**kept[0], "text": "", "queued": True}]})
    page.reload()
    p.locator(".chat-refused:visible").wait_for()
    assert p.locator(".chat-queue-row").count() == 0 and page.errors == []


def test_the_small_chat_keeps_words_of_its_own(app, browser):
    page = _chat(app, browser)
    page.page.locator(".chat-input:visible").fill("For the whole window")
    small = browser.open(app, "/compact", bridge=True, width=380, height=560)
    small.page.locator(".chat-input:visible").fill("For the small chat")
    until(lambda: (_kept(app), _kept(app, "small")) == (["For the whole window"], ["For the small chat"]), 10, 0.05, "both kept")
    small.reload()
    small.page.wait_for_function("() => document.querySelector('.chat-input')?.value === 'For the small chat'")
    assert page.errors == small.errors == []
