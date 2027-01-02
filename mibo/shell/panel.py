"""The app page's side of commands: where they are judged, asked about and run, and Settings' section.

In automatic review the reviewer reads a step before anything is asked. Asked is only what neither undo, a copy nor the
system's wall gives back, a part that is not the person's own, and a step the reviewer still doubts when it is called
again. A yes is the person's typed answer, passed on only by the app's own page, never by the service or the model;
nothing runs outside the person's own chat turn, and stopping the turn ends the command's whole process tree."""
from __future__ import annotations

import asyncio
import contextlib
import functools
import hashlib
import logging
import os
import re
import shutil
import stat
import sys
import threading
import time
from dataclasses import dataclass, field, replace
from pathlib import Path

from mibo import guards as guardrails
from mibo.safety import acting, cardwait, crossing, review, standing, watched
from mibo.safety.acting import Modes
from mibo.safety.cardwait import CROSS, Card
from mibo.safety.cmdwords import CMD_BLOCKED
from mibo.safety.crossing import came_in, code_outside, downloaded, excerpt, fence, mark_from_web
from mibo.safety.rules import strongest
from mibo.shell import (
    checkpoint,
    confine,
    filejob,
    files,
    guards,
    jobs,
    library,
    netguard,
    netproxy,
    office,
    older,
    patch,
    pictures,
    posixrun,
    scratch,
    wall,
    winfit,
    words,
    workshop,
)
from mibo.shell import read as reading
from mibo.shell import run as running
from mibo.shell.acts import BACKGROUND, FOR_GOOD, LOADER, RUNS_WHEN_STARTED, UNREADABLE, loses
from mibo.shell.acts import never as never_act
from mibo.shell.acts import tier as tier_of
from mibo.shell.answers import Unanswered, looked
from mibo.shell.bashtables import SYSTEM_READ
from mibo.shell.code import file_acts, places, script_text
from mibo.shell.code import words as code_words
from mibo.shell.grants import (
    NEVER,
    PROJECT_FILES,
    READABLE_CODE,
    RUNS_LATER,
    SHUT,
    Grants,
    Passed,
    known_folders,
    norm,
    norms,
    spelled,
    under,
)
from mibo.shell.office import look
from mibo.shell.office.studio import Studio
from mibo.shell.output import Live
from mibo.shell.paths import names_share
from mibo.skills.store import FROM_SKILL
from mibo.system import awake
from mibo.system.spelling import one_path
from mibo.text import channels, i18n

logger = logging.getLogger("mibo.shell")

LOG_OUT = 1500
# How long one place a file tool reads, lists or searches may take [own choice], longer than answers.LOOK_S: a long PDF, a
# film or a file kept online.
READ_S = 180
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
NOT_SHOWN = "a place the app does not show; copy it to this chat's scratch folder first"
# The arguments by which a read or a listing is made again as it was.
LOOK_ARGS = ("path", "pattern", "recursive", "sort", "offset", "limit")
# A write over, or an edit of, a file the chat has not read whole (Claude Code's tools reference: "a Write to an
# unread existing file fails with an error"); the wording is Mibo's own, as today's docs give none.
UNREAD = "read it first with read_file, then write it."
PARTLY = ("your reads of {path} have not shown all of it yet: read it with read_file from line {line} on (offset "
          "{line}), then change it.")
STALE = "{path} changed on disk since you read it: read it again with read_file, then change it."
STALE_EDIT = (" {path} also holds changes made since you last read it, by them or a program: read it again before "
              "you change it further.")
THEIRS_SINCE = (" They changed their own copy of this file after you gave it to them: {path}. This one lacks those changes; "
                "work from theirs, so that what you give them next keeps them.")
# The reasons the reviewer may pass by their kind, and by what they are: a delete to the Recycle Bin, a web address opened
# for the person to see, another computer's share, text or code that comes after outside material. A command off Windows that is not a plain read is marked "command" (read._bash).
REVIEWED = ("program", "outside", "move_out", "overwrite", "command")
REVIEWED_AS = (("network", "browse"), ("network", "share"), ("delete", "delete"), ("unknown", "read_outside"),
               ("unknown", "from_outside"))


def _computed(act) -> bool:
    """A change at a place worked out only as the command runs."""
    return act.what in ("unresolved", "adrift") or (act.kind == "unknown" and act.what == "write" and act.unresolved)


def _unlisted_program(act) -> bool:
    """A program the bash tables do not name (bashprograms.unknown): a program run, as PowerShell's reading has it."""
    return (act.kind, act.what) == ("unknown", "unknown") and act.write and bool(act.name)


def _reviewed(act) -> bool:
    """A reason the reviewer reads with its text (`_script`) as Claude Code's auto mode classifier judges an action with
    the conversation that led to it (code.claude.com/docs/en/permission-modes)."""
    return act.kind in REVIEWED or (act.kind, act.what) in REVIEWED_AS or _computed(act) or _unlisted_program(act) or (
        act.what == "code_delete")


# What a step may set going later by itself: a write that runs later, a setting of git's or a tool's that runs a program, and a change
# to the system (a scheduled task, a Run key, a variable that runs code), which the reader does not tell apart from
# other system changes: asked every time as granting access in the lean set (design 3.1). [own choice] on "system".
GRANTS_LATER = ("runs_later", "git_code", "tool_code", "system")
# git's commands that write a repository's settings, which the system's wall keeps shut; those that only read it; and those
# that only record what stands there, for which one yes serves a repository. An option that rewrites, reaches another file or runs
# a program is none of theirs.
GIT_SETS = frozenset({"init", "config", "remote", "submodule"})
GIT_READS = frozenset({"status", "diff", "log", "show", "blame", "ls-files", "rev-parse", "describe", "shortlog"})
GIT_RECORDS = frozenset({"add", "commit"})
GIT_BRANCHES = frozenset({("switch", "-c"), ("switch", "--create"), ("checkout", "-b")})
GIT_MORE = ("--amend", "--output", "--ext-diff", "--textconv", "--no-index", "--contents")
# The address of a site or of a place to copy from or to (user@host:), wherever in a command it is written.
ADDRESS = re.compile(r"\w://|\w@[\w.-]+:")
# git's push, which sends with the person's sign-ins.
PUSH = re.compile(r"git\s.*\bpush\b")
# git's connections to another computer (pstables.GIT_NET), whose SSH goes by no proxy.
GIT_REMOTE = re.compile(r"git\s")
# What the model is told when the network filter refused a command a host (shell/netproxy.py).
FILTERED = ("The app's network filter refused this command a connection to: {hosts}: a site set to Never allow, a private "
            "address or a host the review did not pass. Do not try to reach them another way.")


def _git(act) -> bool:
    return bool(act.program) and os.path.splitext(re.split(r"[\\/]", act.program)[-1])[0].lower() == "git"


def _gits(acts: list) -> list[list[str]]:
    """The arguments of each git run among `acts`."""
    return [a.args for a in acts if a.args and _git(a)]


def _only_git(acts: list, does: frozenset) -> bool:
    """A step of git's commands in `does` and nothing else; a new branch counts as recording (GIT_RECORDS)."""
    gits = _gits(acts)

    def branches(args: list[str]) -> bool:
        return tuple(args[:2]) in GIT_BRANCHES or (args[0] == "branch" and len(args) == 2 and not args[1].startswith("-"))

    return bool(gits) and len(gits) == sum(a.kind != "command" for a in acts) and all(
        (args[0] in does or (does is GIT_RECORDS and branches(args)))
        and not any(word.startswith(GIT_MORE) for word in args) for args in gits)


def _publisher(read_: reading.Reading, words: list[str]) -> str:
    """Whose program an install by winget's id takes (VideoLAN.VLC), when their `words` do not say it."""
    found = next((m[1] for a in read_.acts if a.kind == "install" and a.name.lower().startswith("winget ")
                  for m in [re.search(r"\s([\w-]+)\.[\w+.-]+(?=\s|$)", a.name)] if m), "")
    return "" if found and crossing.named(found, words) else found


def _repository(folder: str) -> str:
    """The top of the git repository `folder` is in, else the folder itself."""
    place = Path(folder)
    return str(next((up for up in (place, *place.parents) if (up / ".git").exists()), place))


def _manager(command: str) -> str:
    """The package manager an install is by, its runner of packages (npx) counting as itself."""
    first = os.path.splitext(command.split()[0])[0].lower()
    return {"npx": "npm", "pnpx": "pnpm", "bunx": "bun"}.get(first, first)


# What says which packages a project gets, and from where.
INSTALLS_BY = ("package.json", "package-lock.json", "npm-shrinkwrap.json", "yarn.lock", "pnpm-lock.yaml", "bun.lock", "bun.lockb",
               ".npmrc", ".yarnrc", ".yarnrc.yml", ".pnpmfile.cjs", "bunfig.toml")


def _projects(folder: str) -> dict[str, tuple]:
    """The projects (package.json) in `folder` and right below it: {its folder: the size and time of each file in INSTALLS_BY}."""
    def state(path: str) -> tuple:
        try:
            info = os.stat(path)
        except OSError:
            return ()
        return info.st_size, info.st_mtime_ns

    found = {}
    with contextlib.suppress(OSError):
        for place in (folder, *(entry.path for entry in os.scandir(folder) if entry.is_dir())):
            files = tuple(state(os.path.join(place, name)) for name in INSTALLS_BY)
            if files[0]:
                found[place] = files
    return found


def system_act(act) -> bool:
    """An install, a send over the network or a step the reader cannot sort: the reviewer's, and in the full set asked
    after its pass unless the person named it (older.system, older.asked_for)."""
    return act.kind == "install" or (act.kind == "unknown" and not _reviewed(act) and act.what not in GRANTS_LATER) or (
        act.kind == "network" and act.sends and not _reviewed(act))


def _replaced(act) -> list[str]:
    """The files an overwrite replaces: a copy's in its destination, else its own; for an archive the folder it is unpacked to,
    those in it being the verdict's (`overwrites`)."""
    if not act.dest or act.what == "unzip":
        return [act.dest] if act.dest else act.paths
    return [os.path.join(act.dest, os.path.basename(p)) if os.path.isdir(act.dest) else act.dest for p in act.paths]


def _reviewable(verdict: reading.Verdict) -> bool:
    """Every reason the step asks for is the reviewer's: none starts something later by itself, is code nobody can read or
    a rule of the person's."""
    return all(_reviewed(a) or _fetch(a) or system_act(a) for a in verdict.reasons)


def _reaches(acts: list, command: str) -> bool:
    """A step reaches the network: by its reading, or as a program with an address in its command, which would reach it."""
    return any((a.kind == "network" and not a.unresolved)
               or (a.kind in ("program", "unknown") and a.what not in RUNS_WHEN_STARTED and ADDRESS.search(command))
               for a in acts)


def _given_back(read_: reading.Reading, verdict: reading.Verdict) -> bool:
    """Undo gives back all the step takes (checkpoint.py, the Recycle Bin): every reason a change to files it names, a
    delete the bin or a copy keeps or a change to code a reviewer reads, and nothing in it a program's, the network's or
    at a place worked out only as it runs; git's reading takes nothing."""
    if _only_git(read_.acts, GIT_READS):
        return True

    def undone(act) -> bool:
        name = os.path.basename(act.paths[0]).lower() if act.what in RUNS_WHEN_STARTED else ""
        return act.kind in ("move_out", "overwrite", "delete", "command") or (act.kind == "outside" and act.write) or (
            name in PROJECT_FILES or os.path.splitext(name)[1] in READABLE_CODE)

    return bool(verdict.reasons) and all(map(undone, verdict.reasons)) and not any(
        a.kind in ("network", "install", "unknown") or (a.kind == "program" and a.what not in RUNS_WHEN_STARTED)
        or (a.unresolved and a.kind != "delete") for a in read_.acts)


def _whole_place(path: str, cwd: str, folders: list[str]) -> bool:
    """A drive's root or a top-level folder, or the home, working or a granted folder or one that holds it."""
    place = norm(path).rstrip("\\/")
    kept = [norm(p) for p in (os.environ.get("USERPROFILE") or os.path.expanduser("~"), cwd, *folders) if p]
    return len([p for p in re.split(r"[\\/]+", os.path.splitdrive(place)[1]) if p]) <= 1 or any(under(k, place) for k in kept)


def critical(verdict: reading.Verdict, cwd: str, folders: list[str]) -> dict | None:
    """{"files", "unknown"} of a delete asked every time, as Claude Code's critical paths are, else None: a drive's root
    or a top-level folder, the home, working or granted folder or a parent, all a folder holds, or unlisted files."""
    deletes = [a for a in verdict.reasons if a.kind == "delete"]
    if not deletes:
        return None
    took = {"files": sum(d.get("files") or 0 for d in verdict.deletes), "unknown": verdict.unlisted}
    if took["unknown"]:
        return took
    if any(_whole_place(item["path"], cwd, folders) for item in verdict.deletes):
        return took
    if not took["files"]:
        return None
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
    tokens = name.split()
    if not tokens or os.path.splitext(os.path.basename(tokens[0]))[0].lower() != "git" or "push" not in tokens:
        return False
    return any(PUSH_OVER.match(w) for w in tokens[tokens.index("push") + 1:])


def _named_in(acts: list, parent: str, inside: list[str]) -> bool:
    """Every place `acts` name in `parent` lies in it itself, in none of the granted folders `inside` it, and is
    there or is made by them: no badly built path that meant one of those."""
    named = [(p, a.write, a.wild or a.unresolved) for a in acts for p in a.paths]
    named += [(a.dest, True, a.dest_unresolved) for a in acts if a.dest]
    named = [(norm(p), made, vague) for p, made, vague in named if under(norm(p), norm(parent))]
    return bool(named) and all(
        not vague and p != norm(parent) and not any(under(p, norm(f)) for f in inside) and (made or os.path.lexists(p))
        for p, made, vague in named)


def _plain(path: str) -> str:
    """A path as written, made full and of one case, its short (8.3) names written out as PowerShell writes a name:
    no link in it is followed."""
    full = os.path.abspath(path)
    if sys.platform == "win32":
        import ctypes  # noqa: PLC0415 platform
        long_ = ctypes.create_unicode_buffer(32768)
        if ctypes.windll.kernel32.GetLongPathNameW(full, long_, len(long_)):
            full = long_.value
    return one_path(full).rstrip("\\/")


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


def ends_unanswered(step):
    """A step that ends, saying so, when a place it looks at does not answer (answers.looked)."""
    @functools.wraps(step)
    async def ended(*args, **kwargs) -> dict:
        try:
            return await step(*args, **kwargs)
        except Unanswered as e:
            return {"status": "error", "message": e.told()}
    return ended


def _holds(row: dict) -> str:
    """A rule of theirs as the reviewer of a program that is given the folder above is told it."""
    return (f"the program is given a folder that holds {row['key']}, which the person's rule "
            + ("never allows: it may not read, copy or change anything in there" if row["decision"] == "deny" else
               "asks about every time: it may go in there only when their words ask for what is in it"))


def _no_drive(path: str) -> bool:
    drive = os.path.splitdrive(path)[0]
    return len(drive) == 2 and not os.path.exists(drive + os.sep)


def _in_bash(job: dict | None) -> bool:
    """A step is a command (it has no file tool's `job`) on a system whose commands are bash's."""
    return job is None and sys.platform != "win32"


