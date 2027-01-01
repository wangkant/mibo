"""Commands still running at their time limit, which go on in the background as jobs instead of being ended: as Claude
Code's Bash keeps a command it was told to run in the background, read with TaskOutput and stopped with TaskStop; as Codex's
unified exec keeps a command's session once its yield time passes; and as dsh's tool-pwsh and tool-bash move a command that
outlives its timeout into the job roster (promoteOnTimeout), read with job_output and stopped with job_kill (MIT, see
NOTICE).

A job stays under the limits, the wall and the token it was started with (run.py, posixrun.py), and ends at the longest
run of the set under way, when the model or the person stops it, with its chat or conversation when that is deleted
(`forget`), and with the app. Its end is told to the model once:
in the turn under way at its next step, or else at its chat's next turn (shell/tool.py)."""
from __future__ import annotations

import itertools
import threading
import time
from collections.abc import Callable

from mibo.shell.output import OUTPUT_HEAD, OUTPUT_TAIL, Live

# How many may run at once, as Codex's MAX_UNIFIED_EXEC_PROCESSES; past it a command is ended at its limit as before.
MOST = 64
# A notice carries the output the model has not read when it is no longer than this, as dsh's inlineOutputBytes.
INLINE_CHARS = 2048
# Characters of new output one read gives, its end when there is more: a command's own result keeps as much.
READ_CHARS = OUTPUT_HEAD + OUTPUT_TAIL
# How long a read may wait for a job to end, as dsh's maxWaitTimeoutMs and Claude Code's TaskOutput timeout.
WAIT_MAX_S = 600
# How long a stop waits for the job to end before it answers.
STOP_WAIT_S = 10
# Jobs that ended, kept for the panel and a late read [own choice].
ENDED_KEPT = 20


class Job:
    """One command that may move to the background: made before it runs, numbered once it has moved."""

    def __init__(self, command: str, cwd: str, conversation: str, turn: str, lang: str, live: Live, stop: threading.Event,
                 longest_s: float, moved: Callable[[], None], clipboard: bool = False):
        self.command, self.cwd, self.conversation, self.turn, self.lang = command, cwd, conversation, turn, lang
        self.live, self.stop, self.longest_s, self._moved = live, stop, longest_s, moved
        # It reads the clipboard: what it prints is outside material (safety/crossing.py CLIPBOARD).
        self.clipboard = clipboard
        self.id = ""
        self.began = time.time()
        # The model's place in its output (dsh's consuming cursor): the number of the last line it was given.
        self.read = 0
        # Who stopped it: "model", "person" or "app".
        self.by = ""
        # Set once its process has ended, then once the app has listed what it did (`outcome`).
        self.exited = threading.Event()
        self.outcome: dict | None = None
        self.ended_at = 0.0
        # Its end was given to the model: by a notice, a read after it ended, or the model's own stop.
        self.told = False
        # Its chat, or the conversation it ran in, was deleted: nothing of it is listed or told (`forget`).
        self.gone = False

    def move(self) -> float:
        """Called by the runner at the time limit: the command goes on in the background, ended at the returned limit,
        counted from its start as the first was."""
        self._moved()
        return self.longest_s

    def running(self) -> bool:
        return not self.exited.is_set()

    def new_output(self) -> str:
        """What it printed since the model's last read, to READ_CHARS, and the model's place moved to its end."""
        count, lines = self.live.since(self.read)
        missed = count - self.read - len(lines)
        self.read = count
        text = "\n".join(lines)
        if len(text) > READ_CHARS:
            text, missed = text[-READ_CHARS:].split("\n", 1)[-1], missed + text[:-READ_CHARS].count("\n") + 1
        return (f"[... {missed} lines left out ...]\n" if missed > 0 else "") + text

    def state(self) -> str:
        """running (until what it did is listed), stopped, limit (ended at the longest run) or ended."""
        if self.outcome is None:
            return "running"
        done = self.outcome
        return "stopped" if self.by or done.get("stopped") else "limit" if done.get("timed_out") else "ended"

    def row(self) -> dict:
        """The job as the panel and the model's list show it."""
        done = self.outcome or {}
        return {"id": self.id, "command": self.command, "cwd": self.cwd, "conversation": self.conversation, "turn": self.turn,
                "lang": self.lang, "state": self.state(), "by": self.by, "code": done.get("code"), "clipboard": self.clipboard,
                "seconds": round((self.ended_at or time.time()) - self.began)}


_LOCK = threading.Lock()
_JOBS: dict[str, Job] = {}
_NUMBERS = itertools.count(1)


def room() -> bool:
    """Whether one more may move to the background."""
    with _LOCK:
        return sum(job.running() for job in _JOBS.values()) < MOST


def add(job: Job) -> None:
    """A job that moved, numbered; of those that ended, the oldest past ENDED_KEPT go."""
    with _LOCK:
        job.id = str(next(_NUMBERS))
        _JOBS[job.id] = job
        ended = [key for key, one in _JOBS.items() if not one.running()]
        for key in ended[:max(len(ended) - ENDED_KEPT, 0)]:
            del _JOBS[key]


def get(ident: str, conversation: str | None = None) -> Job | None:
    """The job numbered `ident`, of `conversation` when one is given: a chat reads and stops its own."""
    job = _JOBS.get(str(ident).strip().lstrip("#"))
    return job if job is not None and conversation in (None, job.conversation) else None


def listed(conversation: str | None = None) -> list[Job]:
    with _LOCK:
        return [job for job in _JOBS.values() if conversation in (None, job.conversation)]


def ended(job: Job, outcome: dict) -> None:
    """What the app found the job did once it ended (shell/panel.py)."""
    job.outcome, job.ended_at = outcome, time.time()


def untold(conversation: str) -> list[Job]:
    """The chat's jobs whose end the model was not given yet, marked as given now."""
    with _LOCK:
        found = [job for job in _JOBS.values() if job.conversation == conversation and job.outcome is not None and not job.told]
        for job in found:
            job.told = True
        return found


def stop(job: Job, by: str) -> None:
    """Ends the job and all it started, as a stop of the turn ends a command; the model's own stop is told by its answer."""
    if job.running():
        job.by = job.by or by
        job.told = job.told or by == "model"
        job.stop.set()


def forget(gone: Callable[[Job], bool]) -> None:
    """The jobs that are `gone` with a deleted chat or conversation end and leave the list unlisted and untold, as dsh
    ends an owner's jobs when the owner goes and skips the notices nobody is left to read."""
    with _LOCK:
        found = [job for job in _JOBS.values() if gone(job)]
        for job in found:
            del _JOBS[job.id]
    for job in found:
        job.gone = True
        stop(job, "app")
    for job in found:
        job.exited.wait(STOP_WAIT_S)


def close() -> None:
    """Ends every job: the app is closing. What one did that was not listed yet waits aside for the next start
    (checkpoint.recover)."""
    for job in listed():
        stop(job, "app")
    for job in listed():
        job.exited.wait(STOP_WAIT_S)
    with _LOCK:
        _JOBS.clear()
