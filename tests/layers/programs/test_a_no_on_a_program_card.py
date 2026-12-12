"""A no on a card in another program holds for that task alone, as a no on a command's card does: the same task in
the same program is not started again that turn, every other task and every command goes on with its own cards, and
what the model is told says that the declined step was not done, not that nothing was."""
from __future__ import annotations

import asyncio
import sys
from types import SimpleNamespace

import pytest

if sys.platform != "win32":
    pytest.skip("the app works in other programs on Windows only", allow_module_level=True)

from mibo import loop
from mibo.desk import operate
from mibo.desk import tool as desk_tool


class Lookups(SimpleNamespace):
    unfinished = 0

    def doing(self, *args) -> None:
        pass

    def away(self) -> float:
        return 0.0


def test_a_no_on_a_program_card_holds_that_task_alone(monkeypatch, tmp_path):
    started: list[str] = []

    async def run(ask_model, remote, task, program, **kwargs):
        started.append(task)
        return {"status": "declined", "result": "", "steps": ["typed 你好 into the box"], "said": [], "calls": 1}

    monkeypatch.setattr(operate, "run", run)
    agent = SimpleNamespace(roam=None, llm_dm_model="stand-in", memory_file=str(tmp_path / "memory.json"),
                            _endpoint_for=lambda model: ("http://127.0.0.1:9/v1", None), _shows_pictures=lambda: False)
    lookups = Lookups(conversation="main", trace=[], pictures=[], away_s=0.0, away_since=None)

    def use(task: str) -> str:
        return asyncio.run(desk_tool.use(agent, {"task": task, "program": "微信/WeChat"}, lookups))

    told = use("给妈妈发 你好")  # copy: voice
    assert "not done" in told and "nothing was done" not in told
    again = use("给妈妈发 你好")  # copy: voice
    other = use("给小王发 晚上见")  # copy: voice
    assert started == ["给妈妈发 你好", "给小王发 晚上见"]  # copy: voice
    assert again.startswith("(not started: they already said no")
    assert other.startswith("Task in")
    # A command after the no is not held: the shell has its own cards.
    assert not getattr(lookups, "shell_held", "")


# A step's card, and the question before starting what came from the web (desk/panel.py `_unread_start`), which ends
# the task before any step.
@pytest.mark.parametrize("steps, result", [
    ([f"[declined] {operate.UNANSWERED} for send (发送); nothing was done"], ""),
    ([], f"[declined] WeChat starts what came from the web and {operate.UNANSWERED}; nothing was started")])
def test_a_program_card_nobody_answered_holds_the_rest_of_the_turn(monkeypatch, tmp_path, steps, result):
    async def run(ask_model, remote, task, program, **kwargs):
        return {"status": "declined", "result": result, "said": [], "calls": 1, "steps": steps}

    monkeypatch.setattr(operate, "run", run)
    agent = SimpleNamespace(roam=None, llm_dm_model="stand-in", memory_file=str(tmp_path / "memory.json"),
                            _endpoint_for=lambda model: ("http://127.0.0.1:9/v1", None), _shows_pictures=lambda: False)
    lookups = Lookups(conversation="main", trace=[], pictures=[], away_s=0.0, away_since=None)
    told = asyncio.run(desk_tool.use(agent, {"task": "给妈妈发 你好", "program": "微信/WeChat"}, lookups))  # copy: voice
    assert "nobody answered" in told and "said no" not in told
    # Nothing more is started in a program or changed by a command while nobody is there.
    assert lookups.desk_held and lookups.shell_held
    assert lookups.trace[-1]["status"] == "unanswered"


def test_a_long_task_reaches_the_program_whole_and_one_past_the_limit_is_sent_back(monkeypatch, tmp_path):
    started: list[str] = []

    async def run(ask_model, remote, task, program, **kwargs):
        started.append(task)
        return {"status": "done", "result": "typed", "steps": ["typed it"], "said": [], "calls": 1}

    monkeypatch.setattr(operate, "run", run)
    agent = SimpleNamespace(roam=None, llm_dm_model="stand-in", memory_file=str(tmp_path / "memory.json"),
                            _endpoint_for=lambda model: ("http://127.0.0.1:9/v1", None), _shows_pictures=lambda: False)
    lookups = Lookups(conversation="main", trace=[], pictures=[], away_s=0.0, away_since=None)
    long = "type this into Notepad: " + "word " * 180 + "and save it as notes.txt"
    asyncio.run(desk_tool.use(agent, {"task": long, "program": "Notepad"}, lookups))
    assert started == [" ".join(long.split())] and started[0].endswith("save it as notes.txt")
    told = asyncio.run(desk_tool.use(agent, {"task": "x" * (desk_tool.TASK_MAX + 1), "program": "Notepad"}, lookups))
    assert told == f"Error: invalid arguments: task is {desk_tool.TASK_MAX + 1} characters, at most {desk_tool.TASK_MAX}"
    assert len(started) == 1
    lines = "type these two lines:\n  first  line\nsecond line"
    asyncio.run(desk_tool.use(agent, {"task": lines, "program": "Notepad"}, lookups))
    assert started[-1] == "type these two lines:\nfirst line\nsecond line"


def test_the_models_own_time_in_a_task_is_the_turns_and_only_the_apps_steps_are_time_away(monkeypatch, tmp_path):
    async def run(ask_model, remote, task, program, **kwargs):
        await ask_model("system", [{"role": "user", "content": "what next"}])
        await asyncio.sleep(0.2)
        return {"status": "done", "result": "typed", "steps": [], "said": [], "calls": 1}

    async def slow_model(*args, **kwargs):
        await asyncio.sleep(0.6)
        return "{}"

    monkeypatch.setattr(operate, "run", run)
    agent = SimpleNamespace(roam=None, llm_dm_model="stand-in", memory_file=str(tmp_path / "memory.json"),
                            _call_llm=slow_model, _endpoint_for=lambda model: ("http://127.0.0.1:9/v1", None),
                            _shows_pictures=lambda: False)
    lookups = loop.ChatLookups(None, "main")
    told = asyncio.run(desk_tool.use(agent, {"task": "type hello", "program": "Notepad"}, lookups))
    assert told.startswith("Task in Notepad: done")
    # The 0.6 s the model took is not in it; the step after it is.
    assert 0.15 <= lookups.away() < 0.5 and lookups.away_since is None
