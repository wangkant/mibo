"""A program's stderr reaches the model as a terminal shows it (shell/run.py WRAP): its own lines, unprefixed, in
order with its stdout, in the output. Windows PowerShell hands each such line over as an error record, which read
as errors made passing tests (unittest writes to stderr) look like failures. Only PowerShell's own errors, which
set no exit code, stay errors."""
from __future__ import annotations

import sys

import pytest
from harness.model import call, say

from mibo.shell import run as running
from mibo.shell.grants import Grants

pytestmark = [pytest.mark.skipif(sys.platform != "win32", reason="a command's PowerShell is Windows' own"),
              pytest.mark.usefixtures("kept_powershells")]


@pytest.fixture
def place(tmp_path):
    folder = tmp_path / "work"
    folder.mkdir()
    return folder


def test_a_program_writing_to_both_streams_is_shown_as_its_output(place):
    # Apart in time, as the two pipes are read on threads of their own.
    pause = "& ping -n 2 127.0.0.1 >nul& "
    done = running.run(f'cmd /c "echo one{pause}echo two 1>&2{pause}echo three{pause}echo four 1>&2"',
                       str(place), tier="read")
    assert done["code"] == 0 and done["err"] == "", done
    assert done["out"].splitlines() == ["one", "two", "three", "four"], done
    assert done["native"] == "two\nfour"


def test_a_failing_cmdlet_is_still_an_error_by_its_name(place):
    done = running.run("Get-Item missing.txt", str(place), tier="read")
    assert done["err"].startswith("Get-Item: ") and done["out"] == "" and done["native"] == "", done


def test_a_programs_exit_code_is_kept_with_its_stderr(place):
    done = running.run('cmd /c "echo broke 1>&2& exit 3"', str(place), tier="read")
    assert (done["code"], done["out"], done["err"]) == (3, "broke", ""), done


def test_the_model_reads_stderr_in_the_output_and_no_errors_block(app, turn, place):
    assert Grants(app.home / "runtime" / "desktop", app.home).add(str(place)) == ""
    # where.exe says on stderr that it found nothing, in Windows' display language.
    done = turn("Run it", call("use_computer", command="where.exe mibo-no-such-program", folder=str(place)),
                say("Ran."), cards="yes")
    (result,) = (done.result_of(c["id"]) for c in done.calls())
    assert "Exit code: 1" in result and "(no output)" not in result, result
    assert "Errors:" not in result and "wrote to stderr" not in result, result
    assert "the output does not say it failed" in result


def test_stderr_lost_where_long_output_is_cut_is_given_on_its_own(app, turn, place):
    assert Grants(app.home / "runtime" / "desktop", app.home).add(str(place)) == ""
    row = "x" * 60
    command = (f'1..300 | % {{ "early$_ {row}" }}; where.exe mibo-no-such-program; '
               f'1..300 | % {{ "late$_ {row}" }}')
    done = turn("Run it", call("use_computer", command=command, folder=str(place)), say("Ran."), cards="yes")
    (result,) = (done.result_of(c["id"]) for c in done.calls())
    assert "output shortened in the middle" in result, result[:400]
    said = result.split("What the program wrote to stderr:\n", 1)[1].split("[/command_output]")[0]
    assert said.strip().count("\n") == 1, said
