"""Sorting a bash command that runs programs, code or the network: the part of bashread.Sorter that knows
shells, interpreters, install tools, system tools and fetchers."""
from __future__ import annotations

import posixpath
import re
from itertools import pairwise
from urllib.parse import urlsplit

from mibo.shell.acts import LOADER, Act
from mibo.shell.bashtables import (
    CODE_ENV,
    DANGEROUS_VARS,
    DATE_READS,
    FACT_CHANGES,
    FACTS,
    OPEN_RISKY_POSIX,
    PACKAGES,
    PIPE,
    SCRIPTS,
    SYSTEM_BARE,
    SYSTEM_READ,
    WRAPPERS,
)
from mibo.shell.bashwords import Word, _bundles, _short, _texts, _too_deep, _tree
from mibo.shell.code import places as code_places
from mibo.shell.paths import _local_host
from mibo.shell.programs import Shared, code_given, nvidia_tells
from mibo.shell.programtables import REPLS

# How deep `bash -c` inside `bash -c` is read before it counts as hidden.
DEPTH_MAX = 4
# AppleScript apart: its strings, its comments and what else it says; and where a line goes on.
APPLE_PARTS = re.compile(r"\"((?:[^\"\\]|\\.)*)\"|(--[^\n]*|#[^\n]*|\(\*.*?\*\))", re.DOTALL)
APPLE_GOES_ON = re.compile(r"\u00ac[ \t]*\n")
# A command it gives a shell or a terminal's window, with what follows on its line; code it runs that is not there to read; and
# a program added to those that start as they sign in.
APPLE_SHELL = re.compile(r"\bdo\s+(?:shell\s+)?script\b(.*)", re.I)
APPLE_UNREAD = re.compile(r"\b(?:run|load)\s+script\b|\u00ab", re.I)
APPLE_LOGIN = re.compile(r"\bmake\b.*\blogin\s+items?\b", re.I)
# PlistBuddy's commands that only show, and those that take in another file, with its name.
PLIST_SHOWS = re.compile(r"\s*(?:print|help|exit|revert)(?:[ \t][^\n]*)?", re.I)
PLIST_WORD = r"('[^']*'|\"[^\"]*\"|\S+)"
PLIST_TAKES = re.compile(rf"\s*(?:merge|import\s+{PLIST_WORD})\s+{PLIST_WORD}", re.I)


