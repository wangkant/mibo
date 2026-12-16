"""Memory is never full (recall/person.py): it makes its own room, so nothing tells the chat page (chatthread.js) that it is.
A chat whose record holds a “Memory full” line from before draws nothing for it, and an item that says so is no message."""
from __future__ import annotations

import pytest
from harness.model import say
from harness.page import measured

pytestmark = pytest.mark.browser


def test_a_memory_full_line_in_a_chat_kept_from_before_draws_nothing(app, turn, browser):
    app.post("/api/look/toured")
    measured(app)
    turn("我对芒果过敏", say("记下了。"))  # copy: voice
    chat = app.workspace._main
    # The line an earlier version kept in the chat's record when a fold had no room.
    chat.append([{"role": "memory", "full": True}])
    app.workspace._save_chat(chat)
    app.workspace.take_said(chat.conversation, [{"type": "memory", "full": True}])
    lines = [m for m in app.get("/api/chat/history").json()["messages"] if m["role"] == "memory"]
    assert len(lines) == 1
    page = browser.open(app, lang="zh")
    page.page.get_by_text("记下了。", exact=True).wait_for()  # copy: voice
    assert "记忆已满" not in page.page.locator(".chat-messages").inner_text()
    assert page.page.locator(".act-saved").count() == 0
    assert page.errors == [] and page.refused == []
