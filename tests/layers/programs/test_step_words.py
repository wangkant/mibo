"""The words a task in another program shows the person come from the locales (namespace `desk`), in every language
of the interface: each step of the log under the reply, the never list's reasons, the question's notice and the
pictures sentence in Settings. Chinese and English say what they said before; the model reads "en"."""
from __future__ import annotations

import asyncio
import re
import sys
from types import SimpleNamespace

import pytest

if sys.platform != "win32":
    pytest.skip("the app operates other programs on Windows only", allow_module_level=True)

from mibo.desk import panel
from mibo.text import i18n

FIELD = SimpleNamespace(name="Message", role="textbox")


@pytest.mark.parametrize(("action", "node", "status", "outside", "zh", "en"), [
    ({"do": "type", "text": "abc"}, FIELD, "ok", True, "在“Message”中输入 3 个字符（经你在对话中确认，仅执行一次）",
     "Typed 3 characters into “Message” (approved in the chat; run once)"),
    ({"do": "set", "text": "a\nb"}, FIELD, "ok", False, "将“Message”设为 2 行", "Set “Message” to 2 lines"),
    ({"do": "type", "text": "a"}, None, "ok", False, "在“光标位置”中输入 1 个字符", "Typed 1 character into “the cursor position”"),
    ({"do": "scroll", "direction": "up"}, None, "ok", False, "向上滚动", "Scrolled up"),
    ({"do": "select", "option": "Large"}, SimpleNamespace(name="Size", role="combobox"), "ok", False,
     "选中“Size”：Large", "Selected “Size”: Large"),
    ({"do": "invoke"}, SimpleNamespace(name="OK", role="button"), "refused", False, "点击“OK”（已阻止，未执行）",
     "Pressed “OK” (blocked; not done)"),
    ({"do": "key", "key": "Enter"}, None, "declined", False, "按 Enter（已拒绝，未执行）",
     "Pressed Enter (declined; not run)"),
    ({"do": "wait"}, None, "ok", False, "等待窗口响应", "Waited for the window"),
    ({"do": "hover"}, None, "failed", False, "hover（失败）", "hover (failed)"),
])
def test_a_step_is_said_as_before_in_chinese_and_english(action, node, status, outside, zh, en):
    assert [panel.said(action, node, status, outside, code) for code in ("zh", "en")] == [zh, en]


def test_every_step_is_said_in_every_language_of_the_interface():
    for do in ("invoke", "click", "set", "type", "append", "paste", "scroll", "key", "focus", "wait", "look", "menu",
               "double", "drag", "switch", "select", "check", "uncheck", "expand", "collapse", "toggle", "press"):
        result = panel.worded({"do": do, "text": "hi\nthere", "key": "Tab", "option": "Large"},
                              {"status": "paused", "target": {"name": "Notes", "role": "document"}})
        assert set(result["said"]) == set(i18n.CODES)
        for code, line in result["said"].items():
            assert line and "desk." not in line and "{" not in line, (do, code, line)
    # Russian counts as Russian counts (CLDR: one, few, many).
    assert [panel.said({"do": "type", "text": "x" * n}, FIELD, "ok", False, "ru") for n in (1, 3, 5, 21)] == [
        "Ввод в «Message»: 1 символ", "Ввод в «Message»: 3 символа", "Ввод в «Message»: 5 символов",
        "Ввод в «Message»: 21 символ"]
    assert panel.said({"do": "set", "text": "a\n" * 20 + "b"}, FIELD, "ok", False, "ru") == "Установка значения «Message»: 21 строка"


def test_the_characters_steps_do_not_say_its_gender():
    """The character's gender is the person's choice. A Russian past tense agrees with its subject's gender (masculine
    -л, feminine -ла), as a French past participle after être does, so the steps use forms that carry none."""
    for do, line in i18n.catalog("ru")["desk"]["do"].items():
        assert not re.search(r"\w(л|ла|лся|лась)\b", line), (do, line)
    for do, line in i18n.catalog("fr")["desk"]["do"].items():
        assert not re.match(r"(Est|S'est) ", line), (do, line)


def test_the_never_list_the_notice_and_the_pictures_sentence_come_in_every_language(tmp_path):
    workspace = SimpleNamespace(home=tmp_path, config=lambda: {"LLM_BASE_URL": "https://openrouter.ai/api/v1"})
    desk = panel.Desk(SimpleNamespace(state=SimpleNamespace(window=None)), workspace)
    try:
        view = desk.view()
    finally:
        desk.worker.shutdown()
    assert [row["zh"] for row in view["never"]][:2] == ["终端和命令行：不代为输入命令",
                                                       "系统和安全设置、注册表、任务管理器、管理员权限提示"]
    assert view["never"][0]["en"] == "Terminals and shells: commands aren't typed for you"
    assert all(set(row) == set(i18n.CODES) for row in [*view["never"], view["pictures"]["sentence"]])
    # The question's notice, as before in Chinese and English.
    what = panel.in_all("desk.what", program="Notepad")
    assert (set(what), what["zh"], what["en"]) == (set(i18n.CODES), "在“Notepad”中操作", "An action in Notepad")


def test_a_program_on_the_never_list_is_refused_with_its_reason_in_every_language(tmp_path):
    workspace = SimpleNamespace(home=tmp_path, config=dict)
    desk = panel.Desk(SimpleNamespace(state=SimpleNamespace(window=None)), workspace)
    desk.turn_on = lambda conversation: True
    try:
        done = asyncio.run(desk.begin("type a command", "PowerShell", "c1", "en"))
    finally:
        desk.worker.shutdown()
    assert done["status"] == "refused" and set(done["why"]) == set(i18n.CODES)
    assert done["line"] == "[refused] PowerShell is never operated: Terminals and shells: commands are not typed for you"
    assert done["why"]["zh"] == "终端和命令行：不代为输入命令"
