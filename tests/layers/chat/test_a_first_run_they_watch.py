"""A task that acts is run once with its person there before it is on (panels/schedule.py): its question offers it, the run
begins as the reply that made it ends, with every tool that acts and its questions asked in the chat, and the card under its
result lists what it did, read by code. A press there turns the task on for that and nothing else, by the card's own seal; a
run they stopped, one that did not finish or the app closed on turns nothing on, and says what it did. A later run is offered
the tools it acted and read with then, does the same act elsewhere in no other place, and leaves the rest as a button."""
from __future__ import annotations

import asyncio
import json
import sys
import threading
from pathlib import Path

import pytest
from harness.app import App, quiet_start
from harness.folders import granted
from harness.model import call, fail, held, say
from harness.wait import until

from mibo import guards
from mibo.engine import loop, schedule_tool
from mibo.engine import schedule as sd
from mibo.feed import life
from mibo.panels import schedule
from mibo.panels.schedule import Board
from mibo.safety import review
from mibo.text import i18n

SAID = "Every evening write a short note of the day into my notes folder"
STRONG = "standin-strong-2"


@pytest.fixture(params=[STRONG, "scripted"], ids=["lean", "full"])
def app(request, model, monkeypatch):
    quiet_start(monkeypatch)
    import os
    served = App(Path(os.environ["AGENT_HOME"]), model, LLM_MAX_RETRIES="0", LLM_MODEL=request.param).open()
    served.lean = request.param == STRONG
    yield served
    served.close()


@pytest.fixture
def folder(app, tmp_path):
    for name in ("notes", "other"):
        (tmp_path / name).mkdir()
        granted(app, tmp_path / name)
    return tmp_path / "notes"


def _task(app) -> dict:
    (task,) = app.get("/api/schedule").json()["tasks"]
    return task


def _messages(app) -> list[dict]:
    return app.get("/api/chat/history").json()["messages"]


def _note(folder, name: str) -> dict:
    return call("write_file", path=str(folder / name), content="A quiet day.\n")


def _tried(app, folder, *rounds) -> dict:
    """The task asked for in the chat and tried first, the run answering `rounds`; the task as it then stands."""
    made = call("schedule_create", title="Note of the day", kind="task", request="Write a short note of the day into the notes folder",
                when="every evening", rule={"repeat": "daily", "time": "20:00"},
                scope={"area": "commands", "site": str(folder), "act": "write a note of the day"})
    app.model.script(made, say("It starts now."), *(rounds if app.lean else ()))
    sent = threading.Thread(target=app.post, args=("/api/chat", {"text": SAID, "chat": "main", "attachments": []}), daemon=True)
    sent.start()
    if app.lean:
        card = until(lambda: app.get("/api/schedule/card").json()["card"], 30, 0.05, "the question")
        asked = until(lambda: [m["ask"] for m in _messages(app) if m.get("ask")], 30, 0.05, "the question in the chat")[0]
        assert asked["once"] == i18n.t("schedulechat.once", "en") and asked["tier"] == "card"
        assert app.post("/api/confirm", {"id": card["id"], "choice": "once"}, own_page=True).json()["yes"]
    sent.join(60)
    if not app.lean:
        # Its runs would only prepare the act: made at once, and its row offers the run.
        (row,) = next(m["schedule"] for m in _messages(app) if m.get("schedule"))
        assert row["state"] == "made" and row["once"]
        app.model.script(*rounds)
        app.post("/api/schedule", {"action": "once", "id": row["id"]}, own_page=True)
    return until(lambda: (t := _task(app))["runs"] and not t["running"] and t, 60, 0.05, "the run they watch")


def _later(app, *rounds) -> dict:
    before = len(_task(app)["runs"])
    app.model.script(*rounds)
    app.post("/api/schedule", {"action": "run", "id": _task(app)["id"]})
    return until(lambda: len((t := _task(app))["runs"]) > before and not t["running"] and t, 60, 0.05, "the later run")


def _card(app) -> dict:
    return next(m["schedule"][0] for m in reversed(_messages(app)) if m.get("schedule"))


