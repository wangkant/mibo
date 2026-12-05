"""A step of a command, a file tool or a program is said on the page in the interface's language (Settings ›
Language, UI_LANG) and told to the model in the character's (AGENT_LANG): the waiting row and the step kept with the
reply carry the app's words in the interface's language where the app has them (Chinese and English), none in
another, whose page says the step in its own words; the model's record of the step stays in its own language. The
page is reached through a stand-in for httpx.request, a task in a program through one for its loop (desk/operate.py)."""
from __future__ import annotations

import json
import sys
from types import SimpleNamespace

import httpx
import pytest

from mibo import dm, loop, paths, places, settingsfile, surface
from mibo.desk import operate
from mibo.desk import tool as desk_tool
from mibo.shell import tool as shell_tool

READ = {"zh": "读取「a.txt」", "en": "Read “a.txt”"}
WROTE = {"zh": "写入「a.txt」", "en": "Wrote “a.txt”"}
TYPED = {"zh": "在「文本编辑器」中输入「hi」", "en": "Typed “hi” into “Text editor”"}


def _page(monkeypatch, answers: dict) -> None:
    """The app's page: each path answers its JSON."""
    desktop = paths.runtime_dir() / "desktop"
    desktop.mkdir(parents=True, exist_ok=True)
    (desktop / "welcome.json").write_text(json.dumps({"url": "http://127.0.0.1:9/#token=t"}), encoding="utf-8")
    monkeypatch.setattr(httpx, "request", lambda method, url, **kwargs: httpx.Response(
        200, json=answers[httpx.URL(url).path], request=httpx.Request(method, url)))


def _lookups(monkeypatch) -> tuple[loop.ChatLookups, list]:
    """The turn's lookups and the words its waiting row was given."""
    lookups, rows = loop.ChatLookups(None, "c"), []
    monkeypatch.setattr(lookups, "doing", lambda tool, what="", **progress: rows.append(what))
    return lookups, rows


@pytest.mark.parametrize(("ui", "row", "shown"), [("zh", "正在读取「a.txt」", READ["zh"]),
                                                  ("en", "Reading “a.txt”", READ["en"]),
                                                  ("de", "", ""), ("zh-TW", "", "")])
async def test_a_file_step_is_said_in_the_interface_language_and_told_to_the_model_in_the_character_one(
        monkeypatch, tmp_path, ui, row, shown):
    settingsfile.write(paths.ROOT, {"UI_LANG": ui})
    _page(monkeypatch, {"/api/shell/file": {"status": "done", "out": "hi", "cwd": str(tmp_path), "said": READ}})
    lookups, rows = _lookups(monkeypatch)
    await shell_tool.use_file(SimpleNamespace(), "read_file", {"path": "a.txt", "folder": str(tmp_path)}, lookups)
    step = lookups.trace[-1]
    assert (rows, step["what"]) == ([row], shown)
    # The model reads the step as it did before, in the character's language (conftest: AGENT_LANG=en).
    assert step.get("told", step["what"]) == READ["en"]
    assert "shell " + READ["en"] in dm._done_so_far(lookups)


async def test_a_command_is_told_to_the_model_in_the_character_language_whatever_the_page_says(monkeypatch, tmp_path):
    settingsfile.write(paths.ROOT, {"UI_LANG": "zh"})
    plain = {"zh": {"ing": "正在写入「a.txt」", "ed": WROTE["zh"]}, "en": {"ing": "Writing “a.txt”", "ed": WROTE["en"]}}
    _page(monkeypatch, {"/api/shell/read": plain,
                        "/api/shell/do": {"status": "done", "code": 0, "out": "", "cwd": str(tmp_path), "said": WROTE}})
    lookups, rows = _lookups(monkeypatch)
    said = await shell_tool.use(SimpleNamespace(), {"command": "Set-Content a.txt hi"}, lookups)
    step = lookups.trace[-1]
    assert (rows, step["what"], step["told"]) == (["正在写入「a.txt」"], WROTE["zh"], WROTE["en"])
    assert f"What it did, as the app read it: {WROTE['en']}" in said


@pytest.mark.skipif(sys.platform != "win32", reason="the app works in other programs on Windows only")
@pytest.mark.parametrize(("ui", "what", "out"), [("zh", "当前窗口：type hi", TYPED["zh"]),
                                                 ("en", "the window in front: type hi", TYPED["en"]),
                                                 ("de", ": type hi", TYPED["en"])])
async def test_a_task_in_a_program_is_said_in_the_interface_language_and_told_to_the_model_in_the_character_one(
        monkeypatch, ui, what, out):
    settingsfile.write(paths.ROOT, {"UI_LANG": ui})

    async def run(ask_model, remote, task, program, **kwargs):
        return {"status": "done", "result": "", "steps": ["typed hi"], "said": [TYPED], "calls": 1, "why": {},
                "program": ""}
    monkeypatch.setattr(operate, "run", run)
    monkeypatch.setattr(desk_tool, "_eyes", lambda agent, model: ("", ""))
    lookups, rows = _lookups(monkeypatch)
    said = await desk_tool.use(SimpleNamespace(llm_dm_model="scripted"), {"task": "type hi"}, lookups)
    step = lookups.trace[-1]
    # No program named: the window in front, which a page in German leaves to its own words (activity.js); the
    # lines of what was done in English there, as a command's.
    assert (rows, step["what"], step["out"]) == ([what], what, out)
    assert step.get("told", step["what"]) == "the window in front: type hi"
    assert "desk the window in front: type hi" in dm._done_so_far(lookups)
    assert said.startswith("Task in the window in front: done")


@pytest.mark.parametrize(("ui", "what"), [("zh", "Notepad：查看窗口"), ("en", "Notepad: look"), ("de", "Notepad")])
async def test_a_look_at_a_window_is_said_in_the_interface_language_and_told_to_the_model_in_the_character_one(
        monkeypatch, ui, what):
    settingsfile.write(paths.ROOT, {"UI_LANG": ui})
    _page(monkeypatch, {"/api/programs/op": {"status": "ok", "state": "[state] todo.txt - Notepad [/state]",
                                             "snapshot": 1}})
    lookups, rows = _lookups(monkeypatch)
    place = places.Place("p1", "window", "todo.txt - Notepad", 77, "Notepad")
    await surface._look_window(SimpleNamespace(_page_room=lambda: 3000), paths.ROOT, place, {}, lookups)
    step = lookups.trace[-1]
    assert (rows, step["what"], step.get("told", step["what"])) == ([what], what, "Notepad: look")
    assert "desk Notepad: look" in dm._done_so_far(lookups)
