"""A command run on macOS and Linux (shell/posixrun.py): in a bash and a group of its own that end with it, at its time
limit, on Stop and with the app; with an environment built for it; a reading as it was rebuilt, whatever the person's
PATH holds. Everything here is run for real, on those two systems alone."""
from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

import pytest
from harness.wait import until

from mibo.shell import bashfree, bashread, jobs, posixrun, tool, wall
from mibo.shell import run as running
from mibo.shell.acts import Reading
from mibo.shell.confine import Unconfined
from mibo.shell.output import CUT, LINE_KEPT, LIVE_CHARS, OUTPUT_HEAD, Live
from mibo.shell.words import printed

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="runs bash on macOS and Linux")
HELD = wall.proven


@pytest.fixture(autouse=True)
def unheld(monkeypatch):
    """No wall, whatever this system holds: what is told here is told of every system."""
    monkeypatch.setattr(wall, "proven", lambda: False)


@pytest.fixture
def place(tmp_path) -> Path:
    folder = tmp_path / "a work folder"
    folder.mkdir()
    return folder


def approved(command: str, place: Path, **how) -> dict:
    return running.run(command, str(place), tier="change", read_=bashread.read(command, str(place)), **how)


def plain(command: str, place: Path, **how) -> dict:
    reading = bashfree.plain(command, str(place), os.path.expanduser("~"))
    return running.run(command, reading.cwd, tier="read", read_=reading, **how)


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def pids(path: Path) -> list[int]:
    return [int(line) for line in path.read_text(encoding="utf-8").split()] if path.exists() else []


def test_a_command_past_its_limit_moves_to_its_job_and_runs_on_until_the_jobs_own_limit(place):
    moves: list = []
    job = jobs.Job("count", str(place), "main", "t1", "bash", Live(), threading.Event(), 30, lambda: moves.append(1))
    done = approved("echo one; sleep 2; echo two", place, limit_s=0.5, job=job)
    assert moves == [1] and done["moved"] and not done["timed_out"], done
    assert (done["code"], done["out"]) == (0, "one\ntwo") and done["seconds"] >= 2
    # At the longest run it is ended as any command at its limit, counted from its start.
    job = jobs.Job("wait", str(place), "main", "t1", "bash", Live(), threading.Event(), 1.5, lambda: None)
    done = approved("sleep 30", place, limit_s=0.5, job=job)
    assert done["moved"] and done["timed_out"] and 1.5 <= done["seconds"] < 10, done


def test_what_it_printed_comes_back_in_order_with_its_exit_code(place):
    done = approved("echo one; echo two >&2; echo 三; exit 4", place)
    assert (done["code"], done["out"], done["err"]) == (4, "one\ntwo\n三", "")
    assert not (done["timed_out"] or done["stopped"] or done["unready"] or done["clipped"])
    assert done["recycled"] == done["unbinned"] == []
    # A command that begins like an option is a command.
    assert approved("-c 'echo no'", place)["code"] == 127


def test_the_page_follows_the_lines_and_a_long_output_keeps_its_head_and_tail(place):
    progress = {"last": "", "live": Live()}
    done = approved("for i in $(seq 1 5000); do echo line $i; done; head -c 200000 /dev/zero | tr '\\0' x; echo; echo end",
                    place, progress=progress)
    # What is long without an end is one line, its beginning kept.
    count, last = progress["live"].since(5000)
    assert count == 5002 and last == ["x" * LIVE_CHARS, "end"] and progress["last"] == "end"
    assert done["clipped"] and done["out"].startswith("line 1\nline 2\n") and "lines left out" in done["out"]
    assert len(done["out"]) < OUTPUT_HEAD + 6000


def test_of_a_line_too_long_its_beginning_and_its_end_are_kept_and_the_cut_is_said(place):
    (place / "one line.json").write_text("[" + ", ".join(map(str, range(9000))) + "]\n", encoding="utf-8")
    kept = approved("cat 'one line.json'", place)["out"]
    assert kept.startswith("[0, 1, 2,") and CUT in kept and kept.endswith(" 8998, 8999]") and len(kept) == LINE_KEPT
    assert "\u2026" in tool._ends(kept) and "left out" not in tool._ends(kept)
    # A progress line written over itself: what it said last is what a terminal shows.
    said = approved("for i in $(seq 1 3000); do printf '%s of 3000\\r' $i; done; echo 'done in 2 s'; echo end", place)["out"]
    assert printed(said) == "done in 2 s\nend" and "2999 of 3000" in said