def test_the_run_they_watch_lists_what_it_did_and_a_press_turns_the_task_on_for_that_alone(app, folder):
    looks = call("use_computer", command="Get-Date" if sys.platform == "win32" else "date")
    task = _tried(app, folder, looks, _note(folder, "2026-12-23.md"), say("Saved the note."))
    assert (folder / "2026-12-23.md").is_file() and task["runs"][0]["state"] == "done"
    ran = app.model.asked()[-2]["body"]
    tools = {tool["function"]["name"] for tool in ran["tools"]}
    assert {"write_file", "use_computer", "read_page"} <= tools and not tools & {schedule_tool.PROPOSE, "schedule_create", "memory"}
    assert "They are here and watch" in ran["messages"][-1]["content"] or "They are here and watch" in str(ran["messages"])
    card = _card(app)
    assert card["tried"] and card["did"] == [{"text": f"Create files in {folder}", "asks": False}]
    # It is on by no one's word but the press, which stands for this card alone.
    assert task["tried"]["areas"] == ["commands"] and "watched" not in (task["scope"] or {}) and task["active"] is not app.lean
    assert app.post("/api/schedule/offer", {"id": task["id"], "yes": True, "seal": "0" * 16}, own_page=True).status_code == 400
    assert app.post("/api/schedule/offer", {"id": task["id"], "yes": True, "seal": card["seal"]}, own_page=True).json()["active"]
    task = _task(app)
    assert task["active"] and not task["offer"] and not task["tried"] and [act["place"] for act in task["scope"]["watched"]] == [str(folder)]

    task = _later(app, _note(folder, "2026-12-24.md"), _note(folder.parent / "other", "2026-12-24.md"), say("Saved the note."))
    assert (folder / "2026-12-24.md").is_file() and not (folder.parent / "other" / "2026-12-24.md").exists()
    ran = app.model.asked()[-3]["body"]
    tools = {tool["function"]["name"] for tool in ran["tools"]}
    assert {"write_file", schedule_tool.PROPOSE} <= tools and not tools & {"act", "use_program", "find_tools"}
    assert f"Create files in {folder}" in str(ran["messages"]).replace("\\\\", "\\")
    said = _messages(app)
    assert next(m["proposals"] for m in reversed(said) if m.get("proposals")) == [f"Create files in {folder.parent / 'other'}"]
    assert said[-1]["text"].startswith("“Note of the day” did what you set it up to do: Create files in")


@pytest.mark.parametrize("cut", ["failed", "stopped"])
def test_a_run_that_did_not_finish_turns_nothing_on_and_leaves_its_card(app, folder, cut, monkeypatch):
    if not app.lean:
        pytest.skip("the question is the lean set's here")
    if cut == "failed":
        monkeypatch.setattr(loop, "UNREACHED_S", 0.0)
        task = _tried(app, folder, _note(folder, "a.md"), fail(500))
        said = _messages(app)[-1]["text"]
        assert said.startswith(i18n.t("panels.schedule.lines.trialFailed", "en", title="Note of the day"))
    else:
        gate = threading.Event()

        def stop() -> None:
            until(lambda: len(app.model.asked()) == 4, 60, 0.05, "the run's second call")
            # The chat shows the run as a reply on its way is, and what stops it.
            assert app.get("/api/chat/history").json()["trying"]["turn"] == _task(app)["id"]
            app.post("/api/chat/stop", {"turn": _task(app)["id"]})
            gate.set()
        threading.Thread(target=stop, daemon=True).start()
        task = _tried(app, folder, _note(folder, "a.md"), held(gate, say("Saved.")))
        said = _messages(app)[-1]["text"]
    assert f"Create files in {folder}" in said
    card = _card(app)
    # Not tried again by itself, though nothing says so but its card.
    assert not task["retry"] and task["offer"] and not task["tried"] and not card["tried"] and card["once"] and "did" not in card


