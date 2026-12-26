"""Sorting a program run by its file name in a PowerShell command, and what Start-Process and Invoke-Item
start: the part of pssort.Sorter that knows Windows' programs (EXE_* in pstables)."""
from __future__ import annotations

import os
import re
from urllib.parse import urlsplit

from mibo import guards
from mibo.safety.crossing import from_web
from mibo.shell.acts import DROPPED, FOR_NOW, LOADER
from mibo.shell.paths import _base, _local_host, _matches, _wild, named_by, unpacked_over
from mibo.shell.programs import Shared, code_given, nvidia_tells, tar_options
from mibo.shell.programtables import CONTAINERS, NET_VALUES_WINDOWS, REPLS
from mibo.shell.psnodes import _args, _bound, _items, _named, _plain_args, _values
from mibo.shell.pstables import (
    EXE_INSTALL,
    EXE_NET,
    EXE_NEVER,
    EXE_OPEN,
    EXE_READ,
    EXE_REMOTE,
    EXE_REPORTS,
    EXE_STOP,
    EXE_TELLS,
    INSTALLERS,
    INTERPRETERS,
    LOADERS,
    NETSH_CONTEXTS,
    NETWORK,
    OPEN_RISKY,
    RUNNABLE,
    RUNNERS,
    SCRIPT_SWITCHES,
)

# The readers among EXE_READ that name files to read.
FILE_READERS = ("findstr", "tree", "fc", "comp", "more", "sort")
TARS = ("tar", "bsdtar")
# The plain wrappers the lean set reads through (the lead's decision on design 3.4, L2), one level deep.
WRAPPERS = ("cmd", "powershell", "pwsh")
# cmd's own commands (`help`); of them only these reads are followed, as the PowerShell cmdlet that does the same.
CMD_BUILTINS = frozenset({
    "assoc", "break", "call", "cd", "chdir", "cls", "color", "copy", "date", "del", "dir", "dpath", "echo", "endlocal",
    "erase", "exit", "for", "ftype", "goto", "if", "keys", "md", "mkdir", "mklink", "move", "path", "pause", "popd",
    "prompt", "pushd", "rd", "rem", "ren", "rename", "rmdir", "set", "setlocal", "shift", "start", "time", "title",
    "type", "ver", "verify", "vol"})
CMD_READS = {"dir": "Get-ChildItem", "type": "Get-Content", "echo": "Write-Output"}
# dir's switches that only change how the listing is shown; /s lists below, /a shows hidden items too.
DIR_SHOWS = re.compile(r"/(?:[bwdpqnxcl]|o:?-?[negsd]*|t:?[cwa]?)$", re.I)
# Double quotes, which a child process splits otherwise than PowerShell reads them (PowerShell takes the typographic
# ones as quotes too); and what cmd reads as its own syntax or a variable, and the single quotes a cmd word is given
# to PowerShell in: a wrapped command holding any is not followed.
WRAPPED_NOT = re.compile('["“-„]')
CMD_NOT = re.compile("[&|<>^%!()'‘-‛]")


def wrapped(base: str, args: list[str], cwd: str) -> str:
    """The PowerShell command a plain `cmd /c` or `powershell -Command` runs, or "" when the reader cannot follow
    it: cmd's syntax, quotes, an encoded or script-block command, a cmd command other than dir, type and echo, or a
    program, script or shortcut of that name in the folder, which cmd may find first by PATHEXT (RUNNABLE)."""
    words = [a.lower() for a in args]
    if any(WRAPPED_NOT.search(a) or (a.endswith("\\") and re.search(r"\s", a)) for a in args):
        return ""
    if base == "cmd":
        at = next((n for n, w in enumerate(words) if w == "/c"), None)
        if at is None or at + 1 >= len(args) or any(w not in ("/d", "/q") for w in words[:at]) or any(
                CMD_NOT.search(a) for a in args[at + 1:]):
            return ""
        first, rest = words[at + 1], args[at + 2:]
        if first in CMD_READS:
            return _cmd_read(first, rest)
        stem, ext = os.path.splitext(first)
        if first in CMD_BUILTINS or ext not in ("", ".exe") or not re.fullmatch(r"[\w.\-:\\/]+", first) or any(
                os.path.isfile(os.path.join(cwd, stem + e)) for e in RUNNABLE):
            return ""
        return " ".join([stem + ".exe", *map(_quoted, rest)])
    at = next((n for n, w in enumerate(words) if w in ("-command", "-c")), None)
    if at is None or at + 1 >= len(args) or args[at + 1] in ("-", "{") or args[at + 1].startswith("{") or any(
            w not in ("-noprofile", "-nop", "-noninteractive", "-nologo") for w in words[:at]):
        return ""
    # PowerShell joins what follows -Command into the one command it runs.
    return " ".join(args[at + 1:])


