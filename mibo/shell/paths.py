"""The places a command names: PowerShell's paths made absolute (`Paths`), wildcards matched and folders
walked as PowerShell would, and the files an unzip or a copy would replace."""
from __future__ import annotations

import contextlib
import fnmatch
import functools
import io
import os
import re
import stat
import sys
import tarfile
import time
import zipfile
from collections.abc import Callable

from mibo.shell import answers
from mibo.shell import run as running
from mibo.shell.psnodes import _items
from mibo.shell.shares import local_host as _local_host
from mibo.shell.shares import own_place
from mibo.system.spelling import one_path

# More items than this are not listed first: what they are is known only as the command runs.
LIST_MOST = 5000
# How long an archive's names are looked for: a compressed tar gives them only as all of it is read [own choice].
NAMES_S = 10
# Windows' default data stream named outright: "a.cmd::$DATA" is the file a.cmd itself.
_DEFAULT_STREAM = re.compile(r"::\$DATA$", re.IGNORECASE)
# A device path's head: \\?\, \\.\ and \??\, which Windows takes past its own reading of a path.
_DEVICE = re.compile(r"(?:[\\/]{2}[?.]|[\\/]\?\?)[\\/]+")


# A wildcard's own character meant as itself: `[ as PowerShell writes it, [[] as fnmatch reads it.
_TICKED = re.compile(r"`([*?\[\]])")
_ITSELF = re.compile(r"\[([*?\[])\]")


def escaped(place: str) -> str:
    """A place as the pattern that means it and nothing else."""
    return re.sub(r"[*?\[]", r"[\g<0>]", place)


class Named(str):
    """A place that is a name, not a pattern, whatever characters it holds."""


