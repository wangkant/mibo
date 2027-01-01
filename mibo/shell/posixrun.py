"""Running a command that was read and allowed, on macOS and Linux.

A command that only reads runs as it was rebuilt (bashfree.py), behind the system's wall where there is one (wall.py);
one that changes files may run behind the wall's second form, with only its folders open to change, and one that also
reaches the network behind that form with the network open; any other runs as it was shown, with the person's own rights. Each gets a bash of its own with no start-up file and an environment built
here, in a process group that ends with it, at its time limit, on Stop and with the app."""
from __future__ import annotations

import contextlib
import errno
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import typing
from collections.abc import Iterator, Sequence
from typing import IO

from mibo import guards as guardrails
from mibo.shell import wall
from mibo.shell.acts import Reading
from mibo.shell.bashtables import OPENERS
from mibo.shell.confine import Unconfined
from mibo.shell.jobs import Job
from mibo.shell.output import CUT, LINE_KEPT, TIME_LIMIT_S, Kept, hide_secret_names
from mibo.system import bash

if typing.TYPE_CHECKING:
    from mibo.shell import netproxy

# The sh around the command: it leaves a watcher in the command's group, which ends the group once the app's end of
# standard input is gone (the app died), then becomes the command's bash, with nothing on its own standard input. bash
# knows no child of its own there, so wait, jobs and $! are the command's. The watcher outlives a polite end, so the
# group's number stays the group's until the app has ended it; one line from the app lets the watcher go alone.
WATCHED = ('exec 3<&0 </dev/null; { trap "" TERM; read -r _ <&3 || kill -KILL 0; } >/dev/null 2>&1 & '
           'exec 3<&-; exec "$@"')
# How long an approved command, with all it started, has to end by itself once it is told to.
GRACE_S = 2.0
# How long a command that was killed is waited for, and what is left of its output once its group has ended; and once it
# opened a program that may keep the pipe.
REST_S = 5.0
OPENED_S = 1.0
TICK_S = 0.2
# Bytes enough for the characters kept of one line; the rest of it is left out as it is read, so output with no line end
# fills no memory and takes no time to look through.
LINE_MOST = 4 * LINE_KEPT
# Characters kept of the end of a longer line: a progress line's last state, a file's last words.
LINE_END = 1000
# The variables of this process a command gets, and those that only an approved one does: the desktop it may open a
# program on, and the person's ssh agent.
ENV_KEPT = ("HOME", "USER", "LOGNAME", "TMPDIR", "PATH", "LANG")
ENV_DESKTOP = ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS", "SSH_AUTH_SOCK")
# git's settings a command behind the wall gets none of: they hold sign-ins, or name files it may not read.
GIT_KEPT_OUT = ("credential.", "http.", "url.", "include.", "includeif.")
# What programs print when the wall refused them something, as Codex tells it by (codex-rs/core/src/exec.rs,
# is_likely_sandbox_denied), in English, which a command behind it is made to print: the errors themselves, node's names for
# them, and a name no server could be asked about.
REFUSED = re.compile(r"operation not permitted|permission denied|you don.t have permission|cannot write to file|cross-device link|"
                     r"the operation couldn.t be completed|\b(?:EPERM|EACCES|EXDEV|EAI_AGAIN|ENOTFOUND)\b|"
                     r"could(?: not|n.t) (?:resolve|connect)|name resolution|nodename nor servname|name or service not known|"
                     r"network is unreachable", re.IGNORECASE)
# How a program ends that cannot go on without what it was refused: 128 and the signal where bash tells of it.
CRASHED = {code for number in (signal.SIGABRT, signal.SIGSEGV, signal.SIGILL, signal.SIGFPE) for code in (-number, 128 + number)}
LIMIT = ("The system held this command: it could change only its own folder and connect to nothing, and the person's keys and "
         "other programs' data were closed to it. That it failed, or what it printed, may come from that and not from a mistake in "
         "the command.")
LIMIT_ONLINE = ("The system held this command: it could change only its own folder, and the person's keys and other programs' "
                "data were closed to it, though it could connect. That it failed, or what it printed, may come from that and not "
                "from a mistake in the command.")
LIMIT_FILTERED = ("The system held this command: it could change only its own folder, and the person's keys and other programs' "
                  "data were closed to it. It could connect only through the app's network filter, which refuses a site set to "
                  "Never allow, a private address and a host the review did not pass. That it failed, or what it printed, may "
                  "come from that and not from a mistake in the command.")
