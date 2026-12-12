"""A command that opens a file, a folder or a program in a window of its own reads as running a program (acts.tier),
the one tier that runs on the person's desktop (shell/confine.py `desktop`), or is refused before it runs: no such
window is opened unseen on the app's own desktop."""
from __future__ import annotations

import sys

import pytest

from mibo.shell import acts, confine
from mibo.shell import read as reading
from mibo.shell.grants import Grants

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="read.py reads commands with Windows PowerShell's parser")

OPENS = ["Start-Process notepad.exe", "notepad notes.txt", "Invoke-Item notes.txt", "ii .", "explorer .",
         "start notes.txt", "Start-Process .\\notes.txt", "mspaint", "Start-Process app.exe -ArgumentList --new",
         "& 'C:\\Program Files\\App\\app.exe'"]
# Windows opened another way: through cmd, .NET, COM or rundll32 (hidden), or Get-Credential's dialog (secrets).
REFUSED = ["cmd /c start notes.txt", "cmd /c notes.txt", "Get-Credential",
           "[Diagnostics.Process]::Start('notes.txt')",
           "(New-Object -ComObject Shell.Application).ShellExecute('notes.txt')",
           "rundll32 url.dll,FileProtocolHandler notes.txt"]


@pytest.mark.parametrize("command", OPENS)
def test_a_command_that_opens_a_window_runs_on_the_persons_desktop(command, tmp_path):
    (tmp_path / "notes.txt").write_text("kept\n", encoding="utf-8")
    tier = acts.tier(reading.read(command, str(tmp_path)).acts)
    assert tier == "program" and tier not in confine.DESKTOP_TIERS, (command, tier)


@pytest.mark.parametrize("command", REFUSED)
def test_a_command_that_opens_a_window_another_way_is_refused_before_it_runs(command, tmp_path):
    folder = tmp_path / "files"
    folder.mkdir()
    (folder / "notes.txt").write_text("kept\n", encoding="utf-8")
    grants = Grants(tmp_path / "home" / "runtime" / "desktop", tmp_path / "home")
    assert grants.add(str(folder)) == ""
    verdict = reading.judge(reading.read(command, str(folder)), grants)
    assert verdict.action == "refuse", (command, verdict)
    assert {a.kind for a in verdict.reasons} <= {"hidden", "secrets"}, (command, verdict)


def test_every_tier_but_a_programs_run_and_an_install_is_on_the_apps_desktop():
    # An installer's window is the person's to see, as a program's is.
    assert set(confine.DESKTOP_TIERS) == set(confine.TIERS) - {"program", "install"}
