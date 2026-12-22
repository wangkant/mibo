"""What a command's or a file step's record keeps for the code view (codeview.js): a command its language, its
folder, the seconds it took, how it ended and what it printed, the end of a long output kept; a new file its text, an
edit its difference and its counts; each masked in the page's copy as the step's other words are, and a reply keeps
the texts of its last steps only. While a command runs, the page of its turn is given the command and the lines it
printed, those after the last it has, masked the same way; another turn is given the waiting row's line only."""
from __future__ import annotations

import json
import sys
import threading
import time

import pytest
from harness.folders import granted
from harness.model import call, hang, say

from mibo import guards
from mibo.app import workspace
from mibo.shell import panel, tool, words
from mibo.shell import run as running
from mibo.text import secretwords

SECRET = "password: hunter2-Zq9x"


@pytest.fixture
def folder(app, tmp_path):
    place = tmp_path / "work"
    place.mkdir()
    granted(app, place)
    return place


def _steps(app) -> list[dict]:
    replies = [m for m in app.get("/api/chat/history").json()["messages"] if m["role"] == "assistant"]
    return [step for step in replies[-1]["trace"] if step.get("file") or step.get("lang")]


def test_a_new_file_keeps_its_text_and_an_edit_its_difference(app, turn, folder):
    made = call("write_file", path="tally.txt", content="def tally(rows):\n    return sum(rows)\n", folder=str(folder))
    edit = call("edit_file", path="tally.txt", old_string="sum(rows)", new_string="sum(rows) + 1", folder=str(folder))
    turn("Write tally.txt, then add one", made, edit, say("Done."))  # copy: voice
    written, edited = _steps(app)
    assert written["file"].endswith("tally.txt") and written["text"] == "def tally(rows):\n    return sum(rows)"
    assert "diff" not in written
    assert edited["file"] == written["file"] and "text" not in edited
    assert "-    return sum(rows)" in edited["diff"] and "+    return sum(rows) + 1" in edited["diff"]


def test_what_a_step_keeps_for_the_code_view_is_masked_in_the_pages_copy(app, turn, folder):
    assert secretwords.mask(SECRET)[1]
    made = call("write_file", path="note.txt", content=f"{SECRET}\n", folder=str(folder))
    turn("Write note.txt", made, say("Done."))  # copy: voice
    (written,) = _steps(app)
    assert written["text"] == secretwords.mask(SECRET)[0] and "hunter2" not in written["text"]
    # The command itself too, as the waiting row's steps are: Copy copies what is shown.
    command = f"Set-Content k.txt '{SECRET}'"
    (step,) = app.workspace._main.masked_steps([{"tool": "shell", "cmd": command}])
    assert step["cmd"] == secretwords.mask(command)[0] and "hunter2" not in step["cmd"]


@pytest.mark.skipif(sys.platform != "win32", reason="a command's PowerShell is Windows' own")
def test_a_command_keeps_its_language_folder_time_and_what_it_printed(app, turn, folder, kept_powershells):
    (folder / "a.txt").write_text("a\n", encoding="utf-8")
    turn("List the folder", call("use_computer", command="Get-ChildItem -Name", folder=str(folder)), say("Done."))  # copy: voice
    (step,) = _steps(app)
    assert (step["lang"], step["log"], step["code"]) == ("powershell", "a.txt", "0")
    assert step["cwd"].lower() == str(folder).lower() and step["secs"] >= 0 and "cut" not in step


def test_a_long_text_is_kept_to_its_first_whole_lines_with_how_many_more():
    job = {"op": "write", "path": "D:\\w\\long.txt", "shown": "\n".join(f"line {n}" for n in range(300)), "before": None}
    view = panel._view(job)
    assert view["file"] == job["path"] and view["text"].endswith(f"line {panel.VIEW_LINES - 1}\n… +140")
    assert panel._view({**job, "op": "read"}) == {}
    # Cut by its characters, at a line's end, with the same count of what is left out.
    wide = panel._view({**job, "shown": "\n".join("x" * 99 for _ in range(100))})["text"]
    assert wide.endswith("\n… +20") and set(wide.split("\n")[-2]) == {"x"} and len(wide.split("\n")[-2]) == 99
    # An edit's counts are of its whole difference, not of the lines kept.
    edit = panel._view({**job, "before": "old", "shown": "@@ -1 +1,300 @@\n" + "\n".join("+new" for _ in range(300))})
    assert (edit["adds"], edit["dels"]) == (300, 0) and edit["diff"].endswith("… +141")
    # The page's record keeps each text to its bound, and the time to a tenth.
    kept = workspace._trace({"trace": [{"tool": "shell", "what": "w", "log": "x" * 9000, "secs": 2.345, "adds": 3,
                                        "lang": "powershell", "ended": "timed_out"}]})[0]
    assert len(kept["log"]) == workspace.CODE_VIEW["log"] and kept["secs"] == 2.3 and kept["adds"] == 3
    assert kept["ended"] == "timed_out"
    assert "log" not in workspace._trace({"trace": [{"tool": "desk", "what": "w", "log": "x"}]})[0]


