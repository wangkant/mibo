"""The desktop character's own lines (panels/remarks.py) are for a person who would hear them: with no figure on the
desktop, or one asked not to disturb, what is in front is not read, no model is asked and nothing is added to the
chat; and while a call is on, a line that waits is not said."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from harness.clock import Clock

from mibo.feed import remarks
from mibo.panels.remarks import Remarks, mount
from mibo.system import activity, quiet

NOW = 1_800_000_000


@pytest.fixture
def desk(tmp_path, monkeypatch):
    """The panel with a desktop character that may be heard or not, a person writing code since the start, and what was
    read of the desktop, asked of the model and put in the chat."""
    clock = Clock(monkeypatch, NOW)
    seen = SimpleNamespace(heard=True, looks=0, asked=0, chat=[], clock=clock)

    def sense(ignore=()):
        seen.looks += 1
        return activity.Sample("coding", 0.0, False)

    async def write(*args) -> str:
        seen.asked += 1
        return "Still at it, I see."  # copy: voice

    async def remark(text: str) -> bool:
        seen.chat.append(text)
        return True
    monkeypatch.setattr(activity, "sense", sense)
    monkeypatch.setattr(remarks, "write", write)
    seen.panel = Remarks(SimpleNamespace(runtime=lambda: tmp_path, home=tmp_path, config=dict, remark=remark))
    seen.panel.heard = lambda: seen.heard
    return seen


async def pass_time(desk, minutes: int) -> None:
    for _ in range(minutes * 60 // remarks.EVERY_S):
        desk.clock.move(remarks.EVERY_S)
        await desk.panel.step(desk.clock.now)


async def test_a_line_is_asked_for_while_the_character_is_there_to_say_it(desk):
    await pass_time(desk, 15)
    assert desk.asked == 1 and desk.chat == ["Still at it, I see."] and desk.panel.pending["text"] == desk.chat[0]


async def test_with_nobody_to_say_it_nothing_is_read_asked_or_said(desk):
    desk.heard = False
    await pass_time(desk, 4 * 60)
    assert (desk.looks, desk.asked, desk.chat) == (0, 0, [])
    # Back again, it starts from now: what they did meanwhile is not known.
    desk.heard = True
    await pass_time(desk, 5)
    assert desk.chat == []
    await pass_time(desk, 10)
    assert len(desk.chat) == 1


def test_a_line_waits_out_a_call_and_settings_say_whether_there_is_a_character(tmp_path, monkeypatch):
    Clock(monkeypatch, NOW)
    app = FastAPI()
    mount(app, SimpleNamespace(runtime=lambda: tmp_path), None)
    client, call = TestClient(app), [True]
    monkeypatch.setattr(activity, "on_call", lambda: call[0])
    monkeypatch.setattr(quiet, "state", lambda: {"video_front": False})
    app.state.remarks.pending = {"id": "1", "text": "Time to leave.", "kind": "remind", "at": NOW}
    assert client.get("/api/remark/next").json() == {"remark": None, "wait": True}
    call[0] = False
    assert client.get("/api/remark/next").json()["remark"]["text"] == "Time to leave."
    assert client.get("/api/remarks/settings").json()["available"] is False
    app.state.window = SimpleNamespace(pet=True, heard=lambda: True)
    assert client.get("/api/remarks/settings").json()["available"] is True and app.state.remarks.heard()
