"""Which steps go behind the wall on Windows (winwall.py), told before they start, since one the wall stops has run half.

    fits(acts, cwd, folder, grants, home) -> bool
    longer(limit_s, files) -> float
    used(conversation, folder); forget(conversation)

`fits`: whether nothing a step was read to do needs what the wall does not give: `cwd` is where it runs, `folder` what it may
change. The programs it names are told by their own files, git by its own settings. False where it cannot be told: such a
step keeps the way it has without a wall, and so does one the wall stopped all the same, called again.

`longer`: the time a step gets behind the wall. `used` keeps note of the folder a chat's step was held to, and `forget` lets
go of what Windows keeps for the folders of a chat that is gone, if no other chat works there."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import threading
from collections.abc import Sequence
from pathlib import Path

from mibo.shell import checkpoint, guards, run, winwall
from mibo.shell.acts import CODE, RUNS_WHEN_STARTED, Act
from mibo.shell.grants import Grants, norm, under
from mibo.shell.pstables import RUNNERS

# Programs that start others by what Windows does not give there, each its own interpreter's.
HOSTS = ("bash", "sh", "cscript", "wscript")
# What a program built on Cygwin or MSYS loads from its own folder, which fails there with it.
CYGWIN = ("msys-2.0.dll", "cygwin1.dll")
# learn.microsoft.com/windows/win32/debug/pe-format: where the header is, where Subsystem is in it, a console program's.
PE_AT, SUBSYSTEM_AT, CONSOLE = 0x3C, 24 + 68, 3
# Files the command itself is read from (code.scripts), run by Windows' own programs or by the program they are named by.
SCRIPTS = (".bat", ".cmd", ".ps1")
# A step with this many files below its folder gets as much more time as work on many files was measured to take at most
# (winwall.py) [own choice: 200].
MANY, SLOWER = 200, 3.5
# The chats whose folders are noted; the oldest goes for a new one [own choice, as Shell.last].
CHATS = 16


def fits(acts: Sequence[Act], cwd: str, folder: str, grants: Grants, home: Path) -> bool:
    here, path = norm(folder), run.environment()["PATH"]
    # With the guards off they asked for no sandbox, and the wall leaves the app's own places to them.
    if not guards.keeper(home).read()["on"] or not winwall.gives(folder) or not all(_starts(act, cwd, path) for act in acts):
        return False
    if grants.rows_inside(here) or any(under(norm(place), here) for place in (*grants.read_only(), *grants.closed())):
        return False
    if not winwall.reads({place for act in acts for place in (*act.paths, act.dest, *act.given)}):
        return False
    gits = [act for act in acts if act.args and _stem(act.program) == "git"]
    return not any(_git_starts_others(_file(act.program, cwd, path), act.args, folder) for act in gits)


def longer(limit_s: float, files: Sequence[str]) -> float:
    return limit_s * SLOWER if len(files) >= MANY else limit_s


# ---------------------------------------------------------------- programs


def _stem(program: str) -> str:
    return os.path.splitext(os.path.basename(program))[0].lower()


def _file(program: str, cwd: str, path: str) -> str:
    if os.path.dirname(program):
        # shutil.which knows a file by the endings in PATHEXT alone, which PowerShell's scripts have none of.
        named = os.path.join(cwd, program)
        return named if os.path.exists(named) else ""
    return shutil.which(program, path=path) or ""


def _starts(act: Act, cwd: str, path: str) -> bool:
    """Whether what one act starts, if anything, runs behind the wall as without it."""
    if act.what in RUNS_WHEN_STARTED or act.what in ("written", "env"):
        # A file written, a variable set: what runs is an act of its own.
        return True
    if not act.program:
        # Start-Process, or a program that code names only as it runs.
        return act.kind != "program" and act.what not in ("started", "program", "invalid")
    file, stem = _file(act.program, cwd, path), _stem(act.program)
    if not file or stem in HOSTS or _packaged(file, path) or (
            RUNNERS.get(stem) in ("npm", "package") and _links_packages(stem, cwd)):
        return False
    if file.lower().endswith((".exe", ".com")):
        return _console(file) and not any(os.path.isfile(os.path.join(os.path.dirname(file), one)) for one in CYGWIN)
    return act.what in CODE and file.lower().endswith(SCRIPTS)


def _packaged(file: str, path: str) -> bool:
    """An app package's alias, or a Python environment made from one."""
    settings = os.path.join(os.path.dirname(os.path.dirname(file)), "pyvenv.cfg")
    base = ""
    if os.path.isfile(settings):
        with open(settings, encoding="utf-8", errors="replace") as opened:
            base = next((line.partition("=")[2].strip() for line in opened if line.split("=")[0].strip() == "home"), "")
    return winwall.packaged(file, path) or (bool(base) and winwall.packaged(os.path.join(base, os.path.basename(file)), path))