async def test_a_change_of_its_words_takes_back_what_the_run_showed_and_the_app_closing_drops_the_run(tmp_path, monkeypatch):
    from layers.chat.test_a_run_that_acted import board
    made = board(tmp_path)
    task = made.make({"title": "Notes", "kind": "task", "request": "Write a note", "rule": {"repeat": "daily", "time": "20:00"},
                      "scope": {"area": "browser", "site": "notes.example", "act": "write"}}, "chat", life.clock(), ["on notes.example"])
    did = {"area": "commands", "does": "create", "place": "/notes", "act": "a.md", "to": []}
    task.update(active=False, offer=True, tried={"watched": [did], "areas": []})
    seal = made._seal(task)
    # The time alone may change: the run still shows what it does, and the card drawn anew lists it.
    changed = made.change(task["id"], "update", {"rule": {"repeat": "daily", "time": "21:00"}}, life.clock())
    assert changed["tried"] and changed["offer"] and made._seal(changed) != seal
    assert made._noted(changed, "offer", life.clock())["scope"] == {"watched": [{"text": "Create files in /notes", "asks": False}]}
    # Where no more tasks may be on, it stays an offer with what the run showed.
    with monkeypatch.context() as full, pytest.raises(ValueError, match="schedule_too_many"):
        full.setattr(sd, "ACTIVE_MAX", 0)
        made.answer_offer(task["id"], True, life.clock())
    assert task["offer"] and task["tried"] and not task["active"] and "watched" not in task["scope"]
    changed = made.change(task["id"], "update", {"request": "Write two notes"}, life.clock())
    assert "tried" not in changed and changed["offer"] and not changed["active"]
    with pytest.raises(ValueError, match="schedule_gone"):
        made.answer_offer(task["id"], True, life.clock(), seal)
    # An offer is run by its card alone, and one asked for before the app closed is not run without them.
    with pytest.raises(ValueError, match="schedule_gone"):
        made.run_now(task["id"])
    for under_way in (False, True):
        made.try_now(task["id"])
        if under_way:
            task["running"] = made._taken(task, life.clock())[0]
            assert task["running"]["trial"]
            made._save()
        second = board(tmp_path)
        ((lost, run),) = second.recover(life.clock())
        assert second._due(life.clock()) is None
        # It says so, once, with the card the task waits on.
        await second._lost(lost, run)
        (line,) = second.ws._main.history
        assert line["text"].startswith("“Notes” didn't finish this time.") and line["schedule"][0]["once"]
        assert second.recover(life.clock()) == [] and not lost.get("running")


NOTES = {"title": "Notes", "kind": "task", "request": "Write a note", "rule": {"repeat": "daily", "time": "20:00"},
         "scope": {"area": "browser", "site": "notes.example", "act": "write"}}
DID = {"area": "commands", "does": "create", "place": "/notes", "act": "a.md", "to": []}


@pytest.mark.parametrize("acted", [True, False])
async def test_a_watched_run_the_app_closed_on_says_that_it_may_have_acted(tmp_path, acted):
    from layers.chat.test_a_run_that_acted import board
    made = board(tmp_path)
    task = made.make(NOTES, "chat", life.clock(), ["on notes.example"])
    made.try_now(task["id"])
    task["running"], made.running = made._taken(task, life.clock())[0], task["id"]
    if acted:
        made.did()
    made._save()
    again = board(tmp_path)
    ((lost, run),) = again.recover(life.clock())
    await again._lost(lost, run)
    (line,) = again.ws._main.history
    assert line["text"].startswith(i18n.t(f"panels.schedule.lines.{'trialActed' if acted else 'trialFailed'}", "en", title="Notes"))
    assert ("may already have done something" in line["text"]) is acted


def test_a_task_given_to_another_agent_is_not_turned_on_by_the_card_of_the_run_before(tmp_path, monkeypatch):
    from layers.chat.test_a_run_that_acted import board
    made = board(tmp_path)
    task = made.make(NOTES, "chat", life.clock(), ["on notes.example"])
    task.pop("scope")
    task.update(acts=[], active=False, offer=True, tried={"watched": [DID], "areas": [], "on": False})
    seal = made._seal(task)
    agent = {"id": "a1", "name": "Kim", "reads_only": True}
    made.ws.helpers_folder = lambda: tmp_path
    monkeypatch.setattr(schedule.kepthelpers, "named", lambda folder, name: agent)
    monkeypatch.setattr(schedule.kepthelpers, "by_id", lambda folder, ident: agent)
    changed = made.change(task["id"], "update", {"agent": "Kim"}, life.clock())
    assert changed["agent"] == "a1" and "tried" not in changed
    with pytest.raises(ValueError, match="schedule_gone"):
        made.answer_offer(task["id"], True, life.clock(), seal)
    assert not changed["acts"] and "scope" not in changed


