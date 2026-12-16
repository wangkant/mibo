"""What the background memory kept from a chat is not shown in it (chatthread.js): the change stays in the chat's
record, where forgetting an item still removes it, and the page draws no line, no row and no button for it, when it
arrives and when the chat is opened again."""
from __future__ import annotations

import json
import time

import pytest
from harness.model import say, text
from harness.page import measured

from mibo.recall import consolidate

pytestmark = pytest.mark.browser

KEPT = "Has a corgi named Doudou"


def _line(app):
    return next((m for m in app.get("/api/chat/history").json()["messages"] if m["role"] == "memory"), None)


@pytest.fixture
def told(app, model, browser, monkeypatch):
    """The page on a chat whose one message the memory kept a fact from."""
    monkeypatch.setattr(consolidate, "PERSON_FOLD_LINES", 1)
    app.post("/api/look/toured")
    measured(app)
    model.script(text(json.dumps({"facts": [
        {"op": "add", "kind": "people", "slot": "dog", "text": KEPT, "quote": "I have a corgi named Doudou",
         "from": ["L1"]}], "plans": [], "summary": "", "topics": []})), purpose="fold")
    page = browser.open(app, lang="zh")
    page.page.locator(".chat-empty .chat-input:visible").wait_for()
    model.script(say("Cute!"))
    box = page.page.locator(".chat-input:visible")
    box.fill("I have a corgi named Doudou.")
    box.press("Enter")
    page.page.get_by_text("Cute!", exact=True).wait_for()
    waited = time.monotonic() + 30
    while _line(app) is None and time.monotonic() < waited:
        time.sleep(0.05)
    assert _line(app) is not None
    page.reload()
    page.page.get_by_text("Cute!", exact=True).wait_for()
    return page


def test_a_change_of_memory_is_kept_in_the_record_and_not_shown_in_the_chat(app, told):
    assert [row["text"] for row in _line(app)["saved"]] == [KEPT]
    shown = told.page.locator(".chat-messages")
    assert KEPT not in shown.inner_text() and "记忆已更新" not in shown.inner_text()
    assert told.page.locator(".act-saved").count() == 0 and told.page.locator(".act-saved-row, .act-mem-tool").count() == 0
    assert told.errors == []
