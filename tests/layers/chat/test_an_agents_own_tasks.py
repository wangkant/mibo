"""A task asked for in an agent's chat, or for an agent by name, is that agent's: each run works to its instructions, in
its own chat, where the result, the notification's press and a question of the run belong; its row says how the run
ended. An agent that only reads does no act, and one deleted leaves its tasks paused, which is said."""
from __future__ import annotations

from types import SimpleNamespace

from harness.folders import Profile
from harness.model import call, hang, reading, say
from harness.wait import until

from mibo.safety.acting import Modes
from mibo.text import i18n

FARES = {"title": "Fares", "kind": "task", "request": "Look up the fares", "when": "every day at 8",
         "rule": {"repeat": "daily", "time": "08:00"}}
STANDING = "Answer in one line, the cheapest first."


def _agent(app, name: str = "Travel", reads_only: bool = False) -> tuple[str, str]:
    """An agent made on the app's own page, and the id of its chat, opened once."""
    ident = app.post("/api/agents", {"name": name, "task": STANDING, "readsOnly": reads_only}, own_page=True).json()["id"]
    return ident, app.post("/api/agents/chat", {"id": ident}).json()["chat"]["id"]


def _said(app, chat: str = "main") -> list[dict]:
    return [m for m in app.get(f"/api/chat/history?chat={chat}").json()["messages"] if m.get("task")]


def _task(app) -> dict:
    return app.get("/api/schedule").json()["tasks"][0]


def _run(app, *replies) -> dict:
    """The one task run by hand to its end; its run's record."""
    before = len(_task(app)["runs"])
    app.model.script(*replies)
    app.post("/api/schedule", {"action": "run", "id": _task(app)["id"]})
    return until(lambda: len(runs := _task(app)["runs"]) > before and runs, 30, 0.05, "the run")[0]


def test_a_task_asked_for_in_an_agents_chat_is_done_by_it_and_told_there(app, turn):
    ident, chat = _agent(app)
    told = []
    app.app.state.window = SimpleNamespace(notify=lambda *args: told.append(args), pet_look=lambda: None,
                                           is_own_page=lambda key: False)
    done = turn("Look up the fares every day at 8", call("schedule_create", **FARES), say("Every day at 8."),
                conversation=chat)
    assert "Their agent Travel does it, and its chat gets each result." in done.result_of(done.calls()[0]["id"])
    assert _task(app)["agent"] == ident
    assert _run(app, say("Lisbon, 40 euros."))["state"] == "done"
    (line,) = _said(app, chat)
    assert line["text"] == "Lisbon, 40 euros." and _said(app) == []
    assert STANDING in app.model.asked()[-1]["body"]["messages"][0]["content"]
    assert told == [("Lisbon, 40 euros.", False, "Fares", f"chat/{chat}")]
    (row,) = app.get("/api/agents").json()["agents"]
    assert row["runState"] == "finished"


def test_a_question_of_an_agents_run_is_asked_in_its_chat_and_answered_there(app, turn, tmp_path, monkeypatch):
    person, told = Profile(tmp_path / "profile", monkeypatch), []
    _ident, chat = _agent(app)
    turn("Look up the fares every day at 8", call("schedule_create", **FARES), say("Every day at 8."), conversation=chat)
    app.app.state.window = SimpleNamespace(notify=lambda *args: told.append(args), pet_look=lambda: None,
                                           frame_key="own", is_own_page=lambda key: key == "own")
    Modes(app.workspace.desktop).set("off")
    app.model.script(call("list_files", path=str(person.root / "Desktop")), say("Lisbon, 40 euros."))
    app.post("/api/schedule", {"action": "run", "id": _task(app)["id"]})

    def asked(chat: str) -> list[dict]:
        return [m["ask"] for m in app.get(f"/api/chat/history?chat={chat}").json()["messages"] if m.get("ask")]
    (question,) = until(lambda: asked(chat), 30, 0.05, "the question")
    assert question["state"] == "waiting" and asked("main") == [] and app.workspace.now()["now"]["chat"] == chat
    # A press on its notification opens that chat.
    until(lambda: [args[1:] for args in told] == [(False, "", f"chat/{chat}")], 30, 0.05, "the notification")
    app.model.script(reading(True), purpose="answer")
    assert app.post("/api/confirm", {"id": question["id"], "text": "OK"}, own_page=True).json()["ok"]
    assert until(lambda: _task(app)["runs"], 30, 0.05, "the run")[0]["state"] == "done"