@pytest.mark.parametrize("on", [True, False])
def test_the_card_of_a_paused_task_turns_it_on_only_where_it_said_so(tmp_path, on):
    from layers.chat.test_a_run_that_acted import board
    made = board(tmp_path)
    task = made.make({**NOTES, "scope": None}, "chat", life.clock())
    task["active"] = on
    made.deeds = [DID]
    (card,) = made._tried(task, life.clock())["schedule"]
    assert card["active"] is on
    # It was on as it ran and they paused it since: what it may do is kept, and it stays paused.
    task["active"] = False
    answered = made.answer_offer(task["id"], True, life.clock(), card["seal"])
    assert answered["active"] is not on and answered["scope"] == {"watched": [DID], "areas": []} and answered["acts"] == ["browser"]


@pytest.mark.parametrize("stopped", [True, False])
async def test_a_run_that_said_nothing_is_called_complete_only_where_nobody_stopped_it(tmp_path, stopped):
    from layers.chat.test_a_run_that_acted import board

    async def reply(parts):
        made.stopped = stopped
        made.deeds.append({"area": "commands", "does": "create", "place": "/notes", "act": "a.md", "to": []})
        return []
    made = board(tmp_path, reply)
    made.ws.chat_changed = lambda: None
    task = made.make({"title": "Notes", "kind": "task", "request": "Write a note", "rule": {"repeat": "daily", "time": "20:00"},
                      "scope": {"area": "browser", "site": "notes.example", "act": "write"}}, "chat", life.clock(), ["on notes.example"])
    made.try_now(task["id"])
    await made.run(task, life.clock())
    lines = [message["text"] for message in made.ws._main.history]
    assert lines[0] == i18n.t(f"panels.schedule.lines.{'trialFailed' if stopped else 'tried'}", "en", title="Notes")
    # What it did stands on its card, or in a line where it turns nothing on.
    assert [("Create files in /notes" in line) for line in lines[1:]] == [True] * stopped
    assert bool(task.get("tried")) is not stopped


async def test_a_run_they_asked_for_and_then_paused_does_not_come_back_as_one_they_watch(tmp_path):
    from layers.chat.test_a_run_that_acted import board
    made = board(tmp_path)
    task = made.make({"title": "Notes", "kind": "task", "request": "Write a note", "rule": {"repeat": "daily", "time": "20:00"},
                      "scope": {"area": "browser", "site": "notes.example", "act": "write"}}, "chat", life.clock(), ["on notes.example"])
    made.try_now(task["id"])
    made.change(task["id"], "pause", {}, life.clock())
    made.change(task["id"], "resume", {}, life.clock())
    run, *_rest = made._taken(task, task["next"])
    assert run["by"] == "time" and "trial" not in run


async def test_a_task_that_comes_once_is_not_tried_first(tmp_path):
    from layers.chat.test_a_run_that_acted import board
    made = board(tmp_path)
    task = made.make({"title": "Tonight", "kind": "task", "request": "Post it", "rule": {"repeat": "once", "in": 60}}, "settings", life.clock())
    with pytest.raises(ValueError, match="schedule_gone"):
        made.try_now(task["id"])


def test_a_restore_turns_no_watched_task_on_and_starts_no_run(tmp_path):
    kept = {"id": "t1", "title": "Notes", "kind": "task", "request": "Write", "rule": {"repeat": "daily", "time": "20:00"},
            "acts": ["browser"], "scope": {"watched": [{"area": "commands", "does": "create", "place": "/a", "act": "", "to": []}]},
            "active": True, "offer": False, "now": "trial"}
    place = tmp_path / "desktop"
    place.mkdir()
    (place / sd.FILE).write_text(json.dumps({"tasks": [kept]}), encoding="utf-8")
    sd.restored(tmp_path, {"t1": [["browser"], {"watched": []}]})
    (task,) = sd.Store(tmp_path).tasks
    assert task["offer"] and not task["active"] and "now" not in task


