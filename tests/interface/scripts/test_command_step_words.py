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
    ("zh", {**COMMAND, "what": "写入“a.txt”"}, "写入“a.txt”"),
    ("zh-TW", {**COMMAND, "what": "寫入「a.txt」"}, "寫入「a.txt」"),
    ("en", {**COMMAND, "what": "Wrote “a.txt”"}, "Wrote “a.txt”"),
    ("de", {**COMMAND, "what": "„a.txt“ geschrieben"}, "„a.txt“ geschrieben"),
    ("de", {**COMMAND, "what": ""}, "Einen Befehl ausgeführt"),
    # A program step with its fields (desk/tool.py), its names joined the language's way.
    ("de", {**TASK, "what": "Rechner: type hi", "program": ["Rechner"], "task": "type hi"}, "In Rechner abgeschlossen"),
    ("en", {**TASK, "what": "Excel, Word: copy", "program": ["Excel", "Word"], "task": "copy"},
     "Finished in Excel and Word"),
    ("ja", {**TASK, "what": "最前面のウィンドウ：type hi", "program": [], "task": "type hi"},
     "プログラムで作業しました"),
    # Kept by 0.4.x: "program: task", the window in front as the app wrote it then.
    ("zh", {**TASK, "what": "计算器：type hi"}, "已在计算器中完成操作"),
    ("zh", {**TASK, "what": "前台窗口：type hi"}, "操作程序"),
    ("de", {**TASK, "what": ": type hi"}, "In einem Programm gearbeitet"),
    # The first two parts as one sentence, a later part in lower case, more said by the language's own word.
    ("de", [{"tool": "search", "what": "Wetter"}, {**TASK, "what": "Rechner: x", "program": ["Rechner"], "task": "x"},
            {**COMMAND, "what": "", "status": "declined"}], "Im Web gesucht, in Rechner abgeschlossen…"),
    ("zh", [{"tool": "search", "what": "天气"}, {**TASK, "what": "计算器：x", "program": ["计算器"], "task": "x"},
            {**COMMAND, "what": "", "status": "declined"}], "已搜索网页，已在计算器中完成操作等"),
    ("zh", {"tool": "helper", "what": "整理员", "out": "", "status": "done"}, "已委派给子智能体“整理员”"),
    ("en", {"tool": "helper", "what": "Sorter", "out": "", "status": "error"}, "Subagent “Sorter” did not finish")])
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
                message["trace"] = step if isinstance(step, list) else [step]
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


@pytest.mark.parametrize(("lang", "step", "line"), [
    ("de", {"tool": "desk", "what": "Rechner: 4 + 5"}, "Arbeitet in Rechner: 4 + 5"),
    ("fr", {"tool": "desk", "what": "Bloc-notes : taper"}, "Travaille dans Bloc-notes : taper"),
    ("ja", {"tool": "desk", "what": "メモ帳：入力"}, "メモ帳 で作業しています：入力"),
    ("zh", {"tool": "desk", "what": "前台窗口：输入"}, "正在处理：输入")])
def test_the_live_line_joins_head_and_detail_the_languages_way(app, browser, lang, step, line):
    page = _page(browser, app, lang)
    page.page.locator(".chat-empty .chat-input:visible").wait_for()
    said = page.page.evaluate("""(step) => {
        const row = document.createElement("div");
        row.append(Object.assign(document.createElement("span"), { className: "doing" }));
        return window.paActivity.live(row, step);
    }""", step)
    assert said == line
    assert page.errors == []


@pytest.mark.parametrize(("lang", "text", "line"), [
    ("zh", "先算二十。再算三！还在写", "再算三！"),
    ("en", "Twenty first. Then 3.5 times two. Still writ", "Then 3.5 times two."),
    ("de", "Erst zwanzig.\n**Dann drei**\nNoch", "Dann drei")])
def test_the_reasoning_line_is_its_latest_whole_sentence_by_the_languages_boundaries(app, browser, lang, text, line):
    page = _page(browser, app, lang)
    page.page.locator(".chat-empty .chat-input:visible").wait_for()
    said = page.page.evaluate("""(text) => {
        const row = document.createElement("div");
        window.paActivity.liveThinking(row, { text, s: 0, going: true });
        return row.querySelector(".think-said").textContent;
    }""", text)
    assert said == line
    assert page.errors == []
