"""A call sent to the app's page that got no answer (browsed._ask): one that acts is told its outcome is unknown,
never "not done", and is not sent again; one that only reads may be made again; one the page never took keeps its
"not there" line. Sent or not is decided by httpx's exception type: the page is reached through a stand-in for
httpx.request, and once through a real socket that takes a request and never answers."""
from __future__ import annotations

import json
import socket
import sys
from types import SimpleNamespace

import httpx
import pytest

from mibo.desk import tool as desk_tool
from mibo.engine import appmap, loop, mcp_offer, places, schedule_tool, search, surface, turnon
from mibo.shell import tool as shell_tool
from mibo.store import paths
from mibo.web import browsed

ACTED = browsed.SENT_NO_ANSWER
READ = browsed.READ_NO_ANSWER


def _welcome(url: str) -> None:
    desktop = paths.runtime_dir() / "desktop"
    desktop.mkdir(parents=True, exist_ok=True)
    (desktop / "welcome.json").write_text(json.dumps({"url": f"{url}/#token=t"}), encoding="utf-8")


class Page:
    """The page as httpx.request reaches it: each (path, op) answers from its list in turn, a dict as the page's
    JSON, a number as that status with no JSON, a string as a 200 with that body, and an exception class raised as the transport raises it; a request
    with nothing left is refused, as by a page that is not there. `sent` keeps each (path, op) asked."""

    def __init__(self, monkeypatch, answers: dict) -> None:
        self.answers = {key: list(said) for key, said in answers.items()}
        self.sent: list[tuple] = []
        _welcome("http://127.0.0.1:9")
        monkeypatch.setattr(httpx, "request", self.request)

    def request(self, method, url, *, json=None, **kwargs):
        path = httpx.URL(url).path
        key = (path, (json or {}).get("op")) if (path, (json or {}).get("op")) in self.answers else path
        self.sent.append(key)
        asked = httpx.Request(method, url)
        said = self.answers.get(key) or [httpx.ConnectError]
        answer = said.pop(0) if len(said) > 1 else said[0]
        if isinstance(answer, type):
            raise answer("stand-in", request=asked)
        if isinstance(answer, int):
            return httpx.Response(answer, request=asked)
        if isinstance(answer, str):
            return httpx.Response(200, text=answer, request=asked)
        return httpx.Response(200, json=answer, request=asked)


def _lookups() -> loop.ChatLookups:
    return loop.ChatLookups(None, "c")


def test_a_request_the_page_took_and_never_answered_is_told_apart_from_one_it_never_took(tmp_path):
    # A socket that takes the connection and the request and never answers, and a port nothing listens on.
    silent = socket.socket()
    silent.bind(("127.0.0.1", 0))
    silent.listen(1)
    closed = socket.socket()
    closed.bind(("127.0.0.1", 0))
    gone = closed.getsockname()[1]
    closed.close()
    try:
        _welcome(f"http://127.0.0.1:{silent.getsockname()[1]}")
        assert browsed._ask(paths.ROOT, "POST", "/api/shell/do", 0.5, json={}) == {"status": browsed.NO_ANSWER}
        _welcome(f"http://127.0.0.1:{gone}")
        assert browsed._ask(paths.ROOT, "POST", "/api/shell/do", 0.5, json={}) == {}
    finally:
        silent.close()


@pytest.mark.parametrize("error", [httpx.ReadTimeout, httpx.ReadError, httpx.RemoteProtocolError, httpx.WriteTimeout])
def test_each_fault_after_the_request_left_is_no_answer(monkeypatch, error):
    Page(monkeypatch, {"/api/settings": [error]})
    assert browsed._ask(paths.ROOT, "POST", "/api/settings") == {"status": browsed.NO_ANSWER}


@pytest.mark.parametrize("error", [httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout])
def test_each_fault_before_the_request_left_is_a_page_that_is_not_there(monkeypatch, error):
    Page(monkeypatch, {"/api/settings": [error]})
    assert browsed._ask(paths.ROOT, "POST", "/api/settings") == {}


