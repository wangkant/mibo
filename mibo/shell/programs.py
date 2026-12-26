"""The programs both systems have, read alike by the reader of PowerShell (psprograms.py) and that of bash (bashprograms.py):
git, the package managers, the interpreters and runners of code, containers, downloads and the like, so that no rule holds on
one system alone. What only tells is a whole form it knows, never a word found somewhere in a command; anything else keeps the
reading of what it may do."""
from __future__ import annotations

import os
import posixpath
import re
from dataclasses import dataclass, field
from itertools import pairwise
from urllib.parse import urlsplit

from mibo.shell.code import python
from mibo.shell.code import words as code_acts
from mibo.shell.programtables import (
    CODE_LETTERS,
    CODE_LONG,
    CONFIG_CODE,
    CONTAINERS,
    CURL_VALUES,
    FETCH_IN,
    FETCH_LONG,
    FETCH_OUT,
    FETCH_SENDS,
    GIT_SENDS,
    JAVA_OPTIONS,
    LOAD_LONG,
    MANAGER_BUILDS,
    MANAGER_FOLDER,
    MANAGER_QUIET,
    MANAGER_SEARCHES,
    MANAGER_SENDS,
    MANAGER_SENDS_PAIRS,
    MANAGER_TELLS,
    MANAGER_TELLS_PAIRS,
    MANAGER_TELLS_SHORT,
    NET_VALUES,
    NOT_SCRIPTS,
    NOT_SCRIPTS_OF,
    NPM_LIKE,
    NPM_OPTIONS_CODE,
    NVIDIA_TELLS,
    PACKAGE_RUNS,
    REGISTRY_LISTS,
    RUN_WORDS,
    VALUE_LONG,
    WGET_VALUES,
    git_command,
)
from mibo.shell.pstables import GIT_CODE, GIT_NET, NPM_RUNS, RUNNABLE, RUNNERS, TEST_MODULES
from mibo.shell.shares import local_host

# What an interpreter is asked by these alone: its version, or its options.
TELLS = (["--version"], ["-version"], ["-v"], ["-V"], ["-VV"], ["--help"], ["-h"])


# ---------------------------------------------------------------- git

def git_code(words: list[str]) -> str:
    """A setting or an option by which a git command has a program run (pstables.GIT_CODE): its own -c, --config-env and
    --exec-path, clone's -c, the program of the other side, and `git config`; "" for none. An alias runs a program only
    when its value starts with "!"."""
    own, rest = git_command(words)
    command = rest[0].lower() if rest else ""
    pairs, given = [], [*own, *(rest[1:] if command == "clone" else [])]
    for n, word in enumerate(given):
        following = given[n + 1] if n + 1 < len(given) else ""
        if word in ("-c", "--config", "--config-env"):
            pairs.append(following.split("=", 1))
        elif word.startswith(("--config=", "--config-env=")):
            pairs.append(word.split("=", 2)[1:])
        elif word.startswith("-c") and "=" in word:
            pairs.append(word[2:].split("=", 1))
        elif word.startswith("--exec-path="):
            return "--exec-path"
    program = next((word.partition("=")[0] for word in rest[1:] if (command in GIT_NET and re.match(
        r"--(?:upload-pack|receive-pack|exec)(?:=|$)", word)) or (command in ("clone", "init") and re.match(
            r"--template(?:=|$)", word)) or (command == "clone" and word == "-u")), "")
    if program:
        return program
    if command == "config" and not any(re.match(r"--(?:unset|get|list|remove-section|rename-section)|-l$", word) for word in rest):
        named = [word for n, word in enumerate(rest[1:], 1) if not word.startswith("-") and rest[n - 1] not in (
            "-f", "--file", "--blob", "--type", "--default", "--comment")]
        pairs += [named[1:3] if named[:1] == ["set"] else named[:2] if len(named) > 1 else [""]]
    return next((key for key, *value in pairs if GIT_CODE.match(key) and (
        not key.lower().startswith("alias.") or "".join(value).lstrip("'\"").startswith("!"))), "")


# ---------------------------------------------------------------- package managers