def test_a_run_they_watch_tells_no_reviewer_that_nobody_is_there(tmp_path, monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(guards, "now", lambda workspace=None: guards.LEAN)
    place = tmp_path / "runtime" / "desktop"
    place.mkdir(parents=True)
    noticed = {}

    async def ask(system: str, messages: list) -> str:
        noticed[key] = json.loads(messages[-1]["content"]).get("noticed") or []
        return json.dumps({"does": "x", "costly": "", "asked": True, "decision": "go", "reason": "stand-in"})
    for key in ("trial", "watched"):
        (place / "chat-doing.json").write_text(json.dumps({"set": "lean", "run": {"scope": "s", "words": "w", key: True}}), encoding="utf-8")
        with guards.serving(SimpleNamespace(home=tmp_path)):
            asyncio.run(review.decide("tools", ["Post it"], {"kind": "tool", "where": "chat", "target": ["send"], "text": "{}",
                                                             "watched": key == "watched"}, ask=ask, attended=True, tally=review.Tally()))
    assert not any("nobody is present" in line for line in noticed["trial"])
    assert any("nobody is present" in line for line in noticed["watched"]) and guards.FACTS["watched"] in noticed["watched"]


def test_a_later_run_has_the_tools_the_watched_one_read_with():
    sent = {"area": "tools", "does": "tool", "place": "chat", "act": "send", "to": []}
    run = {"watched": Board._means({"watched": [sent], "areas": schedule_tool.areas_used(["read_page", "look", "use_tool"])})}
    assert schedule_tool.areas_used(["read_page", "find_tools"]) == [] and "look" in schedule_tool._allowed(run)
    assert "use_computer" not in schedule_tool._allowed(run) and run["watched"]["tools"] == ["mcp__chat__send"]


def test_the_board_holds_a_run_to_nothing_while_they_watch(tmp_path):
    from layers.chat.test_a_run_that_acted import board
    made: Board = board(tmp_path)
    made.running, made.bounds = "t1", [{"area": "browser", "does": "press", "place": "a.example", "act": "Send", "to": []}]
    assert made.limit() == made.bounds
    made.bounds = None
    assert made.limit() is None


@pytest.mark.parametrize("window", [131_072, 8192])
@pytest.mark.parametrize(("run", "which", "calls"), [
    ({"trial": True}, guards.FULL, {"chat__send", "chat__history", "mail__send"}),
    ({"scope": "post in chat", "area": "tools", "acts": ["browser"]}, guards.LEAN, {"chat__send", "chat__history", "mail__send"}),
    ({"watched": {"tools": ["mcp__chat__send"]}}, guards.FULL, {"chat__send"}),
    ({"watched": {"commands": True, "tools": []}}, guards.LEAN, set()),
    ({"scope": "post in chat", "area": "tools", "acts": ["browser"]}, guards.FULL, set()), ({}, guards.LEAN, set())])
def test_a_run_is_offered_the_connectors_it_may_act_through(monkeypatch, run, which, calls, window):
    from types import SimpleNamespace

    from mibo.engine import catalog, mcp_offer
    from mibo.model import context
    from mibo.model.turns import current_turn

    def server(name: str, *tools: str) -> dict:
        return {"name": name, "about": "", "tools": len(tools), "tool_names": list(tools), "shown": [
            {"tool": tool, "title": tool, "description": "A tool.", "parameters": {"type": "object", "properties": {}}} for tool in tools]}
    offer = {"names": ["chat", "mail"], "servers": [server("chat", "send", "history"), server("mail", "send")]}
    monkeypatch.setattr(mcp_offer, "offer_source", lambda: offer)
    monkeypatch.setattr(guards, "now", lambda workspace=None: which)
    token = current_turn.set(SimpleNamespace(run={"id": "t1", "kind": "task", "acts": [], "scope": "", "area": "", **run}))
    try:
        names = {tool["function"]["name"] for tool in catalog.offered(context.budget(window)).tools}
        refused = {name for name in ("chat__send", "chat__history", "mail__send") if schedule_tool.refused(
            f"mcp__{name}" if f"mcp__{name}" in schedule_tool.called() else mcp_offer.USE)}
    finally:
        current_turn.reset(token)
    # Under its own name, or behind the loader that reaches them all.
    reached = {name for name in ("chat__send", "chat__history", "mail__send") if f"mcp__{name}" in names or mcp_offer.USE in names}
    assert reached == calls and refused == {"chat__send", "chat__history", "mail__send"} - calls
