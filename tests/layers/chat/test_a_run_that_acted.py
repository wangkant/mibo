"""A scheduled run that did something is not run again: each gate marks the run just before a step that changes
something goes ahead (acting.did), on disk with the pending due time, so a run that then fails, or that the app closes
on, is told as failed once and not retried. A step that only reads, or one that was refused, marks nothing. A run that
fails says why, and one past its time ends with the chat let go."""
from __future__ import annotations

import asyncio
import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
from harness.folders import granted
from harness.model import call, fail, held, say
from harness.wait import until

from mibo.connectors import mcp_hub, mcp_tools
from mibo.connectors.mcp_client import ToolResult
from mibo.engine import loop
from mibo.engine import schedule as sd
from mibo.panels import schedule
from mibo.panels.schedule import Board
from mibo.safety import acting

WINDOWS = pytest.mark.skipif(sys.platform != "win32", reason="the app works in other programs on Windows only")
LOG = {"title": "Log", "kind": "task", "request": "Append today's row to log.txt",
       "rule": {"repeat": "daily", "time": "08:00"}}


@pytest.fixture
def folder(app, tmp_path):
    place = tmp_path / "work"
    place.mkdir()
    (place / "old.txt").write_text("one\ntwo\n", encoding="utf-8")
    return granted(app, place)


@pytest.fixture
def ran(app, monkeypatch):
    """Runs a task that may work with files, its model saying `rounds`; the task once a run of it is recorded.
    A service that fails is not waited for."""
    monkeypatch.setattr(loop, "UNREACHED_S", 0.0)

    def run(*rounds) -> dict:
        (task,) = app.post("/api/schedule", {"action": "create", "fields": LOG}).json()["tasks"]
        app.workspace.schedule.store.tasks[0]["acts"] = ["commands"]
        app.model.script(*rounds)
        app.post("/api/schedule", {"action": "run", "id": task["id"]})
        return until(lambda: (r := app.get("/api/schedule").json()["tasks"][0])["runs"] and r, 30, 0.05, "the run")
    return run


def _write(folder, name: str) -> dict:
    return call("write_file", path=name, content="8 December\n", folder=str(folder))


def _said(app) -> list[str]:
    return [m["text"] for m in app.get("/api/chat/history").json()["messages"]]


def test_a_run_that_wrote_a_file_and_then_failed_is_not_run_again(app, folder, ran):
    task = ran(_write(folder, "log.txt"), fail(500))
    assert (folder / "log.txt").is_file()
    assert [run["state"] for run in task["runs"]] == ["failed"] and not task["retry"]
    (line,) = _said(app)
    assert "may already have done something" in line and "The model didn't respond." in line
    # Its undo stands under that line.
    ((step,),) = [m["trace"] for m in app.workspace.main_chat.history]
    assert app.post("/api/shell/undo", {"turn": step["what"]}, own_page=True).json()["left"] == []
    assert not (folder / "log.txt").exists()


def test_a_run_whose_step_was_refused_or_only_read_is_tried_once_more(app, folder, ran):
    # Written over without a read first: refused, so nothing was done.
    task = ran(call("read_file", path="old.txt", limit=1, folder=str(folder)), _write(folder, "old.txt"), fail(500))
    assert (folder / "old.txt").read_text(encoding="utf-8") == "one\ntwo\n"
    assert [run["state"] for run in task["runs"]] == ["retry"] and task["retry"] and _said(app) == []


def test_a_run_the_app_closed_on_after_it_acted_is_told_and_not_run_again(app, folder):
    (task,) = app.post("/api/schedule", {"action": "create", "fields": LOG}).json()["tasks"]
    app.workspace.schedule.store.tasks[0]["acts"] = ["commands"]
    gate_open = threading.Event()
    app.model.script(_write(folder, "log.txt"), held(gate_open, say("Done.")))
    app.post("/api/schedule", {"action": "run", "id": task["id"]})
    until(lambda: (folder / "log.txt").is_file() and len(app.model.asked()) == 2, 30, 0.05, "the file")
    # What the next start would read, the app closed here.
    restarted = Board(app.workspace)
    ((lost, run),) = restarted.recover(sd.life.clock())
    assert lost["running"]["acted"] and not lost.get("retry") and run["state"] == "failed"
    gate_open.set()
    until(lambda: _said(app) == ["Done."], 30, 0.05, "the reply")


