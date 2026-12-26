"""Turn-local specialists and independent sidebar agents."""
from __future__ import annotations

import asyncio
import threading
from contextlib import contextmanager

from harness.home import restarted
from harness.model import call, hang, held, reading, say
from harness.wait import until

from mibo.engine import catalog, kepthelpers
from mibo.engine.loop import ChatLookups


def test_a_specialist_is_reusable_only_in_the_turn_that_created_it(app, turn):
    brief = "Check dates against original sources."
    create = call("subagent", name="Verifier", specialty=brief, task="Check A.")
    reuse = call("subagent", name="verifier", task="Check B.")
    done = turn("Check the dates.", create, say("A verified."), reuse, say("B verified."), say("Both verified."))
    for body in done.asked()[1:4:2]:
        assert brief in body["messages"][1]["content"]
        assert brief not in body["messages"][0]["content"]
        assert {t["function"]["name"] for t in body["tools"]} <= catalog.READS
    assert not app.get("/api/agents").json()["agents"]
    later = turn("Another check.", reuse, say("Done."), say("Checked."))
    assert brief not in later.asked()[1]["messages"][1]["content"]


def test_a_read_only_specialist_cannot_be_upgraded_mid_turn(turn):
    done = turn("Check it.", call("subagent", name="Check", specialty="Verify.", task="Read."),
                say("Done."), call("subagent", name="Check", task="Write.", reads_only=False), say("Stopped."))
    assert "read-only" in done.result_of(done.calls()[-1]["id"])


def _launch():
    return call("keep_subagent", action="launch", name="Reviewer", task="Check the evidence.",
                assignment="Review item A.")


def test_declining_an_independent_agent_creates_nothing(app, turn):
    done = turn("Start a separate review.", _launch(), say("Cancelled."), cards="no")
    assert done.cards and not app.get("/api/agents").json()["agents"]
    assert not app.workspace.character.agent_jobs


@contextmanager
def _hold_assignments(app, monkeypatch):
    """Let the caller finish and the test script the separate agent before it reaches the model."""
    ready = threading.Event()
    real = app.workspace.chat

    async def delayed(*args, **kwargs):
        if kwargs.get("approved_agent"):
            await asyncio.wait_for(asyncio.to_thread(ready.wait, 8), 10)
        return await real(*args, **kwargs)

    monkeypatch.setattr(app.workspace, "chat", delayed)
    try:
        yield
    finally:
        ready.set()


def test_a_pending_assignment_is_not_asked_for_twice_or_given_more_access(app, turn, monkeypatch):
    states = []

    def changed():
        states.extend(app.workspace.agent_runs.values())

    monkeypatch.setattr(app.workspace, "chat_changed", changed)
    with _hold_assignments(app, monkeypatch):
        again = call("keep_subagent", action="launch", name="Reviewer", reads_only=False, assignment="Check B.")
        done = turn("Start a separate review.", _launch(), again, say("Queued once."), cards="yes")
        assert len(done.cards) == 1 and done.result_of(done.calls()[-1]["id"]) == kepthelpers.PENDING
        (agent,) = app.get("/api/agents").json()["agents"]
        assert agent["readsOnly"] and agent["runState"] == "queued"
        app.model.script(say("Independent report."))
    until(lambda: "finished" in states, 5, 0.05, "the finished run")
    assert list(dict.fromkeys(states)) == ["queued", "running", "finished"]
    (agent,) = app.get("/api/agents").json()["agents"]
    history = app.get("/api/chat/history?chat=" + agent["chat"]).json()["messages"]
    assert [message["text"] for message in history] == ["Review item A.", "Independent report."]
    app.model.check()


