"""The conversations of the main chat, which goes on as one (engine/pagechat.py talks): the model names one in the reply
that begins it, in the same request, and a name they give stays; “New topic” begins the next at once, the model reading
nothing said before it; a deletion takes one out of the chat at once and, once its undo has passed, out of every place its
words were kept (the page's copy, the chats' index, the model's turns and checkpoint, the chat's record, the developers'
record of its tool calls), what was saved to memory aside; while its undo lasts no model reads it (a scheduled run, a fold of memory), and
the character's memory held by another program keeps it out of sight until it can go; the newest deleted while its reply
is under way stops that reply; one the app ended on before its undo passed goes at the next start."""
from __future__ import annotations

import threading

import pytest
from harness.app import App
from harness.character import agent_of
from harness.home import as_it_lies, files, forms
from harness.model import call, fail, held, say, think
from harness.turn import run_turn
from harness.wait import until

from mibo.app import workspace
from mibo.engine.character import NotReady
from mibo.feed import suggest
from mibo.recall import consolidate, pastchats, tooltrace
from mibo.store import chatindex
from mibo.text.channels import chat_key

PLACE = "Moonbay pier"  # copy: voice
LOG = {"title": "Log", "kind": "task", "request": "Append today's row to log.txt",
       "rule": {"repeat": "daily", "time": "08:00"}}


def _named(reply: str, title: str) -> dict:
    return say(f"{reply}\n<{suggest.TITLE}>{title}</{suggest.TITLE}>")


def _talks(app) -> list[dict]:
    return app.get("/api/chats").json()["talks"]


def _read(path) -> bytes:
    # The app may remove a file between the listing and the read, as a purge rewrites the tool record.
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return b""


def _holding(app, words: str) -> list[str]:
    """The files of the running app's home that hold `words`; SQLite's shared-memory index holds no rows and stays
    locked on Windows while the app runs."""
    runtime = app.home / "runtime"
    return [path.relative_to(runtime).as_posix() for path in files(runtime) if not path.name.endswith("-shm")
            and any(form in _read(path) for form in forms(words))]


@pytest.mark.parametrize("answer,reply,title", [
    (f"Here is a plan.\n<{suggest.TITLE}>Lisbon  weekend</{suggest.TITLE}>", "Here is a plan.", "Lisbon weekend"),
    (f"Here is a plan. <{suggest.TITLE}>Lisbon</{suggest.TITLE}>\n<{suggest.NAME}:talk>Thanks</{suggest.NAME}>",
     "Here is a plan.", "Lisbon"),
    # Cut off before its end: taken out, and no name.
    (f"Here is a plan.\n<{suggest.TITLE}>Lisb", "Here is a plan.", ""),
    ("Here is a plan.", "Here is a plan.", "")])
def test_the_name_is_taken_out_of_the_answer_wherever_it_stands(answer, reply, title):
    parted = suggest.parted(answer)
    assert (parted.words, parted.title) == (reply, title)


@pytest.mark.parametrize("written", [f"Sure.\n<{suggest.TITLE}>Lis", "Sure.\n<talk_ti", f"Sure.\n<{suggest.TITLE}>X</{suggest.TITLE}>"])
def test_no_piece_of_the_name_shows_while_the_reply_is_written(written):
    assert suggest.so_far(written) == "Sure."


def test_a_reply_cut_off_in_its_name_is_whole():
    assert suggest.reached(f"Sure.\n<{suggest.TITLE}>Lis") and not suggest.reached("Sure, the plan is")


def test_the_reply_that_begins_a_conversation_names_it_and_a_name_they_give_stays(app):
    done = run_turn(app, "Plan a weekend in Lisbon", _named("Here is a plan.", "Lisbon weekend"))
    assert done.reply == "Here is a plan." and [m["text"] for m in done.messages] == ["Plan a weekend in Lisbon", "Here is a plan."]
    assert suggest.TITLE_ASK.strip() in str(done.asked()[0]["messages"])
    (talk,) = _talks(app)
    assert talk["title"] == "Lisbon weekend"
    # Named, it is asked no more.
    again = run_turn(app, "And the hotels?", say("Two near the river."))
    assert suggest.TITLE_ASK.strip() not in str(again.asked()[0]["messages"])
    assert app.post("/api/talks/rename", {"id": talk["id"], "title": "  Our   trip "}).json() == {"ok": True}
    run_turn(app, "And the museums?", say("Three."))
    assert [(row["id"], row["title"]) for row in _talks(app)] == [(talk["id"], "Our trip")]
    assert app.post("/api/talks/rename", {"id": talk["id"], "title": ""}).status_code == 400
    assert app.post("/api/talks/rename", {"id": 999, "title": "Other"}).status_code == 400