def sent_to(tool: str, words: list[str]) -> str:
    """The registry a send names, by its address or in an image's name; the tool's own by the tool."""
    address = next((found[0] for found in (re.search(r"\w+://\S+", word) for word in words) if found), "")
    image = words[-1].partition("/")[0] if tool in CONTAINERS and "/" in words[-1] else ""
    host = (urlsplit(address or f"//{image}").hostname or "").lower() if address or re.search(r"[.:]", image) else ""
    return host if host and not local_host(host) else tool


@dataclass
class Managed:
    """What a package manager is told: "tells", "searches", "sends" to its registry (`named`: the word for it), "builds" the
    project (runs its code), "runs" a script of its package.json, runs a "package" (fetched where it is not there), "code" (a
    setting that runs a program, `named`), "keeps" a setting for its later runs (`named`) or "changes". `rest` follows the word that says it; `folder` is where it was told to
    work."""
    does: str
    named: str = ""
    rest: list[str] = field(default_factory=list)
    folder: str = ""


def manages(tool: str, words: list[str]) -> Managed:
    """One package manager's words, read from its first on: an option it does not know, before what it is to do, makes it one
    that changes something."""
    rest, folder = list(words), ""
    if rest in TELLS or rest in (["version"], ["help"]):
        return Managed("tells")
    if tool in MANAGER_TELLS_SHORT:
        return Managed("tells" if rest and MANAGER_TELLS_SHORT[tool].match(rest[0]) else "changes")
    started = next((word.partition("=")[0] for word in words if tool in NPM_LIKE and NPM_OPTIONS_CODE.match(word)), "")
    if started:
        return Managed("code", started)
    while rest and (rest[0] in MANAGER_QUIET or (rest[0].partition("=")[0] in MANAGER_FOLDER and tool != "brew") or (
            tool == "cargo" and rest[0][:1] == "+")):
        name, eq, value = rest.pop(0).partition("=")
        if name in MANAGER_FOLDER:
            folder = value if eq else rest.pop(0) if rest else ""
    verb, after = (rest[0], rest[1:]) if rest else ("", [])
    if (tool, "") in PACKAGE_RUNS or (tool, verb) in PACKAGE_RUNS:
        return Managed("package", rest=rest if (tool, "") in PACKAGE_RUNS else after, folder=folder)
    paired = (tool, verb, *after[:1]) in MANAGER_SENDS_PAIRS
    if paired or verb in MANAGER_SENDS.get(tool, ()):
        sent, more = (after[0], after[1:]) if paired else (verb, after)
        return Managed("searches") if sent in REGISTRY_LISTS and more[:1] in (["ls"], ["list"]) else Managed("sends", sent, more, folder)
    if tool in NPM_LIKE and (verb in NPM_RUNS or (
            tool != "npm" and verb and verb[0] != "-" and verb not in NOT_SCRIPTS | NOT_SCRIPTS_OF.get(tool, set()))):
        return Managed("runs", rest=after, folder=folder)
    setting = _setting(tool, verb, after)
    if setting is not None:
        return Managed("code", setting) if CONFIG_CODE.match(setting) else Managed("keeps", setting) if setting else Managed("tells")
    if verb in MANAGER_BUILDS.get(tool, ()) or (tool == "dotnet" and verb.lower().endswith(".dll")):
        return Managed("builds", rest=after)
    if verb in MANAGER_SEARCHES or (tool in NPM_LIKE and verb in ("info", "show", "v")) or (
            tool == "winget" and verb in ("upgrade", "update") and not after):
        return Managed("searches")
    if (verb, *after[:1]) in MANAGER_TELLS_PAIRS or (
            verb in MANAGER_TELLS and not (verb == "audit" and "fix" in after)):
        return Managed("tells")
    return Managed("changes", rest=after)


def _setting(tool: str, verb: str, after: list[str]) -> str | None:
    """The setting a manager is told to keep for its later runs, one that runs a program first ("?" when it names none), ""
    when it only shows them, None when its words are about no setting."""
    named = [word for word in after if not word.startswith("-")]
    if tool == "go" and verb == "env":
        if not {"-w", "-u"} & set(after):
            return ""
    elif tool in NPM_LIKE and verb == "set":
        pass
    elif verb != "config" and not (verb == "c" and tool in NPM_LIKE):
        return None
    elif tool == "brew" or not after or after[0] in ("list", "ls", "get", "debug", "show", "dir", "file") or after in (
            ["--show"], ["--list"], ["--show-sources"]):
        return ""
    elif named[:1] == ["set"]:
        named = named[1:]
    keys = [word.partition("=")[0] for n, word in enumerate(named) if not n or "=" in word] or ["?"]
    return next(filter(CONFIG_CODE.match, keys), keys[0])


