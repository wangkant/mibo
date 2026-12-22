"""Commands run on Windows alone: elsewhere use_computer is no tool of the model's, and what the model and the person
read about commands says so. A module whose words are chosen as it loads is loaded again as on the system named."""
from __future__ import annotations

import importlib.util
import json
import re
import sys

import pytest

from mibo.engine import catalog, mcp_offer, turnon
from mibo.model import context
from mibo.panels import compose
from mibo.safety.acting import Modes
from mibo.shell import tool as shell_tool
from mibo.shell import words
from mibo.skills import store

SYSTEMS = ("win32", "darwin", "linux")


def _as_on(monkeypatch, system: str, name: str):
    """The module `name` as it loads on `system`, beside the one in use."""
    spec = importlib.util.find_spec(name)
    module = importlib.util.module_from_spec(spec)
    with monkeypatch.context() as patch:
        patch.setitem(sys.modules, name, module)
        patch.setattr(sys, "platform", system)
        spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("system", SYSTEMS)
def test_commands_are_offered_on_windows_alone_and_every_file_tool_everywhere(monkeypatch, system):
    monkeypatch.setattr(mcp_offer, "offer_source", None)
    monkeypatch.setattr(shell_tool, "TOOLS", shell_tool.offered(system))
    for window in (16384, 131072):
        offer = catalog.offered(context.budget(window))
        # Neither up front, nor behind find_tools, nor callable by its name.
        assert ("use_computer" in offer.schemas) is (system == "win32")
        assert ("PowerShell" in json.dumps([*offer.tools, *offer.deferred])) is (system == "win32")
        assert {"read_file", "write_file", "move_files", "present_files", "update_plan"} <= set(offer.schemas)


@pytest.mark.parametrize("system", SYSTEMS)
def test_the_models_guide_and_a_skills_note_name_commands_only_where_they_run(monkeypatch, system):
    guide = _as_on(monkeypatch, system, "mibo.config.prompts").OWNER_TOOL_GUIDE
    note = _as_on(monkeypatch, system, "mibo.skills.tool")._NOTE
    for said in (guide, note):
        assert ("use_computer" in said) is (system == "win32")
        assert ("cannot run on this system" in said) is (system != "win32")
    crossing = _as_on(monkeypatch, system, "mibo.safety.crossing")
    assert ("commands" in crossing.AREAS["commands"]) is (system == "win32")


def test_a_built_in_skill_asks_for_a_command_only_where_there_is_the_tool():
    for path in store.BUILTIN.rglob("*.md"):
        for sentence in re.split(r"(?<=[.;:])\s", path.read_text(encoding="utf-8")):
            if "use_computer" in sentence:
                assert "where you have" in " ".join(sentence.lower().split()), (path, sentence)


@pytest.mark.parametrize("system", SYSTEMS)
def test_the_question_that_turns_it_on_speaks_of_files_alone_off_windows(monkeypatch, system):
    monkeypatch.setattr(sys, "platform", system)
    title, named = words.folder_card("", "en", False, True)["title"], turnon._named("computer", "en")
    if system == "win32":
        assert "commands and file tools" in title and named == "Files and commands"
    else:
        assert title == "Allow Mibo to work with the files on this device?" and named == "Files"


@pytest.mark.parametrize("name", ["nt", "posix"])
def test_computer_use_is_offered_for_a_message_on_windows_alone_and_work_on_files_everywhere(client, workspace, monkeypatch, name, page_headers):
    Modes(workspace.home / "runtime" / "desktop").set("auto")
    monkeypatch.setattr(compose, "os", type("Os", (), {"name": name, "getpid": staticmethod(lambda: 0)}))
    monkeypatch.setattr(compose, "clipboard_kind", lambda: "")
    facts = client.get("/api/compose", headers=page_headers).json()
    assert facts["computer"] is (name == "nt") and facts["files"] is True


@pytest.fixture
def page_headers():
    from harness.app import TOKEN

    from mibo.app import welcome
    return {welcome.TOKEN_HEADER: TOKEN}