class Paths:
    """Turns a parsed argument into absolute places, knowing the folder it runs in and the constants assigned."""

    def __init__(self, cwd: str):
        self.cwd = self.origin = cwd
        self.stack: list[tuple] = []
        self.consts: dict[str, dict] = {}
        # (provider, place) after Set-Location into the registry or another provider; relative paths go there.
        self.where: tuple[str, str] | None = None
        # Moved to a folder whose name is computed: where it works is not known from there on.
        self.adrift = False
        # Variables the command itself sets, lowercased ("env:temp", "pwd"), and the functions it defines.
        self.reset: set[str] = set()
        self.redefined: set[str] = set()
        # What each variable is given anywhere in the command; and the folders whose items a pipeline hands on, or None
        # (pssort.Sorter.listed).
        self.given: dict[str, list] = {}
        self.listed: Callable[[dict], list[str] | None] = lambda el: None

    def strings(self, el) -> list[str] | None:
        """The literal strings an argument stands for, or None when it is computed at run time."""
        if not isinstance(el, dict):
            return None
        if el.get("k") == "s" and el.get("x"):
            return self._written_in(el)
        if el.get("k") in ("s", "n"):
            return [str(el.get("v") or "")]
        if el.get("k") == "a":
            out: list[str] = []
            for item in _items(el.get("items")):
                got = self.strings(item)
                if got is None:
                    return None
                out += got
            return out
        if el.get("k") == "v" and str(el.get("v") or "").lower() in self.consts:
            return self.strings(self.consts[str(el["v"]).lower()])
        if el.get("k") == "o":
            return self._made(el.get("e") or {})
        return None

    def _written_in(self, el: dict) -> list[str] | None:
        """A value the parser wrote in for $PWD, $HOME or $env:NAME, as they are before the command runs
        (parse.ps1). A variable the command sets itself stands for the constant it was given, or is computed; $PWD
        after the command moved is the folder it moved to."""
        value, bare = str(el.get("v") or ""), str(el.get("var") or "").lower()
        used = {str(u).lower() for u in [bare, *_items(el.get("uses"))] if u}
        if bare in self.consts:
            return self.strings(self.consts[bare])
        if used & self.reset:
            return None
        if "pwd" in used and (self.adrift or self.where or self.cwd != self.origin):
            was = os.path.normcase(os.path.normpath(self.origin))
            if self.adrift or self.where or not os.path.normcase(value).startswith(was):
                return None
            return [self.cwd + value[len(was):]]
        return [value]

    def settled(self, el: dict) -> dict | None:
        """A constant's value as it stands where it is assigned: what the parser wrote in is read there, so a move
        or a new value after it changes nothing of it. None when it is computed."""
        if el.get("k") == "o" or (el.get("k") == "s" and el.get("x")):
            got = self.strings(el)
            return {"k": "s", "v": got[0]} if got and len(got) == 1 else None
        if el.get("k") == "a":
            items = [self.settled(item) for item in _items(el.get("items"))]
            return None if None in items else {**el, "items": items}
        return el

    def _made(self, made: dict) -> list[str] | None:
        """What an expression comes to when all it is made of is known (parse.ps1, Get-Made): a string its variables are
        written into, strings put together, and a place joined or split by PowerShell's own commands or .NET's. None for
        anything else in it."""
        op, name = made.get("op"), str(made.get("name") or "").lower()
        bound = {key.lower(): el for key, el in (made.get("bound") or {}).items()}
        if op == "Command":
            keys = {"join-path": ("path", "childpath"), "split-path": ("path",), "convert-path": ("path",)}.get(name)
            if keys is None or name in self.redefined or set(bound) - {*keys, "parent", "leaf"}:
                return None
            args = [bound.get(key) for key in keys]
        elif (op == "InvokeMemberExpression" and str(made.get("type")).lower() in ("io.path", "system.io.path")) or op in ("String", "CommandExpression") or (op == "BinaryExpression" and name == "plus"):
            args = _items(made.get("args"))
        else:
            return None
        parts = [self.strings(arg) for arg in args]
        if any(part is None or len(part) != 1 for part in parts) or (op == "BinaryExpression" and args[0].get("k") == "n"):
            return None
        said = [part[0] for part in parts]
        if op == "Command":
            return [said[0].rstrip("\\/") + "\\" + said[1].lstrip("\\/") if name == "join-path" else said[0] if name == "convert-path"
                    else os.path.basename(said[0]) if "leaf" in bound else os.path.dirname(said[0])]
        if op == "InvokeMemberExpression":
            plain = {"combine": os.path.join, "getdirectoryname": os.path.dirname, "getfilename": os.path.basename,
                     "getfilenamewithoutextension": lambda one: os.path.splitext(os.path.basename(one))[0]}.get(name)
            return [plain(*said)] if plain and said and (name == "combine" or len(said) == 1) else None
        return ["".join(said)]

    def within(self, el) -> list[str] | None:
        """The folders a computed argument surely stays in: it is made only of places known, the items a listing hands on and
        what they are called, plain names, numbers and dates, none of which leads out of the folder it stands in. None when
        any part of it may hold anything."""
        seen = _Leads(self)
        if not seen.look(el, frozenset()):
            return None
        bases = [os.path.normpath(base) for base in seen.bases or [self.cwd]]
        return list(dict.fromkeys([*bases, *(os.path.join(base, tail.strip("\\/")) for base in bases for tail in seen.tails
                                             if tail.strip("\\/. "))]))

    def place(self, raw: str) -> tuple[str, str]:
        """(provider, absolute path) of one path as PowerShell would take it."""
        text = raw.strip().strip('"').strip("'")
        # "Module\Provider::path", as PowerShell takes any provider by its qualified name.
        qualified = re.match(r"^(?:[\w.]+\\)?(\w+)::(.*)$", text, re.DOTALL)
        if qualified:
            kind, text = qualified.group(1).lower(), qualified.group(2)
            if kind == "registry":
                text = "registry::" + text
            elif kind != "filesystem":
                named = {"certificate": "cert", "environment": "env", "variable": "variable", "function": "function",
                         "alias": "alias", "wsman": "wsman"}.get(kind, "provider")
                return named, f"{named}:{text}".lower()
        low = text.lower()
        if self.where and not re.match(r"^(?:[a-zA-Z]:|[\\/~]|\w+::|(?:env|variable|function|alias|cert|wsman|hk\w*):)",
                                       text, re.IGNORECASE):
            # Relative to a location in another provider.
            return self.where[0], self.where[1] + "\\" + low
        if low.startswith(("registry::", "hklm:", "hkcu:", "hkcr:", "hku:", "hkcc:", "hkey_")):
            key = re.sub(r"^registry::", "", low)
            key = re.sub(r"^hkey_local_machine", "hklm", re.sub(r"^hkey_current_user", "hkcu", key))
            return "registry", key.replace(":", "").replace("/", "\\").rstrip("\\")
        provider = re.match(r"^(env|variable|function|alias|cert|wsman):", low)
        if provider:
            return provider.group(1), low
        if low.startswith(("\\\\?\\", "\\\\.\\", "//?/", "//./")):
            return "device", text
        if low.startswith(("\\\\", "//")):
            here = own_place(text)
            return ("unc", text) if here == text else ("file", here)
        if text.startswith("~"):
            text = os.path.join(os.environ.get("USERPROFILE", ""), text[1:].lstrip("\\/"))
        if re.match(r"^[a-zA-Z]:(?![\\/])", text):
            # "C:name" is relative to that drive's current folder: read as the drive's root, the wider case.
            text = text[:2] + "\\" + text[2:]
        # The path as Windows makes it when it creates or opens the file (GetFullPathNameW, through abspath: the trailing
        # dots and spaces of a name dropped, so "report.bat." is report.bat), and the default data stream named outright
        # ("a.cmd::$DATA" is a.cmd).
        return "file", _DEFAULT_STREAM.sub("", os.path.abspath(os.path.join(self.cwd, text)))


    def pattern(self, raw: str, literal: bool = False) -> tuple[str, str]:
        """(provider, place) of one path as a cmdlet takes it: `Named` when it is a name (-LiteralPath, or no wildcard but
        those a backtick makes a character), else the pattern, in which a [ of the folder worked in is itself."""
        if literal or not _wild(_TICKED.sub("", raw)):
            provider, place = self.place(raw if literal else _ITSELF.sub(r"\1", _TICKED.sub(r"\1", raw)))
            return provider, Named(place) if provider == "file" else place
        provider, place = self.place(_TICKED.sub(lambda m: "]" if m[1] == "]" else f"[{m[1]}]", raw))
        here = os.path.abspath(self.cwd)
        if provider == "file" and _wild(here) and place.startswith(here):
            place = escaped(here) + place[len(here):]
        return provider, place

    def to_program(self, raw: str) -> tuple[str, str]:
        """The same as a program takes it, to which only * and ? are wildcards."""
        return self.pattern(raw.replace("[", "`["))