@pytest.mark.parametrize("acts", [True, False])
@pytest.mark.parametrize("action", ["pause", "delete"])
def test_a_run_whose_task_they_end_meanwhile_says_what_it_did_and_holds_up_no_other(app, folder, monkeypatch, action, acts):
    monkeypatch.setattr(loop, "UNREACHED_S", 0.0)
    (task,) = app.post("/api/schedule", {"action": "create", "fields": LOG}).json()["tasks"]
    board, gate_open = app.workspace.schedule, threading.Event()
    board.store.tasks[0]["acts"] = ["commands"]
    step = _write(folder, "log.txt") if acts else call("list_files", path=str(folder))
    app.model.script(step, held(gate_open, fail(500)))
    app.post("/api/schedule", {"action": "run", "id": task["id"]})
    until(lambda: len(app.model.asked()) == 2, 30, 0.05, "the second call")
    app.post("/api/schedule", {"action": action, "id": task["id"]}, own_page=True)
    gate_open.set()
    until(lambda: board.work is None, 5, 0.02, "the run over")
    lines = _said(app)
    assert (folder / "log.txt").is_file() is acts and len(lines) == acts
    assert all("“Log” didn't finish. It may already have done something" in line for line in lines)
    left = app.get("/api/schedule").json()["tasks"]
    assert [(one["active"], one["retry"], [run["state"] for run in one["runs"]]) for one in left] == [
        (False, "", ["failed"])] * (action == "pause")
    # The next one is taken up at once.
    app.model.script(say("Low at six."))
    app.post("/api/schedule", {"action": "create", "fields": {**LOG, "title": "Tide"}})
    app.post("/api/schedule", {"action": "run", "id": app.get("/api/schedule").json()["tasks"][-1]["id"]})
    until(lambda: _said(app)[-1:] == ["Low at six."], 10, 0.02, "the next run")


def test_a_check_they_delete_in_its_first_run_leaves_nothing_of_it_and_holds_up_no_other(app, folder):
    fields = {"title": "Rows", "kind": "watch", "request": "Tell me when old.txt has three lines", "condition": "old.txt has three lines",
              "rule": {"repeat": "every", "minutes": 30}}
    board, gate_open = app.workspace.schedule, threading.Event()
    app.model.script(call("read_file", path="old.txt", folder=str(folder)), held(gate_open, say("Two lines.")))
    # A check's first run comes at once.
    (task,) = app.post("/api/schedule", {"action": "create", "fields": fields}).json()["tasks"]
    app.post("/api/schedule", {"action": "run", "id": task["id"]})
    until(lambda: len(app.model.asked()) == 2, 30, 0.05, "the second call")
    assert app.workspace.main_chat.work is not None
    app.post("/api/schedule", {"action": "delete", "id": task["id"]}, own_page=True)
    gate_open.set()
    until(lambda: board.work is None and app.workspace.main_chat.work is None, 10, 0.02, "the run over")
    assert _said(app) == [] and app.get("/api/schedule").json()["tasks"] == []
    app.model.script(say("Low at six."))
    app.post("/api/schedule", {"action": "create", "fields": {**LOG, "title": "Tide"}})
    app.post("/api/schedule", {"action": "run", "id": app.get("/api/schedule").json()["tasks"][-1]["id"]})
    until(lambda: _said(app) == ["Low at six."], 10, 0.02, "the next run")


def board(runtime, reply=None) -> Board:
    """A scheduler whose character answers with `reply(text)`."""
    main = SimpleNamespace(conversation="main", history=[], masked=str)
    main.append = main.history.extend

    async def asked(conversation, parts, run):
        return await reply(parts)
    made = Board(SimpleNamespace(home=runtime.parent, _runtime=lambda: runtime, config=lambda: {"UI_LANG": "en"},
                                 _chat_lock=asyncio.Lock(), _main=main, _save_chat=lambda chat: None, closed=False,
                                 chat_entries=lambda items: [{"role": "assistant", "text": i["text"]} for i in items],
                                 character=SimpleNamespace(reply=asked)))
    made.app = SimpleNamespace(state=SimpleNamespace())
    made.ws.schedule = made
    return made


