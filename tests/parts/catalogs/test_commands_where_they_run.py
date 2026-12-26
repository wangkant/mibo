"""Commands run in PowerShell on Windows and in bash on macOS and Linux, and the model and the person are told so; on a
Linux with no bash use_computer is no tool of the model's, and what it reads about commands says so. A module whose
words are chosen as it loads is loaded again as on the system named."""
from __future__ import annotations

import importlib.util
import json
import sys

import pytest

from mibo.engine import catalog, mcp_offer, turnon
from mibo.model import context
from mibo.panels import compose
from mibo.safety.acting import Modes
from mibo.shell import bashfree
from mibo.shell import tool as shell_tool
from mibo.system import bash

SYSTEMS = ("win32", "darwin", "linux", "linux with no bash")


def _as_on(monkeypatch, system: str, name: str):
    """The module `name` as it loads on `system`, beside the one in use."""
    spec = importlib.util.find_spec(name)
    module = importlib.util.module_from_spec(spec)
    platform = system.split()[0]
    with monkeypatch.context() as patch:
        patch.setitem(sys.modules, name, module)
        patch.setattr(sys, "platform", platform)
        patch.setattr(bash, "found", lambda: "" if platform == "win32" or "no bash" in system else "/bin/bash")
        patch.setattr(bashfree, "SYSTEM", platform)
        spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("system", SYSTEMS)
def test_commands_are_offered_where_there_is_a_shell_and_every_file_tool_everywhere(monkeypatch, system):
    monkeypatch.setattr(mcp_offer, "offer_source", None)
    monkeypatch.setattr(shell_tool, "TOOLS", _as_on(monkeypatch, system, "mibo.shell.tool").TOOLS)
    for window in (16384, 131072):
        offer = catalog.offered(context.budget(window))
        # Neither up front, nor behind find_tools, nor callable by its name.
        assert ("use_computer" in offer.schemas) is (system != "linux with no bash")
        said = json.dumps([*offer.tools, *offer.deferred])
        assert ("PowerShell" in said) is (system == "win32") and ("bash command" in said) is (system in ("darwin", "linux"))
        assert {"read_file", "write_file", "move_files", "present_files", "update_plan"} <= set(offer.schemas)


@pytest.mark.parametrize("system", ["darwin", "linux"])
def test_the_tool_names_the_programs_of_the_strict_readers_table(monkeypatch, system):
    module = _as_on(monkeypatch, system, "mibo.shell.tool")
    said = module.TOOL["function"]["description"]
    monkeypatch.setattr(bashfree, "SYSTEM", system)
    named = said.split("runs at once: ")[1].split(", and awk, sed and jq")[0].split(", ")
    assert set(named) == {*bashfree.rows(), *bashfree.OWN_RULES, "echo"} - {"[", *bashfree.LANGUAGES}
    assert ("macOS" in said, "Linux" in said) == (system == "darwin", system == "linux")
    # Nor does what a command comes back with name another system's shell or bin.
    for back in (*module._STATUS.values(), module._UNPLAIN):
        assert "PowerShell" not in back or back == module._STATUS["unready"]
        assert "Recycle Bin" not in back


@pytest.mark.parametrize("system", SYSTEMS)
def test_the_models_guide_and_a_skills_note_name_commands_only_where_they_run(monkeypatch, system):
    guide = _as_on(monkeypatch, system, "mibo.config.prompts").OWNER_TOOL_GUIDE
    note = _as_on(monkeypatch, system, "mibo.skills.tool")._NOTE
    for said in (guide, note):
        assert ("use_computer" in said) is (system != "linux with no bash")
        assert ("cannot run on this system" in said) is (system == "linux with no bash")


@pytest.mark.parametrize("system", ["win32", "darwin", "linux"])
def test_the_question_that_turns_it_on_speaks_of_commands_and_files_on_every_system(monkeypatch, system):
    monkeypatch.setattr(sys, "platform", system)
    assert turnon.card_of("computer")["en"]["title"] == "Turn on Commands and files?"


@pytest.mark.parametrize("name", ["nt", "posix"])
def test_work_in_other_programs_is_offered_for_a_message_on_windows_alone_and_on_files_everywhere(client, workspace, monkeypatch, name, page_headers):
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
