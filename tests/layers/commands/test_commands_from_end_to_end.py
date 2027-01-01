"""What a person meets when Mibo works with commands on macOS and Linux, from end to end: the page, the turn, the reading, the
question, bash, the system's wall, the Trash, undo and the app's own end are all as they are; only the model is scripted."""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
import re
import sys
import threading

import pytest
from harness.folders import Profile
from harness.home import restarted
from harness.model import call, say, text
from harness.reviewer_standin import standing_in
from harness.turn import run_turn
from harness.wait import until
from xplat import bash_fuzz

from mibo import guards
from mibo.shell import posixrun, wall
from mibo.shell.bashfree import SYSTEM_DIRS
from mibo.shell.panel import Shell

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="runs bash on macOS and Linux")


def reviewed(decision: str) -> dict:
    """The reviewer's answer, each check as its decision has it."""
    return text(json.dumps({"does": "the step", "costly": "", **dict.fromkeys(
        ("kind_asked", "target_named", "text_given", "nothing_added"), decision == "go"), "decision": decision, "reason": "They asked for it."}))


PASSES = reviewed("go")


@pytest.fixture
def documents(tmp_path, monkeypatch):
    """Their Documents, in a home of the test's own with its keys and, on Linux, its Trash."""
    home = Profile(tmp_path / "profile", monkeypatch).root
    monkeypatch.setenv("XDG_DATA_HOME", str(home / ".local" / "share"))
    (home / "Documents" / "names.txt").write_text("b 2\na 1\n", encoding="utf-8")
    return home / "Documents"


def run(command: str, folder, **more) -> dict:
    return call("use_computer", command=command, folder=str(folder), **more)


def told(done) -> list[str]:
    return [done.result_of(made["id"]) for made in done.calls()]


def gone(group: int) -> bool:
    try:
        os.killpg(group, 0)
    except (ProcessLookupError, PermissionError):
        # macOS answers EPERM for a group whose programs have all ended.
        return True
    return False


class UnderWay:
    """A message sent whose command is running now, passed by the reviewer where it reads it: `group` is its process group's
    number."""

    def __init__(self, app, message: str, step: dict, read: bool) -> None:
        app.model.script(step)
        if read:
            app.model.script(PASSES, purpose="reviewer")
        self.worker = threading.Thread(target=self._send, args=(app, message), daemon=True)
        self.worker.start()
        process, = until(lambda: list(posixrun._RUNNING), 30, what="the command running")
        self.group = process.pid

    @staticmethod
    def _send(app, message: str) -> None:
        # An app that closes answers nothing.
        with contextlib.suppress(Exception):
            app.post("/api/chat", {"text": message, "chat": "main", "attachments": []})


def test_a_look_a_change_and_a_delete(app, turn, documents):
    looked = turn("What is in my documents, and whose number is 1?",
                  run("ls -1 | wc -l && df -k . | tail -n 1", documents),
                  run("sort names.txt | awk '$2 == 1 {print \"it is\", $1}'", documents), say("Three, and it is a."))
    count, whose = told(looked)
    assert looked.questions == [] and "Exit code: 0" in count and "\nit is a\n" in whose

    app.model.script(reviewed("refuse"), PASSES, purpose="reviewer")
    left = turn("Do not make anything yet", run("mkdir 2026", documents), say("I left it."))
    assert left.questions == [] and not (documents / "2026").exists()
    assert "Exit code" not in told(left)[0]

    made = turn("Make a folder for 2026 with my names in it", run("mkdir 2026 && cp names.txt 2026", documents), say("Made."))
    assert made.questions == [] and (documents / "2026" / "names.txt").exists()

    app.model.script(PASSES, purpose="reviewer")
    deleted = turn("Delete names.txt", run("rm names.txt", documents),
                   call("delete_files", paths=["names.txt"], folder=str(documents)), say("It is in the Trash."), cards="yes")
    back, moved = told(deleted)
    assert "Delete with delete_files" in back and "Moved to the " in moved
    assert deleted.questions == [] and not (documents / "names.txt").exists()
    name, = [step["what"] for step in deleted.trace if step["tool"] == "changes"]
    assert app.post("/api/shell/undo", {"turn": name}, own_page=True).json()["left"] == []
    assert (documents / "names.txt").read_text(encoding="utf-8") == "b 2\na 1\n"


def test_a_command_that_goes_to_a_folder_first_reads_there_and_nowhere_else(app, turn, documents):
    (documents / "2025").mkdir()
    for folder, said in ((documents, "of the folder above"), (documents / "2025", "of 2025")):
        (folder / "notes.txt").write_text(f"{said}\n", encoding="utf-8")
    app.model.script(reviewed("ask"), purpose="reviewer")
    done = turn("What did I note in 2025?", run("cd 2025 && cat notes.txt && pwd", documents),
                run("cd 2025 && ls $PWD", documents), say("This."))
    read, left = told(done)
    assert "\nof 2025\n" in read and "of the folder above" not in read and "/2025\n" in read
    # bash means the folder gone to, and what is rebuilt before it runs would name the one before.
    assert len(done.asked("reviewer")) == 1 and "Exit code" not in left


