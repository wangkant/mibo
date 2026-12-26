"""A file opened or shown in its folder in the system's own programs (system/shown.py). Each system's branch is read on
every system, its program stood in for; the real program runs only where it can show nothing."""
from __future__ import annotations

import ntpath
import subprocess
import sys

import pytest

from mibo.consoles import EXPLORER
from mibo.system import shown

RUN = shown._run
MANAGER = "org.freedesktop.FileManager1"


@pytest.fixture
def ran(monkeypatch):
    """The commands started; `ends` maps a program to its exit code, to None when it stays, or to an error."""
    class Started:
        def __init__(self, command, **options):
            seen.append(command if isinstance(command, str) else list(command))
            self.end = seen.ends.get(command[0], 0)
            if isinstance(self.end, Exception):
                raise self.end

        def wait(self, timeout=None):
            if self.end is None:
                raise subprocess.TimeoutExpired("open", timeout)
            return self.end

    class Seen(list):
        def __init__(self) -> None:
            super().__init__()
            self.ends = {}

    seen = Seen()
    monkeypatch.setattr(shown.subprocess, "Popen", Started)
    monkeypatch.setattr(shown, "_run", RUN)
    return seen


@pytest.mark.parametrize(("system", "program"), [("darwin", "open"), ("linux", "xdg-open")])
def test_a_file_opens_in_its_own_program_and_one_nothing_opens_is_an_error(ran, monkeypatch, system, program):
    monkeypatch.setattr(sys, "platform", system)
    shown.open_path("/home/me/budget.xlsx")
    assert ran == [[program, "/home/me/budget.xlsx"]]
    # The program is still there when the time to answer is over: it is open.
    ran.ends[program] = None
    shown.open_path("/home/me/budget.xlsx")
    ran.ends[program] = 1
    with pytest.raises(OSError, match="no program") as failed:
        shown.open_path("/home/me/data.odd")
    assert failed.value.filename == "/home/me/data.odd"


def test_on_windows_a_file_opens_as_before(ran, monkeypatch):
    opened = []
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(shown.os, "startfile", opened.append, raising=False)
    shown.open_path("C:\\me\\budget.xlsx")
    assert opened == ["C:\\me\\budget.xlsx"] and ran == []


def test_a_file_is_selected_in_its_folder_by_each_systems_file_manager(ran, monkeypatch, tmp_path):
    place = tmp_path / "a,b.txt"
    monkeypatch.setattr(sys, "platform", "win32")
    shown.reveal(place)
    monkeypatch.setattr(sys, "platform", "darwin")
    shown.reveal(place)
    monkeypatch.setattr(sys, "platform", "linux")
    shown.reveal(place)
    windows, mac, linux = ran
    assert ntpath.isabs(EXPLORER) and windows == f'"{EXPLORER}" /select,"{place}"' and mac == ["open", "-R", str(place)]
    assert linux[:3] == ["dbus-send", "--session", "--print-reply"] and f"{MANAGER}.ShowItems" in linux
    # One address in the array: dbus-send splits it at a comma.
    assert linux[-2] == f"array:string:{place.as_uri()}" and "," not in linux[-2] and linux[-1] == "string:"


@pytest.mark.parametrize("answer", [1, FileNotFoundError(2, "No such file or directory", "dbus-send")])
def test_with_no_file_manager_to_ask_the_folder_opens(ran, monkeypatch, tmp_path, answer):
    monkeypatch.setattr(sys, "platform", "linux")
    ran.ends["dbus-send"] = answer
    shown.reveal(tmp_path / "a.txt")
    assert ran[-1] == ["xdg-open", str(tmp_path)]


@pytest.mark.skipif(sys.platform == "win32", reason="the real open and xdg-open")
def test_the_systems_own_opener_says_that_there_is_no_such_file(monkeypatch, tmp_path):
    monkeypatch.setattr(shown, "_run", RUN)
    with pytest.raises(OSError):
        shown.open_path(tmp_path / "missing.txt")