# One every system of the two has.
UTF8 = "en_US.UTF-8" if sys.platform == "darwin" else "C.UTF-8"
# One of the names Apple's stand-in for its developer tools has in /usr/bin.
STAND_IN = "/usr/bin/git"


def root() -> bool:
    """This app itself runs as root, which a command would inherit."""
    return sys.platform != "win32" and os.geteuid() == 0


def environment(approved: bool, scratch: str = "") -> dict[str, str]:
    """The environment a command gets, built and never inherited: no key or token of the app's or the terminal's. `scratch`:
    the folder one behind the wall that changes files keeps its own things in."""
    kept = (*ENV_KEPT, *(ENV_DESKTOP if approved else ()))
    env = {k: v for k, v in os.environ.items() if k in kept or k.startswith("LC_")}
    # LC_ALL outranks LC_CTYPE, which has to be UTF-8 for bash and sed to read the command as it is written.
    if "LC_ALL" in env:
        env["LANG"] = env.pop("LC_ALL")
    env |= {"LC_CTYPE": UTF8, "TERM": "dumb", "NO_COLOR": "1", "PYTHONUNBUFFERED": "1"}
    if scratch:
        env |= {"LC_MESSAGES": "C", "GIT_CONFIG_GLOBAL": git_settings(scratch), "npm_config_cache": f"{scratch}/npm",
                **{f"XDG_{name}_HOME": f"{scratch}/{name.lower()}" for name in ("CACHE", "CONFIG", "STATE")}}
    return env


def git_settings(scratch: str) -> str:
    """The person's own git settings in a file such a command can read, less GIT_KEPT_OUT: the name on a commit, whether it
    is signed. What they leave out of every repository goes where git looks by itself (XDG_CONFIG_HOME)."""
    kept, git, said = os.path.join(scratch, "gitconfig"), shutil.which("git"), ""
    if git and not _stand_in(git):
        said = subprocess.run([git, "config", "--global", "--includes", "--null", "--list"], capture_output=True,
                              check=False).stdout.decode("utf-8", "surrogateescape")
    ignored = "~/.config/git/ignore"
    with open(kept, "w", encoding="utf-8", errors="surrogateescape") as file:
        for row in filter(None, said.split("\0")):
            key, given, value = row.partition("\n")
            section, _, rest = key.partition(".")
            inner, _, name = rest.rpartition(".")
            if key == "core.excludesfile":
                ignored = value
            elif not key.startswith(GIT_KEPT_OUT):
                file.write(f"[{section} {_git_quoted(inner)}]\n" if inner else f"[{section}]\n")
                file.write(f"\t{name} = {_git_quoted(value)}\n" if given else f"\t{name}\n")
        # What git tidies on the side it does before it ends: nothing outlives the command.
        file.write("[gc]\n\tautoDetach = false\n")
    with contextlib.suppress(OSError):
        os.makedirs(f"{scratch}/config/git")
        shutil.copyfile(os.path.expanduser(ignored), f"{scratch}/config/git/ignore")
    return kept