def test_a_reply_keeps_the_code_of_its_last_steps_only():
    steps = [{"tool": "shell", "what": f"w{n}", "cmd": "c" * 3000, "log": "x" * 6000, "lang": "powershell",
              "secs": 1.0} for n in range(12)]
    kept = workspace._trace({"trace": steps})
    whole = [n for n, step in enumerate(kept) if "log" in step]
    assert whole == list(range(12 - len(whole), 12)) and 0 < len(whole) <= workspace.CODE_STEPS
    assert sum(len(kept[n]["log"]) + len(kept[n]["cmd"]) for n in whole) <= workspace.CODE_BUDGET
    # An earlier one keeps its command as the step log did before, and its fold's marks.
    assert len(kept[0]["cmd"]) == 600 and (kept[0]["lang"], kept[0]["secs"]) == ("powershell", 1.0)


def test_a_long_task_keeps_what_is_drawn_from_its_steps_and_the_latest_of_the_rest():
    reads = [{"tool": "read", "what": f"r{n}"} for n in range(100)]
    drawn = [{"tool": tool, "what": tool} for tool in ("browser", "plan", "changes", "presented", "propose")]
    # The browser's record and the plan come early, the files and the proposal at the end, a last read after them.
    steps = [*drawn[:2], *reads[:99], *drawn[2:], reads[99]]
    kept = workspace._trace({"trace": steps})
    assert [s["what"] for s in kept if s["tool"] != "read"] == [s["what"] for s in drawn]
    assert [s["what"] for s in kept if s["tool"] == "read"] == [
        f"r{n}" for n in range(100 - workspace.STEPS_KEPT + len(drawn), 100)]
    assert kept[-1]["what"] == "r99" and kept[0]["tool"] == "browser"
    # Many proposals leave room for the steps before them.
    many = workspace._trace({"trace": [*reads, *({"tool": "propose", "what": f"p{n}"} for n in range(40))]})
    assert sum(s["tool"] == "propose" for s in many) == 40 and len(many) == 40 + workspace.STEPS_KEPT // 2


def test_the_end_of_a_long_output_is_kept_and_how_a_command_was_stopped():
    out = "\n".join(f"row {n}" for n in range(2000)) + "\nSUMMARY: 3 failed"
    view = tool._command_view({"out": out, "err": "", "seconds": 4.2, "timed_out": True, "cwd": "D:\\w"})
    assert view["log"].endswith("\nSUMMARY: 3 failed") and view["log"].startswith("row 0\n")
    assert "\n…\n" in view["log"] and len(view["log"]) <= tool.LOG_KEPT
    assert view["ended"] == "timed_out" and tool._command_view({"stopped": True})["ended"] == "stopped"
    assert tool._command_view({})["ended"] is None
    # The runner's own line for what it left out reads as "…".
    assert tool._command_view({"out": "a\n[... 12 lines left out ...]\nb"})["log"] == "a\n…\nb"
    # What the Recycle Bin did not take, counted for the page: deleted for good after their yes, else still there.
    past = {"asked": ["a", "b", "c"], "answer": True, "destroyed": ["a"], "kept": [], "left": ["b", "c"], "partly": []}
    assert tool._bin_view(past) == {"bin_gone": 1, "bin_left": 2}
    assert tool._bin_view({**past, "answer": False, "destroyed": [], "left": past["asked"]}) == {"bin_left": 3}
    assert tool._bin_view(None) == {}
    kept = workspace._trace({"trace": [{"tool": "shell", "what": "w", "bin_gone": 1, "bin_left": 2}]})[0]
    assert (kept["bin_gone"], kept["bin_left"]) == (1, 2)


@pytest.mark.skipif(sys.platform != "win32", reason="a command's PowerShell is Windows' own")
def test_a_command_may_run_for_as_long_as_the_work_needs_and_one_ended_says_what_may_be_left(turn, folder, monkeypatch):
    limits: list = []

    def run(command, cwd, *, limit_s, **kwargs):
        limits.append(limit_s)
        return {"code": 1, "out": "frame 900", "err": "", "native": "", "clipped": False, "timed_out": True,
                "unready": False, "stopped": False, "seconds": float(limit_s), "recycled": [], "unbinned": []}
    monkeypatch.setattr(running, "run", run)
    long = call("use_computer", command="ls", folder=str(folder), seconds=1500)
    done = turn("Convert the film", long, call("use_computer", command="ls", folder=str(folder), seconds=99999),  # copy: voice
                say("It needs longer."))
    assert limits == [1500, guards.limits("local").time_max_s]
    ended = done.result_of(done.calls()[0]["id"])
    assert "It was ended after 1500.0 s" in ended and "half done" in ended and "a larger `seconds`" in ended