async def test_the_next_start_says_once_that_a_run_which_acted_was_cut_off_by_the_app_closing(tmp_path):
    first = board(tmp_path)
    task = first.make(LOG, "settings", sd.life.clock())
    task["running"] = {"at": 1.0, "due": 1.0, "late": False, "missed": 0, "by": "time", "tries": 0}
    first.running = task["id"]
    acting.did(first.ws)
    second = board(tmp_path)
    looping = asyncio.create_task(second.loop())
    try:
        while not second.ws._main.history:
            await asyncio.sleep(0.01)
    finally:
        looping.cancel()
        await asyncio.gather(looping, return_exceptions=True)
    (line,) = second.ws._main.history
    assert "may already have done something" in line["text"] and "Mibo was closed during the run." in line["text"]
    (kept,) = json.loads((tmp_path / "desktop" / sd.FILE).read_text(encoding="utf-8"))["tasks"]
    assert "running" not in kept and not kept.get("retry") and [run["state"] for run in kept["runs"]] == ["failed"]


async def test_a_run_past_its_time_ends_says_so_and_waits_on_the_person_do_not_count(tmp_path, monkeypatch):
    monkeypatch.setattr(schedule, "RUN_S", 0.2)
    ended = []

    async def reply(parts):
        try:
            await asyncio.sleep(30)
        finally:
            ended.append(True)
    made = board(tmp_path, reply)
    task = made.make(LOG, "settings", sd.life.clock())
    task["retry"] = {"at": 0.0, "due": 1.0, "tries": 1}
    await made.run(task, sd.life.clock())
    (line,) = made.ws._main.history
    assert ended and "didn't finish after two tries" in line["text"] and "limit and stopped" in line["text"]
    assert not made.ws._chat_lock.locked()

    # A question waited on for longer than a run may take leaves the run its time.
    async def answered(parts):
        await asyncio.sleep(0.5)
        return [{"type": "text", "text": "Written."}]
    made.ws.character = SimpleNamespace(reply=lambda conversation, parts, run: answered(parts),
                                        away=lambda conversation: 60.0)
    task["now"] = True
    await made.run(task, sd.life.clock())
    assert made.ws._main.history[-1]["text"] == "Written."


@pytest.mark.parametrize(("acted", "said"), [(True, "may already have done something"),
                                             (False, "didn't finish after two tries")])
async def test_a_second_try_that_failed_says_whether_it_may_have_acted(tmp_path, acted, said):
    async def reply(parts):
        if acted:
            acting.did(made.ws)
        return [{"type": "text", "text": "The model did not reply.", "reason": "excuse"}]
    made = board(tmp_path, reply)
    task = made.make(LOG, "settings", sd.life.clock())
    task["retry"] = {"at": 0.0, "due": 1.0, "tries": 1}
    await made.run(task, sd.life.clock())
    (line,) = made.ws._main.history
    assert said in line["text"] and "The model didn't respond." in line["text"]
    assert [run["state"] for run in task["runs"]] == ["failed"] and not task.get("retry")


@pytest.mark.parametrize(("own", "named"), [({}, True), ({"fault": True}, False)])
async def test_a_run_that_failed_in_the_app_itself_is_not_laid_on_the_model(tmp_path, own, named):
    async def reply(parts):
        return [{"type": "text", "text": "The model did not reply.", "reason": "excuse", **own}]
    made = board(tmp_path, reply)
    task = made.make(LOG, "settings", sd.life.clock())
    task["retry"] = {"at": 0.0, "due": 1.0, "tries": 1}
    await made.run(task, sd.life.clock())
    (line,) = made.ws._main.history
    assert "didn't finish after two tries" in line["text"]
    assert ("The model didn't respond." in line["text"]) is named


@pytest.mark.parametrize(("failure", "said"), [
    ({"kind": "no_balance", "said": ""}, "Your balance or free quota at the provider has run out."),
    ({"kind": "down", "said": "Server Overloaded"}, "The model didn't respond. The provider said: Server Overloaded"),
])
async def test_a_run_that_failed_twice_says_what_the_provider_said(tmp_path, failure, said):
    async def reply(parts):
        return [{"type": "text", "text": "The model did not reply.", "reason": "excuse", "failure": {**failure, "until": 0}}]
    made = board(tmp_path, reply)
    task = made.make(LOG, "settings", sd.life.clock())
    task["retry"] = {"at": 0.0, "due": 1.0, "tries": 1}
    await made.run(task, sd.life.clock())
    (line,) = made.ws._main.history
    assert line["text"].endswith(said)


