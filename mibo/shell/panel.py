"""The app page's side of commands: where they are judged, asked about and run, and Settings' section.

The character's turn runs in the service, which sends the command here
(/api/shell/do) and waits. Here it is read and judged (read.py) against the
grants (grants.py); a step that needs the person's yes is said in the chat in
the app's own words (cardwait.py) and waits for their typed yes, which only
the app's own page can pass on (/api/confirm, the window's key), never the
service and never the model's words. A question is asked only while the
person's own chat turn is under way in the app; nothing runs for a turn
nobody started, on a timer or in the background. The turn stopped in the chat
ends a waiting question and the running command's whole process tree.

The person's mode for commands (acting.py) is read at every step: read only
runs nothing that changes or starts anything; automatic review lets changes to
files inside folders that may be changed go without a question, as the turn's
checkpoint can put them back, and puts a program run, a step outside the
granted folders or a request that only fetches to the reviewer (review.py)
before any question; the log row carries the reviewer's decision and reason.
One yes reaches the rest of the turn for steps of its kind of risk and every
ordinary step (cardwait.reaches): a delete after a yes to a program run is
asked again. A folder outside the grants is asked for in the chat too, granted
to read when the step only reads and to change when it changes.

Each chat has a scratch folder of the app's own (scratch.py), where a step that names no folder starts. A step that
stays inside it runs with no question, no reviewer and no question for outside material read before, held there by
Windows (the "scratch" tier, confine.py); one that reaches outside is judged as any other (`Shell._scratch_only`).
"""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import os
import re
import shutil
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path

from fastapi import Request
from fastapi.responses import JSONResponse, Response

from .. import guards as guardrails
from .. import i18n, tooltrace
from ..cardwait import Card
from ..crossing import downloaded
from . import checkpoint, confine, filejob, files, guards, library, made, netguard, office, scratch, words
from . import read as reading
from . import run as running
from .acts import RUNS_WHEN_STARTED
from .acts import never as never_act
from .acts import tier as tier_of
from .grants import NEVER, RUNS_LATER, Grants, Passed, known_folders, norm, under
from .office import look

# A turn's name as the character's side makes it (shell/tool.py), which names its folder of checkpoints.
TURN = re.compile(r"[\w-]{1,64}")

LOG_OUT = 1500
# Seconds the reading /api/shell/read made stays good for the /api/shell/do that follows it.
READ_KEPT_S = 5.0
# How a step that asked went ahead on the person's yes typed under it (without one: "auto_edit", "rule", "review",
# "carried" for a yes earlier in the turn, "").
PRESSED = ("said",)
# In a turn's declined steps: a no the person gave to a step in another program this turn.
ELSEWHERE = ("elsewhere",)
# The name a step gives for its chat's scratch folder (scratch.py), in `folder`.
SCRATCH_NAME = "scratch"
# The files of code a step in the scratch folder runs there with no question, each read for what it does and the
# places it names (code.py, read.py): Python's, run by Python, and PowerShell's.
SCRATCH_CODE = (".py", ".ps1")
PYTHONS = ("python", "py ", "pythonw")
# A scratch file larger than this is not copied into the library by present_files: Claude.ai's "The maximum file size
# is 30MB per file for both uploads and downloads" (support.claude.com, Create and edit files with Claude).
PRESENT_COPY_MAX = 30 * 1024 * 1024
# A write over, or an edit of, a file the chat has not read whole (Claude Code's tools reference: "a Write to an
# unread existing file fails with an error"); the wording is Mibo's own, as today's docs give none.
UNREAD = "read it first with read_file, then write it."
PARTLY = ("your reads of {path} have not shown all of it yet: read it with read_file from line {line} on (offset "
          "{line}), then change it.")
STALE = "{path} changed on disk since you read it: read it again with read_file, then change it."
STALE_EDIT = (" {path} also holds changes made since you last read it, by them or a program: read it again before "
              "you change it further.")
# The reasons a command asks that the reviewer may pass in automatic review.
REVIEWED = ("program", "outside", "move_out")
# The reasons that only read or change what the turn's undo gives back (a read outside the open places, a new file or
# a change outside the folders granted to change, a move out of a folder): when the review does not pass such a step
# it is not done, never asked, but past the day's passes (review.PASSES_A_DAY). A delete or an overwrite the review
# doubts is still asked, though the Recycle Bin or the checkpoint keeps it.
UNDONE = ("outside", "move_out")


def _reviewed(act) -> bool:
    """A program run, a step outside the granted folders, a delete to the Recycle Bin, a web address opened for the
    person to see, or code after the chat read outside material, which the reviewer reads with its text (`_script`)
    as Claude Code's auto mode classifier judges an action with the conversation that led to it
    (code.claude.com/docs/en/permission-modes); off the network and under a change's limits all the same."""
    return act.kind in REVIEWED or (act.kind, act.what) in (
        ("network", "browse"), ("delete", "delete"), ("unknown", "read_outside"))


# What a step may set going later by itself: a write that runs later, a git setting that runs a program, and a change
# to the system (a scheduled task, a Run key, a variable that runs code), which the reader does not tell apart from
# other system changes: asked every time as granting access in the lean set (design 3.1). [own choice] on "system".
GRANTS_LATER = ("runs_later", "git_code", "system")


def system_act(act) -> bool:
    """An install, a send over the network or a step the reader cannot sort: asked every time in the full set
    (older.system), the reviewer's in the lean set."""
    return act.kind == "install" or (act.kind == "unknown" and act.what not in (
        "unresolved", "from_outside", "read_outside", *GRANTS_LATER)) or (
        act.kind == "network" and act.sends and act.what != "browse")


def _replaced(act) -> list[str]:
    """The files an overwrite replaces: a copy's in its destination, else its own."""
    if not act.dest:
        return act.paths
    return [os.path.join(act.dest, os.path.basename(p)) if os.path.isdir(act.dest) else act.dest for p in act.paths]


def _reviewable(verdict: reading.Verdict) -> bool:
    """Every reason the step asks for is the reviewer's (`_reviewed`, `_fetch`), an overwrite among them when each file
    it replaces is in a place a change reaches only past the reviewer (grants.Grants.outside)."""
    outside = [norm(p) for a in verdict.reasons if a.kind == "outside" and a.write for p in a.paths]
    return all(_reviewed(a) or _fetch(a) or system_act(a) or (a.kind == "overwrite" and bool(a.paths) and all(
        any(under(norm(p), place) for place in outside) for p in _replaced(a))) for a in verdict.reasons)


def critical(verdict: reading.Verdict, cwd: str, folders: list[str]) -> dict | None:
    """A delete asked every time, as Claude Code asks for an rm of a critical path whatever rule, hook or mode
    (code.claude.com/docs/en/permission-modes, "Critical paths", "Remove-Item in PowerShell"): of a drive's root or a
    folder right under it, of the home folder, of the working folder or one the person granted, or of a parent of
    one; of all a folder holds (a pattern or a listing piped in that takes everything the folder shows); or one whose
    files cannot all be found first ("Dangerous rm operation not ruled out"). Claude Code refuses some of these
    outright; here they go to the Recycle Bin, so they are asked. What it takes, {"files", "unknown"}, or None. A
    delete whose count the listing stopped short of is costly before this (`_risk`)."""
    deletes = [a for a in verdict.reasons if a.kind == "delete"]
    if not deletes:
        return None
    took = {"files": sum(d.get("files") or 0 for d in verdict.deletes), "unknown": verdict.unlisted}
    if took["unknown"]:
        return took
    kept = [norm(p) for p in (os.environ.get("USERPROFILE") or os.path.expanduser("~"), cwd, *folders) if p]
    for item in verdict.deletes:
        path = norm(item["path"]).rstrip("\\/")
        if len([p for p in re.split(r"[\\/]+", os.path.splitdrive(path)[1]) if p]) <= 1 or any(
                under(k, path) for k in kept):
            return took
    # The folders a pattern or a listing ranges over: what the listing named (pssort), and for a pattern given to
    # the delete itself the folder of each item it matched.
    over = [p for a in deletes if a.wild and a.listing is not None for p in a.listing]
    if any(a.wild and a.listing is None for a in deletes):
        over += [os.path.dirname(d["path"].rstrip("\\/")) for d in verdict.deletes]
    return took if guardrails.older("shell").emptied(_empties(verdict.deletes, over)) else None


def _empties(deletes: list[dict], folders: list[str]) -> bool:
    """Whether what a delete by pattern or from a listing takes (the items the reader found, `Verdict.deletes`) is
    every file one of the `folders` it ranges over shows, at any depth: all that folder holds, as a bare * is, or all
    its files with the emptied folders left (Get-ChildItem -Recurse -File). Hidden items count as Get-ChildItem
    without -Force counts them, not at all."""
    taken = {norm(d["path"]).rstrip("\\/") for d in deletes}

    def cleared(folder: str) -> int:
        """How many of the items taken `folder` holds when the delete leaves no file it shows; -1 when it leaves
        one, or the folder cannot be listed. A link or junction is an item of its own, never looked into."""
        count = 0
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    info = entry.stat(follow_symlinks=False)
                    attributes = getattr(info, "st_file_attributes", 0)
                    if attributes & stat.FILE_ATTRIBUTE_HIDDEN:
                        continue
                    if norm(entry.path).rstrip("\\/") in taken:
                        count += 1
                    elif stat.S_ISDIR(info.st_mode) and not attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                        inside = cleared(entry.path)
                        if inside < 0:
                            return -1
                        count += inside
                    else:
                        return -1
        except OSError:
            return -1
        return count

    return any(cleared(parent) > 0 for parent in {norm(p).rstrip("\\/") for p in folders} - taken)


# git push's switches and refspecs that rewrite or delete what the remote keeps (git-scm.com/docs/git-push: --force,
# --delete, --mirror, --prune, a refspec led by "+" or ":").
PUSH_OVER = re.compile(r"^(?:-f|--force(?:-with-lease|-if-includes)?(?:=.*)?|-d|--delete|--mirror|--prune|[+:]\S+)$")


def _pushes_over(name: str) -> bool:
    """A git push, read as its act's name ("git push ..."), that forces, deletes or mirrors on the remote."""
    words = name.split()
    if not words or os.path.splitext(os.path.basename(words[0]))[0].lower() != "git" or "push" not in words:
        return False
    return any(PUSH_OVER.match(w) for w in words[words.index("push") + 1:])


def _batch(payload: dict) -> int:
    value = payload.get("batch")
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def _named_in(acts: list, parent: str, inside: list[str]) -> bool:
    """Every place `acts` name in `parent` lies in it itself, in none of the granted folders `inside` it, and is
    there or is made by them: no badly built path that meant one of those."""
    places = [(p, a.write, a.wild or a.unresolved) for a in acts for p in a.paths]
    places += [(a.dest, True, a.dest_unresolved) for a in acts if a.dest]
    places = [(norm(p), made, vague) for p, made, vague in places if under(norm(p), norm(parent))]
    return bool(places) and all(
        not vague and p != norm(parent) and not any(under(p, norm(f)) for f in inside) and (made or os.path.lexists(p))
        for p, made, vague in places)


def _plain(path: str) -> str:
    """A path as written, made full and of one case, its short (8.3) names written out as PowerShell writes a name:
    no link in it is followed."""
    full = os.path.abspath(path)
    if sys.platform == "win32":
        import ctypes
        long_ = ctypes.create_unicode_buffer(32768)
        if ctypes.windll.kernel32.GetLongPathNameW(full, long_, len(long_)):
            full = long_.value
    return os.path.normcase(full).rstrip("\\/")


def _taken(item: dict, bounded: bool = False) -> str:
    """One delete as the reviewer reads it: how much it moves to the Recycle Bin (`bounded`: at most, the command
    takes some of it)."""
    return (f"moves {'some or all of ' if bounded else ''}{item['path']} to the Recycle Bin: "
            f"{'at least ' if item.get('more') else 'up to ' if bounded else ''}{item.get('files', 0)} "
            f"files in {item.get('folders', 0)} folders, {words.size(item.get('bytes') or 0, 'en')}")