# ---------------------------------------------------------------- interpreters

@dataclass
class Given:
    """What an interpreter's words give it: code written out ({its place among the words: the code, None when worked out as it
    runs}), its files of code in the order it loads them (None likewise), a module it runs by name (python -m), what else it is
    told to do ("tells", "installs", "project") and the words after all that."""
    code: dict[int, str | None] = field(default_factory=dict)
    files: list[str | None] = field(default_factory=list)
    module: str = ""
    does: str = ""
    rest: list[str | None] = field(default_factory=list)


def code_given(low: str, texts: list[str | None]) -> Given:
    """An interpreter's words read as it reads them: its options, each with the value it takes, up to its script."""
    given, n = Given(), 0
    if texts in TELLS:
        return Given(does="tells")
    if low in ("deno", "bun") and texts[:1] and texts[0] in {**RUN_WORDS, **dict.fromkeys(NOT_SCRIPTS | NOT_SCRIPTS_OF[low])}:
        does, n = RUN_WORDS.get(texts[0], "installs"), 1
        if does:
            return Given(code={1: texts[1] if len(texts) > 1 else ""}) if does == "code" else Given(does=does, rest=texts)
    while n < len(texts):
        word = texts[n]
        if word is None or word == "-" or not word.startswith("-"):
            break
        if word == "--":
            n += 1
            break
        role, value, took = _option(low, word, texts[n + 1:n + 2])
        if role == "code":
            given.code[n + took - 1] = value
        elif role == "load":
            # A library named by its name is installed; one by its path is a file of theirs.
            given.files += [None] if value is None else [part for part in value.split(os.pathsep) if _file(part)]
        elif role == "module":
            return Given(files=given.files, module=value or "", rest=texts[n + took:])
        elif role == "script":
            return Given(given.code, [*given.files, value], rest=texts[n + took:])
        n += took
    if n < len(texts) and not given.code and texts[n] != "-":
        given.files.append(texts[n])
        n += 1
    given.rest = texts[n:]
    return given


def _file(name: str) -> bool:
    return name.startswith((".", "/", "~", "\\")) or name[1:2] == ":" or name.lower().endswith((*RUNNABLE, ".mjs", ".cjs", ".ts", ".rb"))


def _option(low: str, word: str, following: list[str | None]) -> tuple[str, str | None, int]:
    """(what one option gives: "code", "load", "module", "script", "value" or "", what it is given, how many words it took)."""
    long, eq, value = word.partition("=")
    after = following[0] if following else ""
    if low in ("java", "javaw"):
        loaded = re.match(r"-(?:javaagent|agentpath):([^=]+)", word)
        role = JAVA_OPTIONS.get(long, "")
        return ("load", loaded[1], 1) if loaded else (role, after, 2) if role else ("", None, 1)
    if word.startswith("--") or long in CODE_LONG:
        role = "code" if long in CODE_LONG else "load" if long in LOAD_LONG else "value" if long in VALUE_LONG else ""
        return (role, value, 1) if eq else (role, after, 2) if role else ("", None, 1)
    letters = CODE_LETTERS.get(low, {"code": "e"})
    for at, letter in enumerate(word[1:], 1):
        role = next((role for role, those in letters.items() if letter in those), "")
        if role == "joined":
            break
        if role:
            joined = word[at + 1:]
            if role == "code" and not joined.strip(letters["code"]):
                # More of the same (node -pe): the code follows.
                joined = ""
            return role, joined or after, 1 if joined else 2
    return "", None, 1


# ---------------------------------------------------------------- containers, the graphics card

# What gives a container the computer's own rights: its processes, network, devices or a whole drive.
CONTAINER_OWN = re.compile(r"--privileged|docker\.sock|docker_engine|--(?:pid|ipc|uts|userns|net(?:work)?)[= ]host|--cap-add|--device|"
                           r"(?:-v|--volume)[= ]?(?:/|[A-Za-z]:[\\/]?|//?[A-Za-z]/?):|"
                           r"--mount\s+\S*(?:source|src)=(?:/|[A-Za-z]:[\\/]?)(?:,|\s|$)")