@pytest.mark.parametrize(("status", "said"), [(500, {"status": browsed.NO_ANSWER}), (503, {"status": browsed.NO_ANSWER}),
                                              (403, {}), (404, {}), (422, {})])
def test_a_route_that_failed_is_of_unknown_outcome_and_a_request_turned_down_was_not_done(monkeypatch, status, said):
    Page(monkeypatch, {"/api/settings": [status]})
    assert browsed._ask(paths.ROOT, "POST", "/api/settings") == said


def test_an_answer_of_200_that_is_no_json_is_of_unknown_outcome(monkeypatch):
    Page(monkeypatch, {"/api/settings": ["<html>half an answer"]})
    assert browsed._ask(paths.ROOT, "POST", "/api/settings") == {"status": browsed.NO_ANSWER}


async def test_an_mcp_call_whose_server_never_answered_is_of_unknown_outcome_and_one_it_refused_was_not_done(
        monkeypatch):
    Page(monkeypatch, {"/api/mcp/call": [{"status": "failed", "error": "timeout"},
                                         {"status": "failed", "error": "closed"},
                                         {"status": "failed", "error": "http"}]})
    monkeypatch.setattr(mcp_offer, "offer_source", lambda: {"names": ["notes"]})
    said = [await mcp_offer._call(SimpleNamespace(), "notes", "add_note", {"text": "hi"}, _lookups())
            for _ in range(3)]
    assert all("its outcome is unknown" in line and "not done" not in line for line in said[:2]), said
    assert said[2] == mcp_offer._STATUS["failed"].format(tool="add_note", error="http")


async def test_a_command_with_no_answer_is_of_unknown_outcome_and_one_never_sent_is_not_done(monkeypatch):
    page = Page(monkeypatch, {"/api/shell/do": [httpx.ReadTimeout]})
    said = await shell_tool.use(SimpleNamespace(), {"command": "New-Item notes.txt"}, _lookups())
    assert said.endswith("Outcome: " + ACTED) and "Not done" not in said
    # Sent once: the app does not send it again.
    assert page.sent.count("/api/shell/do") == 1
    Page(monkeypatch, {})
    said = await shell_tool.use(SimpleNamespace(), {"command": "New-Item notes.txt"}, _lookups())
    assert said.endswith("Outcome: Not done: the app's page is not there.")


async def test_a_file_write_with_no_answer_is_of_unknown_outcome_and_a_read_may_be_made_again(monkeypatch, tmp_path):
    Page(monkeypatch, {"/api/shell/file": [httpx.ReadTimeout]})
    wrote = await shell_tool.use_file(SimpleNamespace(), "write_file",
                                      {"path": "a.txt", "content": "hi", "folder": str(tmp_path)}, _lookups())
    read = await shell_tool.use_file(SimpleNamespace(), "read_file", {"path": "a.txt", "folder": str(tmp_path)},
                                     _lookups())
    assert (wrote, read) == (f"write_file: {ACTED}", f"read_file: {READ}")


async def test_an_mcp_call_with_no_answer_is_of_unknown_outcome_and_a_search_may_be_made_again(monkeypatch):
    Page(monkeypatch, {"/api/mcp/call": [httpx.ReadTimeout], "/api/mcp/find": [httpx.ReadTimeout]})
    # One server of theirs, so a search goes to the page.
    monkeypatch.setattr(mcp_offer, "offer_source", lambda: {"names": ["notes"]})
    lookups = _lookups()
    assert await mcp_offer._call(SimpleNamespace(), "notes", "add_note", {"text": "hi"}, lookups) == ACTED
    assert await mcp_offer._find({"query": "notes"}, lookups) == READ