# What an item of a listing, or a date of its, tells that is a name, a number, or a place in the folder it was listed from.
_TOLD = {"name", "basename", "extension", "fullname", "directoryname", "directory", "length", "count", "pschildname", "lastwritetime",
         "creationtime", "lastaccesstime", "lastwritetimeutc", "creationtimeutc", "year", "month", "day", "hour", "minute", "second",
         "millisecond", "dayofweek", "dayofyear", "date", "ticks", "now", "today", "utcnow", "value", "index"}
# Methods and operators that make a name out of names, unless what they are given puts a folder into it.
_MAKES = {"tostring", "trim", "trimstart", "trimend", "substring", "replace", "toupper", "tolower", "toupperinvariant",
          "tolowerinvariant", "padleft", "padright", "remove", "insert", "normalize", "indexof", "lastindexof", "adddays",
          "addhours", "addminutes", "addseconds", "addmonths", "addyears", "format", "concat", "join", "newguid", "round", "floor",
          "abs", "toint32", "parse", "ireplace", "creplace"}
_PUTS = {"plus", "minus", "multiply", "divide", "rem", "dotdot", "format"}
_PATH_PARTS = {"getfilename", "getfilenamewithoutextension", "getextension", "changeextension", "getrandomfilename", "combine",
               "getdirectoryname"}
_NAMING = {"join-path", "split-path", "get-date", "get-random", "new-guid", "get-item", "resolve-path", "convert-path"}


