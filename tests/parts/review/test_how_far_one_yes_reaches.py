"""A yes covers what it was said to. One that lets the character reach more than its step (acting turned on, a folder
granted, a connector's program started, a connector's web page opened) is asked on its own whatever was agreed to
before it in the turn, and carries nothing after it. One to an act on a site, in another program's window or through a
connector reaches the ordinary acts there, never on another site, in another window or through another connector. A yes that names its place reaches that risk in that
place alone, and a step the reviewer doubted is theirs to answer once it is called again."""
from __future__ import annotations

import asyncio
import json
import sys
from types import SimpleNamespace

import pytest
from harness.model import reads

from mibo import guards
from mibo.connectors.mcp_hub import Hub, Runner
from mibo.panels import turnon
from mibo.safety import acting
from mibo.safety.cardwait import GRANT, PLAIN_ALONE, Asking, Card, asking, turn_of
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
    return {"turning acting on": lambda: app.routes["/api/turnon/ask"](None),
            "granting a folder": lambda: shell.ask(shell.folder_card([str(folder)], False), "main", alone=True),
            "starting a connector": lambda: hub._ask_start(runner, "main"),
            "opening a connector's page": lambda: hub._elicit(runner, {"mode": "url", "url": "https://sign.example/in"})}


async def test_no_earlier_yes_turns_acting_on_grants_a_folder_starts_a_program_or_opens_a_page(desk_of, tmp_path):
    workspace = desk_of
    async with workspace._chat_lock:
        card = Card(workspace)
        assert await asked(workspace, card.ask(CARD, "main", WHAT, place="site:shop.example"), "ok")
        assert not await asked(workspace, card.ask(CARD, "main", WHAT, place="site:shop.example"))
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


@pytest.mark.parametrize("guard_set", guards.SETS, indirect=True)
def test_a_yes_that_names_its_place_reaches_that_risk_there_and_nothing_else(guard_set):
    everyone, turn = Asking(), ("main", "t1")
    everyone.yes_given(turn, "act", "site:forum.example")
    everyone.yes_given(turn, "recycle")
    assert everyone.carried(turn, "act", "site:forum.example") and everyone.carried(turn, "recycle")
    for risk, place in (("act", "site:shop.example"), ("act", "run:forum.example"), ("recycle", "site:forum.example"),
                        ("open", "site:forum.example"), *((alone, "site:forum.example") for alone in guards.alone())):
        assert not everyone.carried(turn, risk, place), (risk, place)
    # Nor does one that names none reach any ordinary step, nor a costly one its own kind in the same place.
    bare = Asking()
    for risk in ("act", *guards.alone(), *PLAIN_ALONE):
        bare.yes_given(turn, risk)
        bare.yes_given(turn, risk, "site:shop.example")
        assert not bare.carried(turn, "act", "site:forum.example") and not bare.carried(turn, "act")
        assert risk == "act" or not bare.carried(turn, risk, "site:shop.example"), risk


async def test_a_question_that_names_its_place_is_carried_there_alone(desk_of):
    workspace = desk_of
    async with workspace._chat_lock:
        card = Card(workspace)
        assert await asked(workspace, card.ask(CARD, "main", WHAT, place="window:chat.exe|Mother"), "ok")
        assert not await asked(workspace, card.ask(CARD, "main", WHAT, place="window:chat.exe|Mother"))
        assert await asked(workspace, card.ask(CARD, "main", WHAT, place="window:chat.exe|Colleague"))
        assert asking(workspace).said == {("main", "t1"): {("act", "window:chat.exe|Mother"): set()}}


def test_a_step_is_doubted_the_first_time_and_known_the_next_in_its_turn_alone():
    everyone = Asking()
    assert not everyone.doubted(("main", "t1"), "move a.txt")
    assert everyone.doubted(("main", "t1"), "move a.txt")
    assert not everyone.doubted(("main", "t1"), "move b.txt") and not everyone.doubted(("main", "t2"), "move a.txt")
    # With no turn to remember it in, the step is asked rather than sent back for ever.
    assert everyone.doubted(("main", ""), "move a.txt")


async def test_a_yes_to_a_call_reaches_that_connectors_ordinary_calls_alone(desk_of):
    workspace = desk_of
    hub = Hub(workspace)

    def call(server: str, risk: str = "act"):
        return hub.ask({"type": "mcp_tool", "server": server, "tool": "add_note"}, "main", risk)
    async with workspace._chat_lock:
        assert await asked(workspace, call("notes"), "ok") and not await asked(workspace, call("notes"))
        assert await asked(workspace, call("calendar")) and await asked(workspace, call("notes", "order"))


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
        # The same window, however the program writes its own name in the title, a press there too; no other window's.
        assert not await asked(workspace, send("Mother - Chat", "submit"))
        assert not await asked(workspace, send("Mother - Chat", "press"))
        assert await asked(workspace, send("Settings - Chat", "press"))
        assert await asked(workspace, send("Colleague — Chat"))
        assert await asked(workspace, send("Mother — Chat", exe="C:\\other.exe"))
