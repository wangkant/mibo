"""A chat opened again with no recent window held reads its turns back from the page's copy (dm._rehydrate_page);
those turns are in the chat's record already, so the record does not take them again: each line is there once, the
fold finds nothing unread, and past-chat search returns the line once. A message said after it is taken once."""
from __future__ import annotations

from harness.app import App
from harness.character import agent_of
from harness.model import fail, say
from harness.turn import run_turn

from mibo.recall import pastchats
from mibo.text.channels import chat_key

TALK = [("我在读石黑一雄的《克拉拉与太阳》", "好书。"), ("周末想去爬山", "注意安全。")]  # copy: voice


def _reopened(app, model) -> tuple[App, object, str, list]:
    """`app` after its chat: the fold has read every line, the app closed, its recent window gone, opened again and
    the chat read back as the page's gauge reads it. (the app, its agent, the chat's key, its record before as
    (seq, words))."""
    app.model.script(fail(500), purpose="fold")
    for said, reply in TALK:
        assert run_turn(app, said, say(reply)).status == 200
    agent, pkey = agent_of(app), chat_key(app.workspace._main.conversation)[1]
    before = [(r["seq"], r["text"]) for r in agent.chat_log.read(pkey)]
    agent.person_store.data["fold"].setdefault("upto", {})[pkey] = agent.chat_log.last_seq(pkey)
    agent._save_person()
    app.close()
    for found in app.home.rglob("recent.json"):
        found.unlink()
    again = App(app.home, model, LLM_MAX_RETRIES="0").open()
    again.model.script(fail(500), purpose="fold")
    assert again.get("/api/chat/context").json()["held"] is True
    return again, agent_of(again), pkey, before


def test_a_chat_read_back_from_the_page_leaves_its_record_as_it_was(app, model):
    again, agent, pkey, before = _reopened(app, model)
    try:
        # The fold's own way in: each chat's record given what its turns hold, then counted.
        unread = agent.chat_log.unread(agent._person_cursors(agent.person_store))
        assert [text for _seq, text in before] == [line for pair in TALK for line in pair]
        assert [(r["seq"], r["text"]) for r in agent.chat_log.read(pkey)] == before and unread["lines"] == 0
        found = pastchats.search(pastchats.scope(agent, "private:browser:elsewhere"), "克拉拉与太阳")[0]
        assert found.count("克拉拉与太阳") == 1, found
    finally:
        again.close()


def test_a_message_after_the_chat_is_read_back_is_taken_once_and_the_earlier_lines_stay(app, model):
    again, agent, pkey, old = _reopened(app, model)
    try:
        assert run_turn(again, "明天会下雨吗", say("可能会。")).status == 200  # copy: voice
        rows = agent.chat_log.read(pkey)
        assert [(r["seq"], r["text"]) for r in rows][:len(old)] == old
        assert [r["text"] for r in rows[len(old):]] == ["明天会下雨吗", "可能会。"]
        unread = agent.chat_log.unread(agent._person_cursors(agent.person_store))
        assert (unread["lines"], unread["theirs"]) == (2, 1)
    finally:
        again.close()