# What deletes a container's volumes, where its data is kept.
CONTAINER_DROPS = re.compile(r"volume\s+(?:rm|remove|prune)\b|system\s+prune\b.*--volumes|compose\b.*\bdown\b.*(?:\s-v\b|--volumes)|(?:container\s+)?rm\b.*\s-\w*v")
# The options of scp and sftp that take a value.
SSH_VALUES = {"-i", "-P", "-F", "-o", "-c", "-J", "-l", "-b", "-B", "-R", "-s", "-D", "-X"}


def nvidia_tells(words: list[str]) -> bool:
    """Whether nvidia-smi is only asked: anything else sets clocks, power or modes, or writes a file."""
    # A monitor of its own reads by these too, which else set a mode.
    more = ("-c", "-s", "-o") if words[:1] in (["dmon"], ["pmon"]) else ()
    before = ""
    for word in words[1:] if more else words:
        name = word.partition("=")[0]
        if name not in (*NVIDIA_TELLS, *more) and (name.startswith("-") or not before.startswith("-")):
            return False
        before = name
    return True


# ---------------------------------------------------------------- tar

TAR_LONGS = {"--create": "c", "--extract": "x", "--get": "x", "--list": "t", "--append": "r", "--update": "u", "--delete": "x"}
# Its options that run a program.
TAR_RUNS = ("--to-command", "--use-compress-program", "--checkpoint-action", "--info-script", "--new-volume-script", "-I",
            "--rsh-command", "--rmt-command", "-F")
# Those that unpack under other names than the archive holds, and those that let a name lead out of the folder.
TAR_RENAMES = ("--transform", "--xform", "--one-top-level")
TAR_LEADS_OUT = ("--absolute-names", "--absolute-paths", "--insecure")


def tar_options(texts: list[str | None]) -> tuple[str, str | None, str | None, list[str | None], int | None] | None:
    """(the mode letters among c x t r u, the archive, the folder -C names, the files named, the folders left out at the start of
    each name, None when it unpacks under other names) of tar's words, "" for an archive or a folder not named and None for one
    worked out as it runs, or that a name in the archive may lead out of; None when an option runs a program."""
    mode, given, sources, strip, free, n = "", {"f": "", "C": ""}, [], 0, False, 0

    def take(letter: str, value: str | None) -> None:
        # Each folder it is told is taken from the one before.
        given[letter] = value if letter != "C" else None if None in (value, given["C"]) else os.path.join(given["C"], value)
    while n < len(texts):
        word = texts[n]
        n += 1
        long, eq, value = (word or "").partition("=")
        if word and word.startswith(TAR_RUNS):
            return None
        free = free or long in TAR_LEADS_OUT
        if long in TAR_LONGS:
            mode += TAR_LONGS[long]
        elif long in ("--file", "--directory", "--strip-components", "--strip"):
            value = value if eq else texts[n] if n < len(texts) else ""
            n += not eq
            if long.startswith("--strip"):
                strip = int(value) if strip is not None and re.fullmatch(r"\d{1,3}", value or "") else None
            else:
                take("f" if long == "--file" else "C", value)
        elif word and word.startswith(TAR_RENAMES):
            strip = None
        elif word and (re.match(r"-[A-Za-z]", word) or (n == 1 and re.fullmatch(r"[A-Za-z]+", word))):
            letters = word.lstrip("-")
            for at, letter in enumerate(letters, 1):
                if letter in "IF":
                    return None
                mode += letter if letter in "cxtru" else ""
                strip, free = None if letter == "s" else strip, free or letter == "P"
                if letter == "s" and re.match(r"[^A-Za-z]", letters[at:]):
                    # How bsdtar is told to rename.
                    break
                if letter not in "fCTXb":
                    continue
                # With a dash the rest of the word is the letter's value, else the next word.
                joined = letters[at:] if word[0] == "-" else ""
                take(letter, joined or (texts[n] if n < len(texts) else ""))
                n += not joined
                if joined:
                    break
        elif word is None or not word.startswith("-"):
            sources.append(word)
    return mode, given["f"], None if free and "x" in mode else given["C"], sources, strip


