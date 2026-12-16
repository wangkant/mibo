"""A command refused only for how it is written (another shell, Invoke-Expression) is sent back to be written as one
plain PowerShell command, which is then read and judged as any other; one refused for what it does is never tried
another way. The tool's description no longer lists the shapes a command may not take: the refusal says them."""
from __future__ import annotations

import sys

import pytest
from harness.model import call, say

from mibo.engine import loop
from mibo.shell.grants import Grants

pytestmark = [pytest.mark.skipif(sys.platform != "win32", reason="read.py reads commands with Windows PowerShell's "
                                                                 "parser"),
              pytest.mark.usefixtures("kept_powershells")]


def test_a_command_in_another_shell_is_sent_back_to_be_written_plainly(app, turn, tmp_path):
    place = tmp_path / "work"
    place.mkdir()
    (place / "a.txt").write_text("a\n", encoding="utf-8")
    assert Grants(app.home / "runtime" / "desktop", app.home).add(str(place)) == ""
    done = turn("看看 work 里有什么", call("use_computer", command="cmd /c dir", folder=str(place)),  # copy: voice
                call("use_computer", command="Invoke-Expression 'Get-ChildItem'", folder=str(place)),
                call("use_computer", command="Get-ChildItem", folder=str(place)), say("有 a.txt。"), cards="yes")
    shell, iex, plain = (done.result_of(c["id"]) for c in done.calls())
    for said in (shell, iex):
        assert "Not run: the app runs only plain PowerShell" in said and "one plain PowerShell command" in said
        assert "another way" not in said
    assert "a.txt" in plain and "Exit code: 0" in plain, plain


def test_a_command_refused_for_what_it_does_is_not_tried_another_way(app, turn, tmp_path):
    place = tmp_path / "work"
    place.mkdir()
    assert Grants(app.home / "runtime" / "desktop", app.home).add(str(place)) == ""
    done = turn("让脚本都能跑", call("use_computer", command="Set-ExecutionPolicy Unrestricted",  # copy: voice
                                      folder=str(place)), say("不行。"), cards="no")
    said = done.result_of(done.calls()[0]["id"])
    assert "do not try another way round it" in said and "plain PowerShell" not in said


def test_after_a_command_that_left_with_an_error_a_later_change_of_the_batch_waits(app, turn, tmp_path):
    place = tmp_path / "work"
    place.mkdir()
    assert Grants(app.home / "runtime" / "desktop", app.home).add(str(place)) == ""
    done = turn("先看 a.txt 再写 b.txt", [  # copy: voice
        call("use_computer", command="Get-Content a.txt -ErrorAction Stop", folder=str(place)),
        call("use_computer", command="Set-Content b.txt done", folder=str(place))], say("a.txt 不在。"),  # copy: voice
        cards="yes")
    read, written = (done.result_of(c["id"]) for c in done.calls())
    assert "Exit code: 1" in read, read
    assert written == loop.NOT_RUN.format(name="use_computer")
    assert not (place / "b.txt").exists()
