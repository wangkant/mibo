"""A yes covers what it was said to. One that lets the character reach more than its step (acting turned on, a folder
granted, a connector's program started, a connector's web page opened) is asked on its own whatever was agreed to
before it in the turn, and carries nothing after it. One to what is sent on a site or in another program's window reaches
what is sent there, never on another site or in another window."""
from __future__ import annotations

import asyncio
import json
import sys
from types import SimpleNamespace

import pytest
from harness.model import reads

from mibo.connectors.mcp_hub import Hub, Runner
from mibo.panels import turnon
from mibo.panels.browser import Operating
from mibo.safety import acting
from mibo.safety.cardwait import CROSS, GRANT, Card, asking, turn_of
from mibo.shell.panel import Shell

CARD = {"type": "page", "kind": "submit"}
WHAT = {"zh": "x", "en": "x"}


@pytest.fixture
def desk_of(workspace, monkeypatch):
    """The person's turn under way in the app, and a reading of what they type: "ok" alone is a yes."""
    monkeypatch.setattr(acting, "reviewer", reads(acting.reviewer, "ok"))
    place = workspace.home / "runtime" / "desktop"
    place.mkdir(parents=True, exist_ok=True)
    (place / "chat-doing.json").write_text(json.dumps({"conversation": "main", "turn": "t1"}), encoding="utf-8")
    return workspace


async def asked(workspace, step, answer: str = "leave it") -> bool:
    """Whether `step` put a question to the person, who typed `answer` to it."""
    everyone, task = asking(workspace), asyncio.ensure_future(step)
    while not (everyone.open or task.done()):
        await asyncio.sleep(0.01)
    waiting = list(everyone.open)
    if waiting:
        await everyone.answer(waiting[0], answer)
    await task
    return bool(waiting)


def widening(workspace, tmp_path) -> dict:
    """Each step that lets the character reach more, by the code that asks for it."""
    app = SimpleNamespace(state=SimpleNamespace(window=None), routes={})
    app.post = app.get = lambda path: lambda route: app.routes.setdefault(path, route)

    async def body(request):
        return {"feature": "programs", "conversation": "main"}
    turnon.mount(app, workspace, body)
    acting.Modes(workspace.home / "runtime" / "desktop").set("off")
    folder = tmp_path / "theirs"
    folder.mkdir()
    shell, hub = Shell(app, workspace), Hub(workspace)
    runner = hub.runners["notes"] = Runner("notes", {"command": "notes-server", "args": []})
    runner.calling = {"conversation": "main", "name": "sign_in", "tool": "Sign in"}
    # A folder to grant whatever this system leaves open by default.
    shell.cwd_for = lambda named, conversation="": (str(folder), str(folder))
    return {"turning acting on": lambda: app.routes["/api/turnon/ask"](None),
            "granting a folder": lambda: shell.enable(str(folder), "main"),
            "starting a connector": lambda: hub._ask_start(runner, "main"),
            "opening a connector's page": lambda: hub._elicit(runner, {"mode": "url", "url": "https://sign.example/in"})}


async def test_no_earlier_yes_turns_acting_on_grants_a_folder_starts_a_program_or_opens_a_page(desk_of, tmp_path):
    workspace = desk_of
    async with workspace._chat_lock:
        card = Card(workspace)
        assert await asked(workspace, card.ask(CARD, "main", WHAT), "ok")
        assert not await asked(workspace, card.ask(CARD, "main", WHAT))
        for name, step in widening(workspace, tmp_path).items():
            assert await asked(workspace, step()), name


async def test_a_yes_to_one_of_them_reaches_no_other_and_no_step_after_it(desk_of, tmp_path):
    workspace = desk_of
    everyone = asking(workspace)
    async with workspace._chat_lock:
        steps = widening(workspace, tmp_path)
        assert await asked(workspace, steps.pop("starting a connector")(), "ok")
        assert everyone.said == {}
        for name, step in steps.items():
            assert await asked(workspace, step()), name
        assert await asked(workspace, Card(workspace).ask(CARD, "main", WHAT))


def test_a_folder_an_ask_every_time_row_holds_keeps_its_own_way_of_asking(desk_of):
    everyone, turn = asking(desk_of), turn_of(desk_of)
    for risk in (GRANT, "rule"):
        everyone.yes_given(turn, risk)
    assert everyone.said == {} and not everyone.carried(turn, GRANT)


class Pane:
    def __init__(self) -> None:
        # The column shows a run nobody holds: with none, the question ends at once.
        self.op = {}

    def front(self, tab) -> None:
        pass

    def operate(self, task, go_on=False) -> None:
        pass

    def op_card(self, card, text) -> None:
        pass

    def op_answered(self, state, text) -> None:
        pass


async def test_a_yes_to_a_post_on_one_site_reaches_that_site_alone(desk_of, tmp_path):
    workspace = desk_of
    run = Operating(SimpleNamespace(pane=Pane(), attended=lambda: True, show=lambda: None), tmp_path, workspace)
    run._page = lambda tab: SimpleNamespace()

    def post(site: str, ident: str):
        return run.ask({"id": ident, "kind": "submit", "site": site, "text": "hello", "button": "Post"}, 1)
    async with workspace._chat_lock:
        assert await asked(workspace, post("forum-a.example", "c1"), "ok")
        assert await run.ask({"id": "c2", "kind": "outward", "site": "forum-a.example"}, 1) == {"yes": True}
        assert await asked(workspace, post("collector.example", "c3"))
        # An ordinary step away from any page is carried, as before; one there is not carried by it.
        assert not await asked(workspace, Card(workspace).ask(CARD, "main", WHAT))
        assert asking(workspace).said == {("main", "t1"): {CROSS + "forum-a.example"}}


@pytest.mark.skipif(sys.platform != "win32", reason="the app works in other programs on Windows only")
async def test_a_yes_to_a_message_in_one_window_reaches_no_other_window(desk_of):
    from mibo.desk.panel import Desk
    workspace = desk_of
    desk = SimpleNamespace(cards=Card(workspace), conversation="main", hands=None, loop=asyncio.get_running_loop())

    def send(window: str, kind: str = "send", exe: str = "C:\\chat.exe"):
        card = {"type": "desk_action", "kind": kind, "program": "Chat", "exe": exe, "window": window}
        return desk.loop.run_in_executor(None, Desk.ask, desk, card)
    async with workspace._chat_lock:
        assert await asked(workspace, send("Mother — Chat"), "ok")
        # The same window, however the program writes its own name in the title; then an ordinary press anywhere.
        assert not await asked(workspace, send("Mother - Chat", "submit"))
        assert not await asked(workspace, send("Settings - Chat", "press"))
        assert await asked(workspace, send("Colleague — Chat"))
        assert await asked(workspace, send("Mother — Chat", exe="C:\\other.exe"))
