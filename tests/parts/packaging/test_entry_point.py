"""The program of the installer's build (packaging/windows/entry.py): on Windows it starts without asking Windows'
WMI service what platform.uname() answers."""
from __future__ import annotations

import os
import platform
import runpy
import subprocess
import sys
from pathlib import Path

import pytest

ENTRY = Path(__file__).resolve().parents[3] / "packaging" / "windows" / "entry.py"
# Python 3.12 and later ask WMI through this one function; it notes each question.
STARTED = """\
import platform, runpy, sys
asked = []
platform._wmi_query = lambda *query: asked.append(query) or sys.exit("asked")
entry, sys.argv = sys.argv[1], ["mibo", "--version"]
try:
    runpy.run_path(entry)["main"]()
except SystemExit as stop:
    assert not stop.code, stop.code
import keyring
print(asked, platform.system())
"""


@pytest.mark.parametrize("version, release", [((10, 0, 19045, 2, ""), "10"), ((10, 0, 26300, 2, ""), "11")])
def test_what_platform_would_answer_is_filled_in(monkeypatch, version, release):
    monkeypatch.setattr(platform, "_uname_cache", None)
    monkeypatch.setattr(sys, "getwindowsversion", lambda: version, raising=False)
    monkeypatch.setenv("PROCESSOR_ARCHITECTURE", "AMD64")
    runpy.run_path(str(ENTRY))["_name_windows"]()
    assert (platform.system(), platform.release(), platform.version(), platform.machine()) == (
        "Windows", release, ".".join(map(str, version[:3])), "AMD64")


@pytest.mark.skipif(sys.platform != "win32", reason="WMI is Windows'")
def test_the_program_starts_and_loads_keyring_without_asking_wmi():
    env = {**os.environ, "PYTHONPATH": str(ENTRY.parents[2]), "PYTHONIOENCODING": "utf-8"}
    done = subprocess.run([sys.executable, "-c", STARTED, str(ENTRY)], env=env, capture_output=True, text=True,
                          encoding="utf-8", creationflags=subprocess.CREATE_NO_WINDOW, timeout=120)
    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines()[-1] == "[] Windows"