def _fetch(act) -> bool:
    """A request that only fetches: no body, no upload, no form or sign-in, no address computed as it runs. Claude
    Code's auto mode lets read-only HTTP requests through and Codex's reviewer judges network requests; here the
    reviewer judges it on the person's words. Sending, uploading and what cannot be told ask each time."""
    return (act.kind, act.what) == ("network", "net") and not act.sends and act.host not in ("", "?")


# Runners that start a shell of its own for the script they are given (pstables.RUNNERS "file" and "bat").
OWN_SHELLS = ("powershell", "pwsh", "cmd")
# Files of code a project's runner may load, read when the chat's steps wrote them (`Shell._code`).
CODE_FILES = (".py", ".js", ".mjs", ".cjs", ".ts", ".ps1", ".bat", ".cmd", ".ipynb", ".json", ".toml", ".cfg", ".ini")
# How much of a reviewed write the reviewer reads (`_shown`); a longer one is asked, but for plain data (`_data`).
SHOWN_CHARS = 6000


def _data(job: dict | None, verdict: reading.Verdict) -> bool:
    """A file tool's write of plain data outside the granted folders, judged by its head and tail when it is longer
    than SHOWN_CHARS, as a script is (`_script`) [own choice]: no code (CODE_FILES, grants.RUNS_LATER) and asked for
    only as a change there; a script, a project's file and a place that runs what is written keep the question."""
    ext = os.path.splitext((job or {}).get("path", ""))[1].lower()
    return bool(job) and job["op"] == "write" and ext not in (*CODE_FILES, *RUNS_LATER) and all(
        a.kind in ("outside", "overwrite") for a in verdict.reasons)


def _shown(job: dict | None) -> tuple[str, bool]:
    """What a file tool writes, as the reviewer reads it: the new text or its difference from the file there
    (filejob.py), fenced as material (crossing.fence), its head and tail when it is longer than SHOWN_CHARS; and
    whether anything was left out."""
    from ..crossing import excerpt, fence
    if not job or not job.get("shown"):
        return "", False
    text, cut = excerpt(job["shown"], SHOWN_CHARS)
    return fence("file", text), cut


# The lines of a written file or of an edit's difference a step's record keeps for the code view [own choice].
VIEW_LINES = 160
VIEW_CHARS = 8000
# The characters of a running command the code view is given, as its step's record keeps (tool.CMD_KEPT).
CMD_KEPT = 4000


def _view(job: dict) -> dict:
    """What the code view shows of a write or an edit (codeview.js): the file, and its new text or its difference
    from the file there, whole lines to VIEW_LINES and VIEW_CHARS and then how many more, as files.diff ends a long
    one; an edit also its lines added and removed, counted on the whole difference."""
    if job.get("op") != "write" or not isinstance(job.get("shown"), str):
        return {}
    lines = job["shown"].split("\n")
    kept, size = [], 0
    for line in lines[:VIEW_LINES]:
        size += len(line) + 1
        if size > VIEW_CHARS and kept:
            break
        kept.append(line[:VIEW_CHARS])
    more = f"\n… +{len(lines) - len(kept)}" if len(kept) < len(lines) else ""
    if job.get("before") is None:
        return {"file": job["path"], "text": "\n".join(kept) + more}
    return {"file": job["path"], "diff": "\n".join(kept) + more,
            "adds": sum(line.startswith("+") for line in lines), "dels": sum(line.startswith("-") for line in lines)}


def _script(read_: reading.Reading, cwd: str) -> str:
    """The script a command runs, as the reviewer reads it: fenced as material, its head and tail when it is longer
    than SHOWN_CHARS. What its middle does the reader has read (code.py): a network call, a name built from pieces or
    a delete there is asked whatever the reviewer says."""
    from ..crossing import excerpt, fence
    from .code import script_text
    for act in read_.acts:
        path = os.path.join(cwd, act.paths[0]) if act.what == "script" and act.paths else ""
        if path and os.path.isfile(path):
            # A PowerShell script as its PowerShell reads it, as the reader read it (code.file_acts).
            text = script_text(path, act.name) if path.lower().endswith((".ps1", ".psm1")) else None
            if text is None:
                with open(path, encoding="utf-8", errors="replace") as f:
                    text = f.read(1 << 18)
            return fence(os.path.basename(path), excerpt(text, SHOWN_CHARS)[0])
    return ""


def mark_fetched(read_: reading.Reading) -> None:
    """What a command's network act wrote takes the web's mark (crossing.mark_from_web), so a later step that runs it
    is read as running what came from the web, as a fetch piped into a run is (crossing.downloaded)."""
    from ..crossing import mark_from_web
    for act in read_.acts:
        for path in act.paths if act.kind == "network" and act.write else ():
            if os.path.isfile(path):
                # A drive with no alternate streams (FAT) keeps no mark; the command's result still stands.
                with contextlib.suppress(OSError):
                    mark_from_web(path, act.host if act.host not in ("", "?") else "")


def _came_in(read_: reading.Reading) -> list[str]:
    """The files a step read that came from the web or a mail (crossing.came_in), for the turn's record."""
    from ..crossing import came_in
    return [p for a in read_.acts if a.kind in ("read", "program") and not a.write for p in a.paths
            if os.path.isfile(p) and came_in(p)][:20]


# Windows' limits on every command as Settings offers them, weakest first, after Codex's sandbox levels
# (developers.openai.com/codex: read-only, workspace-write, danger-full-access): off (no guards), standard (the guards
# on the places outside the home, shell/guards.py) and strong (the guards and the hardening set up through the
# administrator prompt, shell/netguard.py).
LIMITS = ("off", "standard", "strong")


def limit_level(guarded: bool, hardened: bool) -> str:
    """The level the guards and the hardening stand at: a home whose guards were turned off reads off whatever its
    hardening says."""
    return "off" if not guarded else "strong" if hardened else "standard"


def set_limits(home: Path, desktop: Path, level: str, now: dict) -> str:
    """Puts the guards and the hardening at `level`: "" when done, else what the administrator prompt answered
    ("cancelled", "failed"), the guards then left as they were."""
    hardened = level == "strong"
    if hardened != now["hardening"]["on"]:
        failed = netguard.elevate(hardened, desktop)
        if failed:
            return failed
    keeper = guards.keeper(home)
    if level == "off" and now["guards"]:
        keeper.remove()
    elif level != "off" and not now["guards"]:
        keeper.turn_on()
    return ""


