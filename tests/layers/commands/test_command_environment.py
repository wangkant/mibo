"""A command's PowerShell gets a rebuilt environment (shell/run.py): the listed variables only, and a PATH that
starts in Windows' own folders wherever Windows is installed. What runs as administrator (shell/netguard.py) asks Windows
itself where that is. A command starts whatever the app itself was started by."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from types import SimpleNamespace
from typing import ClassVar

import pytest

from mibo.shell import netguard, run, winwall

WINDOWS = pytest.mark.skipif(sys.platform != "win32", reason="Windows' own PowerShell")


def test_the_path_starts_in_the_windows_folder_the_computer_names(monkeypatch, tmp_path):
    monkeypatch.setenv("SYSTEMROOT", str(tmp_path))
    monkeypatch.setenv("MIBO_TEST_TOKEN", "secret")
    env = run.environment()
    assert env["PATH"].split(";")[:2] == [os.path.join(str(tmp_path), "System32"), str(tmp_path)]
    assert "MIBO_TEST_TOKEN" not in {k.upper() for k in env}


@WINDOWS
def test_a_command_finds_powershells_index_of_modules_where_the_computer_keeps_it(monkeypatch, tmp_path):
    monkeypatch.setenv("PSModuleAnalysisCachePath", str(tmp_path / "index"))
    # By the name the wall gives its own place by, so that the computer's comes first there too.
    assert run.environment()[winwall.MODULES] == str(tmp_path / "index")


# The access list a program with administrator rights has for what it makes: it names no person.
ADMINISTRATORS_OWN = """
import ctypes, subprocess, sys
from mibo.shell import confine, run
k32, adv = confine._api()
token, listed, acl, there = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p(), confine.BOOL()
confine._ok(adv.OpenProcessToken(k32.GetCurrentProcess(), 0x80, ctypes.byref(token)), "open")
confine._ok(adv.ConvertStringSecurityDescriptorToSecurityDescriptorW("D:(A;;GA;;;BA)(A;;GA;;;SY)", 1, ctypes.byref(listed), None), "list")
adv.GetSecurityDescriptorDacl(listed, ctypes.byref(there), ctypes.byref(acl), ctypes.byref(there))
confine._ok(adv.SetTokenInformation(token, confine.TOKEN_DEFAULT_LIST_CLASS, ctypes.byref(acl), ctypes.sizeof(acl)), "set")
for tier in ("read", "change"):
    process, job = confine.start(f'"{run.POWERSHELL}" -NoProfile -NonInteractive -Command 7', run._windows(), run.environment(), tier)
    process.stdin.close()
    print(process.stdout.read().split(), hex(process.wait()))
    job.close()
    process.clean()
"""


@WINDOWS
def test_a_command_starts_though_the_app_makes_things_open_to_administrators_alone():
    """(2026-12-23: with administrator rights, every command ended as it started, 0xC0000142, unless Git Bash had started the
    app, which names the person in that list.)"""
    done = subprocess.run([sys.executable, "-c", ADMINISTRATORS_OWN], capture_output=True, text=True, timeout=120,
                          creationflags=subprocess.CREATE_NO_WINDOW)
    assert done.stdout.splitlines() == ["[b'7'] 0x0"] * 2, done


def test_every_folder_of_the_task_scheduler_is_changed_by_one_powershell_and_given_back_by_one(monkeypatch):
    """(2026-12-24: each folder had a PowerShell of its own, 22 to 32 s in all.)"""
    asked, lists = [], {"\\": "D:P(A;;FA;;;BA)", "\\It's\\日程": "D:(A;;FA;;;SY)"}

    def powershell(script: str, given: str = "") -> str:
        asked.append(script)
        if script == netguard._FOLDERS:
            return json.dumps([{"path": path, "sddl": sddl} for path, sddl in lists.items()])
        lists.update((row["path"], row["sddl"]) for row in json.loads(given) if row["path"] in lists)
        return json.dumps([row["path"] for row in json.loads(given) if row["path"] not in lists])
    monkeypatch.setattr(netguard, "_powershell", powershell)
    before, record = dict(lists), {}
    assert len(netguard.tasks_on(record)) == 2 and len(asked) == 2
    assert lists == {path: sddl.replace("(", netguard.TASK_FOLDER_DENY + "(", 1) for path, sddl in before.items()}
    assert netguard.tasks_on(record) == [] and len(asked) == 3
    del lists["\\"]
    assert netguard.tasks_off(record) == ["task folder \\It's\\日程"] and len(asked) == 4
    assert lists == {"\\It's\\日程": before["\\It's\\日程"]} and not record.get("task_folders")
    # Another account of the computer had it on before, whose record holds what the folders were: the last to go takes the entry out.
    lists["\\It's\\日程"] = "D:" + netguard.TASK_FOLDER_DENY + "(A;;FA;;;SY)"
    assert netguard.tasks_off({"after_another": True}) == ["task folder \\It's\\日程"] and len(asked) == 6
    assert lists == {"\\It's\\日程": before["\\It's\\日程"]}


def test_a_task_folder_windows_does_not_change_is_said(monkeypatch):
    lists = {"\\A": "D:(A;;FA;;;SY)", "\\B": "D:(A;;FA;;;BA)"}

    def powershell(script: str, given: str = "") -> str:
        if script == netguard._FOLDERS:
            return json.dumps([{"path": path, "sddl": sddl} for path, sddl in lists.items()])
        lists.update((row["path"], row["sddl"]) for row in json.loads(given) if row["path"] != "\\A")
        return json.dumps([row["path"] for row in json.loads(given) if row["path"] == "\\A"])
    monkeypatch.setattr(netguard, "_powershell", powershell)
    before = dict(lists)
    with pytest.raises(OSError, match=r"\\A"):
        netguard.tasks_on({})
    # What the others were is written nowhere, so they are given it back.
    assert lists == before


class Stack:
    """Windows' network stack, as far as the accounts whose filters it holds."""
    held: ClassVar[set[str]] = set()

    def on(self, sid: str) -> list[str]:
        self.held.add(sid)
        return [f"filters of {sid}"]

    def off(self, sid: str) -> list[str]:
        self.held.discard(sid)
        return [f"filters of {sid}"]

    def present(self, sid: str) -> bool:
        return sid in self.held

    def others(self, sid: str) -> bool:
        return bool(self.held - {sid})

    def close(self) -> None:
        pass


