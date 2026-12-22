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
from unittest.mock import AsyncMock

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
from mibo.web import gate, opoutside
from mibo.web.operate import Hands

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
    assert "may already have performed actions" in line and "The model did not respond." in line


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


def board(runtime, reply=None) -> Board:
    """A scheduler whose character answers with `reply(text)`."""
    main = SimpleNamespace(conversation="main", history=[])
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
    assert "may already have performed actions" in line["text"] and "Mibo was closed during the run." in line["text"]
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
    assert ended and "did not finish after two tries" in line["text"] and "time limit" in line["text"]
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


@pytest.mark.parametrize(("acted", "said"), [(True, "may already have performed actions"),
                                             (False, "did not finish after two tries")])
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
    assert said in line["text"] and "The model did not respond." in line["text"]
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
    assert "did not finish after two tries" in line["text"]
    assert ("The model did not respond." in line["text"]) is named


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
                          workspace=SimpleNamespace(schedule=marks), worker=ThreadPoolExecutor(1))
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
    made = desk.Desk(SimpleNamespace(state=SimpleNamespace()), SimpleNamespace(
        home=tmp_path, schedule=marks, config=lambda: {"UI_LANG": "en"}))
    made.turn_on = lambda conversation: True
    made._begin = lambda *args: dict(result)
    made._open_place = lambda payload: dict(result)
    try:
        if way == "use":
            assert (await made.begin("back up", "Backup", "c1", "en"))["status"] == result["status"]
        else:
            assert (await made.place("place_open", {"conversation": "c1"}))["status"] == result["status"]
    finally:
        made.worker.shutdown()
    assert marks.count == marked


@pytest.mark.parametrize(("yes", "marked"), [(True, 1), (False, 0)])
async def test_a_press_that_sends_marks_the_run_only_when_it_is_let_through(tmp_path, monkeypatch, yes, marked):
    monkeypatch.setattr(opoutside, "PRESS_TAIL_S", 0)
    marks, pressed = [], []
    page = SimpleNamespace(_evaluate=AsyncMock(return_value="https://example.com/post"), near={},
                           secret_unfilled=AsyncMock(return_value=None), screenshot=AsyncMock(return_value=""),
                           visible_text=AsyncMock(return_value=""), frame_url=lambda ident: "",
                           alive=AsyncMock(return_value=True), last={7: ("button", "Send")},
                           facts=AsyncMock(return_value={}))
    hands = Hands(SimpleNamespace(cdp=AsyncMock()), ask=AsyncMock(return_value={"yes": yes}),
                  allowed=gate.Allowed(tmp_path), attended=lambda: True, page=page, acted=lambda: marks.append(1))

    async def press() -> str:
        pressed.append(len(marks))
        return "[ok] clicked"
    done = await hands._outside("submit", "it submits its form (POST)", 7, "Send", {}, "https://example.com/post", "",
                                press)
    assert done["status"] == ("ok" if yes else "declined") and len(marks) == marked and pressed == [1] * marked


def _page_hands(tmp_path, marks: list, yes: bool, **page) -> Hands:
    """Hands on a stand-in page whose questions are all answered `yes`; each act joins what the tab was told by then."""
    tab = SimpleNamespace(cdp=AsyncMock())
    made = Hands(tab, ask=AsyncMock(return_value={"yes": yes}), allowed=gate.Allowed(tmp_path), attended=lambda: True,
                 page=SimpleNamespace(_evaluate=AsyncMock(return_value="https://example.com/post"), near={}, last={},
                                      screenshot=AsyncMock(return_value=""), wait=AsyncMock(return_value="[ok] waited"),
                                      facts=AsyncMock(return_value={}), cdp=AsyncMock(), **page),
                 acted=lambda: marks.append(tab.cdp.await_count))
    made.sites.add("example.com")
    return made


@pytest.mark.parametrize("guard_set", ["full", "lean"], indirect=True)
@pytest.mark.parametrize(("yes", "marked"), [(True, 1), (False, 0)])
async def test_a_request_a_press_sent_marks_the_run_only_when_it_is_let_go(tmp_path, guard_set, yes, marked):
    marks: list = []
    hands = _page_hands(tmp_path, marks, yes)
    press = {"watch": True, "button": "Pay", "field": "", "out": False, "text": "", "sites": {"example.com"}}
    hands._holding = [({"requestId": "r1", "resourceType": "XHR", "request": {
        "url": "https://example.com/api/pay", "method": "POST", "postData": "amount=20", "hasPostData": True}}, [press])]
    await hands.act({"do": "wait"})
    went = [c.args[0] for c in hands.tab.cdp.await_args_list]
    assert went.count("Fetch.continueRequest") == marked and len(marks) == marked
    # Marked before the request goes.
    assert not marked or went.index("Fetch.continueRequest") == marks[0]


@pytest.mark.parametrize(("yes", "marked"), [(True, 1), (False, 0)])
async def test_a_file_given_to_a_page_marks_the_run(tmp_path, yes, marked):
    paper, marks = tmp_path / "report.pdf", []
    paper.write_bytes(b"%PDF-1.4 stand-in")
    hands = _page_hands(tmp_path, marks, yes)
    hands._seen, hands._changed = AsyncMock(return_value={}), AsyncMock(return_value="")
    hands._file = {"backendNodeId": 9, "mode": "selectSingle"}
    done = await hands._upload({"do": "click", "id": 9, "file": str(paper)})
    assert done["status"] == ("ok" if yes else "declined") and len(marks) == marked


@pytest.mark.parametrize(("kind", "yes", "marked"), [("confirm", True, 1), ("confirm", False, 0), ("beforeunload", True, 0)])
async def test_a_step_done_again_on_a_yes_to_the_pages_own_question_marks_the_run(tmp_path, kind, yes, marked):
    marks, again = [], []
    hands = _page_hands(tmp_path, marks, yes)

    async def act(action) -> dict:
        again.append(len(marks))
        return {"status": "ok", "line": "[ok] clicked"}
    hands._act = act
    hands._asked = {"type": kind, "words": "Delete the post?", "kind": "dialog"}
    await hands._answered({"do": "click", "id": 7}, {"status": "ok", "line": "[ok] clicked"})
    # Marked before the step is done again; leaving a page does nothing.
    assert again == ([marked] if yes else []) and len(marks) == marked
