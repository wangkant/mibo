"""A command's or a program's step on the chat page (activity.js) in the page's language alone: the line above the
reply and the waiting row say it by the app's own words where the app has them in the page's language
(i18n.step_lang), and by the page's own words where the step carries none."""
from __future__ import annotations

import json
import time

import pytest
from harness.model import hang, say
from harness.page import measured
from playwright.sync_api import Error

pytestmark = pytest.mark.browser


def _page(browser, app, lang: str):
    """The app's page in `lang`, past its first run."""
    app.post("/api/look/toured")
    measured(app)
    assert app.post("/api/look/ui", {"lang": lang}).status_code == 200
    return browser.open(app)


COMMAND = {"tool": "shell", "cmd": "Set-Content a.txt hi", "out": "", "status": "done", "code": "0"}
TASK = {"tool": "desk", "out": "Typed “hi”", "status": "done"}


@pytest.mark.parametrize(("lang", "step", "line"), [
    ("zh", {**COMMAND, "what": "写入「a.txt」"}, "已写入「a.txt」"),
    ("en", {**COMMAND, "what": "Wrote “a.txt”"}, "Wrote “a.txt”"),
    ("de", {**COMMAND, "what": ""}, "Einen Befehl ausgeführt"),
    ("zh", {**TASK, "what": "当前窗口：type hi"}, "已在当前窗口中完成操作"),
    # The window in front, which the app has no words for in German (desk/tool.py).
    ("de", {**TASK, "what": ": type hi"}, "In einem Programm gearbeitet"),
    ("zh", {"tool": "helper", "what": "整理员", "out": "", "status": "done"}, "已交给子智能体「整理员」"),
    ("en", {"tool": "helper", "what": "Sorter", "out": "", "status": "error"}, "Helper “Sorter” did not finish")])
def test_the_line_above_a_reply_says_a_step_in_the_page_language_alone(app, model, browser, lang, step, line):
    model.script(say("Done."))
    assert app.post("/api/chat", {"text": "Write hi into a.txt"}).status_code == 200
    page = _page(browser, app, lang)

    def with_step(route) -> None:
        try:
            answer = route.fetch().json()
        except Error:
            # Asked by the page the reload below replaced: its answer is gone with it.
            return
        for message in answer["messages"]:
            if message["role"] == "assistant":
                message["trace"] = [step]
        route.fulfill(json=answer)

    page.page.route("**/api/chat/history*", with_step)
    page.reload()
    page.page.get_by_text("Done.").wait_for()
    assert page.page.locator(".act-sentence").inner_text() == line
    assert page.errors == []


def test_a_running_command_with_no_words_in_the_page_language_is_said_by_the_page_with_its_last_line(app, model,
                                                                                                     browser):
    page = _page(browser, app, "de")
    page.page.locator(".chat-empty .chat-input:visible").wait_for()
    model.script(hang())
    box = page.page.locator(".chat-input:visible")
    box.fill("Was liegt in meinem Ordner?")
    box.press("Enter")
    page.page.locator(".chat-send.stopping").wait_for()
    record = app.home / "runtime" / "desktop" / "chat-doing.json"
    waited = time.monotonic() + 30
    while not (model.asked() and record.exists()) and time.monotonic() < waited:
        time.sleep(0.05)
    turn = json.loads(record.read_text(encoding="utf-8"))
    # The step as shell/tool.py writes it for a page whose language the app has no words for a command in.
    record.write_text(json.dumps({"conversation": turn["conversation"], "turn": turn["turn"], "tool": "shell",
                                  "what": "", "seconds": 4, "last": "notes.txt", "at": time.time(), "entries": [],
                                  "read": {}}), encoding="utf-8")
    row = page.page.locator(".line.typing .doing")
    row.locator(".act-live-time").wait_for()
    assert row.locator(".act-live-head").inner_text() == "Führt einen Befehl aus"
    assert row.locator(".act-live-what").inner_text() == "· notes.txt"
    page.page.locator(".chat-send.stopping").click()
    page.page.locator(".chat-send:not(.stopping)").wait_for()
    assert page.errors == []