def _console(file: str) -> bool:
    """A program with windows would show none there, and wait for whoever closes them."""
    with open(file, "rb") as program:
        at = program.read(PE_AT + 4)[PE_AT:]
        program.seek(int.from_bytes(at, "little"))
        header = program.read(SUBSYSTEM_AT + 2)
    return header[:4] == b"PE\0\0" and header[SUBSYSTEM_AT:] == CONSOLE.to_bytes(2, "little")


def _links_packages(stem: str, cwd: str) -> bool:
    """A project whose packages are linked into place: pnpm's, or npm's and yarn's workspaces."""
    if stem.startswith("pnp"):
        return True
    for top in (Path(cwd), *Path(cwd).parents):
        project = top / "package.json"
        if (top / "pnpm-lock.yaml").exists() or (top / "pnpm-workspace.yaml").exists() or (
                project.is_file() and '"workspaces"' in project.read_text(encoding="utf-8", errors="replace")):
            return True
    return False


# ---------------------------------------------------------------- git

# Settings of git's that start a program, by the attribute that names each (gitattributes(5)).
DRIVERS = re.compile(r"\b(filter|diff|merge)=(\S+)")


def _git_starts_others(git: str, args: Sequence[str], folder: str) -> bool:
    """Whether git would start its own shell or another program for this command: a hook, a filter, an alias or a command
    that is a script, a signature, submodules, objects still to be fetched. True too where git does not tell."""
    def said(*words: str) -> str:
        # None of these looks at the files or the index, which would start what a repository's settings name.
        done = subprocess.run([git, "-C", folder, *words], capture_output=True, env=run.environment(), check=False)
        return "" if done.returncode else done.stdout.decode("utf-8", "replace")

    def there(key: str) -> bool:
        return settings.get(key, "false").lower() not in ("", "false", "no", "off", "0")

    rows = [row.partition("\n") for row in said("config", "--null", "--list").split("\0") if row]
    # A key with no value is one set to true.
    settings = {key: value if given else "true" for key, given, value in rows}
    programs = said("--exec-path").strip()
    hooks, _, own = said("rev-parse", "--git-path", "hooks", "--git-path", "info/attributes").strip().partition("\n")
    if not hooks or not programs or args[0].startswith("-") or os.path.isfile(os.path.join(programs, f"git-{args[0]}")) or (
            os.path.lexists(os.path.join(folder, ".gitmodules"))):
        return True
    hooks = os.path.join(folder, hooks)
    if os.path.isdir(hooks) and any(not name.endswith(".sample") for name in os.listdir(hooks)):
        return True
    if settings.get(f"alias.{args[0]}", "").startswith("!") or "diff.external" in settings or any(
            map(there, ("core.fsmonitor", "commit.gpgsign", "tag.gpgsign"))) or any(
            key.startswith("remote.") and key.endswith((".promisor", ".partialclonefilter")) for key in settings):
        return True
    seen = checkpoint.survey([folder])
    if seen is None:
        return True
    named = [file for file in seen.files if os.path.basename(file).lower() == ".gitattributes"]
    named += [os.path.join(folder, own), os.path.expanduser(settings.get("core.attributesfile", "~/.config/git/attributes"))]
    drivers = tuple(f"{kind}.{name}." for file in named if os.path.isfile(file)
                    for kind, name in DRIVERS.findall(Path(file).read_text(encoding="utf-8", errors="replace")))
    return any(key.startswith(drivers) for key in settings)


# ---------------------------------------------------------------- the folders held for each chat

_LOCK = threading.Lock()
_FOLDERS: dict[str, set[str]] = {}


def used(conversation: str, folder: str) -> None:
    with _LOCK:
        _FOLDERS[conversation] = _FOLDERS.pop(conversation, set()) | {folder}
        gone = next(iter(_FOLDERS)) if len(_FOLDERS) > CHATS else ""
    if gone:
        forget(gone)


def forget(conversation: str) -> None:
    with _LOCK:
        folders = _FOLDERS.pop(conversation, set()) - set().union(*_FOLDERS.values())
    for folder in folders:
        winwall.close(folder)