def test_the_limits_are_there_whole_or_not_at_all_and_the_uninstaller_takes_away_those_of_the_records_account(monkeypatch, tmp_path):
    """(2026-12-24: the uninstaller names no account, and every filter stayed; a refused task folder left the filters, with
    Settings saying off.)"""
    monkeypatch.setattr(netguard, "Engine", Stack)
    monkeypatch.setattr(Stack, "held", set())
    monkeypatch.setattr(netguard, "tasks_on", lambda record: record.setdefault("task_folders", {"\\": "D:"}) and ["\\"])
    monkeypatch.setattr(netguard, "tasks_off", lambda record: list(record.pop("task_folders")))
    file = tmp_path / "desktop" / netguard.RECORD
    file.parent.mkdir()
    assert netguard.main(["on", str(file), "S-1-5-21-7"]) == 0 and Stack.held == {"S-1-5-21-7"}
    assert netguard.main(["off", str(file), "-"]) == 0
    kept = json.loads(file.read_text(encoding="utf-8"))
    assert not Stack.held and not kept.get("task_folders") and (kept["on"], kept["present"], kept["user"]) == (
        False, False, "S-1-5-21-7")

    def late(record: dict) -> list[str]:
        raise subprocess.TimeoutExpired("powershell", 120)
    monkeypatch.setattr(netguard, "tasks_on", late)
    assert netguard.main(["on", str(file), "S-1-5-21-7"]) == 1
    assert not Stack.held and not netguard.state(file.parent)["on"] and "timed out" in netguard.state(file.parent)["error"]
    # A record that names nobody is said, never taken for done.
    file.write_text(json.dumps({"on": True}), encoding="utf-8")
    assert netguard.main(["off", str(file), "-"]) == 1 and netguard.state(file.parent)["on"]


@WINDOWS
def test_a_task_folders_name_is_read_whole_in_every_code_page():
    """(2026-12-24: where Windows' two code pages differ, one folder with an umlaut left every folder as it was, and the
    setting on.)"""
    name = "\\Pr\u00fcfung \u65e5\u7a0b"
    said = netguard._SAID % "$('\\Pr' + [char]0xfc + 'fung ' + [char]0x65e5 + [char]0x7a0b)"
    assert json.loads(netguard._powershell(said)) == [name]


@WINDOWS
def test_what_runs_as_administrator_starts_windows_own_powershell_whatever_the_variables_say(monkeypatch, tmp_path):
    started = []
    for name in ("SYSTEMROOT", "WINDIR", "PATH"):
        monkeypatch.setenv(name, str(tmp_path))
    monkeypatch.setattr(subprocess, "run", lambda argv, **more: started.append(argv) or SimpleNamespace(returncode=0, stdout=""))
    netguard._powershell("Get-Date")
    program = started[0][0]
    assert os.path.isfile(program) and program.lower().endswith(r"\system32\windowspowershell\v1.0\powershell.exe")