def _merged(ranges: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Line ranges joined where they meet or overlap, in order."""
    out: list[tuple[int, int]] = []
    for first, last in sorted(ranges):
        if out and first <= out[-1][1] + 1:
            out[-1] = (out[-1][0], max(out[-1][1], last))
        else:
            out.append((first, last))
    return out


def _error(code: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"error": code}, status_code=status)


class Shell:
    """One command at a time: the grants, the question waiting for the person, the command running."""

    def __init__(self, app, workspace):
        self.app, self.workspace = app, workspace
        self.home = Path(workspace.home)
        self.desktop = self.home / "runtime" / "desktop"
        self.grants = Grants(self.desktop, self.home)
        self.cards = Card(workspace, lambda: getattr(app.state, "window", None))
        self.busy = asyncio.Lock()
        # The folder each chat's last step worked in, where its next one starts when it names none.
        self.last: dict[str, str] = {}
        # Each turn's changes to files, which the person can take back (checkpoint.py); the command running now.
        self.checkpoints = checkpoint.Checkpoints(self.home)
        self.running: dict | None = None
        # (command, folder, when, reading) of the last /api/shell/read, which the /api/shell/do after it takes.
        self.kept_read: tuple | None = None
        # What they said no to, per turn: the same step (a write or an edit with the same text) or folder asked for
        # again in that turn is refused with no second question; every other step of the turn goes on, and none
        # passes without a question but by what the person allowed themselves.
        self.said_no: dict[str, set[tuple]] = {}
        # The steps the review turned down in each turn, with what was answered: the same step asked again gets the
        # same answer, not a second reading.
        self.turned_down: dict[str, dict[tuple, dict]] = {}
        # The files each turn's steps wrote, so a script among them that a later step runs is read as code (`_code`).
        self.wrote: dict[str, set[str]] = {}
        # Per turn, the folders an Ask every time row holds that the person let through on their yes, for the rest of
        # that turn alone ({`norm`ed folder: to change in too}); the row stays as it is (grants.Passed).
        self.passes: dict[str, dict[str, bool]] = {}
        # Per chat, the files it read whole with read_file or wrote itself: {`norm`ed path: (mtime_ns, size)} as they
        # were then (`_unread`). Kept in memory only, so a restart asks for the reads again.
        self.seen: dict[str, dict[str, tuple[int, int]]] = {}
        # Per chat, the line ranges read so far of files not yet read whole, with the file as it was then:
        # {`norm`ed path: ((mtime_ns, size), [(first, last)])}; ranges of an earlier version never add up.
        self.parts: dict[str, dict[str, tuple[tuple[int, int], list[tuple[int, int]]]]] = {}

    def _saw(self, conversation: str, path: str) -> None:
        with contextlib.suppress(OSError):
            info = os.stat(path)
            self.seen.setdefault(conversation, {})[norm(path)] = (info.st_mtime_ns, info.st_size)
            self.parts.get(conversation, {}).pop(norm(path), None)

    def _read_lines(self, conversation: str, path: str, span: tuple[int, int, int]) -> None:
        """Adds the lines a read showed; the file counts as read once its reads together showed every line."""
        with contextlib.suppress(OSError):
            info = os.stat(path)
            now, (start, end, total) = (info.st_mtime_ns, info.st_size), span
            mine = self.parts.setdefault(conversation, {})
            was, ranges = mine.get(norm(path), (now, []))
            ranges = _merged([*(ranges if was == now else []), (start, end)])
            if ranges[0][0] <= 1 and ranges[0][1] >= total:
                self._saw(conversation, path)
            else:
                mine[norm(path)] = (now, ranges)

    def _unseen_line(self, conversation: str, place: str) -> int:
        """The first line of `place` the chat's reads of it as it is now have not shown (1 when none did)."""
        was, ranges = self.parts.get(conversation, {}).get(norm(place), ((0, 0), []))
        info = os.stat(place)
        if was != (info.st_mtime_ns, info.st_size) or ranges[0][0] > 1:
            return 1
        return ranges[0][1] + 1

    def unread_first(self, job: dict, args: dict, conversation: str) -> tuple[str, bool]:
        """(why a write over or an edit of an existing file is not done, whether the file changed on disk since the
        chat read it). Not done: one never read whole; a whole write, or an edit not of one exact match in plain text
        (filejob.prepare found it once), after it changed since [own choice, from the docs' "In any other case …
        reads the file again"]. A refusal comes first, as in `_made_new`, so a protected place never answers this."""
        place = job.get("path", "")
        if job["op"] != "write" or job.get("before") is None or self.mode() == "read" or \
                self.grants.places.blocked(norm(place), False):
            return "", False
        seen = self.seen.get(conversation, {}).get(norm(place))
        if seen is None:
            if norm(place) in self.parts.get(conversation, {}):
                return PARTLY.format(path=place, line=self._unseen_line(conversation, place)), False
            return UNREAD, False
        info = os.stat(place)
        if seen == (info.st_mtime_ns, info.st_size):
            return "", False
        plain = os.path.splitext(place)[1].lower() not in office.KINDS
        if job["kind"] == "edit" and plain and not args.get("replace_all"):
            return "", True
        return STALE.format(path=place), True

    def turn_on(self, conversation: str) -> bool:
        return self.cards.turn_on(conversation)

    async def ask(self, card: dict, conversation: str, risk: str = "act") -> bool | None:
        """Says `card` in the chat and waits: True on the person's typed yes (or a yes earlier in the turn that
        reaches `risk`), False on any other message, None when nobody answered or the turn ended."""
        return await self.cards.ask(card, conversation, {lang: card[lang]["title"] for lang in i18n.CODES}, risk=risk)

    def mode(self) -> str:
        """The person's one acting mode (acting.py): off, read or auto (automatic review)."""
        from ..acting import Modes
        return Modes(self.desktop).mode()

    def _scope(self, read_: reading.Reading, verdict: reading.Verdict, cwd: str, grants=None) -> dict | None:
        """What may pass this step without a question: {"key": "edit"} for changes to files inside folders that
        may be changed, which auto-edit lets through when each can be put back; or one program run in the granted
        folder it runs in, with arguments that stay inside it ({"key", "program", "shown", "root"}), which an
        always-allow rule kept from before may cover. None for anything else (a delete, the network, an install, a
        place outside, what cannot be told)."""
        grants = grants or self.grants
        runs = [a for a in read_.acts if a.args is not None and a.paths]
        exes = {norm(a.paths[0]) for a in runs}
        reasons = [a for a in verdict.reasons if not (a.kind == "outside" and a.paths and norm(a.paths[0]) in exes)]
        if not reasons:
            return None
        if all(a.kind == "overwrite" for a in reasons):
            # In folders granted to change (Grants.open); elsewhere the reviewer reads it (`_reviewable`).
            paths = [p for a in reasons for p in _replaced(a)] + verdict.overwrites
            if all(grants.open(norm(p), True) for p in paths):
                return {"key": "edit", "paths": paths}
            return None
        root = self.grants.root_of(norm(cwd))
        if not root or len(exes) != 1 or len(runs) != len([a for a in read_.acts if a.kind == "program"]) or \
                any(a.kind != "program" or a.args is None for a in reasons):
            return None
        for arg in (x for a in runs for x in a.args):
            if "://" in arg or "%" in arg or re.match(r"^[\w.-]+@[\w.-]+:", arg):
                return None
            drive = re.search(r"[A-Za-z]:[\\/]", arg)
            place = arg[drive.start():] if drive else arg.split("=", 1)[-1] if arg.startswith("-") else arg
            if (drive or re.search(r"[\\/]", place) or place.startswith(("..", "~"))) and \
                    not under(norm(os.path.join(cwd, os.path.expanduser(place))), root):
                return None
        exe = exes.pop()
        return {"key": f"program:{exe}@{root}", "program": exe, "shown": words.program_name(runs[0]), "root": root}

    @staticmethod
    def _risk(verdict: reading.Verdict, command: str, job: dict | None, from_outside: bool) -> str:
        """The risk a step that asks is asked as (cardwait.py): "delete" for an overwrite of a file the turn's
        checkpoint cannot keep, "system" for an install, a send over the network, a step the app cannot read, or a
        command whose program or switches delete, overwrite or send (cmdwords.costly_command): all costly, asked every
        time. Else a command that came verbatim from material the turn read (crossing.py), asked for that once;
        "recycle" for a delete the Recycle Bin gives back, "delete" for one it cannot hold; "act" for the rest, code
        after outside material among it, which the reviewer reads (`_reviewed`). A delete of a critical place is
        raised to "critical" after this (`critical`)."""
        from ..cardwait import CROSS
        overwrites = [p for a in verdict.reasons if a.kind == "overwrite" for p in a.paths] + verdict.overwrites
        if any(os.path.isfile(p) and os.path.getsize(p) > checkpoint.KEEP_MAX for p in overwrites):
            return "delete"
        # A count the listing stopped short of gives no size to hold against the bin: costly, as one past it.
        removed = verdict.deletes
        if removed and (any(d.get("more") for d in removed) or not files.bin_keeps(
                [d["path"] for d in removed], sum(d.get("bytes") or 0 for d in removed))):
            return "delete"
        if any((a.kind, a.what) == ("unknown", "unread_run") for a in verdict.reasons):
            # Code nobody can read first (the lean set, design 3.3): asked on its own every time, no reviewer, rule or
            # earlier yes passing it.
            from .. import cardwait
            guardrails.mark("local.unread_run", "asked")
            return cardwait.UNREAD
        system = guardrails.older("shell").system(verdict, command, job)
        if system:
            return system
        # The lean set: a write that runs later by itself grants it the person's authority (design 3.1), and a
        # push that rewrites or deletes what the remote keeps is a deletion nothing here restores.
        if any(a.kind == "unknown" and a.what in GRANTS_LATER for a in verdict.reasons):
            return "grant"
        if any(a.kind == "network" and _pushes_over(a.name) for a in verdict.reasons):
            return "delete"
        if from_outside:
            return CROSS + "command"
        if verdict.deletes or any(a.kind == "delete" for a in verdict.reasons):
            return "recycle"
        return "act"

    def _passed(self, scope: dict | None, mode: str) -> str:
        """How a question is skipped: "auto_edit" (the mode, for changes each turn's checkpoint can put back),
        "rule" (an always-allow the person gave this program in this folder); "" when it is asked."""
        if scope is None:
            return ""
        if scope["key"] == "edit" and mode == "auto" and all(
                not os.path.isfile(p) or os.path.getsize(p) <= checkpoint.KEEP_MAX for p in scope["paths"]):
            return "auto_edit"
        return "rule" if scope.get("program") and self.grants.allowed(scope["program"], scope["root"]) else ""

    def _program_rule(self, read_: reading.Reading, cwd: str) -> str:
        """What the person's Never allow and Ask every time rows say of the programs this step runs, an interpreter
        given a script or code among them and one sorted by what it does (git push, curl: the network) too ("deny",
        "ask" or "")."""
        from ..rules import strongest
        runs: dict[str, tuple[str, ...]] = {}
        for act in read_.acts:
            if act.program:
                exe = act.program if os.path.isabs(act.program) else shutil.which(act.program) or ""
                runs[exe or act.program] = (exe, words.known_as(exe), os.path.basename(act.program))
            elif act.kind in ("program", "install") and act.what not in RUNS_WHEN_STARTED:
                exe = words.program_file(act)
                runs[exe or act.name] = (exe, words.program_name(act))
        return strongest(self.grants.program(norm(exe) if exe else "", norm(cwd), names)
                         for exe, *names in runs.values())

    def cwd_for(self, folder: str, conversation: str = "") -> tuple[str, str]:
        """(folder to run in, a folder to ask for first): the named folder ("scratch": the chat's scratch folder), else
        the granted or scratch folder the chat's last step worked in, else the chat's scratch folder, so that a step
        that names no place touches nothing of the person's (scratch.py). With no chat: the first granted folder, else
        the person's own folder."""
        roots = self.grants.folders()
        if folder.strip().lower() == SCRATCH_NAME:
            return (scratch.made(self.home, conversation) if conversation else ""), ""
        if folder:
            named = next((row["path"] for row in known_folders() if folder.strip().lower() == row["key"]), "")
            place = os.path.realpath(named or os.path.expandvars(os.path.expanduser(folder.strip())))
            if self.grants.root_of(norm(place)) or (conversation and os.path.isdir(place) and under(
                    norm(place), norm(scratch.folder(self.home, conversation)))):
                return place, ""
            if os.path.isdir(place) and not self.grants.places.grantable(norm(place)):
                return place, place
            return "", ""
        last = self.last.get(conversation, "")
        if last and os.path.isdir(last) and (self.grants.root_of(norm(last)) or under(
                norm(last), norm(scratch.folder(self.home, conversation)))):
            return last, ""
        here = scratch.made(self.home, conversation) if conversation else ""
        return (here or (roots[0] if roots else os.environ.get("USERPROFILE") or str(Path.home()))), ""

    def log(self, command: str, cwd: str, read_: reading.Reading | None, verdict: reading.Verdict | None,
            outcome: str, done: dict | None = None, said: dict | None = None, how: str = "",
            review: dict | None = None) -> None:
        self.grants.log({
            "command": command, "cwd": cwd, "outcome": outcome, **({"how": how} if how else {}),
            **({"review": review} if review else {}),
            "kinds": sorted({a.kind for a in read_.acts}) if read_ else [],
            "action": verdict.action if verdict else "", "said": said or {},
            "why": [a.why for a in verdict.reasons][:6] if verdict else [],
            **({"code": done["code"], "out": done["out"][:LOG_OUT], "seconds": done["seconds"],
                "timed_out": done["timed_out"], "stopped": done["stopped"]} if done else {})})

    def ready(self, conversation: str) -> dict | None:
        """Why nothing may run now, as the outcome, or None."""
        if self.mode() == "off":
            return {"status": "off"}
        if running.elevated():
            return {"status": "elevated"}
        if not self.turn_on(conversation):
            return {"status": "unwatched"}
        return None

    def folder_card(self, folder: str, write: bool, turn_on: bool) -> dict:
        """The question granting `folder`, to read only when the step only reads and to change when it must change
        something there; with `turn_on`, the same yes turns commands and files on. No folder: it only turns them
        on."""
        return {"type": "folder" if folder else "turn_on", "folder": folder, "turn_on": turn_on, "write": write,
                **words.each(lambda lang: words.folder_card(folder, lang, write, turn_on))}

    async def enable(self, folder: str, conversation: str) -> dict:
        """turn_on for commands and files (turnon.py): one question turns them on and grants the folder their
        message names to read, as WorkBuddy and Cowork ask for the working folder at the start."""
        if not self.turn_on(conversation):
            return {"status": "unanswered"}
        place = self.cwd_for(folder)[1] if folder else ""
        off = self.mode() == "off"
        if not off and not place:
            return {"status": "on", "folder": "", "read_only": False}
        answer = await self.ask(self.folder_card(place, False, off), conversation)
        if not answer:
            return {"status": "declined" if answer is False else "unanswered"}
        if off:
            from ..acting import Modes
            Modes(self.desktop).set("auto")
            self.grants.log({"granted": place, "outcome": "turned_on"})
        if place and not self.grants.add(place, read_only=True, by="question"):
            self._worked_in(conversation, place)
        return {"status": "on", "folder": place, "read_only": bool(place)}

    def take_read(self, command: str, cwd: str) -> reading.Reading | None:
        """The reading /api/shell/read made of this command in this folder a moment ago, taken once."""
        kept, self.kept_read = self.kept_read, None
        if kept and kept[:2] == (command, cwd) and time.monotonic() - kept[2] < READ_KEPT_S:
            return kept[3]
        return None

    async def judged(self, command: str, conversation: str, folder: str, card: dict | None = None,
                     job: dict | None = None, turn: str = "", from_outside: bool = False, batch: int = 0) -> tuple:
        """Reads and judges `command` in `folder`, asks for a folder and for the yes a step needs: (outcome,
        context), the outcome None when it may run now. A file tool's `job` is judged by its own acts (files.acts),
        `command` being its call; `card` gives its own title and lines. `from_outside`: the service found the
        command's text, or a script it runs, in material the turn read (crossing.py); it is asked even when it
        would run. `batch` numbers the model's round of calls, of which every one is steered alike."""
        cwd, ask_first = self.cwd_for(folder, conversation)
        if not cwd:
            return {"status": "bad_folder"}, {}
        mode = self.mode()
        # What code found and the lean set tells the reviewer instead of asking (guards/local.py).
        facts: dict = {}
        if from_outside and guardrails.settle(guardrails.Finding("local.copied"), facts) is None:
            from_outside = False

        def read_now() -> reading.Reading:
            return reading.Reading(command, cwd, files.acts(job, cwd), []) if job else reading.read(command, cwd)

        no = self.said_no.setdefault(turn, set())
        while len(self.said_no) > 16:
            self.said_no.pop(next(iter(self.said_no)))
        down = self.turned_down.setdefault(turn, {})
        while len(self.turned_down) > 16:
            self.turned_down.pop(next(iter(self.turned_down)))
        passes = self.passes.setdefault(turn, {})
        while len(self.passes) > 16:
            self.passes.pop(next(iter(self.passes)))
        grants = Passed(self.grants, passes)
        if ask_first and grants.root_of(norm(ask_first)):
            # A folder let through earlier this turn on an Ask every time row is not asked for again.
            ask_first = ""
        asked_for: set[str] = set()
        for _ in range(4):
            read_, write = None, False
            if ask_first:
                folder_to_grant = ask_first
                # One question for the folder: to change in when the command changes something there, as code's own
                # reading of it shows before anything runs, so a read granted first is not followed by a second
                # question for the same step.
                first = await asyncio.to_thread(read_now)
                write = any(under(norm(place), norm(ask_first)) for act in first.acts
                            for place in ([*act.paths] if act.write else []) + ([act.dest] if act.dest else []))
            else:
                read_ = (None if job else self.take_read(command, cwd)) or await asyncio.to_thread(read_now)
                verdict = await asyncio.to_thread(reading.judge, read_, grants)
                if verdict.action != "folder":
                    break
                folder_to_grant, write = verdict.folder, verdict.write
                if write and mode == "read":
                    return {"status": "read_mode", "shown": words.in_each("readOnly")}, {}
            inside = [f for f in self.grants.folders()
                      if under(norm(f), norm(folder_to_grant)) and norm(f) != norm(folder_to_grant)]
            steered = {mark[2] for mark in no if mark[:2] == ("steered", norm(folder_to_grant))}
            if inside and steered <= {batch} and not _named_in(
                    (first if ask_first else read_).acts, folder_to_grant, inside):
                # A badly built path in the folder above one they granted: the model is told once which folder
                # to use, with no question, and so is each call it wrote beside that one. Named again in a later
                # round of the same turn, the folder above is what the task needs, and they are asked for it (on a
                # Harness-Bench task a first grant of <task>\docs left <task> itself, where the task's files were,
                # out of reach for the whole turn). A path plainly in the folder above is asked for at once.
                no.add(("steered", norm(folder_to_grant), batch))
                self.log(command, cwd, read_, None, "use_granted")
                return {"status": "use_granted", "folder": folder_to_grant, "folders": inside}, {}
            if norm(folder_to_grant) in asked_for:
                # Granted read only a moment ago, and this step changes something there.
                return {"status": "read_only", "folder": folder_to_grant}, {}
            if ("folder", norm(folder_to_grant)) in no:
                return {"status": "folder_declined", "folder": folder_to_grant, "again": True}, {}
            # A folder an Ask every time row holds is asked for each turn, its yes reached by no other (cardwait "rule").
            asked_row = self.grants.asked(norm(folder_to_grant))
            answer = await self.ask(self.folder_card(folder_to_grant, write, False), conversation,
                                    "rule" if asked_row else "act")
            if not answer:
                if answer is False:
                    no.add(("folder", norm(folder_to_grant)))
                self.log(command, cwd, read_, None, "folder_declined" if answer is False else "folder_unanswered")
                return {"status": "folder_declined" if answer is False else "unanswered", "folder": folder_to_grant}, {}
            if asked_row:
                # Their yes lets it through for the rest of this turn; the row is theirs to change, in Settings.
                passes[norm(folder_to_grant)] = write or passes.get(norm(folder_to_grant), False)
                self.grants.log({"granted": folder_to_grant, "outcome": "passed_this_turn"})
                ask_first = ""
                continue
            why = self.grants.add(folder_to_grant, read_only=not write, by="question")
            if why:
                return {"status": "bad_folder", "why": why}, {}
            self.grants.log({"granted": folder_to_grant, "outcome": "granted"})
            asked_for.add(norm(folder_to_grant))
            ask_first = ""
        else:
            return {"status": "bad_folder"}, {}
        # The limits Windows holds it to as it runs (confine.py), from this same reading.
        context = {"cwd": cwd, "read": read_, "verdict": verdict, "tier": tier_of(read_.acts),
                   "online": guards.online(read_.acts),
                   "said": words.each(lambda lang: words.summary(read_, lang, "ed"))}
        # What it would have done, for a command that was not run.
        asked_said = words.each(
            lambda lang: (card or {}).get(lang, {}).get("title") or words.summary(read_, lang, "card"))
        if verdict.action == "invalid":
            self.log(command, cwd, read_, verdict, "invalid")
            return {"status": "invalid", "errors": read_.errors[:5]}, context
        if verdict.action == "bin":
            self.log(command, cwd, read_, verdict, "use_bin")
            return {"status": "use_bin"}, context
        if verdict.action == "refuse":
            return self._refused(command, cwd, read_, verdict), context
        if mode == "read" and any(a.kind != "read" or a.write for a in read_.acts):
            # Read only: it reads files in the granted folders and nothing else, with no question to ask.
            self.log(command, cwd, read_, verdict, "read_mode", said=asked_said)
            # `shown`: the step log's line for a step the read-only mode held.
            return {"status": "read_mode", "shown": words.in_each("readOnly")}, context
        if self.grants.root_of(norm(cwd)) or under(norm(cwd), norm(scratch.folder(self.home, conversation))):
            self._worked_in(conversation, cwd)
        # The step as a no holds it: a write or an edit by what it would write too.
        step = ("step", command, cwd, hashlib.sha256(job["bytes"]).hexdigest()[:16] if job and "bytes" in job else "")
        code = [] if verdict.action not in ("run", "ask") else await asyncio.to_thread(
            self._code, read_, verdict, cwd, turn, facts)
        if code:
            # Code that runs what it decoded is asked on its own in the lean set, as the reader's own (read.judge).
            code = [reading.Act("unknown", "unread_run", a.why, paths=a.paths) if a.kind == "hidden" and not never_act(a)
                    else a for a in code]
            read_ = reading.Reading(read_.command, read_.cwd, read_.acts + code, read_.errors)
            context.update(read=read_, tier=tier_of(read_.acts), online=guards.online(read_.acts))
            never = [a for a in code if a.kind == "hidden"]
            verdict = reading.Verdict("refuse" if never else "ask", never or verdict.reasons + code,
                                      deletes=verdict.deletes, overwrites=verdict.overwrites, root=verdict.root,
                                      unlisted=verdict.unlisted)
            if never:
                return self._refused(command, cwd, read_, verdict), context
        if from_outside and verdict.action == "run":
            # A command or script taken from a page, a message or a file is asked even when it only reads.
            verdict = reading.Verdict("ask", [reading.Act("unknown", "from_outside",
                                                          "its text comes from material read this turn, not from them")])
        # The person's rows for the programs it runs (rules.py): Never allow refuses it, Ask every time asks with no
        # reviewer, rule or mode passing it; both inside the scratch folder too, as Claude Code's deny and
        # content-scoped ask rules still hold for sandboxed commands (code.claude.com/docs/en/sandboxing).
        ruled = self._program_rule(read_, cwd)
        if ruled == "deny":
            return self._refused(command, cwd, read_, reading.Verdict("refuse", [reading.Act(
                "rule", "rule", "a program it runs is one the person's rule never allows")])), context
        if ruled == "ask" and verdict.action == "run":
            verdict = reading.Verdict("ask", [reading.Act("rule", "rule", "the person's rule asks before this program runs")],
                                      deletes=verdict.deletes, overwrites=verdict.overwrites, root=verdict.root,
                                      unlisted=verdict.unlisted)
        if verdict.action == "ask" and step in no:
            # Before any reviewer or mode passes it: what they declined does not run later in the turn.
            return {"status": "declined", "again": True, "said": asked_said,
                    "asked": {lang: [said] for lang, said in asked_said.items()}}, context
        here = await asyncio.to_thread(self._scratch_only, read_, cwd, conversation)
        if here:
            # Inside the chat's scratch folder: no question and no reviewer, after outside material too, as Claude
            # Code's sandbox approves a command that runs inside it with no prompt (code.claude.com/docs/en/sandboxing)
            # and Codex's workspace-write runs commands in its workspace automatically. Windows holds it there: low
            # integrity, only that folder writable, offline (confine.py, "scratch"). A program the person's rule asks
            # about is asked below and still held there.
            context.update(tier="scratch", online=False, scratch=here)
            if not ruled:
                context["how"] = "scratch"
                self._wrote(turn, read_)
                return None, context
        risk = self._risk(verdict, command, job, from_outside) if verdict.action == "ask" else "act"
        from ..cardwait import CROSS
        took = critical(verdict, cwd, self.grants.folders(held=True)) if verdict.action == "ask" else None
        if took is not None and (risk in ("act", "recycle") or risk.startswith(CROSS)):
            # Asked every time: no reviewer, rule, mode or earlier yes passes it (cardwait.ALONE).
            risk = "critical"
        if ruled == "ask" and risk in ("act", "recycle"):
            # The person's Ask every time: asked each time on its own, no reviewer, rule or mode passing it
            # (cardwait.PLAIN_ALONE); a costly or critical step keeps its own question.
            risk = "rule"
        mild = risk in ("act", "recycle")
        scope = self._scope(read_, verdict, cwd, grants) if verdict.action == "ask" and mild else None
        context["how"] = self._passed(scope, mode)
        if no and context["how"] == "auto_edit":
            # After a no in this turn, only what the person allowed themselves (an always-allow rule) skips a question.
            context["how"] = ""
        passed = None
        if verdict.action == "ask" and step in down:
            return down[step], context
        if verdict.action == "ask" and not context["how"] and not job and (
                guardrails.now() == guardrails.FULL or any(a.kind in ("program", "unknown") for a in verdict.reasons)):
            # A program the reader cannot follow (robocopy, tar) naming a secret's place by a word is refused before any
            # reviewer, in both sets: secrets floors hold both (secrets/test_a_secret_by_another_name.py).
            from .cmdwords import CMD_BLOCKED
            secret = dict(CMD_BLOCKED)["credentials"].search(command)
            if secret:
                guardrails.mark("local.secret_word", "refused")
                return self._refused(command, cwd, read_, reading.Verdict(
                    "refuse", [reading.Act("secrets", "secrets", f"it names {secret.group()}")])), context
        # A write the reviewer judges is judged with what it writes, one too long to show whole asked unless it is plain
        # data (`_data`); a command that runs a script, with the script's text (`_script`).
        shown, cut = _shown(job) if job else (_script(read_, cwd), False)
        cut = cut and not _data(job, verdict)
        if verdict.action == "ask" and mild and not context["how"] and mode == "auto" and not no and not cut and \
                _reviewable(verdict):
            # A program run, a step outside the granted folders, a delete to the Recycle Bin, a page opened for them
            # or a request that only fetches: the reviewer first, on the person's own words of this turn. A costly
            # step (cardwait.COSTLY) and a command from material the turn read are asked each time.
            from .. import acting, review, standing
            from ..cardwait import turn_of
            from ..crossing import turn_read
            # How many files each delete takes, as dsh's reviewer wants the count authorized with the act
            # (auto-review: "action, target, scope, effect, count or duration"); undo only when nothing in it is a
            # program's, which neither the bin nor the checkpoint keeps (Claude Code: "A file that only Bash commands
            # changed isn't tracked").
            passed = await review.decide("commands", await asyncio.to_thread(acting.asked, self.workspace), {
                "kind": "command", "where": cwd, "text": command,
                "effects": ([a.why for a in verdict.reasons][:6] + [
                    _taken(d, any(a.bounded for a in verdict.reasons)) for d in verdict.deletes][:6]),
                "only_reads": all(a.kind == "read" and not a.write for a in read_.acts),
                "undo": not any(a.kind == "program" for a in verdict.reasons),
                **({"content": shown} if shown else {}), **facts},
                ask=acting.reviewer(self.workspace), attended=True, lang=i18n.lang(self.workspace.config()),
                read=turn_read(self.workspace), rules=await asyncio.to_thread(standing.rules, self.workspace),
                turn=await asyncio.to_thread(turn_of, self.workspace))
            # The reviewer writes its reason in the interface's language, as the other gates ask it to: the person
            # reads it in the verdict's line (`why`, the card), and the model is told it as it is.
            # The reviewer's decision and reason go with the log row, so a question that came can be read from it.
            context["review"] = {"decision": passed.decision, "by": passed.by, "reason": passed.reason}
            if passed.decision == "go":
                context["how"] = "review"
            elif passed.decision == "refuse":
                self.log(command, cwd, read_, verdict, "refused", said=asked_said, how="review",
                         review=context["review"])
                down[step] = {"status": "refused", "said": asked_said, "why": words.each(passed.line),
                              "reasons": [passed.reason], "declined": passed.declined()}
                return down[step], context
            elif passed.down == "again":
                # The reviewer could not be reached, the first time this turn: not run and not a refusal; the model
                # calls it once more (review.DOWN). A second outage this turn is asked below.
                self.log(command, cwd, read_, verdict, "review_down", said=asked_said, review=context["review"])
                return {"status": "review_down", "said": asked_said}, context
            elif passed.by == "review" and passed.decision == "ask" and job and job.get("op") == "delete":
                # delete_files to the Recycle Bin that the review doubts is theirs to answer: left undone with no
                # question, their yes in the chat could never reach it, since the reviewer sees none of the
                # character's words and doubts the same step each time. A command that deletes stays not done.
                pass
            elif passed.by == "review" or (not passed.down and passed.key != "cap" and all(
                    a.kind in UNDONE for a in verdict.reasons)):
                # The review read it and did not pass it: not done, and the turn goes on another way, as Claude
                # Code's auto mode blocks an action and tells the model with no prompt to the person
                # (code.claude.com/docs/en/permission-modes). A step that reads, or changes only what undo gives
                # back, is not done when the review's answer could not be read either; any other is then asked
                # (cardwait.py), and so is any step after a second outage of the reviewer this turn, and any the
                # day's passes ran out for (review.PASSES_A_DAY: the card comes back).
                self.log(command, cwd, read_, verdict, "not_passed", said=asked_said, how="review",
                         review=context["review"])
                return {"status": "not_passed", "said": asked_said, "reason": passed.reason,
                        "why": words.each(passed.line)}, context
        if verdict.action == "ask" and not context["how"]:
            # Said in the chat in the app's own reading of the step, asked as its risk (`_risk`, cardwait.reaches).
            asked = await self._question(command, (job or {}).get("folder") or cwd, read_, verdict, card, asked_said,
                                         passed)
            if took is not None:
                asked["removing"] = took
            lines = {lang: asked[lang]["lines"] for lang in i18n.CODES}
            yes = await self.ask(asked, conversation, risk)
            if not yes:
                if yes is False:
                    no.add(step)
                status = "declined" if yes is False else "unanswered"
                self.log(command, cwd, read_, verdict, status, said=asked_said, review=context.get("review"))
                return {"status": status, "said": asked_said, "asked": lines}, context
            # What was said in the chat must still be what runs.
            again = await asyncio.to_thread(lambda: reading.judge(read_now(), grants))
            if again.action != context["verdict"].action or (
                    sorted(d["path"] for d in again.deletes) != sorted(d["path"] for d in verdict.deletes)
                    or [d["files"] for d in again.deletes] != [d["files"] for d in verdict.deletes]
                    or sorted(again.overwrites) != sorted(verdict.overwrites)):
                self.log(command, cwd, read_, again, "changed", said=asked_said)
                return {"status": "changed", "said": asked_said}, context
            context["how"] = self.cards.how
        self._wrote(turn, read_)
        return None, context

    def _worked_in(self, conversation: str, cwd: str) -> None:
        """The folder the chat's step worked in, where its next step that names none starts."""
        self.last.pop(conversation, None)
        self.last[conversation] = cwd
        while len(self.last) > 16:
            self.last.pop(next(iter(self.last)))

    def _wrote(self, turn: str, read_: reading.Reading) -> None:
        """The files a step of the turn writes, so a script among them that a later step runs is read as code."""
        if turn:
            self.wrote.setdefault(turn, set()).update(
                norm(p) for a in read_.acts for p in ([a.dest] if a.dest else []) + (a.paths if a.write else []))
            while len(self.wrote) > 16:
                self.wrote.pop(next(iter(self.wrote)))

    def _scratch_only(self, read_: reading.Reading, cwd: str, conversation: str) -> str:
        """The chat's scratch folder when the step stays inside it and so runs with no question, even after the chat
        read outside material and when its text came from that material: Windows holds it there whoever wrote it
        (scratch.py); "" for a step that reaches outside, judged as ever. All of it must hold:
        Windows' limits are on (Windows, the guards on); the step runs in the folder, which is a plain folder holding
        no link, junction or file with a second name (scratch.survey); every place it names is inside, as `norm`
        finds it through any link; it reads, makes, changes or deletes files there, asks a program its version, or runs
        Python or a PowerShell script there whose text names no place outside (SCRATCH_CODE, code.places); and it
        starts no program, opens nothing, reaches no network and installs nothing."""
        if sys.platform != "win32" or not conversation or not guards.keeper(self.home).read()["on"]:
            return ""
        place = scratch.folder(self.home, conversation)
        root = norm(place)
        if not place.is_dir() or root != os.path.normcase(os.path.abspath(place)) or not scratch.inside(
                norm(cwd), root, False) or scratch.survey(str(place)) is None:
            return ""
        for act in read_.acts:
            if (act.kind, act.what) == ("unknown", "read_outside"):
                # What the chat read before reaches nothing outside the folder from here.
                continue
            if act.unresolved or act.kind not in ("read", "change", "overwrite", "delete", "program") or (
                    act.kind == "read" and (act.what == "open" or (not act.paths and act.what != "info"))):
                return ""
            if act.kind == "program" and not self._scratch_code(act, root):
                return ""
            write = act.kind != "read" and act.kind != "program"
            named = [*act.paths, *act.listed, *(act.listing or [])]
            if not all(scratch.inside(norm(p), root, write) for p in named) or (
                    act.dest and not scratch.inside(norm(act.dest), root, True)):
                return ""
        return str(place)

    @staticmethod
    def _scratch_code(act, root: str) -> bool:
        """Code a step in the scratch folder `root` may run there: Python given as text, or a Python or PowerShell file
        inside it run by its own interpreter, whose text names no place outside the folder (code.places; a PowerShell
        script's own steps are read with the command, read.py)."""
        from .code import places
        if act.what == "inline":
            found = places(act.code, root) if act.code else None
        elif act.what == "script" and len(act.paths) == 1:
            ext = os.path.splitext(act.paths[0])[1].lower()
            path = norm(act.paths[0])
            if ext not in SCRATCH_CODE or (ext == ".py" and not act.name.lower().startswith(PYTHONS)) or not (
                    scratch.inside(path, root, True) and os.path.isfile(path)):
                return False
            if ext == ".ps1":
                return True
            with open(path, encoding="utf-8", errors="replace") as f:
                found = places(f.read(), os.path.dirname(path))
        else:
            return False
        return found is not None and all(scratch.inside(norm(p), root, False) for p in found)

    def _refused(self, command: str, cwd: str, read_: reading.Reading, verdict: reading.Verdict) -> dict:
        """A step refused, logged, with what it would have done and why, in the person's words."""
        said = words.each(lambda lang: words.refused_said(read_, verdict, lang))
        self.log(command, cwd, read_, verdict, "refused", said=said)
        return {"status": "refused", "said": said, "why": words.each(lambda lang: words.refused(verdict, lang)),
                "reasons": [a.why for a in verdict.reasons][:6],
                # Refused for how it is written (another shell, Invoke-Expression, an alias, -WhatIf): the same step
                # as one plain PowerShell command is read and judged anew.
                "unplain": bool(verdict.reasons) and all(a.kind == "hidden" and a.what != "download_run"
                                                         for a in verdict.reasons)}

    def _code(self, read_: reading.Reading, verdict: reading.Verdict, cwd: str, turn: str,
              facts: dict | None = None) -> list:
        """Code run, past what the reader sees of it (acts.CODE, code.py): a script this command writes and runs,
        with what the command's text shows; the files of code the chat's steps wrote into a folder whose tests, Makefile
        or package a runner runs, read as the reader reads a script. After the chat read outside material
        (crossing.code_outside): that, code on the command line or a script the chat's steps wrote is read by the
        reviewer with its text, off the network under a change's limits ("read_outside", `_reviewed`); a file that runs
        later (acts.RUNS_WHEN_STARTED), past this step's limits, is asked every time ("runs_later")."""
        from ..crossing import code_outside, turn_read
        from .code import file_acts, words
        # What this command writes itself counts, its code being in the command's own text.
        now = {norm(p) for a in read_.acts for p in ([a.dest] if a.dest else []) + (a.paths if a.write else [])}
        wrote = set().union(*self.wrote.values()) - now
        code = []
        for act in read_.acts:
            if act.what != "script" or not act.paths:
                continue
            path = norm(os.path.join(cwd, act.paths[0]))
            if path in now and (path.endswith((".bat", ".cmd")) or act.name.lower().startswith(OWN_SHELLS)):
                # What a shell of its own runs is read from its file (code.scripts), deletes above all: a file this
                # same command writes cannot be.
                code.append(reading.Act("hidden", "unread", f"writes {os.path.basename(path)} and runs it in a shell "
                                        "of its own in the same step, so what it runs cannot be read first (write "
                                        "the file in one step, run it in the next)"))
            elif path in now:
                # A file already there counts too: what runs is what this command writes over it.
                code += [reading.Act("program", "written", f"runs {act.paths[0]}, a script written in this task",
                                     name=os.path.basename(path), paths=[path]), *words(read_.command)]
            elif os.path.isdir(path):
                code += [a for p in sorted(wrote) if under(p, path) and p.endswith(CODE_FILES) and os.path.isfile(p)
                         for a in file_acts(p, False)]
        ran_written = any(a.what == "script" and a.paths and norm(os.path.join(cwd, a.paths[0])) in wrote
                          for a in read_.acts)
        later = any(a.what in RUNS_WHEN_STARTED for a in read_.acts + verdict.reasons)
        given = later or any(a.what == "inline" for a in read_.acts + verdict.reasons)
        read, facts = turn_read(self.workspace), {} if facts is None else facts
        if (code or ran_written or given) and code_outside(read):
            # A file that runs later is asked in the full set; the lean set tells the reviewer what was read.
            later = later and guardrails.settle(guardrails.Finding(
                "local.later_after_material", {"kinds": ", ".join(sorted(k for k, v in read.items() if v))}),
                facts) is not None
            code.append(reading.Act("unknown", "runs_later", "it makes a file that runs later, after the chat read "
                                    "outside material") if later else
                        reading.Act("unknown", "read_outside", "it comes after the chat read outside material"))
        return code

    async def _question(self, command: str, cwd: str, read_: reading.Reading, verdict: reading.Verdict,
                        card: dict | None, asked_said: dict, passed) -> dict:
        """The question said in the chat for a step: the app's own lines for it, a file tool's own lines and
        difference, why the reviewer did not pass it, and the skill a command's file comes from. `cwd` is where a
        file tool's target is, not the folder it was called from."""
        asked = {"type": "command", "command": words.visible(command), "cwd": words.visible(cwd),
                 "where": words.folder_names(cwd),
                 **words.each(lambda lang: {
                     "title": asked_said[lang],
                     # A file tool's difference says what an overwrite line would, only better.
                     "lines": [words.visible(line) for line in (card or {}).get(lang, {}).get("lines", [])
                               + [line for kind, line in words.card_lines(read_, verdict, lang)
                                  if not (card and kind == "overwrite")]]})}
        if any(a.kind == "rule" for a in verdict.reasons):
            # Asked because the person's Ask every time row for a program it runs says so (rules.py).
            for lang in i18n.CODES:
                asked[lang]["lines"].insert(0, i18n.t("setup_rules.asked", lang))
        if (card or {}).get("diff"):
            # An edit's whole difference, with its indentation (activity.js draws it).
            asked["diff"] = card["diff"]
        # How many items it deletes, or files it replaces: what a costly step's sentence and button name (asked.py).
        replaced = verdict.overwrites + [p for a in verdict.reasons if a.kind == "overwrite" for p in a.paths]
        if verdict.deletes or replaced:
            asked.update(count=len(verdict.deletes) or len(set(replaced)),
                         removes="delete" if verdict.deletes else "replace")
        if passed is not None:
            # Why the reviewer did not pass it, in one line (under the question's fold, asked.py).
            for lang in i18n.CODES:
                asked[lang]["review"] = passed.line(lang)
        # A command that names a file in a skill's folder says which skill it comes from (skills/store.py).
        from ..skills.store import FROM_SKILL, skill_in
        skill = await asyncio.to_thread(skill_in, command, self.home)
        if skill:
            asked["skill"] = skill
            for lang in i18n.CODES:
                # Until FROM_SKILL holds every language, the others keep the English line they fell back to.
                asked[lang]["lines"].insert(0, FROM_SKILL.get(lang, FROM_SKILL["en"]).format(name=skill))
        return asked

    async def do(self, command: str, conversation: str, folder: str, limit_s: float, turn: str,
                 said_no: bool = False, from_outside: bool = False, batch: int = 0) -> dict:
        not_now = self.ready(conversation)
        if not_now:
            return not_now
        if said_no:
            self.said_no.setdefault(turn, set()).add(ELSEWHERE)
        async with self.busy:
            outcome, context = await self.judged(command, conversation, folder, turn=turn, from_outside=from_outside,
                                                 batch=batch)
            if outcome:
                return outcome
            # The files its reading names are kept first; what Remove-Item moved to the bin is listed as it runs.
            kept = self.checkpoints.turn(turn, conversation)
            paths, moves = checkpoint.targets(context["read"])
            await asyncio.to_thread(kept.before, paths + context["verdict"].overwrites)
            # In the scratch folder, what its code makes is found by looking before and after.
            here = context.get("scratch", "")
            before = await asyncio.to_thread(scratch.survey, here) if here else None
            stop = threading.Event()
            watcher = asyncio.create_task(self._watch(conversation, stop))
            # The code view follows it as it runs (/api/shell/running): the command, its folder and each line.
            self.running = {"started": time.monotonic(), "last": "", "turn": turn, "command": command,
                            "conversation": conversation, "cwd": context["cwd"], "live": running.Live(), "run": os.urandom(4).hex()}
            try:
                done = await asyncio.to_thread(running.run, command, context["cwd"], tier=context["tier"],
                                               online=context["online"], home=self.home, limit_s=limit_s, stop=stop,
                                               progress=self.running, scratch_folder=here)
            except confine.Unconfined as e:
                # Never run without Windows' limits.
                self.log(command, context["cwd"], context["read"], context["verdict"], "unconfined", said=context["said"])
                return {"status": "error", "message": f"Windows' limits for this command could not be set up "
                                                      f"({e.strerror or e}), so it was not run."}
            finally:
                watcher.cancel()
                self.running = None
            if done["unready"]:
                # Its PowerShell never got as far as the command: nothing of it ran, and that is no result of it.
                self.log(command, context["cwd"], context["read"], context["verdict"], "unready", said=context["said"])
                return {"status": "unready"}
            await asyncio.to_thread(mark_fetched, context["read"])
            # When Windows' limits stopped it: which one and why, in one line for the model.
            done["limit"] = guards.refused_line(done["err"] + "\n" + done.get("native", ""), context["tier"],
                                                context["online"], self.home)
            # The list of what the bin could not take comes from a file the command itself could write: only what
            # the gate read this command as deleting is asked about. Compared as written, never through a link: a
            # link deleted as itself does not stand for what it points to.
            listed = [_plain(d["path"]) for d in context["verdict"].deletes]
            past = await self._past_bin(
                [p for p in done["unbinned"] if "\0" not in p and any(
                    _plain(p) == d or _plain(p).startswith(d + os.sep) for d in listed)],
                conversation, kept, context, confined=True)
            if past and past["answer"] is False:
                self.said_no.setdefault(turn, set()).add(("step", command, context["cwd"], ""))
            after = await asyncio.to_thread(scratch.survey, here) if before is not None else None
            if after is not None:
                kept.noticed(*scratch.changes(before, after))
            await asyncio.to_thread(self._moved_out, moves)
            changes = await asyncio.to_thread(self._kept, kept, moves, done["recycled"], (past or {}).get("destroyed"))
            self.log(command, context["cwd"], context["read"], context["verdict"], "ran", done, said=context["said"],
                     how=context["how"], review=context.get("review"))
            return {"status": "done", "said": context["said"], "asked": context["how"] in PRESSED, "how": context["how"],
                    "cwd": context["cwd"], "changes": changes, "came_in": await asyncio.to_thread(
                        _came_in, context["read"]), **done, **({"past_bin": past} if past else {}),
                    **({"scratch": True} if here else {}),
                    # What it printed holds the clipboard, which anything may have put there (design 3.4, L12).
                    **({"clipboard": True} if any(
                        (a.kind, a.what) == ("outside", "clipboard") for a in context["read"].acts) else {})}

    def _moved_out(self, moves: list) -> None:
        """What a step moved out of a scratch folder takes its new place's label (scratch.unlabel)."""
        root = self.grants.places.scratch
        for src, to in moves:
            # Into a folder that was there, the item lands inside it by its own name (checkpoint.Turn.after).
            inside = os.path.join(to, os.path.basename(src.rstrip("\\/")))
            item = inside if os.path.isdir(to) and os.path.lexists(inside) else to
            if under(norm(os.path.dirname(src.rstrip("\\/"))), root) and not under(norm(item), root):
                scratch.unlabel(item)

    def _kept(self, kept: checkpoint.Turn, moves: list, recycled: list, destroyed: list | None = None) -> int:
        """The turn's list of changes brought up to date after a step; how many it gained."""
        changes = kept.after(moves, recycled, destroyed or [])
        if changes:
            self.checkpoints.prune()
        return changes

    async def _past_bin(self, unbinned: list[str], conversation: str, kept: checkpoint.Turn,
                        context: dict, confined: bool = False) -> dict | None:
        """What the Recycle Bin cannot take (its volume has none, or the item is larger than the bin holds;
        files.recycle and run.BIN leave it where it was): asked on a card of its own before it is deleted for good, as
        Windows asks "Cannot move “%1” to the Recycle Bin. Do you want to permanently delete it?" (shell32) and VS Code "Failed to delete using the
        Recycle Bin. Do you want to permanently delete instead?" (fileActions.ts); never destroyed without that yes
        (freedesktop Trash spec: "MUST NOT erase the file without user confirmation"). Each path is measured against
        its bin here again, in the app's own process, so a path that only claims to be one is not asked about. The
        card names the very paths, and its yes is the only one that deletes for good: the step's own question, even
        one that said the bin holds nothing back, does not stand in for it. After their yes, plain files the turn's
        checkpoint can hold are copied first, so undo puts them back, as VS Code keeps undo data for a permanently
        deleted file and calls a folder irreversible. What a command was to delete (`confined`) is deleted inside the Windows limits that command ran under
        (`context`: its tier), so what its token cannot reach stays; a file tool's in the app's own process, as the
        tool itself works. The person's stop ends either.
        {"asked", "answer", "destroyed", "kept", "left", "partly"}, or None when there is nothing to ask."""
        asked = [p for p in dict.fromkeys(unbinned)
                 if os.path.lexists(p) and await asyncio.to_thread(files.bin_refuses, p)]
        if not asked:
            return None
        if not self.turn_on(conversation):
            # The turn ended (they stopped it): nothing is asked after it, and nothing deleted.
            return {"asked": asked, "answer": None, "destroyed": [], "kept": [], "left": asked, "partly": []}
        copied = [p for p in asked if os.path.isfile(p) and not os.path.islink(p)
                  and os.path.getsize(p) <= checkpoint.KEEP_MAX]
        rest = len(asked) - 10

        def title(lang: str) -> str:
            if len(asked) > 1:
                return words.t("cardDeleteMany", lang, count=len(asked))
            return words.t("cardDeleteOne", lang, name=words.quote(os.path.basename(asked[0].rstrip("\\/")), lang))

        card = {"type": "command", "command": "", "cwd": "", "where": words.each(lambda lang: ""), "count": len(asked),
                "removes": "unbinned_kept" if len(copied) == len(asked) else "unbinned",
                **words.each(lambda lang: {
                    "title": title(lang),
                    "lines": [words.visible(p) for p in asked[:10]]
                    + ([words.t("moreNotShown", lang, count=rest)] if rest > 0 else [])})}
        answer = await self.ask(card, conversation, "delete")
        if not answer:
            return {"asked": asked, "answer": answer, "destroyed": [], "kept": [], "left": asked, "partly": []}
        copied = await asyncio.to_thread(self._copies, kept, copied)
        stop = threading.Event()
        watcher = asyncio.create_task(self._watch(conversation, stop))
        self.running = {"started": time.monotonic(), "last": ""}
        try:
            if confined:
                await asyncio.to_thread(running.destroy, asked, context["tier"], context["online"], self.home, stop,
                                        self.running)
            else:
                await asyncio.to_thread(files.destroy, asked, stop)
        finally:
            watcher.cancel()
            self.running = None
        left = [p for p in asked if os.path.lexists(p)]
        destroyed = [p for p in asked if p not in left]
        # A folder that could not be deleted whole may have lost some of what it held.
        return {"asked": asked, "answer": True, "destroyed": destroyed, "kept": [p for p in copied if p in destroyed],
                "left": left, "partly": [p for p in left if os.path.isdir(p) and not os.path.islink(p)]}

    @staticmethod
    def _copies(kept: checkpoint.Turn, paths: list[str]) -> list[str]:
        """Those of `paths` (plain files) the turn's checkpoint now holds a copy of; one that cannot be read is not
        among them."""
        held = []
        for path in paths:
            try:
                kept.keep([path])
            except OSError:
                continue
            held.append(path)
        return held

    def _made_new(self, args: dict, base: str) -> bool:
        """Whether a write makes a new file and would not be refused with no question (`judged`: read-only mode, a
        never act, a protected place). A refusal comes first, so the skill coming back instead never tells whether
        a file is in a secret's place (Grants.blocked: "not even whether it is there")."""
        if self.mode() == "read":
            return False
        place = filejob._place(args.get("path") or "", base, self.grants)
        acts = files.acts({"op": "write", "path": place, "folder": os.path.dirname(place)}, base)
        verdict = reading.judge(reading.Reading("", base, acts, []), self.grants)
        return verdict.action not in ("refuse", "invalid", "bin") and not os.path.exists(place)

    async def file(self, op: str, args: dict, conversation: str, folder: str, turn: str,
                   said_no: bool = False, from_outside: bool = False, skill_first: bool = False,
                   look_at: bool = True, batch: int = 0) -> dict:
        """One file tool: made ready and checked (filejob.prepare), judged by its paths (files.acts: the same folder
        question, question and refusal as a command doing it), then done in Python (filejob.perform). With
        `skill_first`, a write that would make a new file is not done and nothing is asked: the character hands the
        model the skill it is made with instead (skills/tool.py MADE_WITH), unless it is refused (`_made_new`). With
        `look_at` false nobody can look at pictures of what was made (shell/tool.py `_can_look`), so none are drawn.
        "took": the seconds each stage ended at, for the developers' log (shell/tool.py)."""
        not_now = self.ready(conversation)
        if not_now:
            return not_now
        if said_no:
            self.said_no.setdefault(turn, set()).add(ELSEWHERE)
        began, took = time.monotonic(), {}

        def mark(stage: str) -> None:
            took[stage] = round(time.monotonic() - began, 1)
        async with self.busy:
            mark("queued")
            base, ask_first = self.cwd_for(folder, conversation)
            if ask_first or (not base and folder and os.path.isdir(folder)):
                # A folder not granted, often the parent of a granted one when the model split a path: the paths
                # are joined to it and judged on their own (asking for a folder only when they lie outside).
                base, folder = ask_first or os.path.realpath(folder), ""
            if not base:
                return {"status": "bad_folder"}
            if skill_first and await asyncio.to_thread(self._made_new, args, base):
                return {"status": "skill_first"}
            try:
                job = await asyncio.to_thread(filejob.prepare, op, args, base, self.grants)
            except ValueError as e:
                return {"status": "error", "message": str(e)}
            # Before the gate, so a change that would not be done is never asked about.
            unread, stale = await asyncio.to_thread(
                lambda: guardrails.older("shell").unread(self, job, args, conversation) or ("", False))
            if unread:
                return {"status": "error", "message": unread}
            if job["op"] == "open" and downloaded(job["path"]) and guardrails.older("shell").unread_run():
                # A program or script that came from the web is never opened in the full set; the lean set asks.
                said = words.in_each("refused.downloaded")
                self.grants.log({"command": f"open {job['path']}", "outcome": "refused", "why": ["downloaded"]})
                return {"status": "refused", "said": said, "why": said, "reasons": ["it came from the web"]}
            command = files.call(job)
            outcome, context = await self.judged(command, conversation, folder, card=job.get("card"), job=job,
                                                 turn=turn, from_outside=from_outside, batch=batch)
            mark("judged")
            if outcome:
                return {**outcome, "took": took}
            kept = self.checkpoints.turn(turn, conversation)
            moves = [(m["from"], m["to"]) for m in job["moves"]] if job["op"] == "move" and not job["copy"] else []
            await asyncio.to_thread(kept.before, [job["path"]] if job["op"] == "write" else
                                    [m["to"] for m in job["moves"]] if job["op"] == "move" else [])
            try:
                out = await asyncio.to_thread(filejob.perform, job, self.grants, self.home)
            except OSError as e:
                out = f"Failed: {e.strerror or e} ({e.filename or ''})"
                self.log(command, context["cwd"], context["read"], context["verdict"], "failed",
                         {"code": 1, "out": out, "seconds": 0, "timed_out": False, "stopped": False})
                return {"status": "error", "message": out,
                        "changes": await asyncio.to_thread(self._kept, kept, moves, [])}
            if job.get("span"):
                await asyncio.to_thread(self._read_lines, conversation, job["path"], job["span"])
            elif job["op"] == "write" and not stale:
                # Its own write counts as a read [own choice: the docs are silent]; after a stale edit the other
                # changes are still unseen, so the next change is told again.
                await asyncio.to_thread(self._saw, conversation, job["path"])
            if stale:
                out += STALE_EDIT.format(path=job["path"])
            past = await self._past_bin(job.get("unbinned") or [], conversation, kept, context)
            if past and past["answer"] is False:
                self.said_no.setdefault(turn, set()).add(("step", command, context["cwd"], ""))
            await asyncio.to_thread(self._moved_out, moves)
            changes = await asyncio.to_thread(
                self._kept, kept, moves, job.get("recycled") or [], (past or {}).get("destroyed"))
            said = job.get("said") or context["said"]
            if job["op"] == "delete" and job.get("recycled") != job["paths"]:
                # Not all of it went to the bin: the step's line says what came of each part.
                moved, gone = len(job.get("recycled") or []), len((past or {}).get("destroyed") or [])
                left = sum(os.path.lexists(p) for p in job["paths"])
                said = words.in_each("deleteOutcome", moved=moved, gone=gone, left=left)
            self.log(command, context["cwd"], context["read"], context["verdict"], "ran",
                     {"code": 0, "out": out, "seconds": 0, "timed_out": False, "stopped": False},
                     said=said, how=context["how"], review=context.get("review"))
            mark("done")
            if look_at and job["op"] in ("write", "edit") and os.path.splitext(job["path"])[1].lower() in look.KINDS:
                # A deck or a document made or changed comes back with pictures of it, as the panel draws it, for the
                # model to check before it gives it to them (look.py).
                job["pictures"] = await look.pictures(self.home, job["path"])
                out += (" Pictures of it as the app shows it follow: look at each before you give it to them, and fix "
                        "what is off." if job["pictures"] else " It could not be drawn to look at.")
                mark("drawn")
            return {"status": "done", "out": out, "said": said, "took": took, **_view(job),
                    "asked": context["how"] in PRESSED, "how": context["how"], "cwd": context["cwd"], "changes": changes,
                    "came_in": await asyncio.to_thread(_came_in, context["read"]),
                    **({"pictures": job["pictures"]} if job.get("pictures") else {}),
                    **({"past_bin": past} if past else {}), **({"scratch": True} if context.get("scratch") else {})}

    def present(self, paths: list, conversation: str, folder: str, turn: str) -> dict:
        """The files the model gives the person (present_files, library.py): each a plain file the character may
        read with no question, never a link or a place never touched; one in this chat's scratch folder is copied
        into the library. {"status", "shown": names, "refused": a line each}."""
        base = self.cwd_for(folder, conversation)[0] if folder else ""
        here = norm(scratch.folder(self.home, conversation)) if conversation else ""
        shown, refused = [], []
        for given in paths:
            path = given if os.path.isabs(given) or not base else os.path.join(base, given)
            if not os.path.isabs(path):
                refused.append(f"{given}: name it in full, or with `folder`")
                continue
            if not library.plain(path):
                refused.append(f"{given}: no such file (a folder or a link is not given)")
                continue
            real = norm(path)
            # A file tool's reach: a copy kept in the library from an earlier chat is given again.
            if self.grants.places.blocked(real, False, kept=True) or not self.grants.open(real, False, kept=True):
                refused.append(f"{given}: a place the app does not show; copy it to this chat's scratch folder first")
                continue
            copy = bool(here) and under(real, here) and real != here
            if copy and os.path.getsize(path) > PRESENT_COPY_MAX:
                refused.append(f"{given}: larger than {PRESENT_COPY_MAX >> 20} MB, too large to keep a copy of; move "
                               "it to one of their folders with move_files, then present it there")
                continue
            row = library.keep(self.home, conversation, turn, os.path.realpath(path), copy)
            shown.append(row["name"])
        return {"status": "done" if shown else "refused", "shown": shown, "refused": refused}

    async def _watch(self, conversation: str, stop: threading.Event) -> None:
        """The turn ended in the chat (stopped, or the page went away): the command's tree is ended."""
        while True:
            await asyncio.sleep(0.5)
            if not self.turn_on(conversation):
                stop.set()
                return

    def view(self) -> dict:
        folders = self.grants.folders()
        granted, read_only = {norm(p) for p in folders}, self.grants.read_only()
        return {
            "elevated": running.elevated(), "mode": self.mode(),
            # Each name under every interface language's code.
            "folders": [{"path": p, **words.folder_names(p), "read_only": norm(p) in read_only} for p in folders],
            "rules": [{"program": r["program"], "shown": r["shown"], "folder": r["folder"],
                       **words.folder_names(r["folder"])} for r in self.grants.rules()],
            "known": [{**row, **words.in_each(f"folders.{row['key']}"), "granted": norm(row["path"]) in granted}
                      for row in known_folders()],
            "never": [words.in_each(f"never.{key}") for key in NEVER],
            "limits": self.limits(),
        }

    def limits(self) -> dict | None:
        """Settings' Windows limits: their level, the guards' places that could not be closed, and the optional
        hardening."""
        if sys.platform != "win32":
            return None
        kept = guards.keeper(self.home).view()
        places = [row for row in kept["places"] if row["why"] != "app"]
        hardening = netguard.state(self.desktop)
        return {"level": limit_level(kept["on"], hardening["on"]), "guards": kept["on"],
                "failed": [row["path"] for row in places if row["failed"]], "hardening": hardening}


def mount(app, workspace, body) -> None:
    from ..panels.runtime import WINDOW_HEADER

    def shell() -> Shell:
        if getattr(app.state, "shell", None) is None:
            app.state.shell = Shell(app, workspace)
        return app.state.shell

    # The PowerShells kept for reading and for running commands end with the app.
    app.state.closers += [running.SPARE.close, reading.PARSER.close]
    # The chats' scratch folders nothing changed in for a while go at the start (scratch.prune).
    threading.Thread(target=scratch.prune, name="scratch-prune", daemon=True).start()

    @app.get("/api/shell")
    async def shell_view():
        return await asyncio.to_thread(shell().view)

    def own_page(request: Request) -> bool:
        """The app window's own page on this computer, the only place what the character may do is widened from (a
        yes typed in its chat, a choice in Settings, the settings tool past its gate), never the service or another
        tab; with no window (a page in a browser on this computer), the page there."""
        window = getattr(app.state, "window", None)
        return window is None or window.is_own_page(request.headers.get(WINDOW_HEADER, ""))

    @app.post("/api/shell")
    async def shell_change(request: Request):
        """Settings › Privacy & security: the one acting mode (off, read only, automatic review), a folder granted (a
        read-only one made sortable, or one set to read only) or taken back, an always-allow rule taken back, and
        Windows' limits. Turning off, taking back and tightening need no more than this computer; raising the mode or
        lowering the limits needs the app's own page."""
        from ..acting import MODES, Modes
        payload = await body(request)
        grants = shell().grants
        if payload.get("mode") in MODES:
            mode = payload["mode"]
            if MODES.index(mode) > MODES.index(shell().mode()) and not own_page(request):
                return _error("local_only", 403)
            await asyncio.to_thread(Modes(shell().desktop).set, mode)
            desk = getattr(app.state, "desk", None)
            if mode == "off" and desk is not None:
                # Off stops every place the character acts in: a program task under way ends here.
                await desk.end("stopped", "turned off in Settings")
        elif isinstance(payload.get("forget"), dict):
            rule = payload["forget"]
            await asyncio.to_thread(grants.forget, str(rule.get("program") or ""), str(rule.get("folder") or ""))
        elif isinstance(payload.get("add"), str) and payload["add"].strip():
            # "read_only": true grants it, or sets one granted already, the person's own folders too, to read only.
            place, read_only = os.path.expandvars(payload["add"].strip().strip('"')), payload.get("read_only") is True
            # A folder granted, or made sortable, is a rule that lets it do more: the app's own page alone (rulespage.py).
            if await asyncio.to_thread(grants.decision, norm(place), not read_only) != "allow" and not own_page(request):
                return _error("local_only", 403)
            why = await asyncio.to_thread(grants.add, place, read_only)
            if why:
                return _error(f"folder_{why}")
            await asyncio.to_thread(grants.log, {"granted": payload["add"].strip(), "outcome": "granted_in_settings"})
        elif isinstance(payload.get("remove"), str):
            await asyncio.to_thread(grants.remove, payload["remove"])
        elif payload.get("limits") in LIMITS and sys.platform == "win32":
            level, now = payload["limits"], await asyncio.to_thread(shell().limits)
            if LIMITS.index(level) < LIMITS.index(now["level"]) and not own_page(request):
                return _error("local_only", 403)
            failed = await asyncio.to_thread(set_limits, shell().home, shell().desktop, level, now)
            if failed:
                return _error(f"hardening_{failed}")
        else:
            return _error("generic")
        return await asyncio.to_thread(shell().view)

    @app.post("/api/shell/pick")
    async def shell_pick():
        """Settings' “Choose a folder”: the system's folder dialog over the app window (pywebview's FileDialog.FOLDER), and the
        folder picked granted. What the person picks there is their choice; cancelled, nothing changes."""
        window = getattr(app.state, "window", None)
        if window is None:
            return _error("no_window")
        picked = await asyncio.to_thread(window.pick_folder)
        if picked:
            why = await asyncio.to_thread(shell().grants.add, picked)
            if why:
                return _error(f"folder_{why}")
            await asyncio.to_thread(shell().grants.log, {"granted": picked, "outcome": "granted_in_settings"})
        return await asyncio.to_thread(shell().view)

    @app.get("/api/shell/log")
    async def shell_log(n: int = 40):
        return {"rows": await asyncio.to_thread(shell().grants.log_rows, max(1, min(n, 200)))}

    @app.post("/api/shell/log")
    async def shell_log_clear(request: Request):
        if (await body(request)).get("clear") is not True:
            return _error("generic")
        await asyncio.to_thread(shell().grants.clear_log)
        return {"rows": []}

    @app.post("/api/shell/read")
    async def shell_read(request: Request):
        """The plain words for a command before it is judged: the step log's line while it runs. The reading is kept
        for the /api/shell/do that follows, and a PowerShell is made ready to run it meanwhile."""
        payload = await body(request)
        command = payload.get("command")
        if not isinstance(command, str) or not command.strip():
            return _error("generic")
        if shell().mode() != "off":
            await asyncio.to_thread(running.SPARE.warm)
        place = shell().cwd_for(str(payload.get("folder") or ""), str(payload.get("conversation") or ""))[0]
        cwd = place or os.environ.get("USERPROFILE", "")
        read_ = await asyncio.to_thread(reading.read, command, cwd)
        shell().kept_read = (command, cwd, time.monotonic(), read_)
        return words.each(lambda lang: {"ing": words.summary(read_, lang, "ing"),
                                        "ed": words.summary(read_, lang, "ed")})

    @app.post("/api/shell/enable")
    async def shell_enable(request: Request):
        """turn_on for commands and files from the character's turn (turnon.py): the one question that turns them
        on and grants the folder named. Waits for the person's yes."""
        payload = await body(request)
        conversation = payload.get("conversation")
        if not isinstance(conversation, str):
            return _error("generic")
        return await shell().enable(str(payload.get("folder") or "").strip(), conversation)

    @app.post("/api/shell/do")
    async def shell_do(request: Request):
        """One command from the character's turn: judged, asked about, run, refused. Waits for the person's yes."""
        payload = await body(request)
        command, conversation, turn = payload.get("command"), payload.get("conversation"), payload.get("turn")
        if not isinstance(command, str) or not command.strip() or not isinstance(conversation, str) or \
                not isinstance(turn, str) or not TURN.fullmatch(turn):
            return _error("generic")
        limit = payload.get("limit")
        limit_s = float(limit) if isinstance(limit, (int, float)) and not isinstance(limit, bool) else running.TIME_LIMIT_S
        return await shell().do(command.strip(), conversation, str(payload.get("folder") or ""),
                                max(5.0, min(limit_s, guardrails.limits("local").time_max_s)), turn, payload.get("said_no") is True,
                                payload.get("from_outside") is True, _batch(payload))

    @app.post("/api/shell/file")
    async def shell_file(request: Request):
        """One file tool from the character's turn (read, list, search, write, edit, open, move, delete), through
        the same gate as a command. Waits for the person's yes."""
        payload = await body(request)
        op, args, conversation, turn = payload.get("op"), payload.get("args"), payload.get("conversation"), payload.get("turn")
        if not isinstance(op, str) or not isinstance(args, dict) or not isinstance(conversation, str) or \
                not isinstance(turn, str) or not TURN.fullmatch(turn):
            return _error("generic")
        return await shell().file(op, args, conversation, str(payload.get("folder") or ""), turn,
                                  payload.get("said_no") is True, payload.get("from_outside") is True,
                                  payload.get("skill_first") is True, payload.get("look") is not False, _batch(payload))

    @app.post("/api/shell/present")
    async def shell_present(request: Request):
        """present_files from the character's turn: the files it gives the person, a card each under its reply."""
        payload = await body(request)
        paths, conversation, turn = payload.get("paths"), payload.get("conversation"), payload.get("turn")
        if not isinstance(paths, list) or not all(isinstance(x, str) and x.strip() for x in paths) or not paths or \
                not isinstance(conversation, str) or not isinstance(turn, str) or not TURN.fullmatch(turn):
            return _error("generic")
        return await asyncio.to_thread(shell().present, [x.strip() for x in paths], conversation,
                                       str(payload.get("folder") or ""), turn)

    @app.get("/api/shell/changes")
    async def shell_changes(turn: str = ""):
        """A turn's changes to files, for the fold “Changes in this reply” under its reply (activity.js)."""
        if not TURN.fullmatch(turn) or not shell().checkpoints.has(turn):
            return _error("generic", 404)
        return await asyncio.to_thread(lambda: shell().checkpoints.turn(turn).view())

    @app.post("/api/shell/undo")
    async def shell_undo(request: Request):
        """“Undo these changes”: the person's press on the app's own page puts the turn's files back, never the service's.
        Not while a command or a file tool is at work."""
        if not own_page(request):
            return _error("local_only", 403)
        turn = (await body(request)).get("turn")
        if not isinstance(turn, str) or not TURN.fullmatch(turn) or not shell().checkpoints.has(turn):
            return _error("generic")
        kept = shell().checkpoints.turn(turn)
        if kept.state["undone"] or kept.state.get("expired"):
            return _error("generic")
        async with shell().busy:
            done = await asyncio.to_thread(kept.undo)
        await asyncio.to_thread(shell().grants.log, {"outcome": "undone", "turn": turn, **done})
        # The developers' tool record says the turn's changes were taken back (tooltrace.py).
        await asyncio.to_thread(tooltrace.undone, workspace._runtime(), turn)
        return {**done, **(await asyncio.to_thread(kept.view))}

    @app.post("/api/shell/reveal")
    async def shell_reveal(request: Request):
        """A changed file shown in its folder in File Explorer, from the fold; the person's own click."""
        if not own_page(request):
            return _error("local_only", 403)
        payload = await body(request)
        turn, n = payload.get("turn"), payload.get("n")
        if not isinstance(turn, str) or not TURN.fullmatch(turn) or not shell().checkpoints.has(turn) or \
                not isinstance(n, int) or isinstance(n, bool):
            return _error("generic")
        items = shell().checkpoints.turn(turn).state["items"]
        if not 0 <= n < len(items) or items[n]["op"] in ("deleted", "removed"):
            return _error("generic")
        place = items[n].get("dest") or items[n]["path"]
        if not os.path.lexists(place):
            return _error("gone", 404)
        if not os.environ.get("SHELL_OPEN_DRY"):
            subprocess.Popen(["explorer.exe", "/select,", os.path.normpath(place)])
        return {"ok": True}

    def made_place(turn, n) -> tuple[str, str, bool] | None:
        """File `n` the turn `turn` gave the person as library.place finds it now: its real path, its name and
        whether it is the library's copy; None for anything else, and for a turn whose changes were taken back."""
        if not isinstance(turn, str) or not TURN.fullmatch(turn) or not isinstance(n, int) or isinstance(n, bool):
            return None
        if shell().checkpoints.has(turn) and shell().checkpoints.turn(turn).state["undone"]:
            return None
        return library.place(shell().home, turn, n, shell().grants.places)

    async def made_pressed(request: Request) -> tuple[tuple, tuple[str, str, bool]] | JSONResponse:
        """The row a press in the panel names, (turn, n), and its file now, from the app's own page; the refusal
        otherwise."""
        if not own_page(request):
            return _error("local_only", 403)
        payload = await body(request)
        row = (payload.get("turn"), payload.get("n"))
        found = await asyncio.to_thread(made_place, *row)
        return (row, found) if found else _error("gone", 404)

    @app.get("/api/shell/made/list")
    async def shell_made_list(turn: str = ""):
        """The files a turn gave the person that are still there, a card each under its reply (madefiles.js)."""
        if not TURN.fullmatch(turn) or (shell().checkpoints.has(turn) and shell().checkpoints.turn(turn).state["undone"]):
            return {"files": []}
        return {"files": await asyncio.to_thread(library.listed, shell().home, turn, shell().grants.places)}

    @app.get("/api/shell/made")
    async def shell_made(turn: str = "", n: int = -1):
        """One of them for the panel beside the chat: its kind and size, and its text or whether its picture shows."""
        found = await asyncio.to_thread(made_place, turn, n)
        try:
            return await asyncio.to_thread(made.view, found[0], found[1], found[2]) if found else _error("gone", 404)
        except OSError:
            return _error("gone", 404)

    @app.post("/api/shell/made/reveal")
    async def shell_made_reveal(request: Request):
        """“Show in folder” for a file given where it is, in File Explorer; the person's own click. A library copy
        has no folder of theirs to show."""
        pressed = await made_pressed(request)
        if isinstance(pressed, JSONResponse):
            return pressed
        real, _, kept = pressed[1]
        if kept:
            return _error("generic", 403)
        if not os.environ.get("SHELL_OPEN_DRY"):
            subprocess.Popen(["explorer.exe", "/select,", os.path.normpath(real)])
        return {"ok": True}

    @app.get("/api/shell/made/picture")
    async def shell_made_picture(turn: str = "", n: int = -1):
        """A picture among them, its bytes as they are, for the panel's <img> (a blob the page makes)."""
        found = await asyncio.to_thread(made_place, turn, n)
        try:
            shown = found and await asyncio.to_thread(made.picture, found[0])
        except OSError:
            shown = None
        return Response(shown[0], media_type=shown[1]) if shown else _error("gone", 404)

    @app.post("/api/shell/made/save")
    async def shell_made_save(request: Request):
        """“Save a copy”: the system's Save As dialog over the app window, the file's name in it (pywebview's
        FileDialog.SAVE, where Windows asks before a file is replaced), and a copy where the person chose; cancelled,
        nothing is written. The file is looked at again once the dialog closes."""
        pressed = await made_pressed(request)
        if isinstance(pressed, JSONResponse):
            return pressed
        row, (_, name, _) = pressed
        window = getattr(app.state, "window", None)
        if window is None:
            return _error("no_window")
        target = await asyncio.to_thread(window.pick_save, name)
        if not target:
            return {"saved": False}
        found = await asyncio.to_thread(made_place, *row)
        if not found:
            return _error("gone", 404)
        try:
            await asyncio.to_thread(made.save_copy, found[0], target)
        except OSError:
            return _error("generic")
        return {"saved": True}

    @app.post("/api/shell/made/open")
    async def shell_made_open(request: Request):
        """“Open”: the file in its own program, the person's own click; never a file that runs code when opened."""
        pressed = await made_pressed(request)
        if isinstance(pressed, JSONResponse):
            return pressed
        _, (real, name, _) = pressed
        if not made.opens(name):
            return _error("generic", 403)
        if not os.environ.get("SHELL_OPEN_DRY"):
            from ..panels.desk import open_path
            try:
                await asyncio.to_thread(open_path, Path(real))
            except OSError:
                # No program is set to open this kind of file.
                return _error("generic")
        return {"ok": True}

    @app.post("/api/shell/made/copy")
    async def shell_made_copy(request: Request):
        """“Copy file”: the file on the clipboard as a file, to be pasted into a mail or another chat (Windows)."""
        if sys.platform != "win32":
            return _error("generic", 404)
        pressed = await made_pressed(request)
        if isinstance(pressed, JSONResponse):
            return pressed
        if not os.environ.get("SHELL_OPEN_DRY"):
            try:
                await asyncio.to_thread(made.to_clipboard, pressed[1][0])
            except OSError:
                # Another program holds the clipboard.
                return _error("generic")
        return {"copied": True}

    @app.get("/api/shell/running")
    async def shell_running(turn: str | None = None, run: str = "", after: int = 0):
        """The command running now: seconds so far and the last line it printed, for the waiting row; for the code
        view of the turn that runs it (`turn`), the command too and the lines it printed, those after line `after`
        when the page already follows this run (`run`)."""
        now = shell().running
        if not now:
            return {}

        def shown(text: str) -> str:
            # Masked as the step's record will be once it is kept (pagechat.MASKED_STEP).
            return words.visible(workspace.page_text(now.get("conversation"), text))
        said = {"seconds": round(time.monotonic() - now["started"]), "last": shown(now.get("last", "")[:120])}
        if turn is None or "live" not in now or turn != now["turn"]:
            return said
        count, lines = now["live"].since(max(after, 0) if run == now["run"] else 0)
        return {**said, "run": now["run"], "command": shown(now["command"][:CMD_KEPT]), "cwd": words.visible(now["cwd"]),
                "lang": "powershell" if sys.platform == "win32" else "bash", "count": count,
                "lines": [shown(words.printed(line)) for line in lines]}

    @app.get("/api/shell/card")
    async def shell_card():
        """The gate's reading of the step waiting for the person's yes, if any (said in the chat as the character's message (cardwait.py); /api/confirm answers it)."""
        return {"card": shell().cards.card}