# ---------------------------------------------------------------- the acts of both readers

class Shared:
    """Mixed into both sorters, whose own these use: add(); `folder`, where it works ("" when that is not known); at(), a place
    made absolute (None when it is not known); script(), a file of code run; reach(), an address reached; sent(), a file read to
    send; and may_save(), whether a download may go to these places."""
    net_values = NET_VALUES

    def inline(self, low: str, code: str | None, name: str) -> None:
        """Code written out in the command hides nothing: a code run whose code the reviewer is shown, with what its text shows
        (code.py). None: worked out as it runs, so nobody can read it."""
        if code is None:
            self.add("hidden", "hidden", f"runs {low} with code computed as it runs")
            return
        python_ = low in ("python", "ipython")
        self.add("program", "inline", f"runs {low} with this code: {code[:300]}", name=name, code=code if python_ else "")
        self.acts += python(code, self.folder) if python_ else code_acts(code, self.folder)

    def interprets(self, low: str, given: Given, name: str) -> None:
        """What an interpreter is given besides code written out: a question about itself, a package, the project's own code, a
        module or its files of code. With none of these it waits for code on its input."""
        if given.does == "tells":
            self.add("read", "info", f"asks {low} its version")
        elif given.does == "installs":
            self.manager(low, given.rest)
        elif given.does == "project":
            self.project(low, name)
        elif given.module:
            self.module(low, given.module, given.rest, name)
        for file in given.files:
            own = low == "bun" and file and not _file(file)
            # A word of bun's that names no file is a script of package.json.
            self.script("package.json" if own else file, name)
        if not (given.code or given.files or given.does or given.module):
            self.add("program", "script", f"runs {name[:80]}".strip(), name=name)

    def project(self, low: str, name: str) -> None:
        """A project's own code, run by the program that builds or tests it: every file of it may count (panel.Shell._code)."""
        self.add("program", "script", f"runs the project's own code with {low}", name=name, paths=[self.folder] if self.folder else [])

    def module(self, low: str, module: str, rest: list[str | None], name: str) -> None:
        """python -m: pip, a project's tests, a module of the folder (its file read), or one installed, judged by its name as an
        import is (code.python)."""
        if module in ("pip", "pip3"):
            self.manager("pip", rest)
            return
        if module.split(".")[0] in TEST_MODULES:
            self.project(low, name)
            return
        top = os.path.join(self.folder, *module.split("."))
        own = next((place for place in (top + ".py", os.path.join(top, "__main__.py")) if os.path.isfile(place)), "")
        if own:
            self.script(own, name)
            return
        self.add("program", "script", f"runs {name}", name=name)
        self.acts += python(f"import {module}", self.folder)

    def runner(self, low: str, texts: list[str | None], name: str) -> bool:
        """A runner of a project's own code (pstables.RUNNERS): its tests, a notebook, a Makefile. False when it is none."""
        kind, words = RUNNERS.get(low), [text or "?" for text in texts]
        if kind == "tests":
            self.project(low, name)
            return True
        if kind == "notebook":
            given = [word for word in words if word.lower().endswith((".ipynb", ".py"))]
            return bool(given) and (words[:1] in (["execute"], ["run"]) or ("nbconvert" in words and "--execute" in words)) and (
                self.script(given[0], name))
        if kind != "make":
            return False

        def value(short: str, longs: tuple[str, ...]) -> str:
            for word, after in zip(words, [*words[1:], ""]):
                if word in (short, *longs):
                    return after
                if word.startswith((short, *(f"{long}=" for long in longs))):
                    return word.partition("=")[2] or word[2:]
            return ""
        base = os.path.join(self.folder, value("-C", ("--directory",)))
        file = value("-f", ("--file", "--makefile")) or next(
            (one for one in ("GNUmakefile", "makefile", "Makefile") if os.path.isfile(os.path.join(base, one))), "")
        return bool(file) and self.script(os.path.join(base, file), name)

    def package(self, low: str, words: list[str], name: str) -> None:
        """npx, npm exec and the like: a package's program installed in the folder runs as code does; one not there is
        fetched from its registry first, an install."""
        package = next((word for word in words if not word.startswith("-")), "")
        there = os.path.join(self.folder, "node_modules", ".bin", package.split("@")[0]) if package else ""
        if there and any(os.path.isfile(there + ext) for ext in ("", ".cmd", ".ps1")):
            self.add("program", "script", f"runs the folder's {package}", name=name, paths=[self.folder])
        else:
            self.add("install", "install", f"fetches and runs {package or 'a package'} with {low}", name=name[:120])

    def manager(self, low: str, texts: list[str | None]) -> None:
        """A package manager by what it is told (`manages`)."""
        words = [text if text is not None else "?" for text in texts]
        if low == "uv" and words[:1] == ["pip"]:
            low, words = "pip", words[1:]
        low = "pip" if low == "pip3" else low
        told, said = manages(low, words), " ".join([low, *words])
        if told.does == "tells":
            self.add("read", "apps", f"lists what {low} installed")
        elif told.does == "searches":
            self.add("network", "net", f"searches the {low} catalogue online", host=low, sends=False)
        elif told.does == "sends":
            if low in NPM_LIKE and told.named == "publish":
                self.script(os.path.join(told.folder, "package.json"), f"{low} publish")
            elif low == "cargo" and told.named == "publish":
                self.project(low, said[:160])
            self.reach(sent_to(low, words), True, f"runs {said[:80]}, which sends to the {low} registry", name=said[:120])
        elif told.does == "package":
            self.package(low, told.rest, said[:160])
        elif told.does == "runs":
            self.script(os.path.join(told.folder, "package.json"), said[:160])
        elif told.does == "builds":
            file = next((word for word in told.rest if word.lower().endswith((".py", ".pyw"))), "")
            self.script(file, said[:160]) if file else self.project(low, said[:160])
        elif told.does == "code":
            self.add("unknown", "tool_code", f"sets {low}'s {told.named}, which runs a program", name=f"{low} {told.named}")
        elif told.does == "keeps":
            self.add("install", "install", f"keeps {low}'s setting {told.named} for each of its later runs, where packages come from "
                     f"among such settings: {said[:120]}", name=said[:120])
        else:
            self.add("install", "install", f"runs {said[:80]}", name=said[:120])

    def copies(self, low: str, texts: list[str | None]) -> bool:
        """scp and sftp given a place on another computer: files that go out to it, or come from it, over a sign-in with the
        computer's keys. False for what names none, or has a program of its own run."""
        words = [text or "?" for text in texts]
        if any(re.match(r"-S|-o.*(?:Command|PKCS11)", word) or word == "?" for word in words) or any(
                re.search(r"Command", after) for word, after in pairwise(words) if word == "-o"):
            return False
        named = [word for n, word in enumerate(words) if not word.startswith("-") and (not n or words[n - 1] not in SSH_VALUES)]
        ends = [re.match(r"(?:scp|sftp)://(?:[^@/]+@)?([\w.-]+)|(?:[^@\s/\\:]+@)?([\w.-]{2,}):", word) for word in named]
        if len(named) < 2 or not any(ends):
            return False
        out = ends[-1] is not None
        host = next(end[1] or end[2] for end in reversed(ends) if end).lower()
        for word in (word for word, end in zip(named[:-1], ends) if out and not end):
            self.sent(low, word)
        place = None if out else self.at(named[-1])
        self.reach(host, out, f"copies files {'to' if out else 'from'} {host} with {low}, signing in with the computer's keys",
                   paths=[place] if place else [], write=bool(place), name=f"{low} {' '.join(words)}"[:120])
        return True

    def git(self, texts: list[str], name: str = "git", **more) -> None:
        """git by its words: a setting that runs a program (`git_code`), what reaches another computer, and local work, which
        still runs the repository's own hooks and filters: a program run."""
        code, lowered, said = git_code(texts), [text.lower() for text in texts], f"git {' '.join(texts)}"
        command = git_command(lowered)[1][:2]
        if command[:1] == ["credential"] or (command[:1] and command[0].startswith("credential-")):
            self.add("secrets", "secrets", f"runs git {command[0]}, which reads and keeps saved passwords")
            return
        if command in (["maintenance", "start"], ["maintenance", "register"]):
            self.add("unknown", "system", "has git work on the repository by itself later", name=" ".join(["git", *command]))
        if code:
            self.add("unknown", "git_code", f"sets git's {code}, which runs a program", name=f"git {code}")
        if not (set(lowered) & GIT_NET or any("://" in text or text.startswith("--remote") for text in lowered)):
            self.add("program", "program", f"runs {said[:80]}", name=f"{name} {' '.join(texts)}"[:160], args=list(texts), **more)
            return
        address = next((text for text in texts if "://" in text or re.match(r"[\w.-]+@[\w.-]+:", text)), "")
        host = urlsplit(address).hostname if "://" in address else address.partition(":")[0].rpartition("@")[2]
        self.reach((host or "git").lower(), bool(set(lowered) & GIT_SENDS), f"runs {said[:80]}", name=said[:120])

    def container(self, base: str, texts: list[str | None]) -> None:
        """docker and its kind: a program run, unless given the computer's own rights."""
        if base.endswith("-compose"):
            base, texts = base.removesuffix("-compose"), ["compose", *texts]
        joined = " ".join(text or "?" for text in texts)
        if CONTAINER_OWN.search(joined):
            self.add("elevate", "elevate", f"runs {base} with the computer's own rights")
        else:
            self.add("program", "program", f"runs {base} {joined[:80]}", name=f"{base} {joined}"[:160])
            if CONTAINER_DROPS.match(joined):
                self.add("unknown", "drops", f"runs {base} {joined[:80]}, which deletes what its volumes hold", name=f"{base} {joined}"[:120])
            if texts[:1] == ["push"] or tuple(texts[:2]) in (("image", "push"), ("compose", "push"), ("manifest", "push")):
                self.reach(sent_to(base, joined.split()), True, f"runs {base} {joined[:80]}, which sends to a registry", name=f"{base} {joined}"[:120])

    def calls_out(self, low: str, texts: list[str | None]) -> None:
        """A program that reaches an address: ping, nc and their kind."""
        if any(text is None for text in texts):
            self.reach("?", True, f"runs {low} with computed arguments")
            return
        values, hosts = self.net_values.get(low, ""), []
        for before, text in zip(["", *texts], texts):
            taken = re.fullmatch(r"[-/]\w+", before) and before[-1] in values
            if not taken and not text.startswith(("-", "@", "/")) and (
                    re.search(r"[.:]", text) or re.fullmatch(r"\d{8,}|0x[0-9a-f]+|localhost", text, re.I)):
                hosts.append(text.split("@")[-1])
        host = (urlsplit(hosts[0]).hostname or hosts[0]) if hosts and "://" in hosts[0] else (hosts[0] if hosts else "")
        self.reach(host, low in ("nc", "ncat", "netcat", "socat", "ftp", "tftp", "lftp"), f"runs {low} to reach {host or 'the network'}",
                   name=f"{low} {' '.join(texts)}"[:120])

    def fetch(self, low: str, texts: list[str | None]) -> None:
        """curl, wget and their kind: the addresses reached, what is sent, the files read to send and written."""
        if any(text is None for text in texts):
            self.reach("?", True, f"runs {low} with computed arguments")
            return
        pairs, urls = _fetch_options(low, texts)
        reads, sends = self.fetch_effects(low, pairs, urls)
        for raw in reads:
            self.sent(low, raw)
        hosts = []
        for url in urls:
            parts = urlsplit(url if re.match(r"^[a-z][\w+.-]*://", url, re.IGNORECASE) else "http://" + url)
            if parts.scheme.lower() == "file":
                self.sent(low, parts.path or "/")
            elif parts.scheme.lower() in ("http", "https", "ftp", "ftps", "sftp", "scp", "ws", "wss", "tftp"):
                hosts.append(((parts.hostname or "").lower(), bool(parts.query)))
            else:
                self.add("unknown", "unknown", f"{low} reaches {url[:60]}, a kind of address the app does not know")
        given, outs = posixpath.basename(urlsplit(urls[0]).path) if urls else "", []
        for raw in fetch_outs(low, pairs):
            place = self.at(raw.replace("*", given or "index.html")) if raw else None
            if place is None:
                self.add("unknown", "write", f"{low} saves a download under a computed name", unresolved=True, write=True)
            else:
                outs.append(place)
        if not self.may_save(low, outs):
            return
        for host, query in hosts or [("", True)]:
            self.reach(host, sends or query, f"runs {low} to reach {host or 'the network'}" + (
                " and sends data" if sends or query else ""), paths=outs, write=bool(outs), name=f"{low} {' '.join(texts)}"[:120])

    def fetch_effects(self, low: str, pairs: list[tuple[str, str]], urls: list[str]) -> tuple[list, bool]:
        """(files read to send, whether anything is sent) by a fetch's options; --url adds to `urls`, and options read from a
        file are asked."""
        reads, sends = [], False
        for key, value in pairs:
            if key == "--url":
                urls.append(value)
            elif key == "item":
                sends = sends or bool(re.search(r"[=:@]", value)) or value.upper() in ("POST", "PUT", "PATCH", "DELETE")
            if key in FETCH_IN:
                reads.append(value)
            if key in FETCH_SENDS or (key in ("-X", "--request", "--method") and value.upper() not in ("GET", "HEAD")):
                sends = True
                reads += _sent_file(key, value)
            if key in ("-K", "--config", "-e", "--execute") and low in ("curl", "wget") and (key != "-e" or low == "wget"):
                self.add("unknown", "unknown", f"{low} takes more options from {value or 'a file'}")
        return reads, sends