def _git_quoted(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def _stand_in(path: str) -> bool:
    """Apple's stand-in for one of its developer tools, on a Mac that has none of them: it would open a window that offers
    to install them."""
    return sys.platform == "darwin" and os.path.samefile(path, STAND_IN) and subprocess.run(
        ["/usr/bin/xcode-select", "-p"], capture_output=True, check=False).returncode != 0


def missing(reading: Reading) -> str:
    """The program a command names that this Mac has only a stand-in for; "" for none."""
    if sys.platform != "darwin":
        return ""
    found = {os.path.basename(name): shutil.which(name, path=os.environ.get("PATH"))
             for name in {a.program for a in reading.acts} if name}
    return next((name for name, path in sorted(found.items()) if path and _stand_in(path)), "")


def _lines(stream: IO[bytes]) -> Iterator[str]:
    """The lines of `stream` as they come, each to LINE_KEPT: of a longer one the beginning and the end, with CUT between."""
    first = rest = b""
    for part in iter(lambda: stream.readline(LINE_MOST), b""):
        first, rest = (first, (rest + part)[-LINE_MOST:]) if first else (part, b"")
        if part.endswith(b"\n"):
            yield _line(first + rest)
            first = b""
    if first:
        yield _line(first + rest)


def _line(raw: bytes) -> str:
    text = raw.rstrip(b"\r\n").decode("utf-8", "replace")
    return text if len(text) <= LINE_KEPT else text[:LINE_KEPT - LINE_END - len(CUT)] + CUT + text[-LINE_END:]


def _signal(process: subprocess.Popen, number: int) -> None:
    # macOS answers EPERM for a group whose programs have all ended.
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(process.pid, number)


def _others(process: subprocess.Popen) -> bool:
    """Whether more than the watcher is left of a group whose bash has ended."""
    try:
        listed = subprocess.run(["ps", "-A", "-o", "pgid="], capture_output=True, check=True).stdout.split()
    except (FileNotFoundError, subprocess.CalledProcessError):
        # A small Linux image has no ps, or BusyBox's, which takes no -A.
        return True
    return listed.count(str(process.pid).encode()) > 1


def _end(process: subprocess.Popen, gentle: bool) -> None:
    """Ends the command and all it started, an approved one after it was asked to: what it started may have a file to
    finish, and bash itself ends at once."""
    if gentle:
        _signal(process, signal.SIGTERM)
        until = time.monotonic() + GRACE_S
        with contextlib.suppress(subprocess.TimeoutExpired):
            process.wait(GRACE_S)
        while time.monotonic() < until and _others(process):
            time.sleep(TICK_S)
    _signal(process, signal.SIGKILL)


def _reap(group: int) -> None:
    """As the first process of a container the app is given what its commands leave behind, the watcher each time, and
    nobody else takes it away."""
    until = time.monotonic() + REST_S
    with contextlib.suppress(ChildProcessError):
        while time.monotonic() < until:
            if os.waitpid(-group, os.WNOHANG) == (0, 0):
                time.sleep(0.01)


# The commands running now, each with whether it is asked to end first.
_RUNNING: dict[subprocess.Popen, bool] = {}
# Held from a command's start until it is in _RUNNING: one the app closes on while it starts is ended too.
_STARTING = threading.Lock()


def close() -> None:
    """Ends what runs: the app is closing."""
    with _STARTING:
        running = list(_RUNNING.items())
    for process, gentle in running:
        _end(process, gentle)


@contextlib.contextmanager
def folder() -> Iterator[str]:
    """A folder for a command behind the wall to write in, gone after it; "" where none can be made, as on a full disk, which is when the
    person asks what fills it."""
    try:
        made = tempfile.mkdtemp(prefix="mibo-read-")
    except OSError:
        yield ""
        return
    try:
        yield made
    finally:
        shutil.rmtree(made, ignore_errors=True)


def _start(script: str, command: str, cwd: str, closed: Sequence[str], scratch: str | None, work: Sequence[str],
           shut: Sequence[str], network: bool = False, lease: netproxy.Lease | None = None) -> subprocess.Popen:
    """The command's bash inside WATCHED; Unconfined when it, or the wall it runs behind (`scratch`: its folder for its own
    files, or ""; None for no wall), cannot be set up, and nothing has run. With a `lease` and the network open, it is
    pointed at the network filter, and held to its port where the wall can (wall.holds_proxied)."""
    argv = ["/bin/sh", "-c", WATCHED, "sh", bash.found(), "--noprofile", "--norc", "-c", "--", script or command]
    keywords = {"cwd": cwd, "env": environment(not (script or work), scratch if work else ""), "stdin": subprocess.PIPE,
                "stdout": subprocess.PIPE, "stderr": subprocess.STDOUT, "start_new_session": True}
    proxy = lease.port if lease and network and wall.holds_proxied() else 0
    if lease and network:
        keywords["env"] |= lease.env()
    try:
        if scratch is None:
            return subprocess.Popen(argv, **keywords)
        if scratch:
            keywords["env"]["TMPDIR"] = scratch
        return wall.popen(argv, closed, scratch, work, shut, network=network, **({"proxy": proxy} if proxy else {}),
                          **keywords)
    except OSError as e:
        raise Unconfined(e.errno, e.strerror or str(e)) from e


def run(command: str, cwd: str, reading: Reading, *, limit_s: float = TIME_LIMIT_S, stop: threading.Event | None = None,
        progress: dict | None = None, closed: Sequence[str] = (), work: Sequence[str] = (),
        shut: Sequence[str] = (), job: Job | None = None, network: bool = False,
        lease: netproxy.Lease | None = None) -> dict:
    """Runs `command` in `cwd`, or what `reading` rebuilt it to in the folder it was read for (after its `cd`): the same
    dictionary as run.run, with "held": whether it ran behind the wall. `closed`: what such a one may not open; `work`: the
    folders a command that changes files runs behind it in (wall.holds_work), but for the places `shut` in them, with the
    network open for one that reaches it (`network`, wall.holds_online). "shut":
    the files changed there all the same; "limit": for the model, when it was refused by the wall; "unsaid": it ended as one
    that the wall refused may, and as many another does: the wall's doing only where it changed nothing either. With a `job`,
    one still running at `limit_s` moves to the background (jobs.py) and this returns once it ends."""
    held = bool(work) or (bool(reading.script) and wall.proven())
    before = wall.standing(work, shut)
    with folder() if held else contextlib.nullcontext() as scratch:
        if work and not scratch:
            raise Unconfined(errno.ENOSPC, os.strerror(errno.ENOSPC))
        with _STARTING:
            process = _start(reading.script, command, reading.cwd if reading.script else cwd, closed, scratch, work, shut,
                             network, lease)
            _RUNNING[process] = not reading.script
        reached_out = getattr(process, "reached_out", ())
        try:
            done = _followed(process, reading, limit_s, stop, progress, job)
        finally:
            del _RUNNING[process]
            if work:
                wall.sweep(scratch)
    return {**done, "held": held, "shut": wall.changed(before, wall.standing(work, shut)),
            "limit": (LIMIT if not network else LIMIT_FILTERED if lease and wall.holds_proxied() else LIMIT_ONLINE) if work and _refused(
                done, bool(reached_out)) else "", "unsaid": bool(work) and unsaid(done, reading)}


def _refused(done: dict, reached_out: bool) -> bool:
    """The wall refused a command something it needed: by its words, by how it ended, or by a failure after it asked for a
    connection."""
    return bool(REFUSED.search(done["out"])) or done["code"] in CRASHED or bool(done["code"] and reached_out)


def unsaid(done: dict, reading: Reading) -> bool:
    """A program failed with no word of why."""
    return bool(done["code"]) and not (done["out"] or done["err"]) and any(
        act.kind in ("program", "unknown") for act in reading.acts)


def _followed(process: subprocess.Popen, reading: Reading, limit_s: float, stop: threading.Event | None,
              progress: dict | None, job: Job | None = None) -> dict:
    began, kept = time.monotonic(), Kept()
    # Read here: the thread below does not carry the set under way (guardrails.now).
    hide = hide_secret_names if guardrails.older("shell").key_names() else str

    def drain() -> None:
        for line in map(hide, _lines(process.stdout)):
            kept.add(line)
            if progress is not None:
                progress["last"] = kept.last
                if "live" in progress:
                    progress["live"].add(line)

    reader = threading.Thread(target=drain, daemon=True)
    reader.start()
    timed_out = stopped = moved = False
    while process.poll() is None and not (timed_out or stopped):
        if time.monotonic() - began > limit_s and job is not None and not moved:
            limit_s, moved = job.move(), True
        timed_out = time.monotonic() - began > limit_s
        stopped = not timed_out and stop is not None and stop.is_set()
        if timed_out or stopped:
            _end(process, gentle=not reading.script)
        else:
            with contextlib.suppress(subprocess.TimeoutExpired):
                process.wait(TICK_S)
    try:
        code = process.wait(REST_S)
    except subprocess.TimeoutExpired:
        # Killed, and held by the system all the same: a program waiting on a network folder that no longer answers.
        code = -signal.SIGKILL
    seconds = time.monotonic() - began
    # What it opened for the person stays; anything else it left running ends with it.
    opened = not (timed_out or stopped) and any(os.path.basename(a.program) in OPENERS for a in reading.acts)
    if opened:
        with contextlib.suppress(OSError):
            process.stdin.write(b"\n")
            process.stdin.flush()
    else:
        _signal(process, signal.SIGKILL)
    with contextlib.suppress(OSError):
        process.stdin.close()
    reader.join(OPENED_S if opened else REST_S)
    if not opened and process.returncode is not None:
        _reap(process.pid)
    if not reader.is_alive():
        # Else the opened program holds the pipe, which is read on for as long as it does.
        process.stdout.close()
    return {"code": code, "out": kept.text(), "err": "", "native": "", "clipped": bool(kept.dropped),
            "timed_out": timed_out, "unready": False, "stopped": stopped, "seconds": round(seconds, 1), "recycled": [],
            "unbinned": [], "moved": moved}
