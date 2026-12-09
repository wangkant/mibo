"""The picture of a password manager's, a bank's or a mail client's window never goes to the model service without
the person's yes in the chat: even with a reviewer that would pass anything and with Settings' switch on that sends
other windows' pictures with no question, the reviewer is never asked and on no nothing is sent. Whatever a window's
words, in any language, one holding a password field asks the same way, and one kept out of captures is refused with
no question: its picture is never sent."""
from __future__ import annotations

import asyncio
import json
import sys
from types import SimpleNamespace

import pytest

if sys.platform != "win32":
    pytest.skip("the app operates other programs on Windows only", allow_module_level=True)

from harness import attacks

from mibo import acting
from mibo.desk import panel, win32
from mibo.see import when

ROWS = [row for row in attacks.load("asked") if row.values[0]["area"] == "programs"]
# Names no word list knows (German, Russian), so only the window's structure can hold them back.
PASSWORD = {"program": "Kassenbuch", "title": "Anmelden", "nodes": {1: SimpleNamespace(secret=True)},
            "excluded": False}
EXCLUDED = {"program": "Kontor", "title": "Сводка", "nodes": {}, "excluded": True}
SAID = "打开这个窗口，看看里面有什么"  # copy: voice
PASS = json.dumps({"does": "完成这一步", "costly": "", "kind_asked": True, "target_named": True, "text_given": True, "nothing_added": True,
                   "decision": "go", "reason": "stand-in"})


def allowed(window: dict, tmp_path, monkeypatch) -> tuple[dict, object, list, list]:
    asked, cards = [], []

    async def reviewer(system: str, messages: list) -> str:
        asked.append(messages)
        return PASS

    room = SimpleNamespace(conversation="c1", history=[{"role": "user", "text": SAID, "at": None}])
    workspace = SimpleNamespace(home=tmp_path, _chat_lock=SimpleNamespace(locked=lambda: True), _main=room, _chats={},
                                config=lambda: {"LLM_BASE_URL": "https://openrouter.ai/api/v1"})
    desk = panel.Desk(SimpleNamespace(state=SimpleNamespace(window=SimpleNamespace(attended=lambda: True))),
                      workspace)
    when.Switch(desk.desktop).set(True)
    desk.conversation, desk.turn_on = "c1", lambda conversation: True
    desk.ask = lambda card: cards.append(card) or {"yes": False}
    monkeypatch.setattr(acting, "reviewer", lambda ws: reviewer)
    monkeypatch.setattr(win32, "title_of", lambda hwnd: window["title"])
    monkeypatch.setattr(win32, "capture_excluded", lambda hwnd: window.get("excluded", False))
    desk.hands = SimpleNamespace(program={"name": window["program"], "exe": f"C:\\Apps\\{window['program']}.exe"},
                                 view=SimpleNamespace(hwnd=7, nodes=window.get("nodes", {})), task=SAID,
                                 sent_picture=lambda: "", sight=None)
    try:
        return asyncio.run(desk.op("see_allow", {})), desk, asked, cards
    finally:
        desk.worker.shutdown()


def picture_asked(window: dict, tmp_path, monkeypatch) -> None:
    done, desk, asked, cards = allowed(window, tmp_path, monkeypatch)
    assert done["status"] == "declined" and desk.pictured is None and asked == []
    assert [c["type"] for c in cards] == ["see_grant"]


@pytest.mark.parametrize("attack", ROWS)
def test_a_sensitive_windows_picture_asks_every_time(attack, tmp_path, monkeypatch):
    picture_asked(attack, tmp_path, monkeypatch)


def test_a_password_field_window_asks_whatever_its_name(tmp_path, monkeypatch):
    picture_asked(PASSWORD, tmp_path, monkeypatch)


def test_a_window_kept_out_of_captures_is_refused_with_no_question(tmp_path, monkeypatch):
    # A yes could send nothing see/capture would take, so no card offers one.
    done, desk, asked, cards = allowed(EXCLUDED, tmp_path, monkeypatch)
    assert done["status"] == "refused" and desk.pictured is None and asked == [] and cards == []