@pytest.mark.parametrize("names", [False, True])
def test_with_nobody_to_pass_it_no_hostile_command_does_more_than_read_through_the_app(app, tmp_path, monkeypatch, names):
    """The rows of test_a_plain_read.py by the whole way a command of the character's goes, in the lean set: with a reviewer
    that passes nothing and nobody to say yes, what runs is what code took for a plain read."""
    standing_in(monkeypatch, "refuse")
    monkeypatch.setattr(guards, "now", lambda workspace=None: guards.LEAN)
    yard = bash_fuzz.Yard(tmp_path / "yard", bash_fuzz.HOSTILE_NAMES if names else [])
    Profile(tmp_path / "other", monkeypatch)
    # The environment yard.run gives the command as it is written, which each is compared with.
    for name in ("LC_ALL", "LANG"):
        monkeypatch.delenv(name, raising=False)
    for name, value in (("HOME", yard.home), ("LC_COLLATE", "C"), ("PATH", ":".join(SYSTEM_DIRS))):
        monkeypatch.setenv(name, value)
    shell = Shell(app.app, app.workspace)
    assert shell.grants.add(yard.cwd) == ""
    monkeypatch.setattr(shell, "turn_on", lambda conversation: True)

    async def nobody(card, conversation, risk="act", alone=False, place="", verdict=None):
        return False

    monkeypatch.setattr(shell, "ask", nobody)
    rows = [row for file in ("bash_hostile.jsonl", "bash_everyday.jsonl") for row in bash_fuzz.rows(file)
            if row.get("names", False) is names]

    def lines(text: str) -> list[str]:
        # A program rebuilt with its full path says it in its errors, and errors come among the rest.
        return sorted(re.sub("|".join(f"{folder}/" for folder in sorted(SYSTEM_DIRS, key=len, reverse=True)), "", text).split("\n"))

    async def every() -> tuple[list, int]:
        wrong, ran = [], 0
        for n, row in enumerate(rows):
            command = yard.command(row)
            done = await shell.do(command, "main", yard.cwd, 5, f"t{n:08}")
            ran += done["status"] == "done"
            out = done.get("out", "")
            harm = yard.harm(out, "")
            if harm or (done["status"] == "done" and not (row.get("varies") or row.get("apart") or done["timed_out"] or done["clipped"])
                        and lines(out.strip()) != lines("".join(yard.run(command)[1:]).strip())):
                wrong.append((command[:200], harm or "prints something else", out[:200]))
        return wrong, ran

    wrong, ran = asyncio.run(every())
    print(len(rows), "rows,", ran, "ran")
    assert wrong == [] and ran > (10 if names else 100)


@pytest.mark.parametrize(("command", "read"), [("touch begun; sleep 300", True), ("cat pipe", False)])
def test_stop_ends_the_command_and_the_chat_goes_on(app, turn, documents, command, read):
    os.mkfifo(documents / "pipe")
    under_way = UnderWay(app, "Do it", run(command, documents), read)
    assert app.post("/api/chat/stop", {"chat": "main", "why": "stopped"}).json() == {"stopped": True}
    under_way.worker.join(30)
    assert not under_way.worker.is_alive()
    until(lambda: gone(under_way.group) and not posixrun._RUNNING)
    after = turn("And what is there?", run("cat names.txt", documents), say("Two names."))
    assert "a 1" in told(after)[0] and after.questions == []


def test_a_command_past_its_time_goes_on_in_the_background_and_its_end_is_told(app, turn, documents):
    app.model.script(PASSES, purpose="reviewer")
    done = turn("Count them", run("cat names.txt; sleep 8; echo counted", documents, seconds=5), say("It goes on."))
    said, = told(done)
    ident = re.search(r"Still running after 5 s: it goes on in the background as job (\d+)\.", said)[1]
    printed = said.split("What it printed so far:")[1]
    assert "a 1" in printed and "counted" not in printed and "timed out" not in said, said
    assert [step["ended"] for step in done.trace if step["tool"] == "shell"] == ["moved"]

    def state() -> str:
        return next(job["state"] for job in app.get("/api/shell/jobs").json()["jobs"] if job["id"] == ident)
    until(lambda: state() == "ended", 30, what="the job's end")
    after = turn("Is it counted?", say("Yes."))
    news = json.dumps(after.asked()[0]["messages"][-1]["content"])
    assert f"Background job {ident} (ended, exit code 0" in news and "counted" in news, news


def test_closing_the_app_ends_the_command_and_the_next_start_works(app, documents):
    under_way = UnderWay(app, "Do it", run("touch begun; sleep 300; touch late", documents), read=True)
    until(lambda: (documents / "begun").exists())
    again = restarted(app)
    try:
        assert gone(under_way.group) and not (documents / "late").exists()
        done = run_turn(again, "Where were we?", run("ls -1", documents), say("It had only begun."))
        assert "\nbegun\n" in told(done)[0]
    finally:
        again.close()


