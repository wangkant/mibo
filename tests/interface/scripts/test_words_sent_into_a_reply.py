"""Words typed while a reply runs (chatsend.js steerInto): their row says they go to the reply after its current step, and
once the reply reads them they leave the queue and stand in the thread before its answer; "After this reply" keeps them for
a message of their own, sent once the reply ends."""
from __future__ import annotations

import json
import threading

import pytest
from harness.model import call, held, say
from harness.page import measured
from harness.wait import until

from mibo.text import i18n

pytestmark = pytest.mark.browser

PLAN = [{"step": "Read the tide table", "status": "in_progress"}]


def _chat(browser, app):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app)
    page.page.locator(".chat-empty .chat-input:visible").wait_for()
    return page


def _under_way(page, model, gate, *after) -> None:
    model.script(held(gate, call("update_plan", steps=PLAN)), *after)
    page.type("Chart the tides")
    until(lambda: len(model.asked()) == 1, 30, 0.02, "the reply under way")


def _steered(page, text: str) -> None:
    with page.page.expect_response("**/api/chat/steer") as told:
        page.type(text)
    assert told.value.json() == {"ok": True}


def test_words_typed_during_a_step_reach_the_reply_and_stand_before_its_answer(app, model, browser):
    gate = threading.Event()
    page = _chat(browser, app)
    _under_way(page, model, gate, say("The chart is drawn in blue."))
    _steered(page, "Make it blue")
    row = page.page.locator(".chat-queue-row", has_text="Make it blue")
    assert row.locator(".chat-queue-mark").inner_text() == i18n.t("chat.steering", "en")
    assert row.get_by_role("button", name=i18n.t("chat.afterReply", "en")).is_visible()
    gate.set()
    page.page.get_by_text("The chart is drawn in blue.").wait_for()
    page.page.locator(".chat-send:not(.stopping)").wait_for()
    assert page.page.locator(".chat-queue-row").count() == 0
    assert page.page.locator(".chat-messages .me .bubble-text").all_inner_texts() == ["Chart the tides", "Make it blue"]
    asked = [json.dumps(one["body"]["messages"], ensure_ascii=False) for one in model.asked()]
    assert len(asked) == 2 and "Make it blue" not in asked[0] and "Make it blue" in asked[1]
    # As kept.
    page.reload()
    page.page.get_by_text("Make it blue", exact=True).wait_for()
    assert page.errors == [] and page.refused == []


def test_after_this_reply_keeps_the_words_for_a_message_of_their_own(app, model, browser):
    gate = threading.Event()
    page = _chat(browser, app)
    _under_way(page, model, gate, say("The chart is drawn."), say("Blue it is."))
    _steered(page, "Make it blue")
    row = page.page.locator(".chat-queue-row", has_text="Make it blue")
    with page.page.expect_response("**/api/chat/steer") as told:
        row.get_by_role("button", name=i18n.t("chat.afterReply", "en")).click()
    assert told.value.json() == {"ok": True}
    row.locator(".chat-queue-mark", has_text=i18n.t("chat.queued", "en")).wait_for()
    assert row.get_by_role("button", name=i18n.t("chat.afterReply", "en")).count() == 0
    gate.set()
    page.page.get_by_text("Blue it is.").wait_for()
    page.page.locator(".chat-send:not(.stopping)").wait_for()
    asked = [json.dumps(one["body"]["messages"][-1], ensure_ascii=False) for one in model.asked()]
    assert len(asked) == 3 and "Make it blue" not in "".join(asked[:2]) and "Make it blue" in asked[2]
    said = [m["text"] for m in app.get("/api/chat/history").json()["messages"]]
    assert said == ["Chart the tides", "The chart is drawn.", "Make it blue", "Blue it is."]
    assert page.errors == [] and page.refused == []


def test_a_page_loaded_again_leaves_the_words_given_to_the_reply_to_it_and_sends_them_once(app, model, browser):
    gate = threading.Event()
    page = _chat(browser, app)
    _under_way(page, model, gate, say("The chart is drawn in blue."))
    _steered(page, "Make it blue")
    until(lambda: any(m.get("steer") for m in app.get("/api/chat/draft?chat=main&box=window").json()["said"]), 10, 0.05,
          "the queue kept with the chat")
    # The reply holds a connection open, so the page is never quiet until it ends.
    page.page.reload()
    row = page.page.locator(".chat-queue-row", has_text="Make it blue")
    # It waits for a press as any row kept from before, and the reply it was given to still reads it.
    row.locator(".chat-queue-mark", has_text=i18n.t("chat.notSent", "en")).wait_for()
    gate.set()
    page.page.get_by_text("The chart is drawn in blue.").wait_for()
    page.page.locator(".chat-send:not(.stopping)").wait_for()
    page.settle()
    assert page.page.locator(".chat-queue-row").count() == 0 and len(model.asked()) == 2
    said = [m["text"] for m in app.get("/api/chat/history").json()["messages"]]
    assert said == ["Chart the tides", "Make it blue", "The chart is drawn in blue."]
    assert page.errors == [] and page.refused == []