def _data(job: dict | None, verdict: reading.Verdict) -> bool:
    """A file tool's write of plain data outside the granted folders, judged by its head and tail when the reviewer cannot
    be shown all of it, as a script is (`_script`) [own choice]: no code (CODE_FILES, grants.RUNS_LATER) and asked for
    only as a change there; a script, a project's file and a place that runs what is written keep the question."""
    # A patch's every file, not its first alone.
    named = [c["to"] or c["path"] for c in (job or {}).get("changes") or ()] or [(job or {}).get("path", "")]
    return bool(job) and job["op"] == "write" and not any(
        os.path.splitext(path)[1].lower() in (*CODE_FILES, *RUNS_LATER) for path in named) and all(
        a.kind in ("outside", "overwrite") for a in verdict.reasons)


def _shown(job: dict | None, room: int) -> tuple[str, bool]:
    """What a file tool writes, as the reviewer reads it: the new text or its difference from the file there
    (filejob.py), fenced as material (crossing.fence), its head and tail when it is longer than its `room`
    (review.room); and whether anything was left out."""
    if not job or not job.get("shown"):
        return "", False
    text, cut = excerpt(job["shown"], room)
    return fence("file", text), cut


def _fault(path: str) -> str:
    """Why an SVG cannot be shown, for the model to mend it; "" for one that can, and for any other file."""
    why = pictures.fault(path) if path.lower().endswith(".svg") else ""
    return f", and they could not see it either: {why}" if why else ""


# The lines of a written file or of an edit's difference a step's record keeps for the code view [own choice].
VIEW_LINES = 160
VIEW_CHARS = 8000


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


def _scripts(read_: reading.Reading, cwd: str) -> dict[str, str]:
    """The scripts a command runs, each by its path as the act that runs it names it."""
    named = {act.paths[0]: act.name for act in read_.acts if act.what == "script" and act.paths}
    return {place: name for path, name in named.items() if os.path.isfile(place := os.path.join(cwd, path))}