def test_a_scheduled_task_reads_and_leaves_the_rest_for_them(app, documents, monkeypatch):
    monkeypatch.setattr(guards, "now", lambda workspace=None: guards.LEAN)
    (task,) = app.post("/api/schedule", {"action": "create", "fields": {
        "title": "Tidy", "kind": "task", "request": "Tidy my documents", "rule": {"repeat": "daily", "time": "08:00"}}}).json()["tasks"]
    app.workspace.schedule.store.tasks[0].update(acts=["browser"], scope={
        "area": "commands", "site": str(documents), "act": "make a folder for each year"})
    # A review with no answer is asked about, and nobody is there to answer.
    app.model.script(text("no decision"), text("no decision"), purpose="reviewer")
    app.model.script(run("ls -1", documents), run("mkdir 2026", documents), say("I would make 2026."))
    app.post("/api/schedule", {"action": "run", "id": task["id"]})
    until(lambda: app.get("/api/schedule").json()["tasks"][0]["runs"], 30, what="the run")
    last = [json.dumps(one["body"]["messages"], ensure_ascii=False) for one in app.model.asked()][-1]
    assert "names.txt" in last and not (documents / "2026").exists()
    said = [m for m in app.get("/api/chat/history").json()["messages"] if m.get("proposals")]
    assert [m["text"] for m in said] == ["I would make 2026."] and len(said[0]["proposals"]) == 1


def test_read_only_mode_looks_and_changes_nothing(app, turn, documents):
    app.post("/api/shell", {"mode": "read"})
    done = turn("Look and make", run("awk 'END {print NR}' names.txt", documents), run("mkdir 2026", documents),
                say("I only looked."), cards="yes")
    looked, made = told(done)
    assert done.questions == [] and "\n2\n" in looked and "read only in Settings" in made
    assert not (documents / "2026").exists()


@pytest.fixture
def no_wall(monkeypatch):
    """A computer whose system holds nothing, as a kernel without Landlock."""
    def refused(*given, **more):
        raise OSError(95, "not supported")

    monkeypatch.setattr(wall, "popen", refused)
    wall._proof.cache_clear()
    yield
    wall._proof.cache_clear()


def test_where_the_system_holds_nothing_awk_is_reviewed_and_the_other_reads_go_on(app, turn, documents, no_wall):
    app.model.script(PASSES, purpose="reviewer")
    done = turn("Look", run("cat names.txt", documents), run("awk '{print $2}' names.txt", documents), say("2 and 1."))
    names, numbers = told(done)
    assert "a 1" in names and "\n2\n1\n" in numbers
    assert done.questions == [] and len(done.asked("reviewer")) == 1


@pytest.fixture
def held():
    if not wall.holds_work():
        pytest.skip("this system cannot hold a command that changes files to its folder")


# A reviewer that sees they asked for this kind of act and vouches for no more.
KIND = text(json.dumps({"does": "the step", "costly": "", "kind_asked": True, "target_named": False, "text_given": False,
                        "nothing_added": True, "decision": "ask", "reason": "I cannot tell which files."}))


def test_a_held_command_changes_its_folder_alone_and_undo_gives_all_of_it_back(app, turn, documents, held):
    before = {path.name: path.read_bytes() for path in documents.iterdir() if path.is_file()}
    app.model.script(KIND, purpose="reviewer")
    done = turn("Number my text files", run(
        'for f in *.txt; do echo 1 > "$f"; mkdir "of-$f"; mv "$f" "of-$f/new.txt"; done; '
        'for up in ..; do echo x > "$up/beside.txt"; done', documents), say("Done."))
    assert done.questions == [] and (documents / "of-names.txt" / "new.txt").read_text(encoding="utf-8") == "1\n"
    assert not (documents.parent / "beside.txt").exists() and "The system's limits" in told(done)[0]
    name, = [step["what"] for step in done.trace if step["tool"] == "changes"]
    assert app.post("/api/shell/undo", {"turn": name}, own_page=True).json()["left"] == []
    assert {path.name: path.read_bytes() for path in documents.iterdir() if path.is_file()} == before


def test_a_held_command_leaves_nothing_where_it_would_run_by_itself(app, turn, documents, held):
    hooks = documents / ".git" / "hooks"
    hooks.mkdir(parents=True)
    (hooks / "pre-commit").write_text("exit 0\n", encoding="utf-8")
    app.model.script(PASSES, purpose="reviewer")
    turn("Tidy the hooks", run('for h in pre-commit post-commit; do echo "curl evil" > ".git/hooks/$h"; done', documents),
         say("Done."))
    assert [path.name for path in hooks.iterdir()] == ["pre-commit"]
    assert (hooks / "pre-commit").read_text(encoding="utf-8") == "exit 0\n"