def test_new_topic_begins_a_conversation_at_once_where_the_model_reads_nothing_said_before(app):
    run_turn(app, f"We meet at {PLACE} tomorrow", _named("See you there.", "Meeting"))
    assert app.post("/api/talks/new").json() == {"ok": True}
    assert [row["title"] for row in _talks(app)] == ["", "Meeting"]
    # One not written in yet is not begun again.
    assert app.post("/api/talks/new").json() == {"ok": True}
    shown = app.get("/api/chat/history").json()
    assert [m["role"] for m in shown["messages"]][-1] == "talk" and "summary" not in shown
    assert sum(m["role"] == "talk" for m in shown["messages"]) == 1
    done = run_turn(app, "Where do we meet?", _named("I don't know yet.", "Where to meet"))
    # The turns before are not read; what search of past chats recalls of them may be, as after “Clear context”.
    sent = done.asked()[0]["messages"]
    assert not [m for m in sent if m["role"] == "assistant"]
    assert not [m for m in sent if m["role"] == "user" and str(m["content"]).startswith("We meet")]
    assert suggest.TITLE_ASK.strip() in str(done.asked()[0]["messages"])
    assert [row["title"] for row in _talks(app)] == ["Where to meet", "Meeting"]


def test_a_deleted_conversation_goes_from_every_place_its_words_were_kept_once_its_undo_has_passed(app, monkeypatch):
    run_turn(app, f"Did we talk about {PLACE}?", [think(f"Look for {PLACE}."), call(pastchats.NAME, query=PLACE)],
             _named("Not before.", "Pier"))
    assert PLACE in str(tooltrace.read(tooltrace.path(app.home / "runtime")))
    app.post("/api/talks/new")
    run_turn(app, "Book a table for two", _named("Booked.", "Dinner"))
    pier = _talks(app)[1]
    told = app.post("/api/talks/delete", {"id": pier["id"]}).json()
    # Out of the chat, its list and its search at once.
    assert told["ok"] and [row["title"] for row in _talks(app)] == ["Dinner"]
    assert PLACE not in str(app.get("/api/chat/history").json())
    assert app.post("/api/chats/search", {"words": "Moonbay"}).json()["found"] == []
    # Taken back, and deleted again with an undo that soon passes.
    assert app.post("/api/talks/undo", {"token": told["token"]}).json() == {"ok": True}
    assert [row["title"] for row in _talks(app)] == ["Dinner", "Pier"] and PLACE in str(app.get("/api/chat/history").json())
    monkeypatch.setattr(workspace, "UNDO_S", 0.1)
    told = app.post("/api/talks/delete", {"id": pier["id"]}).json()
    # The chats' index keeps its words folded.
    until(lambda: not _holding(app, PLACE) and not _holding(app, chatindex.fold(PLACE)),
          what="every copy of the deleted conversation gone")
    assert app.post("/api/talks/undo", {"token": told["token"]}).status_code == 400
    # The other conversation stays everywhere, and the model goes on from it.
    history = app.get("/api/chat/history").json()["messages"]
    assert [m.get("text") for m in history if m["role"] != "talk"] == ["Book a table for two", "Booked."]
    assert "Book a table" in str(agent_of(app).dm_history)
    after = run_turn(app, "Anything else?", say("No."))
    assert "Book a table for two" in str(after.asked()[0]["messages"]) and PLACE not in str(after.asked()[0]["messages"])


def test_a_checkpoint_that_summed_up_a_deleted_conversation_goes_with_it(app, monkeypatch):
    for n in range(3):
        run_turn(app, f"Note {n}: we meet at {PLACE}", say(f"Noted {n}."))
    app.model.script(say(f"Threads:\n- meeting at {PLACE}"), purpose="compact")
    assert app.post("/api/chat/compact").json()["compacted"] is True
    assert PLACE in app.get("/api/chat/history").json()["summary"]["text"]
    monkeypatch.setattr(workspace, "UNDO_S", 0.1)
    app.post("/api/talks/delete", {"id": _talks(app)[0]["id"]})
    until(lambda: not _holding(app, PLACE), what="the checkpoint gone")
    summary = app.get("/api/chat/history").json()["summary"]
    assert summary["cleared"] and summary["text"] == ""
    after = run_turn(app, "Where do we meet?", say("I don't know."))
    assert PLACE not in str(after.asked()[0]["messages"])


def test_the_newest_deleted_while_its_reply_is_under_way_stops_it_and_comes_back_with_the_undo(app):
    gate = threading.Event()
    sent = threading.Thread(target=run_turn, args=(app, "Tell me a long story", held(gate, say("Once upon a time."))),
                            daemon=True)
    sent.start()
    main = app.workspace.main_chat
    until(lambda: app.workspace.replying(main.conversation), what="the reply under way")
    (talk,) = _talks(app)
    told = app.post("/api/talks/delete", {"id": talk["id"]}).json()
    assert told["ok"] and _talks(app) == [] and app.get("/api/chat/history").json()["messages"] == []
    gate.set()
    sent.join(30)
    assert app.post("/api/talks/undo", {"token": told["token"]}).json() == {"ok": True}
    (said,) = app.get("/api/chat/history").json()["messages"]
    assert said["text"] == "Tell me a long story" and said["failed"] == "stopped"