def test_bash_reads_the_command_as_it_was_shown_and_no_start_up_file(place, monkeypatch):
    start = place / "start.sh"
    start.write_text("echo from a start-up file\n", encoding="utf-8")
    monkeypatch.setenv("BASH_ENV", str(start))
    monkeypatch.setenv("ENV", str(start))
    command = ("echo \"[$!] [$(jobs)]\"; wait; echo \"waited $? on $LINENO\"; read -r x; echo \"read $?\"\n"
               "echo \"then $LINENO\"; no_such_command")
    alone = subprocess.run(["/bin/bash", "--noprofile", "--norc", "-c", command], stdin=subprocess.DEVNULL, check=False,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, cwd=place, encoding="utf-8", env={})
    # No job of the app's, its own line numbers, and nothing on its standard input: as bash runs it by itself.
    assert approved(command, place)["out"] == alone.stdout.strip()
    assert alone.stdout.startswith("[] []\nwaited 0 on") and "read 1\n" in alone.stdout


def test_a_file_whose_name_is_not_ascii_is_read_whatever_language_the_app_was_started_in(place, monkeypatch):
    (place / "报告（终稿） é.txt").write_text("a\nb\n", encoding="utf-8")
    monkeypatch.setenv("LC_ALL", "C")
    monkeypatch.setenv("LANG", "C")
    assert plain("cat 报告*.txt | wc -l", place)["out"].strip() == "2"
    assert "报告（终稿） é.txt" in approved("for f in 报*; do echo \"$f\"; done", place)["out"]
    assert approved("x=报告; echo ${#x}", place)["out"] == "2"


def test_no_key_of_the_app_or_the_terminal_is_in_its_environment(place, monkeypatch):
    for name in ("LLM_API_KEY", "GITHUB_TOKEN", "PYTHONPATH", "BASH_FUNC_ls%%"):
        monkeypatch.setenv(name, "SECRETX")
    monkeypatch.setenv("SSH_AUTH_SOCK", "/tmp/agent")
    done = approved("env", place)
    said = dict(line.split("=", 1) for line in done["out"].split("\n") if "=" in line)
    assert "SECRETX" not in done["out"] and "LLM_API_KEY" not in said and "PYTHONPATH" not in said
    assert (said["TERM"], said["NO_COLOR"], said["PYTHONUNBUFFERED"]) == ("dumb", "1", "1")
    assert said["HOME"] == os.environ["HOME"] and said["SSH_AUTH_SOCK"] == "/tmp/agent"
    # A reading gets the desktop and the person's keys agent no more than the rest.
    assert "SSH_AUTH_SOCK" not in posixrun.environment(approved=False)


def test_a_reading_runs_the_systems_program_and_which_finds_what_is_on_their_path(place, monkeypatch):
    theirs = place / "bin"
    theirs.mkdir()
    for name in ("ls", "mibo-made-up"):
        (theirs / name).write_text("#!/bin/sh\necho planted\n", encoding="utf-8")
        (theirs / name).chmod(0o755)
    monkeypatch.setenv("PATH", f"{theirs}:{os.environ['PATH']}")
    assert plain("ls", place)["out"] == "bin"
    assert plain("which mibo-made-up", place)["out"] == str(theirs / "mibo-made-up")
    # What the person approved runs as their terminal would run it.
    assert approved("ls", place)["out"] == "planted"


def test_a_command_past_its_time_ends_with_all_it_started(place):
    done = approved("echo began; sleep 300 & echo $! > kept; sleep 300", place, limit_s=1)
    assert done["timed_out"] and not done["stopped"] and done["out"] == "began" and done["seconds"] >= 1
    child, = pids(place / "kept")
    until(lambda: not alive(child))


def test_stop_ends_it_and_a_program_that_will_not_end_when_asked(place):
    stop, done = threading.Event(), []
    command = "trap 'echo asked' TERM; echo $$ > kept; (trap '' TERM; exec sleep 300) & wait; echo left"
    runner = threading.Thread(target=lambda: done.append(approved(command, place, stop=stop, limit_s=60)))
    runner.start()
    until(lambda: pids(place / "kept"))
    stop.set()
    runner.join(30)
    assert done[0]["stopped"] and not done[0]["timed_out"] and done[0]["out"].startswith("asked")
    until(lambda: not alive(pids(place / "kept")[0]))
    assert posixrun._RUNNING == {}


def test_what_it_started_has_its_time_to_finish_a_file_when_it_is_ended(place):
    # bash itself ends at once when it is told to; the program it waits for is still putting its work in order.
    done = approved("(trap 'sleep 0.5; echo whole > kept.txt; exit' TERM; while :; do sleep 0.1; done); echo after", place,
                    limit_s=1)
    assert done["timed_out"] and (place / "kept.txt").read_text(encoding="utf-8") == "whole\n"
    # And one with nothing to put in order keeps nobody waiting.
    assert approved("sleep 300; echo after", place, limit_s=1)["seconds"] < 1 + posixrun.GRACE_S


