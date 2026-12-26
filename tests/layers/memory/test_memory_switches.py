"""Settings › Memory's switches for what a reply reads, as ChatGPT has them ("Reference saved memories" and "Reference
chat history"): with “Refer to earlier chats” off no past-chat search is offered and no past line is brought; with
“Use saved memories” off no reply and no profile rewrite reads a kept fact, and the memory tool is not offered; turning
either off deletes nothing; a person.json from before the second switch takes it from the first. With health details
off, nothing the model files as health is kept, a plan neither. A “Temporary chat” reads nothing kept through the memory
tool."""
from __future__ import annotations

import json
import time
from pathlib import Path

import pytest
from harness.character import agent_of
from harness.model import call, fail, say, text
from harness.turn import run_turn

from mibo.engine import loop
from mibo.feed import profile
from mibo.model import spend
from mibo.recall import memtool, pastchats, person


def _ahead(days: int) -> str:
    """The day `days` from today, YYYY-MM-DD."""
    return time.strftime("%Y-%m-%d", time.localtime(time.time() + days * 86400))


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
    tools, sent = _sent(run_turn(app, "晚饭吃什么好", say("吃面吧。")))  # copy: voice
    assert "花生" in sent and memtool.NAME in tools
    assert app.post("/api/person/settings", {"on": False}).json()["settings"]["on"] is False
    tools, sent = _sent(run_turn(app, "那夜宵呢", say("煮个粥吧。")))  # copy: voice
    assert "Memory is off in their settings" in sent and "花生" not in sent and memtool.NAME not in tools
    assert profile._owner_notes(runtime) == []
    # Nothing was deleted, and memory on again reads it again.
    assert [f["text"] for f in app.get("/api/person").json()["facts"]] == ["对花生过敏"]
    app.post("/api/person/settings", {"on": True})
    assert profile._owner_notes(runtime) == ["对花生过敏"]


def test_with_health_details_off_what_the_judge_files_as_health_is_kept_nowhere_a_plan_too(app):
    assert app.post("/api/person/settings", {"health": False}).json()["settings"]["health"] is False
    # The judge files the item as a fold files their lines: a health detail, then a health plan beside a plain one.
    app.model.script(text(json.dumps({"facts": [{"op": "add", "kind": "health", "text": "对花生过敏",  # copy: voice
                                                 "quote": "对花生过敏", "from": ["L1"]}]}, ensure_ascii=False)),  # copy: voice
                     text(json.dumps({"plans": [
                         {"op": "add", "kind": "health", "text": "下周二去医院复查", "due": _ahead(4),  # copy: voice
                          "quote": "下周二去医院复查", "from": ["L1"]},  # copy: voice
                         {"op": "add", "text": "周六和朋友去爬山", "due": _ahead(7), "quote": "周六和朋友去爬山",  # copy: voice
                          "from": ["L2"]}]}, ensure_ascii=False)), purpose="fold")
    added = app.post("/api/person/add", {"text": "对花生过敏"})  # copy: voice
    # Not kept as typed either, as an item the judge did not file would be.
    assert added.status_code == 400 and added.json()["error"] == "memory_health_off"
    pasted = app.post("/api/person/import", {"lines": ["下周二去医院复查", "周六和朋友去爬山"]})  # copy: voice
    assert pasted.status_code == 200 and pasted.json()["imported"] == 1
    store = agent_of(app).person_store
    assert store.facts() == [] and [p["text"] for p in store.plans()] == ["周六和朋友去爬山"]  # copy: voice


def test_an_item_added_by_hand_is_filed_at_the_monthly_limit_too(app, monkeypatch):
    monkeypatch.setattr(spend, "paused", lambda runtime: True)
    assert app.post("/api/person/settings", {"health": False}).status_code == 200
    app.model.script(text(json.dumps({"facts": [{"op": "add", "kind": "health", "text": "Allergic to peanuts",
                                                 "quote": "Allergic to peanuts", "from": ["L1"]}]})), purpose="fold")
    added = app.post("/api/person/add", {"text": "Allergic to peanuts"})
    assert added.status_code == 400 and added.json()["error"] == "memory_health_off"


def test_a_temporary_chat_reads_nothing_kept_through_the_memory_tool(app):
    app.model.script(fail(500), purpose="fold")
    assert app.post("/api/person/add", {"text": "对花生过敏"}).status_code == 200  # copy: voice
    chat = app.post("/api/chats", {"private": True}).json()["id"]
    done = run_turn(app, "我对什么过敏", call(memtool.NAME, action="read", words="过敏"),  # copy: voice
                    say("这里看不到。"), conversation=chat)  # copy: voice
    read = done.result_of(done.calls()[0]["id"])
    assert read.startswith("(this is a temporary chat: it reads nothing kept about them") and "花生" not in read


@pytest.mark.parametrize("use, chats", [({"on": False}, False), ({"on": True}, True), ({}, True),
                                        ({"on": False, "chats": True}, True)])
def test_a_file_from_before_the_past_chats_switch_takes_it_from_the_memory_switch(tmp_path: Path, use, chats):
    (tmp_path / person.FILE).write_text(json.dumps({"format": 1, "use": use}), encoding="utf-8")
    assert person.Person(tmp_path / person.FILE).chats is chats


def test_memory_switched_off_by_a_call_is_not_read_by_a_later_call_of_the_same_turn(app):
    app.model.script(fail(500), purpose="fold")
    assert app.post("/api/person/add", {"text": "对花生过敏"}).status_code == 200  # copy: voice
    done = run_turn(app, "把记忆关掉", call("settings", do="change", item="memory/memory-on", value="off"),  # copy: voice
                    call(memtool.NAME, action="read"), say("关了。"))  # copy: voice
    _, read = (done.result_of(c["id"]) for c in done.calls())
    assert app.get("/api/person").json()["settings"]["on"] is False
    assert read == loop.SWITCHED_OFF.format(name=memtool.NAME) and "花生" not in read