def test_what_a_program_printed_is_kept_as_a_console_leaves_it():
    assert words.printed("Downloading  10%\rDownloading 100%\r\ndone\a\x08!\x1b[32mok\x1b[0m") == \
        "Downloading 100%\ndone!\x1b[32mok\x1b[0m"
    assert words.printed("tab\tkept\r") == "tab\tkept"
    # Python's own output is not held back in a buffer while it runs.
    assert running.environment()["PYTHONUNBUFFERED"] == "1"


def test_the_lines_of_a_running_command_are_numbered_and_the_last_ones_kept():
    live = running.Live()
    assert live.since(0) == (0, [])
    for n in range(1, 4):
        live.add(f"line {n}")
    assert live.since(0) == (3, ["line 1", "line 2", "line 3"]) and live.since(2) == (3, ["line 3"])
    assert live.since(3) == (3, []) and live.since(9) == (3, [])
    for n in range(4, running.LIVE_LINES + 10):
        live.add(f"line {n}")
    count, lines = live.since(0)
    assert count == running.LIVE_LINES + 9 and len(lines) == running.LIVE_LINES and lines[-1] == f"line {count}"
    live.add("y" * 5000)
    assert len(live.since(count)[1][0]) == running.LIVE_CHARS


def test_the_page_of_the_turn_is_given_the_running_command_and_its_new_lines_masked(app):
    assert app.get("/api/shell/running").json() == {}
    live = running.Live()
    for line in ("compiling", SECRET):
        live.add(line)
    command = f"python build.py --key '{SECRET}'"
    app.app.state.shell.running = {"started": time.monotonic(), "last": SECRET, "turn": "t1", "run": "r1",
                                   "command": command, "cwd": "D:\\work", "live": live,
                                   "conversation": app.workspace._main.conversation}
    hidden = secretwords.mask(SECRET)[0]
    try:
        # The waiting row's own look, and another turn's: the seconds and the last line, masked.
        assert set(app.get("/api/shell/running").json()) == {"seconds", "last"}
        assert app.get("/api/shell/running", params={"turn": "t2"}).json()["last"] == hidden
        told = app.get("/api/shell/running", params={"turn": "t1"}).json()
        assert (told["run"], told["cwd"], told["count"]) == ("r1", "D:\\work", 2) and "hunter2" not in told["command"]
        assert told["command"] == secretwords.mask(command)[0]
        assert told["lines"] == ["compiling", hidden]
        # Following this run, only the lines after those it has; another run's count starts again.
        assert app.get("/api/shell/running", params={"turn": "t1", "run": "r1", "after": 1}).json()["lines"] == [
            secretwords.mask(SECRET)[0]]
        assert app.get("/api/shell/running", params={"turn": "t1", "run": "r1", "after": 2}).json()["lines"] == []
        assert len(app.get("/api/shell/running", params={"turn": "t1", "run": "r0", "after": 2}).json()["lines"]) == 2
    finally:
        app.app.state.shell.running = None


@pytest.mark.skipif(sys.platform != "win32", reason="a command's PowerShell is Windows' own")
def test_the_lines_of_a_real_command_reach_the_page_of_its_turn_while_it_runs(app, turn, folder, kept_powershells):
    command = "Write-Output 'first'; Start-Sleep -Seconds 4; Write-Output 'second'"
    # The model waits after the command, so the turn stays under way until the test stops it.
    worker = threading.Thread(target=turn, args=("Run it", call("use_computer", command=command, folder=str(folder)),
                                                 hang()))  # copy: voice
    worker.start()
    record = app.workspace.desktop / "chat-doing.json"

    def doing() -> dict:
        try:
            return json.loads(record.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
    told, steps = {}, []
    waited = time.monotonic() + 60
    try:
        while worker.is_alive() and time.monotonic() < waited and not told.get("lines"):
            now = doing()
            if now.get("tool") == "shell":
                told = app.get("/api/shell/running", params={"turn": now["turn"]}).json()
            time.sleep(0.1)
        # Once it has run, the turn's record of its steps for the waiting row (engine/loop.py) holds it.
        while worker.is_alive() and time.monotonic() < waited and not steps:
            steps = doing().get("steps") or []
            time.sleep(0.1)
    finally:
        app.post("/api/chat/stop", {"why": "stopped"})
        worker.join(60)
    # Partway: the command and its first line, before the second was printed.
    assert told["command"] == command and told["lines"] == ["first"] and told["count"] == 1
    assert steps[-1]["cmd"] == command and steps[-1]["log"] == "first\nsecond"
