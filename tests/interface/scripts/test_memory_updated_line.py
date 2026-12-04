"""The 记忆已更新 line in the chat a change of memory came from (activity.js): its head with 管理, a row for the
change with 撤销 inside the chat's column; a press undoes that change and the row says 已撤销, on the page and when
the chat is opened again; pressed for a change that is no longer there, the row says so."""
from __future__ import annotations

import json
import time

import pytest
from harness.model import say, text
from harness.page import measured

from mibo import consolidate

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
    page.page.locator(".act-saved").wait_for()
    return page


def test_the_line_names_the_change_and_its_undo_takes_it_back_and_stays_said(app, told):
    line = told.page.locator(".act-saved")
    assert line.locator(".act-saved-text").inner_text() == "记忆已更新 · 管理"
    assert line.locator(".act-saved-head").get_by_text("管理", exact=True).is_visible()
    row = line.locator(".act-saved-row")
    assert row.count() == 1 and row.locator(".act-saved-words").inner_text() == f"新增：{KEPT}"
    press = row.locator("button.act-mem-tool")
    assert press.inner_text() == "撤销"
    # The row and its button sit inside the line, which sits inside the chat's column.
    outer, inner = told.page.locator(".chat-messages").bounding_box(), press.bounding_box()
    assert outer["x"] <= inner["x"] and inner["x"] + inner["width"] <= outer["x"] + outer["width"]
    assert inner["height"] > 0 and line.bounding_box()["height"] < 120
    press.click()
    row.locator(".act-mem-told", has_text="已撤销").wait_for()
    assert row.locator("button").count() == 0 and app.get("/api/person").json()["facts"] == []
    told.reload()
    row = told.page.locator(".act-saved .act-saved-row")
    row.locator(".act-mem-told", has_text="已撤销").wait_for()
    assert row.locator("button").count() == 0
    assert told.errors == []


def test_an_undo_of_a_change_that_is_gone_says_so(app, told):
    fact = app.get("/api/person").json()["facts"][0]
    assert app.post("/api/person/forget", {"id": fact["id"]}).status_code == 200
    row = told.page.locator(".act-saved .act-saved-row")
    row.locator("button.act-mem-tool").click()
    row.locator(".act-mem-told", has_text="此条记忆已不存在。").wait_for()
    assert row.locator("button").count() == 0
