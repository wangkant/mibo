"""A step of a command, a file tool or a program is said on the page in the interface's language (Settings ›
Language, UI_LANG), any of the ten, and told to the model in English: the waiting row and the step kept with the
reply carry the app's words in the interface's language, and the model's record of the step is English. A program
step also carries its programs and its task as fields, which the page words itself (activity.js). The page is
reached through a stand-in for httpx.request, a task in a program through one for its loop (desk/operate.py)."""
from __future__ import annotations

import json
import sys
from types import SimpleNamespace

import httpx
import pytest

from mibo.desk import operate
from mibo.desk import tool as desk_tool
from mibo.engine import dm, loop, places, search, surface
from mibo.shell import tool as shell_tool
from mibo.shell.words import file_doing
from mibo.store import paths, settingsfile
from mibo.text import i18n
from mibo.text.chatlangs import CODES

# What the app said of a step, per language, as the panels give it (desk/panel.py worded, shell/panel.py).
READ = {code: f"read a.txt ({code})" for code in CODES}
WROTE = {code: f"wrote a.txt ({code})" for code in CODES}
TYPED = {code: f"typed hi ({code})" for code in CODES}
LANGS = ("zh", "en", "de", "ja", "zh-TW")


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


@pytest.mark.parametrize("ui", CODES)
def test_the_step_language_is_the_interface_language_whichever_of_the_ten(ui):
    settingsfile.write(paths.ROOT, {"UI_LANG": ui})
    assert i18n.step_lang(paths.ROOT) == ui


@pytest.mark.parametrize("ui", LANGS)
async def test_a_file_step_is_said_in_the_interface_language_and_told_to_the_model_in_english(monkeypatch, tmp_path,
                                                                                              ui):
    settingsfile.write(paths.ROOT, {"UI_LANG": ui})
    _page(monkeypatch, {"/api/shell/file": {"status": "done", "out": "hi", "cwd": str(tmp_path), "said": READ}})
    lookups, rows = _lookups(monkeypatch)
    args = {"path": "a.txt", "folder": str(tmp_path)}
    await shell_tool.use_file(SimpleNamespace(), "read_file", args, lookups)
    step = lookups.trace[-1]
    assert (rows, step["what"]) == ([file_doing("read", args, ui)], READ[ui])
    assert step.get("told", step["what"]) == READ["en"]
    assert "shell " + READ["en"] in dm._done_so_far(lookups)


@pytest.mark.parametrize("ui", ("zh", "de"))
async def test_a_command_is_told_to_the_model_in_english_whatever_the_page_says(monkeypatch, tmp_path, ui):
    settingsfile.write(paths.ROOT, {"UI_LANG": ui})
    plain = {code: {"ing": f"writing a.txt ({code})", "ed": WROTE[code]} for code in CODES}
    _page(monkeypatch, {"/api/shell/read": plain,
                        "/api/shell/do": {"status": "done", "code": 0, "out": "", "cwd": str(tmp_path), "said": WROTE}})
    lookups, rows = _lookups(monkeypatch)
    said = await shell_tool.use(SimpleNamespace(), {"command": "Set-Content a.txt hi"}, lookups)
    step = lookups.trace[-1]
    assert (rows, step["what"], step["told"]) == ([f"writing a.txt ({ui})"], WROTE[ui], WROTE["en"])
    assert f"What it did, as the app read it: {WROTE['en']}" in said


def _task(monkeypatch, outcome: dict) -> list:
    """A task's loop that ends with `outcome`; the calls it was given, with the language the app's side got."""
    calls = []

    async def run(ask_model, remote, task, program, **kwargs):
        calls.append({"remote": remote.lang, **kwargs})
        return {"result": "", "steps": ["typed hi"], "said": [TYPED], "calls": 1, "why": {}, "program": "",
                **outcome}
    monkeypatch.setattr(operate, "run", run)
    monkeypatch.setattr(desk_tool, "_eyes", lambda agent, model: ("", ""))
    return calls