class _Leads:
    """One computed argument looked through (Paths.within): the places it may begin at (`bases`) and the folders and names written
    after one (`tails`). What is taken of a listing's item: its full place or its name ("item"), its full place ("whole"), or only
    what it is called ("called")."""

    def __init__(self, paths: Paths):
        self.paths, self.bases, self.tails = paths, [], []
        # Nothing stands before what is looked at now: a separator at its start is the drive's root.
        self.first = True

    def look(self, el, seen: frozenset, plain: bool = False, take: str = "item") -> bool:
        """Whether all `el` is made of is known not to lead out. `plain`: no part of it may hold a separator."""
        if not isinstance(el, dict):
            return False
        listed = self.paths.listed(el)
        known = self.paths.strings(el) if listed is None else None
        first = self.first
        if listed is not None:
            # An item written into a string stands for its full place, or for its name alone, in the folder worked in.
            self.bases += [] if take == "called" else [*listed, *([self.paths.cwd] if take == "item" else [])]
            self.first = False
            return True
        if known is not None:
            return take == "called" or all(self.again(first) and self.text(one, plain) for one in known)
        if el.get("k") == "v":
            name = re.sub(r"^(?:global|script|local|private):", "", str(el.get("v")).lower())
            given = self.paths.given.get(name)
            return bool(given) and name not in seen and all(
                self.again(first) and self.look(one, seen | {name}, plain, take) for one in given)
        if el.get("k") == "a":
            return all(self.again(first) and self.look(one, seen, plain, take) for one in _items(el.get("items")))
        return el.get("k") == "o" and self.made(el.get("e") or {}, seen, plain, take)

    def again(self, first: bool) -> bool:
        """One of several an argument may be: each stands where the first did."""
        self.first = first
        return True

    def text(self, text: str, plain: bool) -> bool:
        first, self.first = self.first, self.first and not text
        # Where -f writes something in, with how it is written ({0:D3}).
        text = re.sub(r"\{\d+[^{}]*\}", "0", text)
        if re.search(r"(?:^|[\\/])\.\.(?:[\\/]|$)", text) or (plain and re.search(r"[\\/:]", text)):
            return False
        if first and re.match(r"[a-zA-Z]:|[\\/~]", text):
            provider, place = self.paths.place(text)
            self.bases.append(place)
            return provider == "file"
        if re.search(r"[\\/]", text):
            self.tails.append(text)
        return ":" not in text

    def made(self, made: dict, seen: frozenset, plain: bool, take: str) -> bool:
        op, name, args = made.get("op"), str(made.get("name") or "").lower(), _items(made.get("args"))
        typed = str(made.get("type") or "").lower().removeprefix("system.")
        if op == "MemberExpression":
            whole = name in ("fullname", "directoryname", "directory") and take != "called"
            return name in _TOLD and (typed == "datetime" or self.look(made.get("on"), seen, plain, "whole" if whole else "called"))
        if op == "InvokeMemberExpression" and typed == "io.path":
            take = "called" if name in ("getfilename", "getfilenamewithoutextension", "getextension") else take
            return name in _PATH_PARTS and all(self.piece(arg, seen, plain, take) for arg in args)
        if op == "InvokeMemberExpression":
            return name in _MAKES and (typed in ("string", "math", "guid", "convert", "datetime") or self.look(
                made.get("on"), seen, plain, take)) and all(self.look(arg, seen, True) for arg in args)
        if op == "BinaryExpression":
            return (name in _PUTS or name in _MAKES) and len(args) == 2 and self.look(args[0], seen, plain, take) and self.look(
                args[1], seen, plain or name not in _PUTS, take)
        if op == "Command":
            bound = {key.lower(): el for key, el in (made.get("bound") or {}).items()}
            take = "called" if name == "split-path" and "leaf" in bound else take
            named = name in ("get-date", "get-random")
            return name in _NAMING and name not in self.paths.redefined and all(
                self.look(bound[key], seen, True, take) if named else self.piece(bound[key], seen, plain, take)
                for key in sorted(bound, key=lambda key: key == "childpath") if key not in ("parent", "leaf"))
        if op == "IndexExpression" and str((args[0].get("e") or {}).get("name") or "").lower() == "split":
            # One part of a name; all of them could be put together to a way out.
            apart = args[0]["e"]
            args = [apart.get("on"), *_items(apart.get("args")), *args[1:]]
        return op in ("String", "CommandExpression", "ConvertExpression", "UnaryExpression", "IndexExpression") and bool(args) and all(
            self.look(arg, seen, plain or (op == "IndexExpression" and n > 0), take) for n, arg in enumerate(args))

    def piece(self, el, seen: frozenset, plain: bool, take: str) -> bool:
        """One part of a place joined from parts, a folder or a name of its own."""
        known = self.paths.strings(el) or []
        if take != "called" and not (self.first and any(re.match(r"[a-zA-Z]:|[\\/~]", one) for one in known)):
            self.tails += known
        return self.look(el, seen, plain, take)


def named_by(words: list[str], cwd: str, place) -> list[str]:
    """The folder a program is started in and the places its words could name, there and in each folder among them: a word
    whole, or what follows an option's = or :. `place` makes one absolute, "" for what is no path. A word with no
    separator counts when something of that name is there."""
    parts = [part for word in words if "://" not in word for part in (
        word, *word.split("=", 1)[1:], *(word.split(":", 1)[1:] if word[:1] in ("/", "-") else ()))
        if part.strip() and not (sys.platform == "win32" and re.fullmatch(r"/[^\\/]*", part))]
    found = [cwd]
    for base in (cwd, *(there for there in map(place, parts) if there and os.path.isdir(there))):
        for part in parts:
            there = _base(place(os.path.join(base, part)))[0]
            if there and (re.search(r"[\\/]", part) or os.path.lexists(there)):
                found.append(there)
    return list(dict.fromkeys(found))


