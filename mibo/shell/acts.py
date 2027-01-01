"""What a command would do, as the readers (read.py for PowerShell, bashfree.py and bashread.py for bash) and the file tools
(files.py) sort it: one `Act` per effect, gathered in a `Reading` that `read.judge` holds against the grants."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from mibo import guards
from mibo.shell.programtables import GIT_BRINGS, PROJECTS, git_command

# Kinds of act, mildest first. The never kinds are refused whatever was granted when they are what is never done
# (`never`); the rest of them is asked every time as a costly system step (read.judge).
NEVER_KINDS = ("elevate", "system", "secrets", "hidden", "shutdown")
# What is never done, the one list every refusal of a command is for: reading a secret place (this app's own files,
# keys, sign-ins, other programs' data, a registry key not listed as readable), running or opening what came from the
# web, running as administrator, a command built to hide what it does (encoded, computed, downloaded and run), and
# changing security settings (firewall, antivirus, policies, permissions on files, remote management, sign-in
# secrets).
SECURITY = re.compile(r"firewall|defender|mppreference|mpcmdrun|executionpolicy|\buac\b|i?cacls|xcacls|takeown|auditpol|"
                      r"secedit|gpupdate|gpedit|polic|bcdedit|netsh|winrm|winrs|remote|another computer|ntdsutil|"
                      r"nltest|ksetup|wevtutil|security|\blsa\b|credential|winlogon|this computer's own services|"
                      r"\b(?:ip6?tables|nft|ufw|pfctl|socketfilterfw|spctl|csrutil|fdesetup|setenforce|semanage|apparmor_parser|aa-complain)\b",
                      re.I)
# "command": the mark of any command off Windows that is not one of bashfree.py's, which the reviewer reads.
ASK_KINDS = ("delete", "overwrite", "outside", "move_out", "network", "install", "program", "unknown", "command")
# Code run: given as text, a file of code an interpreter or a runner is given (pstables.RUNNERS), an environment
# variable that makes a program run code (pstables.CODE_ENV); with what its text shows (code.py) or the turn around
# it (shell/panel.py). It runs under a change's limits (`tier`), online only for its "code" network act, which is
# asked every time.
CODE = ("inline", "written", "script", "env")
CODE_SIGNS = ("pieces", "read_outside", "runs_later", "code_delete")
# Changes to this computer that are over once done, take away what starts by itself or are a setting put back as it was:
# nothing they add starts later, as a new task, service or registry key does [own choice, by what a reader says of the program].
FOR_NOW = re.compile(
    r"^runs (?:powercfg|pmset|w32tm|nvidia-smi|loginctl (?:lock|unlock)-session|schtasks\b.*?\s/(?:delete|end|change\b.*?\s/disable)\b|crontab -r\b|"
    r"diskutil (?:eject|unmount\w*)|hdiutil detach|umount|nmcli radio|"
    r"defaults write (?!com\.apple\.(?:loginitems|loginwindow|LaunchServices))|"
    r"Out-Printer|(?:Start|Stop|Restart)-Service|(?:Stop|Disable|Unregister)-ScheduledTask|Repair-Volume|"
    r"Remove-ItemProperty, which takes away what starts|"
    r"systemctl (?:start|stop|restart|reload|try-restart|disable|mask|reset-failed)\b|launchctl (?:unload|bootout|disable|kill|stop|remove)\b|"
    r"gsettings (?:set|reset) (?!.*(?:command|keybinding|exec|autostart)))", re.I)
# Refused for more than how it is written: it goes on on its own, where the app can neither see nor stop it (a command
# still running at its time limit is a job the app keeps, jobs.py), or runs whatever another file holds.
BACKGROUND, LOADER = "background", "loader"
# Code nobody can read before it runs: what a command fetches or decodes and runs, and a file from the web it runs.
UNREAD_RUNS = ("download_run", "downloaded")
# A way of running code that no reader follows, though nothing in it is hidden: compiled code, a program's own objects.
UNREADABLE = "unreadable"
# What nothing here restores: the Recycle Bin emptied, the data of a container's volumes, a user of this computer or a snapshot
# of its disk deleted.
FOR_GOOD = ("empty_bin", "drops")
DROPPED = re.compile(r"^runs (?:Remove-Local(?:User|Group)\b|tmutil delete\w*|net1? (?:user|localgroup)\b.*\s/delete\b|userdel\b|groupdel\b|"
                     r"dscl\b.*\s-delete\b|sysadminctl\b.*-deleteuser\b|vssadmin delete\b)", re.I)
# Writes the reviewer judges as it judges a program run (read._new_runnable): a file that runs when opened, new or one of
# code changed, a project's tool file. They run nothing now, so they never lift a command's limits (`tier`).
RUNS_WHEN_STARTED = ("new_runnable", "project_file")
# A longer command is not read: it comes back with an error.
COMMAND_MAX = 4000


def never(act: Act) -> bool:
    """Whether a never kind of act is one of what is never done (SECURITY's list), not a system change to ask. Code
    that runs what it downloads or decodes, or a file that came from the web, is asked on its own in the lean set
    (read.judge, shell/older.py)."""
    if act.kind == "hidden" and act.what in UNREAD_RUNS:
        return bool(guards.older("shell").unread_run())
    if act.kind in ("secrets", "elevate", "hidden") or (act.kind, act.what) == ("system", "device"):
        # A raw device path (\?\, \.\) reaches past every check of a place: hidden.
        return True
    if act.kind == "system" and act.what == "registry":
        return act.why.startswith("reads") or bool(SECURITY.search(act.why))
    return act.kind == "system" and bool(SECURITY.search(f"{act.why} {act.name}"))


# git's and robocopy's own ways to take away what stands in a folder, past the Recycle Bin.
GIT_LOSES = re.compile(r"clean\b(?!.*(?:\s-\w*n|\s--dry-run))|reset\b.*--hard|"
                       # Out of the next commit alone, a file keeps what it holds.
                       r"restore\b(?!(?=.*\s(?:-S|--staged)\b)(?!.*\s(?:-W|--worktree)\b))|rm\b(?!.*\s--cached\b)|"
                       r"(?:checkout|switch)\b.*(?:\s-f\b|\s--force|--discard-changes|\s--(?:\s|$)|\s\.(?:\s|$))|stash\s+(?:drop|clear)|branch\b.*\s-D\b")
COPY_LOSES = re.compile(r"\s/(?:mir|purge|mov|move)\b", re.I)


def loses(act: Act) -> bool:
    """A program that deletes or overwrites what stands in the folder it works in, which only a copy made first gives back."""
    name, args = _runs(act), act.args or []
    return act.kind == "program" and ((name == "git" and bool(GIT_LOSES.match(" ".join(git_command(args)[1])))) or (
        name == "robocopy" and bool(COPY_LOSES.search(f" {' '.join(args)}"))))


def _runs(act: Act) -> str:
    return re.split(r"[\\/]", act.program or act.name.split(" ")[0])[-1].lower().removesuffix(".exe")


def fills(act: Act) -> bool:
    """git's work over the network, or a package manager's, that changes the files of the folder it is done in."""
    words = act.name.split()[1:]
    if act.kind == "network":
        return _runs(act) == "git" and bool(set(git_command(words)[1][:1]) & GIT_BRINGS)
    return act.kind == "install" and act.name.split(" ")[0].lower() in PROJECTS and not {"-g", "--global", "tool"} & set(words)


def stays(act: Act) -> bool:
    """Whether a system change that is asked about (not `never`) may start something later by itself."""
    return act.kind != "shutdown" and not FOR_NOW.search(act.why)


@dataclass
class Act:
    """One thing a command would do."""
    kind: str
    what: str
    why: str
    paths: list[str] = field(default_factory=list)
    dest: str = ""
    name: str = ""
    write: bool = False
    recurse: bool = False
    wild: bool = False
    unresolved: bool = False
    # The folders the unresolved place surely stays in (paths.Paths.within); none when it may be anywhere.
    within: list[str] = field(default_factory=list)
    sends: bool = False
    host: str = ""
    raw: list[str] = field(default_factory=list)
    globs: list[str] = field(default_factory=list)
    dest_unresolved: bool = False
    # The places a listing before named, with `raw`, which stand for its items in the plain words.
    listed: list[str] = field(default_factory=list)
    # A delete that takes some of what it names (a listing something narrows, -Include, -Exclude, -Filter): which
    # ones is known only as it runs, yet all it could take is known, and it is listed by that.
    bounded: bool = False
    # A delete of the items a listing handed down, known when the command was read: the places it listed. Its
    # paths are those items, taken as written, not as patterns.
    listing: list[str] | None = None
    # A program run by its own file (paths[0]): its arguments as written, for the person's always-allow rules.
    args: list[str] | None = None
    # Python given as text (python -c): the code whole, whose places a step in the scratch folder is judged by
    # (code.places).
    code: str = ""
    # The program whose run this act is read from, whatever its kind (git push is the network's): its file when
    # found, else its name as written, for the person's Never allow and Ask every time rows.
    program: str = ""
    # The folder a script is run from, where its relative places start; "" when that is known only as it runs.
    cwd: str = ""
    # The folders left out at the start of each name in an archive it unpacks; None when it lands under other names.
    strip: int | None = 0
    # Where a program was started and the places its arguments name, for one whose steps are not read (paths.named_by).
    given: list[str] = field(default_factory=list)
    # Made by a file tool (files.acts), not read from a command: the library's copies are read by these alone.
    tool: bool = False


@dataclass
class Reading:
    """One command read before it runs: what it would do, or why it could not be read."""
    command: str
    cwd: str
    acts: list[Act]
    errors: list[str]
    # The command rebuilt word by word (bashfree.py), the one kind that runs with no question off Windows.
    script: str = ""

    @property
    def unready(self) -> bool:
        """PowerShell gave no answer in time to read it: nothing is known of what it does."""
        return any(a.what == "unready" for a in self.acts)


def tier(acts: list[Act]) -> str:
    """Which of Windows' own limits a command runs under (confine.py), from what it was read to do: "install" when it
    installs, "program" when it runs or opens a program, "read" when it does nothing but read, else "change". Code
    run (python -c, a script, a project's tests: `CODE`) is never a program's run, whatever else the command runs
    with it."""
    if any(a.kind == "install" for a in acts):
        return "install"
    if any(a.what in CODE for a in acts):
        return "change"
    if any((a.kind == "program" and a.what not in RUNS_WHEN_STARTED) or a.what == "open" for a in acts):
        return "program"
    return "read" if all(a.kind == "read" and not a.write for a in acts) else "change"


def download_run(acts: list[Act]) -> list[Act]:
    """The never act of a command that both saves from the network and runs a program, or none."""
    if any(a.kind == "network" and a.paths for a in acts) and any(a.kind in ("program", "install") for a in acts):
        return [Act("hidden", "download_run", "downloads something and runs it in the same command")]
    return []