async def test_a_settings_change_and_a_task_with_no_answer_are_of_unknown_outcome(monkeypatch):
    Page(monkeypatch, {"/api/settings": [httpx.ReadTimeout], "/api/schedule/tool": [httpx.ReadTimeout]})
    agent, lookups = SimpleNamespace(), _lookups()
    assert await appmap.use(agent, {"do": "change", "item": "voice/voice-on", "value": "on"}, lookups) == ACTED
    assert await appmap.use(agent, {"do": "list", "item": "voice"}, lookups) == READ
    made = json.dumps({"title": "Water", "kind": "remind", "request": "drink water", "when": "every day at 9"})
    assert await schedule_tool.use(agent, {"name": "schedule_create", "arguments": made}, lookups) == ACTED
    assert await schedule_tool.use(agent, {"name": "schedule_list", "arguments": "{}"}, lookups) == READ


@pytest.mark.skipif(sys.platform != "win32", reason="a task in another program runs on Windows alone (system/win32.py)")
async def test_a_task_in_a_program_with_no_answer_is_of_unknown_outcome(monkeypatch):
    Page(monkeypatch, {("/api/programs/op", "begin"): [httpx.ReadTimeout]})
    agent = SimpleNamespace(llm_dm_model="scripted", shows_pictures=lambda: False, models=SimpleNamespace(
        endpoint_for=lambda model: ("http://127.0.0.1:9/v1", ""), runtime=None))
    said = await desk_tool.use(agent, {"task": "type hello", "program": "Notepad"}, _lookups())
    assert said.startswith(f"Task in Notepad: {ACTED}")


async def test_act_keeps_the_lines_of_the_steps_done_before_the_steps_that_got_no_answer(monkeypatch):
    async def front(home, conversation, ident):
        return places.Place("p1", "page", "Board", "tab-1")

    async def reader(system, messages, model, **kwargs):
        return json.dumps({"answer": "3 replies", "found": "yes"})
    monkeypatch.setattr(surface, "_place_of", front)
    page = Page(monkeypatch, {("/api/browser/op", "place_act"): [
        {"status": "ok", "lines": ["click [3] Mine: the list shows 3 replies"], "url": "https://board.test/mine"},
        {"status": "ok", "lines": [], "texts": [{"text": "3 replies", "goes_on": False}]},
        httpx.ReadTimeout]})
    monkeypatch.setattr(search, "page_room", lambda agent: 3000)
    agent = SimpleNamespace(models=SimpleNamespace(ask=reader), llm_dm_model="scripted")
    said = await surface.act(agent, {"steps": [{"do": "click", "ref": 3, "what": "open mine"},
                                               {"do": "read", "what": "count", "question": "how many replies?"},
                                               {"do": "click", "ref": 7, "what": "send"}]}, _lookups())
    first, *rest = said.split("\n")
    assert first == ACTED and "click [3] Mine: the list shows 3 replies" in rest and "Not done" not in said
    assert page.sent.count(("/api/browser/op", "place_act")) == 3


async def test_no_answer_is_never_a_refusal_never_resets_the_count_and_never_a_yes(monkeypatch):
    refused = {"status": "not_passed", "reason": "not what they asked for"}
    Page(monkeypatch, {"/api/shell/do": [refused, refused, httpx.ReadTimeout, refused]})
    lookups = _lookups()
    for n in range(4):
        await shell_tool.use(SimpleNamespace(), {"command": f"Get-ChildItem folder{n}"}, lookups)
        if n == 2:
            # Two refusals, then no answer: no third refusal, and nothing held.
            assert not lookups.refused() and not getattr(lookups, "shell_held", "")
    # The refusal after it is the third in a row.
    assert lookups.refused()
    # The question to turn an area on that got no answer is not a yes: the call that needed it does not go on.
    Page(monkeypatch, {"/api/turnon/ask": [httpx.ReadTimeout]})
    assert await turnon.use(SimpleNamespace(), "programs", "", _lookups()) != ""
