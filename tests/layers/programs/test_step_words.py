"""The words a task in another program shows the person come from the locales (namespace `desk`), in every language
of the interface: each step of the log under the reply, the never list's reasons, the question's notice and the
pictures sentence in Settings, the strip on the window worked in. Chinese and English say what they said before; the
model reads "en"."""
from __future__ import annotations

import asyncio
import ctypes
import ctypes.wintypes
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
               "double", "switch", "select", "check", "uncheck", "expand", "collapse", "toggle", "press"):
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
    assert view["never"][0]["en"] == "Terminals and shells: commands are not typed for you"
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


@pytest.mark.parametrize(("lang", "working", "paused"), [
    ("zh", "Mibo · 记事本　正在操作此窗口，请暂勿使用。　输入标题", "Mibo · 记事本　已暂停：你正在使用此窗口"),
    ("en", "Mibo · 记事本\u2003Controlling this window. Avoid using it for now.\u2003输入标题",
     "Mibo · 记事本\u2003Paused: you are using this window"),
])
def test_the_strip_says_its_line_in_the_language_it_was_made_in(monkeypatch, lang, working, paused):
    from mibo.desk import strip
    shown = []
    monkeypatch.setattr(strip.user32, "SetWindowTextW", lambda hwnd, text: shown.append(text))
    monkeypatch.setattr(strip.user32, "ShowWindow", lambda hwnd, how: None)
    bar = strip.Strip.__new__(strip.Strip)
    monkeypatch.setattr(bar, "_follow", lambda: None)
    bar.t, bar.who, bar.program, bar.why, bar.label, bar.go = i18n.words("desk", lang)["strip"], "Mibo", "记事本", "", 0, 0
    bar.halted, bar.doing = "", "输入标题"
    bar._say()
    bar.halted, bar.why = "paused", "the person used the mouse in the window"
    bar._say()
    assert shown == [working, paused]


def test_the_strip_has_its_words_in_every_language():
    for code in i18n.CODES:
        words = i18n.catalog(code)["desk"]["strip"]
        assert set(words) == {"stop", "take", "go", "working", "paused", "busy", "line"}, code
        assert {"{who}", "{program}", "{state}", "{doing}"} <= set(re.findall(r"\{\w+\}", words["line"])), code


def _drawn(font, text: str) -> int:
    """How wide `text` draws in `font`, by GDI on a memory DC (no window)."""
    gdi = ctypes.WinDLL("gdi32")
    gdi.CreateCompatibleDC.restype = gdi.SelectObject.restype = ctypes.c_void_p
    gdi.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    gdi.GetTextExtentPoint32W.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int,
                                          ctypes.POINTER(ctypes.wintypes.SIZE)]
    gdi.DeleteDC.argtypes = [ctypes.c_void_p]
    dc = gdi.CreateCompatibleDC(None)
    old = gdi.SelectObject(dc, font)
    size = ctypes.wintypes.SIZE()
    gdi.GetTextExtentPoint32W(dc, text, len(text), ctypes.byref(size))
    gdi.SelectObject(dc, old)
    gdi.DeleteDC(dc)
    return size.cx


@pytest.mark.parametrize("dpi", [96, 144])
def test_the_strips_buttons_hold_their_words_on_one_line_in_every_language(monkeypatch, dpi):
    """The strip is laid out as on a screen at `dpi`, paused (all three buttons): each button is at least as wide as
    its words in the strip's font plus the button's own frame, the buttons stay inside the strip, and Chinese and
    English keep the width they had."""
    from mibo.desk import strip
    from mibo.system import win32
    placed = {}
    monkeypatch.setattr(strip.user32, "SetWindowPos",
                        lambda hwnd, after, x, y, cx, cy, flags: placed.__setitem__(hwnd, (x, cx)))
    for name in ("SendMessageW", "InvalidateRect", "MonitorFromWindow"):
        monkeypatch.setattr(strip.user32, name, lambda *a: 0)
    monkeypatch.setattr(strip, "shcore", SimpleNamespace(
        GetDpiForMonitor=lambda monitor, kind, x, y: setattr(x._obj, "value", dpi)))
    monkeypatch.setattr(win32, "alive", lambda hwnd: True)
    monkeypatch.setattr(win32, "shown", lambda hwnd: True)
    monkeypatch.setattr(win32, "rect", lambda hwnd: (100, 400, 1100, 900))
    scale, frame = dpi / 96, 2 * int(3 * dpi / 96)
    for code in i18n.CODES:
        bar = strip.Strip.__new__(strip.Strip)
        bar.t, bar.hwnd, bar.label, bar.border, bar.strip, bar.buttons = (
            i18n.words("desk", code)["strip"], 1, 2, 3, 4, (5, 6, 7))
        bar.windows, bar.halted, bar.scale, bar.font = (lambda: [1]), "paused", 0.0, None
        bar._on_screen = lambda x, y: True
        bar._follow()
        try:
            wide, right = placed[4][1], placed[2][0] + placed[2][1]
            assert placed[2][1] > 0, code
            for button, key in zip(bar.buttons, ("go", "stop", "take")):
                x, cx = placed[button]
                assert cx >= _drawn(bar.font, bar.t[key]) + frame, (code, key, cx)
                assert right <= x and x + cx <= wide, (code, key)
                right = x + cx
                if code in ("zh", "en"):
                    assert cx == int(92 * scale), (code, key)
        finally:
            strip.gdi32.DeleteObject(bar.font)
