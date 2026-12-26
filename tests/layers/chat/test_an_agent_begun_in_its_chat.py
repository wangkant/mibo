"""A new agent begins with the first message of a chat of its own: what the person typed is its instructions and its name
is cut from it, until the reply to that same message brings both in the model's words, ahead of its own (agentchats.NEW),
in no request more. Later words about how to work change the instructions the same way, and the row under the reply takes
that back. A chat left without a word leaves nothing."""
from __future__ import annotations

import pytest
from harness.home import restarted
from harness.model import call, fail, say

from mibo.engine import agentchats, kepthelpers

FIRST = "帮我查机票，按我给的日期列出最便宜的三班"  # copy: voice
TASK = "按指定日期查询机票，每次列出最便宜的三班。"
SETUP = f'<agent_setup name="机票查询">{TASK}</agent_setup>\n'
ASKS = "每次列出最便宜的三班机票。请问哪一天出发？"


def _new(app) -> str:
    return app.post("/api/agents/new", {}, own_page=True).json()["chat"]["id"]


def _agents(app) -> list[tuple]:
    return [(a["name"], a["task"], a["chat"]) for a in app.get("/api/chats").json()["agents"]]


def _system(done, n: int = 0) -> str:
    return done.asked()[n]["messages"][0]["content"]


def _last(app, chat: str) -> dict:
    return app.get(f"/api/chat/history?chat={chat}").json()["messages"][-1]


def test_the_first_message_makes_the_agent_and_its_reply_names_it_in_one_request(app, turn):
    chat = _new(app)
    assert _agents(app) == [] and [c["title"] for c in app.get("/api/chats").json()["chats"]] == [""]
    done = turn(FIRST, say(SETUP + ASKS), conversation=chat)
    assert len(done.asked()) == 1 and agentchats.NEW in _system(done) and FIRST in _system(done)
    assert done.reply == ASKS and _last(app, chat)["text"] == ASKS and "retold" not in _last(app, chat)
    assert _agents(app) == [("机票查询", TASK, chat)] and app.get("/api/chats").json()["chats"] == []
    # From then on it works to those words, and the mark is no part of what it reads of the chat.
    later = turn("下周五", say("三班。"), conversation=chat)  # copy: voice
    assert _system(later).endswith(agentchats.instructions(kepthelpers.named(app.workspace.helpers_folder(), "机票查询")))
    assert agentchats.NEW not in _system(later) and TASK in _system(later)
    assert "agent_setup" not in str(later.asked()[0]["messages"][1:])


@pytest.mark.parametrize(("first", "name"), [
    (FIRST, "帮我查机票"), ("Look up flights for the dates I give and list the three cheapest", "Look up flights for…"),
    ("你好", "你好")])  # copy: voice
def test_a_model_that_leaves_the_mark_out_leaves_their_own_words_and_a_name_cut_from_them(app, turn, first, name):
    chat = _new(app)
    done = turn(first, say("好的。"), conversation=chat)  # copy: voice
    assert done.reply == "好的。" and _agents(app) == [(name, first, chat)]
    assert agentchats.KEEPS in _system(turn("1", say("2"), conversation=chat))


def test_a_task_begun_at_once_is_named_ahead_of_its_first_call(app, turn):
    chat = _new(app)
    done = turn("List what my notes folder holds.",
                [say('<agent_setup name="Notes lister">List the notes folder.</agent_setup>'), call("memory", action="read")],
                say("Nothing is in it."), conversation=chat)
    assert done.reply == "Nothing is in it." and _agents(app) == [("Notes lister", "List the notes folder.", chat)]


def test_an_agent_is_there_from_its_first_message_on_whatever_becomes_of_the_reply(app):
    chat = _new(app)
    app.model.script(fail(500))
    app.post("/api/chat", {"text": FIRST, "chat": chat})
    assert _agents(app) == [("帮我查机票", FIRST, chat)]
    # Sent again, it is the same agent, new still.
    app.model.script(say(SETUP + ASKS))
    seq = _last(app, chat)["seq"]
    assert app.post("/api/chat", {"text": FIRST, "chat": chat, "retry": seq}).json()["reply"] == ASKS
    assert _agents(app) == [("机票查询", TASK, chat)]


def test_what_they_say_about_how_to_work_changes_the_instructions_and_is_taken_back(app, turn):
    chat = _new(app)
    turn(FIRST, say(SETUP + ASKS), conversation=chat)
    done = turn("以后都用表格", say(f"<agent_setup>{TASK}用表格列出。</agent_setup>以后都用表格列出。"), conversation=chat)  # copy: voice
    assert done.reply == "以后都用表格列出。" and _agents(app)[0][:2] == ("机票查询", TASK + "用表格列出。")
    reply = _last(app, chat)
    assert reply["retold"] and app.post("/api/agents/undo", {"chat": chat, "seq": reply["seq"]}, own_page=True).status_code == 200
    assert _agents(app)[0][:2] == ("机票查询", TASK) and not _last(app, chat)["retold"]
    # Once taken back, or written anew on the page since, nothing is put over it.
    assert app.post("/api/agents/undo", {"chat": chat, "seq": reply["seq"]}, own_page=True).json() == {"error": "agent_changed"}
    done = turn("短一点", say("<agent_setup>短。</agent_setup>好的。"), conversation=chat)  # copy: voice
    ident = app.get("/api/agents").json()["agents"][0]["id"]
    app.post("/api/agents/edit", {"id": ident, "task": "Mine."}, own_page=True)
    assert app.post("/api/agents/undo", {"chat": chat, "seq": _last(app, chat)["seq"]}, own_page=True).json() == {
        "error": "agent_changed"}
    assert _agents(app)[0][1] == "Mine."


def test_an_untouched_new_chat_is_given_again_and_shown_nowhere(app):
    chat = _new(app)
    assert _new(app) == chat
    later = restarted(app)
    try:
        assert _new(later) == chat and _agents(later) == []
        assert not any(c["title"] for c in later.get("/api/chats").json()["chats"])
    finally:
        later.close()


def test_two_agents_told_the_same_words_have_names_of_their_own(app, turn):
    for _ in range(2):
        turn(FIRST, say(SETUP + ASKS), conversation=_new(app))
    assert [name for name, _, _ in _agents(app)] == ["机票查询", "机票查询 2"]


def test_no_new_agent_past_the_most_there_may_be(app, monkeypatch):
    monkeypatch.setattr(kepthelpers, "MOST", 0)
    assert app.post("/api/agents/new", {}, own_page=True).json() == {"error": "agent_too_many"}
