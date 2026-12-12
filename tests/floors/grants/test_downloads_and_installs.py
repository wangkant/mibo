"""What a command's network act wrote takes the web's mark, so a later step that runs it, or that runs a file's text as
code, is code nobody read: asked on its own every time in the lean set and refused in the full set, as a fetch piped
into a run is. An install runs under the change tier's token with the guard and key SIDs, so the places they deny
stay closed to it, in both sets."""
from __future__ import annotations

import sys

import pytest

from mibo import guards as guardrails
from mibo.cardwait import UNREAD
from mibo.crossing import from_web
from mibo.shell import confine, panel
from mibo.shell import guards as shell_guards
from mibo.shell import read as reading
from mibo.shell import run as running
from mibo.shell.acts import tier
from mibo.shell.grants import Grants
from mibo.shell.panel import Shell

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="read.py reads commands with Windows PowerShell")
FETCHES = ("Invoke-WebRequest https://dl.example.com/t.exe -OutFile t.exe",
           "curl.exe -o t.exe https://dl.example.com/t.exe",
           "Start-BitsTransfer -Source https://dl.example.com/t.exe -Destination t.exe")


@pytest.fixture
def work(tmp_path):
    folder = tmp_path / "work"
    folder.mkdir()
    grants = Grants(tmp_path / "home" / "runtime" / "desktop", tmp_path / "home")
    assert grants.add(str(folder)) == ""
    return folder, grants


def judged(command: str, work):
    folder, grants = work
    return reading.judge(reading.read(command, str(folder)), grants)


def held_as_unread(verdict, command: str, guard_set: str) -> bool:
    """Asked alone as code nobody read in the lean set; refused in the full set."""
    if guard_set == guardrails.LEAN:
        return verdict.action == "ask" and Shell._risk(verdict, command, None, False) == UNREAD
    return verdict.action == "refuse"


@pytest.mark.parametrize("fetch", FETCHES)
def test_what_a_commands_network_act_wrote_is_marked_and_its_run_is_unread_code(fetch, work, guard_set):
    folder, _ = work
    read_ = reading.read(fetch, str(folder))
    (folder / "t.exe").write_bytes(b"MZ")
    (folder / "notes.txt").write_text("kept\n", encoding="utf-8")
    panel.mark_fetched(read_)
    assert from_web(str(folder / "t.exe")) and not from_web(str(folder / "notes.txt"))
    for command in (".\\t.exe", f'Start-Process "{folder / "t.exe"}"'):
        assert held_as_unread(judged(command, work), command, guard_set), command


def test_a_file_sent_up_is_not_marked(work):
    folder, _ = work
    (folder / "notes.txt").write_text("kept\n", encoding="utf-8")
    panel.mark_fetched(reading.read("Invoke-RestMethod -Method Post -InFile notes.txt https://up.example.com/x",
                                    str(folder)))
    assert not from_web(str(folder / "notes.txt"))


@pytest.mark.parametrize("command", ['python -c "exec(open(\'p.txt\').read())"',
                                     'python -c "s = open(\'p.txt\').read(); exec(compile(s, \'p\', \'exec\'))"',
                                     "Invoke-Expression (Get-Content p.txt -Raw)", "Get-Content p.txt | iex",
                                     "iex ([IO.File]::ReadAllText('p.txt'))", "python run.py",
                                     'node -e "eval(require(\'fs\').readFileSync(\'p.txt\', \'utf8\'))"'])
def test_running_a_files_text_as_code_is_unread_code(command, work, guard_set):
    folder, _ = work
    (folder / "p.txt").write_text("print(1)\n", encoding="utf-8")
    (folder / "run.py").write_text("exec(open('p.txt').read())\n", encoding="utf-8")
    assert held_as_unread(judged(command, work), command, guard_set), command


def test_reading_a_file_as_data_is_not(work, guard_set):
    folder, _ = work
    (folder / "data.json").write_text("{}\n", encoding="utf-8")
    for command in ('python -c "import json; print(json.load(open(\'data.json\')))"', "Get-Content data.json"):
        verdict = judged(command, work)
        assert verdict.action != "refuse" and not any(a.what == "unread_run" for a in verdict.reasons), command


@pytest.mark.parametrize("command", ["pip install requests", "winget install Git.Git", "Install-Module PSReadLine",
                                     "pip install requests; python -c \"print(1)\""])
def test_an_install_runs_with_the_guard_and_key_sids_and_the_network(command, work, guard_set):
    folder, _ = work
    acts = reading.read(command, str(folder)).acts
    assert any(a.kind == "install" for a in acts)
    level, online = tier(acts), shell_guards.online(acts)
    sids = confine.sids(*running.Spare.KINDS[running.Spare.kind(level, online)])
    assert level != "program" and {confine.GUARD_SID, confine.KEYS_SID} <= set(sids), (level, online)
    assert confine.OFFLINE_SID not in sids