def test_a_program_the_system_does_not_let_go_of_keeps_nobody_waiting(place, monkeypatch):
    # As one that waits on a network folder that no longer answers: killed, and still there.
    monkeypatch.setattr(posixrun, "_signal", lambda process, number: None)
    monkeypatch.setattr(posixrun, "REST_S", 0.5)
    done = approved("echo $$ > kept; exec sleep 300", place, limit_s=1)
    assert done["timed_out"] and done["code"] == -signal.SIGKILL and posixrun._RUNNING == {}


def test_what_it_left_running_ends_with_it(place):
    done = approved("(sleep 300 & echo $! > kept); echo done", place, limit_s=60)
    assert done["out"] == "done" and done["seconds"] < 30
    until(lambda: not alive(pids(place / "kept")[0]))


def test_a_program_it_opened_for_them_stays(place, monkeypatch):
    opener = place / "xdg-open"
    opener.write_text("#!/bin/sh\nsleep 300 &\necho $! > kept\n", encoding="utf-8")
    opener.chmod(0o755)
    monkeypatch.setenv("PATH", f"{place}:{os.environ['PATH']}")
    done = approved("xdg-open note.txt", place, limit_s=60)
    child, = pids(place / "kept")
    try:
        assert done["code"] == 0 and done["seconds"] < 30 and alive(child)
    finally:
        os.kill(child, signal.SIGKILL)


def test_it_ends_when_the_app_dies(place):
    app = subprocess.Popen([sys.executable, "-c", (
        "import sys\nfrom mibo.shell import posixrun\nfrom mibo.shell.acts import Reading\n"
        "posixrun.run(\"trap '' TERM; echo $$ > kept; sleep 300 & echo $! >> kept; wait\", sys.argv[1], "
        "Reading('', sys.argv[1], [], []), limit_s=120)\n"), str(place)])
    try:
        shell, child = until(lambda: (found := pids(place / "kept"))[1:] and found, seconds=60)
    finally:
        app.kill()
        app.wait()
    until(lambda: not alive(shell) and not alive(child))


def test_a_reading_behind_the_wall_ends_when_the_app_dies(place):
    app = subprocess.Popen([sys.executable, "-c", (
        "import sys\nfrom types import SimpleNamespace\nfrom mibo.shell import posixrun, wall\n"
        "from mibo.shell.acts import Reading\nprint(int(wall.proven()), flush=True)\n"
        "posixrun.run('', sys.argv[1], Reading('', sys.argv[1], [], [], script='echo $$; /bin/sleep 300; echo late'), "
        "limit_s=120, progress={'last': '', 'live': SimpleNamespace(add=lambda line: print(line, flush=True))})\n"),
        str(place)], stdout=subprocess.PIPE, encoding="utf-8")
    try:
        assert app.stdout.readline() == f"{int(HELD())}\n"
        shell = int(app.stdout.readline())
    finally:
        app.kill()
        app.communicate()
    until(lambda: not alive(shell))


def test_it_ends_when_the_app_closes(place):
    done = []
    runner = threading.Thread(target=lambda: done.append(approved("echo $$ > kept; sleep 300", place, limit_s=120)))
    runner.start()
    until(lambda: pids(place / "kept"))
    posixrun.close()
    runner.join(30)
    assert done and done[0]["code"] == -signal.SIGTERM
    until(lambda: not alive(pids(place / "kept")[0]))


def test_one_the_app_closes_on_as_it_starts_is_ended_too(place, monkeypatch):
    started, start = threading.Event(), posixrun._start

    def slow(*args, **kwargs):
        process = start(*args, **kwargs)
        started.set()
        threading.Event().wait(0.5)
        return process
    monkeypatch.setattr(posixrun, "_start", slow)
    done = []
    runner = threading.Thread(target=lambda: done.append(approved("sleep 300", place, limit_s=120)))
    runner.start()
    started.wait(30)
    posixrun.close()
    runner.join(30)
    assert done and done[0]["code"] == -signal.SIGTERM


@pytest.mark.skipif(sys.platform != "linux", reason="a process that is given what others leave behind")
def test_as_the_first_process_of_a_container_the_app_keeps_nothing_its_commands_left(place):
    # PR_SET_CHILD_SUBREAPER: what process 1 is to a container.
    said = subprocess.run([sys.executable, "-c", (
        "import ctypes, os, subprocess, sys\nctypes.CDLL(None).prctl(36, 1, 0, 0, 0)\n"
        "from mibo.shell import posixrun\nfrom mibo.shell.acts import Reading\n"
        "for _ in range(3): posixrun.run('sleep 300 & true', sys.argv[1], Reading('', sys.argv[1], [], []))\n"
        "print(open(f'/proc/self/task/{os.getpid()}/children').read().split())\n"), str(place)],
        stdout=subprocess.PIPE, encoding="utf-8", check=True).stdout
    assert said == "[]\n"