def _cmd_read(first: str, rest: list[str]) -> str:
    """dir, type or echo of cmd as the cmdlet that reads the same, or "" for a switch it does not show."""
    if first == "echo":
        return f"Write-Output {_quoted(' '.join(rest))}"
    named = [a for a in rest if not a.startswith("/")]
    switches = [a.lower() for a in rest if a.startswith("/")]
    if first == "type" and (switches or not named):
        return ""
    extra = []
    for switch in switches:
        if switch == "/s":
            extra.append("-Recurse")
        elif switch.startswith("/a"):
            extra.append("-Force")
        elif not DIR_SHOWS.match(switch):
            return ""
    return " ".join([CMD_READS[first], *([",".join(map(_quoted, named))] if named else []), *dict.fromkeys(extra)])


def _quoted(text: str) -> str:
    """`text` as one single-quoted PowerShell word (CMD_NOT leaves no quote in it)."""
    return f"'{text}'"


def _only_tells(base: str, words: list[str]) -> bool:
    """Whether a system program's words are a whole form that only shows how things are, on this computer and with no saved
    password: what it is told to do stands in its place (EXE_TELLS), and nothing after it reaches further."""
    if base not in EXE_TELLS or not words or any(re.match(r"[-/](?:s|r|u|p|a|c|f)$", word) or word.startswith((
            "key", "\\\\", "file", "wlanreport")) for word in words[1:]):
        return False
    if base == "netsh":
        at = next((n for n, word in enumerate(words) if word not in NETSH_CONTEXTS), len(words))
        return words[at:at + 1] == ["show"]
    return bool(EXE_TELLS[base].fullmatch(words[0]))


def _findstr(args: list[str]) -> tuple[list[str], bool, bool]:
    """(the files findstr reads, whether it goes down into folders, whether a file tells it which it reads). Its switches
    begin with / or -, may stand together (/sic:words), and the last of them may take a value: the words themselves (/C:),
    a file of words (/G:), a file of names (/F:) or the folders it looks in (/D:)."""
    files, folders, down, worded, unnamed = [], [""], False, False, False
    given = [a for a in args if a[:1] not in ("/", "-")]
    for letters, colon, value in (a[1:].partition(":") for a in args if a[:1] in ("/", "-")):
        letters = letters.lower()
        down = down or "s" in letters
        last = letters[-1:] if colon else ""
        worded = worded or last in ("c", "g")
        unnamed = unnamed or last == "f"
        files += [value] if last in ("f", "g") else []
        folders = value.split(";") if last == "d" else folders
    return [*files, *(os.path.join(folder, name) for folder in folders for name in given[0 if worded else 1:])], down, unnamed