def test_stopping_an_assignment_targets_only_the_job_that_was_on_screen(app, turn, monkeypatch):
    def listed():
        return app.get("/api/agents").json()["agents"][0]

    def stop(agent):
        return app.post("/api/agents/stop", {"id": agent["id"], "runId": agent["runId"]},
                        own_page=True).json()["stopped"]

    with _hold_assignments(app, monkeypatch):
        turn("Start a separate review.", _launch(), say("Queued."), cards="yes")
        first = listed()
        assert first["runState"] == "queued" and stop(first)
        assert listed()["runState"] == "stopped" and "runId" not in listed()
        turn("Try again.", _launch(), say("Queued again."), cards="yes")
        second = listed()
        assert first["runId"] != second["runId"] and not stop(first)
        app.model.script(hang())
    until(lambda: listed()["runState"] == "running" and not app.model.left(), 10, 0.05, "the running job")
    assert listed()["runState"] == "running" and stop(second)
    until(lambda: listed()["runState"] == "stopped", 5, 0.05, "the stopped job")
    assert listed()["runState"] == "stopped" and not stop(second)
    history = app.get("/api/chat/history?chat=" + listed()["chat"]).json()["messages"]
    assert len(history) == 1 and history[0]["failed"] == "stopped" and _launches(app) == []
    app.model.check()


def test_an_independent_agent_runs_after_the_caller_and_keeps_its_own_result(app, turn, monkeypatch):
    with _hold_assignments(app, monkeypatch):
        done = turn("Start a separate review.", _launch(), say("Queued."), cards="yes")
        assert done.reply == "Queued."
        assert "Review item A." in done.cards[0]["card"]["en"]["lines"]
        app.model.script(say("Independent report."))
    agent = until(lambda: (a := app.get("/api/agents").json()["agents"][0]).get("runState") in ("finished", "failed")
                  and a, 5, 0.05, "the run's end")
    assert agent["runState"] == "finished" and agent["readsOnly"]
    messages = app.get("/api/chat/history?chat=" + agent["chat"]).json()["messages"]
    assert [m["text"] for m in messages] == ["Review item A.", "Independent report."]
    assert "Independent report." not in app.get("/api/chat/history").text and _launches(app) == []
    # The model wrote the assignment: in the record memory learns from, it is no line of the person's.
    assert app.workspace.db.read("SELECT self FROM chatlog WHERE text = 'Review item A.'") == [(1,)]
    app.model.check()


def _launches(app) -> list:
    """The assignments kept for the next start."""
    return app.workspace.db.read("SELECT body FROM page_messages WHERE kind = 'launch'")


def test_an_agent_the_app_closed_on_before_its_turn_is_told_at_the_next_start_and_can_be_sent_again(app, turn, monkeypatch):
    with _hold_assignments(app, monkeypatch):
        turn("Start a separate review.", _launch(), say("Queued."), cards="yes")
        (agent,) = app.get("/api/agents").json()["agents"]
        # Nothing of it is in its chat before its turn.
        assert agent["runState"] == "queued" and app.get("/api/chat/history?chat=" + agent["chat"]).json()["messages"] == []
        again = restarted(app)
    try:
        def told() -> tuple:
            messages = again.get("/api/chat/history?chat=" + agent["chat"]).json()["messages"]
            return (again.get("/api/agents").json()["agents"][0].get("runState"),
                    [(m["text"], m.get("failed")) for m in messages], _launches(again))
        assert told() == ("failed", [("Review item A.", "interrupted")], [])
        again.model.script(say("Independent report."))
        sent = again.post("/api/chat", {"text": "Review item A.", "chat": agent["chat"], "retry": 1}).json()
        assert sent["reply"] == "Independent report."
        assert told() == (None, [("Review item A.", None), ("Independent report.", None)], [])
    finally:
        again.close()


def test_an_agent_deleted_before_its_turn_never_runs(app, turn):
    gate = threading.Event()
    asked = threading.Thread(target=lambda: turn("Start a separate review.", _launch(), held(gate, say("Queued.")),
                                                 cards="yes"), daemon=True)
    asked.start()
    try:
        agent = until(lambda: next((a for a in app.get("/api/agents").json()["agents"] if a.get("runState") == "queued"),
                                   None), 10, 0.02, "the queued agent")
        deleting = threading.Thread(target=lambda: app.post("/api/agents/delete", {"id": agent["id"]}, own_page=True),
                                    daemon=True)
        deleting.start()
        until(lambda: app.workspace.agent_runs.get(agent["id"]) != "queued", 10, 0.02, "the assignment taken back")
    finally:
        gate.set()
    asked.join(30)
    deleting.join(30)
    assert not any("Review item A." in str(m["content"]) for body in app.model.asked()
                   for m in body["body"]["messages"] if m["role"] == "user")
    assert app.get("/api/agents").json()["agents"] == [] and _launches(app) == []


