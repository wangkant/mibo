"""A window worked by picture (desk/surface.py) names the program behind it by the process the grant reads
(desk.grants.program_pid) when the surface is built: the frame Windows draws round a packaged app is one process and
the app another, and the grant's answer is the one that counts. The window and its controls are stand-ins."""
from __future__ import annotations

import sys

import pytest

if sys.platform != "win32":
    pytest.skip("the app operates other programs on Windows only", allow_module_level=True)

from mibo.desk import grants
from mibo.desk.surface import WindowSurface
from mibo.system import uia, win32

FRAME, APP = 7, 4242
EXES = {FRAME: r"C:\Windows\System32\ApplicationFrameHost.exe", APP: r"C:\Apps\Lumen\Lumen.exe"}


def test_the_surface_names_the_program_the_grant_reads_when_it_is_built(monkeypatch):
    monkeypatch.setattr(grants, "program_pid", lambda hwnd: APP)
    monkeypatch.setattr(win32, "pid_of", lambda hwnd: FRAME)
    monkeypatch.setattr(win32, "class_of", lambda hwnd: "Lumen")
    monkeypatch.setattr(win32, "exe_of", lambda pid: EXES.get(pid, ""))
    monkeypatch.setattr(win32, "own_tree", set)
    monkeypatch.setattr(uia, "automation", lambda: pytest.fail("building the surface reads no controls"))
    surface = WindowSurface(9, {FRAME})
    assert surface.exe == "lumen.exe"
    assert surface.pids == {FRAME}
