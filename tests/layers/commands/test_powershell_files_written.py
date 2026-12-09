"""write_file and edit_file on PowerShell's own files: one in UTF-8 holding more than ASCII is written with a byte order
mark, without which Windows PowerShell 5.1 reads it in the ANSI code page ("If you need to use non-Ascii characters
in your scripts, save them as UTF-8 with BOM", about_Character_Encoding); one in plain ASCII, and any other text file,
without one."""
from __future__ import annotations

import codecs
import sys

import pytest
from harness.model import call, say

from mibo.shell import scratch

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="the scratch folders hold Windows' own limits")
WRITTEN = {"greet.ps1": 'Write-Output "Grüße – done"\n', "plain.ps1": "Write-Output done\n",
           "tools.psm1": "function Get-Done { 'done' }\n", "notes.txt": "Grüße – done\n"}


def test_a_script_holding_more_than_ascii_is_written_with_a_byte_order_mark(app, turn):
    turn("Write the scripts", [call("write_file", path=name, content=text, folder="scratch")  # copy: voice
                               for name, text in WRITTEN.items()],
         call("edit_file", path="tools.psm1", old_string="'done'", new_string="'fertig – done'", folder="scratch"),
         say("Written."), cards="no")
    data = {p.name: p.read_bytes() for p in scratch.root(app.home).rglob("*") if p.name in WRITTEN}
    assert data["greet.ps1"] == codecs.BOM_UTF8 + WRITTEN["greet.ps1"].encode("utf-8")
    # Plain ASCII has no encoding of its own: an edit that adds more is written as a new file is.
    assert data["tools.psm1"] == codecs.BOM_UTF8 + "function Get-Done { 'fertig – done' }\n".encode()
    assert data["plain.ps1"] == WRITTEN["plain.ps1"].encode("ascii")
    assert data["notes.txt"] == WRITTEN["notes.txt"].encode("utf-8")


def test_the_code_page_scripts_are_read_in_is_windows_own_in_pythons_utf8_mode_too():
    import ctypes
    import os
    import subprocess
    from pathlib import Path

    from mibo.shell import code
    root = str(Path(code.__file__).resolve().parents[2])
    got = subprocess.run([sys.executable, "-X", "utf8", "-c", "from mibo.shell import code; print(code.ansi())"],
                         capture_output=True, text=True, env={**os.environ, "PYTHONPATH": root},
                         creationflags=subprocess.CREATE_NO_WINDOW).stdout.strip()
    assert got == f"cp{ctypes.windll.kernel32.GetACP()}"