def test_using_the_agent_by_name_after_its_launch_leaves_the_approved_run_in_place(app, turn, monkeypatch):
    with _hold_assignments(app, monkeypatch):
        # Started by its name as a helper in the same turn: when it was last used changes, nothing approved does.
        turn("Start a separate review.", _launch(), call("subagent", name="Reviewer", task="Glance at item A."),
             say("Item A is short."), say("Queued."), cards="yes")
        app.model.script(say("Independent report."))
    agent = until(lambda: (a := app.get("/api/agents").json()["agents"][0]).get("runState") in ("finished", "failed")
                  and a, 5, 0.05, "the run's end")
    assert agent["runState"] == "finished"
    app.model.check()


async def test_a_temporary_chat_keeps_no_helper_and_asks_nothing(tmp_path):
    asked = []

    class Agent:
        memory_file = tmp_path / "memory.json"

        @staticmethod
        async def ask_in_chat(conversation, card, risk):
            asked.append(card)
            return True

    reply = await kepthelpers.use(Agent(), {"name": "A", "action": "keep", "task": "B"},
                                  ChatLookups(None, "incognito-test"))
    assert reply.startswith("(not kept: this is a temporary chat") and asked == []
    assert not kepthelpers.load(tmp_path)["kept"]


async def test_no_launch_from_helpers_private_chats_or_untrusted_material(tmp_path):
    class Agent:
        memory_file = tmp_path / "memory.json"

    outer = ChatLookups(None, "main")
    child = outer.helper("helper", reads_only=False)
    outside = ChatLookups(None, "main")
    outside.crossing.untyped.append("page")
    for job in (child, outside, ChatLookups(None, "incognito-test"), ChatLookups(None, "agent-test")):
        reply = await kepthelpers.use(Agent(), {"name": "A", "action": "launch", "task": "B", "assignment": "C"}, job)
        assert reply.startswith("Error: launch only")
    assert not kepthelpers.load(tmp_path)["kept"]


def test_a_message_of_the_persons_goes_ahead_of_an_agent_still_queued(app):
    gate, answers = threading.Event(), {}

    def send(text: str, chat: str) -> threading.Thread:
        worker = threading.Thread(target=lambda: answers.update({text: app.post(
            "/api/chat", {"text": text, "chat": chat, "attachments": [], "mark": "sent"}).json()}), daemon=True)
        worker.start()
        return worker
    app.model.script(_launch(), held(gate, say("Queued.")))
    app.model.script(reading(True), purpose="answer")
    caller = send("Start a separate review.", "main")
    card = until(lambda: app.get("/api/person/card").json()["card"], 20, 0.05, "the launch's question")
    assert app.post("/api/confirm", {"id": card["id"], "text": "OK"}, own_page=True).json()["yes"]
    until(lambda: len(app.model.asked()) == 2, 20, 0.05, "the caller's last round")
    assert app.get("/api/agents").json()["agents"][0]["runState"] == "queued"
    side = app.post("/api/chats").json()["id"]
    app.model.script(say("Hello to you."), say("Independent report."))
    hello = send("Hello?", side)
    until(lambda: app.get(f"/api/chat/history?chat={side}&mark=sent").json().get("waiting"), 10, 0.02, "the message in line")
    gate.set()
    caller.join(30)
    hello.join(30)
    assert answers["Hello?"]["reply"] == "Hello to you."
    agent = until(lambda: (a := app.get("/api/agents").json()["agents"][0]).get("runState") == "finished" and a, 10,
                  0.05, "the agent's run")
    said = app.get("/api/chat/history?chat=" + agent["chat"]).json()["messages"]
    assert [m["text"] for m in said] == ["Review item A.", "Independent report."]
