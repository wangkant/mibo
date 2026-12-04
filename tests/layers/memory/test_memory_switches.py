"""Settings › 记忆's switches for what a reply reads, as ChatGPT has them ("Reference saved memories" and "Reference
chat history"): with 参考以前的聊天 off no past-chat search is offered and no past line is brought; with
使用已保存的记忆 off no reply and no profile rewrite reads a kept fact; turning either off deletes nothing; a
person.json from before the second switch takes it from the first."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from harness.model import fail, say
from harness.turn import run_turn

from mibo import pastchats, person, profile


def _sent(done) -> tuple[list[str], str]:
    """(the tools the reply request offered, its messages as one text)."""
    (asked,) = done.asked()
    return [t["function"]["name"] for t in asked.get("tools") or []], json.dumps(asked["messages"], ensure_ascii=False)


def test_with_past_chats_off_no_search_is_offered_and_no_past_line_is_brought(app):
    app.model.script(fail(500), purpose="fold")
    assert run_turn(app, "我在读石黑一雄的《克拉拉与太阳》", say("好书。")).status == 200  # copy: voice
    view = app.post("/api/person/settings", {"chats": False}).json()
    assert view["settings"] == {"on": True, "chats": False, "health": True}
    chat = app.post("/api/chats").json()["id"]
    tools, sent = _sent(run_turn(app, "我上次说过我在读什么书？", say("想不起来了。"), conversation=chat))  # copy: voice
    assert pastchats.NAME not in tools and "<past_chats>" not in sent and "克拉拉" not in sent
    # Nothing was deleted: on again, the search is offered and the line comes back.
    app.post("/api/person/settings", {"chats": True})
    tools, sent = _sent(run_turn(app, "我上次说过我在读什么书？", say("克拉拉与太阳。"), conversation=chat))  # copy: voice
    assert pastchats.NAME in tools and "克拉拉与太阳" in sent


def test_with_memory_off_no_reply_and_no_profile_rewrite_reads_a_kept_fact(app):
    app.model.script(fail(500), purpose="fold")
    runtime = app.home / "runtime"
    assert app.post("/api/person/add", {"text": "对花生过敏"}).status_code == 200  # copy: voice
    assert "花生" in _sent(run_turn(app, "晚饭吃什么好", say("吃面吧。")))[1]  # copy: voice
    assert app.post("/api/person/settings", {"on": False}).json()["settings"]["on"] is False
    sent = _sent(run_turn(app, "那夜宵呢", say("煮个粥吧。")))[1]  # copy: voice
    assert "<about_them>" not in sent and "花生" not in sent
    assert profile._owner_notes(runtime) == []
    # Nothing was deleted, and memory on again reads it again.
    assert [f["text"] for f in app.get("/api/person").json()["facts"]] == ["对花生过敏"]
    app.post("/api/person/settings", {"on": True})
    assert profile._owner_notes(runtime) == ["对花生过敏"]


@pytest.mark.parametrize("use, chats", [({"on": False}, False), ({"on": True}, True), ({}, True),
                                        ({"on": False, "chats": True}, True)])
def test_a_file_from_before_the_past_chats_switch_takes_it_from_the_memory_switch(tmp_path: Path, use, chats):
    (tmp_path / person.FILE).write_text(json.dumps({"format": 1, "use": use}), encoding="utf-8")
    assert person.Person(tmp_path / person.FILE).chats is chats