class Programs(Shared):
    """Mixed into bashread.Sorter, whose add(), touch(), blocked(), resolve(), args(), reach() and run() these use."""

    @property
    def folder(self) -> str:
        return self.cwd or ""

    def at(self, raw: str) -> str | None:
        return self.resolve(raw)

    def sent(self, low: str, raw: str) -> None:
        place = self.resolve(raw) if raw else None
        if place is None:
            self.add("read", "read", f"{low} reads a file to send whose name is computed", unresolved=True)
        else:
            self.touch("read", "read", f"reads {place} to send", [place])

    def may_save(self, low: str, places: list[str]) -> bool:
        for place in places:
            refused = self.blocked(place, True)
            if refused:
                self.add(refused, refused, f"{low} saves a download to {place}, which is protected", paths=[place])
                return False
        return True

    def script(self, given: str | None, name: str) -> bool:
        """A file of code run, its own folder's or named by its path: read with what it holds (code.scripts)."""
        if given is None or given == PIPE:
            self.add("hidden", "hidden", f"runs {name.split()[0]} on a script whose name is computed")
            return True
        place = self.resolve(given)
        refused = self.blocked(place, False) if place else ""
        if refused:
            self.add(refused, refused, f"runs {place}, which is protected", paths=[place])
        else:
            self.add("program", "script", f"runs {name[:80]}".strip(), name=name, paths=[place] if place else [])
        return True

    def program(self, name: str, words: list[Word | None]) -> None:
        place = self.resolve(name)
        if place == PIPE:
            self.add("hidden", "hidden", "runs commands handed over through a pipe, which cannot be read first")
            return
        if place is None:
            self.add("unknown", "program", f"runs {name} from a folder known only as it runs")
            return
        low = place.lower()
        if low.endswith(SCRIPTS) or "." not in posixpath.basename(place):
            refused = self.blocked(place, False)
            if refused:
                self.add(refused, refused, f"runs {place}, which is protected", paths=[place])
                return
        if low.endswith(PACKAGES):
            self.add("install", "install", f"runs the installer {place}", name=place)
        elif low.endswith(SCRIPTS):
            self.add("program", "script", f"runs the script {place}", name=place, paths=[place])
        else:
            texts = [t or "?" for t in _texts(words)]
            self.add("program", "program", f"runs the program {place}", name=f"{place} {' '.join(texts)}"[:160],
                     paths=[place], args=texts)

    def named_places(self, base: str, words: list[Word | None]) -> list[str] | None:
        """Every argument that could be a place, taken as written to; None, with a never act, when one is
        protected."""
        places = []
        for word in words:
            if word is None or "://" in word.text or not re.search(r"/|\.\w{1,5}$|^\.|^~", word.text):
                continue
            place = self.resolve(word.text.split("=", 1)[-1])
            if place is None:
                continue
            refused = self.blocked(place, True)
            if refused:
                self.add(refused, refused, f"runs {base} on {place}, which is protected", paths=[place])
                return None
            places.append(place)
        return places

    def unknown(self, base: str, words: list[Word | None]) -> None:
        """A command the tables do not know: asked, and every argument that could be a place counts as written,
        so a key or a system file named there is still refused."""
        places = self.named_places(base, words)
        if places is not None:
            self.add("unknown", "unknown", f"runs {base}, which the app does not know", paths=places, write=True,
                     name=f"{base} {_short(_texts(words))}"[:160])

    def wrapper(self, low: str, words: list[Word | None], upstream: list[Act], stdin: dict) -> None:
        rest, take = list(words), False
        while rest and rest[0] is not None:
            text = rest[0].text
            if take:
                take = False
            elif low == "env" and re.fullmatch(r"[A-Za-z_]\w*=.*", text, re.DOTALL):
                var = text.split("=", 1)[0]
                if DANGEROUS_VARS.match(var):
                    self.add("hidden", "redefine", f"sets {var}, which changes what the command runs or loads")
                    return
                if CODE_ENV.match(var):
                    self.env(var)
            elif text.startswith("-") and len(text) > 1:
                if low in ("command", "builtin") and text in ("-v", "-V"):
                    return
                if (low == "env" and text in ("-S", "--split-string")) or text.startswith("-S"):
                    self.add("hidden", "hidden", "env -S splits a string into a command")
                    return
                take = re.fullmatch(r"-[A-Za-z]+", text) is not None and text[-1] in WRAPPERS[low]
            elif not (low in ("timeout", "watch") and re.fullmatch(r"[\d.]+[smhd]?", text)):
                break
            rest.pop(0)
        if not rest:
            if low == "env":
                self.add("read", "info", "lists the environment variables")
            return
        if rest[0] is None:
            self.add("hidden", "hidden", f"{low} runs a command whose name is computed")
            return
        self.run(rest[0].text, rest[1:], upstream, stdin)

    def location(self, low: str, texts: list[str | None]) -> None:
        if low == "popd":
            self.cwd = self.stack.pop() if self.stack else None
            return
        targets = [t for t in texts if t is None or not t.startswith("-") or t == "-"]
        if low == "pushd":
            self.stack.append(self.cwd)
        if not targets:
            if low == "cd":
                self.cwd = self.home
            return
        place = self.resolve(targets[0]) if targets[0] not in (None, "-") else None
        self.cwd = place
        if place is not None:
            self.touch("read", "look", f"works in {place}", [place])

    def source(self, texts: list[str | None]) -> None:
        place = self.resolve(texts[0]) if texts and texts[0] is not None else None
        if place in (None, PIPE):
            self.add("hidden", "hidden", "runs commands read from a place computed as it runs")
            return
        refused = self.blocked(place, False)
        if refused:
            self.add(refused, refused, f"runs commands from {place}, which is protected", paths=[place])
            return
        self.add("program", "script", f"runs the commands in {place}", name=place, paths=[place])

    @staticmethod
    def fed(upstream: list[Act], stdin: dict) -> str:
        """Where a shell or an interpreter reads its code from: "fetched" (the network or a decoder upstream),
        "pipe", "text" (a here-document or here-string), "file", or ""."""
        if any(a.kind == "network" or a.what == "decode" for a in upstream):
            return "fetched"
        return stdin.get("kind") or ""

    def shell(self, base: str, words: list[Word | None], upstream: list[Act], stdin: dict) -> None:
        texts = _texts(words)
        code_at = next((n for n, t in enumerate(texts) if t is not None and (t == "-c" or _bundles(t, "c"))), None)
        if code_at is not None:
            if code_at + 1 >= len(words) or words[code_at + 1] is None:
                self.add("hidden", "hidden", f"runs {base} -c with code computed as it runs")
            else:
                self.inner(words[code_at + 1].text, base, self.cwd)
            return
        source = self.fed(upstream, stdin)
        if source == "fetched":
            self.add("hidden", "download_run", f"runs what the network or a decoder hands to {base}")
            return
        script = next((t for t in texts if t is None or not t.startswith("-")), "")
        if script == PIPE:
            self.add("hidden", "hidden", f"runs commands handed to {base} through a pipe, which cannot be read first")
        elif script:
            place = self.resolve(script)
            refused = self.blocked(place, False) if place else ""
            if refused:
                self.add(refused, refused, f"runs {place} with {base}, which is protected", paths=[place])
            else:
                self.add("program", "script", f"runs {script} with {base}", name=f"{base} {_short(texts)}",
                         paths=[place] if place else [], unresolved=place is None)
        elif script is None:
            self.add("hidden", "hidden", f"runs {base} on a script whose name is computed")
        elif source == "text" and stdin.get("text") is not None:
            self.inner(stdin["text"], base, self.cwd)
        else:
            self.add("hidden", "hidden", f"runs commands given to {base} on its input, which cannot be read first")

    def inner(self, code: str, base: str, cwd: str | None) -> None:
        """`bash -c '...'` and a here-document into bash: the code is read as a command of its own, run in `cwd`."""
        if self.depth >= DEPTH_MAX:
            self.add("hidden", "hidden", f"runs {base} inside {base} too deeply to read")
            return
        root = _tree(code)
        if root.has_error:
            self.add("unknown", "unknown", f"gives {base} code that does not parse")
            return
        if _too_deep(root):
            self.add("hidden", "hidden", f"gives {base} code that is too deep to read")
            return
        sub = type(self)(cwd, self.home, self.depth + 1)
        sub.sort(root)
        self.acts += sub.acts

    def env(self, name: str) -> None:
        """A variable that makes a program run the code it names, set for the command: a code run (acts.CODE), as read.py
        has it."""
        self.add("program", "env", f"sets {name}, which makes programs run the code it names", name=name)

    def interpreter(self, low: str, words: list[Word | None], upstream: list[Act], stdin: dict) -> None:
        """An interpreter by its words (programs.code_given), and by its input when they give it no code."""
        texts, name = _texts(words), f"{low} {_short(_texts(words))}"[:160]
        if texts[:1] == [None]:
            self.add("hidden", "hidden", f"runs {low} with arguments computed as it runs")
            return
        given, source = code_given(low, texts), self.fed(upstream, stdin)
        for code in given.code.values():
            self.inline(low, code, name)
        if given.code:
            for file in given.files:
                self.script(file, name)
            self.beside_code(low, texts, words[len(words) - len(given.rest):])
        elif given.does or (given.module and not (source and given.module.split(".")[0] in REPLS)) or (
                given.files and source != "fetched"):
            self.interprets(low, given, name)
        elif source == "fetched":
            self.add("hidden", "download_run", f"runs what the network or a decoder hands to {low}")
        elif source == "text":
            self.inline(low, stdin.get("text"), name)
        elif source:
            self.add("hidden", "hidden", f"runs code given to {low} on its input, which cannot be read first")
        else:
            self.interprets(low, given, name)

    def inline(self, low: str, code: str | None, name: str) -> None:
        for place in (code_places(code, self.folder) or []) if code is not None and low in ("python", "ipython") else []:
            refused = self.blocked(place, False)
            if refused:
                self.add(refused, refused, f"runs {low} with code that names {place}, which is protected", paths=[place])
                return
        super().inline(low, code, name)

    def beside_code(self, low: str, texts: list[str | None], rest: list[Word | None]) -> None:
        """The files named after code on the command line (perl -pe ... a.txt), which it reads, or changes in place."""
        rest = [word for word in rest if word is None or not word.text.startswith("-")]
        places, globs, wild, unresolved = self.places(rest)
        if rest and low in ("perl", "ruby") and any(t and re.match(r"-[a-zA-Z0-9]*i", t) for t in texts[:len(texts) - len(rest)]):
            self.touch("overwrite", "write", f"changes {_short(_texts(rest))} in place with {low}", places, write=True,
                       globs=globs, wild=wild, unresolved=unresolved)
        elif rest:
            self.touch("read", "read", f"gives {_short(_texts(rest))} to {low}", places, globs=globs, wild=wild,
                       unresolved=unresolved)

    def facts(self, low: str, texts: list[str | None]) -> None:
        """A program that tells how the computer is, unless an option has it change that (FACT_CHANGES)."""
        changes = not nvidia_tells([text or "?" for text in texts]) if low == "nvidia-smi" else any(
            text is None or text.startswith(FACT_CHANGES[low]) for text in texts) if low in FACT_CHANGES else False
        if changes:
            self.add("system", "system", f"runs {low} {_short(texts)[:60]}, which changes the system")
        else:
            self.add("read", FACTS[low], f"reads {low}")

    def applescript(self, texts: list[str | None]) -> None:
        """osascript given its script whole in the command: a program run, whose text the reviewer reads there, with what it has a
        shell do read as bash and what it adds to the login items told."""
        if not texts or None in texts or set(texts[::2]) != {"-e"} or len(texts) % 2:
            self.add("hidden", LOADER, "runs osascript with a script the app cannot read")
            return
        self.add("program", "applescript", "runs AppleScript written in the command, which can work any program", name="osascript")
        strings: list[str] = []

        def apart(part: re.Match) -> str:
            if part[2]:
                return " "
            strings.append(re.sub(r"\\(.)", lambda m: {"n": "\n", "r": "\n", "t": "\t"}.get(m[1], m[1]), part[1]))
            return f"\0{len(strings) - 1}\0"
        said = APPLE_PARTS.sub(apart, APPLE_GOES_ON.sub(" ", "\n".join(texts[1::2])))
        for line in said.split("\n"):
            for rest in APPLE_SHELL.findall(line):
                given = re.match(r"[\s(]*\0(\d+)\0[\s)]*(?!\s*&)", rest)
                if re.search(r"administrator\s+privileges|user\s+name|\bpassword\b", rest, re.I):
                    self.add("elevate", "elevate", "runs a command as administrator through AppleScript")
                elif given is None or "&" in rest:
                    self.add("hidden", "download_run", "has AppleScript run a command worked out as it runs")
                else:
                    self.inner(strings[int(given[1])], "osascript", None)
            if APPLE_LOGIN.search(line):
                self.add("unknown", "system", "adds a login item, which starts by itself when they sign in", name="login item")
        if APPLE_UNREAD.search(said):
            self.add("hidden", "download_run", "has AppleScript run code that is not in the command")

    def preferences(self, words: list[str]) -> list[str] | None:
        """The words of `defaults`, a domain named by its own file as that domain; None, with the write to it, for any other file
        it is told to change by its path."""
        at = 1 if words[:1] == ["-currentHost"] else 2 if words[:1] == ["-host"] else 0
        if words[at:at + 1] not in (["write"], ["import"], ["delete"], ["rename"]) or "/" not in "".join(words[at + 1:at + 2]):
            return words
        place = self.resolve(re.sub(r"^~(?=/)", lambda m: self.home, words[at + 1]))
        own = f"{self.home}/Library/Preferences/"
        if place is not None and place.startswith(own):
            return [*words[:at + 1], place[len(own):].removesuffix(".plist"), *words[at + 2:]]
        if place is None:
            self.add("unknown", "write", "defaults changes a file in a folder known only as it runs", unresolved=True, write=True)
        else:
            place = place.removesuffix(".plist") + ".plist"
            self.touch("change", "write", f"writes {place}", [place], write=True)
        return None

    def plist_buddy(self, texts: list[str | None]) -> None:
        """PlistBuddy by the file it is given, which its commands (-c) change unless all of them only show it. A file of their
        preferences is what `defaults` reads and writes by its domain."""
        commands = [after for word, after in pairwise(texts) if word == "-c"]
        files = [word for before, word in zip([None, *texts], texts) if before != "-c" and (word is None or word[:1] != "-")]
        place = self.resolve(files[-1]) if files and files[-1] is not None else None
        shows = bool(commands) and all(command and PLIST_SHOWS.fullmatch(command) for command in commands)
        for taken in map(PLIST_TAKES.match, filter(None, commands)):
            if taken:
                self.reads("cat", [Word(taken[2].strip("'\""))])
        if place is not None and place.startswith(f"{self.home}/Library/Preferences/"):
            self.system_tool("defaults", ["read" if shows else "write", place])
        elif place is not None and shows:
            self.reads("cat", [Word(place)])
        else:
            self.write_to(files[-1] if files else None, "PlistBuddy writes")

    def system_tool(self, low: str, texts: list[str | None]) -> None:
        """A system tool that only tells in the forms SYSTEM_READ and `_only_tells` know, and changes the system in any other."""
        # Which of a list it works on, and how it prints, before what it does.
        while low in ("systemctl", "launchctl", "loginctl") and texts[:1] and str(texts[0]).startswith(
                ("--user", "--no-pager", "--all", "--full", "--type=", "--state=")):
            texts = texts[1:]
        if any(t is None for t in texts):
            if low == "date" and all(before in DATE_READS for before, t in zip(["", *texts], texts) if t is None):
                self.add("read", "info", "reads a date worked out as it runs")
            else:
                self.add("unknown", "unresolved", f"runs {low} with computed arguments")
            return
        words = self.preferences(list(texts)) if low == "defaults" else list(texts)
        if words is None:
            return
        said = " ".join([low, *words])[:80]
        if low == "nmcli" and any(word in ("-s", "--show-secrets", "show-password") for word in words):
            self.add("secrets", "secrets", f"runs {said}, which shows saved passwords")
        elif low in ("systemctl", "launchctl") and words[:1] and words[0] in (
                "poweroff", "reboot", "halt", "suspend", "hibernate", "kexec", "soft-reboot"):
            self.add("shutdown", "shutdown", f"runs {low} {words[0]}")
        elif _only_tells(low, words) if words else low in SYSTEM_BARE:
            self.add("read", "info", f"reads {said}")
        else:
            self.add("system", "system", f"runs {said}, which changes the system")

    def open(self, low: str, texts: list[str | None]) -> None:
        if any(t is None for t in texts):
            self.add("unknown", "program", f"{low} opens something whose name is computed")
            return
        if low == "gio" and texts[:1] != ["open"]:
            self.add("unknown", "unknown", f"runs gio {' '.join(texts)[:60]}")
            return
        if any(t in ("-a", "-b", "--args", "-e", "-t") for t in texts):
            self.add("program", "program", f"opens a program: {' '.join(texts)[:100]}",
                     name=" ".join(t for t in texts if not t.startswith("-"))[:160])
            return
        for target in [t for t in texts[1 if low == "gio" else 0:] if not t.startswith("-")]:
            scheme = re.match(r"^([a-z][a-z0-9+.-]+):", target, re.IGNORECASE)
            if scheme and scheme.group(1).lower() in ("http", "https"):
                host = (urlsplit(target).hostname or "").lower()
                if host and _local_host(host):
                    self.add("system", "loopback", f"opens this computer's own services at {host}")
                else:
                    self.add("network", "browse", f"opens {target[:120]} in the browser", host=host or target[:40],
                             sends=True)
                continue
            if scheme:
                self.add("program", "program", f"{low} opens {target[:120]}", name=target[:160])
                continue
            place = self.resolve(target)
            if place is None:
                self.add("unknown", "program", f"{low} opens something in a folder known only as it runs")
            elif target.lower().rstrip("/").endswith(OPEN_RISKY_POSIX):
                self.add("program", "program", f"{low} runs {target}", name=target[:160], paths=[place])
            else:
                self.touch("read", "open", f"opens {place} in its own program", [place],
                           name=posixpath.basename(place))