def opened(raw) -> str:
    """A path as a file tool takes it: its quotes off, ~ and %VARS% written out."""
    return os.path.expandvars(os.path.expanduser(str(raw or "").strip().strip('"')))


def names_share(raw, mine=()) -> bool:
    """Whether a path names another computer's share, or a device path that is no drive's, by its text alone: Windows
    looks the name up, and offers the sign-in, as soon as anything touches it. Not one in a folder of `mine`."""
    text = opened(raw)
    if sys.platform != "win32":
        return False
    device = _DEVICE.match(text)
    if device:
        rest = text[device.end():]
        share = re.match(r"UNC[\\/]+([^\\/]*)", rest, re.IGNORECASE)
        if not share:
            return not re.match(r"[A-Za-z]:", rest)
    else:
        share = re.match(r"[\\/]{2,}([^\\/]*)", text)
        if not share:
            return False
    if share.group(1) and _local_host(share.group(1)):
        return False
    place = one_path(os.path.normpath(text))
    folders = [one_path(os.path.normpath(folder)).rstrip("\\/") for folder in mine]
    return not any(place == folder or place.startswith(folder + os.sep) for folder in folders)


def _split(path: str) -> tuple[str, list[str]]:
    """The part of a path before its first wildcard, and the names from there on; none for a path with no wildcard."""
    parts = re.split(r"[\\/]", path)
    at = len(parts) if isinstance(path, Named) else next((n for n, part in enumerate(parts) if _wild(part)), len(parts))
    if at == len(parts):
        return path if isinstance(path, Named) else _ITSELF.sub(r"\1", path), []
    base = _ITSELF.sub(r"\1", os.sep.join(parts[:at])) or ("/" if path.startswith("/") else path[:3])
    return (base + "\\" if re.match(r"^[a-zA-Z]:$", base) else base), parts[at:]


def _base(path: str) -> tuple[str, bool]:
    """The part of a path before its first wildcard, and whether it had one."""
    base, rest = _split(path)
    return base, bool(rest)


def _wild(path: str) -> bool:
    """A path with a wildcard in it."""
    return not isinstance(path, Named) and any(c in _ITSELF.sub("", path) for c in "*?[")


def _matches(pattern: str, most: int = LIST_MOST) -> list[str]:
    """The places a wildcard path matches now, as PowerShell's wildcards would (dot names included)."""
    if isinstance(pattern, Named):
        return [pattern] if os.path.lexists(pattern) else []
    parts = re.split(r"[\\/]", pattern)
    found = [parts[0] + os.sep]
    for part in parts[1:]:
        if not part:
            continue
        nxt = []
        for place in found:
            if not _wild(part):
                nxt.append(os.path.join(place, _ITSELF.sub(r"\1", part)))
                continue
            answers.at(place)
            with contextlib.suppress(OSError):
                nxt += [e.path for e in os.scandir(place) if fnmatch.fnmatch(e.name, part)]
            if len(nxt) > most:
                return nxt
        found = nxt
    answers.at()
    return [p for p in found if os.path.lexists(p)]


def _leads(pattern: str) -> list[str] | None:
    """Where a pattern leads now by way of a link: the rest of it in each folder it goes into through one, and each link it
    matches. None when it goes through more folders than can be told first."""
    folder, leaf = os.path.split(pattern)
    folders = _matches(folder)
    if len(folders) > LIST_MOST:
        return None
    found = []
    for name in folders:
        real = os.path.realpath(name)
        if one_path(real) != one_path(name):
            found.append(os.path.join(escaped(real), leaf))
        answers.at(name)
        with contextlib.suppress(OSError):
            found += [Named(os.path.realpath(e.path)) for e in os.scandir(name) if fnmatch.fnmatch(e.name, leaf) and (
                e.is_symlink() or (e.is_dir(follow_symlinks=False) and running._junction(e.path)))]
    answers.at()
    return found


def _walk(base: str, most: int = 50000) -> list[str] | None:
    """Everything under `base`, not following links; None when there is more than `most`."""
    out, stack = [], [base]
    while stack:
        answers.at(stack[-1])
        try:
            entries = list(os.scandir(stack.pop()))
        except OSError:
            continue
        for entry in entries:
            out.append(entry.path)
            if len(out) > most:
                return None
            # An entry of /dev/fd is gone once the program that had it open closes it.
            with contextlib.suppress(OSError):
                if entry.is_dir(follow_symlinks=False) and not running._junction(entry.path):
                    stack.append(entry.path)
    answers.at()
    return out