class Programs(Shared):
    """Mixed into pssort.Sorter, whose add(), loopback() and paths these use."""
    # A sorter of the command a wrapper runs follows no wrapper in it.
    inner = False
    net_values = NET_VALUES_WINDOWS

    @property
    def folder(self) -> str:
        return self.paths.cwd

    def at(self, raw: str) -> str | None:
        kind, place = self.paths.place(raw)
        return place if kind == "file" else None

    def reach(self, host: str, sends: bool, why: str, **more) -> None:
        if host and host != "?" and _local_host(host):
            self.loopback(host)
        else:
            self.add("network", "net", why, host=host or "?", sends=sends, **more)

    def sent(self, low: str, raw: str) -> None:
        place = self.at(raw) if raw else None
        self.add("read", "read", f"{low} reads {place or 'a file whose name is computed'} to send", paths=[place] if place else [],
                 unresolved=place is None)

    def may_save(self, low: str, places: list[str]) -> bool:
        # What may never be written is held by read.judge, by the places the act names.
        return True

    def script(self, given: str | None, name: str) -> bool:
        """The file of code a runner is given: never one from the web, else run with what it holds read."""
        place = self.paths.place(given or "")[1]
        if from_web(place):
            self.add("hidden", "downloaded", f"runs {place}, which came from the web", paths=[place])
        else:
            self.add("program", "script", f"runs {name}", name=name, paths=[place])
        return True

    def unwrapped(self, base: str, args: list[str]) -> bool:
        """A plain wrapper's command read and sorted as if it were typed (`wrapped`), in the lean set; the full set
        keeps it hidden (shell/older.py). False when it is not one the reader follows, for `sort_program` to sort."""
        from mibo.shell.read import PARSER  # noqa: PLC0415 cycle
        command = "" if self.inner else wrapped(base, args, self.paths.cwd)
        if not command or guards.older("shell").wrapper():
            return False
        parsed = PARSER.read(command, self.paths.cwd)
        if parsed is None or parsed.get("fatal") or _items(parsed.get("errors")):
            return False
        sorter = type(self)(parsed, self.paths.cwd)
        sorter.inner = True
        sorter.sort()
        self.acts += sorter.acts
        return True

    def program(self, node: dict, name: str, path: str, ctype: str) -> None:
        """A program or script run by its file name (`path` when PowerShell found it); every act read from it
        names it."""
        before = len(self.acts)
        self.sort_program(node, name, path, ctype)
        given = self.given(node)
        for act in self.acts[before:]:
            act.program = act.program or path or name
            act.given = act.given or (given if act.kind != "read" else [])

    def given(self, node: dict, words: list[str] | None = None) -> list[str]:
        """The places a program is given (paths.named_by) by its arguments, or `words`; none while the command works in the
        registry."""
        words = [word for el in _values(node) for word in self.paths.strings(el) or []] if words is None else words

        def place(raw: str) -> str:
            kind, there = self.paths.place(raw)
            return there if kind == "file" else ""
        return [] if self.paths.where else named_by(words, self.paths.cwd, place)

    def sort_program(self, node: dict, name: str, path: str, ctype: str) -> None:
        base = os.path.splitext(os.path.basename(path or name))[0].lower()
        args = _plain_args(node, self.paths)
        ext = os.path.splitext(path or name)[1].lower()
        words = [a.lower() for a in (args or [])]
        # The name as written: a bare one PowerShell found on PATH.
        typed, said = str((node.get("first") or {}).get("v") or name), f"{base} {' '.join(args or [])}"[:160]
        if args is not None and self.started_runner(base, args, said, node):
            return
        if base in WRAPPERS and args is not None and self.unwrapped(base, args):
            return
        if args is not None and _only_tells(base, words):
            self.add("read", "info", f"runs {base} {' '.join(args)[:80]}, which only tells")
        elif args is not None and base in EXE_REPORTS and words[:1] and words[0].lstrip("/-") in EXE_REPORTS[base]:
            self.report(base, args, words)
        elif base in ("scp", "sftp") and args is not None and self.copies(base, args):
            pass
        elif base in LOADERS:
            self.add("hidden", LOADER, f"runs {base}, which runs what other files hold")
        elif base in EXE_NEVER:
            # What takes something away or is over once done is told by its words, as a program of bash's is (acts.stays).
            whole = f"runs {base} {' '.join(args or [])}"[:160]
            self.add(EXE_NEVER[base], EXE_NEVER[base], whole if FOR_NOW.search(whole) or DROPPED.search(whole) else f"runs {base}")
        elif (ctype == "ExternalScript" or ext in RUNNABLE[2:]) and not (path and not re.search(r"[\\/.]", typed)):
            # A script named by its path; one found on PATH by a bare name is an installed tool's (npm.ps1), sorted
            # below by its name.
            self.add("program", "script", f"runs the script {path or name}", name=path or name, paths=[path] if path else [])
        elif ext in INSTALLERS:
            self.add("install", "install", f"runs the installer {path or name}", name=path or name)
        elif base in INTERPRETERS:
            self.add("hidden", "hidden", f"runs {base} with arguments computed as it runs")
        elif base in EXE_INSTALL:
            self.manager(base, ["?"] if args is None else args)
        elif base in EXE_STOP:
            self.add("program", "stop", f"ends a running program ({' '.join(args or [])[:60]})", name=said[:120])
        elif base == "git" and args is not None:
            self.git(args, path or name, paths=[path] if path else [])
        elif base in CONTAINERS:
            self.container(base, [None] if args is None else args)
        elif base in ("curl", "wget"):
            self.fetch(base, [None] if args is None else args)
        elif base in EXE_NET:
            self.calls_out(base, [None] if args is None else args)
        elif base in EXE_READ:
            self.exe_read(base, args, words)
        elif base in EXE_OPEN:
            self.exe_open(base, args)
        else:
            self.add("program", "program", f"runs the program {path or name}", name=f"{path or name} {' '.join(args or [])}"[:160],
                     paths=[path] if path else [], args=args)
        if base in TARS:
            self.unpacks(_args(node, self.paths))

    def unpacks(self, words: list[str | None]) -> None:
        """What tar is told to unpack, and where, beside its run."""
        mode, archive, dest, _, strip = tar_options(words) or ("", "", "", [], 0)
        if "x" not in mode:
            return
        source, target = self.at(archive) if archive else None, self.folder if dest == "" else self.at(dest) if dest else None
        if source and target:
            self.add("overwrite" if unpacked_over(source, target, strip) else "change", "unzip", f"unpacks {source} to {target}",
                     paths=[source], dest=target, strip=strip)
        else:
            self.leads = [target] if target else None
            self.add("unknown", "unzip", f"unpacks an archive into {target or 'a folder known only as it runs'}", dest=target or "",
                     unresolved=True, write=True)

    def report(self, base: str, args: list[str], words: list[str]) -> None:
        """A system program that writes what it tells to a file: the one it is given, or its own name in the folder."""
        given = next((args[n + 1] for n, word in enumerate(words[:-1]) if word.lstrip("/-") == "output"), "")
        place = self.at(given or EXE_REPORTS[base][words[0].lstrip("/-")])
        self.add("overwrite" if place and os.path.isfile(place) else "change", "write", f"writes a report of {base} to {place}",
                 paths=[place] if place else [], write=True, unresolved=place is None)

    def handed(self, low: str, name: str, node: dict) -> bool:
        """An interpreter given no code that a pipeline hands something to: text written out is its code, a file's content that
        file, and anything else is code nobody can read first. False when nothing is handed to it."""
        if not node.get("index"):
            return False
        head, alone = self.head(node), node.get("index") == 1
        source, _, program = _named(head)
        text = self.paths.strings(self.said.get(node.get("pipe"))) if alone and not head else None
        files = self.paths.strings(_bound(head, "Path") or _bound(head, "LiteralPath")) if alone and source == "get-content" else None
        if text is not None:
            self.inline(low, "\n".join(text), name)
        elif files:
            for file in files:
                self.script(file, name)
        elif source in NETWORK or os.path.splitext(os.path.basename(program))[0].lower() in ("curl", "wget"):
            self.add("hidden", "download_run", f"runs what the network hands to {low}")
        else:
            self.add("hidden", "hidden", f"runs code given to {low} on its input, which cannot be read first")
        return True

    def started_runner(self, base: str, args: list[str], name: str, node: dict | None = None) -> bool:
        """An interpreter or a runner of a project's code (pstables.RUNNERS): a code run (acts.CODE) under a change's limits, its
        file read with it (code.scripts), and never one from the web. False when its arguments make it none, for the rest of
        `sort_program` to sort."""
        if base in INTERPRETERS:
            low = "python" if base.startswith("py") else base
            given = code_given(low, args)
            for code in given.code.values():
                self.inline(low, code, name)
            for file in given.files if given.code else ():
                self.script(file, name)
            waits = not (given.files or given.does or given.module) or given.module.split(".")[0] in REPLS
            if not given.code and not (waits and self.handed(low, name, node or {})):
                self.interprets(low, given, name)
            return True
        kind, words = RUNNERS.get(base), [a.lower() for a in args]
        if kind == "script":
            # cscript and wscript: their own switches start with //.
            plain = [a for a in args if not a.startswith("//")]
        elif kind == "file":
            at = next((n for n, w in enumerate(words) if w in ("-file", "-f")), None)
            switches = words[:at] if at is not None else words
            # The execution policy a script runs under is its own process's: the script is read whatever it says.
            policy = {n + 1 for n, w in enumerate(switches) if w in ("-executionpolicy", "-ep", "-exec")}
            if at is None or at + 1 >= len(args) or any(
                    w not in (*SCRIPT_SWITCHES, "-executionpolicy", "-ep", "-exec") and n not in policy
                    for n, w in enumerate(switches)):
                return False
            plain = args[at + 1:]
        elif kind == "bat":
            at = next((n for n, w in enumerate(words) if w == "/c"), None)
            if at is None or at + 1 >= len(args) or any(w not in ("/d", "/q") for w in words[:at]) or \
                    os.path.splitext(args[at + 1])[1].lower() not in (".bat", ".cmd"):
                return False
            plain = args[at + 1:]
        else:
            return base not in EXE_INSTALL and self.runner(base, args, name)
        return bool(plain and plain[0]) and self.script(plain[0], name)

    def exe_read(self, base: str, args: list[str] | None, words: list[str]) -> None:
        """A program that reads (EXE_READ), unless its words make it change the system, reach another computer
        or write a file."""
        if args is None:
            self.add("unknown", "unknown", f"runs {base} with computed arguments")
        elif base == "ipconfig" and any(a not in ("/all", "/?", "-all") for a in words):
            self.add("system", "system", "changes the network setup with ipconfig")
        elif base == "wmic" and any(a.startswith("/format") for a in words):
            self.add("hidden", "hidden", "runs wmic with a style sheet, which can run code")
        elif base == "wmic" and any(a.startswith("/node") for a in words):
            self.add("system", "remote", "runs wmic against another computer")
        elif base == "wmic" and (any(a in ("call", "create", "delete", "set", "process") for a in words)
                                 or any(a.startswith("/") for a in words)):
            self.add("system", "system", "changes the system through wmic")
        elif base == "fsutil" and words[:2] not in (["volume", "diskfree"], ["fsinfo", "drives"]):
            self.add("system", "system", "runs fsutil, a disk tool")
        elif base in EXE_REMOTE and any(a in ("/s", "-s") or a.startswith(("/server", "-server")) for a in words):
            self.add("network", "net", f"runs {base} against another computer", host=base, sends=True,
                     name=f"{base} {' '.join(args)}"[:120])
        elif base == "nvidia-smi" and not nvidia_tells(args):
            self.add("system", "system", "changes the graphics card's settings with nvidia-smi")
        elif (base == "sort" and any(a.startswith(("/o", "/output")) for a in words)) or (
                base == "gpresult" and any(a.startswith(("/h", "/x")) for a in words)):
            self.add("unknown", "write", f"runs {base}, which writes a file", name=f"{base} {' '.join(args)}"[:120])
        else:
            files, down, unnamed = _findstr(args) if base == "findstr" else (
                [a for a in args if a and not a.startswith(("/", "-")) and base in FILE_READERS], base == "tree", False)
            what = {"findstr": "search", "tree": "list", "fsutil": "disk"}.get(base, "read" if files else "info")
            if base == "where" and "/r" in words[:-1]:
                files, what, down = [args[words.index("/r") + 1]], "list", True
            places = [self.paths.to_program(a)[1] for a in files or (["."] if base == "tree" else [])]
            self.add("read", what, f"runs {base}", paths=[_base(p)[0] for p in places], globs=places,
                     wild=any(_base(p)[1] for p in places), recurse=down, unresolved=unnamed)

    def exe_open(self, base: str, args: list[str] | None) -> None:
        """notepad, explorer and the like: a program that shows what it is given, unless that runs something."""
        if args is None:
            self.add("unknown", "unknown", f"opens {base} with computed arguments")
            return
        targets = [a for a in args if a and not a.startswith(("/", "-"))]
        for target in targets:
            if self.opened(target, base):
                return
        files = [self.paths.place(a)[1] for a in targets]
        self.add("read", "open", f"opens {base}", name=base, paths=files)

    def opened(self, target: str, base: str) -> bool:
        """A program given an address or a file it would run (explorer x.bat, explorer https://...): sorted as
        that, True; a plain file to show, False."""
        if self.address(target, f"{base} opens"):
            return True
        if os.path.splitext(target)[1].lower() in OPEN_RISKY:
            place = self.paths.place(target)[1]
            self.add("program", "program", f"{base} runs {target}", name=target[:160], paths=[place])
            return True
        return False

    def address(self, target: str, opens: str) -> bool:
        """An address opened (https://... in the browser, any other scheme in its own program): sorted, True;
        not an address, False."""
        scheme = re.match(r"^([a-z][a-z0-9+.-]+):", target, re.IGNORECASE)
        if not scheme:
            return False
        if scheme.group(1).lower() in ("http", "https"):
            host = (urlsplit(target).hostname or "").lower()
            if _local_host(host):
                self.loopback(host, "opens")
            else:
                self.add("network", "browse", f"opens {target[:120]} in the browser", host=host or target[:40],
                         sends=True)
        else:
            self.add("program", "program", f"{opens} {target[:120]}", name=target[:160])
        return True

    def start(self, node: dict, name: str) -> None:
        """Start-Process and Invoke-Item: each target opened in its own program, run, or installed."""
        if name == "start-process":
            verbs = self.paths.strings(_bound(node, "Verb")) if _bound(node, "Verb") is not None else []
            verb = " ".join(verbs or []).lower()
            if verbs is None or "runas" in verb or _bound(node, "Credential") is not None:
                self.add("elevate", "elevate", "starts a program as administrator or as another user")
                return
            targets = self.paths.strings(_bound(node, "FilePath"))
            if targets is None:
                self.add("hidden", "hidden", "starts a program whose name is computed")
                return
            arguments = self.paths.strings(_bound(node, "ArgumentList")) if _bound(node, "ArgumentList") is not None else []
        else:
            targets = None if not any(_bound(node, p) is not None for p in ("Path", "LiteralPath")) else \
                self.paths.strings(_bound(node, "Path") or _bound(node, "LiteralPath"))
            arguments = []
        if targets is None or arguments is None:
            self.add("unknown", "program", "starts something whose name is computed")
            return
        for target in targets:
            if self.address(target, "opens"):
                continue
            place = self.paths.pattern(target, _bound(node, "LiteralPath") is not None)[1] if name == "invoke-item" else ""
            # Invoke-Item opens all a pattern matches.
            for one in (_matches(place) if _wild(place) else ()) or [target]:
                self.started(one, arguments, _bound(node, "WorkingDirectory"))

    def started(self, target: str, arguments: list[str], inside: dict | None = None) -> None:
        """One file Start-Process or Invoke-Item starts; what its arguments name stands `inside`, the -WorkingDirectory."""
        before, here, adrift = len(self.acts), self.paths.cwd, self.paths.adrift
        if inside is not None:
            # PowerShell looks for a path to start from its own folder first.
            named, folder = self.paths.place(target)[1], self.paths.strings(inside)
            target = named if re.search(r"[\\/]", target) and os.path.exists(named) else target
            if folder:
                self.paths.cwd = self.paths.place(folder[0])[1]
            else:
                self.add("unknown", "unknown", "starts a program in a folder whose name is computed")
                self.paths.adrift = True
        self.sort_started(target, arguments)
        for act in self.acts[before:]:
            act.given = self.given({}, [word for given in arguments for word in (given, *given.split())]) if (
                act.kind != "read") else []
        self.paths.cwd, self.paths.adrift = here, adrift

    def sort_started(self, target: str, arguments: list[str]) -> None:
        base = os.path.splitext(os.path.basename(target))[0].lower()
        ext = os.path.splitext(target)[1].lower()
        place = self.paths.place(target)[1]
        exists = os.path.exists(place)
        if ext in ("", ".exe", ".cmd", ".bat", ".ps1") and self.started_runner(base, arguments, f"{base} {' '.join(arguments)}"[:160]):
            return
        if base in LOADERS:
            self.add("hidden", LOADER, f"starts {base}, which runs what other files hold")
        elif base in EXE_NEVER:
            self.add(EXE_NEVER[base], EXE_NEVER[base], f"starts {base}")
        elif ext in ("", ".exe", ".cmd") and base in EXE_INSTALL:
            self.manager(base, [word for given in arguments for word in given.split()])
        elif ext in ("", ".exe") and base == "git":
            self.git([word for given in arguments for word in given.split()])
        elif ext in INSTALLERS:
            self.add("install", "install", f"starts the installer {target}", name=target, paths=[place] if exists else [])
        elif (ext in OPEN_RISKY or (not exists and not ext)) and base in EXE_OPEN and not arguments:
            self.add("read", "open", f"opens {base}", name=base)
        elif ext in OPEN_RISKY or (not exists and not ext):
            self.add("program", "program", f"starts {target} {' '.join(arguments)}".strip()[:160],
                     name=f"{target} {' '.join(arguments)}".strip()[:160], paths=[place] if exists else [])
        else:
            self.add("read", "open", f"opens {place} in its own program", paths=[place], name=os.path.basename(place))
        if base in TARS and ext in ("", ".exe"):
            self.unpacks([word for given in arguments for word in given.split()])