def _only_tells(low: str, words: list[str]) -> bool:
    """Whether a system tool's words are a whole form that only shows how things are: what it is told to do stands in its
    place, and every option is one that shows."""
    allowed = SYSTEM_READ[low]
    options, named = [w for w in words if w.startswith("-")], [w for w in words if not w.startswith("-")]
    if low == "date":
        # A clock set by -s, by itself or bundled, or by a bare number; -j sets none.
        return "-j" in words or not any(re.match(r"-[^-dDfIrv\W]*s|--s", w) or (
            re.fullmatch(r"\d{2,12}(\.\d\d)?", w) and before not in DATE_READS) for before, w in zip(["", *words], words))
    if low == "networksetup":
        return bool(options) and all(w.startswith(("-get", "-list", "-print", "-version", "-help")) for w in options)
    if low in ("hostname", "arp", "route", "crontab", "sysctl", "mount", "xattr", "ifconfig"):
        most = {"arp": 1, "ifconfig": 1, "sysctl": 99, "xattr": 99, "route": 99}.get(low, 0)
        return all(w in allowed for w in options) and len(named) <= most and not any("=" in w for w in named) and (
            low != "route" or not named or named[0] in ("get", "show", "print"))
    if low in ("spctl", "csrutil", "fdesetup"):
        return len(words) == 1 and words[0] in allowed
    if low in ("ip", "nmcli"):
        # Its options, one that takes a value among them, before the kind of thing and what is done with it.
        while words and words[0].startswith("-"):
            words = words[2 if words[0] in ("-f", "-family", "-g", "-m", "-e", "-w", "-c", "--fields") and low == "nmcli" else 1:]
        return all(w in allowed for w in options) and bool(words) and words[0] in allowed and (
            not words[1:] or words[1] in ("show", "list", "ls", "lst", "sh", "get", "status") or words[1:] in (["wifi"], ["wifi", "list"]))
    if low == "defaults" and words[:1] == ["-currentHost"]:
        words = words[1:]
    if low == "diskutil" and words[0] in ("apfs", "cs"):
        return words[1:2] in (["list"], ["info"], ["listUsers"], ["listSnapshots"], ["listCryptoUsers"])
    return bool(words) and words[0] in allowed