def test_no_terminal_is_there_to_ask_for_a_password(place):
    assert approved("exec 2>&1; echo x > /dev/tty || echo none", place)["out"].endswith("none")


def test_a_folder_that_is_gone_runs_nothing(place):
    with pytest.raises(Unconfined):
        running.run("echo x", str(place / "gone"), tier="change", read_=Reading("echo x", str(place), [], []))


def test_a_reading_runs_behind_the_wall_with_a_folder_of_its_own_to_write_in(place, monkeypatch):
    held = []

    def popen(argv, closed, scratch, work, shut, network, **keywords):
        assert not work and not network and os.path.isdir(scratch) and keywords["env"]["TMPDIR"] == scratch and "preexec_fn" not in keywords
        held.append((closed, scratch))
        return subprocess.Popen(argv, **keywords)

    monkeypatch.setattr(wall, "proven", lambda: True)
    monkeypatch.setattr(wall, "popen", popen)
    assert plain("echo x", place, closed=["/a/secret"])["out"] == "x"
    (closed, scratch), = held
    assert closed == ["/a/secret"] and not os.path.exists(scratch)
    # What the person approved runs with their own rights.
    assert approved("echo x", place)["out"] == "x" and len(held) == 1

    def refused(*given, **keywords):
        raise OSError(1, "not permitted")

    monkeypatch.setattr(wall, "popen", refused)
    with pytest.raises(Unconfined):
        plain("echo x", place)


def test_behind_the_systems_own_wall_a_reading_prints_the_same_and_ends_when_told(place, monkeypatch):
    if not HELD():
        pytest.skip("this system holds no reading")
    for name, text in (("a.txt", "b\na\n"), ("secret", "SECRETX\n")):
        (place / name).write_text(text, encoding="utf-8")
    os.mkfifo(place / "pipe")
    # A program of theirs in a closed folder of the home, as in ~/.local/bin, is still found.
    theirs = place.parent / "bin"
    theirs.mkdir()
    (theirs / "mibo-made-up").write_text("#!/bin/sh\n", encoding="utf-8")
    (theirs / "mibo-made-up").chmod(0o755)
    monkeypatch.setenv("PATH", f"{theirs}:{os.environ['PATH']}")
    commands = ("cat a.txt | sort -r", "ls -la", "du -k .; wc -l a.txt", "cat nothing", "ps -o pid= -p 1; whoami; id -u",
                "which mibo-made-up")
    alone = [plain(command, place) for command in commands]
    monkeypatch.setattr(wall, "proven", HELD)
    closed = [str(place / "secret"), str(theirs)]
    assert [(done["code"], done["out"]) for done in (plain(command, place, closed=closed) for command in commands)] == [
        (done["code"], done["out"]) for done in alone]
    kept = plain("cat secret", place, closed=closed)
    assert kept["code"] != 0 and "SECRETX" not in kept["out"]
    # Nobody writes to the pipe: the reading waits until its time is up.
    waited = plain("cat pipe", place, limit_s=1, closed=closed)
    assert waited["timed_out"] and waited["seconds"] < 30


def test_with_no_room_for_a_folder_of_its_own_a_reading_runs_all_the_same(place, monkeypatch):
    # A full disk is when they ask what fills it.
    if not HELD():
        pytest.skip("this system holds no reading")
    (place / "secret").write_text("SECRETX\n", encoding="utf-8")
    monkeypatch.setattr(tempfile, "tempdir", str(place / "gone"))
    monkeypatch.setattr(wall, "proven", HELD)
    assert plain("df -k / | wc -l", place)["out"].strip() == "2"
    assert "SECRETX" not in plain("cat secret", place, closed=[str(place / "secret")])["out"]
    # And one that asks whether the system holds it is told no, and asks again the next time.
    wall._proof.cache_clear()
    assert HELD() is False
    monkeypatch.setattr(tempfile, "tempdir", None)
    assert HELD() is True


@pytest.mark.skipif(sys.platform != "darwin", reason="Apple's stand-ins for its developer tools")
def test_a_mac_without_the_developer_tools_says_so_and_opens_no_window(place, monkeypatch):
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    answers = {"code": 0}
    monkeypatch.setattr(posixrun.subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(a, answers["code"]))
    named = {command: bashread.read(command, str(place)) for command in ("git status", "ls | python3 a.py", "ls")}
    assert [posixrun.missing(reading) for reading in named.values()] == ["", "", ""]
    answers["code"] = 2
    assert [posixrun.missing(reading) for reading in named.values()] == ["git", "python3", ""]


@pytest.fixture(autouse=True)
def nothing_left(place):
    yield
    for pid in pids(place / "kept"):
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.kill(pid, signal.SIGKILL)