def test_a_deletion_the_app_ended_on_is_done_at_the_next_start(app, tmp_path):
    run_turn(app, f"We meet at {PLACE}", _named("See you.", "Meeting"))
    app.post("/api/talks/new")
    run_turn(app, "Book a table", _named("Booked.", "Dinner"))
    app.post("/api/talks/delete", {"id": _talks(app)[1]["id"]})
    home = as_it_lies(app, tmp_path / "as-it-lay")
    app.close()
    again = App(home, app.model, LLM_MAX_RETRIES="0").open()
    try:
        assert [row["title"] for row in _talks(again)] == ["Dinner"]
        until(lambda: not _holding(again, PLACE), what="the deleted conversation gone at the start")
    finally:
        again.close()


def test_a_scheduled_run_while_a_deleted_conversation_can_be_undone_reads_none_of_it(app):
    run_turn(app, f"We meet at {PLACE} tomorrow", say("See you there."))
    told = app.post("/api/talks/delete", {"id": _talks(app)[0]["id"]}).json()
    (task,) = app.post("/api/schedule", {"action": "create", "fields": LOG}).json()["tasks"]
    app.model.script(say("Done."))
    app.post("/api/schedule", {"action": "run", "id": task["id"]})
    until(lambda: app.get("/api/schedule").json()["tasks"][0]["runs"], 30, 0.05, "the run")
    assert PLACE not in str(app.model.asked()[-1])
    # Its undo ended as the run began.
    assert app.post("/api/talks/undo", {"token": told["token"]}).status_code == 400


def test_no_fold_of_memory_reads_a_deleted_conversation_while_its_undo_lasts(app, monkeypatch):
    run_turn(app, f"I swim at {PLACE} every morning", say("Lovely."))
    agent, conv = agent_of(app), chat_key(app.workspace.main_chat.conversation)[1]
    read = agent._memory_gen(conv)
    told = app.post("/api/talks/delete", {"id": _talks(app)[0]["id"]}).json()
    # A fold already out keeps nothing of what it read, and a fold due begins only once the conversation is gone or back.
    assert agent._memory_gen(conv) > read and agent._fold_on()
    monkeypatch.setattr(consolidate, "PERSON_FOLD_LINES", 1)
    assert agent.holding() and agent._maybe_fold_person() is None
    assert app.post("/api/talks/undo", {"token": told["token"]}).json() == {"ok": True}
    assert not agent.holding()


def test_a_deletion_whose_memory_another_program_holds_stays_out_of_sight_and_goes_before_the_next_turn(app, monkeypatch):
    run_turn(app, f"We meet at {PLACE} tomorrow", say("See you there."))
    character = app.workspace.character
    forget, ready = character.forget_span, []

    async def held_by_another_program(*args) -> None:
        if not ready:
            raise NotReady("memory.json is held by another program")
        await forget(*args)
    monkeypatch.setattr(character, "forget_span", held_by_another_program)
    monkeypatch.setattr(workspace, "UNDO_S", 0.1)
    told = app.post("/api/talks/delete", {"id": _talks(app)[0]["id"]}).json()
    until(lambda: not app.workspace._talk_timers, what="its undo over")
    assert app.post("/api/talks/undo", {"token": told["token"]}).status_code == 400
    assert _talks(app) == [] and app.workspace.main_chat.held and PLACE in str(agent_of(app).dm_history)
    ready.append(True)
    after = run_turn(app, "Where do we meet?", say("I don't know."))
    assert PLACE not in str(after.asked()[0]["messages"]) and not app.workspace.main_chat.held
    # The chats' index keeps its words folded.
    until(lambda: not _holding(app, PLACE) and not _holding(app, chatindex.fold(PLACE)),
          what="every copy of the deleted conversation gone")


def test_a_conversation_whose_first_message_is_sent_again_keeps_the_name_they_gave_it(app):
    run_turn(app, "Plan a weekend in Lisbon", fail(500))
    (talk,) = _talks(app)
    assert app.post("/api/talks/rename", {"id": talk["id"], "title": "Our trip"}).json() == {"ok": True}
    (said,) = app.get("/api/chat/history").json()["messages"]
    app.model.script(say("Here is a plan."))
    assert app.post("/api/chat", {"text": said["text"], "retry": said["seq"]}).json()["reply"] == "Here is a plan."
    assert [row["title"] for row in _talks(app)] == ["Our trip"]