@pytest.mark.skipif(sys.platform != "win32", reason="the app works in other programs on Windows only")
@pytest.mark.parametrize("ui", LANGS)
async def test_a_task_in_the_window_in_front_is_said_in_the_interface_language_and_told_in_english(monkeypatch, ui):
    settingsfile.write(paths.ROOT, {"UI_LANG": ui})
    calls = _task(monkeypatch, {"status": "done"})
    lookups, rows = _lookups(monkeypatch)
    said = await desk_tool.use(SimpleNamespace(llm_dm_model="scripted"), {"task": "type hi"}, lookups)
    step = lookups.trace[-1]
    front = i18n.t("steplog.desk.inProgram", ui, program=i18n.t("steplog.desk.front", ui), task="type hi")
    assert (rows, step["what"], step["out"]) == ([front], front, TYPED[ui])
    # No program named: the page says the window in front by its own words.
    assert (step["program"], step["task"]) == ([], "type hi")
    assert step.get("told", step["what"]) == "the foreground window: type hi"
    assert "desk the foreground window: type hi" in dm._done_so_far(lookups)
    assert said.startswith("Task in the foreground window: done")
    # The app's questions and strip in the interface's language; the loop's words for the model in English.
    assert (calls[0]["remote"], calls[0]["lang"]) == (ui, "en")


@pytest.mark.skipif(sys.platform != "win32", reason="the app works in other programs on Windows only")
async def test_a_task_across_programs_carries_their_names_as_the_model_gave_them(monkeypatch):
    settingsfile.write(paths.ROOT, {"UI_LANG": "ja"})
    _task(monkeypatch, {"status": "done"})
    lookups, _ = _lookups(monkeypatch)
    await desk_tool.use(SimpleNamespace(llm_dm_model="scripted"),
                        {"task": "copy the total", "program": "Rechner/Calculator", "also": ["Notepad"]}, lookups)
    step = lookups.trace[-1]
    assert (step["program"], step["task"]) == (["Rechner", "Notepad"], "copy the total")
    assert step["told"] == "Rechner, Notepad: copy the total"


@pytest.mark.skipif(sys.platform != "win32", reason="the app works in other programs on Windows only")
@pytest.mark.parametrize(("status", "key"), [("paused", "go"), ("stopped", "stop"), ("handover", "take")])
@pytest.mark.parametrize("ui", ("zh", "de"))
async def test_a_task_the_person_held_names_the_strip_button_by_its_label(monkeypatch, ui, status, key):
    settingsfile.write(paths.ROOT, {"UI_LANG": ui})
    _task(monkeypatch, {"status": status})
    lookups, _ = _lookups(monkeypatch)
    said = await desk_tool.use(SimpleNamespace(llm_dm_model="scripted"), {"task": "type hi", "program": "Notepad"},
                               lookups)
    label = f"“{i18n.t(f'desk.strip.{key}', ui)}”"
    assert label in said and label in lookups.desk_held
    assert said.startswith(f"Task in Notepad: {lookups.desk_held}")


@pytest.mark.parametrize("ui", LANGS)
async def test_a_look_at_a_window_is_said_in_the_interface_language_and_told_to_the_model_in_english(monkeypatch,
                                                                                                    ui):
    settingsfile.write(paths.ROOT, {"UI_LANG": ui})
    _page(monkeypatch, {"/api/programs/op": {"status": "ok", "state": "[state] todo.txt - Notepad [/state]",
                                             "snapshot": 1}})
    lookups, rows = _lookups(monkeypatch)
    place = places.Place("p1", "window", "todo.txt - Notepad", 77, "Notepad")
    monkeypatch.setattr(search, "page_room", lambda agent: 3000)
    await surface._look_window(SimpleNamespace(), paths.ROOT, place, {}, lookups)
    step = lookups.trace[-1]
    looked = i18n.t("steplog.desk.looked", ui)
    what = i18n.t("steplog.desk.inProgram", ui, program="Notepad", task=looked)
    assert (rows, step["what"], step["program"], step["task"]) == ([what], what, ["Notepad"], looked)
    assert step.get("told", step["what"]) == "Notepad: Looked at the window"
    assert "desk Notepad: Looked at the window" in dm._done_so_far(lookups)
