"""A command's time is its own (shell/run.py). The limit and `seconds` are counted from the first line of the
command's script, which the reader takes out of the output; the time its PowerShell takes to get ready is not in
them. It was: counted from the hand-over, so a command given a PowerShell that was still loading (the first one
after the app starts, two in a row, a busy computer) was ended as past its limit before it ran a line, and the
model was told the command timed out with no output. Getting ready has a cap of its own, past which nothing has
run and the result says so in its own words; a stop ends it at once, ready or not; the PowerShell that waits for
the next command is started once this one runs its command, not beside its start."""
from __future__ import annotations

import sys
import threading
import time

import pytest
from harness.folders import granted
from harness.model import call, say

from mibo.shell import jobs
from mibo.shell import read as reading
from mibo.shell import run as running
from mibo.shell.grants import Grants
from mibo.shell.output import Live

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="a command's PowerShell is Windows' own")


@pytest.fixture
def slow(monkeypatch):
    """Every PowerShell started from now on takes this many seconds more to get ready; none is waiting ready."""
    def set_to(seconds: int) -> None:
        running.SPARE.close()
        monkeypatch.setattr(running, "PREAMBLE", f"Start-Sleep -Seconds {seconds}\n" + running.PREAMBLE)

    yield set_to
    running.SPARE.close()


@pytest.fixture
def place(tmp_path):
    folder = tmp_path / "work"
    folder.mkdir()
    (folder / "a.txt").write_text("a\n", encoding="utf-8")
    return folder


def test_a_quick_command_runs_under_a_limit_shorter_than_its_powershells_start(slow, place):
    slow(3)
    progress: dict = {}
    at = time.monotonic()
    done = running.run("Get-ChildItem -Name", str(place), tier="read", limit_s=2, progress=progress)
    assert time.monotonic() - at >= 3
    assert (done["code"], done["out"], done["timed_out"], done["unready"], done["stopped"]) == (0, "a.txt", False, False,
                                                                                               False), done
    # Its own time, and the line the clock starts at is neither output nor the line shown while it runs.
    assert done["seconds"] < 2 and progress == {"last": "a.txt"}


def test_a_command_past_its_limit_is_ended_counted_from_its_own_first_line(slow, place):
    slow(3)
    at = time.monotonic()
    done = running.run("'before'; Start-Sleep -Seconds 30; 'after'", str(place), tier="read", limit_s=1)
    # No bound on the whole wait: a PowerShell's own start has taken 18 s on a slow computer, and the 30 s
    # sleep it did not finish is in its `seconds` below.
    assert time.monotonic() - at >= 4
    assert done["timed_out"] and not done["unready"] and done["out"] == "before", done
    assert 1 <= done["seconds"] < 3


def test_a_command_past_its_limit_moves_to_its_job_and_runs_on_to_its_end(place):
    moves: list = []
    job = jobs.Job("count", str(place), "main", "t1", "powershell", Live(), threading.Event(), 60, lambda: moves.append(1))
    done = running.run("'one'; Start-Sleep -Seconds 3; 'two'", str(place), tier="read", limit_s=1, job=job)
    assert moves == [1] and done["moved"] and not done["timed_out"], done
    assert (done["code"], done["out"]) == (0, "one\ntwo") and done["seconds"] >= 3


def test_a_powershell_that_does_not_get_ready_is_given_up_and_nothing_of_the_command_ran(slow, place, monkeypatch):
    slow(30)
    monkeypatch.setattr(running, "START_TIMEOUT_S", 1)
    at = time.monotonic()
    done = running.run("Set-Content made.txt x", str(place), tier="change", limit_s=60)
    assert time.monotonic() - at < 10
    assert done["unready"] and not done["timed_out"] and not done["stopped"], done
    assert (done["out"], done["seconds"]) == ("", 0.0) and not (place / "made.txt").exists()
    # Another is started in its place for the next command.
    assert running.SPARE.waiting["change"][0].poll() is None


def test_a_stop_ends_it_at_once_while_its_powershell_is_still_getting_ready(slow, place):
    slow(30)
    stop = threading.Event()
    threading.Timer(0.5, stop.set).start()
    at = time.monotonic()
    done = running.run("Set-Content made.txt x", str(place), tier="change", stop=stop)
    assert time.monotonic() - at < 10
    assert done["stopped"] and not done["unready"] and not done["timed_out"], done
    assert not (place / "made.txt").exists()


def test_the_next_powershell_starts_once_the_command_runs_and_a_command_before_that_still_gets_one(slow, place):
    slow(2)
    # Taking the one that waits starts no other beside it.
    running.SPARE.warm(("read",))
    process, job = running.SPARE.take("read")
    assert "read" not in running.SPARE.waiting
    job.end()
    job.close()
    process.wait()
    process.clean()
    # Two commands at the same moment, none waiting: each gets a PowerShell of its own.
    done: list[dict] = []
    both = [threading.Thread(target=lambda: done.append(running.run("Get-ChildItem -Name", str(place), tier="read",
                                                                    limit_s=1))) for _ in range(2)]
    for thread in both:
        thread.start()
    for thread in both:
        thread.join(60)
    assert [(d["code"], d["out"], d["timed_out"]) for d in done] == [(0, "a.txt", False)] * 2, done
    # And one waits for the next, started when a command's script began.
    assert running.SPARE.waiting["read"][0].poll() is None


def test_the_model_is_told_nothing_ran_and_to_call_once_more(app, turn, slow, place, monkeypatch):
    granted(app, place)
    # The PowerShell that reads commands is up already: the start given up is the command's alone.
    assert reading.PARSER.read("Get-ChildItem -Name", str(place))
    slow(30)
    monkeypatch.setattr(running, "START_TIMEOUT_S", 1)
    done = turn("看看 work 里有什么", call("use_computer", command="Get-ChildItem -Name", folder=str(place)),  # copy: voice
                say("现在没能运行。"))
    said = done.result_of(done.calls()[0]["id"])
    assert said.startswith("Command: Get-ChildItem -Name\nOutcome: Not run: PowerShell did not get ready in time"), said
    assert "Call it again once" in said and "Exit code" not in said and "timed out" not in said
    # Settings' record says it was not run, with no exit code or output of a command's.
    row = Grants(app.workspace.desktop, app.home).log_rows(1)[0]
    assert row["outcome"] == "unready" and "code" not in row