async def test_the_app_closing_on_a_run_lets_the_chat_go_only_once_its_reply_has_ended(tmp_path):
    order, under_way = [], asyncio.Event()

    async def reply(parts):
        under_way.set()
        try:
            await asyncio.sleep(30)
        finally:
            # What a step under way still has to put away.
            await asyncio.sleep(0.01)
            order.append(made.ws._chat_lock.locked())
    made = board(tmp_path, reply)
    task = made.make(LOG, "settings", sd.life.clock())
    made.run_now(task["id"])
    looping = asyncio.create_task(made.loop())
    await under_way.wait()
    looping.cancel()
    await asyncio.gather(looping, return_exceptions=True)
    # Pending still: the next start runs it, as it had done nothing.
    assert order == [True] and not made.ws._chat_lock.locked() and task["running"] and made.work is None


# ---------------------------------------------------------------- what each gate marks

class Marks:
    """The scheduler as a gate sees it, a run under way; `count` is how often a step was said to go ahead."""
    running, count = "t1", 0

    def did(self) -> None:
        self.count += 1


async def test_a_connectors_write_marks_the_run_and_its_read_does_not(tmp_path):
    marks = Marks()
    hub = mcp_hub.Hub(SimpleNamespace(home=tmp_path, schedule=marks))
    runner = mcp_hub.Runner("notes", {"url": "https://notes.example/mcp"})
    schema = {"type": "object", "properties": {}}
    runner.tools = mcp_tools.clean_tools([
        {"name": "list_notes", "description": "", "inputSchema": schema, "annotations": {"readOnlyHint": True}},
        {"name": "add_note", "description": "", "inputSchema": schema}])
    seen = []

    async def answers(name, arguments, *limits, **more):
        seen.append((name, marks.count))
        return ToolResult("ok")
    runner.conn = SimpleNamespace(call_tool=answers, closed=asyncio.Event())
    for tool in runner.tools:
        assert (await hub._run(runner, tool, {}, "review", "c1"))["status"] == "done"
    # Marked before the call is made.
    assert seen == [("list_notes", 0), ("add_note", 1)]


@WINDOWS
async def test_a_step_in_a_program_marks_the_run_and_a_look_or_a_scroll_does_not(tmp_path, monkeypatch):
    from mibo.desk import panel as desk

    marks, done = Marks(), []
    monkeypatch.setattr(desk, "serve", lambda hands, op, payload: done.append(marks.count) or {"status": "ok"})
    one = SimpleNamespace(hands=object(), conversation="c1", turn_on=lambda conversation: True, pictured=None,
                          workspace=SimpleNamespace(schedule=marks), worker=ThreadPoolExecutor(1), _went=lambda: None)
    one._on = lambda fn, *args: desk.Desk._on(one, fn, *args)
    try:
        for op, payload in (("look", {}), ("act", {"action": {"do": "scroll"}}),
                            ("batch", {"actions": [{"do": "wait"}, {"do": "press", "name": "Send"}]}),
                            ("see_act", {"action": {"do": "click"}})):
            await desk.Desk.op(one, op, payload)
    finally:
        one.worker.shutdown()
    assert done == [0, 0, 1, 2]


@WINDOWS
@pytest.mark.parametrize(("result", "marked"), [({"status": "done", "line": "[done] opened"}, 1), ({"status": "unfound"}, 0)])
@pytest.mark.parametrize("way", ["use", "open"])
async def test_a_shortcut_that_opened_what_is_no_program_marks_the_run(tmp_path, result, marked, way):
    from mibo.desk import panel as desk

    marks = Marks()
    window = SimpleNamespace(pill=SimpleNamespace(chat=""))
    made = desk.Desk(SimpleNamespace(state=SimpleNamespace(window=window)), SimpleNamespace(
        home=tmp_path, schedule=marks, config=lambda: {"UI_LANG": "en"}, room_of=lambda conversation: None))
    made.turn_on = lambda conversation: True
    made._begin = lambda *args: dict(result)
    made._after = lambda *args: None
    made._open_place = lambda payload: dict(result)
    try:
        if way == "use":
            assert (await made.begin("back up", "Backup", "c1", "en"))["status"] == result["status"]
        else:
            assert (await made.place("place_open", {"conversation": "c1"}))["status"] == result["status"]
    finally:
        made.worker.shutdown()
    assert marks.count == marked