def test_an_agents_run_is_stopped_though_its_task_was_deleted_meanwhile(app, turn):
    _ident, chat = _agent(app)
    turn("Look up the fares every day at 8", call("schedule_create", **FARES), say("Every day at 8."), conversation=chat)
    task, asked = _task(app)["id"], len(app.model.asked())
    app.model.script(hang())
    app.post("/api/schedule", {"action": "run", "id": task})
    until(lambda: len(app.model.asked()) > asked, 30, 0.05, "the run under way")
    app.post("/api/schedule", {"action": "delete", "id": task}, own_page=True)
    assert app.post("/api/chat/stop", {"chat": "", "turn": task}).json() == {"stopped": True}


def test_a_task_is_given_to_an_agent_by_name_and_to_no_agent_they_do_not_have(app, turn):
    ident, _chat = _agent(app)
    done = turn("Have Travel look up the fares every day at 8, and Cooking the menu",
                [call("schedule_create", **FARES, agent="travel"), call("schedule_create", **FARES, agent="Cooking")],
                say("Done."))
    kept, refused = (done.result_of(one["id"]) for one in done.calls())
    assert kept.startswith("(made: Fares") and refused == "(not made: they have no agent by that name)"
    assert [t["agent"] for t in app.get("/api/schedule").json()["tasks"]] == [ident]
    listed = turn("What tasks are there?", call("schedule_list"), say("One."))
    assert "by their agent Travel, in its chat" in listed.result_of(listed.calls()[0]["id"])


def test_an_agent_that_only_reads_is_given_no_task_that_acts(app, turn):
    _agent(app, reads_only=True)
    post = {**FARES, "scope": {"area": "browser", "site": "example.com", "act": "post", "text": "the fares"}}
    done = turn("Have Travel post the fares on example.com every day at 8: the fares",
                [call("schedule_create", **post, agent="Travel"), call("schedule_create", **FARES, agent="Travel")],
                say("Done."))
    acting, reading = (done.result_of(one["id"]) for one in done.calls())
    assert acting.startswith("(not made: that agent only searches and reads") and reading.startswith("(made: Fares")
    board = app.workspace.schedule
    frame = board._frame(board._store().tasks[0], 0, False, {}, board.zone(0)[1])
    assert "it only searches and reads" in frame and "propose_action" not in frame


def test_a_deleted_agents_task_is_paused_and_they_are_told_where_it_would_go_on(app, turn):
    ident, chat = _agent(app)
    turn("Look up the fares every day at 8", call("schedule_create", **FARES), say("Every day at 8."), conversation=chat)
    app.post("/api/agents/delete", {"id": ident}, own_page=True)
    app.workspace.schedule.wake.set()
    (line,) = until(lambda: _said(app), 30, 0.05, "the line about its task")
    assert line["text"] == i18n.t("panels.schedule.lines.agentGone", app.workspace.schedule.ui(), title="Fares")
    assert not _task(app)["active"] and not _task(app)["agent"]
    # Resumed, it is a task of the main chat.
    app.post("/api/schedule", {"action": "resume", "id": _task(app)["id"]}, own_page=True)
    assert _run(app, say("Porto, 30 euros."))["state"] == "done"
    assert [m["text"] for m in _said(app)][-1] == "Porto, 30 euros."


def test_a_task_changes_hands_as_they_ask(app, turn):
    ident, _chat = _agent(app)
    turn("Look up the fares every day at 8", call("schedule_create", **FARES), say("Every day at 8."))
    task = _task(app)["id"]
    for name, told, agent in (("travel", " · by their agent Travel, in its chat)", ident), ("main", ")", None)):
        done = turn("Give the fares to that one", call("schedule_edit", id=task, action="update", agent=name), say("Done."))
        said = done.result_of(done.calls()[0]["id"])
        assert said.startswith("(changed: Fares") and said.endswith(told) and ("by their agent" in said) == bool(agent)
        assert _task(app)["agent"] == agent and _task(app)["request"] == FARES["request"]


def test_the_question_about_a_task_names_the_agent_it_is_for(app, turn):
    ident, _chat = _agent(app)
    # What came with their message may have asked for it: made on their yes alone.
    note = {"kind": "file", "name": "note.txt", "data": "RmFyZXM="}
    done = turn("Have Travel look up the fares every day at 8", call("schedule_create", **FARES, agent="Travel"),
                say("Every day at 8."), attachments=[note])
    (question,) = done.questions
    assert i18n.t("schedulechat.askAgent", "en", name="Travel") in question["text"] and _task(app)["agent"] == ident