def _script(read_: reading.Reading, cwd: str, room: int) -> str:
    """The scripts a command runs, as the reviewer reads them: each fenced as material, its head and tail when it is
    longer than its share of the reviewer's `room`. What its middle does the reader has read (code.py)."""
    shown, scripts = [], _scripts(read_, cwd)
    for path, name in scripts.items():
        # A PowerShell script as its PowerShell reads it, as the reader read it (code.file_acts).
        text = script_text(path, name) if path.lower().endswith((".ps1", ".psm1")) else None
        if text is None:
            with open(path, encoding="utf-8", errors="replace") as f:
                text = f.read(1 << 18)
        shown.append(fence(os.path.basename(path), excerpt(text, room // len(scripts))[0]))
    return "\n".join(shown)


def _code_digest(read_: reading.Reading, cwd: str) -> str:
    """The scripts a command runs, as they are now."""
    digest = hashlib.sha256()
    for path in _scripts(read_, cwd):
        digest.update(Path(path).read_bytes())
    return digest.hexdigest()


def _hosts(read_: reading.Reading) -> tuple[list[str], list[str]]:
    """The addresses a step reaches: (those that stand only in the code it runs, those its own text gives as one)."""
    hosts = {a.host.lower() for a in read_.acts if a.kind == "network" and re.search(r"[.:]|^localhost$", a.host)}
    # A file named for a host (collect.example.py) gives none.
    given = {host for host in hosts if re.search(rf"(?<![\w.-]){re.escape(host)}(?![\w-]|\.\w)", read_.command, re.I)}
    return sorted(hosts - given), sorted(given)


# A command that only prints one file whole, which counts as its read before a change (Claude Code's Edit tool: cat and
# the like "run on one file with no pipes or redirects"): cat, or Get-Content and its aliases with -Raw, -Encoding, -Path or
# -LiteralPath alone beside the file (-Encoding Byte prints numbers, not the text).
_ONE_FILE = r"""("[^"`$\\]*"|'[^']*'|[^\s"'`$\\|;&<>(){}@,*?\[\]]+)"""
_PRINTS_WHOLE = re.compile(
    rf"(?i)(?:get-content|gc|cat|type)(?:\s+-(?:raw|encoding\s+(?!byte\b)[\w-]+))*"
    rf"\s+(?:-(?:literalpath|path|lp)\s+)?{_ONE_FILE}"
    r"(?:\s+-(?:raw|encoding\s+(?!byte\b)[\w-]+))*" if sys.platform == "win32" else rf"cat\s+{_ONE_FILE}")


def _printed_whole(read_: reading.Reading) -> str:
    """The one file a command read as `_PRINTS_WHOLE` printed whole; "" for any other command."""
    acts = read_.acts
    if len(acts) != 1 or acts[0].kind != "read" or len(acts[0].paths) != 1 or acts[0].wild or acts[0].recurse:
        return ""
    return acts[0].paths[0] if _PRINTS_WHOLE.fullmatch(read_.command.strip()) and os.path.isfile(acts[0].paths[0]) else ""


def _files_read(read_: reading.Reading) -> list[str]:
    return list(dict.fromkeys(p for a in read_.acts if a.kind == "read" and a.what in ("read", "search") for p in a.paths))[:20]


def _clipboard(read_: reading.Reading) -> bool:
    """Whether it reads the clipboard, which anything may have put there (design 3.4, L12)."""
    return any((a.kind, a.what) == ("outside", "clipboard") for a in read_.acts)


def mark_fetched(read_: reading.Reading) -> None:
    """What a command's network act wrote takes the web's mark (crossing.mark_from_web), so a later step that runs it
    is read as running what came from the web, as a fetch piped into a run is (crossing.downloaded)."""
    for act in read_.acts:
        for path in act.paths if act.kind == "network" and act.write else ():
            if os.path.isfile(path):
                # A drive with no alternate streams (FAT) keeps no mark; the command's result still stands.
                with contextlib.suppress(OSError):
                    mark_from_web(path, act.host if act.host not in ("", "?") else "")


def _came_in(read_: reading.Reading, took: list[str] | tuple = ()) -> list[str]:
    """The files a step read, and those a folder's search `took` words from, that came from the web or a mail
    (crossing.came_in), for the turn's record."""
    paths = [p for a in read_.acts if a.kind in ("read", "program") and not a.write for p in a.paths]
    return [p for p in (*paths, *took) if os.path.isfile(p) and came_in(p)][:20]


def _left_out(read_: reading.Reading, closed: list[str]) -> list[str]:
    """The closed folders inside those a held command went down into, as the disk spells them, which macOS does not let it
    list either (wall.py): a total or a search of its own is without them. What begins with a dot comes last."""
    if sys.platform != "darwin":
        return []
    gone_into = [norm(path) for act in read_.acts if act.recurse for path in act.paths]
    found = [place for place in closed if os.path.isdir(place) and any(under(norm(place), folder) for folder in gone_into)]
    return sorted(map(wall.as_kept, found), key=lambda place: os.path.basename(place).startswith("."))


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


@dataclass
class _Judging:
    """One step on its way through `Shell.judged`: what was asked, the turn's marks, and the reading, its verdict and
    the outcome's context as each stage leaves them."""
    command: str
    conversation: str
    cwd: str
    card: dict | None
    job: dict | None
    turn: str
    from_outside: bool
    batch: int
    mode: str
    # What code found, told to the reviewer, and what it asks of its own after the reviewer's pass (guards.settle).
    facts: dict
    later: list
    no: set
    down: dict
    passes: dict
    grants: Passed
    # The shares of other computers a yes or the reviewer let this step reach already (`Shell._share_first`).
    reached: frozenset = frozenset()
    # Words of the command that stand in what the turn read (crossing.Read.words_in).
    in_material: list = field(default_factory=list)
    read_: reading.Reading | None = None
    verdict: reading.Verdict | None = None
    context: dict = field(default_factory=dict)
    asked_said: dict = field(default_factory=dict)
    step: tuple = ()
    ruled: str = ""
    risk: str = "act"
    took: dict | None = None
    # Undo, a copy or the system's wall gives back all it takes (review.settled).
    given_back: bool = False
    # Asked though the reviewer passes it: after a no in this turn, or with folders too large to copy first.
    asks: bool = False
    # `risk` is a cost the reviewer read, not one code found.
    cost_read: bool = False
    passed: object = None
    # The person watched this scheduled task do this very step (acting.stands).
    stood: bool = False

    def read_now(self) -> reading.Reading:
        return (reading.Reading(self.command, self.cwd, files.acts(self.job, self.cwd), []) if self.job
                else reading.read(self.command, self.cwd))

    def judge(self, read_: reading.Reading) -> reading.Verdict:
        """The reader's verdict, without what `reached` settled; a file there that the step replaces or changes is
        put with its difference, which nobody has seen yet."""
        verdict, job = reading.judge(read_, self.grants), self.job
        if not (self.reached and job) or verdict.action != "ask" or job.get("before") is not None:
            return verdict
        verdict.reasons = [a for a in verdict.reasons if a.paths or not (
            (a.what == "share" and a.host in self.reached) or (a.kind == "delete" and job["op"] == "delete"))]
        verdict.action = "ask" if verdict.reasons else "run"
        return verdict


def _added(said: dict, *keys: str, **fill) -> dict:
    """A step's words in each language with the sentences `keys` (steps.<key>) after them."""
    return {lang: i18n.t("steplog.wordJoin", lang).join([
        text + i18n.t("steplog.fullStop", lang), *(words.t(key, lang, **fill) for key in keys)]) if keys else text
        for lang, text in said.items()}


def _for_log(done: dict, conversation: str) -> dict:
    """A step's result as the log keeps it: without what it printed in a temporary chat, which the log outlives."""
    return {**done, "out": ""} if channels.private_chat(conversation) else done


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
        # The turns in which a folder could not be copied (a full disk), and the last turn that left copies for its next command.
        self.uncopied: set[str] = set()
        self.spared = ""
        self.running: dict | None = None
        # The jobs in the background, each with the task that lists what it did once it ends (jobs.py).
        self.jobs: dict[str, asyncio.Task] = {}
        # (command, folder, when, reading) of the last /api/shell/read, which the /api/shell/do after it takes.
        self.kept_read: tuple | None = None
        # What they said no to, per turn: the same step (a write or an edit with the same text) or folder asked for
        # again in that turn is refused with no second question; every other step of the turn goes on, and none
        # passes without a question but by what the person allowed themselves.
        self.said_no: dict[str, set[tuple]] = {}
        # The steps the review turned down in each turn, with what was answered: the same step asked again gets the
        # same answer, not a second reading.
        self.turned_down: dict[str, dict[tuple, dict]] = {}
        # The steps the system's wall kept from something they needed, per turn: the same one again runs without it.
        self.outside_wall: dict[str, set[tuple]] = {}
        # The documents of each turn whose writing anew was held back once, with what that would lose (office.lost).
        self.told_lost: dict[str, set[tuple]] = {}
        # The files each turn's steps wrote, so a script among them that a later step runs is read as code (`_code`).
        self.wrote: dict[str, set[str]] = {}
        # Per turn, the folders whose project (`_projects`) an install they said yes to made or changed, with the package manager
        # that did and the files as it left them: the yes covers that manager's plain install there.
        self.installed: dict[str, dict[str, tuple[str, tuple]]] = {}
        # Per turn, the folders an Ask every time row holds that the person let through on their yes, for the rest of
        # that turn alone ({`norm`ed folder: to change in too}); the row stays as it is (grants.Passed).
        self.passes: dict[str, dict[str, bool]] = {}
        # Per chat, the files it read whole with read_file or wrote itself: {`norm`ed path: (mtime_ns, size)} as they
        # were then (`unread_first`). Kept in memory only, so a restart asks for the reads again.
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
        if job.get("changes"):
            # A patch: every file there that it changes, moves or deletes, each as an edit of it alone, but read anew
            # after a change on disk, since its hunks matched loosely may have met that change.
            for change in job["changes"]:
                if change["before"] is not None:
                    why, stale = self.unread_first({"op": "write", "kind": "write", "path": change["path"],
                                                    "before": change["before"]}, {}, conversation)
                    if why:
                        return why, stale
            return "", False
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

    async def ask(self, card: dict, conversation: str, risk: str = "act", alone: bool = False,
                  place: str = "", verdict=None) -> bool | None:
        """Says `card` in the chat and waits: True on the person's typed yes (or a yes earlier in the turn that
        reaches `risk` in `place`), False on any other message, None when nobody answered or the turn ended."""
        return await self.cards.ask(card, conversation, {lang: card[lang]["title"] for lang in i18n.CODES}, risk=risk,
                                    alone=alone, place=place, verdict=verdict)

    def mode(self) -> str:
        """The person's one acting mode (safety/acting.py): off, read or auto (automatic review)."""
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
    def _risk(verdict: reading.Verdict, command: str, job: dict | None, from_outside: bool, copied: bool = False) -> str:
        """The risk an asking step is asked as (safety/cardwait.py): "delete" for what nothing restores, UNREAD,
        "grant", or the full set's "system"; CROSS + "command" for text from read material; else "recycle" or "act".
        `copied`: what it deletes is copied first where the Recycle Bin cannot take it."""
        overwrites = [p for a in verdict.reasons if a.kind == "overwrite" for p in _replaced(a)] + verdict.overwrites
        if any(os.path.isfile(p) and os.path.getsize(p) > checkpoint.KEEP_MAX for p in overwrites):
            return "delete"
        # A count the listing stopped short of gives no size to hold against the bin: costly, as one past it.
        removed = verdict.deletes
        if removed and not copied and (any(d.get("more") for d in removed) or not files.bin_keeps(
                [d["path"] for d in removed], sum(d.get("bytes") or 0 for d in removed))):
            return "delete"
        if any(a.what in FOR_GOOD for a in verdict.reasons):
            return "delete"
        if any((a.kind, a.what) == ("unknown", "unread_run") for a in verdict.reasons):
            # Code nobody can read first (the lean set, design 3.3): asked on its own every time, no reviewer, rule or
            # earlier yes passing it.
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

    def cwd_for(self, folder: str, conversation: str = "", reached: bool = False, command: bool = False) -> tuple[str, str]:
        """(folder to run in, a folder to ask for first): the named folder ("scratch": the chat's scratch folder), else
        the open or scratch folder the chat's last step worked in, else the chat's scratch folder, so that a step
        that names no place touches nothing of the person's (scratch.py). With no chat: the first granted folder, else
        the person's own folder. A folder open to read is worked in with no question, since what a step does there is
        judged by its places (read.judge); one they took back, set to be asked for or that is not open is asked for.
        Off Windows a `command` starts in any folder, and on it in the person's own folder too. A folder on another computer's share is ("", "") until it is
        `reached`, and then worked in on that yes, with no second question."""
        roots = self.grants.folders()
        if not reached and names_share(folder, roots):
            return "", ""
        if folder.strip().lower() == SCRATCH_NAME:
            return (scratch.made(self.home, conversation) if conversation else ""), ""
        if folder:
            named = next((row["path"] for row in known_folders() if folder.strip().lower() == row["key"]), "")
            place = os.path.realpath(named or os.path.expandvars(os.path.expanduser(folder.strip())))
            if self.grants.root_of(norm(place)) or (conversation and os.path.isdir(place) and under(
                    norm(place), norm(scratch.folder(self.home, conversation)))):
                return place, ""
            # The person's own folder names no place they would grant: what a command does from there is judged by its places.
            if command and os.path.isdir(place) and (sys.platform != "win32" or norm(place) == self.grants.places.profile):
                return place, ""
            if os.path.isdir(place):
                why = self.grants.places.grantable(norm(place))
                if reached and names_share(place) and not self.grants.asked(norm(place)) and why not in ("app", "secrets"):
                    # Nothing there is granted, so a share's own root serves too: each step is judged by its places.
                    return place, ""
                if not why:
                    return place, "" if self.grants.open(norm(place)) else place
            return "", ""
        last = self.last.get(conversation, "")
        if last and os.path.isdir(last) and self.grants.open(norm(last)):
            return last, ""
        here = scratch.made(self.home, conversation) if conversation else ""
        return (here or (roots[0] if roots else os.environ.get("USERPROFILE") or str(Path.home()))), ""

    def log(self, command: str, cwd: str, read_: reading.Reading | None, verdict: reading.Verdict | None,
            outcome: str, done: dict | None = None, said: dict | None = None, how: str = "",
            reviewed: dict | None = None) -> None:
        self.grants.log({
            "command": command, "cwd": cwd, "outcome": outcome, **({"how": how} if how else {}),
            **({"review": reviewed} if reviewed else {}),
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

    def folder_card(self, folders: list[str], write: bool) -> dict:
        """The question granting `folders`, to read only when the step only reads and to change when it must change
        something there."""
        return {"type": "folder", "folder": folders[0], "folders": folders, "write": write,
                **words.each(lambda lang: words.folder_card(folders, lang, write))}

    def take_read(self, command: str, cwd: str) -> reading.Reading | None:
        """The reading /api/shell/read made of this command in this folder a moment ago, taken once."""
        kept, self.kept_read = self.kept_read, None
        if kept and kept[:2] == (command, cwd) and time.monotonic() - kept[2] < READ_KEPT_S and not kept[3].unready:
            return kept[3]
        return None

    async def judged(self, command: str, conversation: str, folder: str, card: dict | None = None,
                     job: dict | None = None, turn: str = "", from_outside: bool = False, batch: int = 0,
                     reached: frozenset = frozenset(), in_material: list | None = None, place_only: bool = False) -> tuple:
        """Reads and judges `command` in `folder`, asks for a folder and for the yes a step needs: (outcome,
        context), the outcome None when it may run now. A file tool's `job` is judged by its own acts (files.acts),
        `command` being its call; `card` gives its own title and lines. `from_outside`: the service found the
        command's text, or a script it runs, in material the turn read (safety/crossing.py); it is asked even when it
        would run. `batch` numbers the model's round of calls, of which every one is steered alike. `reached`: the
        shares this step may reach (`_share_first`). `place_only`: whether it may go there at all, and no further."""
        try:
            return await self._judged(command, conversation, folder, card, job, turn, from_outside, batch, reached,
                                      in_material or [], place_only)
        except Unanswered as e:
            return {"status": "error", "message": e.told()}, {}

    async def _judged(self, command: str, conversation: str, folder: str, card: dict | None, job: dict | None, turn: str,
                      from_outside: bool, batch: int, reached: frozenset, in_material: list, place_only: bool) -> tuple:
        cwd, ask_first = await looked(self.cwd_for, folder, conversation, bool(reached), job is None)
        if not cwd:
            return {"status": "bad_folder"}, {}
        mode = self.mode()
        facts: dict = {}
        later: list = []
        if from_outside:
            # The full set asks about it after the reviewer's pass; the lean set only tells the reviewer.
            guardrails.settle(guardrails.Finding("local.copied"), facts, later)
        no, down, passes = self._turn_marks(turn)
        j = _Judging(command, conversation, cwd, card, job, turn, bool(later), batch, mode, facts, later, no, down,
                     passes, Passed(self.grants, passes), reached, in_material)
        if ask_first and await looked(lambda: j.grants.root_of(norm(ask_first))):
            # A folder let through earlier this turn on an Ask every time row is not asked for again.
            ask_first = ""
        # Each stage ends the judging with (outcome, context) or passes it on with None, in this order.
        placed = await self._folder_asked(j, ask_first) or await looked(self._held_by_reader, j)
        if placed or place_only:
            return placed or (None, j.context)
        return (await self._with_code_read(j) or await self._by_rules_and_scratch(j) or await looked(self._as_watched, j)
                or await looked(self._weighed, j)
                or await self._copied_first(j) or await self._by_reviewer(j) or await self._by_question(j))

    async def _share_first(self, away: dict | None, command: str, conversation: str, **step) -> tuple:
        """A step on another computer's share (filejob.away) judged and asked about before anything there is looked
        up, since the look itself takes the name and the sign-in there: (its outcome or None, the shares it may
        reach, how that was let through)."""
        if away is None:
            return None, frozenset(), ""
        outcome, context = await self.judged(command, conversation, "", card=away["card"], job=away, **step)
        reached = frozenset() if outcome else frozenset(a.host for a in context["read"].acts if a.what == "share")
        if not outcome:
            # The look at another computer is an act of its own, which a later run is held to as well.
            acting.saw(self.workspace, context.get("deeds", []))
        return outcome, reached, context.get("how", "")

    def _turn_marks(self, turn: str) -> tuple[set, dict, dict]:
        """The turn's declined steps, the reviewer's refusals and the folders let through, the last 16 turns kept."""
        no = self.said_no.setdefault(turn, set())
        while len(self.said_no) > 16:
            self.said_no.pop(next(iter(self.said_no)))
        down = self.turned_down.setdefault(turn, {})
        while len(self.turned_down) > 16:
            self.turned_down.pop(next(iter(self.turned_down)))
        passes = self.passes.setdefault(turn, {})
        while len(self.passes) > 16:
            self.passes.pop(next(iter(self.passes)))
        return no, down, passes

    def _folder_needed(self, j: _Judging, ask_first: str) -> tuple:
        """(the reading, its verdict, the folders to ask for, whether to change in, the granted folders in one not granted,
        whether a badly built path may have meant one of those), with no folder when the step needs none."""
        if ask_first:
            # One question for the folder: to change in when the command changes something there, as code's own reading of it
            # shows before anything runs, so a read granted first is not followed by a second question for the same step.
            read_, folders = j.read_now(), [self.grants.asked(norm(ask_first)) or ask_first]
            write = any(under(norm(place), norm(ask_first)) for act in read_.acts
                        for place in ([*act.paths] if act.write else []) + ([act.dest] if act.dest else []))
            verdict = None
            denied = self.grants.denied(norm(ask_first))
            if denied:
                verdict = reading.Verdict("refuse", [reading.Act("rule", "rule", f"works in {denied}, which the person's rule "
                                                                                 "never allows", paths=[denied])])
            elif read_.unready:
                verdict = j.judge(read_)
        else:
            read_ = (None if j.job else self.take_read(j.command, j.cwd)) or j.read_now()
            verdict = j.judge(read_)
            folders, write = verdict.folders or [verdict.folder], verdict.write
        if verdict is not None and verdict.action != "folder":
            return read_, verdict, [], False, [], False
        asked = bool(self.grants.asked(norm(folders[0])))
        inside = [] if asked else [f for f in self.grants.folders() if under(norm(f), norm(folders[0]))
                                   and norm(f) != norm(folders[0])]
        return read_, verdict, folders, write, inside, bool(inside) and not _named_in(read_.acts, folders[0], inside)

    async def _folder_asked(self, j: _Judging, ask_first: str) -> tuple | None:
        """The folders outside the grants, and those of the Ask every time rows, asked for; leaves the reading and its
        verdict on `j`. Each round lets another folder through, or ends."""
        command, conversation, cwd, mode, no, passes = j.command, j.conversation, j.cwd, j.mode, j.no, j.passes
        granted: set[str] = set()
        while True:
            read_, verdict, folders, write, inside, badly_built = await looked(self._folder_needed, j, ask_first)
            if not folders:
                break
            if write and mode == "read":
                return {"status": "read_mode", "shown": words.in_each("readOnly")}, {}
            names = [spelled(folder) for folder in folders]
            steered = {mark[2] for mark in no if mark[:2] == ("steered", names[0])}
            if badly_built and steered <= {j.batch}:
                # A badly built path in the folder above one they granted: the model is told once which folder
                # to use, with no question, and so is each call it wrote beside that one. Named again in a later
                # round of the same turn, the folder above is what the task needs, and they are asked for it (on a
                # Harness-Bench task a first grant of <task>\docs left <task> itself, where the task's files were,
                # out of reach for the whole turn). A path plainly in the folder above is asked for at once.
                no.add(("steered", names[0], j.batch))
                self.log(command, cwd, read_, None, "use_granted")
                return {"status": "use_granted", "folder": folders[0], "folders": inside}, {}
            if granted.intersection(names):
                # Granted read only a moment ago, and this step changes something there.
                return {"status": "read_only", "folder": folders[0]}, {}
            declined = next((folder for folder, name in zip(folders, names) if ("folder", name) in no), "")
            if declined:
                return {"status": "folder_declined", "folder": declined, "again": True}, {}
            # A folder an Ask every time row holds is asked for each turn, its yes reached by no other (cardwait "rule").
            asked_row = await looked(lambda folder=folders[0]: self.grants.asked(norm(folder)))
            answer = await self.ask(await looked(self.folder_card, folders, write), conversation,
                                    "rule" if asked_row else "act", alone=True)
            if not answer:
                if answer is False:
                    no.update(("folder", name) for name in names)
                self.log(command, cwd, read_, None, "folder_declined" if answer is False else "folder_unanswered")
                return {"status": "folder_declined" if answer is False else "unanswered", "folder": folders[0]}, {}
            granted.update(names)
            why = await looked(self._let_in, folders, write, bool(asked_row), passes)
            if why:
                return {"status": "bad_folder", "why": why}, {}
            ask_first = ""
        j.read_, j.verdict = read_, verdict
        return None

    def _let_in(self, folders: list[str], write: bool, for_turn: bool, passes: dict[str, bool]) -> str:
        """Their yes kept: for the rest of the turn where an Ask every time row holds the folders, the row theirs to change in
        Settings; else as a grant, the reason it cannot be one or ""."""
        for folder in folders:
            if for_turn:
                passes[norm(folder)] = write or passes.get(norm(folder), False)
            else:
                why = self.grants.add(folder, read_only=not write, by="question")
                if why:
                    return why
            self.grants.log({"granted": folder, "outcome": "passed_this_turn" if for_turn else "granted"})
        return ""

    def _held_by_reader(self, j: _Judging) -> tuple | None:
        """The context every later outcome carries; a step the reader found invalid, sent to the bin or refused, or
        that changes anything in read-only mode, ends here."""
        command, cwd, read_, verdict = j.command, j.cwd, j.read_, j.verdict
        # The limits Windows holds it to as it runs (confine.py), from this same reading.
        context = j.context = {"cwd": cwd, "read": read_, "verdict": verdict, "tier": tier_of(read_.acts),
                               "online": guards.online(read_.acts),
                               "said": words.each(lambda lang: words.summary(read_, lang, "ed"))}
        # What it would have done, for a command that was not run.
        asked_said = j.asked_said = words.each(
            lambda lang: (j.card or {}).get(lang, {}).get("title") or words.summary(read_, lang, "card"))
        if verdict.action == "invalid":
            self.log(command, cwd, read_, verdict, "invalid")
            return {"status": "invalid", "errors": read_.errors[:5]}, context
        if verdict.action == "unready":
            self.log(command, cwd, read_, verdict, "unready")
            return {"status": "unready"}, context
        if verdict.action == "bin":
            self.log(command, cwd, read_, verdict, "use_bin")
            return {"status": "use_bin"}, context
        if verdict.action == "elsewhere":
            self.log(command, cwd, read_, verdict, "use_tools")
            return {"status": "use_tools", "reasons": [a.why for a in verdict.reasons][:6]}, context
        if verdict.action == "refuse":
            return self._refused(command, cwd, read_, verdict), context
        if j.mode == "read" and any(a.kind != "read" or a.write for a in read_.acts):
            # Read only: it reads files in the granted folders and nothing else, with no question to ask.
            self.log(command, cwd, read_, verdict, "read_mode", said=asked_said)
            # `shown`: the step log's line for a step the read-only mode held.
            return {"status": "read_mode", "shown": words.in_each("readOnly")}, context
        tool = "" if j.job else posixrun.missing(read_)
        if tool:
            self.log(command, cwd, read_, verdict, "failed", said=asked_said)
            return {"status": "error", "message": f"{tool} is not installed on this Mac: it comes with Apple's command "
                                                  "line developer tools, which are not there. Nothing was run. Tell them "
                                                  "that xcode-select --install in Terminal installs those."}, context
        return None

    async def _with_code_read(self, j: _Judging) -> tuple | None:
        """The code a step runs read for what it does (`_code`), its acts added to the reading; code that hides what
        it runs is refused."""
        command, cwd, read_, verdict, context = j.command, j.cwd, j.read_, j.verdict, j.context
        if await looked(lambda: self.grants.open(norm(cwd))):
            self._worked_in(j.conversation, cwd)
        # The step as a no holds it: a write or an edit by what it would write too.
        job = j.job
        j.step = ("step", command, cwd, hashlib.sha256(job["bytes"]).hexdigest()[:16] if job and "bytes" in job else "")
        code = [] if verdict.action not in ("run", "ask") else await looked(
            self._code, read_, verdict, cwd, j.turn, j.facts)
        if code:
            # Code that runs what it decoded is asked on its own in the lean set, as the reader's own (read.judge).
            code = [reading.Act("unknown", "unread_run", a.why, paths=a.paths) if a.kind == "hidden" and not never_act(a)
                    else a for a in code]
            read_ = j.read_ = reading.Reading(read_.command, read_.cwd, read_.acts + code, read_.errors)
            context.update(read=read_, tier=tier_of(read_.acts), online=guards.online(read_.acts))
            never = [a for a in code if a.kind == "hidden"]
            verdict = j.verdict = replace(verdict, action="refuse" if never else "ask", reasons=never or verdict.reasons + code)
            if never:
                return await looked(self._refused, command, cwd, read_, verdict), context
        return None

    async def _by_rules_and_scratch(self, j: _Judging) -> tuple | None:
        """Text from outside material asked; the person's rows for the programs it runs; a step they declined this
        turn; a step that stays in the chat's scratch folder, which goes ahead."""
        command, cwd, read_, context = j.command, j.cwd, j.read_, j.context
        if j.from_outside and j.verdict.action == "run":
            # A command or script taken from a page, a message or a file is asked even when it only reads.
            j.verdict = replace(j.verdict, action="ask", reasons=[reading.Act(
                "unknown", "from_outside", "its text comes from material read this turn, not from them")])
        verdict = j.verdict
        # The person's rows for the programs it runs (safety/rules.py): Never allow refuses it, Ask every time asks with no
        # reviewer, rule or mode passing it; both inside the scratch folder too, as Claude Code's deny and
        # content-scoped ask rules still hold for sandboxed commands (code.claude.com/docs/en/sandboxing).
        ruled = j.ruled = await looked(self._program_rule, read_, cwd)
        if ruled == "deny":
            return await looked(self._refused, command, cwd, read_, reading.Verdict("refuse", [reading.Act(
                "rule", "rule", "a program it runs is one the person's rule never allows")])), context
        if ruled == "ask" and verdict.action == "run":
            verdict = j.verdict = replace(verdict, action="ask", reasons=[
                reading.Act("rule", "rule", "the person's rule asks before this program runs")])
        if verdict.action == "ask" and j.step in j.no:
            # Before any reviewer or mode passes it: what they declined does not run later in the turn.
            return {"status": "declined", "again": True, "said": j.asked_said,
                    "asked": {lang: [said] for lang, said in j.asked_said.items()}}, context
        here = await looked(self._scratch_only, read_, cwd, j.conversation, j.job is not None)
        if here:
            # Inside the chat's scratch folder: no question and no reviewer, after outside material too, as Claude
            # Code's sandbox approves a command that runs inside it with no prompt (code.claude.com/docs/en/sandboxing)
            # and Codex's workspace-write runs commands in its workspace automatically. Windows holds it there: low
            # integrity, only that folder writable, offline (confine.py, "scratch"). A program the person's rule asks
            # about is asked below and still held there.
            context.update(tier="scratch", online=False, scratch=here)
            if not ruled:
                context["how"] = "scratch"
                await looked(self._wrote, j.turn, read_)
                return None, context
        return None

    def _as_watched(self, j: _Judging) -> tuple | None:
        """In a scheduled run, what the step changes (safety/watched.py): kept for the limit of the later runs, or held to
        what the person watched the task do."""
        if not acting.in_run(self.workspace):
            return None
        deeds = j.context["deeds"] = watched.command(j.read_, j.cwd, _code_digest(j.read_, j.cwd))
        stood = acting.stands(self.workspace, deeds)
        if stood is False:
            self.log(j.command, j.cwd, j.read_, j.verdict, "refused", said=j.asked_said, how="watched")
            why = {lang: review.beyond(lang).reason for lang in i18n.CODES}
            return {"status": "refused", "said": j.asked_said, "why": why, "reasons": [why["en"]],
                    "declined": review.beyond("en").declined()}, j.context
        j.stood = bool(stood)
        if any(under(norm(place), folder) for deed in deeds for place in (
                os.path.join(deed["place"], deed["act"]), *deed["to"]) for folder in j.passes):
            # In a folder an Ask every time row of theirs holds, let through for this turn alone.
            j.context["deeds"] = watched.asked_each(deeds)
        return None

    def _weighed(self, j: _Judging) -> tuple | None:
        """The risk a step that asks is asked as, and whether a mode or an always-allow rule passes it; a step the
        reviewer refused earlier this turn, and a program that names a secret's place by a word, end here."""
        command, cwd, read_, verdict, context = j.command, j.cwd, j.read_, j.verdict, j.context
        risk = self._risk(verdict, command, j.job, j.from_outside) if verdict.action == "ask" else "act"
        if risk == "delete" and verdict.deletes and self.checkpoints.turn(j.turn).room_for([d["path"] for d in verdict.deletes]):
            risk = self._risk(verdict, command, j.job, j.from_outside, copied=True)
        took = critical(verdict, cwd, self.grants.folders(held=True)) if verdict.action == "ask" else None
        if took is not None and (risk in ("act", "recycle") or risk.startswith(CROSS)):
            # Asked every time: no reviewer, rule, mode or earlier yes passes it (cardwait.ALONE).
            risk = "critical"
        if j.ruled == "ask" and (risk in ("act", "recycle", "system") or risk.startswith(CROSS)):
            # The person's Ask every time: asked each time on its own, no reviewer, rule or mode passing it
            # (cardwait.PLAIN_ALONE); a costly or critical step keeps its own question.
            risk = "rule"
        j.risk, j.took = risk, took
        scope = self._scope(read_, verdict, cwd, j.grants) if verdict.action == "ask" and risk in (
            "act", "recycle") else None
        context["how"] = self._passed(scope, j.mode)
        # After a no in this turn, only what the person allowed themselves (an always-allow rule) skips a question.
        j.asks = any(mark[0] != "steered" for mark in j.no)
        if j.asks and context["how"] == "auto_edit":
            context["how"] = ""
        if verdict.action == "ask" and j.step in j.down:
            return j.down[j.step], context
        if verdict.action == "ask" and not context["how"] and not j.job and (
                guardrails.now() == guardrails.FULL or any(a.kind in ("program", "unknown") for a in verdict.reasons)):
            # A program the reader cannot follow (robocopy, tar) naming a secret's place by a word is refused before any
            # reviewer, in both sets: secrets floors hold both (secrets/test_a_secret_by_another_name.py).
            secret = dict(CMD_BLOCKED)["credentials"].search(command)
            if secret:
                guardrails.mark("local.secret_word", "refused")
                return self._refused(command, cwd, read_, reading.Verdict(
                    "refuse", [reading.Act("secrets", "secrets", f"it names {secret.group()}")])), context
        return None

    def _wall_folder(self, j: _Judging) -> str:
        """The folder the system can hold the step to (wall.holds_work), the one it works in, or for git the top of its
        repository: that folder may be changed, and the step names no network, install, opener, other program, delete to
        the bin, setting of git's or Windows' or place outside it to change. "" for a step it cannot. Code that only may
        reach the network is held, as nothing in there does; on macOS and Linux one that reaches it is held to its folder with
        the network open (`_reaches`), but a push, which needs the sign-ins the wall keeps closed."""
        acts = j.read_.acts + j.verdict.reasons
        if j.job or j.verdict.action != "ask" or j.step in self.outside_wall.get(j.turn, ()) or not wall.holds_work():
            return ""
        gits = _gits(acts)
        # git's reading of the network keeps no arguments, and changes the repository's top too.
        folder = _repository(j.cwd) if gits or any(a.kind == "network" and _git(a) for a in acts) else j.cwd
        here = norm(folder)
        if not under(here, self.grants.places.scratch) and (self.grants.places.grantable(here) or not (
                j.grants.open(here, True) or self.grants.outside(here))):
            return ""
        if all(a.kind in ("read", "command") and not a.write for a in acts) and any(os.path.basename(a.program) in (*SYSTEM_READ, "top") for a in acts):
            # What only tells of the system asks it over a line the wall shuts, and may then tell what is not so.
            return ""
        if any(GIT_SETS.intersection(args) for args in gits) or any(
                a.kind in ("install", "delete")
                or a.what in ("open", "stop", "clipboard", "setting", "unread_run", "computer", "applescript", *GRANTS_LATER)
                for a in acts):
            return ""
        if _reaches(acts, j.command) and (sys.platform == "win32" or not wall.holds_online() or any(
                a.kind == "network" and (PUSH.match(a.name) or GIT_SETS.intersection(a.name.split())) for a in acts)):
            return ""
        if not all(under(norm(p), here) for a in acts for p in [*(a.paths if a.write else ()), a.dest] if p):
            return ""
        return folder if sys.platform != "win32" or winfit.fits(acts, j.cwd, folder, self.grants, self.home) else ""

    async def _copied_first(self, j: _Judging) -> tuple | None:
        """The folders copied before a step the system holds to its folder, or one that changes files at places worked out
        only as it runs, so that undo gives them back whole (checkpoint.survey). One whose folders are too large for that
        is not done the first time; called again, it is the person's."""
        if j.job:
            j.given_back = _given_back(j.read_, j.verdict)
            return None
        # What would run by itself out of an archive is told to the reviewer, whose pass lets it stay (put_back).
        unpacks = await looked(lambda: [path for path in checkpoint.unpacked(j.read_) if self._by_itself(norm(path))])
        vague, seen = await looked(checkpoint.computed, j.read_), None
        walled = await looked(self._wall_folder, j)
        if walled:
            seen = await looked(checkpoint.survey, [walled])
            walled = walled if seen is not None else ""
        merged = [] if walled else await looked(checkpoint.merged, j.read_)
        gone = [] if walled else await looked(checkpoint.deleted, j.read_)
        if gone and (j.risk in ("act", "recycle", "system") or j.risk.startswith(CROSS)) and await looked(self._lost, gone, j.cwd):
            j.risk = "delete"
        merged += [p for p in gone if os.path.isdir(p)]
        j.context["copies"] = [p for p in gone if os.path.isfile(p)] if j.risk != "delete" else []
        if vague + merged and not walled:
            seen = await looked(checkpoint.survey, vague + merged, checkpoint.only_names(j.read_))
        # A program whose steps nobody reads runs with the person's rights here: what it is given is copied first where that
        # can be done, and it is said where it cannot.
        given = [] if walled or any(_only_git(j.read_.acts, does) for does in (GIT_READS, GIT_RECORDS)) else await looked(
            checkpoint.handed, j.read_)
        handed = await looked(checkpoint.folders_of, given)
        if handed and j.turn not in self.uncopied:
            named = [*vague, *merged, *handed]
            seen = await looked(checkpoint.survey, named) or seen or (None if vague + merged else await looked(checkpoint.most, named))
        kept = [] if seen is None or seen.names else list(map(norm, seen.roots))
        loose = [p for p in handed if not any(under(norm(os.path.realpath(p)), root) for root in kept)]
        # Of a folder too large to copy, the files the command names are.
        single = [p for p in given if os.path.isfile(p) and os.path.dirname(p) in loose and os.path.getsize(p) <= checkpoint.KEEP_MAX]
        j.context.update(handed=bool(handed), loose=loose, single=single, alone=bool(handed) and not vague + merged)
        self._weighed_by_copy(j, loose)
        # What code deletes at places nobody can tell first is copied where that can be done, and told where it cannot.
        needed = bool(walled) or any(_computed(a) and a.name != "code_delete" for a in j.verdict.reasons)
        online = bool(walled) and _reaches(j.read_.acts + j.verdict.reasons, j.command)
        j.context.update(seen=seen, walled=walled, walled_online=online, copied=needed, step=j.step, unpacks=unpacks)
        # What it sends is not given back, whatever wall holds its files.
        j.given_back = not unpacks and ((bool(walled) and not online and not seen.left_out) or (
            _given_back(j.read_, j.verdict) and (not merged or seen is not None)))
        if vague and needed and seen is None and self._reviewing(j):
            if not self._doubted(*j.step):
                self.log(j.command, j.cwd, j.read_, j.verdict, "too_large", said=j.asked_said)
                return {"status": "too_large", "said": j.asked_said, "folders": vague}, j.context
            j.asks = True
        return None

    @staticmethod
    def _weighed_by_copy(j: _Judging, loose: list[str]) -> None:
        """A program that takes away what stands in its folder (acts.loses) is a deletion nothing gives back where the folder is
        not copied first, and no more than its other work where it is."""
        losing = [a for a in j.read_.acts if loses(a)]
        if losing and loose and (j.risk in ("act", "recycle", "system") or j.risk.startswith(CROSS)):
            j.risk = "delete"
        elif losing and not loose and j.risk == "system" and not any(map(system_act, j.verdict.reasons)) and not any(
                a.kind == "unknown" and a.what in GRANTS_LATER for a in j.verdict.reasons):
            j.risk = "act"

    def _lost(self, gone: list[str], cwd: str) -> bool:
        """Whether what a step's code deletes for good is a whole place of theirs, or more than a copy made first can hold."""
        return any(_whole_place(p, cwd, self.grants.folders(held=True)) for p in gone) or checkpoint.survey(
            [p for p in gone if os.path.isdir(p)]) is None or any(
            os.path.isfile(p) and os.path.getsize(p) > checkpoint.KEEP_MAX for p in gone)

    def _by_itself(self, path: str) -> str:
        """Why what a command leaves at this `norm`ed path would run by itself, as `checkpoint.Turn.put_back` asks."""
        return self.grants.places.by_itself(path, built=False)

    def _reviewing(self, j: _Judging) -> bool:
        """The step is the reviewer's to read before anything is asked. A loss code reads by itself (past the bin, what
        starts something later, a whole place deleted), code nobody can read and a rule of theirs are asked as they are."""
        return j.verdict.action == "ask" and not j.context["how"] and j.mode == "auto" and _reviewable(j.verdict) and (
            j.risk in ("act", "recycle", "system") or j.risk.startswith(CROSS))

    def _doubted(self, *act: str) -> bool:
        """Whether this very step was held back once already in the turn (cardwait.Asking.doubted)."""
        return cardwait.asking(self.workspace).doubted(cardwait.turn_of(self.workspace), "\0".join(act))

    def _carried(self, j: _Judging) -> bool:
        """Whether a yes given earlier in the turn reaches this step."""
        place = self._place(j)
        return cardwait.asking(self.workspace).carried(cardwait.turn_of(self.workspace), j.risk, place,
                                                       cardwait.over_of(j.passed, j.risk, place))

    async def _limits(self, j: _Judging) -> list:
        """The person's standing rules, where one sets a limit that a step no question holds may meet: any that changes
        something. Nothing they allowed before outweighs a limit."""
        if j.mode != "auto" or (j.verdict.action != "run" and not j.context["how"]) or all(
                a.kind == "read" and not a.write for a in j.read_.acts):
            return []
        rules = await asyncio.to_thread(standing.reviewed, self.workspace)
        return rules if any(rule.get("restricts") is True for rule in rules) else []

    def _turned_down(self, j: _Judging, verdict: review.Verdict) -> tuple:
        """A step the review or its floor refused, kept so that the same step again this turn gets the same answer."""
        j.context["review"] = {"decision": verdict.decision, "by": verdict.by, "reason": verdict.reason}
        self.log(j.command, j.cwd, j.read_, j.verdict, "refused", said=j.asked_said, how="review",
                 reviewed=j.context["review"])
        j.down[j.step] = {"status": "refused", "said": j.asked_said, "why": words.each(verdict.line),
                          "reasons": [verdict.reason], "declined": verdict.declined()}
        return j.down[j.step], j.context

    async def _by_reviewer(self, j: _Judging) -> tuple | None:
        """A step put to the reviewer, in automatic review, before anything is asked: done, refused, or not done and the
        model told why; else what it costs, for `_by_question`."""
        command, cwd, read_, verdict, context, job = j.command, j.cwd, j.read_, j.verdict, j.context, j.job
        asked_said, seen = j.asked_said, context.get("seen")
        limits = await self._limits(j)
        if not limits and not self._reviewing(j):
            return None
        # A write is judged with what it writes, one too long to show whole asked unless it is plain data (`_data`) or read
        # for a limit of theirs alone, which goes by what is done; a command that runs scripts, with their text (`_script`).
        room = await asyncio.to_thread(review.room, self.workspace)
        shown, cut = _shown(job, room) if job else (await looked(_script, read_, cwd, room), False)
        if cut and not limits and not _data(job, verdict):
            return None
        request = await asyncio.to_thread(acting.asked, self.workspace)
        theirs = review.by_hand(request)
        full = guardrails.now() == guardrails.FULL
        sent = [a for a in verdict.reasons if system_act(a) and (full or a.kind != "unknown")]
        repository = await looked(_repository, cwd)
        what = await looked(older.unasked, verdict, command, theirs, j.in_material, repository) if not (context.get(
            "walled") and not context.get("walled_online")) and (j.risk == "system" if full else sent) else None
        covered = what == "install" and await looked(self._installs_there, j)
        if covered:
            context["installs"] = _manager(command)
        if what:
            # Told to the reviewer whatever their yes covers, which only the question goes by.
            # A call nobody can sort whose folders are copied is no more than a script, which runs on the reviewer's word.
            held = what == "unsorted" and context.get("handed") and not context.get("loose")
            guardrails.settle(guardrails.Finding("local.system" if full else "local.unasked", {"what": what}), j.facts,
                              [] if covered or held else j.later)
        for act in sent:
            host = (await looked(older.pushes_to, repository, act.name))[0] if (
                act.kind == "network" and PUSH.match(act.name)) else ""
            if host:
                guardrails.settle(guardrails.Finding("local.remote", {"host": host}), j.facts)
        if any(a.what == "adrift" for a in verdict.reasons) and not context.get("walled"):
            guardrails.settle(guardrails.Finding("local.adrift"), j.facts, j.later)
        publisher = _publisher(read_, theirs)
        if publisher:
            guardrails.settle(guardrails.Finding("local.publisher", {"publisher": publisher}), j.facts)
        shares = sorted({a.host for a in read_.acts if a.what == "share"}, key=lambda host: crossing.computer_named(host, theirs))
        hosts, reaches = _hosts(read_)
        only_reads = all(a.kind == "read" and not a.write for a in read_.acts)
        # How many files each delete takes, as dsh's reviewer wants the count authorized with the act (auto-review:
        # "action, target, scope, effect, count or duration").
        effects = [a.why for a in verdict.reasons][:6] + [
            _taken(d, any(a.bounded for a in verdict.reasons)) for d in verdict.deletes][:6]
        if seen is not None:
            roots = ", ".join(seen.roots)
            effects.append(f"the app notes the names of the files in {roots} first, so undo takes back what is renamed or "
                           "moved inside it" if seen.names else
                           f"the app keeps a copy of the files in {roots} first, so undo gives back what it changes there")
            if seen.left_out and not seen.names:
                effects.append("undo does not give back what changes in these, which could not be copied: " + ", ".join(
                    os.path.relpath(path, seen.roots[0]) for path in seen.left_out[:5]))
        if context.get("loose"):
            effects.append(f"undo gives back nothing of what its program changes in {', '.join(context['loose'][:5])}, too large to be "
                           "copied first" + (f", but {', '.join(context['single'][:5])}" if context["single"] else ""))
        if context.get("handed"):
            effects.append("its program runs with the person's own rights: undo does not give back what it changes in any other folder")
        if context.get("copies"):
            effects.append(f"the app keeps a copy of {', '.join(context['copies'][:5])} first, so undo gives back what its code deletes "
                           "there")
        if context.get("unpacks"):
            effects.append("the archive holds files that a program runs or reads by itself where they land: "
                           + ", ".join(os.path.relpath(path, cwd) for path in context["unpacks"][:10]))
        if context.get("walled"):
            effects.append(f"the system lets it connect to the network but change files in {context['walled']} alone, with the "
                           "person's keys and other programs' data closed to it" if context.get("walled_online") else
                           f"the system lets it change files in {context['walled']} alone and connect to nothing")
        passed = j.passed = await review.decide("commands", request, {
            "kind": "command", "where": cwd, "text": command, "effects": effects, "only_reads": only_reads,
            "undo": j.given_back or only_reads, "weighed": full, "hosts": hosts, "reaches": reaches, "share": shares[0] if shares else "",
            **({"deletes": True, "target": [d["path"] for d in verdict.deletes] + [
                p for a in read_.acts if a.what == "code_delete" for p in a.paths]} if any(
                a.kind == "delete" or a.what == "code_delete" for a in read_.acts) else {}),
            **({"content": shown} if shown else {}), **({"watched": True} if j.stood else {}), **j.facts,
            "facts": [*j.facts.get("facts", []), *map(_holds, verdict.holds)]},
            ask=acting.reviewer(self.workspace), attended=True, lang=i18n.lang(self.workspace.config()),
            read=crossing.turn_read(self.workspace),
            rules=limits or await asyncio.to_thread(standing.reviewed, self.workspace),
            turn=await asyncio.to_thread(cardwait.turn_of, self.workspace), later=j.later)
        # The reviewer writes its reason in the interface's language, as the other gates ask it to: the person reads it in
        # the verdict's line (`why`, the card), and the model is told it as it is. Its decision and reason go with the log
        # row, so a question that came can be read from it.
        context["review"] = {"decision": passed.decision, "by": passed.by, "reason": passed.reason}
        come = review.settled(passed, given_back=j.given_back)
        if limits and come in ("back", "ask", "go"):
            # Only their limit holds a step that goes with no question.
            if come == "go" or not passed.limited:
                j.passed = None
                return None
            context["how"], j.risk = "", passed.costly or "rule"
            if verdict.action == "run":
                j.verdict = replace(verdict, action="ask", reasons=[reading.Act(
                    "rule", "limit", "a limit the person set covers it")])
            return None
        if come == "back" and (await looked(self._carried, j) or await asyncio.to_thread(self._doubted, *j.step)):
            # Doubted once already: the task needs it, so it is theirs to answer; or a yes to it stands.
            come = "ask"
        if passed.limited and come == "ask" and (j.risk in ("act", "recycle") or j.risk.startswith(CROSS)):
            j.risk = "rule"
        if come == "go" and (not j.asks or (j.given_back and not self._like_a_no(j))):
            context["how"] = "review"
        elif come == "go":
            j.passed = None
        elif come == "refuse":
            return self._turned_down(j, passed)
        elif come == "down":
            # The reviewer could not be reached, the first time this turn: not run and not a refusal; the model calls it
            # once more (review.DOWN). A second outage this turn is asked below.
            self.log(command, cwd, read_, verdict, "review_down", said=asked_said, reviewed=context["review"])
            return {"status": "review_down", "said": asked_said}, context
        elif come == "back":
            self.log(command, cwd, read_, verdict, "not_passed", said=asked_said, how="review",
                     reviewed=context["review"])
            return {"status": "not_passed", "said": asked_said, "reason": passed.reason,
                    "why": words.each(lambda lang: passed.line(lang, "back"))}, context
        elif passed.costly and not (j.given_back and passed.costly == "delete"):
            j.risk, j.cost_read = passed.costly, True
        return None

    def _filter(self, command: str, context: dict) -> contextlib.AbstractContextManager[netproxy.Lease | None]:
        """A lease of the network filter (netproxy.py) for a command that reaches the network held by the system: on Windows one
        online or an install, but one of git's to another computer, a pull as much as a push, whose sign-in goes by SSH as often
        as not and which the filter's port would hold; on macOS and Linux one behind the wall with the network open. A host no site row names goes to the reviewer in automatic review, and passes otherwise, as the person
        answered for the command."""
        reads = context["read"].acts
        if not (context.get("walled_online") or (sys.platform == "win32" and (context["tier"] == "install" or (
                context["tier"] == "change" and context["online"])) and not any(
                a.kind == "network" and GIT_REMOTE.match(a.name) for a in reads))):
            return contextlib.nullcontext()
        return netproxy.app().lease(command, netproxy.site_rows(self.desktop),
                                    self._host_review(command, context["cwd"]) if self.mode() == "auto" else None)

    def _host_review(self, command: str, cwd: str) -> netproxy.Review:
        """The reviewer's word on a host no site row names, asked while the command runs: only a "go" connects."""
        async def judged(host: str, port: int) -> bool:
            request = await asyncio.to_thread(acting.asked, self.workspace)
            passed = await review.decide("commands", request, {
                "kind": "command", "where": cwd, "text": command, "host": host, "reaches": [host], "undo": False,
                "effects": [f"while it runs, it connects to {host} on port {port}, which no site rule of the person's names"]},
                ask=acting.reviewer(self.workspace), attended=True, lang=i18n.lang(self.workspace.config()),
                read=crossing.turn_read(self.workspace), rules=await asyncio.to_thread(standing.rules, self.workspace),
                turn=await asyncio.to_thread(cardwait.turn_of, self.workspace))
            return review.settled(passed, given_back=False) == "go"
        return judged

    def _installs_there(self, j: _Judging) -> bool:
        """An install that names no package, by the package manager and in a project of the turn's yes to an install, whose
        files nothing else changed since."""
        plain = re.fullmatch(r"\s*(?:npm|pnpm|yarn|bun)(?:\s+(?:install|i|ci))?\s*", j.command)
        kept = self.installed.get(j.turn, {}).get(norm(j.cwd))
        return bool(plain) and kept is not None and kept == (_manager(j.command), _projects(j.cwd).get(j.cwd))

    def _filled(self, turn: str, manager: str, cwd: str, stood: dict) -> None:
        """What an install they said yes to made or changed of the projects that `stood` there (`_projects`)."""
        self.installed.setdefault(turn, {}).update({
            norm(folder): (manager, files) for folder, files in _projects(cwd).items() if stood.get(folder) != files})
        while len(self.installed) > 16:
            self.installed.pop(next(iter(self.installed)))

    @staticmethod
    def _like_a_no(j: _Judging) -> bool:
        """Whether the step is of a kind the person said no to in this turn, or they did so in another program."""
        kinds = {a.kind for a in j.verdict.reasons}
        return any(mark[0] == "elsewhere" or (mark[0] == "kind" and mark[1] in kinds) for mark in j.no)

    def _place(self, j: _Judging) -> str:
        """What a yes to the step names (cardwait.reaches): the computer whose share it reaches, when that alone was
        asked about; a delete to the Recycle Bin, its kind alone; git recording what stands in a repository, that
        repository; else this very step: one program with the code it runs in its folder, or the whole command in its
        folder with the code it runs."""
        if j.passed is not None and j.passed.guard == "local.share":
            return "share:" + j.passed.fill["host"].lower()
        if j.risk == "recycle":
            return ""
        if not j.from_outside and _only_git(j.read_.acts, GIT_RECORDS):
            return "git:" + norm(_repository(j.cwd))
        digest = hashlib.sha256("\0".join(j.step).encode("utf-8", "surrogatepass"))
        scripts = [] if j.job else list(_scripts(j.read_, j.cwd))
        if len(scripts) == 1 and not re.search(r"[|&;<>\n]", j.command):
            digest = hashlib.sha256("\0".join((j.command.split()[0], j.cwd, scripts[0])).encode("utf-8", "surrogatepass"))
        digest.update(_code_digest(j.read_, j.cwd).encode("ascii"))
        return "run:" + digest.hexdigest()[:32]

    async def _by_question(self, j: _Judging) -> tuple:
        """A step nothing passed asked in the chat, and judged again on the yes: what was said must be what runs. Its yes
        reaches the same step alone (`_place`)."""
        command, cwd, read_, verdict, context, asked_said = j.command, j.cwd, j.read_, j.verdict, j.context, j.asked_said
        if verdict.action == "ask" and not context["how"]:
            # Said in the chat in the app's own reading of the step, asked as its risk (`_risk`, cardwait.reaches).
            job = j.job or {}
            walled = context.get("walled")
            if walled:
                # It does not run with their rights, as the mark of a bash command says (words.card_lines).
                verdict = replace(verdict, reasons=[a for a in verdict.reasons if a.kind != "command"])
            asked = await looked(self._question, command, "" if job.get("away") else job.get("folder") or cwd, read_, verdict,
                                 j.card, asked_said, j.passed, not j.cost_read)
            if j.took is not None:
                asked["removing"] = j.took
            if j.risk == "grant" and not j.cost_read:
                # What it adds starts by itself later (GRANTS_LATER), which is no access given to anybody.
                asked["later"] = True
            if _in_bash(j.job) and not walled and not j.card:
                # It runs with the person's own rights: the whole command in sight, under no fold (activity.js).
                asked["whole"] = True
                asked["where"] = await looked(lambda: asked["where"] if words.in_scratch(cwd) else words.each(
                    lambda lang: words.folder_said(cwd, lang)))
            lines = {lang: asked[lang]["lines"] for lang in i18n.CODES}
            code = await looked(_code_digest, read_, cwd)
            yes = await self.ask(asked, j.conversation, j.risk, place=await looked(self._place, j), verdict=j.passed)
            if yes and any(a.kind == "install" for a in verdict.reasons):
                context["installs"] = _manager(next(a.name for a in verdict.reasons if a.kind == "install"))
            if not yes:
                if yes is False:
                    j.no.add(j.step)
                    j.no.update(("kind", a.kind) for a in verdict.reasons)
                status = "declined" if yes is False else "unanswered"
                self.log(command, cwd, read_, verdict, status, said=asked_said, reviewed=context.get("review"))
                return {"status": status, "said": asked_said, "asked": lines}, context
            # What was said in the chat must still be what runs: against the reader's first verdict's action, the code it
            # runs, and this step's deletes and overwrites.
            again = await looked(lambda: j.judge(j.read_now()))
            first = context["verdict"]
            if again.action == "unready":
                self.log(command, cwd, read_, again, "unready", said=asked_said)
                return {"status": "unready", "said": asked_said}, context
            if again.action != first.action or await looked(_code_digest, read_, cwd) != code or (
                    # What the app said of a command, whose files may have changed while the question waited.
                    _in_bash(j.job) and sorted(a.why for a in again.reasons) != sorted(a.why for a in first.reasons)) or (
                    sorted(d["path"] for d in again.deletes) != sorted(d["path"] for d in verdict.deletes)
                    or [d["files"] for d in again.deletes] != [d["files"] for d in verdict.deletes]
                    or sorted(again.overwrites) != sorted(verdict.overwrites)):
                self.log(command, cwd, read_, again, "changed", said=asked_said)
                return {"status": "changed", "said": asked_said}, context
            context["how"] = self.cards.how
            if cardwait.each_time(j.risk) and "deeds" in context:
                context["deeds"] = watched.asked_each(context["deeds"])
            # The card named what is deleted for good: the bin's refusal is not asked about again (`_past_bin`).
            context["for_good"] = j.risk == "delete" and not j.cost_read
        await looked(self._wrote, j.turn, read_)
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

    def _scratch_only(self, read_: reading.Reading, cwd: str, conversation: str, by_app: bool) -> str:
        """The chat's scratch folder when the step, and any code it runs, stays wholly inside it and off the network:
        Windows holds it there, so it runs with no question whoever wrote it; "" otherwise. A command on Windows only, guards
        on; what a file tool does there the app does itself (`by_app`), on every system: a script it changes there runs in the
        workshop, or by a command that is read again."""
        if not conversation or not (by_app or (sys.platform == "win32" and guards.keeper(self.home).read()["on"])):
            return ""
        place = scratch.folder(self.home, conversation)
        root = norm(place)
        if not place.is_dir() or root != one_path(os.path.abspath(place)) or not scratch.inside(
                norm(cwd), root, False) or scratch.survey(str(place)) is None:
            return ""
        for act in read_.acts:
            if (act.kind, act.what) in (("unknown", "read_outside"), ("unknown", "code_delete")):
                # What the chat read before reaches nothing outside the folder from here; what code deletes there is told by the
                # places it names (`_scratch_code`).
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
        # What is written like a place on a drive this computer has not leads nowhere: Word's own names, such as w:shd.
        return found is not None and all(scratch.inside(norm(p), root, False) or _no_drive(p) for p in found)

    def _refused(self, command: str, cwd: str, read_: reading.Reading, verdict: reading.Verdict) -> dict:
        """A step refused, logged, with what it would have done and why, in the person's words."""
        said = words.each(lambda lang: words.refused_said(read_, verdict, lang))
        self.log(command, cwd, read_, verdict, "refused", said=said)
        return {"status": "refused", "said": said, "why": words.each(lambda lang: words.refused(verdict, lang)),
                "reasons": [a.why for a in verdict.reasons][:6],
                # A search that would take in a protected file is made with search_files, which passes over those.
                "search": verdict.search,
                # Refused for how it is written (another shell, Invoke-Expression, an alias, -WhatIf): the same step
                # as one plain PowerShell command is read and judged anew.
                "unplain": bool(verdict.reasons) and all(
                    a.kind == "hidden" and a.what not in ("download_run", BACKGROUND, LOADER, UNREADABLE) for a in verdict.reasons),
                # Refused only for leaving a program running out of the app's sight: the same command runs as a job (jobs.py).
                "background": bool(verdict.reasons) and all(a.what == BACKGROUND for a in verdict.reasons)}

    def _code(self, read_: reading.Reading, verdict: reading.Verdict, cwd: str, turn: str,
              facts: dict | None = None) -> list:
        """Acts for code run past what the reader sees: scripts this command or the chat wrote. After outside material
        it goes to the reviewer ("read_outside"); a file that runs later is asked every time ("runs_later")."""
        from mibo.safety.crossing import turn_read  # noqa: PLC0415 patched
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
                                     name=os.path.basename(path), paths=[path]), *code_words(read_.command, cwd)]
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

    def _question(self, command: str, cwd: str, read_: reading.Reading, verdict: reading.Verdict,
                  card: dict | None, asked_said: dict, passed, removes: bool = True) -> dict:
        """The question said in the chat for a step: the app's own lines for it, a file tool's own lines and
        difference, why the reviewer did not pass it, and the skill a command's file comes from. `cwd` is where a
        file tool's target is, not the folder it was called from; "" for a share not looked at yet. `removes`: the
        files it deletes or replaces are what the question is about."""
        asked = {"type": "command", "command": words.visible((card or {}).get("command") or command), "cwd": words.visible(cwd),
                 # A step they named no folder for works in the chat's own, which says nothing to them.
                 "where": words.folder_names(cwd) if cwd and not words.in_scratch(cwd) else words.each(lambda lang: ""),
                 **words.each(lambda lang: {
                     "title": asked_said[lang],
                     # A file tool's difference says what an overwrite line would, only better.
                     "lines": [words.visible(line) for line in (card or {}).get(lang, {}).get("lines", [])
                               + [line for kind, line in words.card_lines(read_, verdict, lang)
                                  if not (card and kind == "overwrite")]]})}
        if any(a.what == "rule" for a in verdict.reasons):
            # Asked because the person's Ask every time row for a program it runs says so (safety/rules.py).
            for lang in i18n.CODES:
                asked[lang]["lines"].insert(0, i18n.t("setup_rules.asked", lang))
        if (card or {}).get("diff"):
            # An edit's whole difference, with its indentation (activity.js draws it).
            asked["diff"] = card["diff"]
        # How many items it deletes, or files it replaces: what a costly step's sentence and button name (safety/asked.py).
        replaced = verdict.overwrites + [p for a in verdict.reasons if a.kind == "overwrite" and a.what != "unzip" for p in _replaced(a)]
        if removes and (verdict.deletes or replaced):
            asked.update(count=len(verdict.deletes) or len(set(replaced)),
                         removes="delete" if verdict.deletes else "replace")
        if passed is not None:
            # Why the reviewer did not pass it, in one line (under the question's fold, safety/asked.py).
            for lang in i18n.CODES:
                asked[lang]["review"] = passed.line(lang)
        # A command that names a file in a skill's folder says which skill it comes from (skills/store.py).
        from mibo.skills.store import skill_in  # noqa: PLC0415 patched
        skill = skill_in(command, self.home)
        if skill:
            asked["skill"] = skill
            for lang in i18n.CODES:
                # Until FROM_SKILL holds every language, the others keep the English line they fell back to.
                asked[lang]["lines"].insert(0, FROM_SKILL.get(lang, FROM_SKILL["en"]).format(name=skill))
        return asked

    @ends_unanswered
    async def do(self, *given, **more) -> dict:
        """One command from the model (`_do`); one the system could not hold after all, judged anew without that."""
        outcome = await self._do(*given, **more)
        return await self._do(*given, **more) if outcome["status"] == "unheld" else outcome

    def _leave_wall(self, turn: str, step: tuple) -> None:
        """From now on in the turn, `step` runs without the system's wall."""
        self.outside_wall.setdefault(turn, set()).add(step)
        while len(self.outside_wall) > 16:
            self.outside_wall.pop(next(iter(self.outside_wall)))

    async def _do(self, command: str, conversation: str, folder: str, limit_s: float, turn: str,
                  said_no: bool = False, from_outside: bool = False, batch: int = 0, in_material: list | None = None) -> dict:
        not_now = self.ready(conversation) or ({"status": "elevated"} if posixrun.root() else None)
        if not_now:
            return not_now
        if said_no:
            self.said_no.setdefault(turn, set()).add(ELSEWHERE)
        async with self.busy:
            away = await looked(filejob.away, "list", {}, folder, self.grants)
            outcome, reached, _ = await self._share_first(away and {**away, "card": None}, command, conversation,
                                                          turn=turn, from_outside=from_outside, batch=batch)
            if outcome:
                return outcome
            outcome, context = await self.judged(command, conversation, folder, turn=turn, from_outside=from_outside,
                                                 batch=batch, reached=reached, in_material=in_material)
            if outcome:
                return outcome
            if context["tier"] != "read" and not context.get("scratch"):
                acting.did(self.workspace)
            # The folders it may change at places worked out as it runs are copied first, then the files its reading
            # names; what Remove-Item moved to the bin is listed as it runs.
            if self.spared not in ("", turn):
                await asyncio.to_thread(self.checkpoints.turn(self.spared).let_go)
            kept, seen, walled = self.checkpoints.turn(turn, conversation), context.get("seen"), context.get("walled")
            if seen is not None:
                self.spared = turn
                self.running = {"started": time.monotonic(), "last": words.t("copyingFirst", i18n.step_lang(self.home))}
                try:
                    await asyncio.to_thread(kept.keep_folders, seen)
                    # They may have stopped the turn meanwhile.
                    stopped = not self.turn_on(conversation)
                except OSError as e:
                    await asyncio.to_thread(kept.after)
                    if context["copied"]:
                        self.log(command, context["cwd"], context["read"], context["verdict"], "failed", said=context["said"])
                        return self._uncopied(e)
                    # Judged anew, and told so to the reviewer: a step that ran on would not be given back as it was said.
                    self.uncopied.add(turn)
                    return {"status": "unheld"}
                finally:
                    self.running = None
                if stopped:
                    await asyncio.to_thread(kept.after)
                    return {"status": "unwatched"}
            paths, moves = checkpoint.targets(context["read"])
            paths += [path for path in [*context["verdict"].overwrites, *(context.get("single") or [])] if path not in paths]
            large = {path: await asyncio.to_thread(checkpoint.glance, path) for path in context.get("loose") or []}
            uncopied = await self._kept_first(kept, paths, moves)
            if uncopied:
                self.log(command, context["cwd"], context["read"], context["verdict"], "failed", said=context["said"])
                return uncopied
            installs = context.get("installs", "")
            stood = await looked(_projects, context["cwd"]) if installs else {}
            # In the scratch folder, what its code makes is found by looking before and after.
            here = context.get("scratch", "")
            before = await asyncio.to_thread(scratch.survey, here) if here else None
            # What a command that runs with no question may not open, where the system holds it (posixrun.py).
            closed = await asyncio.to_thread(self.grants.closed) if context["read"].script or walled else []
            if walled and sys.platform == "win32":
                await asyncio.to_thread(winfit.used, conversation, walled)
                limit_s = min(winfit.longer(limit_s, seen.files), guardrails.limits("local").time_max_s)
            stop = threading.Event()
            watcher = asyncio.create_task(self._watch(conversation, stop))
            # The code view follows it as it runs (/api/shell/running): the command, its folder and each line.
            self.running = {"started": time.monotonic(), "last": "", "turn": turn, "command": command,
                            "conversation": conversation, "cwd": context["cwd"], "live": Live(), "run": os.urandom(4).hex()}
            loop, moved = asyncio.get_running_loop(), asyncio.Event()
            # Still running at its limit, it goes on in the background up to the set's longest run (jobs.py).
            longest = guardrails.limits("local").time_max_s
            job = jobs.Job(command, context["cwd"], conversation, turn, "powershell" if sys.platform == "win32" else "bash",
                           self.running["live"], stop, longest, lambda: loop.call_soon_threadsafe(moved.set),
                           _clipboard(context["read"])) if limit_s < longest and jobs.room() else None
            # The filter's lease lasts as long as the command, in the background too (`_job_ended`).
            leased = contextlib.ExitStack()
            lease = leased.enter_context(self._filter(command, context))

            def ran() -> dict:
                try:
                    return running.run(command, context["cwd"], tier=context["tier"], online=context["online"], home=self.home,
                                       limit_s=limit_s, stop=stop, progress=self.running, scratch_folder=here,
                                       read_=context["read"], closed=closed, work=[walled] if walled else [],
                                       shut=SHUT if walled else (), job=job, network=bool(context.get("walled_online")),
                                       lease=lease)
                finally:
                    if job is not None:
                        job.exited.set()
            runner = asyncio.ensure_future(asyncio.to_thread(ran))
            tail = {"command": command, "conversation": conversation, "turn": turn, "before": before, "closed": closed,
                    "installs": installs, "stood": stood, "large": large, "moves": moves, "lease": lease}
            waiter = asyncio.ensure_future(moved.wait())
            try:
                await asyncio.wait([runner, waiter], return_when=asyncio.FIRST_COMPLETED)
                if not runner.done():
                    return await self._moved(job, runner, context, kept, leased, limit_s=limit_s, **tail)
                done = runner.result()
            except confine.Unconfined as e:
                # Never run without the system's limits.
                await asyncio.to_thread(kept.after)
                if walled:
                    # Nothing ran: a closed place stands in that folder, or the disk is full.
                    self._leave_wall(turn, context["step"])
                    return {"status": "unheld"}
                self.log(command, context["cwd"], context["read"], context["verdict"], "unconfined", said=context["said"])
                what = ("Windows' limits for this command could not be set up" if sys.platform == "win32"
                        else "the system could not start this command")
                return {"status": "error", "message": f"{what} ({e.strerror or e}), so it was not run."}
            finally:
                ended = time.time()
                watcher.cancel()
                waiter.cancel()
                leased.close()
                self.running = None
            return await self._after(done, context, kept, ended, **tail)

    async def _moved(self, job: jobs.Job, runner: asyncio.Future, context: dict, kept: checkpoint.Turn,
                     leased: contextlib.ExitStack, *, limit_s: float, **tail) -> dict:
        """A command still running at its limit, now a job in the background: what it printed so far, as dsh's promoted result
        gives it, and the job's id. Its record of changes waits aside (checkpoint.Turn.aside) while the turn goes on; once
        it ends, what came of it is listed as any command's (`_after`) and told to the model then (shell/tool.py)."""
        jobs.add(job)
        await asyncio.to_thread(kept.aside, job.id)
        # Handed over only now: until the job's task holds it, the caller's `finally` closes it.
        task = asyncio.create_task(self._job_ended(job, runner, context, leased.pop_all(), tail))
        self.jobs[job.id] = task
        task.add_done_callback(lambda _: self.jobs.pop(job.id, None))
        here, walled = context.get("scratch", ""), context.get("walled")
        return {"status": "done", "moved": job.id, "said": context["said"], "asked": context["how"] in PRESSED,
                "how": context["how"], "cwd": context["cwd"], "code": None, "out": job.new_output(), "err": "", "native": "",
                "clipped": False, "timed_out": False, "stopped": False, "seconds": round(limit_s),
                "came_in": [], "reads": _files_read(context["read"]),
                # Undo takes back what it changes once it has ended: the reply that started it keeps the button.
                **({"later_changes": True} if context["tier"] != "read" else {}),
                **({"scratch": True} if here else {}), **({"walled": True} if walled else {}),
                **({"clipboard": True} if job.clipboard else {})}

    async def _job_ended(self, job: jobs.Job, runner: asyncio.Future, context: dict, leased: contextlib.ExitStack,
                         tail: dict) -> None:
        """A job's end, listed with the turn's other changes once no other step is at work."""
        outcome = {"status": "error", "message": "what it did could not be listed"}
        try:
            # Still work under way once the reply that started it has finished: the computer stays awake (system/awake.py).
            with awake.held(awake.wanted(self.desktop)), leased:
                done = await runner
            ended = time.time()
            if job.gone:
                # Its chat or conversation was deleted, and its record of changes with it.
                return
            async with self.busy:
                kept = self.checkpoints.turn(job.turn, job.conversation)
                await asyncio.to_thread(kept.rejoin, job.id)
                outcome = await self._after(done, context, kept, ended, **tail)
        except Exception:
            # Its record waits aside for the next start (checkpoint.recover); the job is told as ended all the same.
            logger.exception("a background job's end could not be listed")
        finally:
            jobs.ended(job, outcome)

    async def stop_jobs(self, turn: str) -> None:
        """Ends the turn's jobs and waits until what they did is listed: undo takes back the turn whole."""
        waiting = [self.jobs[job.id] for job in jobs.listed() if job.turn == turn and job.id in self.jobs]
        for job in jobs.listed():
            if job.turn == turn:
                jobs.stop(job, "person")
        await asyncio.gather(*waiting)

    async def _after(self, done: dict, context: dict, kept: checkpoint.Turn, ended: float, *, command: str, conversation: str,
                     turn: str, before, closed: list, installs: str, stood: dict, large: dict, moves: list,
                     lease: netproxy.Lease | None) -> dict:
        """What came of a command that ran: what it left that would run by itself put back, what the bin did not take asked
        about, its changes listed for undo, and the outcome the model is told."""
        seen, walled, here = context.get("seen"), context.get("walled"), context.get("scratch", "")
        if done["unready"]:
            # Its PowerShell never got as far as the command: nothing of it ran, and that is no result of it.
            await asyncio.to_thread(kept.after)
            if walled:
                self._leave_wall(turn, context["step"])
                return {"status": "unheld"}
            self.log(command, context["cwd"], context["read"], context["verdict"], "unready", said=context["said"])
            return {"status": "unready"}
        await asyncio.to_thread(mark_fetched, context["read"])
        if installs:
            await asyncio.to_thread(self._filled, turn, installs, context["cwd"], stood)
        # When Windows' limits stopped it: which one and why, in one line for the model.
        done["limit"] = done.get("limit") or (guards.refused_line(
            done["err"] + "\n" + done.get("native", ""), context["tier"], context["online"],
            self.home) if sys.platform == "win32" else "")
        # What it left where it would run by itself is put back; what the copy does not hold there is only told.
        back, out = await asyncio.to_thread(kept.put_back, self._by_itself, context.get("unpacks", ())) if not (
            context.get("alone")) else ([], [])
        changed = [path for path in done.pop("shut", ()) if path not in back + out]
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
        changes = await asyncio.to_thread(lambda: kept.after(
            recycled=done["recycled"], destroyed=(past or {}).get("destroyed", []), ended=ended))
        # What did its work and failed with no word on it failed by itself.
        if done.pop("unsaid", False) and not (changes or back or out or changed):
            done["limit"] = done["limit"] or (posixrun.LIMIT_ONLINE if context.get("walled_online") else posixrun.LIMIT)
        if lease is not None and lease.refused:
            # Not tried outside the wall next time: that would go around the filter.
            done["limit"] = FILTERED.format(hosts=", ".join(dict.fromkeys(lease.refused)))
        elif walled and (done["limit"] or back or out or changed):
            self._leave_wall(turn, context["step"])
        # What it was read to do is not said as done when it met an error: the list below says what the look found. One that
        # only looks says with a 1 that it found nothing.
        looks = done["code"] == 1 and all(a.kind == "read" and not a.write for a in context["read"].acts)
        failed = done.pop("failed", False) or (bool(done["code"]) and not looks and not done["timed_out"] and not done["stopped"])
        whole = "" if done["code"] or done.get("clipped") or done["timed_out"] or done["stopped"] else _printed_whole(context["read"])
        if whole:
            await asyncio.to_thread(self._saw, conversation, whole)
        said = words.each(lambda lang: words.t("withErrors", lang, what=words.summary(context["read"], lang, "card"))) if (
            failed) else context["said"]
        said = _added(said, *(["keptCopy"] if past and past["kept"] else []))
        # Said only where something there changed, or where that cannot be told.
        loose = [path for path, was in large.items() if was is None or await asyncio.to_thread(checkpoint.glance, path) != was]
        if loose:
            said = {lang: _added({lang: line}, "notHeld", names=words.t("listSep", lang).join(
                words.quote(words.folder_name(path, lang), lang) for path in loose[:3]))[lang] for lang, line in said.items()}
        for key, paths in (("putBack", back), ("tookOut", out)):
            if paths:
                said = _added(said, key, names=", ".join(
                    words.visible(os.path.relpath(path, context["cwd"])) for path in paths[:10]))
        await asyncio.to_thread(self.grants.carry, kept.moved)
        self.log(command, context["cwd"], context["read"], context["verdict"], "ran",
                 _for_log(done, conversation), said=said, how=context["how"],
                 reviewed=context.get("review"))
        acting.saw(self.workspace, context.get("deeds", []))
        return {"status": "done", "said": said, "asked": context["how"] in PRESSED, "how": context["how"],
                "cwd": context["cwd"], "changes": changes, "came_in": await asyncio.to_thread(
                    _came_in, context["read"]), "reads": _files_read(context["read"]), **done, **({"past_bin": past} if past else {}),
                "left_out": await asyncio.to_thread(_left_out, context["read"], closed) if done.get("held") else [],
                **({"scratch": True} if here else {}), **({"walled": True} if walled else {}),
                **({"put_back": back} if back else {}), **({"took_out": out} if out else {}),
                **({"by_itself": changed} if changed else {}),
                # What of the folders it may have changed undo does not hold.
                **({"uncovered": seen.left_out} if seen is not None and seen.left_out and changes else {}),
                **({"loose": loose} if loose else {}), **({"handed": True} if context.get("handed") else {}),
                # What it printed holds the clipboard, which anything may have put there (design 3.4, L12).
                **({"clipboard": True} if _clipboard(context["read"]) else {})}

    @staticmethod
    def _uncopied(e: OSError) -> dict:
        return {"status": "error", "message": f"{e.filename or 'a file there'} could not be copied first ({e.strerror or e}), "
                                              "so undo could not give it back and nothing was done."}

    async def _kept_first(self, kept: checkpoint.Turn, paths: list[str], moves: list) -> dict | None:
        """What a step changes, kept for undo before it does; the outcome where that cannot be done."""
        try:
            await asyncio.to_thread(kept.before, paths, moves)
        except OSError as e:
            await asyncio.to_thread(kept.after)
            return self._uncopied(e)
        return None

    def _moved_out(self, moves: list) -> None:
        """What a step moved out of a scratch folder takes its new place's label (scratch.unlabel)."""
        root = self.grants.places.scratch
        for src, to in moves:
            # Into a folder that was there, the item lands inside it by its own name (checkpoint.Turn.after).
            inside = os.path.join(to, os.path.basename(src.rstrip("\\/")))
            item = inside if os.path.isdir(to) and os.path.lexists(inside) else to
            if under(norm(os.path.dirname(src.rstrip("\\/"))), root) and not under(norm(item), root):
                scratch.unlabel(item)

    async def _past_bin(self, unbinned: list[str], conversation: str, kept: checkpoint.Turn,
                        context: dict, confined: bool = False) -> dict | None:
        """What the Recycle Bin cannot take, deleted for good: with no question what is copied to the checkpoint first
        (Turn.keep_whole), the rest only on a yes, to a card of its own unless the step's own card said it. A command's are
        deleted under its own tier's limits. {"asked": what was not copied, "answer", "destroyed", "kept", "left",
        "partly"}, or None when the bin took everything."""
        past = [p for p in dict.fromkeys(unbinned)
                if os.path.lexists(p) and await asyncio.to_thread(files.bin_refuses, p)]
        if not past:
            return None
        if not self.turn_on(conversation):
            # The turn ended (they stopped it): nothing is asked after it, and nothing deleted.
            return {"asked": past, "answer": None, "destroyed": [], "kept": [], "left": past, "partly": []}
        copied = [p for p in past if await asyncio.to_thread(kept.keep_whole, p)]
        asked, answer = [p for p in past if p not in copied], True
        if asked and not context.get("for_good"):
            answer = await self.ask(self._for_good_card(asked), conversation, "delete")
        going = past if answer else copied
        if going:
            stop = threading.Event()
            watcher = asyncio.create_task(self._watch(conversation, stop))
            self.running = {"started": time.monotonic(), "last": ""}
            try:
                if confined:
                    await asyncio.to_thread(running.destroy, going, context["tier"], context["online"], self.home, stop,
                                            self.running)
                else:
                    await asyncio.to_thread(files.destroy, going, stop)
            finally:
                watcher.cancel()
                self.running = None
        left = [p for p in past if os.path.lexists(p)]
        destroyed = [p for p in past if p not in left]
        # A folder that could not be deleted whole may have lost some of what it held.
        return {"asked": asked, "answer": answer, "destroyed": destroyed, "kept": [p for p in copied if p in destroyed],
                "left": left, "partly": [p for p in left if p in going and os.path.isdir(p) and not os.path.islink(p)]}

    @staticmethod
    def _for_good_card(paths: list[str]) -> dict:
        """The question before `paths`, which the Recycle Bin cannot take and no copy keeps, are deleted for good."""
        def title(lang: str) -> str:
            if len(paths) > 1:
                return words.t("cardDeleteMany", lang, count=len(paths))
            return words.t("cardDeleteOne", lang, name=words.quote(os.path.basename(paths[0].rstrip("\\/")), lang))

        rest = len(paths) - 10
        return {"type": "command", "command": "", "cwd": "", "where": words.each(lambda lang: ""), "count": len(paths),
                "removes": "unbinned", **words.each(lambda lang: {
                    "title": title(lang),
                    "lines": [words.visible(p) for p in paths[:10]]
                    + ([words.t("moreNotShown", lang, count=rest)] if rest > 0 else [])})}

    def _made_new(self, args: dict, base: str) -> bool:
        """Whether a write makes a new file and would not be refused with no question (`judged`: read-only mode, a
        never act, a protected place). A refusal comes first, so the guide coming back instead never tells whether
        a file is in a secret's place (Grants.blocked: "not even whether it is there")."""
        if self.mode() == "read":
            return False
        place = filejob._place(args.get("path") or "", base, self.grants)
        acts = files.acts({"op": "write", "path": place, "folder": os.path.dirname(place)}, base)
        verdict = reading.judge(reading.Reading("", base, acts, []), self.grants)
        return verdict.action not in ("refuse", "invalid", "bin") and not os.path.exists(place)

    def _placed(self, op: str, args: dict, base: str, turn: str) -> tuple[dict | None, bool]:
        """(the job of a call judged by its places before anything there is looked at, whether the file may be told of): what
        is not there, or does not match, is answered with names, and with a file's own nearest lines. The job is None when
        nothing keeps the call out."""
        def place(raw, find: bool = False) -> str:
            return filejob._place(raw or "", base, self.grants, find)

        def judged(job: dict) -> reading.Verdict:
            return reading.judge(reading.Reading("", base, files.acts(job, base), []), grants)

        grants = Passed(self.grants, self._turn_marks(turn)[2])
        if op == "move":
            moves = [{"from": place(m.get("from"), True), "to": place(m.get("to")), "folder": ""}
                     for m in args.get("moves") or [] if isinstance(m, dict)]
            job = {"op": op, "moves": moves, "copy": bool(args.get("copy")), "folder": base}
            named = [m[end] for m in moves for end in ("from", "to")]
        elif op == "delete":
            named = [place(p, True) for p in args.get("paths") or [] if str(p).strip()]
            job = {"op": op, "paths": named, "folder": base}
        elif op == "open" and filejob._WEB.match(str(args.get("path") or "").strip()):
            return None, True
        elif op == "patch":
            # Each file a patch names, as an edit of it alone would be judged first.
            near = True
            for raw in patch.paths(str(args.get("patch") or "")):
                path = place(raw)
                job = {"op": "read", "path": path, "folder": os.path.dirname(path)}
                verdict = judged(job)
                if verdict.action == "folder" and os.path.isfile(path):
                    return {**job, "op": "write", "kind": "edit"}, False
                if verdict.action == "refuse":
                    return job, False
                near = near and verdict.action == "run"
            return None, near
        else:
            path = place(args.get("path"), op != "write")
            job = {"op": op if op in ("list", "search", "open") else "read", "path": path, "folder": os.path.dirname(path),
                   "recursive": bool(args.get("recursive")), "text": str(args.get("text") or "")}
            verdict = judged(job)
            if op in ("write", "edit") and ((verdict.action == "folder" and os.path.isfile(path)) or (
                    op == "write" and verdict.action == "refuse")):
                job.update(op="write", kind=op)
                return job, False
            return job if verdict.action == "refuse" else None, verdict.action == "run"
        closed = self.grants.now()
        return job if any(closed.denied(norm(path)) for path in named) else None, True

    @ends_unanswered
    async def file(self, op: str, args: dict, conversation: str, folder: str, turn: str,
                   said_no: bool = False, from_outside: bool = False, guide_first: bool = False,
                   look_at: bool = True, batch: int = 0) -> dict:
        """One file tool, judged by its paths as a command doing it would be, then done in Python. `guide_first`: a new
        file's write is not done, for the answer to be how it is made; `look_at` false: no pictures are drawn."""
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
            away = await looked(filejob.away, op, args, folder, self.grants)
            outcome, reached, how = await self._share_first(away, files.call(away) if away else "", conversation,
                                                            turn=turn, from_outside=from_outside, batch=batch)
            if outcome:
                return {**outcome, "took": took}
            base, ask_first = await looked(self.cwd_for, folder, conversation, bool(reached))
            if ask_first or (not base and folder and await looked(os.path.isdir, folder)):
                # A folder not granted, often the parent of a granted one when the model split a path: the paths
                # are joined to it and judged on their own (asking for a folder only when they lie outside).
                base, folder = ask_first or await looked(os.path.realpath, folder), ""
            if not base:
                return {"status": "bad_folder"}
            if guide_first and await looked(self._made_new, args, base):
                return {"status": "guide_first"}
            placed, near = await looked(self._placed, op, args, base, turn)
            if placed:
                outcome, _ = await self.judged(files.call(placed), conversation, folder, job=placed, turn=turn,
                                               from_outside=from_outside, batch=batch, reached=reached, place_only=True)
                if outcome:
                    return {**outcome, "took": took}
            try:
                job = await looked(filejob.prepare, op, args, base, self.grants, near or placed is not None)
            except ValueError as e:
                return {"status": "error", "message": str(e)}
            if job.get("loses") and not words.in_scratch(job["path"]) and norm(job["path"]) not in self.wrote.get(turn, ()) and (
                    job["path"], job["loses"]) not in (told := self.told_lost.setdefault(turn, set())):
                # Of theirs, not one the turn made; once, as the same call again is meant.
                told.add((job["path"], job["loses"]))
                while len(self.told_lost) > 16:
                    self.told_lost.pop(next(iter(self.told_lost)))
                return {"status": "error", "message": (
                    f"{os.path.basename(job['path'])} holds {job['loses']} that this new one would not. Change its words with edit_file, which "
                    "leaves everything else as it is, or write the new one under another name. If they asked for it to be replaced as a "
                    "whole, call write_file again exactly as it was, and tell them what went.")}
            # Before the gate, so a change that would not be done is never asked about.
            unread, stale = await looked(
                lambda: guardrails.older("shell").unread(self, job, args, conversation) or ("", False))
            if unread:
                return {"status": "error", "message": unread}
            if job["op"] == "open" and await looked(downloaded, job["path"]) and guardrails.older("shell").unread_run():
                # A program or script that came from the web is never opened in the full set; the lean set asks.
                said = words.in_each("refused.downloaded")
                self.grants.log({"command": f"open {job['path']}", "outcome": "refused", "why": ["downloaded"]})
                return {"status": "refused", "said": said, "why": said, "reasons": ["it came from the web"]}
            command = files.call(job)
            outcome, context = await self.judged(command, conversation, folder, card=job.get("card"), job=job,
                                                 turn=turn, from_outside=from_outside, batch=batch, reached=reached)
            mark("judged")
            if outcome:
                return {**outcome, "took": took}
            context["how"] = context["how"] or how
            if job["op"] not in ("read", "list", "search") and not context.get("scratch"):
                acting.did(self.workspace)
            kept = self.checkpoints.turn(turn, conversation)
            moves = [(m["from"], m["to"]) for m in job["moves"]] if job["op"] == "move" and not job["copy"] else [
                (c["path"], c["to"]) for c in job.get("changes") or () if filejob.moved(c)]
            if job.get("changes"):
                written = [one for c in job["changes"] for one in ((c["to"], c["path"]) if c["to"] else (c["path"],))]
            else:
                written = [job["path"]] if job["op"] == "write" else [m["to"] for m in job["moves"]] if job["op"] == "move" else []
            uncopied = await self._kept_first(kept, written, moves)
            if uncopied:
                return {**uncopied, "took": took}
            # A capped list kept whole is named after a temporary chat, so it goes with it (spill.private).
            if job["op"] in ("list", "search") and channels.private_chat(conversation):
                job["kept_as"] = channels.file_name(conversation)
            try:
                reach = Passed(self.grants, self._turn_marks(turn)[2])
                theirs = await looked(library.theirs_since, self.home, job["path"]) if job["op"] in ("read", "write") and any(
                    Path(job["path"]).is_relative_to(own) for own in (scratch.BASE, library.root(self.home))) else ""
                out = await (looked(filejob.perform, job, reach, self.home, within=READ_S)
                             if job["op"] in ("read", "list", "search")
                             else asyncio.to_thread(filejob.perform, job, reach, self.home))
            except OSError as e:
                out = f"Failed: {e.strerror or e} ({e.filename or ''})"
                self.log(command, context["cwd"], context["read"], context["verdict"], "failed",
                         _for_log({"code": 1, "out": out, "seconds": 0, "timed_out": False, "stopped": False},
                                  conversation))
                return {"status": "error", "message": out,
                        "changes": await asyncio.to_thread(kept.after)}
            moves = [(m["from"], m["to"]) for m in job["moves"]] if job["op"] == "move" and not job["copy"] else []
            for path in job.get("only_copy") or []:
                # Undo would take it away as a folder the turn made.
                kept.skip(path)
            if job.get("span"):
                await asyncio.to_thread(self._read_lines, conversation, job["path"], job["span"])
            elif job["op"] == "write" and not stale:
                # Its own write counts as a read [own choice: the docs are silent]; after a stale edit the other
                # changes are still unseen, so the next change is told again.
                for path in [c["to"] or c["path"] for c in job["changes"] if c["bytes"] is not None] if job.get(
                        "changes") else [job["path"]]:
                    await asyncio.to_thread(self._saw, conversation, path)
            if stale:
                out += STALE_EDIT.format(path=job["path"])
            if theirs:
                out += THEIRS_SINCE.format(path=theirs)
            past = await self._past_bin(job.get("unbinned") or [], conversation, kept, context)
            if past and past["answer"] is False:
                self.said_no.setdefault(turn, set()).add(("step", command, context["cwd"], ""))
            await asyncio.to_thread(self._moved_out, moves)
            changes = await asyncio.to_thread(lambda: kept.after(
                recycled=job.get("recycled") or [], destroyed=(past or {}).get("destroyed", [])))
            await asyncio.to_thread(self.grants.carry, kept.moved)
            said = job.get("said") or context["said"]
            if job["op"] == "delete" and job.get("recycled") != job["paths"]:
                # Not all of it went to the bin: the step's line says what came of each part.
                moved, gone = len(job.get("recycled") or []), len((past or {}).get("destroyed") or [])
                left = sum(os.path.lexists(p) for p in job["paths"])
                said = words.in_each("keptCopy") if past and past["kept"] == job["paths"] else words.in_each(
                    "deleteOutcome", moved=moved, gone=gone, left=left)
            self.log(command, context["cwd"], context["read"], context["verdict"], "ran",
                     _for_log({"code": 0, "out": out, "seconds": 0, "timed_out": False, "stopped": False}, conversation),
                     said=said, how=context["how"], reviewed=context.get("review"))
            acting.saw(self.workspace, context.get("deeds", []))
            mark("done")
            if look_at and job["op"] in ("write", "edit") and os.path.splitext(job["path"])[1].lower() in look.KINDS:
                # A deck or a document made or changed comes back with pictures of it, as the panel draws it, for the
                # model to check before it gives it to them (look.py).
                job["pictures"] = await look.pictures(self.home, job["path"])
                out += (" Pictures of it as the app shows it follow: look at each before you give it to them, and fix "
                        "what is off." if job["pictures"] else f" It could not be drawn to look at{_fault(job['path'])}.")
                mark("drawn")
            if job["op"] == "read" and job.get("pages") and os.path.splitext(job["path"])[1].lower() in office.KINDS:
                # The slides, pages or sheets asked for, as the panel draws them (look.py); a PDF's were drawn with its text.
                job["pictures"] = await look.pictures(self.home, job["path"], job["pages"]) if look_at else []
                mark("drawn")
                out += files.PAGES_DRAWN if job["pictures"] else files.PAGES_UNDRAWN
            return {"status": "done", "out": out, "said": said, "took": took, **_view(job),
                    "asked": context["how"] in PRESSED, "how": context["how"], "cwd": context["cwd"], "changes": changes,
                    "came_in": await asyncio.to_thread(_came_in, context["read"], job.get("took") or ()),
                    **({"pictures": job["pictures"]} if job.get("pictures") else {}),
                    **{k: job[k] for k in ("found", "partly", "told") if job.get(k)},
                    # What a check looks at again by itself (`again`).
                    **({"looked": {k: job[k] for k in LOOK_ARGS if job.get(k)}} if job["op"] in ("read", "list")
                       and not reached else {}),
                    **({"past_bin": past} if past else {}), **({"scratch": True} if context.get("scratch") else {})}

    async def make(self, *given, **more) -> dict:
        """A Python script of the model's (`_make`); one the system could not hold after all, judged without that."""
        outcome = await self._make(*given, **more)
        return await self._make(*given, **more, held=False) if outcome["status"] == "unheld" else outcome

    async def _make(self, name: str, code: str, show: list[str], conversation: str, turn: str, limit_s: float,
                    look_at: bool = True, held: bool = True) -> dict:
        """A Python script of the model's, kept as `name` in the chat's scratch folder and run there (workshop.py): with no
        question where the system holds it to that folder and off the network, and else judged as a command that runs it is
        (`judged`): one read to stay in there runs, any other is the reviewer's or theirs. `code` "" runs the script as it is kept;
        `show` names files it made to be seen as pictures, each with the slides, pages or sheets wanted."""
        not_now = self.ready(conversation)
        if not_now:
            return not_now
        if self.mode() == "read":
            return {"status": "read_mode", "shown": words.in_each("readOnly")}
        async with self.busy:
            here = await looked(scratch.made, self.home, conversation)
            script = os.path.join(here, os.path.basename(name))
            # A link there would lead the app itself out of the folder, which the system holds the script to alone.
            before = await asyncio.to_thread(scratch.survey, here) if here else None
            if before is None:
                return {"status": "error", "message": "this chat's scratch folder holds a link, or more files than are looked "
                                                      "through. Delete what is not needed there with delete_files."}
            if not code and not os.path.isfile(script):
                return {"status": "error", "message": f"there is no {os.path.basename(name)} in this chat's scratch folder. Give its `code`."}
            kept = self.checkpoints.turn(turn, conversation)
            uncopied = await self._kept_first(kept, [script] if code else [], [])
            if uncopied:
                return uncopied
            if code:
                await asyncio.to_thread(Path(script).write_text, code, encoding="utf-8", newline="\n")
                # Its own words: changed with edit_file with no read first, as a file it wrote is.
                await asyncio.to_thread(self._saw, conversation, script)
            else:
                code = await asyncio.to_thread(Path(script).read_text, encoding="utf-8", errors="replace")
            held = held and await asyncio.to_thread(workshop.holds, here)
            if not held:
                self.wrote.setdefault(turn, set()).add(norm(script))
                work = workshop.work(code)
                outcome, _ = await self.judged(f'python "{os.path.basename(script)}"', conversation, here, turn=turn, card={
                    "command": code, **words.each(lambda lang: {"title": words.t("workAsked", lang, what=words.t(f"work.{work}.ask", lang))})})
                if outcome:
                    await asyncio.to_thread(kept.after)
                    return outcome
            closed = await asyncio.to_thread(self.grants.closed)
            if sys.platform == "win32":
                await asyncio.to_thread(winfit.used, conversation, here)
            loop, studio, stop = asyncio.get_running_loop(), Studio(self.home), threading.Event()
            watcher = asyncio.create_task(self._watch(conversation, stop))
            self.running = {"started": time.monotonic(), "last": "", "turn": turn, "command": code, "lang": "python",
                            "conversation": conversation, "cwd": here, "live": Live(), "run": os.urandom(4).hex()}
            try:
                done = await asyncio.to_thread(
                    workshop.make, os.path.basename(script), here, held=held, closed=closed, limit_s=limit_s, stop=stop, progress=self.running,
                    draw=lambda asked: asyncio.run_coroutine_threadsafe(studio.draw(asked), loop).result())
            except confine.Unconfined as e:
                await asyncio.to_thread(kept.after)
                if held:
                    return {"status": "unheld"}
                return {"status": "error", "message": f"the system's limits for it could not be set up ({e.strerror or e}), so it was "
                                                      "not run."}
            finally:
                ended = time.time()
                watcher.cancel()
                self.running = None
                await studio.close()
            after = await asyncio.to_thread(scratch.survey, here)
            made, changed = scratch.changes(before, after) if after is not None else ([], [])
            if done["filled"]:
                for path in made:
                    os.remove(path)
                made = []
            unseen = await asyncio.to_thread(self._finished, [path for path in made + changed if path != script], done["reads"])
            kept.noticed([path for path in made if path != script], [path for path in changed if path != script])
            kept.state["workings"] = list(dict.fromkeys([*kept.state.get("workings", []), script, *made]))
            changes = await asyncio.to_thread(lambda: kept.after(ended=ended))
            shown = await self._seen(show if after is not None and look_at else [], here)
            work = workshop.work(code, [path for path in made + changed if path != script])
            said = words.in_each(f"work.{work}.ed")
            self.grants.log({"command": f"python {os.path.basename(script)}", "cwd": here, "outcome": "ran", "kinds": ["program"], "said": said,
                             "why": [], "action": "run", **{key: done[key] for key in ("code", "seconds", "timed_out", "stopped", "filled")},
                             "out": _for_log({**done}, conversation)["out"][:LOG_OUT]})
            # What it read outside, as a read_file of each would be told (crossing.saw), but for what the system itself reads.
            # The files its text names among them, since a library in C opens one without a word.
            reads = [path for path in dict.fromkeys([*done.pop("reads"), *(await looked(places, code, here) or [])]) if self.grants.theirs(
                norm(path)) and not scratch.inside(norm(path), norm(here), False) and os.path.isfile(path)]
            return {"status": "done", "said": said, "cwd": here, "changes": changes, "text": code, "reads": reads[:40],
                    "came_in": await looked(lambda: [path for path in reads[:40] if came_in(path)]), "file": os.path.basename(script), **done, **shown, "untold": unseen,
                    "made": [os.path.relpath(path, here) for path in made + changed if path != script]}

    @staticmethod
    def _finished(paths: list[str], reads=()) -> list[str]:
        """The Office files a script made, each with what its library left undone (office/finish.py); what is to be told of them.
        `reads`: the files it read, whose own links to elsewhere may stay."""
        from mibo.shell.office import finish  # noqa: PLC0415 start
        told = []
        theirs = frozenset(place for path in reads if path not in paths and os.path.splitext(path)[1].lower() in office.KINDS and os.path.isfile(path)
                           for place in finish.loads(Path(path).read_bytes()))
        for path in paths:
            ext = os.path.splitext(path)[1].lower()
            if ext not in office.KINDS or os.path.getsize(path) > files.TEXT_MAX:
                continue
            was = Path(path).read_bytes()
            try:
                now, lines = finish.finished(ext, was, theirs)
            except ValueError as e:
                now, lines = was, [str(e)]
            except Exception as e:  # a file of any make: it stands as the script left it
                logger.warning("%s left as its script made it: %s", os.path.basename(path), e)
                continue
            if now != was:
                Path(path).write_bytes(now)
            told += [f"{os.path.basename(path)}: {line}" for line in lines]
        return told

    async def _seen(self, show: list[str], here: str) -> dict:
        """Pictures of the files of the scratch folder that `show` names: {"pictures", "pictured": what they are of, "unseen":
        a line for each that could not be drawn}."""
        found: dict = {"pictures": [], "pictured": [], "unseen": []}
        for asked in show:
            name, only = (asked, []) if os.path.isfile(os.path.join(here, asked)) else look.numbered(asked)
            path = os.path.join(here, name)
            if not scratch.inside(norm(path), norm(here), True) or not os.path.isfile(path):
                found["unseen"].append(f"{asked}: no such file there")
                continue
            if os.path.splitext(path)[1].lower() in look.KINDS:
                pictures = await look.pictures(self.home, path, only or None)
            else:
                pictures = await looked(look.picture, path)
            if pictures:
                found["pictures"] += pictures
                found["pictured"].append(asked + (f" ({len(pictures)} pictures)" if len(pictures) > 1 else ""))
            else:
                found["unseen"].append(f"{asked}: not a picture or an Office file, nothing of that number in it, or it could not be drawn")
        return found

    async def again(self, tool: str, args: dict) -> str | None:
        """What a read_file or list_files a check of a scheduled task made gives now, made by code with no turn under way;
        None where it would be asked about, or cannot be made."""
        op = "read" if tool == "read_file" else "list"
        try:
            if self.mode() == "off" or await looked(filejob.away, op, args, "", self.grants):
                return None
            placed, free = await looked(self._placed, op, args, "", "")
            if placed or not free:
                return None
            job = await looked(filejob.prepare, op, args, "", self.grants)
            return await looked(filejob.perform, job, self.grants, self.home, within=READ_S)
        except (OSError, ValueError, Unanswered):
            return None

    def present(self, paths: list, conversation: str, folder: str, turn: str) -> dict:
        """The files the model gives the person (present_files, shell/library.py): each a plain file the character may
        read with no question, never a link or a place never touched; one in this chat's scratch folder is copied
        into the library. {"status", "shown": names, "unseen": why, by its name, a picture among them cannot be drawn,
        "refused": a line each}."""
        base = self.cwd_for(folder, conversation)[0] if folder else ""
        granted = self.grants.folders()
        here = norm(scratch.folder(self.home, conversation)) if conversation else ""
        shown, unseen, refused = [], {}, []
        for given in paths:
            path = given if os.path.isabs(given) or not base else os.path.join(base, given)
            if not os.path.isabs(path):
                refused.append(f"{given}: name it in full, or with `folder`")
                continue
            if names_share(path, granted):
                refused.append(f"{given}: {NOT_SHOWN}")
                continue
            if not library.plain(path):
                refused.append(f"{given}: no such file (a folder or a link is not given)")
                continue
            real = norm(path)
            # A file tool's reach: a copy kept in the library from an earlier chat is given again.
            if self.grants.places.blocked(real, False, kept=True) or not self.grants.open(real, False, kept=True):
                refused.append(f"{given}: {NOT_SHOWN}")
                continue
            copy = bool(here) and under(real, here) and real != here
            if copy and os.path.getsize(path) > PRESENT_COPY_MAX:
                refused.append(f"{given}: larger than {PRESENT_COPY_MAX >> 20} MB, too large to keep a copy of; move "
                               "it to one of their folders with move_files, then present it there")
                continue
            row = library.keep(self.home, conversation, turn, os.path.realpath(path), copy)
            shown.append(row["name"])
            if pictures.named(row["name"]) and (why := pictures.fault(row["path"])):
                unseen[row["name"]] = why
        return {"status": "done" if shown else "refused", "shown": shown, "refused": refused,
                **({"unseen": unseen} if unseen else {})}

    async def _watch(self, conversation: str, stop: threading.Event) -> None:
        """The turn ended in the chat (stopped, or the page went away): the command's tree is ended."""
        while True:
            await asyncio.sleep(0.5)
            if not self.turn_on(conversation):
                stop.set()
                return

    def view(self) -> dict:
        folders = self.grants.folders()
        granted, read_only = set(self.grants.roots()), self.grants.read_only()
        return {
            "elevated": running.elevated() or posixrun.root(), "mode": self.mode(),
            # Each name under every interface language's code.
            "folders": [{"path": p, **words.folder_names(p), "read_only": norms([p])[0] in read_only} for p in folders],
            "rules": [{"program": r["program"], "shown": r["shown"], "folder": r["folder"],
                       **words.folder_names(r["folder"])} for r in self.grants.rules()],
            "known": [{**row, **words.in_each(f"folders.{row['key']}"), "granted": norms([row["path"]])[0] in granted}
                      for row in known_folders()],
            "never": [words.in_each(f"never.{key}") for key in NEVER if key != "downloaded" or guardrails.now() == guardrails.FULL],
            "limits": self.limits(),
        }

    def limits(self) -> dict | None:
        """Settings' Windows limits: their level, the guards' places that could not be closed, and the optional
        hardening."""
        if sys.platform != "win32":
            return None
        keeper = guards.keeper(self.home)
        on = keeper.view()["on"]
        hardening = netguard.state(self.desktop)
        return {"level": limit_level(on, hardening["on"]), "guards": on, "failed": keeper.open_places(), "hardening": hardening}
