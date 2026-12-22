"""The scheduled tasks keep two languages apart: what the page shows (the list, the notes under a reply, the lines
said in the chat) is in the interface's language from the catalogs, and what the character's tools return is English,
naming a button by the label the page shows."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime
from types import SimpleNamespace

import pytest
from harness.clock import Clock
from harness.wait import until_async

from mibo.engine import schedule as sd
from mibo.panels.schedule import Board
from mibo.safety import acting, crossing

# Monday 7 December 2026, 10:00 on this computer's clock.
NOW = datetime(2026, 12, 7, 10, 0).timestamp()
DRINK = {"title": "Water", "kind": "remind", "request": "Time for water", "rule": {"repeat": "daily", "time": "08:00"}}


@pytest.fixture(autouse=True)
def _monday(monkeypatch):
    Clock(monkeypatch, NOW)


def board(tmp_path, settings: dict) -> Board:
    """A board whose home has `settings`, in the person's chat turn under way in conversation c1, its main chat
    holding what it says."""
    place = tmp_path / "runtime" / "desktop"
    place.mkdir(parents=True, exist_ok=True)
    (place / "chat-doing.json").write_text(json.dumps({"conversation": "c1", "turn": "t1"}), encoding="utf-8")
    main = SimpleNamespace(conversation="main", history=[])
    main.append = main.history.extend
    made = Board(SimpleNamespace(home=tmp_path, _runtime=lambda: tmp_path, config=lambda: settings, closed=False,
                                 _chat_lock=asyncio.Lock(), _main=main, _save_chat=lambda chat: None, said=[],
                                 question_said=lambda conversation, entry: None,
                                 answer_said=lambda ident, state, line="", pending=False: None))
    made.app = SimpleNamespace(state=SimpleNamespace())
    return made


@pytest.mark.parametrize(("settings", "rhythm"), [({"UI_LANG": "de"}, "Täglich um 08:00"),
                                                  ({"AGENT_LANG": "zh"}, "每天 08:00")])
def test_the_page_lists_tasks_in_the_interfaces_language_and_the_tools_tell_the_model_in_english(
        tmp_path, monkeypatch, settings, rhythm):
    monkeypatch.setattr(acting, "asked", lambda workspace: [])
    monkeypatch.setattr(crossing, "turn_read", lambda workspace: {})
    made = board(tmp_path, settings)
    task = made.make(DRINK, "settings", NOW)
    (row,) = made.view(NOW)["tasks"]
    assert row["rhythm"] == rhythm and row["nextText"] == sd.when_text(task["next"], made.zone(NOW)[1], made.ui())
    listed = asyncio.run(made.tool({"tool": "schedule_list"}, NOW))["say"]
    assert "· Water · remind · Daily 08:00 · next Tue 8 Dec 08:00 · on" in listed
    changed = asyncio.run(made.tool({"tool": "schedule_edit", "args": {"id": task["id"], "action": "pause"}}, NOW))
    assert changed["say"] == "(paused: Water · Daily 08:00)" and made.notes[-1]["rhythm"] == rhythm


@pytest.mark.parametrize(("settings", "label"), [({"UI_LANG": "en"}, "Continue"), ({"AGENT_LANG": "zh"}, "继续")])
def test_a_question_left_unanswered_tells_the_model_the_continue_buttons_label_as_the_page_shows_it(
        tmp_path, monkeypatch, settings, label):
    made = board(tmp_path, settings)
    monkeypatch.setattr(acting, "asked", lambda workspace: [{"text": "x", "at": NOW, "chat": "c1", "seq": 1}])
    # A page read this turn: the task waits for their answer, which does not come.
    monkeypatch.setattr(crossing, "turn_read", lambda workspace: {crossing.OUTSIDE: ["https://example.com/"]})

    async def unanswered() -> str:
        called = asyncio.ensure_future(made.tool({"tool": "schedule_create", "args": {**DRINK, "kind": "task"},
                                                  "conversation": "c1"}, NOW))
        await until_async(lambda: made.card.card is not None or called.done(), step=0.01)
        made.card.drop()
        return (await called)["say"]
    told = asyncio.run(unanswered())
    assert told.startswith("(not made: the question") and f"the “{label}” button under this reply" in told
    assert made._store().tasks == []


@pytest.mark.parametrize(("settings", "line"), [
    ({"AGENT_LANG": "zh"}, "定时任务文件中的以下条目运行间隔短于 30 分钟或无法读取，已暂停：“喝水”、“读报”。可在对话中修改。"),
    ({"UI_LANG": "en"}, "These entries in the scheduled tasks file were paused, because each one either runs more often than "
                        "every 30 minutes or could not be read: “喝水”, “读报”. You can change them in the chat."),
])
def test_tasks_paused_at_start_are_named_each_in_the_interfaces_quotes_and_list(tmp_path, settings, line):
    edited = [{"id": ident, "kind": "task", "title": title, "request": "x", "active": True,
               "rule": {"repeat": "every", "minutes": 5}} for ident, title in (("a", "喝水"), ("b", "读报"))]  # copy: voice
    (tmp_path / "desktop").mkdir()
    (tmp_path / "desktop" / sd.FILE).write_text(json.dumps({"tasks": edited}), encoding="utf-8")
    made = board(tmp_path, settings)

    async def started() -> None:
        looping = asyncio.create_task(made.loop())
        await until_async(lambda: made.ws._main.history, step=0.01, what="the line")
        looping.cancel()
        await asyncio.gather(looping, return_exceptions=True)
    asyncio.run(started())
    assert [m["text"] for m in made.ws._main.history] == [line]