def fetch_outs(low: str, pairs: list[tuple[str, str]]) -> list[str]:
    """The files a fetch's options (`_fetch_options`) write, as written; "*" for a name the address gives."""
    outs = []
    for key, value in pairs:
        if key in FETCH_OUT and value != "-" and not (low == "curl" and key == "-c" and not value):
            outs.append(value)
        elif (key in ("-P", "--directory-prefix", "--dir", "-d") and low != "curl") or key == "--output-dir":
            outs.append(posixpath.join(value, "*"))
        elif key in ("-O", "--remote-name", "--remote-name-all") and low == "curl":
            outs.append("*")
        elif key == "-O" and low == "wget" and value != "-":
            outs.append(value)
    if low in ("wget", "aria2c", "axel") and not outs and not any(
            k in ("--spider", "-O") or (k == "-O" and v == "-") for k, v in pairs):
        outs.append("*")
    if low == "wget" and any(k == "-O" and v == "-" for k, v in pairs):
        outs = [o for o in outs if o != "*"]
    return outs


def _fetch_options(low: str, texts: list[str]) -> tuple[list[tuple[str, str]], list[str]]:
    """(each option with its value, the addresses) of a fetch's words; httpie's words after the address are
    items ("item", word)."""
    shorts = CURL_VALUES if low == "curl" else WGET_VALUES if low == "wget" else ("-o", "-d", "-P")
    pairs, urls, n = [], [], 0
    while n < len(texts):
        t = texts[n]
        nxt = texts[n + 1] if n + 1 < len(texts) else ""
        if t.startswith("--"):
            key, eq, value = t.partition("=")
            if eq:
                pairs.append((key, value))
            elif key in FETCH_LONG:
                pairs.append((key, nxt))
                n += 1
            else:
                pairs.append((key, ""))
        elif t.startswith("-") and len(t) > 1:
            bundle, took = _short_options(t, nxt, shorts)
            pairs += bundle
            n += took
        elif low in ("http", "https", "xh") and urls:
            pairs.append(("item", t))
        else:
            urls.append(t)
        n += 1
    return pairs, urls


def _short_options(word: str, nxt: str, shorts) -> tuple[list[tuple[str, str]], int]:
    """The options in one bundle of short ones (-sSLo out), and whether the last took the next word (1) or not."""
    pairs = []
    for i, c in enumerate(word[1:], 1):
        if f"-{c}" in shorts:
            pairs.append((f"-{c}", word[i + 1:] or nxt))
            return pairs, 0 if word[i + 1:] else 1
        pairs.append((f"-{c}", ""))
    return pairs, 0


def _sent_file(key: str, value: str) -> list[str]:
    """The file a sending option names with @ (-d @body.json), read to send."""
    at = value.split("@", 1)[1] if "@" in value and key not in ("--data-raw", "-u", "--user") else ""
    if at and at != "-" and key not in ("-H", "--header", "-A", "--user-agent", "-e", "--referer"):
        return [at.split(";")[0]]
    return []
