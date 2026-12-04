"""The chat page (activity.js, chatthread.js) against the app: when memory is full and a background update had no
room for something said in a chat, that chat shows one quiet line under the reply, 记忆已满 with what makes room and
管理, and no rows, as ChatGPT says "Memory full" under a reply with a way to manage it; 管理 opens Settings › 记忆."""
from __future__ import annotations

import pytest
from harness.model import say
from harness.page import measured

pytestmark = pytest.mark.browser


def test_a_chat_whose_words_found_no_room_says_memory_is_full_with_the_way_to_make_room(app, turn, browser):
    app.post("/api/look/toured")
    measured(app)
    turn("我对芒果过敏", say("记下了。"))  # copy: voice
    # What the character tells the page when a fold had no room (memory.py, _tell_full).
    app.workspace.take_said(app.workspace._main.conversation, [{"type": "memory", "full": True}])
    page = browser.open(app, lang="zh")
    line = page.page.locator(".act-saved")
    line.wait_for()
    assert line.inner_text() == "记忆已满，新的内容未保存。删除部分条目后才能保存 · 管理"
    assert line.locator("ul").count() == 0 and line.locator(".act-mem-tool").count() == 0
    line.locator(".act-mem-manage").click()
    page.page.locator(".setup-section-memory").wait_for()
    assert page.errors == [] and page.refused == []