def _listed(globs: list[str], children: bool, recurse: bool, keep) -> list[str] | None:
    """The items a listing hands on, as PowerShell lists them: a folder named to Get-ChildItem (`children`) gives
    what is in it, all under it with -Recurse; a pattern its matches, and with -Recurse also every item under its
    folder named like it and all a matching folder holds. Only those `keep` passes; None past LIST_MOST."""
    found: list[str] = []
    for glob in globs:
        got = _pattern_items(glob, children, recurse) if _wild(glob) else _named_items(glob, children, recurse)
        if got is None:
            return None
        found += got
    found = [p for p in dict.fromkeys(found) if keep(p)]
    return found if len(found) <= LIST_MOST else None


def _named_items(place: str, children: bool, recurse: bool) -> list[str] | None:
    """A place named outright: what the folder holds when Get-ChildItem lists it, else the place itself."""
    if not (children and os.path.isdir(place)):
        return [place] if os.path.lexists(place) else []
    try:
        return _walk(place, LIST_MOST) if recurse else [e.path for e in os.scandir(place)]
    except OSError:
        return []


def _pattern_items(glob: str, children: bool, recurse: bool) -> list[str] | None:
    """What a pattern lists: its matches, and with -Recurse every item named like it under its folder and all a
    matching folder holds."""
    got = _matches(glob)
    if not (children and recurse):
        return got
    every = _walk(_base(glob)[0], LIST_MOST)
    if every is None:
        return None
    leaf = os.path.basename(glob).lower()
    got += [p for p in every if fnmatch.fnmatchcase(os.path.basename(p).lower(), leaf)]
    for hit in [p for p in got if os.path.isdir(p) and not _is_link(p)]:
        inside = _walk(hit, LIST_MOST)
        if inside is None:
            return None
        got += inside
    return got


def _some(paths: list[str]) -> str:
    """Paths for an act's reason, the first five of a long list."""
    return ", ".join(paths[:5]) + (f" and {len(paths) - 5} more" if len(paths) > 5 else "")


def _is_link(path: str) -> bool:
    return os.path.islink(path) or (os.path.isdir(path) and running._junction(path))


class _Until(io.FileIO):
    """A file read until `until`, and no further."""

    def __init__(self, path: str, until: float):
        super().__init__(path)
        self.until = until

    def read(self, size: int = -1) -> bytes:
        if time.monotonic() > self.until:
            raise TimeoutError(self.name)
        return super().read(size)


@functools.lru_cache(maxsize=1)
def _names_in(archive: str, size: int, changed: int) -> list[str] | None:
    """Every name in the archive that has this size and time, which one step asks for several times."""
    try:
        if zipfile.is_zipfile(archive):
            with zipfile.ZipFile(archive) as z:
                return z.namelist()
        with _Until(archive, time.monotonic() + NAMES_S) as file, tarfile.open(fileobj=file, mode="r:*") as t:
            return t.getnames()
    except Exception:
        # A download cut short, or a file made to be misread, fails in a way of its own in each kind of archive.
        return None


def archive_names(archive: str, strip: int | None = 0) -> list[str] | None:
    """The names a zip or a tar is unpacked under, each without its first `strip` folders; None when they cannot be told first:
    other names are made of them (`strip` None), it is damaged, takes too long, or is a pipe that would be waited on."""
    try:
        stands = os.stat(archive)
    except OSError:
        return None
    names = _names_in(archive, stands.st_size, stands.st_mtime_ns) if strip is not None and stat.S_ISREG(stands.st_mode) else None
    return [name for name in ("/".join(name.split("/")[strip:]) for name in names) if name] if names and strip else names


def unpacked_over(archive: str, dest: str, strip: int | None = 0) -> bool:
    """Unpacking would replace a file already in `dest`, or put one outside it: anything there may be one when the names cannot
    be told first."""
    names = archive_names(archive, strip)
    if names is None:
        return _walk(dest, 0) is None
    return any(name.startswith("/") or ".." in name.split("/") or os.path.isfile(os.path.join(dest, name)) for name in names)


def _copy_overwrites(src: str, target: str) -> bool:
    """Copy-Item -Recurse of the folder `src` to `target` would replace files already there."""
    found = _walk(src)
    if found is None:
        return True
    return any(os.path.isfile(os.path.join(target, os.path.relpath(p, src))) for p in found if os.path.isfile(p))
